#!/usr/bin/env python3
"""Analyse a CPXS response probe run (build fb8a2716) on the computer (MIT).

The probe gives photo uploads 1..14 after power-on one known colour-table
change each: 1 baseline, 2-7 +96 on CPXS row A-F, 8-13 -96 on row A-F,
14 baseline, 15 pass-through (Nikon's tables). This script takes the
fifteen photos in shooting order (NEF with the camera's JPEG next to it, or
NEF alone, whose embedded full-size preview is used), checks that the scene
and exposure stayed put, and measures how each row moves each hue:

  * raw drift: per-channel raw means of every frame against frame 1;
  * baseline drift: dE between frames 1 and 14 (and 15, which should match);
  * per row and sign: mean dL, dC (chroma) and dh (hue angle, degrees) of
    pixels binned by their baseline hue (32 bins) with chroma >= --min-chroma;
  * per row: odd part (+96 minus -96)/2, the linear response, and even part,
    the non-linearity.

usage: analyze_z7_cpxs_probe.py --photos DIR --output result.json [--log Z7CLR.DAT]
"""
import argparse, json, struct
from pathlib import Path
import numpy as np
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
ROWS = 'ABCDEF'
SCHEDULE = ['baseline'] + ['+%s' % r for r in ROWS] + ['-%s' % r for r in ROWS] + ['baseline', 'pass-through']
SIZE = (1032, 688)
BINS = 32


def srgb_to_lab(rgb):
    x = rgb / 255.0
    x = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = x @ m.T / np.array([0.9505, 1.0, 1.089])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def load_rendered(nef):
    jpg = next((p for p in (nef.with_suffix('.JPG'), nef.with_suffix('.jpg')) if p.exists()), None)
    if jpg is not None:
        im = Image.open(jpg)
    else:
        import rawpy, io
        with rawpy.imread(str(nef)) as r:
            t = r.extract_thumb()
        im = Image.open(io.BytesIO(t.data))
    return np.asarray(im.convert('RGB').resize(SIZE, Image.BOX)).astype(float), (jpg.name if jpg else 'embedded preview')


def raw_means(nef):
    import rawpy
    with rawpy.imread(str(nef)) as r:
        raw = r.raw_image_visible.astype(np.float64); col = r.raw_colors_visible
        return [float(raw[col == c].mean()) for c in range(4) if (col == c).any()]


def lch(lab):
    c = np.hypot(lab[..., 1], lab[..., 2]); h = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360
    return c, h


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--photos', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--log', type=Path)
    p.add_argument('--min-chroma', type=float, default=8.0)
    p.add_argument('--no-raw', action='store_true', help='skip the raw drift check (no rawpy)')
    a = p.parse_args()
    nefs = sorted(a.photos.glob('*.NEF')) or sorted(a.photos.glob('*.nef'))
    if len(nefs) < 14:
        p.error('need at least 14 NEFs in shooting order, found %d' % len(nefs))
    nefs = nefs[:15]
    out = dict(photos=[n.name for n in nefs], schedule=SCHEDULE[:len(nefs)], min_chroma=a.min_chroma)
    if a.log:
        d = a.log.read_bytes()
        magic, version = struct.unpack_from('<2I', d)
        out['log'] = dict(magic=hex(magic), version=version, probed_uploads=struct.unpack_from('<I', d, 68)[0] if len(d) >= 72 else None)
    rendered = [load_rendered(n) for n in nefs]
    out['rendered_from'] = [r[1] for r in rendered]
    labs = [srgb_to_lab(r[0]) for r in rendered]
    if not a.no_raw:
        rm = [raw_means(n) for n in nefs]
        out['raw_drift_percent'] = [[round(100 * (x / y - 1), 2) for x, y in zip(m, rm[0])] for m in rm]
    base = (labs[0] + labs[13]) / 2
    de = lambda x, y: float(np.linalg.norm(x - y, axis=-1).mean())
    out['baseline_dE_1_vs_14'] = round(de(labs[0], labs[13]), 2)
    if len(labs) > 14:
        out['pass_through_dE_15_vs_baseline'] = round(de(labs[14], base), 2)
    bc, bh = lch(base)
    mask = bc >= a.min_chroma
    bins = (bh // (360 / BINS)).astype(int)
    out['pixels_per_hue_bin'] = [int(((bins == k) & mask).sum()) for k in range(BINS)]
    resp = {}
    for i in range(1, 13):
        name = SCHEDULE[i]
        c, h = lch(labs[i])
        dL = labs[i][..., 0] - base[..., 0]; dC = c - bc; dh = (h - bh + 180) % 360 - 180
        rows = []
        for k in range(BINS):
            m = mask & (bins == k)
            rows.append(None if m.sum() < 50 else [round(float(dL[m].mean()), 2), round(float(dC[m].mean()), 2), round(float(dh[m].mean()), 2)])
        resp[name] = dict(dE=round(de(labs[i], base), 2), by_hue=rows)
    out['response'] = resp
    lin = {}
    for r in ROWS:
        plus, minus = resp['+' + r]['by_hue'], resp['-' + r]['by_hue']
        lin[r] = [None if x is None or y is None else [round((u - v) / 2, 2) for u, v in zip(x, y)] for x, y in zip(plus, minus)]
        lin[r + '_even'] = [None if x is None or y is None else [round((u + v) / 2, 2) for u, v in zip(x, y)] for x, y in zip(plus, minus)]
    out['linear_per_96'] = lin
    warn = []
    if out['baseline_dE_1_vs_14'] > 1.5:
        warn.append('baselines 1 and 14 differ by dE %.2f: the scene or light changed' % out['baseline_dE_1_vs_14'])
    if out.get('pass_through_dE_15_vs_baseline', 0) > 1.5:
        warn.append('photo 15 differs from the baseline by dE %.2f' % out['pass_through_dE_15_vs_baseline'])
    worst = max((abs(v) for m in out.get('raw_drift_percent', []) for v in m), default=0)
    if worst > 2:
        warn.append('raw levels drift by up to %.1f%%: exposure or scene changed' % worst)
    if out.get('log', {}).get('probed_uploads') not in (None, 14):
        warn.append('log says %s probed uploads, expected 14' % out['log']['probed_uploads'])
    out['warnings'] = warn
    a.output.write_text(json.dumps(out, indent=1) + '\n')
    print('baseline dE 1 vs 14: %.2f' % out['baseline_dE_1_vs_14'], ' pass-through dE:', out.get('pass_through_dE_15_vs_baseline'))
    for w in warn:
        print('WARNING:', w)
    for i in range(1, 13):
        n = SCHEDULE[i]; r = resp[n]['by_hue']
        peak = max(((k, v) for k, v in enumerate(r) if v), key=lambda kv: abs(kv[1][1]) + abs(kv[1][2]), default=(None, None))
        print('%-3s dE %5.2f  strongest hue bin %s (%s deg): dL dC dh = %s' % (n, resp[n]['dE'], peak[0],
              None if peak[0] is None else int(peak[0] * 360 / BINS), peak[1]))


if __name__ == '__main__':
    main()
