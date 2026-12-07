r"""Turn Z7 RAW recorder files (A:\Z7RF<log digit><n>.RAW) into CinemaDNG sequences lined up with the camera's
own MP4: one 16-bit DNG per movie frame, the MP4's sound as a WAV, a frame report and a quick-look preview (MIT).

  python z7_raw_video_export.py Z7RF31.RAW [--log Z7RVP3.DAT] [--movie DSC_1234.MP4] [--out DIR]
  python z7_raw_video_export.py --card DIR [--out DIR]          (every Z7RF file in a copy of the card)

Output, per RAW file (the folder is refused if it already exists, unless --overwrite):
  <out>/<Z7RFnn>_CinemaDNG/<Z7RFnn>_000000.dng ...   one DNG per frame of the movie's timeline, numbered from 0
  <out>/<Z7RFnn>_CinemaDNG/<Z7RFnn>.wav              the MP4's sound for exactly those frames (with --movie)
  <out>/<Z7RFnn>_CinemaDNG/<Z7RFnn>_frames.csv       where every DNG came from (record, copy, black) and why
  <out>/<Z7RFnn>_preview.mp4                         a developed quick look with the sound (--compare: the
                                                     camera's MP4 beside it, same frames)
  <out>/<Z7RFnn>_export.json                         the settings and checks of the export
In DaVinci Resolve, add the _CinemaDNG folder to the media pool (it is one clip, with the WAV) and set the clip's
RAW decode to "As shot" or "Clip"; other editors that open CinemaDNG or DNG sequences work the same way.

Timeline. The recorder writes the frames it can, not every frame: the probe log's FRAME records give the time each
written bank was seen (seen_us) and which of the 4 PREVIEW banks it was. The record with the shortest
poll gap goes to movie frame ceil((seen_us - REC_START us) / period) (a first rule: camera run 1's clips were too
still and short to confirm it against the MP4), and the others follow by the number of frames s >= 1 closest to their time step (from the middle
of each poll gap) with s = (bank - previous bank) mod 4 (the banks cycle 0..3, so a frame count is exact while the
time error stays under 2 frames). With --movie the whole clip's
offset is then checked against the MP4 pictures (-3..+3 frames; one picture shift fitted per offset to all sampled
records) and moved when one offset clearly fits better (--offset sets it). A still scene fits every offset about
equally: the check then says "not decisive" and the log timing stays. Frames the recorder did not write, and records the log does not trust (TORN, LATE, ENDED, short,
write error, BYTES mismatch; --keep-untrusted keeps them), are filled with the previous written frame (--fill
black: a black frame), so the sequence keeps the movie's frame count and stays in sync with the sound.

Pixels and color. Packed RAW12 as the sensor DMA stored it (upstream's unpack order, z7_raw12_to_dng.py), RGGB at
the bank origin (checked against the camera's MP4 on camera run 1: color correlation 0.82/0.86 for RGGB, negative
for the other three orders), black 252, white 4095. ColorMatrix1 is Adobe's Nikon Z 7 matrix (D65): LibRaw 0.22
gives these numbers for a Z7 NEF, the same as for the Z 7II (one sensor). AsShotNeutral and BaselineExposure
come from the MP4 by default (--wb movie: gains and an exposure so that the developed picture's average color and
brightness match the camera's own movie frame), otherwise gray world (--wb gray) or --neutral R G B; --baseline-ev
sets the exposure. Each DNG carries the CinemaDNG FrameRate (the MP4's, e.g. 30000/1001), TimeCodes (position on
the movie's timeline) and ReelName tags.

Needs numpy, and ffmpeg for anything with the movie (--ffmpeg PATH, or ffmpeg on the PATH, or Z7_FFMPEG).
"""
import argparse
import csv
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import decode_z7_rawprobe as rp  # noqa: E402
import z7_raw12_to_dng as rd  # noqa: E402
import z7_raw_rec_to_dng as rr  # noqa: E402

M32 = 0xFFFFFFFF
BANKS = 4                       # PREVIEW banks 0..3 (registers 4..7 repeat them)
NIKON_RATES = (Fraction(24000, 1001), Fraction(25), Fraction(30000, 1001), Fraction(24), Fraction(30),
               Fraction(50), Fraction(60000, 1001), Fraction(60))
LOG_RATES = (Fraction(24000, 1001), Fraction(25), Fraction(30000, 1001))   # what the recorder arms on (<= 30p)
THUMB_W, THUMB_H = 480, 270      # 240 x 135 could not tell offset 0 from +1 on camera run 1 (still scene)
SEARCH = 3                      # content check: offsets -3..+3 movie frames
DECISIVE = 0.02                 # best total score must beat the runner-up by this much per sampled record
FRAME_RATE_TAG, TIME_CODES_TAG, REEL_NAME_TAG, BASELINE_EXPOSURE_TAG = 51044, 51043, 51081, 50730
XYZ_TO_SRGB = np.array([[3.2404542, -1.5371385, -0.4985314], [-0.9692660, 1.8760108, 0.0415560],
                        [0.0556434, -0.2040259, 1.0572252]])
SRGB_TO_XYZ = np.linalg.inv(XYZ_TO_SRGB)


# ---- rates and timecode ---------------------------------------------------------------------------------------
def snap_rate(fps, choices=NIKON_RATES, tol=0.02):
    """A measured or printed rate (29.97, '30000/1001', 23.98) -> the exact Fraction it stands for, or None."""
    if isinstance(fps, str):
        fps = Fraction(fps) if '/' in fps else float(fps)
    best = min(choices, key=lambda f: abs(float(f) - float(fps)))
    return best if abs(float(best) - float(fps)) <= tol * float(best) else None


