#!/usr/bin/env python3
"""Fit per-node CPXS deltas for a Flexible Color style (MIT).

Inputs: the CPXS probe analysis (tools/analyze_z7_cpxs_probe.py result.json,
for the per-unit response of each row per chroma quadrant) and one or more
NX Studio pairs of the same Z7 NEF: Picture Control Standard and the target
style, both exported with "Latest Picture Control".

Model (upstream flexible_kaiji.h layout): each of the six rows holds 32 nodes
on a chroma diamond, 4 quadrants x 8 steps; a pixel's value for a row is the
linear blend of the two nodes of its sector. A node delta d on row r changes
the JPEG's (Cb, Cr, Y) by d/96 times that row's measured +96 response, which
is a matrix on the pixel's baseline (Cb, Cr). The fit solves the 6 x 32 node
deltas by ridge-regularised least squares against the pair's chroma change,
then rounds and limits them.

usage: fit_z7_cpxs_style.py --response result.json --pair std.jpg style.jpg [--pair ...]
                            --output deltas.json [--holdout N] [--limit 400] [--ridge 1e-3]
"""
import argparse, json
from pathlib import Path
import numpy as np
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
ROWS = 'ABCDEF'
SIZE = (516, 344)
SECTOR = [0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 16,
          8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15, 15, 16,
          0, 17, 17, 18, 18, 19, 19, 20, 20, 21, 21, 22, 22, 23, 23, 24,
          8, 25, 25, 26, 26, 27, 27, 28, 28, 29, 29, 30, 30, 31, 31, 24]


def ycc(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    return np.stack([0.299 * r + 0.587 * g + 0.114 * b, -0.168736 * r - 0.331264 * g + 0.5 * b,
                     0.5 * r - 0.418688 * g - 0.081312 * b], -1)


def load(p):
    return np.asarray(Image.open(p).convert('RGB').resize(SIZE, Image.BOX)).astype(float)


def node_weights(u, v):
    """Two node indices and weights per pixel (diamond sector, 8 steps per quadrant)."""
    au, av = np.abs(u), np.abs(v)
    total = au + av
    ratio = np.where(total > 0, av / np.maximum(total, 1e-9), 0.0)
    quad = np.where(v > 0, (u >= 0).astype(int) + 2, (u > 0).astype(int))
    pos = np.clip(ratio * 8, 0, 8 - 1e-9)
    step = pos.astype(int); frac = pos - step
    sector = step + 8 * quad
    sec = np.array(SECTOR).reshape(32, 2)
    return sec[sector, 0], sec[sector, 1], 1 - frac, frac, quad


def response(result):
    """Per-unit (+1) change of the six coefficients, per row and quadrant, from +-96 fits."""
    fits = result['chroma_matrix_change_by_quadrant']['fits']
    R = np.zeros((6, 4, 6))
    for r, row in enumerate(ROWS):
        for q in range(4):
            p, m = fits['+' + row][q], fits['-' + row][q]
            if p is not None and m is not None:
                R[r, q] = (np.array(p) - np.array(m)) / 2 / 96.0
    return R


def design(std, R):
    """Columns: row r node n; rows: (du, dv, dy) per pixel."""
    y, u, v = std[..., 0].ravel(), std[..., 1].ravel(), std[..., 2].ravel()
    keep = np.hypot(u, v) >= 4
    y, u, v = y[keep], u[keep], v[keep]
    na, nb, wa, wb, quad = node_weights(u, v)
    n = len(u)
    A = np.zeros((3 * n, 6 * 32))
    for r in range(6):
        c = R[r, quad]                        # n x 6 per-unit coefficient changes
        du = c[:, 0] * u + c[:, 1] * v
        dv = c[:, 2] * u + c[:, 3] * v
        dy = c[:, 4] * u + c[:, 5] * v
        for comp, val in enumerate((du, dv, dy)):
            rows = np.arange(n) * 3 + comp
            np.add.at(A, (rows, r * 32 + na), wa * val)
            np.add.at(A, (rows, r * 32 + nb), wb * val)
    return A, keep


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--response', type=Path, required=True)
    p.add_argument('--pair', nargs=2, action='append', type=Path, required=True, metavar=('STANDARD', 'STYLE'))
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--holdout', type=int, default=-1, help='index of a pair kept out of the fit and only scored')
    p.add_argument('--limit', type=int, default=400)
    p.add_argument('--ridge', type=float, default=1e-3)
    p.add_argument('--stride', type=int, default=3, help='pixel subsampling for the fit')
    p.add_argument('--header-in', type=Path, help='preset header whose tone curve is kept (default: the current color_style_preset.h)')
    p.add_argument('--header-out', type=Path, help='write a preset header with the fitted CPXS deltas')
    p.add_argument('--name', help='style name for the header')
    a = p.parse_args()
    R = response(json.loads(a.response.read_text()))
    blocks, targets, evals = [], [], []
    for k, (s, t) in enumerate(a.pair):
        S, T = ycc(load(s)), ycc(load(t))
        S, T = S[::a.stride, ::a.stride], T[::a.stride, ::a.stride]
        A, keep = design(S, R)
        d = (T - S).reshape(-1, 3)[keep.ravel()][:, [1, 2, 0]].ravel()
        evals.append((k, A, d))
        if k != a.holdout:
            blocks.append(A); targets.append(d)
    A = np.vstack(blocks); b = np.concatenate(targets)
    lam = a.ridge * np.trace(A.T @ A) / A.shape[1]
    x = np.linalg.solve(A.T @ A + lam * np.eye(A.shape[1]), A.T @ b)
    deltas = np.clip(np.round(x), -a.limit, a.limit).astype(int)
    out = dict(rows=ROWS, deltas={ROWS[r]: deltas[r * 32:(r + 1) * 32].tolist() for r in range(6)}, score=[])
    for k, A_, d in evals:
        before = float(np.sqrt(np.mean(d ** 2)))
        after = float(np.sqrt(np.mean((d - A_ @ deltas) ** 2)))
        out['score'].append(dict(pair=k, heldout=k == a.holdout, rms_before=round(before, 3), rms_after=round(after, 3)))
        print('pair %d%s: chroma/luma rms %.2f -> %.2f' % (k, ' (held out)' if k == a.holdout else '', before, after))
    a.output.write_text(json.dumps(out, indent=1) + '\n')
    if a.header_out:
        import re
        src = (a.header_in or Path(__file__).resolve().parents[1] / 'z7-native-modules/plugins/color_style_preset.h').read_text(encoding='utf-8')
        block = 'static const int16_t z7_style_cpxs_delta[6][32]={\n' + ''.join(
            '    {%s},\n' % ','.join(str(v) for v in deltas[r * 32:(r + 1) * 32]) for r in range(6)) + '};'
        new, n = re.subn(r'static const int16_t z7_style_cpxs_delta\[6\]\[32\]=\{.*?\n\};', lambda m: block, src, flags=re.S)
        if n != 1:
            raise SystemExit('header has no single z7_style_cpxs_delta block')
        if a.name:
            new = re.sub(r'#define Z7_STYLE_NAME "[^"]*"', '#define Z7_STYLE_NAME "%s"' % a.name, new)
        new = new.replace(' * Colour tables unchanged in this build (tone only).\n',
                          ' * Colour tables: per-node CPXS deltas fitted by tools/fit_z7_cpxs_style.py.\n')
        a.header_out.write_text(new, encoding='utf-8', newline='\n')
        print('wrote', a.header_out)
    for r in range(6):
        print(ROWS[r], ' '.join('%4d' % v for v in deltas[r * 32:(r + 1) * 32]))


if __name__ == '__main__':
    main()
