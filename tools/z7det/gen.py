"""Training-tile generator for the Z7 subject detector.

Every sample is one 192x128 8-bit grayscale tile (the detector's input window
on the camera's 384x256 face frame) plus head labels in tile pixels:
heads [K,3] = (cx, cy, side), ignore boxes [K,4] = (x0, y0, x1, y1).

Sources (head center + side per subject, in source pixels):
  bird    CUB-200-2011 part locations (crown, forehead, eyes, nape, throat)
  person  COCO 2017 person keypoints (nose, eyes, ears, shoulders)
  animal  AP-10K (eyes, nose, neck), 54 mammal species
Negatives and backgrounds: COCO 2017 images with none of the target class.

Tiles are made by scaling the source so a chosen head lands at a log-uniform
side in [5, 96] px, at a uniform position, pasted over a random background
crop (so pasted-edge cues appear in negatives too).

usage: gen.py KIND SPLIT OUT_DIR [--per N] [--neg N] [--workers N]
"""
import argparse, json, math, os, sys, time
import numpy as np
import cv2
from multiprocessing import Pool
from provenance import partition_paths, source_id, fold_paths

cv2.setNumThreads(1)
ROOT = os.path.expanduser('~/z7det/data')
TW, TH, K = 192, 128, 8
SMIN, SMAX = 5.0, 96.0
ANIMAL_CATS = set(range(16, 26))          # COCO: bird..giraffe


# --------------------------------------------------------------- records
def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def cub_records(split):
    d = os.path.join(ROOT, 'cub/CUB_200_2011')
    paths = dict(l.split() for l in open(os.path.join(d, 'images.txt')))
    is_train = {a: b == '1' for a, b in (l.split() for l in open(os.path.join(d, 'train_test_split.txt')))}
    parts = {}
    for l in open(os.path.join(d, 'parts/part_locs.txt')):
        i, p, x, y, v = l.split()
        if v == '1':
            parts.setdefault(i, {})[int(p)] = (float(x) - 1, float(y) - 1)
    boxes = {l.split()[0]: [float(v) for v in l.split()[1:]] for l in open(os.path.join(d, 'bounding_boxes.txt'))}
    recs = []
    for i, rel in paths.items():
        if is_train[i] != (split == 'train'):
            continue
        P = parts.get(i, {})
        core = [P[p] for p in (5, 6, 7, 10, 11, 15) if p in P]
        x, y, w, h = boxes[i]
        if len(core) >= 2:
            c = (sum(q[0] for q in core) / len(core), sum(q[1] for q in core) / len(core))
            span = max(dist(a, b) for a in core for b in core)
            pts = core + ([P[2]] if 2 in P else [])
            side = max(1.25 * span, 0.6 * max(dist(c, q) for q in pts) * 2 * 0.8)
            recs.append((os.path.join(d, 'images', rel), [(c[0], c[1], side)], []))
        else:
            recs.append((os.path.join(d, 'images', rel), [], [(x, y, x + w, y + h)]))
    return [r for r in recs if r[1]]


def person_head(kp, box):
    P = {i: (kp[3 * i], kp[3 * i + 1]) for i in range(7) if kp[3 * i + 2] > 0}
    face = [i for i in range(5) if i in P]
    x, y, w, h = box
    if not face:
        return None, (x, y, x + w, y + 0.4 * h)
    if 3 in P and 4 in P:
        c = ((P[3][0] + P[4][0]) / 2, (P[3][1] + P[4][1]) / 2)
    else:
        c = (sum(P[i][0] for i in face) / len(face), sum(P[i][1] for i in face) / len(face))
    est = []
    if 3 in P and 4 in P: est.append(1.43 * dist(P[3], P[4]))
    if 1 in P and 2 in P: est.append(3.2 * dist(P[1], P[2]))
    for e in (3, 4):
        if e in P and 0 in P: est.append(1.74 * dist(P[0], P[e]))
    for e, a in ((1, 3), (2, 4)):
        if e in P and a in P: est.append(2.5 * dist(P[e], P[a]))
    if 5 in P and 6 in P: est.append(0.53 * dist(P[5], P[6]))
    est.sort(reverse=True)
    if len(est) >= 3:
        est = est[1:]
    if not est or max(est) < 1:
        s = 0.5 * min(w, h)
        return None, (c[0] - s, c[1] - s, c[0] + s, c[1] + s)
    return (c[0], c[1], max(est)), None


