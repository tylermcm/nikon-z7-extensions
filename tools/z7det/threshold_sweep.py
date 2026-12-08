"""Replay saved nine-tile candidates at lower direct-model gates.

Development experiment on exposed data, not independent threshold validation.
Exports a trial header; released headers remain intact. Weights never change.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import numpy as np
from audit import load_arrays,load_samples
from spike import decisions_direct,score


def run(predictions,data,weights,out,gate=-300):
    rows=[json.loads(l) for l in Path(predictions).read_text().splitlines()]
    frames,heads,ign=load_arrays(data);samples,_=load_samples(data,len(frames))
    if len(rows)!=len(samples) or any(r['frame']!=n or r['source']!=s['source'] for n,(r,s) in enumerate(zip(rows,samples))):raise ValueError('source/order mismatch')
    scan=np.array([r['direct_candidates'] for r in rows]);labeled=[s.get('annotations_status')!='unlabeled' for s in samples]
    if not -32768<=gate<=32767:raise ValueError('gate outside int16 score range')
    def evaluate(g):return score(decisions_direct(scan,int(g)),heads,ign,labeled)
    requested=[-250,-275,-300,-350,-400,-450,-500,-600,-700,-800,-900,-1200,-32768]
    points=[dict(gate=g,metrics=evaluate(g)[0]) for g in requested]
    # Every distinct acceptance boundary, not just hand-picked sample gates.
    boundaries=sorted(set(scan[...,3].ravel().tolist()+[-250,gate]),reverse=True)
    full=[dict(gate=g,metrics=evaluate(g)[0]) for g in boundaries]
    predictions_new=decisions_direct(scan,gate);metrics,outcomes=evaluate(gate);baseline=evaluate(-250)[1]
    updated=copy.deepcopy(rows)
    for n,row in enumerate(updated):
        row['direct_gate']=gate;row['predictions']['our_direct']=predictions_new[n];row['outcomes']['our_direct']=outcomes[n]
    text=Path(weights).read_text();trial,n=re.subn(r'BIRD_DIRECT_GATE\s*=\s*-?\d+',f'BIRD_DIRECT_GATE={gate}',text)
    if n!=1:raise ValueError('expected one bird gate')
    trial=trial.replace('gate = 10% frame false-lock on replay selection frames','EXPERIMENTAL gate chosen on exposed natural-frame development data; not independently validated')
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    header=out/f'bird_gate_{gate}.h';header.write_text(trial)
    # Confirm all array data/layer declarations are unchanged, not just file size.
    if text[text.index('_Alignas'): ]!=trial[trial.index('_Alignas'): ]:raise ValueError('weights changed')
    report=dict(protocol='exposed development threshold sweep; no independent validation',selected_trial_gate=gate,
        baseline_gate=-250,metrics=metrics,sweep=points,
        sources_sha256={str(p):hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (predictions,weights)},
        dataset_sha256={name:hashlib.sha256((Path(data)/name).read_bytes()).hexdigest() for name in ('tiles.npy','heads.npy','ign.npy','samples.jsonl')},
        trial_header_sha256=hashlib.sha256(header.read_bytes()).hexdigest(),unchanged_weights=True,
        newly_correct=[n for n,(old,new) in enumerate(zip(baseline,outcomes)) if not old['correct'] and new['correct']],
        lost_correct=[n for n,(old,new) in enumerate(zip(baseline,outcomes)) if old['correct'] and not new['correct']],
        changed_frames=[n for n,(old,new) in enumerate(zip(rows,updated)) if old['predictions']['our_direct']!=new['predictions']['our_direct']],
        limitations=['First passing tile wins; lowering a gate can change an existing lock to a different candidate.',
                     'White reference boxes in the review sheets were annotations, not model predictions.',
                     'Provisional labels and exposed data; do not claim independent accuracy or zero risk.'])
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    (out/'all-boundaries.json').write_text(json.dumps(full,indent=2)+'\n')
    (out/'predictions.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in updated))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('predictions','data','weights','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--gate',type=int,default=-300);a=p.parse_args()
    r=run(a.predictions,a.data,a.weights,a.out,a.gate)
    print(json.dumps({k:r[k] for k in ('selected_trial_gate','metrics','newly_correct','lost_correct','changed_frames')},indent=2))
