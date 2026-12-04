r"""Measure pixel-shift sensor positions jointly from all frames of a series (MIT).

Pixel-shift calibration (notes/IBIS_CALIBRATION.md) needs each frame's sensor
position to about 1/32 px. Pairwise registration (camera or PC, frame against
frame) cannot do that on sharp detail: each Bayer color plane samples every
second pixel, so detail finer than about 4 px per cycle aliases and one pair
alone cannot tell aliasing from shift.

This uses all frames at once. It models the scene as one gray image on a grid
twice as fine as the sensor (0.5 px, so detail up to 1 cycle per pixel), seen
by every frame through the RGGB pattern at that frame's own (x, y) offset,
with a gain per color channel and a gain per frame (optionally varying with
the row, for flickering light). It alternates:

  1. rebuild the fine scene from all frames at the current offsets (least
     squares, conjugate gradients, FFT shifts, a light high-frequency penalty);
  2. re-fit each frame's offset and gain against that scene (Gauss-Newton).

Offsets start from the commanded positions and run coarse to fine (the
scene's detail limit grows over the first rounds). Several crops are
measured independently; their spread is the error bar. Positions are reported
in the camera CSV convention (pixels; 1/16 px = the camera's step), relative
to the first frame, and fitted against the commanded counts.

Use a neutral target (the gray noise sheets of make_z7_calibration_target.py,
or a sharp black-and-white print). The model has one gray scene, so fine color
detail at the Bayer scale (a screen's RGB subpixels, color print dots) is
confused with one-pixel moves: on the Dec 3 laptop-screen run the fit did not
match the scene and the answer depended on the start. Trust a result only when
the crops agree within 1/32 px. Simulated sharp scenes: worst error about 0.01 px.

  joint_z7_pixel_cal.py PSC_nnnn.CSV --photos FOLDER [--crop Y X ...]
      [--size 240] [--gain-rows 1] [--output result.json]

Needs numpy and rawpy. Reads files only. About 2-6 minutes per crop.
"""
import argparse, csv, json, time
from pathlib import Path
import numpy as np

G_INDEX = 1   # LibRaw color index of the first green


def read_csv(path):
    rows, head = [], None
    for r in csv.reader(l for l in Path(path).read_text(encoding='ascii').splitlines() if l and not l.startswith('#')):
        if r[0] == 'frame':
            head = r; continue
        rows.append({k: int(v) for k, v in zip(head, r)})
    return rows


def load_crops(paths, boxes):
    """Raw crops (black subtracted, white balance divided out so gray is equal in
    every channel). boxes: (y0, x0, h, w) in raw_image_visible, y0 and x0 even.
    Returns ([K,h,w] float32 per box, [h,w] color index per box)."""
    import rawpy
    out = [np.empty((len(paths), h, w), np.float32) for (_, _, h, w) in boxes]
    chans = []
    for k, p in enumerate(paths):
        with rawpy.imread(str(p)) as r:
            a = r.raw_image_visible
            pat = np.array(r.raw_pattern)
            bl = np.array(r.black_level_per_channel, np.float32)
            wb = np.array(r.camera_whitebalance, np.float32)
            if wb[3] == 0:
                wb[3] = wb[1]
            if k == 0:
                wb0 = wb / wb[G_INDEX]
            for b, (y0, x0, h, w) in enumerate(boxes):
                assert y0 % 2 == 0 and x0 % 2 == 0
                cm = pat[np.arange(h)[:, None] % 2, np.arange(w)[None, :] % 2]
                if k == 0:
                    chans.append(cm)
                out[b][k] = (a[y0:y0 + h, x0:x0 + w].astype(np.float32) - bl[cm]) * wb0[cm]
    return out, chans


def phase_corr(ref, img):
    """Full-resolution phase correlation with a parabolic peak: d such that
    img(x) ~ ref(x + d)."""
    h, w = ref.shape
    win = np.outer(np.hanning(h), np.hanning(w))
    A = np.fft.fft2((ref - ref.mean()) * win); B = np.fft.fft2((img - img.mean()) * win)
    R = B * np.conj(A); R /= np.abs(R) + 1e-9
    c = np.fft.ifft2(R).real
    py, px = np.unravel_index(np.argmax(c), c.shape)
    def sub(m, z, p):
        d = m - 2 * z + p
        return 0.0 if d == 0 else 0.5 * (m - p) / d
    dy = py + sub(c[py - 1, px], c[py, px], c[(py + 1) % h, px])
    dx = px + sub(c[py, px - 1], c[py, px], c[py, (px + 1) % w])
    dy = dy - h if dy > h / 2 else dy; dx = dx - w if dx > w / 2 else dx
    return np.array([-dx, -dy])