def coco_person_records(split):
    js = json.load(open(os.path.join(ROOT, 'coco/annotations/person_keypoints_%s2017.json' % split)))
    imgs = {im['id']: im for im in js['images']}
    by = {}
    for a in js['annotations']:
        by.setdefault(a['image_id'], []).append(a)
    recs = []
    for iid, anns in by.items():
        heads, ign = [], []
        for a in anns:
            x, y, w, h = a['bbox']
            if a['iscrowd'] or a['num_keypoints'] == 0:
                ign.append((x, y, x + w, y + h))
                continue
            hd, ig = person_head(a['keypoints'], a['bbox'])
            if hd: heads.append(hd)
            if ig: ign.append(ig)
        if heads:
            recs.append((os.path.join(ROOT, 'coco/%s2017' % split, imgs[iid]['file_name']), heads, ign))
    return recs


def ap10k_records(split):
    d = os.path.join(ROOT, 'ap10k/ap10k-pose')
    recs = []
    for f in sorted(os.listdir(os.path.join(d, 'labels', split))):
        rows = [[float(v) for v in l.split()] for l in open(os.path.join(d, 'labels', split, f)) if l.strip()]
        recs.append((os.path.join(d, 'images', split, f[:-4] + '.jpg'), ('ap10k', rows), []))
    return recs


def pets_records(split, size_factor=0.8):
    """Oxford-IIIT Pet head boxes (cats and dogs); 90/10 split of the annotated trainval set."""
    import re
    d = os.path.join(ROOT, 'pets')
    xd = os.path.join(d, 'annotations/xmls')
    if not os.path.isdir(xd):
        return []
    recs = []
    for f in sorted(os.listdir(xd)):
        h = sum(map(ord, f)) % 10
        if (h == 0) != (split == 'val'):
            continue
        t = open(os.path.join(xd, f)).read()
        heads = []
        for m in re.finditer(r'<bndbox>\s*<xmin>([\d.]+)</xmin>\s*<ymin>([\d.]+)</ymin>\s*<xmax>([\d.]+)</xmax>\s*<ymax>([\d.]+)</ymax>', t):
            x0, y0, x1, y1 = map(float, m.groups())
            heads.append(((x0 + x1) / 2, (y0 + y1) / 2, size_factor * math.sqrt((x1 - x0) * (y1 - y0))))
        img = os.path.join(d, 'images', f[:-4] + '.jpg')
        if heads and os.path.exists(img):
            recs.append((img, heads, []))
    return recs


def animal_head(r, W, H):
    cx, cy, w, h = r[1] * W, r[2] * H, r[3] * W, r[4] * H
    kp = r[5:]
    P = {i: (kp[3 * i] * W, kp[3 * i + 1] * H) for i in range(4) if kp[3 * i + 2] > 0}
    box = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
    E = [P[i] for i in (0, 1) if i in P]
    if not E or (len(E) == 1 and 2 not in P):
        return None, box
    em = (sum(e[0] for e in E) / len(E), sum(e[1] for e in E) / len(E))
    c = (em[0] + 0.3 * (P[2][0] - em[0]), em[1] + 0.3 * (P[2][1] - em[1])) if 2 in P else em
    est = []
    if len(E) == 2: est.append(2.0 * dist(E[0], E[1]))
    if 2 in P: est.append(1.5 * dist(em, P[2]))
    if 3 in P: est.append(0.5 * dist(em, P[3]))
    if not est or max(est) < 1:
        return None, box
    return (c[0], c[1], max(est)), None


def negative_paths(split, kind):
    js = json.load(open(os.path.join(ROOT, 'coco/annotations/instances_%s2017.json' % split)))
    excl = {'bird': {16}, 'person': {1}, 'animal': ANIMAL_CATS}[kind]
    bad = {a['image_id'] for a in js['annotations'] if a['category_id'] in excl}
    return sorted(os.path.join(ROOT, 'coco/%s2017' % split, im['file_name']) for im in js['images'] if im['id'] not in bad)


