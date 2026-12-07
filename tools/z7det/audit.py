"""Audit generated tiles/frames without modifying them; emit JSON and review sheets."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw


def load_samples(directory, count):
    path = Path(directory) / 'samples.jsonl'
    if not path.exists():
        return [dict(source=str(i)) for i in range(count)], False
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if len(rows) != count or any(not isinstance(r.get('source'), str) or not r['source'] for r in rows):
        raise ValueError('samples.jsonl must contain one nonempty source identity per sample')
    return rows, True


def load_arrays(directory):
    arrays = [np.load(Path(directory)/name, mmap_mode='r') for name in ('tiles.npy','heads.npy','ign.npy')]
    t,h,i = arrays
    if t.dtype != np.uint8 or t.ndim != 3 or t.shape[1:] not in ((128,192),(256,384)):
        raise ValueError('expected uint8 tiles [N,128,192] or frames [N,256,384]')
    if h.ndim != 3 or i.ndim != 3 or h.shape[0] != len(t) or i.shape[0] != len(t) or h.shape[2] != 3 or i.shape[2] != 4:
        raise ValueError('annotation shapes must be [N,K,3] and [N,K,4]')
    return arrays


def audit(directory, out, limit=48):
    t,h,ig = load_arrays(directory)
    samples, provenance = load_samples(directory,len(t))
    out = Path(out); out.mkdir(parents=True, exist_ok=False)
    issues, seen, duplicates = {}, {}, []
    counts = Counter()
    height,width = t.shape[1:]
    for n in range(len(t)):
        flags = []
        for name, rows in [('heads',h[n]),('ignores',ig[n])]:
            valid = np.isfinite(rows).all(1)
            padding = np.isnan(rows).all(1)
            if (~(valid | padding)).any(): flags.append(name+'_invalid_values')
            if valid.all() and len(rows): flags.append(name+'_at_capacity')
        heads = h[n][np.isfinite(h[n]).all(1)]
        ignores = ig[n][np.isfinite(ig[n]).all(1)]
        if len(heads):
            if ((heads[:,0]<0)|(heads[:,0]>=width)|(heads[:,1]<0)|(heads[:,1]>=height)).any(): flags.append('head_center_outside')
            if ((heads[:,2]<4)|(heads[:,2]>103)).any(): flags.append('head_size_outside_model_range')
            if (heads[:,2]<8).any(): flags.append('tiny_head_review')
            if len(np.unique(heads[:,:2],axis=0)) != len(heads): flags.append('duplicate_head_center')
        if len(ignores) and ((ignores[:,2]<=ignores[:,0])|(ignores[:,3]<=ignores[:,1])).any(): flags.append('invalid_ignore_box')
        if not len(heads) and len(ignores): flags.append('ignore_only')
        if samples[n].get('role') == 'positive' and not len(heads): flags.append('positive_source_without_head')
        digest = hashlib.sha256(t[n].tobytes()).hexdigest()
        if digest in seen:
            first = seen[digest]
            duplicates.append([first,n])
            flags.append('identical_pixels')
            if not np.array_equal(h[first],h[n],equal_nan=True) or not np.array_equal(ig[first],ig[n],equal_nan=True): flags.append('identical_pixels_different_labels')
        else: seen[digest]=n
        if flags: issues[str(n)] = sorted(set(flags))
        counts.update(set(flags))
    report = dict(samples=len(t), source_provenance=provenance, sources=len({r['source'] for r in samples}),
                  shape=list(t.shape), label_capacity=h.shape[1], counts=dict(counts), issues=issues,
                  exact_duplicate_pairs=duplicates,
                  limitations=['Missing subjects and semantic label correctness require human review.',
                               'Exact pixel hashes do not detect resized or near-duplicate photos.',
                               'At-capacity is a review flag, not proof of lost annotations.'])
    (out/'audit.json').write_text(json.dumps(report,indent=2)+'\n')
    # Prioritize defects, but always include an unbiased random subset.
    random = np.random.default_rng(0).permutation(len(t)).tolist()
    ranked = sorted(map(int,issues),key=lambda n: (-len(issues[str(n)]),n))
    selected = list(dict.fromkeys(ranked[:limit//2]+random))[:limit]
    for start in range(0,len(selected),24):
        batch = selected[start:start+24]
        sheet = Image.new('RGB',(4*384, ((len(batch)+3)//4)*(256+42)), 'black')
        for j,n in enumerate(batch):
            image = Image.fromarray(np.asarray(t[n])).convert('RGB'); draw=ImageDraw.Draw(image)
            for row in ig[n]:
                if np.isfinite(row).all(): draw.rectangle(tuple(map(float,row)),outline='red') if row[2]>=row[0] and row[3]>=row[1] else None
            for x,y,s in h[n]:
                if np.isfinite([x,y,s]).all() and s>0:
                    draw.rectangle((x-s/2,y-s/2,x+s/2,y+s/2),outline='lime')
            image.thumbnail((384,256))
            x0,y0=(j%4)*384,(j//4)*298
            sheet.paste(image,(x0,y0))
            ImageDraw.Draw(sheet).text((x0+3,y0+257),f'#{n} '+', '.join(issues.get(str(n),['random review']))[:95],fill='white')
        sheet.save(out/f'review-{start//24:03d}.png')
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('data'); ap.add_argument('out'); ap.add_argument('--limit',type=int,default=48)
    a=ap.parse_args()
    if a.limit<1: ap.error('--limit must be positive')
    print(json.dumps(audit(a.data,a.out,a.limit)['counts'],indent=2))


if __name__=='__main__': main()
