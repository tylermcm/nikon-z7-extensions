"""Collect and validate a review-only bird set. No automatic promotion to benchmark.

Commands: candidates CATALOG_JSON OUT_JSONL; fetch CANDIDATES ROOT [--limit N];
report MANIFEST ROOT OUT; export MANIFEST ROOT OUT_JSONL.
"""
import argparse
from collections import Counter
import hashlib
import json
import tempfile
from pathlib import Path
import urllib.request
from urllib.parse import urlparse
import numpy as np
from PIL import Image, ImageOps, ImageDraw


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def write_new(path, rows):
    with Path(path).open('x') as f:
        for row in rows: f.write(json.dumps(row,ensure_ascii=False)+'\n')


def safe_image(root, relative):
    path=(Path(root)/relative).resolve()
    if not path.is_relative_to(Path(root).resolve()): raise ValueError('image escapes review root')
    return path


def candidates(catalog, out):
    data=json.loads(Path(catalog).read_text())
    rows=[]
    for r in data['species']:
        p=r['photo']
        if p['license']!='CC0': continue
        rows.append(dict(source=f"inat-photo:{p['photoId']}",image=f"images/inat-{p['photoId']}.jpg",
            photo_id=p['photoId'], observation_id=p['observationId'],source_url=p['page'],observation_url=p['observation'],
            download_url=p['urlLarge'],author=p['author'],author_url=p['authorUrl'],
            license='CC0-1.0',rights_status='secondary_record_only',
            license_url=p['licenseUrl'],attribution=p['attribution'],
            evidence_url='https://github.com/flychicken067/bird-human-picks/blob/906ab2b9764bd538650afa53707e9e998aa01f69/data/species.json',
            metadata_credit='Bird Human Picks / Ivan (flychicken067), compilation CC BY 4.0',
            species=r['scientificName'],family=r['taxonomy']['family'],
            selection_bias='Index favors identifiable, well-framed single subjects; not a representative test distribution.',
            duplicate_group=f"inat-observation:{p['observationId']}",split='review_only',regions=[],reviews=[]))
    write_new(out,rows)
    return rows


def fetch(manifest, root, limit):
    root=Path(root); (root/'images').mkdir(parents=True,exist_ok=True)
    results=[]
    for row in read_rows(manifest)[:limit]:
        url=row['download_url']; parsed=urlparse(url)
        if parsed.scheme!='https' or parsed.hostname not in {'inaturalist-open-data.s3.amazonaws.com','raw.githubusercontent.com','gitlab.com'}:
            raise ValueError('unapproved download host')
        path=safe_image(root,row['image'])
        if path.exists(): raise FileExistsError(path)
        try:
            with urllib.request.urlopen(url,timeout=25) as response:
                data=response.read(20*1024*1024+1)
                if len(data)>20*1024*1024: raise ValueError('image exceeds 20 MiB limit')
            digest=hashlib.sha256(data).hexdigest()
            if row.get('sha256') and row['sha256']!=digest: raise ValueError('published image hash mismatch')
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as f: f.write(data)
            try:
                with Image.open(path) as image:
                    image.verify()
                with Image.open(path) as image:
                    row.update(width=image.width,height=image.height,exif_orientation=image.getexif().get(274,1))
            except Exception:
                path.unlink(); raise
            row.update(sha256=hashlib.sha256(data).hexdigest(),download_status='downloaded')
        except Exception as error:
            row.update(download_status='failed',download_error=type(error).__name__+': '+str(error))
        results.append(row)
        # A policy/auth failure is not a reason to hammer every URL.
        if row['download_status']=='failed': break
    with tempfile.NamedTemporaryFile(prefix='download-results-',suffix='.jsonl',dir=root,mode='w',delete=False) as log:
        for row in results: log.write(json.dumps(row)+'\n')
    return results


