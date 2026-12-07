"""Compare independent head-box proposals; matching aids review, never approves it."""
import argparse
import json
from pathlib import Path
import numpy as np
from reviewset import read_rows


def assignment(cost):
    """Minimum-cost square assignment (Hungarian algorithm)."""
    n=len(cost); u=np.zeros(n+1); v=np.zeros(n+1); p=np.zeros(n+1,dtype=int); way=np.zeros(n+1,dtype=int)
    for i in range(1,n+1):
        p[0]=i; j0=0; mins=np.full(n+1,np.inf); used=np.zeros(n+1,bool)
        while True:
            used[j0]=True; i0=p[j0]; delta=np.inf; j1=0
            for j in range(1,n+1):
                if not used[j]:
                    cur=cost[i0-1,j-1]-u[i0]-v[j]
                    if cur<mins[j]: mins[j]=cur; way[j]=j0
                    if mins[j]<delta: delta=mins[j]; j1=j
            for j in range(n+1):
                if used[j]: u[p[j]]+=delta; v[j]-=delta
                else: mins[j]-=delta
            j0=j1
            if p[j0]==0: break
        while True:
            j1=way[j0]; p[j0]=p[j1]; j0=j1
            if j0==0: break
    return [(p[j]-1,j-1) for j in range(1,n+1)]


def compare(left,right):
    if left['source']!=right['source'] or left.get('sha256')!=right.get('sha256') or not left.get('sha256'):
        raise ValueError('agreement requires the same source and image byte hash')
    a=[r['box'] for r in left['regions'] if r['kind']=='head']; b=[r['box'] for r in right['regions'] if r['kind']=='head']
    na,nb=len(a),len(b); cost=np.zeros((na+nb,na+nb)); cost[:na,:nb]=1e6; cost[:na,nb:]=1; cost[na:,:nb]=1
    distances={}
    for i,x in enumerate(a):
        for j,y in enumerate(b):
            x=np.array(x,float); y=np.array(y,float)
            if not np.isfinite(x).all() or not np.isfinite(y).all() or min(*(x[2:]-x[:2]),*(y[2:]-y[:2]))<=0: raise ValueError('invalid box')
            side=(max(x[2:]-x[:2])+max(y[2:]-y[:2]))/2
            distance=float(np.linalg.norm((x[:2]+x[2:]-y[:2]-y[2:])/2)/side)
            distances[i,j]=distance
            if distance<=.5: cost[i,j]=distance
    matches=[]
    for i,j in assignment(cost):
        if i>=na or j>=nb or cost[i,j]>=1e6: continue
        x=np.array(a[i]); y=np.array(b[j]); overlap=np.maximum(0,np.minimum(x[2:],y[2:])-np.maximum(x[:2],y[:2])).prod()
        area=(x[2:]-x[:2]).prod()+(y[2:]-y[:2]).prod()-overlap
        ratio=float(max(y[2:]-y[:2])/max(x[2:]-x[:2])); iou=float(overlap/area)
        matches.append(dict(a=i,b=j,center_distance=distances[i,j],side_ratio=ratio,iou=iou,
                            adjudicate=bool(distances[i,j]>.15 or not .8<=ratio<=1.25 or iou<.6)))
    return dict(source=left['source'],heads_a=na,heads_b=nb,matches=matches,
        unmatched_a=sorted(set(range(na))-{r['a'] for r in matches}),
        unmatched_b=sorted(set(range(nb))-{r['b'] for r in matches}),
        presence_disagreement=left.get('presence')!=right.get('presence'),
        ignore_proposals_differ=[r for r in left['regions'] if r['kind']=='ignore']!=[r for r in right['regions'] if r['kind']=='ignore'])


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('a');p.add_argument('b');p.add_argument('out');a=p.parse_args()
    left={r['source']:r for r in read_rows(a.a)}; right={r['source']:r for r in read_rows(a.b)}
    if left.keys()!=right.keys(): raise ValueError('review manifests must cover the same sources')
    results=[compare(left[k],right[k]) for k in sorted(left)]
    with Path(a.out).open('x') as f: json.dump(results,f,indent=2)


if __name__=='__main__': main()
