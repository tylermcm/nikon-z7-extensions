"""Render every user-reviewed training case before/after confidence tuning."""
import argparse
import json
from pathlib import Path
from PIL import Image,ImageDraw
from review_spike import picture,font,BG,FG,CYAN,AMBER


def build(run,root,manifest,out):
    run=Path(run);report=json.loads((run/'evaluation.json').read_text())
    samples=[json.loads(l) for l in Path(manifest).read_text().splitlines()]
    selected=report['selected'];models=[('released','Original model'),(selected,'Confidence-only (selected)'),('full-seed0','Full-network control')]
    if selected=='full-seed0':models=[('released','Original model'),('seed0','Confidence-only seed 0'),('full-seed0','Full-network (selected)')]
    data={key:{r['frame']:r for r in report['reviewed_predictions'][key]} for key,_ in models}
    ids=json.loads((run/'split.json').read_text())['reviewed'];out=Path(out);out.mkdir(parents=True,exist_ok=False)
    pages=[];records=[]
    for start in range(0,len(ids),4):
        part=ids[start:start+4];page=Image.new('RGB',(1152,132+len(part)*320),BG);d=ImageDraw.Draw(page)
        d.text((12,10),'User-reviewed examples: before / after training',font=font(25),fill=FG)
        d.text((12,48),'All columns use gate -250. These 11 photos were used in training.',font=font(16),fill=FG)
        d.text((12,72),'WHITE = our reference label | AMBER dashed = REJECTED model candidate',font=font(16),fill=AMBER)
        d.text((12,96),'CYAN = ACCEPTED model prediction. Candidate score is not a probability.',font=font(16),fill=CYAN)
        for row,n in enumerate(part):
            sample=samples[n]
            with Image.open(Path(root)/sample['image']) as im:image=im.convert('RGB')
            for col,(key,label) in enumerate(models):
                x=col*384;y=132+row*320;r=data[key][n]
                passing=[p for p in r['candidates'] if p[2]>0 and p[3]>=-250]
                p=passing[0] if passing else max(r['candidates'],key=lambda p:p[3])
                # Reuse the exact overlay implementation with a single candidate.
                record=dict(predictions={'our_direct':p if passing else None},direct_candidates=[p])
                overlay=picture(image,sample,record,'our_direct')
                d.text((x+8,y+2),f'#{n} | {label}',font=font(16),fill=FG)
                page.paste(overlay,(x,y+29))
                d.text((x+8,y+289),f"{'ACCEPTED' if passing else 'REJECTED'} | score {p[3]}",font=font(16),fill=CYAN if passing else AMBER)
                records.append(dict(frame=n,variant=key,gate=-250,accepted=bool(passing),shown_candidate=p))
        page.save(out/f'comparison-{len(pages)+1}.jpg',quality=95,subsampling=0);pages.append(page)
    pages[0].save(out/'all-reviewed-examples.pdf',save_all=True,append_images=pages[1:],resolution=110)
    (out/'shown-predictions.json').write_text(json.dumps(records,indent=2)+'\n')
    return dict(reviewed_frames=ids,pages=len(pages),gate=-250)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--root',type=Path,default=Path('.private/bird-spike-corpus-01'));p.add_argument('--manifest',type=Path,default=Path('tools/z7det/review/larger-spike-manifest.jsonl'))
    a=p.parse_args();print(json.dumps(build(a.run,a.root,a.manifest,a.out),indent=2))