def nearest_log_rate(fps):
    """The recorder's measured fps (log intervals) -> the nearest rate it can arm on (23.976, 25, 29.97)."""
    return min(LOG_RATES, key=lambda f: abs(float(f) - fps))


def timecode_bytes(frame, fps):
    """CinemaDNG TimeCodes (SMPTE 331 order: frames, seconds, minutes, hours as packed BCD, then 4 user bytes) for a
    frame number counted from 00:00:00:00, non-drop, at the nominal rate (24 for 23.976, 30 for 29.97)."""
    base = math.ceil(fps)
    f, sec = frame % base, frame // base
    vals = (f, sec % 60, sec // 60 % 60, sec // 3600 % 24)
    return bytes(((v // 10) << 4) | (v % 10) for v in vals) + b'\0\0\0\0'


def timecode_text(frame, fps):
    base = math.ceil(fps)
    f, sec = frame % base, frame // base
    return '%02d:%02d:%02d:%02d' % (sec // 3600 % 24, sec // 60 % 60, sec % 60, f)


# ---- timeline ------------------------------------------------------------------------------------------------
def first_position(seen_us, rec_start_us, period_us):
    """Movie frame of a written record: the first frame whose start is at or after the time the module saw the bank
    complete, relative to REC_START. A first rule, not yet confirmed: content_offset checks it when the scene moves."""
    dt = (seen_us - rec_start_us) & M32
    return max(0, math.ceil(dt / period_us - 1e-9))


def record_time(f):
    """When the bank most likely completed: the middle of the poll gap before the module saw the change."""
    return f['seen_us'] - (f.get('gap_us') or 0) / 2


def frame_steps(frames, period_us, banks=BANKS):
    """Movie frames between consecutive written records: s >= 1, s = (bank - previous bank) mod banks, closest to
    the time step / period (times from record_time). Returns (steps, notes)."""
    steps, notes = [], []
    for a, b in zip(frames, frames[1:]):
        d = ((record_time(b) - record_time(a)) % (M32 + 1)) / period_us
        want = (b['bank'] - a['bank']) % banks
        cands = [s for s in range(1, max(2, int(d) + 2 * banks + 1)) if s % banks == want]
        if not cands:
            cands = [banks]
        s = min(cands, key=lambda x: (abs(x - d), x))
        if abs(s - d) > 1.0:
            notes.append('record %d: %.2f frame periods after record %d but bank %d -> %d; used %d' % (
                b['ordinal'], d, a['ordinal'], a['bank'], b['bank'], s))
        steps.append(s)
    return steps, notes


def positions_from_log(frames, rec_start_us, period_us, banks=BANKS):
    """Movie frame of every record (by ordinal): (positions, notes). The record with the shortest poll gap (its time
    is the most precise) is placed by first_position; the others follow by frame_steps. Without a REC_START time
    (rec_start_us None) record 0 is frame 0."""
    if not frames:
        return [], []
    steps, notes = frame_steps(frames, period_us, banks)
    pos = [0]
    for s in steps:
        pos.append(pos[-1] + s)
    if rec_start_us is None:
        return pos, notes
    anchor = min(range(len(frames)), key=lambda k: (frames[k].get('gap_us') or 0, k))
    move = first_position(frames[anchor]['seen_us'], rec_start_us, period_us) - pos[anchor]
    return [p + move for p in pos], notes


def plan_sequence(positions, usable, fill='previous'):
    """One entry per movie frame from the first to the last usable record:
    (movie_frame, record or None, source) with source 'record', 'copy' (of the previous usable record) or 'black'.
    positions[k] is the movie frame of record k; usable[k] says whether record k may be used."""
    use = [(p, k) for k, p in enumerate(positions) if usable[k]]
    if not use:
        return []
    by_pos = {}
    for p, k in use:
        by_pos.setdefault(p, k)       # a repeated position keeps the first record (cannot happen with steps >= 1)
    out, last = [], None
    for p in range(use[0][0], use[-1][0] + 1):
        k = by_pos.get(p)
        if k is not None:
            out.append((p, k, 'record'))
            last = k
        elif fill == 'previous':
            out.append((p, last, 'copy'))
        else:
            out.append((p, None, 'black'))
    return out


# ---- pixels and color ----------------------------------------------------------------------------------------
def unpack(frame, w, h, stride):
    """Packed RAW12 frame -> uint16 (h, w)."""
    a = np.frombuffer(frame, dtype=np.uint8, count=stride * h).reshape(h, stride)[:, :w * 3 // 2]
    a = a.reshape(h, w // 2, 3).astype(np.uint16)
    out = np.empty((h, w), dtype=np.uint16)
    out[:, 0::2] = a[..., 0] | ((a[..., 1] & 15) << 8)
    out[:, 1::2] = (a[..., 1] >> 4) | (a[..., 2] << 4)
    return out


def binned(px, pattern='RGGB'):
    """(h, w) CFA -> (h/2, w/2, 3) float camera RGB (R, mean of the two G, B per 2x2 cell)."""
    planes = {}
    for i, ch in enumerate(pattern):
        planes.setdefault(ch, []).append(px[i >> 1::2, i & 1::2].astype(np.float64))
    return np.dstack([planes['R'][0], (planes['G'][0] + planes['G'][1]) / 2, planes['B'][0]])


def cam_to_srgb(matrix=rd.Z7_MATRIX):
    """White-balanced camera RGB -> linear sRGB (dcraw's way: rows of camera-from-sRGB normalized to 1)."""
    m = np.array(matrix, float).reshape(3, 3) / 10000
    c = m @ SRGB_TO_XYZ
    c = c / c.sum(axis=1, keepdims=True)
    return np.linalg.inv(c)


def srgb_encode(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def srgb_decode(x):
    return np.where(x <= 0.04045, x / 12.92, np.power((x + 0.055) / 1.055, 2.4))


def develop(cam, black, white, neutral, ev, C):
    """Binned camera RGB -> sRGB uint8: black and white levels, 1/neutral white balance, 2**ev, matrix, gamma."""
    lin = (cam - black) / float(white - black)
    lin = np.clip(lin, 0, None) * (np.array([1 / n for n in neutral]) * 2.0 ** ev)
    rgb = np.einsum('ij,yxj->yxi', C, np.minimum(lin, 1.0))
    return (srgb_encode(rgb) * 255 + 0.5).astype(np.uint8)


def area_resize(img, w, h):
    """Mean-pool an (H, W[, C]) float image to (h, w)."""
    H, W = img.shape[:2]
    ys = (np.arange(h + 1) * H) // h
    xs = (np.arange(w + 1) * W) // w
    c = np.cumsum(np.cumsum(np.pad(img, ((1, 0), (1, 0)) + ((0, 0),) * (img.ndim - 2)), 0), 1)
    tot = c[ys[1:]][:, xs[1:]] - c[ys[:-1]][:, xs[1:]] - c[ys[1:]][:, xs[:-1]] + c[ys[:-1]][:, xs[:-1]]
    area = np.outer(np.diff(ys), np.diff(xs))
    return tot / (area[..., None] if img.ndim == 3 else area)


def gray_world(cam, black):
    m = np.clip(cam.reshape(-1, 3).mean(axis=0) - black, 1e-6, None)
    return (m[0] / m[1], 1.0, m[2] / m[1])


def auto_ev(cam, black, white, neutral, target=0.9):
    """Exposure that puts the 99th percentile of the white-balanced green at target."""
    g = (cam[..., 1] - black) / float(white - black) / neutral[1]
    p = float(np.percentile(g, 99))
    return math.log2(target / p) if p > 1e-6 else 0.0


def wb_from_movie(cam_mean, movie_lin_mean, C):
    """Gains g (camera side) with C @ (cam_mean * g) = movie_lin_mean -> (neutral, ev) or None.
    cam_mean: black-subtracted camera RGB scaled to 0..1; movie_lin_mean: linear sRGB of the same area."""
    target = np.linalg.solve(C, np.asarray(movie_lin_mean, float))
    cm = np.asarray(cam_mean, float)
    if (target <= 0).any() or (cm <= 0).any():
        return None
    g = target / cm
    neutral = (g[1] / g[0], 1.0, g[1] / g[2])
    return neutral, math.log2(g[1])


# ---- DNG -----------------------------------------------------------------------------------------------------
def _srat(x, den=1000000):
    return (int(round(x * den)), den)


def cdng_bytes(px, pattern='RGGB', black=rd.DEFAULT_BLACK, white=rd.DEFAULT_WHITE, matrix=rd.Z7_MATRIX,
               neutral=(1.0, 1.0, 1.0), ev=0.0, fps=Fraction(30000, 1001), frame=0, reel='', description=''):
    """One CinemaDNG frame: uncompressed 16-bit CFA, little-endian, one strip."""
    h, w = px.shape
    tags = [
        (254, 4, [0]), (256, 4, [w]), (257, 4, [h]), (258, 3, [16]), (259, 3, [1]), (262, 3, [32803]),
        (271, 2, 'NIKON CORPORATION'), (272, 2, 'NIKON Z 7'), (273, 4, [0]), (274, 3, [1]), (277, 3, [1]),
        (278, 4, [h]), (279, 4, [w * h * 2]), (284, 3, [1]), (305, 2, 'z7_raw_video_export.py'),
        (33421, 3, [2, 2]), (33422, 1, [rd.CFA_CODE[c] for c in pattern]),
        (50706, 1, [1, 4, 0, 0]), (50707, 1, [1, 1, 0, 0]), (50708, 2, 'Nikon Z 7 RAW video'),
        (50710, 1, [0, 1, 2]), (50711, 3, [1]), (50714, 3, [black]), (50717, 4, [white]),
        (50719, 4, [0, 0]), (50720, 4, [w, h]), (50721, 10, [(m, 10000) for m in matrix]),
        (50728, 5, [_srat(x) for x in neutral]), (BASELINE_EXPOSURE_TAG, 10, [_srat(ev, 1000)]),
        (50778, 3, [21]), (50829, 4, [0, 0, h, w]),
        (TIME_CODES_TAG, 1, list(timecode_bytes(frame, fps))),
        (FRAME_RATE_TAG, 10, [(fps.numerator, fps.denominator)])]
    if reel:
        tags.append((REEL_NAME_TAG, 2, reel))
    if description:
        tags.append((270, 2, description))
    return rd.tiff_bytes(tags, px.astype('<u2').tobytes())


# ---- the movie (ffmpeg) --------------------------------------------------------------------------------------
def find_ffmpeg(arg=None):
    for c in (arg, os.environ.get('Z7_FFMPEG'), shutil.which('ffmpeg')):
        if c and Path(c).exists():
            return str(c)
    return None


def movie_info(ffmpeg, path):
    """{'fps': Fraction, 'duration': s, 'audio': bool, 'created': epoch s or None, 'w', 'h'} from ffmpeg -i."""
    p = subprocess.run([ffmpeg, '-hide_banner', '-i', str(path)], capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    t = p.stderr
    out = {'fps': None, 'duration': None, 'audio': ' Audio: ' in t, 'created': None, 'w': None, 'h': None}
    m = re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)', t)
    if m:
        out['duration'] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    v = re.search(r'Video: .*?, (\d+)x(\d+)[ ,].*?, ([\d.]+) fps', t)
    if v:
        out['w'], out['h'] = int(v.group(1)), int(v.group(2))
        out['fps'] = snap_rate(v.group(3))
    c = re.search(r'creation_time\s*:\s*(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)', t)
    if c:
        out['created'] = datetime.strptime(c.group(1), '%Y-%m-%dT%H:%M:%S').timestamp()
    return out


def movie_thumbs(ffmpeg, path, fps, first=0, count=None, w=THUMB_W, h=THUMB_H):
    """Movie frames first.. (count of them, or to the end) as (n, h, w, 3) uint8 RGB (BT.709 full range in, as
    Nikon writes it). Frame n of a Nikon MP4 is at n / fps exactly; the seek asks for a quarter frame early."""
    seek = ['-ss', '%.6f' % max(0.0, (first - 0.25) / float(fps))] if first > 0 else []
    take = ['-frames:v', str(count)] if count else []
    p = subprocess.run([ffmpeg, '-v', 'error'] + seek + ['-i', str(path), '-map', '0:v:0', '-vsync', '0'] + take +
                       ['-vf',
                        'scale=%d:%d:in_color_matrix=bt709:in_range=full:out_range=full:flags=area' % (w, h),
                        '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True)
    if p.returncode:
        raise RuntimeError('ffmpeg could not decode %s: %s' % (path, p.stderr.decode(errors='replace')[-400:]))
    n = len(p.stdout) // (w * h * 3)
    return np.frombuffer(p.stdout[:n * w * h * 3], dtype=np.uint8).reshape(n, h, w, 3)


def export_wav(ffmpeg, movie, start_s, dur_s, out):
    subprocess.run([ffmpeg, '-v', 'error', '-y', '-ss', '%.6f' % start_s, '-i', str(movie), '-t', '%.6f' % dur_s,
                    '-map', '0:a:0', '-c:a', 'pcm_s16le', '-ar', '48000', str(out)], check=True)


class MovieFrames:
    """Thumbnails of movie frames base .. base + len - 1, looked up by movie frame number."""
    def __init__(self, base, arr, total=None):
        self.base, self.arr, self.total = base, arr, total

    def get(self, p):
        i = p - self.base
        return self.arr[i] if 0 <= i < len(self.arr) else None


# ---- content check against the movie -------------------------------------------------------------------------
def _grad(img):
    gy, gx = np.gradient(img)
    return np.hypot(gx, gy)


def _ncc(a, b):
    a = a - a.mean()
    b = b - b.mean()
    d = math.sqrt(float((a * a).sum() * (b * b).sum()))
    return float((a * b).sum()) / d if d else 0.0


def _shift(pairs):
    """One integer (dy, dx) moving each b onto its a, for a list of (a, b) image pairs: phase correlation with the
    normalized cross-power spectra of all pairs summed."""
    acc = None
    for a, b in pairs:
        R = np.fft.fft2(a - a.mean()) * np.conj(np.fft.fft2(b - b.mean()))
        R = R / (np.abs(R) + 1e-9)
        acc = R if acc is None else acc + R
    r = np.fft.ifft2(acc).real
    H, W = r.shape
    dy, dx = np.unravel_index(int(np.argmax(r)), r.shape)
    return (dy - H if dy > H // 2 else dy), (dx - W if dx > W // 2 else dx)


def _roll_valid(img, dy, dx):
    """img moved by (dy, dx) and a mask of the pixels that came from inside it."""
    H, W = img.shape[:2]
    out = np.roll(np.roll(img, dy, 0), dx, 1)
    m = np.zeros((H, W), bool)
    m[max(0, dy) + 2:H + min(0, dy) - 2, max(0, dx) + 2:W + min(0, dx) - 2] = True
    return out, m


def raw_luma_thumb(cam, black, white):
    """Binned camera RGB -> THUMB_H x THUMB_W perceptual luma (the MP4 shows the same field: camera run 1 scale
    1.076 = 2070/1920 within 0.3%)."""
    lin = np.clip((cam - black) / float(white - black), 0, None)
    t = area_resize(lin.mean(axis=2), THUMB_W, THUMB_H)
    return np.sqrt(t / max(1e-6, float(np.percentile(t, 99.5))))


def content_offset(raw_thumbs, positions, movie, search=SEARCH):
    """raw_thumbs: {record: luma thumb}; positions: movie frame per record; movie: MovieFrames.
    For each offset one picture shift is fitted to all sampled records against their movie frames at that offset
    (the RAW-to-MP4 mapping is fixed within a clip), then every record is scored (gradient correlation) with it.
    A still scene fits every offset about equally: then the result is not decisive and the log timing stays.
    Returns (offset, scores {offset: mean ncc}, shift (dy, dx) of the chosen offset, decisive)."""
    def lum(p):
        t = movie.get(p)
        return None if t is None else _grad(t.astype(np.float64).mean(axis=2) / 255)
    ks = sorted(raw_thumbs)
    graw = {k: _grad(raw_thumbs[k]) for k in ks}
    scores, shifts = {}, {}
    for off in range(-search, search + 1):
        pairs = [(graw[k], lum(positions[k] + off)) for k in ks]
        pairs = [(a, b) for a, b in pairs if b is not None]
        if len(pairs) < max(1, len(ks) // 2):
            continue
        dy, dx = _shift(pairs)
        vals = []
        for a, t in pairs:
            m, valid = _roll_valid(t, dy, dx)
            vals.append(_ncc(a[valid], m[valid]))
        if vals:
            scores[off], shifts[off] = sum(vals) / len(vals), (int(dy), int(dx))
    if not scores:
        return 0, {}, (0, 0), False
    order = sorted(scores, key=lambda o: -scores[o])
    best = order[0]
    decisive = len(order) > 1 and scores[best] - scores[order[1]] >= DECISIVE and scores[best] > 0.2
    off = best if decisive else (0 if 0 in scores else best)
    return off, scores, shifts[off], decisive


def movie_wb(cam, black, white, thumb_rgb, shift, C):
    """AsShotNeutral and BaselineExposure that make this record's developed picture match its movie frame
    (average color and brightness over the overlap, edges and clipped pixels left out)."""
    lin = np.clip((cam - black) / float(white - black), 0, None)
    t = area_resize(lin, THUMB_W, THUMB_H)
    sat = area_resize((cam.max(axis=2) >= white - 8).astype(float), THUMB_W, THUMB_H) > 0
    ref = srgb_decode(thumb_rgb.astype(np.float64) / 255)
    ref, valid = _roll_valid(ref, *shift)
    ok = valid & ~sat & (ref.max(axis=2) < 0.98)
    ok[:THUMB_H // 10], ok[-THUMB_H // 10:], ok[:, :THUMB_W // 10], ok[:, -THUMB_W // 10:] = False, False, False, False
    if ok.sum() < 100:
        return None
    return wb_from_movie(t[ok].mean(axis=0), ref[ok].mean(axis=0), C)


# ---- card mode: which MP4 belongs to which clip --------------------------------------------------------------
def pair_clips(clips, movies, dur_tol=1.5, gap_tol=2.5):
    """clips: [(clip, start_ms, duration_s or None)] of one log in order; movies: [(name, created epoch s or None,
    duration_s)] in file order. Finds the run of len(clips) consecutive movies whose durations and start spacing
    fit. Returns ({clip: movie name}, cost, problem or None)."""
    m = len(clips)
    fits = []
    for j in range(len(movies) - m + 1):
        win, cost, ok = movies[j:j + m], 0.0, True
        for (c, st, du), (_, cr, md) in zip(clips, win):
            if du is not None and md is not None:
                e = abs(du - md)
                ok &= e <= dur_tol
                cost += e
        if all(x[1] is not None for x in win):
            for (c, st, du), (_, cr, md) in zip(clips[1:], win[1:]):
                e = abs((st - clips[0][1]) / 1000 - (cr - win[0][1]))
                ok &= e <= gap_tol
                cost += e
        if ok:
            fits.append((cost, j))
    if not fits:
        return {}, None, 'no run of %d consecutive movies fits the log (durations and start times)' % m
    fits.sort()
    if len(fits) > 1 and fits[1][0] - fits[0][0] < 0.5:
        return {}, fits[0][0], 'ambiguous: movies %s and %s fit about equally' % (
            movies[fits[0][1]][0], movies[fits[1][1]][0])
    j = fits[0][1]
    return {c[0]: movies[j + i][0] for i, c in enumerate(clips)}, fits[0][0], None


# ---- one RAW file --------------------------------------------------------------------------------------------
def log_for(raw_path, log_index):
    name = 'Z7RVP.DAT' if log_index == 0 else 'Z7RVP%d.DAT' % log_index
    p = raw_path.with_name(name)
    return p if p.exists() else None


def load_clip(raw_path, log_path):
    """(data, head, n records, clip summary, FRAME records by ordinal, REC_START us, notes)."""
    data = raw_path.read_bytes()
    h = rr.parse_head(data)
    if h is None:
        raise ValueError('%s: shorter than the header' % raw_path.name)
    err, warn = rr.check_head(h, len(data))
    if err:
        raise ValueError('%s: %s' % (raw_path.name, '; '.join(err)))
    n, part = rr.records(h, len(data))
    if part >= h['stride'] * h['h']:
        n += 1
    notes = list(warn)
    name = rp.rf_name(h['log_index'], h['file_number'])
    clip, frames, start_us, bad = None, {}, None, set()
    if log_path:
        r, clip, probs = rr.log_clip(log_path, name)
        notes += probs
        if clip is None:
            notes.append('no clip in %s opened %s: frames taken as consecutive' % (log_path.name, name))
        else:
            frames = {f['ordinal']: f for f in r['frames'] if f['clip'] == clip['clip']}
            snaps = [s for s in r['snapshots'] if s['reason_name'] == 'REC_START' and s['clip'] == clip['clip']]
            if snaps:
                start_us = snaps[0]['us']
            else:
                notes.append('no REC_START snapshot in the log: the sequence starts at movie frame 0 '
                             '(gaps between records still from the log; the sound may be off)')
            for c, v in rr.byte_checks(data, h, clip['raw'].get('byte_checks', []), n):
                if v == 'MISMATCH':
                    bad.add(c['ordinal'])
    return data, h, n, clip, frames, start_us, bad, notes


def export_one(raw_path, log_path, movie_path, out_dir, a, ffmpeg):
    data, h, n, clip, frames, start_us, bad, notes = load_clip(raw_path, log_path)
    stem = raw_path.stem
    w, hh, st = h['w'], h['h'], h['stride']
    fb = st * hh
    pattern, black, white = a.frame_cfa, a.black, a.white
    C = cam_to_srgb()
    rep = {'raw': raw_path.name, 'records': n, 'log': log_path.name if log_path else None,
           'movie': movie_path.name if movie_path else None, 'clip': clip['clip'] if clip else None, 'notes': notes}

    def frame(k):
        off = h['header_bytes'] + k * h['record_bytes']
        return unpack(data[off:off + fb], w, hh, st)

    # the movie
    minfo, thumbs = None, None
    if movie_path:
        minfo = movie_info(ffmpeg, movie_path)
        rep['movie_info'] = {k: (str(v) if isinstance(v, Fraction) else v) for k, v in minfo.items()}
    # rate
    if a.fps:
        fps = snap_rate(a.fps) or Fraction(a.fps)
        how = '--fps'
    elif minfo and minfo['fps']:
        fps, how = minfo['fps'], 'the movie'
    else:
        fl = [frames[k] for k in sorted(frames)]
        d = sorted(((y['seen_us'] - x['seen_us']) & M32) for x, y in zip(fl, fl[1:]))
        fps = nearest_log_rate(1e6 / d[len(d) // 2]) if d else Fraction(30000, 1001)
        how = 'the log (nearest recorder rate)' if d else 'default'
    period = 1e6 / float(fps)
    rep['fps'] = '%d/%d' % (fps.numerator, fps.denominator)
    print('  rate %s fps (%.3f) from %s' % (rep['fps'], float(fps), how))

    # positions
    if frames and all(k in frames for k in range(n)):
        positions, pn = positions_from_log([frames[k] for k in range(n)], start_us, period)
        notes += pn
        timing = 'log'
    else:
        if frames:
            notes.append('the log has %d FRAME records for %d file records: frames taken as consecutive'
                         % (len(frames), n))
        positions, timing = list(range(n)), 'consecutive'
    rep['timing'] = timing

    def trusted(k):
        f = frames.get(k)
        return (f is None or rp.frame_trusted(f)) and k not in bad
    usable = [a.keep_untrusted or trusted(k) for k in range(n)]
    if not any(usable):
        print('  no usable record (all untrusted; --keep-untrusted uses them anyway)')
        rep['error'] = 'no usable record'
        return rep
    mid = [k for k in range(n) if usable[k]][sum(usable) // 2]

    # content check and white balance from the movie
    offset, shift = 0, (0, 0)
    if movie_path:
        first = max(0, min(positions) - SEARCH - 1)
        count = max(positions) - first + SEARCH + 2
        thumbs = MovieFrames(first, movie_thumbs(ffmpeg, movie_path, fps, first, count))
        if minfo['duration']:
            thumbs.total = int(round(minfo['duration'] * float(fps)))
            rep['movie_frames'] = thumbs.total
        samp = [k for k in range(n) if usable[k]]
        samp = samp[::max(1, len(samp) // 12)][:12]
        raw_thumbs = {k: raw_luma_thumb(binned(frame(k), pattern), black, white) for k in samp}
        if timing == 'log' or a.offset is not None:
            off, scores, shift, decisive = content_offset(raw_thumbs, positions, thumbs)
            rep['content_scores'] = {str(k): round(v, 4) for k, v in sorted(scores.items())}
            rep['content_decisive'] = decisive
            if a.offset is not None:
                offset = a.offset
                print('  offset %+d movie frames (--offset); content check best %s' % (
                    offset, max(scores, key=scores.get) if scores else '-'))
            else:
                offset = off
                print('  content check against the movie: offsets %s -> %s' % (
                    ' '.join('%+d:%.3f' % kv for kv in sorted(scores.items())),
                    ('%+d' % off) if decisive else 'not decisive (still scene?): kept the log timing'))
        positions = [p + offset for p in positions]
        if min(positions) < 0:
            notes.append('records before the movie start dropped')
            usable = [u and p >= 0 for u, p in zip(usable, positions)]
        if thumbs.total and max(positions) >= thumbs.total:
            notes.append('the RAW frames run past the movie end (%d frames)' % thumbs.total)
    rep['offset'] = offset

    cam_mid = binned(frame(mid), pattern)
    wb_how = a.wb
    neutral, ev = None, None
    if a.neutral:
        neutral, wb_how = tuple(x / a.neutral[1] for x in a.neutral), '--neutral'
    elif a.wb == 'movie' and thumbs is not None and thumbs.get(positions[mid]) is not None:
        got = movie_wb(cam_mid, black, white, thumbs.get(positions[mid]), shift, C)
        if got:
            neutral, ev = got
        else:
            notes.append('movie white balance not possible (clipped or too dark): gray world')
            wb_how = 'gray'
    if neutral is None:
        neutral = gray_world(cam_mid, black)
        wb_how = 'gray' if wb_how == 'movie' and thumbs is None else wb_how
    if a.baseline_ev is not None:
        ev = a.baseline_ev
    elif ev is None:
        ev = auto_ev(cam_mid, black, white, neutral)
    ev = max(-4.0, min(8.0, ev))
    rep.update(wb=wb_how, neutral=[round(x, 5) for x in neutral], baseline_ev=round(ev, 3))
    print('  AsShotNeutral %.4f %.4f %.4f (%s), BaselineExposure %+.2f EV' % (neutral + (wb_how, ev)))

    plan = plan_sequence(positions, usable, a.fill)
    seq_dir = out_dir / (stem + '_CinemaDNG')
    if seq_dir.exists():
        if not a.overwrite:
            raise FileExistsError('%s exists (--overwrite replaces it)' % seq_dir)
        shutil.rmtree(seq_dir)
    seq_dir.mkdir(parents=True)
    counts = {'record': 0, 'copy': 0, 'black': 0}
    for _, _, src in plan:
        counts[src] += 1
    rep.update(sequence_frames=len(plan), first_movie_frame=plan[0][0], last_movie_frame=plan[-1][0],
               written_records=counts['record'], copies=counts['copy'], blacks=counts['black'],
               unused_records=[k for k in range(n) if not usable[k]])
    print('  sequence: movie frames %d..%d (%d DNGs): %d records, %d copies of the previous, %d black; unused records %s'
          % (plan[0][0], plan[-1][0], len(plan), counts['record'], counts['copy'], counts['black'],
             rep['unused_records'] or 'none'))

    # preview pipe
    prev = None
    pw, ph = (w // 2) & ~1, (hh // 2) & ~1
    t0, dur = plan[0][0] / float(fps), len(plan) / float(fps)
    if not a.no_preview:
        if not ffmpeg:
            notes.append('no ffmpeg: no preview')
        else:
            pv = out_dir / (stem + ('_compare.mp4' if a.compare and movie_path else '_preview.mp4'))
            cmd = [ffmpeg, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '%dx%d' % (pw, ph),
                   '-framerate', '%d/%d' % (fps.numerator, fps.denominator), '-i', '-']
            if movie_path:
                cmd += ['-ss', '%.6f' % t0, '-t', '%.6f' % dur, '-i', str(movie_path)]
            if a.compare and movie_path:
                cmd += ['-filter_complex', '[1:v]scale=%d:%d,setsar=1[m];[0:v][m]hstack=inputs=2[v]' % (pw, ph),
                        '-map', '[v]']
            else:
                cmd += ['-map', '0:v']
            if movie_path and minfo and minfo['audio']:
                cmd += ['-map', '1:a:0?', '-c:a', 'aac', '-b:a', '192k']
            cmd += ['-c:v', 'libx264', '-crf', '18', '-preset', 'fast', '-pix_fmt', 'yuv420p', '-shortest', str(pv)]
            prev = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            rep['preview'] = pv.name

    rows, cache = [], (None, None)
    black_frame = np.full((hh, w), black, dtype=np.uint16)
    reel = stem
    for i, (p, k, src) in enumerate(plan):
        if k is None:
            px = black_frame
        elif cache[0] == k:
            px = cache[1]
        else:
            px = frame(k)
            cache = (k, px)
        f = frames.get(k) if k is not None else None
        desc = 'Z7 RAW video %s, %s%s, movie frame %d' % (
            rp.rf_name(h['log_index'], h['file_number']), src, '' if k is None else ' of record %d' % k, p)
        (seq_dir / ('%s_%06d.dng' % (stem, i))).write_bytes(
            cdng_bytes(px, pattern, black, white, rd.Z7_MATRIX, neutral, ev, fps, p, reel, desc))
        if prev:
            img = develop(binned(px, pattern), black, white, neutral, ev, C)[:ph, :pw]
            prev.stdin.write(np.ascontiguousarray(img).tobytes())
        rows.append({'dng': i, 'movie_frame': p, 'movie_time_s': round(p / float(fps), 4),
                     'timecode': timecode_text(p, fps), 'source': src, 'record': '' if k is None else k,
                     'record_flags': ','.join(f['flag_names']) if f else '',
                     'seen_ms_after_rec_start': round(((f['seen_us'] - start_us) & M32) / 1000, 1)
                     if f and start_us is not None and src == 'record' else ''})
    if prev:
        prev.stdin.close()
        if prev.wait():
            notes.append('ffmpeg preview failed (exit %d)' % prev.returncode)
    with open(seq_dir / (stem + '_frames.csv'), 'w', newline='', encoding='utf-8') as fo:
        wr = csv.DictWriter(fo, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    if movie_path and minfo and minfo['audio'] and ffmpeg:
        export_wav(ffmpeg, movie_path, t0, dur, seq_dir / (stem + '.wav'))
        rep['wav'] = stem + '.wav'
    rep['folder'] = seq_dir.name
    for x in notes:
        print('  note: ' + x)
    (out_dir / (stem + '_export.json')).write_text(json.dumps(rep, indent=1), encoding='utf-8')
    print('  wrote %s (%d DNGs%s)%s' % (seq_dir, len(plan), ', WAV' if rep.get('wav') else '',
                                         ', ' + rep['preview'] if rep.get('preview') else ''))
    return rep


# ---- command line --------------------------------------------------------------------------------------------
def card_jobs(card, ffmpeg):
    """[(raw, log, movie or None, note)] for every Z7RF file in a card copy."""
    raws = sorted(p for p in card.iterdir() if re.fullmatch(r'Z7RF\d\d\.RAW', p.name, re.I))
    movies = sorted(p for p in card.iterdir() if p.suffix.upper() in ('.MP4', '.MOV'))
    infos = [(p.name, *(lambda i: (i['created'], i['duration']))(movie_info(ffmpeg, p))) for p in movies] \
        if ffmpeg else []
    by_log, jobs = {}, []
    for raw in raws:
        h = rr.parse_head(raw.read_bytes()[:rp.RF_HEAD.size])
        by_log.setdefault(h['log_index'] if h else None, []).append(raw)
    for li, rs in sorted(by_log.items(), key=lambda kv: (kv[0] is None, kv[0])):
        log = log_for(rs[0], li) if li is not None else None
        pairs, prob = {}, ('no ffmpeg' if not ffmpeg else None if log else
                           'no log %s next to it' % ('Z7RVP.DAT' if li == 0 else 'Z7RVP%s.DAT' % li))
        if log and ffmpeg:
            r = rp.decode(log.read_bytes())
            cl = [(c['clip'], c['start_ms'], c['duration_ms'] / 1000 if c.get('duration_ms') else None)
                  for c in r['clips'] if c.get('start_ms') is not None]
            pairs, cost, prob = pair_clips(cl, infos)
            if pairs:
                print('log %s: clips %s -> movies %s (fit %.2f s)' % (log.name, ' '.join(str(c[0]) for c in cl),
                                                                      ' '.join(pairs[c[0]] for c in cl), cost))
            raw_clip = {c['raw']['file']: c['clip'] for c in r['clips'] if c.get('raw') and c['raw'].get('file')}
        for raw in rs:
            mv = None
            if pairs:
                c = raw_clip.get(raw.name.upper())
                mv = card / pairs[c] if c in pairs else None
            jobs.append((raw, log, mv, prob))
    return jobs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('raw', nargs='?', type=Path, help='Z7RFnn.RAW from the RAW recorder')
    ap.add_argument('--card', type=Path, help='a copy of the card: export every Z7RF file with its log and MP4')
    ap.add_argument('--log', type=Path, help='the probe log of the same power-on (default: Z7RVPn.DAT next to it)')
    ap.add_argument('--movie', type=Path, help="the camera's MP4 of the same clip")
    ap.add_argument('--out', type=Path, help='output folder (default: next to the RAW file)')
    ap.add_argument('--fps', help='frame rate, e.g. 30000/1001 (default: the movie, else the log)')
    ap.add_argument('--offset', type=int, help='move the frames this many movie frames (default: content check)')
    ap.add_argument('--fill', choices=('previous', 'black'), default='previous', help='missing frames (default '
                    'previous)')
    ap.add_argument('--keep-untrusted', action='store_true', help='use records the log does not trust')
    ap.add_argument('--wb', choices=('movie', 'gray'), default='movie', help='AsShotNeutral source (default movie)')
    ap.add_argument('--neutral', type=float, nargs=3, metavar=('R', 'G', 'B'), help='AsShotNeutral')
    ap.add_argument('--baseline-ev', type=float, help='BaselineExposure in EV (default: from the movie, else auto)')
    ap.add_argument('--frame-cfa', type=str.upper, choices=rd.PATTERNS, default='RGGB',
                    help='CFA at the bank origin (default RGGB, camera-checked)')
    ap.add_argument('--black', type=int, default=rd.DEFAULT_BLACK)
    ap.add_argument('--white', type=int, default=rd.DEFAULT_WHITE)
    ap.add_argument('--no-preview', action='store_true', help='no preview MP4')
    ap.add_argument('--compare', action='store_true', help="preview with the camera's MP4 beside it")
    ap.add_argument('--overwrite', action='store_true', help='replace an existing _CinemaDNG folder')
    ap.add_argument('--ffmpeg', help='ffmpeg executable')
    a = ap.parse_args(argv)
    if bool(a.raw) == bool(a.card):
        ap.error('give one RAW file or --card DIR')
    if a.neutral and min(a.neutral) <= 0:
        ap.error('--neutral values must be positive')
    if not (0 <= a.black < a.white <= 65535):
        ap.error('need 0 <= black < white <= 65535')
    ffmpeg = find_ffmpeg(a.ffmpeg)
    if (a.movie or a.card) and not ffmpeg:
        ap.error('ffmpeg not found (--ffmpeg PATH or Z7_FFMPEG)')
    if a.card:
        jobs = card_jobs(a.card, ffmpeg)
        if not jobs:
            print('no Z7RF files in %s' % a.card)
            return 1
    else:
        h = rr.parse_head(a.raw.read_bytes()[:rp.RF_HEAD.size])
        log = a.log or (log_for(a.raw, h['log_index']) if h else None)
        jobs = [(a.raw, log, a.movie, None)]
    out = a.out
    reps, rc = [], 0
    for raw, log, mv, prob in jobs:
        print('%s: log %s, movie %s' % (raw.name, log.name if log else '-', mv.name if mv else '-'))
        if prob:
            print('  movie pairing: %s (export it alone with --movie)' % prob)
        try:
            reps.append(export_one(raw, log, mv, out or raw.parent, a, ffmpeg))
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as e:
            print('  error: %s' % e, file=sys.stderr)
            rc = 2
    return rc


if __name__ == '__main__':
    sys.exit(main())
