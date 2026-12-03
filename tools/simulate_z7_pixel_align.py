"""Test the pixel-shift alignment methods on simulated frames with known shifts (MIT).

Calibration step 1 (IBIS_CALIBRATION.md) needs to measure sub-pixel sensor
moves to about 0.1 px. On the Dec 3 camera runs the camera's measurement
(pixel_merge_core.h: green proxy, pooled correlation, parabola) and the PC's
raw-plane measurement (measure_z7_raw_shift.py: per colour plane, phase
correlation refined by upsampled cross-correlation) disagreed by up to 1 px.
This renders Bayer frames of one scene at exactly known shifts and runs both
methods on them, so each method's own error is visible.

Scene: the linear RGB of an in-camera merge DNG (real, sharp content), or a
synthetic grey noise pattern; either can be low-passed with a Gaussian of
sigma px. Frames: the scene shifted by FFT phase ramps (exact for band-limited
content), sampled on the Z7 RGGB pattern, plus shot and read noise, 14-bit.
Shifts: the 16 positions of a 16-shot series and x and y sweeps in 1/8 px.
The camera method runs through tools/z7_pixel_align_sim.c (the camera's own
code); the PC method through measure_z7_pixel_shift's functions with tiles
fitted to the simulated band. Writes result.json in a new .private folder.
"""
import argparse, json, subprocess, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from measure_z7_pixel_shift import phase_shift, refine_shift

ROOT = Path(__file__).resolve().parents[1]
RAW_W, W, H, LEFT, TOP = 8288, 8256, 5504, 16, 8
PROBE_TOP, PROBE_ROWS = 2640, 3 * 78
BAND0, BAND_ROWS = PROBE_TOP - 1, PROBE_ROWS + 2
R0, R1, PAD = 1712, 3760, 64          # simulated raw rows (2048, even start) around the probe band


def shifts():
    grid = [(x, y) for y in (0, .5, 1, 1.5) for x in (0, .5, 1, 1.5)][1:]
    sweep = [(i / 8, 0) for i in range(1, 17)] + [(0, i / 8) for i in range(1, 17)]
    out = []
    for s in grid + sweep:
        if s not in out: out.append(s)
    return out


def scene(kind, dng, sigma, rng):
    shape = (R1 - R0 + 2 * PAD, RAW_W + 2 * PAD)
    if kind == 'dng':
        img = np.memmap(dng, '<u2', 'r', 2048, (H, W, 3))
        crop = np.asarray(img[R0 - TOP - PAD:R1 - TOP + PAD], np.float32)
        crop[..., 0] /= 4; crop[..., 1] /= 2; crop[..., 2] /= 4
        right = RAW_W - W - LEFT
        crop = np.pad(crop, ((0, 0), (LEFT + PAD, right + PAD), (0, 0)), mode='reflect')
        chans = [crop[..., c] for c in range(3)]
    else:
        n = rng.standard_normal(shape).astype(np.float32)
        chans = [n]
    fy = np.fft.fftfreq(shape[0])[:, None]; fx = np.fft.rfftfreq(shape[1])[None, :]
    F = [np.fft.rfft2(c) for c in chans]
    if sigma:
        g = np.exp(-2 * np.pi ** 2 * sigma ** 2 * (fx ** 2 + fy ** 2))
        F = [f * g for f in F]
    if kind != 'dng':   # grey target: mean 2500, sd 900 DN in green, white balance like daylight
        base = np.fft.irfft2(F[0], s=shape)
        k = 900 / base[PAD:-PAD, PAD:-PAD].std()
        F = [F[0] * k * w for w in (0.55, 1.0, 0.7)]
        dc = [2500 * w for w in (0.55, 1.0, 0.7)]
    else:
        dc = [0, 0, 0]
    return F, dc, shape, fx, fy


def frame(F, dc, shape, fx, fy, sx, sy, rng, noise):
    ramp = np.exp(-2j * np.pi * (fx * sx + fy * sy))
    ch = [np.fft.irfft2(f * ramp, s=shape)[PAD:-PAD, PAD:-PAD] + d for f, d in zip(F, dc)]
    y = np.arange(R1 - R0)[:, None] % 2; x = np.arange(RAW_W)[None, :] % 2
    raw = np.where((y == 0) & (x == 0), ch[0], np.where((y == 1) & (x == 1), ch[2], ch[1]))
    if noise:
        raw = raw + rng.standard_normal(raw.shape) * np.sqrt(np.clip(raw, 0, None) * 0.25 * noise + 9)
    return np.clip(np.rint(raw + 1008), 0, 16383).astype(np.uint16)


