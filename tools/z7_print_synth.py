"""Synthetic printed-page raw windows for the 16-shot placement checks (MIT).

Dark serif text and rules on paper, 4x supersampled; lens Gaussian, 1 px box
aperture, RGGB with a neutral target's channel responses, black level, shot
and read noise. Shifts are exact (Fourier), so a frame's true position is
known. Used by tools/test_z7_pixel_merge16_lk.py and
tools/audit_z7_merge16_lk.py.

Conventions as pixel_merge_lk.h: d (px) means frame(p) = frame0(p + d); the
merge's position o = -d. Window CFA starts at R (even raw row and column).
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

S, N1, CROP, EDGE = 4, 160, 120, 20
WB = (0.55, 1.0, 0.7, 1.0)   # by CFA code: 0 R, 1 G, 2 B, 3 G2
DX, DY = (0, 1, 1, 0), (0, 0, 1, 1)
RAW_W, PACKED_W = 8288, 8288 // 4 * 7
WORDS = 'the quick brown fox jumps over lazy dog calibration sensor pixel shift 1234567890 print'.split()


def table():
    """The series' commanded positions, 1/16 px (pmg16_nominal_table)."""
    return [(-16 * DX[k & 3] - 8 * DX[(k >> 2) & 3], 16 * DY[k & 3] + 8 * DY[(k >> 2) & 3]) for k in range(16)]


def _font(size):
    for name in ('C:/Windows/Fonts/georgia.ttf', 'DejaVuSerif.ttf', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def page(seed, sizes=(10, 30), ink=0.08, paper=0.85):
    rng = np.random.default_rng(seed); n = N1 * S
    im = Image.new('L', (n, n), int(paper * 255)); d = ImageDraw.Draw(im)
    y = int(rng.uniform(0, 10) * S)
    while y < n:
        size = int(rng.uniform(*sizes) * S); font = _font(size); x = int(rng.uniform(0, 30) * S)
        while x < n:
            w = str(rng.choice(WORDS)); d.text((x, y), w, fill=int(ink * 255), font=font)
            x += int(d.textlength(w, font=font)) + int(size * 0.35)
        y += int(size * 1.25)
    for _ in range(3):
        if rng.random() < 0.5:
            yy = int(rng.uniform(0, n)); d.rectangle((0, yy, n, yy + int(rng.uniform(1, 4) * S)), fill=int(ink * 255))
        else:
            xx = int(rng.uniform(0, n)); d.rectangle((xx, 0, xx + int(rng.uniform(1, 4) * S), n), fill=int(ink * 255))
    return np.asarray(im, np.float32) / 255.0


_cy, _cx = np.arange(CROP)[:, None] % 2, np.arange(CROP)[None, :] % 2
CFA = np.where((_cy == 0) & (_cx == 0), 0, np.where((_cy == 1) & (_cx == 1), 2, np.where(_cy == 0, 1, 3)))
GAIN = np.choose(CFA, WB).astype(np.float32)


class Scene:
    """One window's scene: a page (seed) or blank paper (seed None)."""
    def __init__(self, seed, sigma=0.3, paper=0.85):
        n = N1 * S
        L = page(seed) if seed is not None else np.full((n, n), paper, np.float32)
        self.fy = np.fft.fftfreq(n)[:, None].astype(np.float32); self.fx = np.fft.rfftfreq(n)[None, :].astype(np.float32)
        self.F = np.fft.rfft2(L) * np.exp(-2 * np.pi ** 2 * (sigma * S) ** 2 * (self.fx ** 2 + self.fy ** 2)).astype(np.float32)

    def raw(self, d, rng, black=1008, level=2600.0, noise=1.0):
        """CROP x CROP raw samples (black included) of a frame at d = (dx, dy) px."""
        n = N1 * S
        ramp = np.exp(2j * np.pi * (self.fx * S * d[0] + self.fy * S * d[1])).astype(np.complex64)
        pix = np.fft.irfft2(self.F * ramp, s=(n, n)).reshape(N1, S, N1, S).mean((1, 3))[EDGE:EDGE + CROP, EDGE:EDGE + CROP]
        sig = pix * GAIN * level
        sig = sig + rng.standard_normal(sig.shape) * np.sqrt(np.clip(sig, 0, None) * 0.25 * noise + 9)
        return np.clip(np.rint(sig + black), 0, 16383).astype(np.uint16)


def truths(seed, landing=0.15, drift=(0.25, -0.2)):
    """True d (px) of the sixteen frames: commanded, plus landing error and a linear drift."""
    rng = np.random.default_rng(seed); out = [(0.0, 0.0)]
    for k, (tx, ty) in enumerate(table()[1:], 1):
        ox = tx / 16 + rng.uniform(-landing, landing) + drift[0] * k / 15
        oy = ty / 16 + rng.uniform(-landing, landing) + drift[1] * k / 15
        out.append((-ox, -oy))
    return out


def pack(rows):
    """Unpacked 14-bit rows (n x RAW_W) to Nikon's packed bytes (n x PACKED_W)."""
    v = rows.reshape(rows.shape[0], -1, 4).astype(np.uint32); b = np.empty(v.shape[:2] + (7,), np.uint8)
    b[..., 0] = v[..., 0] & 0xff
    b[..., 1] = ((v[..., 0] >> 8) & 0x3f) | ((v[..., 1] & 3) << 6)
    b[..., 2] = (v[..., 1] >> 2) & 0xff
    b[..., 3] = ((v[..., 1] >> 10) & 0xf) | ((v[..., 2] & 0xf) << 4)
    b[..., 4] = (v[..., 2] >> 4) & 0xff
    b[..., 5] = ((v[..., 2] >> 12) & 3) | ((v[..., 3] & 0x3f) << 2)
    b[..., 6] = (v[..., 3] >> 6) & 0xff
    return b.reshape(rows.shape[0], PACKED_W)


def unpack(packed):
    b = packed.reshape(packed.shape[0], -1, 7).astype(np.uint32); out = np.empty(b.shape[:2] + (4,), np.uint16)
    out[..., 0] = (b[..., 0] | b[..., 1] << 8) & 0x3fff
    out[..., 1] = ((b[..., 1] >> 6) | b[..., 2] << 2 | b[..., 3] << 10) & 0x3fff
    out[..., 2] = ((b[..., 3] >> 4) | b[..., 4] << 4 | b[..., 5] << 12) & 0x3fff
    out[..., 3] = (b[..., 5] >> 2) | b[..., 6] << 6
    return out.reshape(packed.shape[0], RAW_W)
