"""Printable pixel-shift calibration target: smooth grey noise (MIT).

Sub-pixel shift measurement is biased when the image holds detail finer than
about 4 sensor pixels per cycle, because each Bayer colour plane samples every
second pixel and that detail aliases (simulate_z7_pixel_align.py). A target of
Gaussian-smoothed random noise has plenty of contrast in every direction and
no fine detail at all, so both the camera's and the PC's measurement work on
it. The PNG carries its DPI, so it prints at the intended physical size.

  make_z7_calibration_target.py --output target.png [--sheets 3] [--paper letter] [--sigma-mm 0.25]

Simulated frames (Dec 3) put both measurements within 1/16 px when the
smoothing covers 2 to 4 sensor pixels. The default set is three letter sheets
(landscape, sigma 0.25 mm, different noise on each, edges fading to white so
the seams add no sharp detail). Taped side by side in one row and framed so
the row fills the frame width (about 10 px per mm), sigma lands near 2.5 px.

Without a printer, --screen W H makes a full-screen image for a monitor. A
monitor's pixel grid is fine, regular detail, so shoot it with the screen
filling the frame width and focus just soft enough that the grid disappears
in magnified live view; the noise (--sigma-px, several sensor pixels) stays.
"""
import argparse, struct, zlib
from pathlib import Path
import numpy as np

PAPER = {'letter': (11.0, 8.5), 'tabloid': (17.0, 11.0), 'a4': (11.69, 8.27), 'a3': (16.54, 11.69)}


def png(path, img, dpi):
    h, w = img.shape
    raw = b''.join(b'\0' + img[y].tobytes() for y in range(h))
    ppm = int(round(dpi / 0.0254))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0)) +
                     chunk(b'pHYs', struct.pack('>IIB', ppm, ppm, 1)) + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b''))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--paper', choices=sorted(PAPER), default='letter')
    p.add_argument('--sigma-mm', type=float, default=0.25, help='smoothing of the noise on paper, mm')
    p.add_argument('--dpi', type=int, default=300)
    p.add_argument('--margin-in', type=float, default=0.25)
    p.add_argument('--seed', type=int, default=1)
    p.add_argument('--sheets', type=int, default=3, help='sheets with different noise, named target-1.png ...')
    p.add_argument('--fade-mm', type=float, default=8.0, help='edge fade to white')
    p.add_argument('--screen', type=int, nargs=2, metavar=('W', 'H'),
                   help='instead of paper: a full-screen image of W x H screen pixels (no fade)')
    p.add_argument('--sigma-px', type=float, default=1.5, help='smoothing in screen pixels (with --screen)')
    a = p.parse_args(argv)
    wi, hi = PAPER[a.paper]
    w, h = int((wi - 2 * a.margin_in) * a.dpi), int((hi - 2 * a.margin_in) * a.dpi)
    s = a.sigma_mm / 25.4 * a.dpi
    if a.screen:
        (w, h), s, a.fade_mm, a.sheets = a.screen, a.sigma_px, 0.0, 1
    fy = np.fft.fftfreq(h)[:, None]; fx = np.fft.rfftfreq(w)[None, :]
    lowpass = np.exp(-2 * np.pi ** 2 * s ** 2 * (fx ** 2 + fy ** 2))
    f = a.fade_mm / 25.4 * a.dpi
    edge = np.minimum(np.minimum(np.arange(h), np.arange(h)[::-1])[:, None], np.minimum(np.arange(w), np.arange(w)[::-1])[None, :])
    t = np.clip(edge / f, 0, 1) if f else np.ones((h, w)); fade = t * t * (3 - 2 * t)           # smoothstep: no hard edge at the seams
    for k in range(a.sheets):
        n = np.random.default_rng(a.seed + k).standard_normal((h, w))
        g = np.fft.irfft2(np.fft.rfft2(n) * lowpass, s=(h, w))
        g = (g - g.mean()) / g.std()
        grey = np.clip(128 + 45 * g, 16, 240)                        # about +/-2.5 sd, no clipped patches
        img = np.rint(255 + (grey - 255) * fade).astype(np.uint8)
        out = a.output if a.sheets == 1 else a.output.with_name(f'{a.output.stem}-{k + 1}{a.output.suffix}')
        png(out, img, a.dpi)
        if a.screen: print(f'{out}: {w}x{h} screen px, sigma {a.sigma_px} px'); continue
        print(f'{out}: {w}x{h} px at {a.dpi} dpi ({wi - 2 * a.margin_in:.2f} x {hi - 2 * a.margin_in:.2f} in), sigma {a.sigma_mm} mm')


if __name__ == '__main__':
    main()
