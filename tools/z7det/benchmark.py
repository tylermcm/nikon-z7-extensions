"""Calibrate on selection frames; report a frozen gate on independent test frames."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import torch
import zdet
from audit import load_arrays, load_samples
from calibration import gate_for_scores
from provenance import check_disjoint
from replay import run


def summarize(records, samples, iterations=1000, seed=0):
    """Resample source photos, keeping crops of one photo together."""
    groups={}
    for i,r in enumerate(samples): groups.setdefault(r.get('duplicate_group',r['source']),[]).append(i)
    rng=np.random.default_rng(seed)
    result={}
    for metric,denom in [('lock_ok','positive'),('lock_wrong','positive'),('track_ok','positive'),('lock','negative')]:
        numerator=np.array(records[metric],bool)&np.array(records[denom],bool)
        denominator=np.array(records[denom],bool)
        totals=np.array([(numerator[ix].sum(),denominator[ix].sum()) for ix in groups.values()])
        n,d=totals.sum(0)
        eligible_groups=int((totals[:,1]>0).sum())
        boot=[]
        for _ in range(iterations):
            bn,bd=totals[rng.integers(len(totals),size=len(totals))].sum(0)
            if bd: boot.append(float(bn/bd))
        result['false_lock' if denom=='negative' else metric]=dict(
            successes=int(n), samples=int(d), rate=float(n/d) if d else None,
            ci95=np.quantile(boot,[.025,.975]).tolist() if boot and eligible_groups>=2 else None,
            source_groups=len(groups), eligible_source_groups=eligible_groups)
    return result


def benchmark(selection,test,weights,out,target=.1,iterations=1000):
    check_disjoint(selection,test)
    sf,sh,si=[torch.from_numpy(np.array(a)) for a in load_arrays(selection)]
    tf,th,ti=[torch.from_numpy(np.array(a)) for a in load_arrays(test)]
    if sf.shape[1:]!=(256,384) or tf.shape[1:]!=(256,384): raise ValueError('benchmark requires whole frames')
    samples,provenance=load_samples(test,len(tf))
    if not provenance: raise ValueError('source-group confidence intervals require samples.jsonl')
    if not torch.isfinite(th[...,0]).any() or not torch.isfinite(sh[...,0]).any(): raise ValueError('both sets need labeled heads')
    layers,_=zdet.parse_header(weights)
    _,p,neg=run(layers,sf,sh,si,[8192])
    gate=gate_for_scores(p[neg][...,3].amax(1).numpy(),target)
    records=[]; metrics,_,_=run(layers,tf,th,ti,[gate],records=records)
    if not any(records[0]['negative']): raise ValueError('test requires subject-free frames without ignores')
    report=dict(gate=gate,target_calibration_false_lock=target, weights_sha256=hashlib.sha256(Path(weights).read_bytes()).hexdigest(),
                metrics=metrics[0], intervals=summarize(records[0],samples,iterations), strata={},
                limitations=['Source-photo bootstrap does not account for shared synthetic backgrounds or near duplicates.',
                             'Intervals are percentile bootstrap estimates; sparse strata can be unstable and fewer than two eligible source groups gives no interval.',
                             'Synthetic fixtures do not establish natural-image or camera accuracy.'])
    for i,sample in enumerate(samples):
        sides=th[i,:,2][torch.isfinite(th[i,:,0])]
        side=float(sides.max()) if len(sides) else 0
        sample['head_size']='none' if not side else '4-12' if side<12 else '12-24' if side<24 else '24-48' if side<48 else '48+'
    for field in ('species','pose','head_size'):
        for value in sorted({str(r.get(field,'unknown')) for r in samples}):
            ix=[i for i,r in enumerate(samples) if str(r.get(field,'unknown'))==value]
            sub={k:[v[i] for i in ix] for k,v in records[0].items() if isinstance(v,list)}
            report['strata'][field+':'+value]=summarize(sub,[samples[i] for i in ix],iterations)
    out=Path(out); out.mkdir(parents=True,exist_ok=False)
    (out/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    (out/'predictions.jsonl').write_text(''.join(json.dumps(dict(samples[i],**{k:v[i] for k,v in records[0].items() if isinstance(v,list)}))+'\n' for i in range(len(samples))))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('selection','test','weights','out'): p.add_argument(name)
    p.add_argument('--target',type=float,default=.1); p.add_argument('--bootstrap',type=int,default=1000)
    a=p.parse_args()
    if a.bootstrap<1: p.error('--bootstrap must be positive')
    print(json.dumps(benchmark(a.selection,a.test,a.weights,a.out,a.target,a.bootstrap)['intervals'],indent=2))


if __name__=='__main__': main()
