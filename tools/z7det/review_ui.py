"""Generate an offline annotation page beside a review set's images."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlparse
from reviewset import read_rows, safe_image


def build(manifest,root,out,blank=False):
    root=Path(root).resolve(); out=Path(out).resolve()
    if out.parent!=root: raise ValueError('place HTML directly in image root so relative images resolve')
    rows=read_rows(manifest)
    if not rows: raise ValueError('empty review manifest')
    for row in rows:
        if blank:
            row.update(regions=[],reviews=[],presence='unreviewed',notes='',review_draft={})
        safe_image(root,row['image'])
        if urlparse(row['source_url']).scheme!='https': raise ValueError('source links must use HTTPS')
    text=Path(__file__).with_name('review').joinpath('annotator.html').read_text()
    text=text.replace('__MANIFEST__',json.dumps(rows,ensure_ascii=True).replace('<','\\u003c'))
    with out.open('x') as f: f.write(text)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('manifest','root','out'): p.add_argument(name)
    p.add_argument('--blank',action='store_true',help='Hide existing labels/notes for independent annotation')
    a=p.parse_args(); build(a.manifest,a.root,a.out,a.blank)