def gray_full(frame, chan):
    """Raw crop with each channel scaled to the green mean."""
    g = frame.astype(np.float64).copy()
    gm = frame[chan == G_INDEX].mean()
    for c in np.unique(chan):
        m = chan == c
        g[m] *= gm / max(frame[m].mean(), 1e-6)
    return g


class Joint:
    """Joint fine-grid scene and per-frame offsets for one crop.

    Frame k pixel (y, x) of color c is modelled as
        g_k(y) * a_c * L(x + dx_k, y + dy_k)
    with L on a 0.5 px grid (FFT shifts, Nyquist bins zeroed)."""

    def __init__(s, data, chan, init, margin=8, lam=0.01, gain_rows=1, dtype=np.float32):
        K, H, W = data.shape
        s.y, s.chan, s.K, s.H, s.W, s.M = data.astype(dtype), chan, K, H, W, margin
        s.N = (2 * (H + 2 * margin), 2 * (W + 2 * margin))
        s.fy = np.fft.fftfreq(s.N[0]).astype(dtype)[:, None]
        s.fx = np.fft.rfftfreq(s.N[1]).astype(dtype)[None, :]
        s.keep = (~((np.abs(s.fy) == 0.5) | (s.fx == 0.5))).astype(dtype)
        s.fr = 2 * np.hypot(s.fx, s.fy)          # cycles per sensor pixel
        s.d = np.array(init, np.float64).reshape(K, 2)
        t = (np.arange(H) + 0.5) / H
        s.phi = np.stack([np.cos(np.pi * j * t) for j in range(gain_rows)], 1)
        s.c = np.zeros((K, gain_rows)); s.c[:, 0] = 1
        s.a = np.ones(4)
        s.lam, s.dtype = lam, dtype
        s.L = np.zeros(s.N, dtype)
        s.sl = (slice(2 * margin, 2 * margin + 2 * H, 2), slice(2 * margin, 2 * margin + 2 * W, 2))
        s.set_cut(0.9)

    def set_cut(s, fcut):
        s.rho = ((s.fr / fcut) ** 4).astype(s.dtype)

    def ramp(s, d):
        return (np.exp(2j * np.pi * (s.fx * (2 * d[0]) + s.fy * (2 * d[1]))) * s.keep).astype(np.complex64)

    def P(s, F, R):
        return np.fft.irfft2(F * R, s=s.N)[s.sl]

    def PT(s, img, R):
        Z = np.zeros(s.N, s.dtype); Z[s.sl] = img
        return np.fft.rfft2(Z) * np.conj(R)

    def weight(s, k):
        return (s.phi @ s.c[k])[:, None] * s.a[s.chan]

    def solve_scene(s, iters=12):
        Rs = [s.ramp(d) for d in s.d]
        Ws = [s.weight(k).astype(s.dtype) for k in range(s.K)]
        c0 = sum(float(np.mean(w ** 2)) for w in Ws) / 4
        lam = s.lam * c0
        def normal(L):
            F = np.fft.rfft2(L); acc = lam * s.rho * F
            for R, w in zip(Rs, Ws):
                acc = acc + s.PT(w * w * s.P(F, R), R)
            return np.fft.irfft2(acc, s=s.N)
        def prec(r):
            return np.fft.irfft2(np.fft.rfft2(r) / (c0 + lam * s.rho), s=s.N)
        acc = 0
        for k, (R, w) in enumerate(zip(Rs, Ws)):
            acc = acc + s.PT(w * s.y[k], R)
        b = np.fft.irfft2(acc, s=s.N)
        x = s.L; r = b - normal(x); z = prec(r); p = z; rz = float(np.vdot(r, z))
        for _ in range(iters):
            Ap = normal(p); al = rz / float(np.vdot(p, Ap))
            x = x + al * p; r = r - al * Ap
            z = prec(r); rz2 = float(np.vdot(r, z)); p = z + (rz2 / rz) * p; rz = rz2
        s.L = x.astype(s.dtype)

    def fit_frames(s, fit_shift=True):
        F = np.fft.rfft2(s.L)
        Fx = F * (2j * np.pi * 2 * s.fx); Fy = F * (2j * np.pi * 2 * s.fy)
        num = np.zeros(4); den = np.zeros(4); rss = 0.0; moves = [0.0]
        ac = s.a[s.chan]
        for k in range(s.K):
            R = s.ramp(s.d[k])
            m0 = s.P(F, R).astype(np.float64)
            g = (s.phi @ s.c[k])[:, None]
            r = s.y[k] - g * ac * m0
            cols = [(s.phi[:, j][:, None] * ac * m0) for j in range(s.phi.shape[1])]
            if fit_shift:
                cols = [g * ac * s.P(Fx, R), g * ac * s.P(Fy, R)] + cols
            J = np.stack([c.ravel() for c in cols], 1)
            delta = np.linalg.lstsq(J, r.ravel(), rcond=None)[0]
            if fit_shift:
                s.d[k] += delta[:2]; moves.append(float(np.abs(delta[:2]).max())); delta = delta[2:]
            s.c[k] += delta
            gm = g * m0
            for c in range(4):
                m = s.chan == c
                if m.any():
                    num[c] += float((s.y[k][m] * gm[m]).sum()); den[c] += float((gm[m] ** 2).sum())
            rss += float((r ** 2).mean())
        present = den > 0
        a = np.where(present, num / np.where(present, den, 1), 1)
        s.a = a / a[G_INDEX]
        sc = s.c[:, 0].mean(); s.c /= sc; s.L = (s.L * sc).astype(s.dtype)
        return max(moves), float(np.sqrt(rss / s.K))

    def run(s, outer=10, cuts=(0.3, 0.45, 0.6, 0.75, 0.9), cg=12, tol=5e-4, log=None):
        hist = []
        for it in range(outer):
            cut = cuts[min(it, len(cuts) - 1)]
            s.set_cut(cut)
            s.solve_scene(cg)
            before = s.d - s.d.mean(0)
            _, rms = s.fit_frames()
            mv = float(np.abs((s.d - s.d.mean(0)) - before).max())   # relative moves only (no common drift)
            hist.append((it, mv, rms))
            if log:
                log(f'  round {it:2d} cut {cut:.2f} max relative move {mv:.4f} px  rms {rms:.2f}')
            if it >= len(cuts) and mv < tol:
                break
        return hist

    def positions(s):
        return s.d - s.d[0]


