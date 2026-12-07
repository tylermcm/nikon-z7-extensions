"""Build uncomposited 384x256 frames from an explicitly annotated JSONL manifest.

Each row: {image: relative/path, source: stable/id, heads: [[x,y,side]],
ignore: [[x0,y0,x1,y1]], species: optional, pose: optional}.
Coordinates refer to the original image. Every image must declare heads and ignore.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image


def build(manifest, root, out):
    rows=[json.loads(line) for line in Path(manifest).read_text().splitlines()]
    if not rows: raise ValueError('empty manifest')
    for r in rows:
        if not r.get('source') or not isinstance(r.get('heads'),list) or not isinstance(r.get('ignore'),list):
            raise ValueError('each row needs source, heads and ignore fields')
    cap=max([8]+[len(r['heads'])+len(r['ignore']) for r in rows])
    out=Path(out); out.mkdir(parents=True,exist_ok=False)
    t=np.lib.format.open_memmap(out/'tiles.npy','w+',np.uint8,(len(rows),256,384))
    h=np.lib.format.open_memmap(out/'heads.npy','w+',np.float32,(len(rows),cap,3)); h[:]=np.nan
    ig=np.lib.format.open_memmap(out/'ign.npy','w+',np.float32,(len(rows),cap,4)); ig[:]=np.nan
    for n,r in enumerate(rows):
        path=(Path(root)/r['image']).resolve()
        if not path.is_relative_to(Path(root).resolve()): raise ValueError('image escapes dataset root')
        with Image.open(path) as original:
            if original.getexif().get(274,1)!=1: raise ValueError('normalize EXIF orientation and annotations before import')
            im=original.convert('L'); w,hh=im.size
            scale=min(384/w,256/hh); nw,nh=max(1,round(w*scale)),max(1,round(hh*scale))
            sx,sy=nw/w,nh/hh; dx,dy=(384-nw)//2,(256-nh)//2
            frame=Image.new('L',(384,256),128); frame.paste(im.resize((nw,nh),Image.Resampling.LANCZOS),(dx,dy))
            t[n]=np.asarray(frame)
        boxes=[]
        for box in r['ignore']:
            if len(box)!=4 or not np.isfinite(box).all() or box[2]<=box[0] or box[3]<=box[1]: raise ValueError('invalid ignore box')
            x0,y0,x1,y1=box; boxes.append((x0*sx+dx,y0*sy+dy,x1*sx+dx,y1*sy+dy))
        heads=[]
        for head in r['heads']:
            if len(head)!=3 or not np.isfinite(head).all(): raise ValueError('invalid head')
            x,y,s=head
            if not (0<=x<w and 0<=y<hh and s>0): raise ValueError('head outside original image or invalid size')
            x,y,s=x*sx+dx,y*sy+dy,s*(sx+sy)/2
            if 4<=s<=103: heads.append((x,y,s))
            else: boxes.append((x-s/2,y-s/2,x+s/2,y+s/2))
        if len(boxes)>ig.shape[1]:
            raise ValueError('ignore capacity exceeded')
        if heads: h[n,:len(heads)]=heads
        if boxes: ig[n,:len(boxes)]=boxes
    t.flush(); h.flush(); ig.flush()
    (out/'samples.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
    (out/'sources.json').write_text(json.dumps(dict(version=1,sources=sorted({r['source'] for r in rows} | {'duplicate-group:'+r['duplicate_group'] for r in rows if r.get('duplicate_group')})),indent=2))
    (out/'meta.json').write_text(json.dumps(dict(renderer='natural-letterbox',n=len(rows),label_capacity=cap),indent=2))


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('manifest'); p.add_argument('root'); p.add_argument('out')
    a=p.parse_args(); build(a.manifest,a.root,a.out)


if __name__=='__main__': main()
