"""Plan reproducible training runs; --execute runs them on the current machine.

Config: {validation: TILE_DIR, selection: FRAME_DIR, test: FRAME_DIR, variants: [{name: baseline, data: [DIR]}],
seeds: [0,1,2], epochs: 30, bs: 256, lr: 0.004}.
Validation tiles choose checkpoints; selection frames choose gates; test remains untouched.
"""
import argparse
import hashlib
import json
import os
import platform
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
import re
import subprocess
import sys
from provenance import check_disjoint
from audit import load_arrays


def plan(config,out,execute=False):
    c=json.loads(Path(config).read_text()); out=Path(out).resolve()
    selection=Path(c['selection']).resolve(); test=Path(c['test']).resolve()
    validation=Path(c['validation']).resolve()
    for left,right in ((validation,selection),(validation,test),(selection,test)):
        check_disjoint(left,right)
    if load_arrays(validation)[0].shape[1:] != (128,192): raise ValueError('validation requires tiles')
    for directory in (selection,test):
        if load_arrays(directory)[0].shape[1:] != (256,384): raise ValueError('selection/test require frames')
    commands=[]; fingerprints={}
    for variant in c['variants']:
        if not re.fullmatch(r'[A-Za-z0-9_-]+',variant['name']): raise ValueError('variant name must be a simple identifier')
        if not variant['data']: raise ValueError('variant needs training data')
        for directory in variant['data']:
            check_disjoint(directory,validation); check_disjoint(directory,selection); check_disjoint(directory,test)
            if load_arrays(directory)[0].shape[1:] != (128,192): raise ValueError('training requires tiles')
        for seed in c.get('seeds',[0,1,2]):
            run=out/f"{variant['name']}-seed{int(seed)}"
            commands.append([sys.executable,str(Path(__file__).with_name('train.py')),'train',
                '--data',','.join(str(Path(d).resolve()) for d in variant['data']),
                '--val',str(validation),'--out',str(run),'--seed',str(int(seed)),
                '--epochs',str(c.get('epochs',30)),'--bs',str(c.get('bs',256)),
                '--lr',str(c.get('lr',.004)),'--fp',str(c.get('fp',.1)), '--tag',variant['name']])
    if not commands: raise ValueError('no experiments')
    if len({cmd[cmd.index('--out')+1] for cmd in commands})!=len(commands): raise ValueError('duplicate run paths')
    for d in {str(validation),str(selection),str(test)} | {str(Path(d).resolve()) for v in c['variants'] for d in v['data']}:
        for name in ('sources.json','meta.json','tiles.npy','heads.npy','ign.npy'):
            path=Path(d)/name
            if not path.is_file(): raise ValueError(f'missing {path}')
            digest=hashlib.sha256()
            with path.open('rb') as f:
                for chunk in iter(lambda:f.read(1024*1024),b''): digest.update(chunk)
            fingerprints[str(path)]=digest.hexdigest()
    out.mkdir(parents=True,exist_ok=False)
    packages={}
    for package in ('numpy','torch','opencv-python-headless','Pillow'):
        try: packages[package]=version(package)
        except PackageNotFoundError: packages[package]=None
    result=dict(python=sys.version,platform=platform.platform(),packages=packages,config=c,commands=commands,data_sha256=fingerprints,
                code_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')},
                device=os.environ.get('Z7DET_DEVICE','auto'),status='planned')
    target=out/'plan.json'; target.write_text(json.dumps(result,indent=2)+'\n')
    if execute:
        # Capture failures rather than leaving a plan looking like a completed run.
        result['status']='running'; target.write_text(json.dumps(result,indent=2)+'\n')
        try:
            for i,cmd in enumerate(commands):
                with (out/f'run-{i:03d}.log').open('w') as log:
                    subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT)
        except BaseException:
            result['status']='failed'; target.write_text(json.dumps(result,indent=2)+'\n'); raise
        result['status']='training_completed'
        target.write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('config'); p.add_argument('out'); p.add_argument('--execute',action='store_true')
    a=p.parse_args(); result=plan(a.config,a.out,a.execute)
    print(result['status']); print('Run benchmark.py on the selected candidate at its frozen selection-calibrated gate; keep the test set untouched until selection is finished.')


if __name__=='__main__': main()