def measure_crop(data, chan, init=None, gain_rows=1, log=None, run_kw=None, **kw):
    """init: per-frame start offsets in this module's convention (img(x) = ref(x + d)),
    e.g. the commanded positions. Without it, a full-resolution phase correlation;
    that can lock onto even-pixel shifts when the scene has fine color detail."""
    if init is None:
        ref = gray_full(data[0], chan)
        init = np.array([phase_corr(ref, gray_full(f, chan)) for f in data])
    init = np.asarray(init, float)
    j = Joint(data, chan, init, gain_rows=gain_rows, **kw)
    j.init = init.copy()
    j.run(log=log, **(run_kw or {}))
    return j


def choose_boxes(img, chan, size, count, exclude=()):
    """Pick the size x size boxes (even origins, non-overlapping) with the most
    edge detail in both x and y, measured on 4x4-binned data against shot noise."""
    h, w = img.shape
    b = img[:h // 4 * 4, :w // 4 * 4].reshape(h // 4, 4, w // 4, 4).mean((1, 3))
    gx = np.abs(np.diff(b, axis=1))[:-1]; gy = np.abs(np.diff(b, axis=0))[:, :-1]
    cands = []
    for y0 in range(64, h - size - 64, size // 2):
        for x0 in range(64, w - size - 64, size // 2):
            if (img[y0:y0 + size, x0:x0 + size] > 14000).any():
                continue
            s = (slice(y0 // 4, (y0 + size) // 4 - 1), slice(x0 // 4, (x0 + size) // 4 - 1))
            noise = np.sqrt(max(float(b[s].mean()), 0) + 100)
            score = min(np.percentile(gx[s], 90), np.percentile(gy[s], 90)) / noise
            cands.append((float(score), y0 & ~1, x0 & ~1))
    cands.sort(reverse=True)
    out = []
    for sc, y0, x0 in cands:
        if all(abs(y0 - b[0]) >= size or abs(x0 - b[1]) >= size for b in list(out) + list(exclude)):
            out.append((y0, x0, size, size))
        if len(out) == count:
            break
    return out


def fit(rows, pos):
    """Fit positions (camera convention, px) against the commanded counts."""
    res = {}
    for i, axis in enumerate('xy'):
        cmd = np.array([r['cmd_' + axis] for r in rows], float); p = pos[:, i]
        A = np.stack([np.ones_like(cmd), cmd], 1)
        coef, *_ = np.linalg.lstsq(A, p, rcond=None)
        levels = {}
        for v in sorted(set(cmd)):
            sel = cmd == v
            levels[int(v)] = dict(mean=float(p[sel].mean()), spread=float(p[sel].max() - p[sel].min()), n=int(sel.sum()))
        res[axis] = dict(counts_per_px=float(1 / abs(coef[1])), slope=float(coef[1]), offset=float(coef[0]),
                         rms_resid=float(np.sqrt(((p - A @ coef) ** 2).mean())), levels=levels)
    return res


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('csv', type=Path)
    p.add_argument('--photos', type=Path, required=True)
    p.add_argument('--crop', type=int, nargs=2, action='append', metavar=('Y', 'X'), help='crop origin (raw px); repeatable')
    p.add_argument('--crops', type=int, default=3, help='number of automatic crops when --crop is not given')
    p.add_argument('--size', type=int, default=240, help='crop size (raw px); 2*(size+16) should be FFT friendly')
    p.add_argument('--gain-rows', type=int, default=1, help='gain terms per frame along the rows (1 = flat; 4-6 for flicker)')
    p.add_argument('--output', type=Path)
    a = p.parse_args(argv)
    rows = read_csv(a.csv)
    files = []
    for r in rows:
        hits = [f for f in (a.photos / f'DSC_{r["file"]:04d}.NEF', a.photos / f'_DSC{r["file"]:04d}.NEF') if f.is_file()]
        if not hits:
            raise SystemExit(f'missing NEF for file {r["file"]}')
        files.append(hits[0])
    if a.crop:
        boxes = [(y & ~1, x & ~1, a.size, a.size) for y, x in a.crop]
    else:
        import rawpy
        with rawpy.imread(str(files[0])) as r:
            full = r.raw_image_visible.astype(np.float32) - np.array(r.black_level_per_channel)[0]
            pat = np.array(r.raw_pattern)
        cm = pat[np.arange(full.shape[0])[:, None] % 2, np.arange(full.shape[1])[None, :] % 2]
        boxes = choose_boxes(full, cm, a.size, a.crops)
    t = time.time()
    crops, chans = load_crops(files, boxes)
    print(f'{len(files)} frames, crops {boxes}, read in {time.time() - t:.0f} s', flush=True)
    per = []
    for b, (data, chan) in enumerate(zip(crops, chans)):
        t = time.time()
        # Start from the commanded positions (the CSV's expected move, opposite sign here).
        init = -np.array([[r['expect_x16'], r['expect_y16']] for r in rows], float) / 16
        j = measure_crop(data, chan, init=init, gain_rows=a.gain_rows, log=lambda m: print(m, flush=True))
        per.append(j.positions())
        print(f'crop {boxes[b]}: {time.time() - t:.0f} s, channel gains {np.round(j.a, 3).tolist()}', flush=True)
    # Ours is the sampling offset (img(x) = ref(x + d)); the camera reports the image move: opposite sign.
    pos_all = -np.array(per)
    pos = pos_all.mean(0)
    sd = pos_all.std(0, ddof=1) if len(per) > 1 else np.zeros_like(pos)
    print('frame file  cmd(x,y)   x px    y px   x/16  y/16  cam x/16 y/16  crop sd x,y')
    for i, r in enumerate(rows):
        print('%5d %4d %4d,%-4d %+7.3f %+7.3f %+5.1f %+5.1f  %+4d %+4d   %.3f %.3f' % (
            r['frame'], r['file'], r['cmd_x'], r['cmd_y'], pos[i, 0], pos[i, 1], 16 * pos[i, 0], 16 * pos[i, 1],
            r['meas_x16'], r['meas_y16'], sd[i, 0], sd[i, 1]))
    fits = [fit(rows, q) for q in pos_all]
    f = fit(rows, pos)
    for axis in 'xy':
        cp = np.array([q[axis]['counts_per_px'] for q in fits])
        print(f'{axis}: {f[axis]["counts_per_px"]:.3f} counts/px (crops {np.round(cp, 3).tolist()}), '
              f'linear-fit rms {f[axis]["rms_resid"]:.3f} px; mean position per command: ' +
              ', '.join(f'{v}: {d["mean"]:+.3f}' for v, d in f[axis]['levels'].items()))
    if a.output:
        a.output.write_text(json.dumps(dict(csv=a.csv.name, boxes=boxes, positions=pos.tolist(), crop_positions=pos_all.tolist(),
                                            crop_sd=sd.tolist(), fit=f, crop_fits=fits), indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
