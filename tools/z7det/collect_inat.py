"""Download catalogued CC0 iNaturalist photos after fresh API license checks.

Preserves source bytes, API evidence, checksums and failures. Does not create
head ground truth or promote photos to a benchmark. Never downloads non-CC0.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import time
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from PIL import Image


def fetch(url):
    # Bounded retries; respect service rate limits without a busy retry loop.
    for attempt in range(3):
        try:
            with urlopen(Request(url,headers={'User-Agent':'z7det-research/1.0'}),timeout=40) as response:
                return response.read()
        except Exception as e:
            if attempt==2:raise
            retry=getattr(e,'headers',{}).get('Retry-After','')
            delay=min(60,max(2**attempt,int(retry))) if retry.isdigit() else 2**attempt
            time.sleep(delay)


def run(catalog,out):
    rows=[json.loads(line) for line in Path(catalog).read_text().splitlines()]
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    (out/'images').mkdir();(out/'evidence').mkdir()
    observations={};ids=sorted({int(r['observation_id']) for r in rows})
    for start in range(0,len(ids),20):
        chunk=ids[start:start+20]
        payload=fetch('https://api.inaturalist.org/v1/observations/'+','.join(map(str,chunk)))
        (out/'evidence'/f'observations-{start:04}.json').write_bytes(payload)
        for obs in json.loads(payload)['results']:observations[obs['id']]=obs
    def download(row):
        try:
            obs=observations.get(int(row['observation_id']))
            if obs is None:raise ValueError('observation absent from fresh API results')
            photo=next((p for p in obs['photos'] if p['id']==int(row['photo_id'])),None)
            if photo is None or photo.get('license_code')!='cc0' or photo.get('hidden') or photo.get('flags'):
                raise ValueError('photo missing, hidden, flagged, or not currently CC0')
            # Verify the host and photo identity; never follow catalogue URLs blindly.
            parsed=urlparse(photo['url'])
            if parsed.scheme!='https' or parsed.netloc!='inaturalist-open-data.s3.amazonaws.com' or not parsed.path.startswith(f"/photos/{photo['id']}/"):
                raise ValueError('unexpected photo source URL')
            extension=parsed.path.rsplit('.',1)[-1]
            if extension not in ('jpg','jpeg','png'):raise ValueError('unexpected image extension')
            url=f"https://inaturalist-open-data.s3.amazonaws.com/photos/{photo['id']}/large.{extension}"
            raw=fetch(url)
            with Image.open(BytesIO(raw)) as im:im.verify()
            relative=f"images/inat-{photo['id']}.{extension}";(out/relative).write_bytes(raw)
            user=obs.get('user',{})
            return dict(row,image=relative,download_url=url,image_sha256=hashlib.sha256(raw).hexdigest(),
                        rights_status='fresh_api_cc0',api_license_code=photo['license_code'],
                        observation_author=user.get('name') or user.get('login'),
                        photo_attribution=photo.get('attribution'),
                        rights_checked_at=datetime.now(timezone.utc).isoformat(),
                        annotations_status='unlabeled',reviews=[])
        except Exception as e:return dict(source=row['source'],error=f'{type(e).__name__}: {e}')
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(download,rows))
    good=[r for r in results if 'error' not in r];bad=[r for r in results if 'error' in r]
    for name,data in [('downloaded.jsonl',good),('failures.jsonl',bad)]:
        (out/name).write_text(''.join(json.dumps(r)+'\n' for r in data))
    report=dict(catalog_sha256=hashlib.sha256(Path(catalog).read_bytes()).hexdigest(),
                requested=len(rows),downloaded=len(good),failed=len(bad),
                families=len({r['family'] for r in good if r.get('family')}),
                unique_image_sha256=len({r['image_sha256'] for r in good}),
                limitations=['Fresh API license evidence does not certify ownership or head annotations.',
                             'Curated identifiable birds are not a representative AF test distribution.'])
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('catalog',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args();print(json.dumps(run(a.catalog,a.out),indent=2))
