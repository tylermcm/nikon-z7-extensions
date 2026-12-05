"""Synthetic tests of the 16-shot (2x) in-camera merge (MIT).

Renders one scene as 16 Bayer frames at known shifts (FFT phase ramps, as
simulate_z7_pixel_align.py, plus a 1-px box pixel aperture), runs the module's
own placement and row code through tools/z7_pixel_merge16_host.c, and compares
the 2x result and the 4-shot result (frames 0-3, FFT-upsampled to 2x) with the
scene itself sampled on the 2x lattice. Cases: exact half-pixel positions;
half steps that land 1/8 and 1/4 px off, merged with the nominal table and
with the true positions in the table; the camera's own alignment; streaming
through the camera's row rings. Writes result.json and one cropped PNG to a
new .private folder; deletes its large intermediates.
"""
import argparse, json, subprocess
from pathlib import Path
import numpy as np
from PIL import Image

RAW_W, W, LEFT, TOP, BLACK = 8288, 8256, 16, 8, 1008
R0, ROWS, PAD = 2600, 320, 64            # window holds the probe band (2639-2875)
Y0, Y1 = R0 - TOP + 8, R0 + ROWS - TOP - 8
DX, DY = (0, 1, 1, 0), (0, 0, 1, 1)
WB = (0.55, 1.0, 0.7)
MARGIN = 96                              # 1x columns/rows left out at each edge


def nominal(k):
    c, h = k & 3, (k >> 2) & 3
    return -DX[c] - DX[h] / 2, DY[c] + DY[h] / 2


def positions(err):
    """Frame shifts (content moves by s) when every half step lands err px long."""
    out = []
    for k in range(16):
        sx, sy = nominal(k); h = (k >> 2) & 3
        out.append((sx - err * DX[h], sy + err * DY[h]))
    return out


def make_scene(kind, sigma, rng):
    """Scene spectrum on a 2x grid (fine sample j is raw position j/2), so it
    can hold detail up to 1 cycle per raw pixel, above the 1x limit."""
    shape = (2 * (ROWS + 2 * PAD), 2 * (RAW_W + 2 * PAD))
    fy = np.fft.fftfreq(shape[0])[:, None]; fx = np.fft.rfftfreq(shape[1])[None, :]
    if kind == 'noise':   # Gaussian low-pass, sigma in raw px
        F = np.fft.rfft2(rng.standard_normal(shape))
        F *= np.exp(-2 * np.pi ** 2 * (2 * sigma) ** 2 * (fx ** 2 + fy ** 2))
    else:   # grating along x, sigma cycles per raw pixel
        n = round(sigma / 2 * shape[1]); x = np.arange(shape[1])
        F = np.fft.rfft2(np.tile(np.cos(2 * np.pi * n * x / shape[1]), (shape[0], 1)))
    F *= np.sinc(2 * fx) * np.sinc(2 * fy)               # 1-px box pixel aperture
    base = np.fft.irfft2(F, s=shape)
    F *= 900 / base.std()
    return F, shape, fx, fy


def fine(F, shape, fx, fy, sx, sy):
    """Aperture-filtered scene on the fine grid, content moved by (sx, sy) raw px."""
    g = np.fft.irfft2(F * np.exp(-2j * np.pi * (fx * 2 * sx + fy * 2 * sy)), s=shape)
    return g[2 * PAD:-2 * PAD, 2 * PAD:-2 * PAD]


def render(F, shape, fx, fy, sx, sy):
    """Raw-pixel samples of the scene channels (R, G, B, black excluded)."""
    g = fine(F, shape, fx, fy, sx, sy)[::2, ::2]
    return [g * w + 2500 * w for w in WB]


def bayer(ch):
    y = np.arange(ROWS)[:, None] % 2; x = np.arange(RAW_W)[None, :] % 2
    raw = np.where((y == 0) & (x == 0), ch[0], np.where((y == 1) & (x == 1), ch[2], ch[1]))
    return np.clip(np.rint(raw + BLACK), 0, 16383).astype(np.uint16)


def truth2x(F, shape, fx, fy):
    """Scene on the 2x lattice for output rows Y0..Y1 (all columns)."""
    g = fine(F, shape, fx, fy, 0, 0)
    t = g[2 * (TOP + Y0 - R0):2 * (TOP + Y1 - R0), 2 * LEFT:2 * (LEFT + W)]
    return np.stack([t * w + 2500 * w for w in WB], -1)


def lin(path, rows, cols):
    return np.fromfile(path, '<u2').reshape(rows, cols, 3).astype(np.float64) / 4 - BLACK


