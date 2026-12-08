"""Evaluate predeclared confidence-only runs with validation/selection/test separation."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import numpy as np
import torch
import zdet
from train import picks
from replay import POS
from spike import decisions_direct,score
from calibration import gate_for_scores
from audit import load_arrays,load_samples
from provenance import check_disjoint


def scan_frames(layers,frames):
    t=torch.from_numpy(np.array(frames));result=[]
    for x,y in POS:
        p=picks(layers,t[:,y:y+128,x:x+192].contiguous(),bs=64,lim=(384-x,256-y)).numpy()
        p[:,0]+=x;p[:,1]+=y;result.append(p)
    return np.stack(result,axis=1)


def verify_score_only(original,candidate):
    for n,(old,new) in enumerate(zip(original,candidate)):
        if n<14:
            if not np.array_equal(old['w'],new['w']) or not np.array_equal(old['b'],new['b']):raise ValueError('backbone changed')
        else:
            if not np.array_equal(zdet.dense_matrix(old)[1:],zdet.dense_matrix(new)[1:]) or not np.array_equal(old['b'][1:],new['b'][1:]):raise ValueError('coordinate parameters changed')


def run(root,weights,target=.1):
    root=Path(root);initial,initial_gate=zdet.parse_header(weights)
    for a,b in [('train-tiles','validation-tiles'),('train-tiles','selection'),('train-tiles','test'),('validation-tiles','selection'),('validation-tiles','test'),('selection','test')]:check_disjoint(root/a,root/b)
    variants={'released':(initial,Path(weights))};validation={}
    for seed in (0,1,2):
        path=root/f'seed{seed}'/'best.h';layers,_=zdet.parse_header(path);verify_score_only(initial,layers)
        variants[f'seed{seed}']=(layers,path);validation[f'seed{seed}']=json.loads((path.parent/'best.json').read_text())
    path=root/'full-seed0'/'best.h';layers,_=zdet.parse_header(path)
    variants['full-seed0']=(layers,path);validation['full-seed0']=json.loads((path.parent/'best.json').read_text())
    chosen=max(validation,key=lambda k:(validation[k]['recall'],-list(validation).index(k)))
    sf,sh,si=load_arrays(root/'selection');negative=~np.isfinite(sh[...,0]).any(1)&~np.isfinite(si[...,0]).any(1)
    selection={};gates={}
    for name,(layers,path) in variants.items():
        scan=scan_frames(layers,sf);gate=gate_for_scores(scan[negative,:,3].max(1),target);gates[name]=gate
        selection[name]=dict(gate=gate,metrics=score(decisions_direct(scan,gate),sh,si)[0],header_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    # Persist selection/checkpoint choices before opening test pixels or labels.
    freeze=dict(chosen_by_validation=chosen,validation=validation,target_false_lock=target,selection=selection,
                rationale='Highest tile-validation recall; ties prefer score-only variants, then smaller seed. Gates use selection negatives only. Test not used for either choice.')
    (root/'evaluation-freeze.json').write_text(json.dumps(freeze,indent=2)+'\n')
    results={};predictions={}
    for split in ('train','test'):
        f,h,i=load_arrays(root/split);samples,_=load_samples(root/split,len(f));results[split]={}
        for name,(layers,path) in variants.items():
            scan=scan_frames(layers,f);pred=decisions_direct(scan,gates[name]);m,records=score(pred,h,i)
            fixed,fixed_records=score(decisions_direct(scan,initial_gate),h,i)
            results[split][name]=dict(frozen_gate=gates[name],metrics=m,fixed_released_gate=initial_gate,fixed_gate_metrics=fixed)
            if split=='train':
                ids=json.loads((root/'split.json').read_text())['splits']['train'];reviewed=json.loads((root/'split.json').read_text())['reviewed'];ix=[n for n,k in enumerate(ids) if k in reviewed]
                results[split][name]['reviewed_examples']=dict(fixed_gate_correct=sum(fixed_records[n]['correct'] for n in ix),
                    frozen_gate_correct=sum(records[n]['correct'] for n in ix),frames=len(ix))
                predictions[name]=[dict(frame=ids[n],source=samples[n]['source'],candidates=scan[n].tolist(),prediction=pred[n],outcome=records[n]) for n in ix]
    # Export selected trial with its independent selection gate, keeping data terms.
    selected=variants[chosen][0];path=root/'candidate.h'
    zdet.write_header(path,selected,gates[chosen],note='EXPERIMENTAL fine-tune selected on internal validation, non-commercial research/education; original CUB/COCO terms apply. Not camera validated.')
    report=dict(protocol='Observer/source-disjoint internal holdout; exposed development photos, provisional labels, not blind external validation.',
        selected=chosen,selection=selection,validation=validation,results=results,score_only_variants_verified_unchanged_backbone_and_coordinates=True,selected_training_mode='full-network' if chosen=='full-seed0' else 'score-only',
        reviewed_predictions=predictions,
        caveats=['Only 8 selection negative photos: 10% target rounds to zero allowed selection false locks.',
                 'Only 8 positive/10 negative test photos; no broad generalization claim.',
                 'Changing scores can change which spatial cell/tile wins even with coordinate parameters frozen.'])
    (root/'evaluation.json').write_text(json.dumps(report,indent=2)+'\n')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('--weights',type=Path,default=Path('tools/z7det/models/bird_dropin.h'));a=p.parse_args()
    report=run(a.root,a.weights);print(json.dumps(dict(selected=report['selected'],results=report['results']),indent=2))
