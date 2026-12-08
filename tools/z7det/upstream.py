"""Run pinned upstream v0.30 C subject detectors on whole frames, without camera hooks.

python tools/z7det/upstream.py --repo GIT_REPO --frames tiles.npy --out NEW_DIR
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import numpy as np

PIN='bcfd45e50b46fd7a8c26b1bd935380d45bd217f1'
MODELS={'bird':('bird_af/bird_af.c','bird_detector'),
        'vehicle':('vehicle_af/detect.c','vehicle_detector'),
        'aircraft':('aircraft_af/detector.c','aircraft_detector')}
PATHS=['extensions/plugins/bird_af','extensions/plugins/vehicle_af',
       'extensions/plugins/aircraft_af','extensions/sdk/core/subject_af.h',
       'extensions/sdk/abi/z72.h','LICENSE','extensions/LICENSE']


def frames_at(path):
    frames=np.load(path,mmap_mode='r',allow_pickle=False)
    if frames.dtype!=np.uint8 or frames.ndim!=3 or frames.shape[1:]!=(256,384) or not len(frames):
        raise ValueError('expected nonempty uint8 [N,256,384] whole frames')
    return frames


def snapshot(repo,destination,revision=PIN):
    if len(revision)!=40 or any(c not in '0123456789abcdef' for c in revision):
        raise ValueError('pin a full lowercase commit SHA')
    actual=subprocess.check_output(['git','-C',str(repo),'rev-parse',revision+'^{commit}'],text=True).strip()
    if actual!=revision:raise ValueError('revision resolution mismatch')
    archive=subprocess.check_output(['git','-C',str(repo),'archive','--format=tar',revision,'--',*PATHS])
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:tar.extractall(destination,filter='data')


def build(snapshot_root,model,output):
    source,provider=MODELS[model]; ext=Path(snapshot_root)/'extensions'
    harness=Path(__file__).with_name('upstream_host.c')
    command=['gcc','-O2','-std=c11','-I',str(ext/'sdk/core'),'-I',str(ext/'sdk/abi'),
             '-DZ7DET_SOURCE="'+str(ext/'plugins'/source)+'"','-DZ7DET_PROVIDER='+provider,
             str(harness),'-o',str(output)]
    result=subprocess.run(command,capture_output=True,text=True)
    if result.returncode:raise RuntimeError(result.stderr)
    return result.stderr


def run(repo,frame_path,out,models=('bird','vehicle','aircraft'),roi=(0,0,384,256),revision=PIN):
    frames=frames_at(frame_path)
    if not models or any(m not in MODELS for m in models) or len(set(models))!=len(models):raise ValueError('invalid or duplicate models')
    if len(roi)!=4 or not(0<=roi[0]<roi[2]<=384 and 0<=roi[1]<roi[3]<=256):raise ValueError('invalid ROI')
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    manifest=dict(upstream_revision=revision,frame_count=len(frames),roi=list(roi),models={},
        status='running',limitations=['Scalar host inference with stubbed SDK epoch/task admission; no native AF/display execution.',
        'No camera timing, accuracy, or exact Python/ARM conformance is established by this runner.',
        'A stale-epoch rejection without an accepted positive control is not a full cancellation test.'])
    target=out/'run.json'
    target.write_text(json.dumps(manifest,indent=2))
    try:
        with tempfile.TemporaryDirectory(prefix='upstream-subject-') as tmp:
            tmp=Path(tmp);tree=tmp/'source';tree.mkdir();snapshot(repo,tree,revision)
            sources={str(p.relative_to(tree)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(tree.rglob('*')) if p.is_file()}
            manifest['source_sha256']=sources
            digest=hashlib.sha256()
            with (tmp/'frames.gray').open('wb') as f:
                for frame in frames:
                    data=frame.tobytes();digest.update(data);f.write(data)
            manifest['frame_pixels_sha256']=digest.hexdigest()
            manifest['harness_sha256']=hashlib.sha256(Path(__file__).with_name('upstream_host.c').read_bytes()).hexdigest()
            manifest['compiler']=subprocess.check_output(['gcc','--version'],text=True).splitlines()[0]
            for model in models:
                exe=tmp/model;warnings=build(tree,model,exe)
                predictions=out/(model+'.jsonl')
                subprocess.run([str(exe),str(tmp/'frames.gray'),str(predictions),*map(str,roi)],check=True)
                rows=[json.loads(line) for line in predictions.read_text().splitlines()]
                if len(rows)!=len(frames) or any(r['frame']!=n or r['stale_accepted'] for n,r in enumerate(rows)):
                    raise ValueError('prediction count/order or epoch check failed')
                manifest['models'][model]=dict(accepted=sum(r['accepted'] for r in rows),predictions=predictions.name,compiler_warnings=warnings)
                # Keep upstream license texts with the resulting research artifact.
            for license_path in ('LICENSE','extensions/LICENSE'):
                shutil.copyfile(tree/license_path,out/('UPSTREAM-'+license_path.replace('/','-')))
        manifest['status']='completed'
    except BaseException as error:
        manifest.update(status='failed',error=type(error).__name__+': '+str(error))
        target.write_text(json.dumps(manifest,indent=2)+'\n');raise
    target.write_text(json.dumps(manifest,indent=2)+'\n')
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('repo','frames','out'):p.add_argument('--'+arg,type=Path,required=True)
    p.add_argument('--models',nargs='+',choices=MODELS,default=list(MODELS))
    p.add_argument('--roi',nargs=4,type=int,default=[0,0,384,256]);p.add_argument('--revision',default=PIN)
    a=p.parse_args();print(json.dumps(run(a.repo,a.frames,a.out,a.models,a.roi,a.revision)['models'],indent=2))
