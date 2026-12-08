"""Run the bounded user-reviewed bird confidence experiment on CPU or GPU.

Creates a new experiment directory; never overwrites released model headers.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def run(out):
    out=Path(out).resolve();tools=Path(__file__).resolve().parent
    env=dict(os.environ);env.setdefault('OMP_NUM_THREADS','2');env.setdefault('MKL_NUM_THREADS','2')
    subprocess.run([sys.executable,str(tools/'confidence_prepare.py'),'--out',str(out)],check=True,env=env)
    commands=[]
    for name,seed,epochs,lr,score_only in [('seed0',0,20,.0005,True),('seed1',1,20,.0005,True),('seed2',2,20,.0005,True),('full-seed0',0,10,.0001,False)]:
        cmd=[sys.executable,str(tools/'train.py'),'train','--data',str(out/'train-tiles'),'--val',str(out/'validation-tiles'),
             '--init',str(tools/'models/bird_dropin.h'),'--out',str(out/name),'--epochs',str(epochs),'--bs','32',
             '--lr',str(lr),'--fp','0.1','--seed',str(seed),'--topk','1','--topw','0.1','--tag',name]
        if score_only:cmd.append('--score-only')
        commands.append((name,cmd))
    plan=dict(status='running',commands=dict(commands),code_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in tools.glob('*.py')},
              protocol='Frozen observer-grouped exposed-data splits; validation checkpoint selection, negative-only selection gates, final internal holdout comparison.')
    target=out/'experiment.json';target.write_text(json.dumps(plan,indent=2)+'\n')
    try:
        for name,cmd in commands:
            print('Training',name,flush=True)
            with (out/(name+'.log')).open('w') as log:subprocess.run(cmd,check=True,env=env,stdout=log,stderr=subprocess.STDOUT)
        subprocess.run([sys.executable,str(tools/'confidence_evaluate.py'),str(out)],check=True,env=env)
        plan['status']='completed'
    except BaseException:
        plan['status']='failed';raise
    finally:target.write_text(json.dumps(plan,indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('out',type=Path);run(p.parse_args().out)