def validate_row(row, root, require_gold=False):
    errors=[]
    required=('source','image','sha256','license','source_url','duplicate_group')
    if any(not row.get(k) for k in required): errors.append('missing provenance')
    try:
        path=safe_image(root,row['image']); data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=row.get('sha256'): errors.append('image hash mismatch')
        with Image.open(path) as im:
            w,h=im.size
            if im.getexif().get(274,1)!=1: errors.append('EXIF orientation must be normalized with labels')
    except (OSError,ValueError,KeyError):
        return errors+['image unavailable or invalid']
    regions=row.get('regions',[])
    for region in regions:
        box=region.get('box',[])
        if region.get('kind') not in ('head','ignore') or len(box)!=4 or not np.isfinite(box).all(): errors.append('invalid region'); continue
        x0,y0,x1,y1=box
        if not(0<=x0<x1<=w and 0<=y0<y1<=h): errors.append('region outside image')
        if region['kind']=='head' and not region.get('pose'): errors.append('head pose missing')
    reviews=row.get('reviews',[])
    if require_gold:
        if row.get('rights_status')!='verified': errors.append('rights not verified')
        if row.get('split') not in ('selection','test'): errors.append('no evaluation assignment')
        if row.get('guide_version')!='bird-head-v1': errors.append('label guide version missing')
        accepted=[r for r in reviews if r.get('decision')=='accept' and r.get('reviewer') and r.get('exhaustive') is True and r.get('annotation_sha256')==annotation_hash(row)]
        if len({r['reviewer'].strip().casefold() for r in accepted})<2: errors.append('two independent reviews of current labels required')
        disputed=any(r.get('decision')=='dispute' and r.get('annotation_sha256')==annotation_hash(row) for r in reviews)
        adjudication=row.get('adjudication',{})
        resolved=(adjudication.get('annotation_sha256')==annotation_hash(row) and bool(adjudication.get('reason')) and bool(adjudication.get('reviewer')) and adjudication.get('reviewer') not in {r.get('reviewer') for r in reviews})
        if disputed and not resolved: errors.append('unresolved dispute')
        if row.get('presence') not in ('positive','negative','ignore'): errors.append('presence missing')
        if row.get('presence')=='positive' and not any(r.get('kind')=='head' for r in regions): errors.append('positive without head')
        if row.get('presence')=='negative' and regions: errors.append('negative contains labels/ignores')
        if row.get('presence')=='ignore' and not any(r.get('kind')=='ignore' for r in regions): errors.append('ignore scene without ignore region')
        if row.get('overlap_audit')!='passed' or not row.get('overlap_report_sha256'): errors.append('training-overlap audit pending')
        if not row.get('rights_evidence_url') or not row.get('rights_checked_by'): errors.append('rights evidence/reviewer missing')
        if row.get('duplicate_review')!='completed': errors.append('duplicate review pending')
    return errors


