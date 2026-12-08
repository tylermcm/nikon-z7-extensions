"""Compare released direct bird weights, upstream cascade, and proposal/direct hybrid.

Fixed-gate pilot by default. Optional source-disjoint --selection calibrates gates
before scoring test data. Not camera AF evaluation or a gold-set certification.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import numpy as np
import torch
import zdet
from train import picks
from replay import POS
from audit import load_arrays,load_samples
from calibration import gate_for_scores
from provenance import check_disjoint
from upstream import snapshot,PIN


def cascade_rows(tree,frames,root):
    ext=tree/'extensions';exe=root/'cascade-probe';input_=root/'frames.gray';output=root/'cascade.jsonl'
    frames.tofile(input_)
    command=['gcc','-O2','-std=c11','-I',str(ext/'sdk/core'),'-I',str(ext/'sdk/abi'),
             '-DZ7DET_SOURCE="'+str(ext/'plugins/bird_af/bird_af.c')+'"',
             str(Path(__file__).with_name('cascade_probe.c')),'-o',str(exe)]
    subprocess.run(command,check=True,capture_output=True)
    subprocess.run([str(exe),str(input_),str(output)],check=True)
    rows=[json.loads(line) for line in output.read_text().splitlines()]
    if len(rows)!=len(frames) or any(r['frame']!=i for i,r in enumerate(rows)):raise ValueError('cascade row mismatch')
    return rows


def decisions_direct(scan,gate):
    result=[]
    for candidates in scan:
        valid=[p for p in candidates if p[2]>0 and p[3]>=gate]
        result.append(valid[0].tolist() if valid else None)
    return result


def decisions_cascade(rows,delta=0):
    result=[]
    for row in rows:
        b,h,s=row['body'],row['head'],row['small'];bg,hg,sg=row['gates']
        pick=h if h[3]>=hg+delta else s
        result.append(pick if b[5] and b[2]>=bg and pick[2]>0 and (h[3]>=hg+delta or s[3]>=sg+delta) else None)
    return result


def features(repo,directory,weights,root):
    f,h,i=load_arrays(directory)
    if not len(f) or f.shape[1:]!=(256,384):raise ValueError('spike requires nonempty whole frames')
    frames=np.array(f);rows=cascade_rows(repo,frames,root)
    layers,gate=zdet.parse_header(weights);t=torch.from_numpy(frames)
    scan=[]
    for x,y in POS:
        p=picks(layers,t[:,y:y+128,x:x+192].contiguous(),lim=(384-x,256-y)).numpy()
        p[:,0]+=x;p[:,1]+=y;scan.append(p)
    scan=np.stack(scan,axis=1)
    # Hybrid: keep our exact weights and original-pixel 192x128 input geometry.
    # Use upstream's proposal crop center, not its 64x64 head network or resizing.
    origins=[];tiles=[]
    for frame,row in zip(frames,rows):
        b=row['body'];x=int(np.clip(b[3]+32*b[5]-96,0,192))&~7;y=int(np.clip(b[4]+32*b[5]-64,0,128))&~7
        origins.append((x,y));tiles.append(frame[y:y+128,x:x+192])
    hybrid=np.zeros((len(frames),4),dtype=np.int64)
    # Match the direct arm's image-edge bounds, including predictions that
    # extend beyond a tile but remain inside the original frame.
    for x,y in sorted(set(origins)):
        ids=[n for n,origin in enumerate(origins) if origin==(x,y)]
        p=picks(layers,torch.from_numpy(np.stack([tiles[n] for n in ids])),lim=(384-x,256-y)).numpy()
        p[:,0]+=x;p[:,1]+=y;hybrid[ids]=p
    return dict(frames=frames,heads=np.array(h),ign=np.array(i),cascade=rows,scan=scan,hybrid=hybrid,gate=gate,origins=origins)


def eligible_body(row):
    return bool(row['body'][5] and row['body'][2]>=row['gates'][0])


def hybrid_decisions(data,gate):
    return [p.tolist() if eligible_body(r) and p[2]>0 and p[3]>=gate else None for r,p in zip(data['cascade'],data['hybrid'])]


def score(predictions,heads,ign,labeled=None):
    results=[]
    if labeled is None:labeled=[True]*len(predictions)
    if len(labeled)!=len(predictions):raise ValueError('label mask length mismatch')
    for pick,hh,ii,known in zip(predictions,heads,ign,labeled):
        hh=hh[np.isfinite(hh).all(1)];ii=ii[np.isfinite(ii).all(1)]
        hit=False;ignored=False
        if pick is not None:
            x,y=pick[:2];hit=bool(any(np.hypot(x-h[0],y-h[1])<=max(4,h[2]/2) for h in hh))
            ignored=bool(any(b[0]<=x<=b[2] and b[1]<=y<=b[3] for b in ii))
        results.append(dict(labeled=bool(known),positive=known and bool(len(hh)),negative=known and not len(hh) and not len(ii),accepted=pick is not None,
                            correct=known and hit,wrong=known and pick is not None and not hit and not ignored))
    def metric(key,pop):
        selected=[r for r in results if r[pop]];n=sum(r[key] for r in selected)
        return dict(successes=n,samples=len(selected),rate=n/len(selected) if selected else None)
    return dict(correct_lock=metric('correct','positive'),wrong_lock=metric('wrong','positive'),false_lock=metric('accepted','negative')),results


def calibrate(data,target):
    neg=~np.isfinite(data['heads'][...,0]).any(1)&~np.isfinite(data['ign'][...,0]).any(1)
    if not neg.any():raise ValueError('selection needs subject-free frames without ignores')
    direct_scores=np.where(data['scan'][...,2]>0,data['scan'][...,3],-1000000000).max(1)
    direct=max(-8192,gate_for_scores(direct_scores[neg],target))
    hs=np.array([p[3] if eligible_body(r) and p[2]>0 else -1000000000 for r,p in zip(data['cascade'],data['hybrid'])])
    hybrid=max(-8192,gate_for_scores(hs[neg],target))
    cs=np.array([max(r['head'][3]-r['gates'][1] if r['head'][2]>0 else -1000000000,r['small'][3]-r['gates'][2] if r['small'][2]>0 else -1000000000) if eligible_body(r) else -1000000000 for r in data['cascade']])
    delta=max(-7767,gate_for_scores(cs[neg],target))
    return direct,delta,hybrid


def dataset_hashes(directory):
    return {name:hashlib.sha256((Path(directory)/name).read_bytes()).hexdigest()
            for name in ('tiles.npy','heads.npy','ign.npy','samples.jsonl','meta.json')
            if (Path(directory)/name).is_file()}


def run(repo,test,weights,out,selection=None,target=.1):
    if selection:
        check_disjoint(selection,test)
        sh=load_arrays(selection)[0]
        ss,_=load_samples(selection,len(sh))
        if any(r.get('annotations_status')=='unlabeled' for r in ss):raise ValueError('selection contains unlabeled samples')
    # Validate the requested calibration rate even in fixed-gate pilot mode.
    if not np.isfinite(target) or not 0<=target<=1:raise ValueError('invalid false-lock target')
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='bird-spike-') as tmp:
        tmp=Path(tmp);tree=tmp/'upstream';tree.mkdir();snapshot(repo,tree)
        source_hashes={str(p.relative_to(tree)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(tree.rglob('*')) if p.is_file()}
        for name in ('test','selection'):(tmp/name).mkdir()
        data=features(tree,test,weights,tmp/'test')
        direct,delta,hybrid=data['gate'],0,data['gate']
        selection_data=None
        if selection:
            selection_data=features(tree,selection,weights,tmp/'selection')
            direct,delta,hybrid=calibrate(selection_data,target)
        predictions={'our_direct':decisions_direct(data['scan'],direct),
                     'upstream_cascade':decisions_cascade(data['cascade'],delta),
                     'proposal_our_head':hybrid_decisions(data,hybrid)}
        # Before any threshold adaptation, verify our diagnostic selection agrees
        # with the actual upstream detector callback's accepted/rejected outcome.
        if [p is not None for p in decisions_cascade(data['cascade'])]!=[r['shipped_accepted'] for r in data['cascade']]:
            raise ValueError('diagnostic cascade decision differs from upstream callback')
        samples,provenance=load_samples(test,len(data['frames']))
        report=dict(upstream_revision=PIN,weights_sha256=hashlib.sha256(Path(weights).read_bytes()).hexdigest(),
            source_sha256=source_hashes,dataset_sha256=dataset_hashes(test),frame_pixels_sha256=hashlib.sha256(data['frames'].tobytes()).hexdigest(),
            runner_sha256={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in ('spike.py','cascade_probe.c')},
            frames=len(samples),source_provenance=provenance,protocol='selection-calibrated' if selection else 'fixed-gate pilot',
            gates=dict(direct=direct,cascade_delta=delta,hybrid=hybrid,body='unchanged upstream gate'),metrics={},
            proposal_passes=sum(eligible_body(r) for r in data['cascade']),
            limitations=['No accuracy ranking from tiny/provisional fixtures. Fixed gates need not have matched false-lock rates.',
              'Hybrid uses a fixed original-scale 192x128 tile centered on the proposal crop; it is not the 64x64 cascade head architecture.',
              'Cascade calibration jointly offsets head/small gates with body gate fixed; weights are unchanged.',
              'Direct arm searches nine positions on a static scene; this is not equal compute or temporal camera evaluation.'])
        if selection_data is not None:
            sd=selection_data
            ss,sp=load_samples(selection,len(sd['frames']))
            report['selection']=dict(dataset_sha256=dataset_hashes(selection),frames=len(ss),source_provenance=sp,target_false_lock=target,
                frame_pixels_sha256=hashlib.sha256(sd['frames'].tobytes()).hexdigest(),
                samples=ss,metrics={name:score(pred,sd['heads'],sd['ign'])[0] for name,pred in (
                    ('our_direct',decisions_direct(sd['scan'],direct)),
                    ('upstream_cascade',decisions_cascade(sd['cascade'],delta)),
                    ('proposal_our_head',hybrid_decisions(sd,hybrid)))})
        records={}
        labeled=[r.get('annotations_status')!='unlabeled' for r in samples]
        report['labeled_frames']=sum(labeled)
        report['inference']={name:dict(accepted=sum(pick is not None for pick in p),frames=len(p)) for name,p in predictions.items()}
        for name,p in predictions.items():report['metrics'][name],records[name]=score(p,data['heads'],data['ign'],labeled)
        (out/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
        (out/'predictions.jsonl').write_text(''.join(json.dumps(dict(frame=n,source=samples[n]['source'],stages=data['cascade'][n],direct_candidates=data['scan'][n].tolist(),
            hybrid_origin=data['origins'][n],hybrid_candidate=data['hybrid'][n].tolist(),
            predictions={k:v[n] for k,v in predictions.items()},outcomes={k:v[n] for k,v in records.items()}))+'\n' for n in range(len(samples))))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','test','weights','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--selection',type=Path);p.add_argument('--target',type=float,default=.1);a=p.parse_args()
    print(json.dumps(run(a.repo,a.test,a.weights,a.out,a.selection,a.target)['metrics'],indent=2))
