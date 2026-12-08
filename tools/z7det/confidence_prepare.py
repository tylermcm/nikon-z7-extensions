import json,hashlib
from pathlib import Path
from collections import defaultdict,Counter
import numpy as np
import sys
sys.path.insert(0,'tools/z7det')
from replay import POS
from train import picks
from spike import score
import zdet,torch
from PIL import Image
import argparse
p=argparse.ArgumentParser(description='Prepare observer-grouped confidence tuning data and exact crop diagnostics for user-reviewed frames')
p.add_argument('--out',type=Path,required=True);p.add_argument('--manifest',type=Path,default=Path('tools/z7det/review/larger-spike-manifest.jsonl'));p.add_argument('--frames',type=Path,default=Path('.private/bird-spike-corpus-01/frames'));a=p.parse_args()
root=a.out;root.mkdir(parents=True,exist_ok=False)
manifest=a.manifest;rows=[json.loads(l) for l in manifest.read_text().splitlines()]
frames=np.load(a.frames/'tiles.npy');heads=np.load(a.frames/'heads.npy');ign=np.load(a.frames/'ign.npy')
reviewed=[5,18,30,31,32,78,91,114,115,122,128]
review=[dict(frame=n,source=rows[n]['source'],reviewer='user',decision='diagnostic candidate correctly localizes head; rejected by gate',gate=-250) for n in reviewed]
(root/'user-review.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in review))
# Only explicitly labeled positives and bird-free photos; exclude unknown/ignore-only.
eligible=[n for n,r in enumerate(rows) if r.get('annotations_status')!='unlabeled' and (np.isfinite(heads[n,:,0]).any() or (not np.isfinite(ign[n,:,0]).any()))]
groups=defaultdict(list)
for n in eligible:groups[(rows[n].get('observation_author') or rows[n]['source']).casefold()].append(n)
splits={s:[] for s in ('train','validation','selection','test')};counts={s:np.zeros(2,int) for s in splits}
target={'train':np.array([22,20]),'validation':np.array([8,8]),'selection':np.array([8,8]),'test':np.array([8,9])}
rest=[]
for key,ids in groups.items():
 if set(ids)&set(reviewed):splits['train']+=ids;counts['train']+=np.array([sum(np.isfinite(heads[n,:,0]).any() for n in ids),sum(not np.isfinite(heads[n,:,0]).any() for n in ids)])
 else:rest.append((key,ids))
for key,ids in sorted(rest,key=lambda p:(-len(p[1]),hashlib.sha256(p[0].encode()).hexdigest())):
 delta=np.array([sum(np.isfinite(heads[n,:,0]).any() for n in ids),sum(not np.isfinite(heads[n,:,0]).any() for n in ids)])
 s=min(splits,key=lambda s:float(np.sum(((counts[s]+delta-target[s])/target[s])**2)-np.sum(((counts[s]-target[s])/target[s])**2)))
 splits[s]+=ids;counts[s]+=delta
for s in splits:
 splits[s].sort();(root/s).mkdir()
 ids=splits[s];np.save(root/s/'tiles.npy',frames[ids]);np.save(root/s/'heads.npy',heads[ids]);np.save(root/s/'ign.npy',ign[ids])
 (root/s/'samples.jsonl').write_text(''.join(json.dumps(rows[n])+'\n' for n in ids))
 sources=sorted({rows[n]['source'] for n in ids}|{'observer:'+str(rows[n].get('observation_author') or rows[n]['source']).casefold() for n in ids}|{'duplicate-group:'+rows[n]['duplicate_group'] for n in ids})
 (root/s/'sources.json').write_text(json.dumps(dict(version=1,sources=sources)))
 (root/s/'meta.json').write_text(json.dumps(dict(renderer='frozen-natural',indices=ids,role=s)))
 if s in ('train','validation'):
  td=root/(s+'-tiles');td.mkdir();tiles=[];hh=[];ii=[];samples=[]
  for n in ids:
   origins=set(POS)
   for h in heads[n]:
    if np.isfinite(h).all():
     for dx,dy in ((0,0),(-32,0),(32,0),(0,-24),(0,24)):
      origins.add((int(np.clip(h[0]-96+dx,0,192))&~7,int(np.clip(h[1]-64+dy,0,128))&~7))
   for x,y in sorted(origins):
    th=[];ti=[]
    for h in heads[n]:
     if not np.isfinite(h).all():continue
     cx,cy,side=h;bx=(cx-side/2,cy-side/2,cx+side/2,cy+side/2)
     if x<=bx[0] and y<=bx[1] and bx[2]<x+192 and bx[3]<y+128:th.append([cx-x,cy-y,side])
     elif bx[2]>=x and bx[0]<x+192 and bx[3]>=y and bx[1]<y+128:ti.append([max(0,bx[0]-x),max(0,bx[1]-y),min(192,bx[2]-x),min(128,bx[3]-y)])
    for b in ign[n]:
     if np.isfinite(b).all() and b[2]>x and b[0]<x+192 and b[3]>y and b[1]<y+128:ti.append([max(0,b[0]-x),max(0,b[1]-y),min(192,b[2]-x),min(128,b[3]-y)])
    tiles.append(frames[n,y:y+128,x:x+192]);ph=np.full((8,3),np.nan,np.float32);pi=np.full((8,4),np.nan,np.float32)
    ph[:len(th)]=np.array(th).reshape(-1,3);pi[:len(ti)]=np.array(ti).reshape(-1,4);hh.append(ph);ii.append(pi);samples.append(dict(source=rows[n]['source'],origin=[x,y],frame=n))
  for name,data in [('tiles.npy',tiles),('heads.npy',hh),('ign.npy',ii)]:np.save(td/name,np.array(data))
  (td/'samples.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in samples));(td/'sources.json').write_text((root/s/'sources.json').read_text());(td/'meta.json').write_text(json.dumps(dict(renderer='natural-crops',samples=len(tiles),source_indices=ids)))
(root/'split.json').write_text(json.dumps(dict(reviewed=reviewed,splits=splits,counts={k:v.tolist() for k,v in counts.items()},protocol='User examples forced into training. Observer-grouped photo-disjoint internal development splits; all photos previously exposed. Frozen before tuning.'),indent=2))
print('split counts [positive,negative]',{k:v.tolist() for k,v in counts.items()},flush=True)
# Exact model diagnostics: same head sampled at several scales and crop origins.
layers,gate=zdet.parse_header('tools/z7det/models/bird_dropin.h');diag=[]
for scale in (.75,1.,1.25):
 alltiles=[];coordinates=[]
 for n in reviewed:
  source=Image.fromarray(frames[n]);w,h=round(384*scale),round(256*scale);im=source.resize((w,h),Image.Resampling.LANCZOS);canvas=Image.new('L',(384,256),128);dx,dy=(384-w)//2,(256-h)//2;canvas.paste(im,(dx,dy));arr=np.asarray(canvas)
  head=heads[n][np.isfinite(heads[n,:,0])][0];truth=[head[0]*scale+dx,head[1]*scale+dy,head[2]*scale]
  x0=int(np.clip(truth[0]-96,0,192))&~7;y0=int(np.clip(truth[1]-64,0,128))&~7
  origins=set(POS)|{(int(np.clip(x0+dx,0,192))&~7,int(np.clip(y0+dy,0,128))&~7) for dx in (-16,-8,0,8,16) for dy in (-16,0,16)}
  for x,y in sorted(origins):alltiles.append(arr[y:y+128,x:x+192]);coordinates.append((n,x,y,truth))
 pred=picks(layers,torch.from_numpy(np.stack(alltiles)),bs=64).numpy()
 for p,(n,x,y,truth) in zip(pred,coordinates):
  p[0]+=x;p[1]+=y;hit=bool(np.hypot(p[0]-truth[0],p[1]-truth[1])<=max(4,truth[2]/2));diag.append(dict(frame=n,scale=scale,origin=[x,y],candidate=p.tolist(),correct=hit,accepted=bool(p[3]>=gate)))
(root/'crop-diagnostics.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in diag))
for n in reviewed:
 d=[r for r in diag if r['frame']==n and r['correct']];print('diagnostic',n,'correct crops',len(d),'score range',min((r['candidate'][3] for r in d),default=None),max((r['candidate'][3] for r in d),default=None),flush=True)
