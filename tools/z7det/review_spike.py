"""Render frozen spike results as contact sheets, a PDF and offline review HTML."""
import argparse
import base64
import html
from io import BytesIO
import json
import math
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont

MODELS={'our_direct':'Our trained model','upstream_cascade':'Upstream cascade','proposal_our_head':'Proposal + our model'}
BG='#101923';FG='#e7edf5';CYAN='#00e5ff';AMBER='#ffb347'
FONT='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'

def font(n):return ImageFont.truetype(FONT,n)

def status(row,model):
    o=row['outcomes'][model]
    if not o.get('labeled',True):return 'unlabeled'
    if o['positive']:return 'correct' if o['correct'] else 'wrong lock' if o['accepted'] else 'miss'
    if o['negative']:return 'false lock' if o['accepted'] else 'rejected negative'
    return 'ignore only'

def candidate(row,model):
    if model=='our_direct':return max(row['direct_candidates'],key=lambda p:p[3])
    if model=='proposal_our_head':return row['hybrid_candidate']
    h,s=row['stages']['head'],row['stages']['small']
    return h if h[3]>=row['stages']['gates'][1] else s if s[2]>0 else h

def dashed(draw,box,color):
    x0,y0,x1,y1=map(int,box)
    for x in range(x0,x1,8):
        draw.line((x,y0,min(x+4,x1),y0),fill=color,width=2);draw.line((x,y1,min(x+4,x1),y1),fill=color,width=2)
    for y in range(y0,y1,8):
        draw.line((x0,y,x0,min(y+4,y1)),fill=color,width=2);draw.line((x1,y,x1,min(y+4,y1)),fill=color,width=2)

def picture(image,sample,row,model):
    im=image.copy();d=ImageDraw.Draw(im)
    for b in sample.get('head_boxes',[]):
        d.rectangle(b,outline='black',width=4);d.rectangle(b,outline='white',width=2)
    for b in sample.get('ignore',[]):dashed(d,b,'#b994ff')
    p=row['predictions'][model];accepted=p is not None
    if p is None:p=candidate(row,model)
    if p and p[2]>0:
        x,y,s,_=p;b=(x-s/2,y-s/2,x+s/2,y+s/2)
        if accepted:
            d.rectangle(b,outline='black',width=4);d.rectangle(b,outline=CYAN,width=2)
            d.line((x-6,y,x+6,y),fill=CYAN,width=2);d.line((x,y-6,x,y+6),fill=CYAN,width=2)
        else:dashed(d,b,AMBER)
    return im

def tile(image,sample,row,model):
    im=Image.new('RGB',(384,336),BG);d=ImageDraw.Draw(im)
    d.text((8,5),f"#{row['frame']}  {status(row,model).upper()}",font=font(17),fill=FG)
    d.text((8,28),sample.get('species','Unknown'),font=font(13),fill=FG)
    im.paste(picture(image,sample,row,model),(0,48))
    p=row['predictions'][model] or candidate(row,model)
    detail=f"{'Accepted' if row['predictions'][model] else 'Diagnostic only'} score {p[3]}" if p else 'No candidate'
    d.text((8,308),detail,font=font(13),fill=CYAN if row['predictions'][model] else AMBER)
    return im

def make_sheet(ids,images,samples,rows,title,out):
    cols=min(4,len(ids));nrows=math.ceil(len(ids)/cols)
    im=Image.new('RGB',(cols*384,94+nrows*336),BG);d=ImageDraw.Draw(im)
    d.text((12,10),title,font=font(25),fill=FG)
    d.text((12,44),'WHITE: provisional head label | CYAN: accepted detection',font=font(15),fill=FG)
    d.text((12,66),'AMBER dashed: best rejected candidate (not a detection)',font=font(15),fill=AMBER)
    for j,n in enumerate(ids):im.paste(tile(images[n],samples[n],rows[n],'our_direct'),(j%cols*384,94+j//cols*336))
    im.save(out)

def build(manifest,predictions,root,out):
    samples=[json.loads(l) for l in Path(manifest).read_text().splitlines()]
    rows=[json.loads(l) for l in Path(predictions).read_text().splitlines()]
    if len(samples)!=len(rows) or any(s['source']!=r['source'] or n!=r['frame'] for n,(s,r) in enumerate(zip(samples,rows))):raise ValueError('source/order mismatch')
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    images={}
    for n,s in enumerate(samples):
        path=(Path(root)/s['image']).resolve()
        if not path.is_relative_to(Path(root).resolve()):raise ValueError('image escapes root')
        with Image.open(path) as im:images[n]=im.convert('RGB')
        if images[n].size!=(384,256):raise ValueError('expected normalized 384x256 image')
    groups={k:[n for n,r in enumerate(rows) if status(r,'our_direct')==k] for k in ['correct','miss','wrong lock','false lock']}
    make_sheet(groups['correct'],images,samples,rows,f"Our model: all {len(groups['correct'])} correct detections",out/'correct.png')
    # Split long miss sheet to preserve usable image sizes in chat.
    for page,start in enumerate(range(0,len(groups['miss']),14),1):
        ids=groups['miss'][start:start+14]
        make_sheet(ids,images,samples,rows,f"Our model: no accepted locks {start+1}-{start+len(ids)} of {len(groups['miss'])}",out/f'misses-{page}.png')
    make_sheet(groups['wrong lock']+groups['false lock'],images,samples,rows,f"Our model: {len(groups['wrong lock'])} wrong locks + {len(groups['false lock'])} false locks",out/'wrong-locks.png')
    pages=[]
    relevant=[n for n,r in enumerate(rows) if r['outcomes']['our_direct']['positive'] or any(status(r,m)=='false lock' for m in MODELS)]
    for n in relevant:
        page=Image.new('RGB',(1152,450),BG);d=ImageDraw.Draw(page)
        d.text((12,8),f"Frame #{n}: {samples[n]['species']}",font=font(22),fill=FG)
        d.text((12,40),'White: provisional label | Cyan: accepted | Amber dashed: diagnostic, not accepted',font=font(16),fill=FG)
        for col,model in enumerate(MODELS):
            d.text((col*384+8,72),MODELS[model],font=font(17),fill=FG)
            page.paste(tile(images[n],samples[n],rows[n],model),(col*384,100))
        pages.append(page)
    pages[0].save(out/'comparison.pdf',save_all=True,append_images=pages[1:],resolution=110)
    data=[]
    for n,r in enumerate(rows):
        if not r['outcomes']['our_direct'].get('labeled',True):continue
        buf=BytesIO();images[n].save(buf,format='JPEG',quality=92)
        data.append(dict(sample=samples[n],row=r,image='data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()))
    template=Path(__file__).with_name('review_spike.html').read_text()
    payload=json.dumps(data).replace('<','\\u003c')
    (out/'review.html').write_text(template.replace('__DATA__',payload))
    (out/'index.json').write_text(json.dumps(dict(groups=groups,comparison_pdf_pages=len(pages),gallery_labeled_frames=len(data)),indent=2)+'\n')
    return dict(groups={k:len(v) for k,v in groups.items()},comparison_pages=len(pages),gallery_frames=len(data))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('manifest','predictions','root','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();print(json.dumps(build(a.manifest,a.predictions,a.root,a.out),indent=2))
