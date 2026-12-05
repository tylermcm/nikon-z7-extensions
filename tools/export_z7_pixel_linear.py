"""Host-only export of registered camera RGB to linear DNG and NEFX (MIT)."""
import json
import os
from pathlib import Path
import subprocess
import numpy as np


def raw_rows(acc, info, rows=64):
    """Restore black and the 4x 14-bit raw scale; no colour/tone operation."""
    if info['raw_white'] != 16383:
        raise ValueError('portable Z7 exporter requires 14-bit white level 16383')
    black=np.asarray(info['black_rgb'],np.float32)
    for y in range(0,acc.shape[0],rows):
        linear=(acc[y:y+rows]*info['normalization_span']+black)*4
        yield np.round(np.clip(linear,0,65532)).astype('<u2')


def export(acc, info, first_nef, shots, output):
    from check_z7_pixel_merge import ROOT, ZIG
    h,w,_=acc.shape
    scale=w//8256
    if scale not in (1,2) or (w,h)!=(8256*scale,5504*scale):
        raise ValueError('unexpected original-Z7 output dimensions')
    output=Path(output);work=output/'camera-rgb16.work'
    dng,nefx=output/'merged.dng',output/'merged.nefx'
    if any(p.exists() for p in (work,dng,nefx)):
        raise FileExistsError('raw export outputs already exist')
    exe=output/('export-linear.exe' if os.name=='nt' else 'export-linear')
    env=os.environ.copy();env['ZIG_GLOBAL_CACHE_DIR']=str(ROOT/'.private/toolchain/zig-cache')
    subprocess.run([str(ZIG),'cc','-O2','-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-function',
        f'-DZ7_PIXEL_EXPORT_SCALE={scale}','-I',str(ROOT/'z7-native-modules/plugins'),
        str(ROOT/'tools/z7_pixel_export_linear.c'),'-o',str(exe)],check=True,env=env)
    with work.open('xb') as f:
        for band in raw_rows(acc,info):f.write(band.tobytes())
    run=subprocess.run([str(exe),str(first_nef),str(work),str(dng),str(nefx),str(shots)],
                       capture_output=True,text=True,check=True)
    result=json.loads(run.stdout)
    if not np.allclose(result['black'],info['black_rgb'],atol=.5):
        raise ValueError('raw export black level does not match NEF metadata')
    work.unlink()
    return result