def planes(raw):
    return {n: raw[y::2, x::2].astype(np.float32) for n, (y, x) in dict(R=(0, 0), G=(0, 1), G2=(1, 0), B=(1, 1)).items()}


def pc_measure(ref, img, tile=512, grid=(2, 7)):
    han = np.outer(np.hanning(tile), np.hanning(tile)); res = []
    for name in ('R', 'G', 'G2', 'B'):
        h, w = ref[name].shape; r = []
        for ty in range(grid[0]):
            for tx in range(grid[1]):
                y0 = int((h - tile) * ty / (grid[0] - 1)); x0 = int((w - tile) * tx / (grid[1] - 1))
                b = ref[name][y0:y0 + tile, x0:x0 + tile]
                if b.std() < 20: continue
                o = img[name][y0:y0 + tile, x0:x0 + tile]
                B = (b - b.mean()) * han; O = (o - o.mean()) * han
                dx, dy, pk = phase_shift(B, O)
                dx, dy = refine_shift(B, O, round(dx), round(dy))
                r.append((dx, dy, pk))
        a = np.array(r); g = a[a[:, 2] >= np.median(a[:, 2])]
        res.append((2 * float(np.median(g[:, 0])), 2 * float(np.median(g[:, 1]))))
    return float(np.mean([p[0] for p in res])), float(np.mean([p[1] for p in res]))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--scene', choices=('dng', 'noise'), required=True)
    p.add_argument('--dng', type=Path, help='in-camera merge PS_nnnn.DNG (for --scene dng)')
    p.add_argument('--sigma', type=float, default=0.0, help='Gaussian low-pass of the scene, px')
    p.add_argument('--noise', type=float, default=1.0, help='shot-noise scale (0 = none)')
    p.add_argument('--harness', type=Path, required=True, help='built tools/z7_pixel_align_sim.c')
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args(argv)
    out = a.output.resolve()
    assert out.is_relative_to(ROOT / '.private') and not out.exists(), 'choose a new .private directory'
    out.mkdir(parents=True)
    rng = np.random.default_rng(7)
    F, dc, shape, fx, fy = scene(a.scene, a.dng, a.sigma, rng)
    todo = [(0.0, 0.0)] + shifts()
    bands = out / 'bands.bin'; rows = []
    with bands.open('wb') as fb:
        ref = None
        for i, (sx, sy) in enumerate(todo):
            raw = frame(F, dc, shape, fx, fy, sx, sy, rng, a.noise)
            fb.write(raw[BAND0 - R0:BAND0 - R0 + BAND_ROWS].tobytes())
            pl = planes(raw)
            if ref is None: ref = pl; continue
            px, py = pc_measure(ref, pl)
            rows.append(dict(sx=sx, sy=sy, pc_x=round(px, 3), pc_y=round(py, 3)))
            print(f'{i:2d}/{len(todo) - 1} shift {sx:+.3f},{sy:+.3f}  pc {px:+.3f},{py:+.3f}', flush=True)
    cam = [json.loads(l) for l in subprocess.run([str(a.harness), str(bands), str(len(todo)), str(BAND0)],
                                                 capture_output=True, text=True, check=True).stdout.splitlines()]
    bands.unlink()
    for r, c in zip(rows, cam):
        r.update(cam_x=c['x16'] / 16, cam_y=c['y16'] / 16, cam_error=c['error'], cam_measured=c['measured'])
    # Each method's sign from the whole-plane moves (2 px keeps the colour phase).
    sign = {}
    for m in ('pc', 'cam'):
        r2x = next(r for r in rows if (r['sx'], r['sy']) == (2, 0)); r2y = next(r for r in rows if (r['sx'], r['sy']) == (0, 2))
        sign[m] = (1 if r2x[m + '_x'] > 0 else -1, 1 if r2y[m + '_y'] > 0 else -1)
    for r in rows:
        for m in ('pc', 'cam'):
            r[m + '_err_x'] = round(sign[m][0] * r[m + '_x'] - r['sx'], 3); r[m + '_err_y'] = round(sign[m][1] * r[m + '_y'] - r['sy'], 3)
    summary = {}
    for m in ('pc', 'cam'):
        ex = np.array([r[m + '_err_x'] for r in rows]); ey = np.array([r[m + '_err_y'] for r in rows])
        summary[m] = dict(max_x=round(float(abs(ex).max()), 3), rms_x=round(float(np.sqrt((ex ** 2).mean())), 3),
                          max_y=round(float(abs(ey).max()), 3), rms_y=round(float(np.sqrt((ey ** 2).mean())), 3), sign=sign[m])
    res = dict(scene=a.scene, sigma=a.sigma, noise=a.noise, summary=summary, rows=rows)
    (out / 'result.json').write_text(json.dumps(res, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