def upsample2(img):
    """Band-limited 2x upsampling per channel (FFT zero padding)."""
    h, w, _ = img.shape; out = np.zeros((2 * h, 2 * w, 3))
    for c in range(3):
        F = np.fft.fftshift(np.fft.fft2(img[..., c]))
        G = np.zeros((2 * h, 2 * w), complex); G[h // 2:h // 2 + h, w // 2:w // 2 + w] = F
        out[..., c] = np.real(np.fft.ifft2(np.fft.ifftshift(G))) * 4
    return out


def score(img, truth):
    m = 2 * MARGIN; d = (img - truth)[m:-m, m:-m]; t = truth[m:-m, m:-m]
    rmse = float(np.sqrt((d ** 2).mean())); rng = float(t.max() - t.min())
    g = float(np.sqrt((d[..., 1] ** 2).mean()))
    return dict(rmse=round(rmse, 2), rmse_g=round(g, 2), psnr=round(20 * np.log10(rng / rmse), 2))


def grating(img, truth, f0):
    """Amplitude at the true frequency and at its 1x alias, relative to the scene (green)."""
    m = 2 * MARGIN
    def amp(a, f):
        p = a[m:-m, m:-m, 1].mean(0); x = np.arange(p.size) / 2   # raw-pixel units
        return abs(np.exp(-2j * np.pi * f * x) @ (p - p.mean())) * 2 / p.size
    a0 = amp(truth, f0)
    return dict(true_freq=round(amp(img, f0) / a0, 3), alias_freq=round(amp(img, 1 - f0) / a0, 3))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--harness', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args(argv)
    out = a.output.resolve(); out.mkdir(parents=True)
    rng = np.random.default_rng(16)
    results = dict(window=dict(r0=R0, rows=ROWS, y0=Y0, y1=Y1), aperture='1 px box', noise='none', scenes={})
    frames, o16, o4 = out / 'frames.bin', out / 'out16.bin', out / 'out4.bin'

    def run(table=None, extra=()):
        args = [str(a.harness), str(frames), str(R0), str(ROWS), str(Y0), str(Y1), str(o16), '--four', str(o4)]
        if table is not None:
            tf = out / 'table.txt'; tf.write_text(''.join(f'{round(x * 16)} {round(y * 16)}\n' for x, y in table)); args += ['--table', str(tf)]
        r = subprocess.run(args + list(extra), capture_output=True, text=True)
        if r.returncode: raise RuntimeError(r.stderr)
        return json.loads(r.stdout)

    for kind, param in (('noise', 0.5), ('grating', 0.6)):
        F, shape, fx, fy = make_scene(kind, param, rng)
        truth = truth2x(F, shape, fx, fy)
        rows = 2 * (Y1 - Y0); res = {}
        for err in (0.0, 0.125, 0.25):
            pos = positions(err)
            with frames.open('wb') as fb:
                for sx, sy in pos: fb.write(bayer(render(F, shape, fx, fy, sx, sy)).tobytes())
            cases = [('nominal table', None, ()), ('true positions in table', pos, ())]
            if err: cases.append(('true positions, nearest', pos, ('--nearest',)))
            if kind == 'noise':
                cases += [('camera alignment, measured', None, ('--align', '--mode', '1')),
                          ('camera alignment, table + common shift', None, ('--align', '--mode', '2'))]
            if not err: cases.append(('ring check', None, ('--ring', '4', '--headers', str(out / 'headers.bin'))))
            for name, table, extra in cases:
                info = run(table, extra)
                row = dict(plans=info['plans'], error=info['error'])
                if 'ring' in info: row['ring'] = info['ring']; row['headers'] = info['headers']
                if '--align' in extra: row['measured_pos16'] = info['pos']
                if info['error']: res[f'err {err}: {name}'] = row; continue
                img16 = lin(o16, rows, 2 * W)
                row['16-shot'] = score(img16, truth)
                if kind == 'grating': row['16-shot'].update(grating(img16, truth, param))
                if name == 'nominal table':
                    img4 = upsample2(lin(o4, Y1 - Y0, W))
                    row['4-shot'] = score(img4, truth)
                    if kind == 'grating': row['4-shot'].update(grating(img4, truth, param))
                    if err == 0 and kind == 'noise':   # one cropped sample: truth | 16-shot | 4-shot
                        y, x = 2 * MARGIN, 2 * 4000; s = 192
                        tiles = [t[y:y + s, x:x + s, 1] for t in (truth, img16, img4)]
                        lo, hi = np.percentile(tiles[0], (1, 99))
                        strip = np.concatenate([np.clip((t - lo) / (hi - lo), 0, 1) for t in tiles], 1)
                        Image.fromarray((strip * 255).astype(np.uint8)).resize((3 * s * 2, s * 2), Image.NEAREST).save(out / 'crop_truth_16shot_4shot.png')
                res[f'err {err}: {name}'] = row
                print(kind, err, name, {k: v for k, v in row.items() if k in ('16-shot', '4-shot', 'ring', 'error')}, flush=True)
                (out / 'result.json').write_text(json.dumps(dict(results, partial=dict(kind=kind, rows=res)), indent=1))
        results['scenes'][f'{kind} {param}'] = res
        (out / 'result.json').write_text(json.dumps(results, indent=1) + '\n')
    for f in (frames, o16, o4): f.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
