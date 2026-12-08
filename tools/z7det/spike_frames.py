"""Rebuild spike frames from frozen normalized-coordinate labels and raw photos.

Example: spike_frames.py MANIFEST NEW_OUT --image-roots DOWNLOAD1 DOWNLOAD2
Verifies original bytes and normalized image hashes; never invents annotations.
"""
import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image,ImageOps
from natural import build


def prepare(manifest,image_roots,out):
    rows=[json.loads(line) for line in Path(manifest).read_text().splitlines()]
    out=Path(out);out.mkdir(parents=True,exist_ok=False);(out/'images').mkdir()
    for row in rows:
        expected=row['image_sha256'];candidates=[]
        for root in image_roots:candidates.extend((Path(root)/'images').glob(f"inat-{int(row['photo_id'])}.*"))
        candidates=[p for p in candidates if hashlib.sha256(p.read_bytes()).hexdigest()==expected]
        if not candidates:raise ValueError(f"missing original bytes for {row['source']}")
        with Image.open(candidates[0]) as original:
            im=ImageOps.exif_transpose(original).convert('RGB');w,h=im.size
            scale=min(384/w,256/h);nw,nh=round(w*scale),round(h*scale)
            frame=Image.new('RGB',(384,256),(128,128,128))
            frame.paste(im.resize((nw,nh),Image.Resampling.LANCZOS),((384-nw)//2,(256-nh)//2))
            relative=f"images/{int(row['photo_id'])}.png";frame.save(out/relative)
        if hashlib.sha256((out/relative).read_bytes()).hexdigest()!=row['normalized_image_sha256']:
            raise ValueError(f"normalization changed for {row['source']}; review image library versions")
        row['image']=relative
    local=out/'manifest.jsonl';local.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    build(local,out,out/'frames')
    return dict(frames=len(rows),manifest_sha256=hashlib.sha256(local.read_bytes()).hexdigest())


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest',type=Path);p.add_argument('out',type=Path)
    p.add_argument('--image-roots',nargs='+',type=Path,required=True);a=p.parse_args()
    print(json.dumps(prepare(a.manifest,a.image_roots,a.out),indent=2))