# --------------------------------------------------------------- tiling
def gray(path):
    im = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if im is None:
        raise IOError(path)
    return im


class Backgrounds:
    def __init__(self, paths, rng, n=64):
        self.paths, self.rng, self.pool = paths, rng, []
        for _ in range(n):
            self.add()

    def add(self):
        im = gray(self.paths[self.rng.integers(len(self.paths))])
        s = 480.0 / max(im.shape)
        if s < 1:
            im = cv2.resize(im, (round(im.shape[1] * s), round(im.shape[0] * s)), interpolation=cv2.INTER_AREA)
        self.pool.append(im)

    def tile(self):
        rng = self.rng
        if rng.random() < 0.05:
            self.pool[rng.integers(len(self.pool))] = self.pool[-1]
            self.pool.pop()
            self.add()
        im = self.pool[rng.integers(len(self.pool))]
        h, w = im.shape
        f = max(TW / w, TH / h) * math.exp(rng.uniform(0, math.log(3)))
        rw, rh = max(TW, round(w * f)), max(TH, round(h * f))
        r = cv2.resize(im, (rw, rh), interpolation=cv2.INTER_LINEAR)
        x, y = rng.integers(rw - TW + 1), rng.integers(rh - TH + 1)
        t = r[y:y + TH, x:x + TW].copy()
        if rng.random() < 0.5:
            t = t[:, ::-1].copy()
        return t