def annotation_hash(row):
    fields={k:row.get(k) for k in ('source','sha256','regions','presence','guide_version')}
    return hashlib.sha256(json.dumps(fields,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def dhash(image):
    gray=np.asarray(ImageOps.grayscale(image).resize((9,8)))
    return int(''.join('1' if b else '0' for b in (gray[:,1:]>gray[:,:-1]).flat),2)


def report(manifest, root, out):
    rows=read_rows(manifest); out=Path(out); out.mkdir(parents=True,exist_ok=False)
    failures={}; similar=[]; signatures=[]
    for n,row in enumerate(rows):
        failures[row['source']]=validate_row(row,root,True)
        try:
            with Image.open(safe_image(root,row['image'])) as im:
                signature=dhash(im)
                for other,hash_ in signatures:
                    distance=(signature^hash_).bit_count()
                    if distance<=5: similar.append(dict(a=other,b=row['source'],distance=distance,action='manual review; never auto-merge'))
                signatures.append((row['source'],signature))
        except OSError: pass
    summary=dict(eligibility_scope='Per-record gates; export additionally checks cross-record split leakage.',records=len(rows),downloaded=sum(safe_image(root,r['image']).exists() for r in rows),
        gold_eligible=sum(not errors for errors in failures.values()),
        families=dict(Counter(r.get('family','unknown') for r in rows)),
        errors=failures,perceptual_duplicate_candidates=similar,
        limitations=['dHash is a candidate screen; it can miss crops/rotations and confuse similar backgrounds.',
                     'Eligibility checks cannot verify reviewer independence or annotation truth.'])
    (out/'status.json').write_text(json.dumps(summary,indent=2)+'\n')
    local=[r for r in rows if safe_image(root,r['image']).exists()]
    for start in range(0,len(local),12):
        batch=local[start:start+12]; sheet=Image.new('RGB',(4*384,((len(batch)+3)//4)*300),'#222')
        for j,r in enumerate(batch):
            with Image.open(safe_image(root,r['image'])) as im:
                im=im.convert('RGB'); draw=ImageDraw.Draw(im)
                for region in r.get('regions',[]):
                    draw.rectangle(region['box'],outline='lime' if region['kind']=='head' else 'red',width=3)
                im.thumbnail((384,256)); x,y=(j%4)*384,(j//4)*300; sheet.paste(im,(x,y))
                ImageDraw.Draw(sheet).text((x+3,y+258),r['source']+'\n'+r.get('species','')[:48],fill='white')
        sheet.save(out/f'contact-{start//12:03d}.png')
    return summary


def export(manifest,root,out,split=None):
    rows=read_rows(manifest); converted=[]; groups={}; ids=set(); hashes={}
    for row in rows:
        errors=validate_row(row,root,True)
        if errors: raise ValueError(row['source']+': '+', '.join(errors))
        if row['source'] in ids: raise ValueError('duplicate source ID')
        ids.add(row['source'])
        group=row['duplicate_group']
        if group in groups and groups[group]!=row['split']: raise ValueError('duplicate group crosses evaluation splits')
        groups[group]=row['split']
        if row['sha256'] in hashes and hashes[row['sha256']]!=row['split']: raise ValueError('identical image crosses splits')
        hashes[row['sha256']]=row['split']
        heads=[]; ignores=[]; poses=[]
        for region in row['regions']:
            x0,y0,x1,y1=region['box']
            if region['kind']=='head':
                heads.append([(x0+x1)/2,(y0+y1)/2,max(x1-x0,y1-y0)]); poses.append(region['pose'])
            else: ignores.append(region['box'])
        converted.append(dict(image=row['image'],source=row['source'],heads=heads,ignore=ignores,
                              species=row.get('species','unknown'),pose=poses[0] if len(set(poses))==1 else 'mixed' if poses else 'none',
                              split=row['split'],duplicate_group=group,annotation_sha256=annotation_hash(row)))
    if split is None and len({r['split'] for r in converted})>1:
        raise ValueError('mixed splits; explicitly choose --split selection or test')
    if split is not None: converted=[r for r in converted if r['split']==split]
    if not converted: raise ValueError('no eligible images in selected split')
    write_new(out,converted)
    return converted


def record_review(manifest, source, reviewer, out, decision, exhaustive=False):
    if not reviewer.strip(): raise ValueError('reviewer ID required')
    rows=read_rows(manifest); found=False
    for row in rows:
        if row['source']==source:
            found=True
            row.setdefault('reviews',[]).append(dict(reviewer=reviewer,decision=decision,
                exhaustive=exhaustive,annotation_sha256=annotation_hash(row)))
    if not found: raise ValueError('source not found')
    write_new(out,rows)


def main():
    ap=argparse.ArgumentParser(description=__doc__); sub=ap.add_subparsers(dest='cmd',required=True)
    p=sub.add_parser('candidates'); p.add_argument('catalog'); p.add_argument('out')
    p=sub.add_parser('fetch'); p.add_argument('manifest'); p.add_argument('root'); p.add_argument('--limit',type=int,default=24)
    for name in ('report','export'):
        p=sub.add_parser(name); p.add_argument('manifest'); p.add_argument('root'); p.add_argument('out')
        if name=='export': p.add_argument('--split',choices=['selection','test'])
    p=sub.add_parser('record-review'); p.add_argument('manifest'); p.add_argument('source'); p.add_argument('reviewer'); p.add_argument('out'); p.add_argument('--decision',choices=['accept','dispute'],required=True); p.add_argument('--exhaustive',action='store_true')
    a=ap.parse_args()
    if a.cmd=='record-review': record_review(a.manifest,a.source,a.reviewer,a.out,a.decision,a.exhaustive)
    elif a.cmd=='candidates': print(len(candidates(a.catalog,a.out)))
    elif a.cmd=='fetch': print(json.dumps(fetch(a.manifest,a.root,a.limit),indent=2))
    elif a.cmd=='report': print(json.dumps({k:v for k,v in report(a.manifest,a.root,a.out).items() if k in ('records','downloaded','gold_eligible')},indent=2))
    else: print(len(export(a.manifest,a.root,a.out,a.split)))


if __name__=='__main__': main()