def paste(tile, img, f, ox, oy):
    """Scale img by f and place so source (0,0) maps to tile (ox, oy).
    Returns mapping (fx, fy, tx0, ty0, sx0, sy0): tile = t0 + (src - s0) * f."""
    H, W = img.shape
    x0, x1 = max(0, math.floor(-ox / f)), min(W, math.ceil((TW - ox) / f))
    y0, y1 = max(0, math.floor(-oy / f)), min(H, math.ceil((TH - oy) / f))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None
    dw, dh = max(1, round((x1 - x0) * f)), max(1, round((y1 - y0) * f))
    r = cv2.resize(img[y0:y1, x0:x1], (dw, dh), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
    fx, fy = dw / (x1 - x0), dh / (y1 - y0)
    tx, ty = round(ox + x0 * f), round(oy + y0 * f)
    a0, b0 = max(0, tx), max(0, ty)
    a1, b1 = min(TW, tx + dw), min(TH, ty + dh)
    if a1 <= a0 or b1 <= b0:
        return None
    tile[b0:b1, a0:a1] = r[b0 - ty:b1 - ty, a0 - tx:a1 - tx]
    return fx, fy, tx, ty, x0, y0


def make_positive(img, heads, ign, rng, bg):
    a = heads[rng.integers(len(heads))]
    st = math.exp(rng.uniform(math.log(SMIN), math.log(SMAX)))
    f = min(st / a[2], 2.0)
    px, py = rng.uniform(2, TW - 2), rng.uniform(2, TH - 2)
    tile = bg.tile()
    m = paste(tile, img, f, px - a[0] * f, py - a[1] * f)
    if m is None:
        return None
    fx, fy, tx, ty, sx, sy = m
    H = []
    I = []
    for (cx, cy, s) in heads:
        x, y, ss = tx + (cx - sx) * fx, ty + (cy - sy) * fy, s * (fx + fy) / 2
        if 0 <= x < TW and 0 <= y < TH:
            if 4.0 <= ss <= 103.0:
                H.append((x, y, ss))
            else:
                h2 = max(ss, 4) / 2
                I.append((x - h2, y - h2, x + h2, y + h2))
    for (x0, y0, x1, y1) in ign:
        I.append((tx + (x0 - sx) * fx, ty + (y0 - sy) * fy, tx + (x1 - sx) * fx, ty + (y1 - sy) * fy))
    I = [b for b in I if b[2] > 0 and b[3] > 0 and b[0] < TW and b[1] < TH]
    if not H:
        return None
    return tile, H, I


def make_negative(img, rng, bg):
    f = math.exp(rng.uniform(math.log(0.12), math.log(1.5)))
    H, W = img.shape
    ox = rng.uniform(min(0, TW - W * f) - 0.3 * TW, max(0, TW - W * f) + 0.3 * TW) if W * f > TW else rng.uniform(-0.3 * W * f, TW - 0.7 * W * f)
    oy = rng.uniform(min(0, TH - H * f) - 0.3 * TH, max(0, TH - H * f) + 0.3 * TH) if H * f > TH else rng.uniform(-0.3 * H * f, TH - 0.7 * H * f)
    tile = bg.tile()
    paste(tile, img, f, ox, oy)
    if rng.random() < 0.5:
        tile = tile[:, ::-1].copy()
    return tile


G = {}


def init(kind, split, out, n, seed, bgpaths):
    G['kind'], G['split'] = kind, split
    G['tiles'] = np.load(os.path.join(out, 'tiles.npy'), mmap_mode='r+')
    G['heads'] = np.load(os.path.join(out, 'heads.npy'), mmap_mode='r+')
    G['ign'] = np.load(os.path.join(out, 'ign.npy'), mmap_mode='r+')
    G['bgpaths'] = bgpaths
    G['seed'] = seed


def work(task):
    tag, items, start, per = task
    rng = np.random.default_rng([G['seed'], start])
    if 'bg' not in G:
        G['bg'] = Backgrounds(G['bgpaths'], rng)
    bg = G['bg']
    bg.rng = rng
    T, Hd, Ig = G['tiles'], G['heads'], G['ign']
    o = start
    for it in items:
        if tag == 'neg':
            try:
                img = gray(it)
            except IOError:
                img = None
            for _ in range(per):
                T[o] = make_negative(img, rng, bg) if img is not None else bg.tile()
                Hd[o] = np.nan
                Ig[o] = np.nan
                o += 1
            continue
        path, heads, ign = it
        img = gray(path)
        if isinstance(heads, tuple) and heads[0] == 'ap10k':
            hh, ii = [], []
            for r in heads[1]:
                hd, ig = animal_head(r, img.shape[1], img.shape[0])
                if hd: hh.append(hd)
                if ig: ii.append(ig)
            heads, ign = hh, ii
        for _ in range(per):
            res = None
            for _try in range(6):
                if heads:
                    res = make_positive(img, heads, ign, rng, bg)
                if res:
                    break
            Hd[o] = np.nan
            Ig[o] = np.nan
            if res:
                t, H, I = res
                T[o] = t
                if len(H) > Hd.shape[1] or len(I) > Ig.shape[1]:
                    raise ValueError('label capacity exceeded; refusing to drop annotations')
                if len(H): Hd[o, :len(H)] = np.array(H, np.float32)
                if len(I): Ig[o, :len(I)] = np.array(I, np.float32)
            else:
                T[o] = bg.tile()
            o += 1
    return o - start


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('kind', choices=['bird', 'person', 'animal'])
    ap.add_argument('split', choices=['train', 'val'])
    ap.add_argument('out')
    ap.add_argument('--per', type=int, default=4)
    ap.add_argument('--neg', type=int, default=100000)
    ap.add_argument('--negper', type=int, default=4)
    ap.add_argument('--workers', type=int, default=40)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--partition', choices=['all', 'selection', 'test'], default='all',
                    help='Photo-disjoint halves of val, including backgrounds; independent of crop seed')
    ap.add_argument('--fold', type=int, help='Optional photo fold, applied to heads and backgrounds')
    ap.add_argument('--folds', type=int, default=3)
    ap.add_argument('--frame', action='store_true', help='make whole 384x256 face frames instead of tiles')
    ap.add_argument('--no-pets', action='store_true')
    ap.add_argument('--pets-rep', type=int, default=1)
    a = ap.parse_args()
    if a.fold is not None and (a.folds < 2 or not 0 <= a.fold < a.folds or a.partition != 'all'):
        ap.error('--fold requires 0 <= fold < folds, folds >= 2 and --partition all')
    if a.partition != 'all' and a.split != 'val':
        ap.error('--partition selection/test requires val')
    if min(a.per, a.negper, a.workers) < 1 or a.neg < 0:
        ap.error('per, negper and workers must be positive; neg must be nonnegative')
    global TW, TH
    if a.frame:
        TW, TH = 384, 256
    t0 = time.time()
    if a.kind == 'bird':
        recs = cub_records('train' if a.split == 'train' else 'test')
    elif a.kind == 'person':
        recs = coco_person_records(a.split)
    else:
        recs = ap10k_records(a.split)
        if not a.no_pets:
            pr = pets_records(a.split)
            print('pets records', len(pr), flush=True)
            recs += pr * max(1, a.pets_rep)
    negs = negative_paths(a.split, a.kind)
    if a.partition != 'all':
        keep = set(partition_paths([r[0] for r in recs], ROOT, a.partition))
        recs = [r for r in recs if r[0] in keep]
        negs = partition_paths(negs, ROOT, a.partition)
    if a.fold is not None:
        keep = set(fold_paths([r[0] for r in recs], ROOT, a.fold, a.folds))
        recs = [r for r in recs if r[0] in keep]
        negs = fold_paths(negs, ROOT, a.fold, a.folds)
    bgpaths = list(negs)
    if not recs or not bgpaths:
        ap.error('partition has no positive records or background images')
    rng = np.random.default_rng(a.seed)
    nneg_img = (a.neg + a.negper - 1) // a.negper
    negs = [negs[i] for i in rng.permutation(len(negs))[:nneg_img]]
    capacity = max([K] + [len(h[1]) if isinstance(h, tuple) else len(h) + len(ig)
                              for _, h, ig in recs])
    N = len(recs) * a.per + len(negs) * a.negper
    if os.path.exists(a.out) and os.listdir(a.out):
        ap.error('output directory must be empty to preserve existing samples')
    os.makedirs(a.out, exist_ok=True)
    np.lib.format.open_memmap(os.path.join(a.out, 'tiles.npy'), 'w+', np.uint8, (N, TH, TW))
    np.lib.format.open_memmap(os.path.join(a.out, 'heads.npy'), 'w+', np.float32, (N, capacity, 3))
    np.lib.format.open_memmap(os.path.join(a.out, 'ign.npy'), 'w+', np.float32, (N, capacity, 4))
    tasks, o = [], 0
    for i in range(0, len(recs), 16):
        ch = recs[i:i + 16]
        tasks.append(('pos', ch, o, a.per)); o += len(ch) * a.per
    npos = o
    for i in range(0, len(negs), 16):
        ch = negs[i:i + 16]
        tasks.append(('neg', ch, o, a.negper)); o += len(ch) * a.negper
    assert o == N
    print('%s %s: %d records -> %d pos tiles, %d neg images -> %d neg tiles' % (a.kind, a.split, len(recs), npos, len(negs), N - npos), flush=True)
    done = 0
    with Pool(a.workers, initializer=init, initargs=(a.kind, a.split, a.out, N, a.seed, bgpaths)) as pool:
        for n in pool.imap_unordered(work, tasks, chunksize=1):
            done += n
            if done % 20000 < n:
                print('  %d/%d %.0fs' % (done, N, time.time() - t0), flush=True)
    with open(os.path.join(a.out, 'sources.json'), 'w') as f:
        json.dump(dict(version=1, partition=a.partition,
                       sources=sorted({source_id(p, ROOT) for p in [r[0] for r in recs] + bgpaths})), f, indent=2)
    with open(os.path.join(a.out, 'samples.jsonl'), 'w') as f:
        for role, items, per in [('positive', recs, a.per), ('negative', negs, a.negper)]:
            for item in items:
                path = item[0] if role == 'positive' else item
                for _ in range(per):
                    f.write(json.dumps(dict(source=source_id(path, ROOT), role=role, kind=a.kind)) + '\n')
    json.dump(dict(fold=a.fold, folds=a.folds if a.fold is not None else None, label_capacity=capacity, renderer='composite', partition=a.partition, kind=a.kind, split=a.split, n=N, npos=npos, records=len(recs), per=a.per,
                   neg_images=len(negs), negper=a.negper, seed=a.seed), open(os.path.join(a.out, 'meta.json'), 'w'))
    print('done %d tiles in %.0fs' % (N, time.time() - t0), flush=True)


if __name__ == '__main__':
    main()
