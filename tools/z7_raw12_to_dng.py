r"""Turn a Z7 RAW probe crop (A:\Z7RC<log digit><n>.RAW) into an uncompressed 16-bit CFA DNG (MIT).

Crop file (z7-native-modules/plugins/raw_probe.h, struct z7_rvp_crop_head, little-endian u32 words):
  0x000   header, 4096 bytes (header_bytes, data_offset): magic "Z7RC" (0x4352375A), version 1, data_bytes,
          crop_w, crop_h, row_bytes, the source geometry (src_w, src_h, src_stride, src_format), the crop origin
          x0, y0 inside the bank, bank index and address, clip, ms, us, copy_us, index before/after the copy,
          tries, geom_control, sensor_mode, type_word, progress_ms, the eight PREVIEW bank registers (0x70), the
          SAMPLE table values at the grab (sample[64] at 0x90), log_index and crop_number (0x190).
  0x1000  crop_h rows of row_bytes bytes: packed 12-bit RAW exactly as the sensor DMA stores it (Nikon "format 2",
          2 pixels in 3 bytes). Full frames use the stride (w*3/2 + 15) & ~15; the probe crop rows are
          crop_w*3/2 bytes (960 for 640 pixels). A 640 x 360 crop file is 4096 + 960*360 = 349,696 bytes.

Unpack order: upstream's MIT Z7 II converter, tools_zrv_cinemadng_src_dng.rs lines 303-321 (unpack_raw12):
bytes b0 b1 b2 -> p0 = b0 | (b1 & 15) << 8, p1 = (b1 >> 4) | b2 << 4.

CFA: --frame-cfa (default RGGB: upstream's CFA word 0x02010100, plugins_movie_raw_movie_raw_record.c lines 256/275,
DNG CFAPattern 0,1,1,2 in dng.rs line 413) is the pattern at the bank (full-frame) origin. The crop's pattern is that
pattern shifted by (y0 & 1, x0 & 1). --cfa sets the crop's pattern directly. RGGB at the bank origin is
camera-checked for the Z7 1080p raster: on RAW recorder run 1 (December 6) the developed frames match the colors of
the camera's own MP4 with RGGB (correlation 0.82 and 0.86 for R/G and B/G) and not with the other three orders
(negative). The 4K raster is not checked.

Levels: black 252 by default (upstream records BLACK_LEVEL 252 with a dark reference, record.c line 280; its
converter falls back to 256), white 4095 (dng.rs WHITE_LEVEL). The printed stats include a black estimate from
the lowest percentile (only meaningful if part of the crop is really black, for example with the lens cap on).

Color: ColorMatrix1 is Adobe's Nikon Z 7 matrix (D65): LibRaw 0.22 gives these numbers for a Z7 NEF, the same as
upstream's Z 7II matrix (dng.rs lines 390-391; one 45.7 MP sensor). It is a still-image matrix, not calibrated for
this readout; --identity-matrix writes an identity matrix instead.
AsShotNeutral is a gray-world estimate from the crop (--neutral R G B overrides). Good enough for a quick look
and for checking signal, CFA phase and levels; not for color work.

  python z7_raw12_to_dng.py Z7RC01.RAW [-o OUT.dng] [--cfa RGGB|GRBG|GBRG|BGGR] [--frame-cfa P] [--black N]
      [--white N] [--png OUT.png] [--png-gain G] [--neutral R G B] [--identity-matrix] [--no-numpy]

Pure Python and the standard library; numpy is used for the unpack when importable (--no-numpy forces the
pure-Python path).
"""
import argparse
import math
import struct
import sys
import zlib
from array import array
from collections import Counter
from pathlib import Path

try:
    import numpy as _np
except ImportError:          # pragma: no cover - depends on the environment
    _np = None

CROP_MAGIC = 0x4352375A
CROP_VERSION = 1
CROP_HEAD_BYTES = 4096
DEFAULT_BLACK = 252
DEFAULT_WHITE = 4095
CROP_FIELDS = ('magic version header_bytes data_offset data_bytes crop_w crop_h row_bytes src_w src_h src_stride '
               'src_format x0 y0 bank_index bank_address clip ms us_lo us_hi copy_us index_before index_after tries '
               'geom_control sensor_mode type_word progress_ms').split()      # 28 words, 0x00..0x6c
# (field, offset, count, element size), as struct z7_rvp_crop_head
CROP_HEAD_LAYOUT = ([(f, 4 * i, 1, 4) for i, f in enumerate(CROP_FIELDS)] +
                    [('banks', 0x70, 8, 4), ('sample', 0x90, 64, 4), ('log_index', 0x190, 1, 4),
                     ('crop_number', 0x194, 1, 4), ('reserved0', 0x198, 1, 4), ('reserved1', 0x19c, 1, 4)])
CROP_HEAD_SIZE = 0x1a0
# The SAMPLE table order (raw_probe.h z7_rvp_tables), for the sample[] words in the crop header.
SAMPLE_NAMES = (['progress', 'type', 'phase', 'mphase', 'pstop', 'sensor', 'mask', 'mask2', 'nef', 'nef_handle',
                 'nefq', 'irq', 'irq2', 'geom_format', 'geom_w', 'geom_h', 'geom_control',
                 'prev_stride', 'prev_select'] + ['prev_bank%d' % i for i in range(8)] +
                ['prev_status', 'prev_index', 'prev_address', 'prev_cursor', 'prim_stride', 'prim_select'] +
                ['prim_bank%d' % i for i in range(8)] + ['prim_status', 'prim_index', 'prim_address', 'prim_cursor'] +
                ['movq%d' % i for i in range(16)] + ['mov_in_flight_video', 'mov_in_flight_audio'])   # the last 18: log version 2
SLOT0, SLOT_STRIDE, SLOTS = 0x44C00000, 0x220D000, 4
PATTERNS = ('RGGB', 'GRBG', 'GBRG', 'BGGR')
CFA_CODE = {'R': 0, 'G': 1, 'B': 2}
Z7_MATRIX = (13705, -6004, -1400, -5464, 13568, 2062, -940, 1706, 7618)       # / 10000, Adobe Nikon Z 7 (LibRaw)
Z7II_MATRIX = Z7_MATRIX              # the same numbers (upstream dng.rs 390-391); the old name kept for callers
IDENTITY_MATRIX = (10000, 0, 0, 0, 10000, 0, 0, 0, 10000)
NEAR = 16          # "near 0" = 0..15, "near white" = white-15..white


def crop_file_bytes(w, h):
    return CROP_HEAD_BYTES + (w * 3 // 2) * h


def parse_crop_head(buf):
    """struct z7_rvp_crop_head from the first 0x1a0 bytes; None if the file is shorter."""
    if len(buf) < CROP_HEAD_SIZE:
        return None
    w = struct.unpack_from('<104I', buf, 0)
    h = dict(zip(CROP_FIELDS, w[:28]))
    h['banks'] = list(w[28:36])
    h['sample'] = list(w[36:100])
    h['log_index'], h['crop_number'], h['reserved0'], h['reserved1'] = w[100:104]
    return h


def unpack_raw12(packed, width, height, row_bytes, use_numpy=None):
    """Packed RAW12 rows -> array('H') of width*height values, row-major.

    Upstream order (tools_zrv_cinemadng_src_dng.rs lines 303-321): for each 3 bytes b0 b1 b2,
    p0 = b0 | (b1 & 15) << 8 and p1 = (b1 >> 4) | b2 << 4. Bytes past width*3/2 in a row (stride padding)
    are ignored."""
    if width % 2:
        raise ValueError('odd width %d: packed RAW12 holds pixel pairs' % width)
    need = width * 3 // 2
    if row_bytes < need:
        raise ValueError('row_bytes %d < width*3/2 = %d' % (row_bytes, need))
    if len(packed) < row_bytes * height:
        raise ValueError('%d bytes for %d rows of %d bytes' % (len(packed), height, row_bytes))
    if use_numpy is None:
        use_numpy = _np is not None
    if use_numpy and _np is not None:
        a = _np.frombuffer(bytes(packed[:row_bytes * height]), dtype=_np.uint8).reshape(height, row_bytes)
        a = a[:, :need].reshape(height, width // 2, 3).astype(_np.uint16)
        out = _np.empty((height, width), dtype=_np.uint16)
        out[:, 0::2] = a[..., 0] | ((a[..., 1] & 15) << 8)
        out[:, 1::2] = (a[..., 1] >> 4) | (a[..., 2] << 4)
        res = array('H')
        res.frombytes(out.tobytes())            # native byte order on both sides
        return res
    out = array('H', bytes(2 * width * height))
    for y in range(height):
        row = packed[y * row_bytes:y * row_bytes + need]
        b0, b1, b2 = row[0::3], row[1::3], row[2::3]
        base = y * width
        out[base:base + width:2] = array('H', [x | (m & 15) << 8 for x, m in zip(b0, b1)])
        out[base + 1:base + width:2] = array('H', [m >> 4 | z << 4 for m, z in zip(b1, b2)])
    return out


def pack_raw12(values, width, height, row_bytes=None):
    """The inverse of unpack_raw12 (for synthetic crops); padding bytes are zero."""
    row_bytes = row_bytes or width * 3 // 2
    out = bytearray(row_bytes * height)
    for y in range(height):
        o, base = y * row_bytes, y * width
        for i in range(0, width, 2):
            p0, p1 = values[base + i], values[base + i + 1]
            out[o] = p0 & 0xff
            out[o + 1] = (p0 >> 8) & 15 | (p1 & 15) << 4
            out[o + 2] = (p1 >> 4) & 0xff
            o += 3
    return bytes(out)


def shift_cfa(pattern, dy, dx):
    """The 2x2 pattern seen from a origin moved by (dy, dx) pixels: crop (r, c) = frame (r + dy, c + dx)."""
    p = pattern.upper()
    return ''.join(p[2 * ((r + dy) & 1) + ((c + dx) & 1)] for r in (0, 1) for c in (0, 1))


def choose_cfa(head, cfa=None, frame_cfa='RGGB'):
    dy, dx = head['y0'] & 1, head['x0'] & 1
    shifted = shift_cfa(frame_cfa, dy, dx)
    rule = '%s at the bank origin shifted by (y0 & 1, x0 & 1) = (%d,%d) -> %s' % (frame_cfa.upper(), dy, dx, shifted)
    if cfa:
        return cfa.upper(), '--cfa %s (the default rule would give: %s)' % (cfa.upper(), rule)
    return shifted, rule


def channel_names(pattern):
    names, g = [], 0
    for ch in pattern:
        if ch == 'G':
            g += 1
            names.append('G%d' % g)
        else:
            names.append(ch)
    return names


def hist_stats(cnt, white=DEFAULT_WHITE):
    n = sum(cnt.values())
    if not n:
        return {'n': 0}
    keys = sorted(cnt)

    def q(p):
        rank, acc = max(1, math.ceil(p / 100 * n)), 0
        for k in keys:
            acc += cnt[k]
            if acc >= rank:
                return k
        return keys[-1]
    return {'n': n, 'min': keys[0], 'max': keys[-1], 'mean': round(sum(k * v for k, v in cnt.items()) / n, 2),
            'p0_1': q(0.1), 'p1': q(1), 'p50': q(50), 'p99': q(99),
            'near_black': sum(v for k, v in cnt.items() if k < NEAR) / n,
            'near_white': sum(v for k, v in cnt.items() if k > white - NEAR) / n}


def channel_stats(px, w, h, pattern, white=DEFAULT_WHITE):
    """Per CFA position: {name: stats}; plus the stats of all values."""
    names = channel_names(pattern)
    out, total = {}, Counter()
    for pos in range(4):
        r, c = pos >> 1, pos & 1
        cnt = Counter()
        for y in range(r, h, 2):
            cnt.update(px[y * w + c:(y + 1) * w:2])
        s = hist_stats(cnt, white)
        s['position'] = (r, c)
        out[names[pos]] = s
        total.update(cnt)
    return out, hist_stats(total, white)


def gray_world(chans, black):
    def m(letter):
        v = [s['mean'] - black for nm, s in chans.items() if nm.startswith(letter) and s['n']]
        return sum(v) / len(v) if v else 0.0
    r, g, b = m('R'), m('G'), m('B')
    if r <= 0 or g <= 0 or b <= 0:
        return (1.0, 1.0, 1.0), 'channel means at or below black: neutral 1 1 1'
    return tuple(min(20.0, max(0.05, x)) for x in (r / g, 1.0, b / g)), 'gray world over the crop'


# ---- DNG (TIFF) writer ---------------------------------------------------------------------------------------
def _payload(typ, vals):
    if typ == 2:
        b = vals.encode('ascii') + b'\0'
        return len(b), b
    if typ == 1:
        return len(vals), bytes(vals)
    if typ == 3:
        return len(vals), struct.pack('<%dH' % len(vals), *vals)
    if typ == 4:
        return len(vals), struct.pack('<%dI' % len(vals), *vals)
    if typ == 5:
        return len(vals), b''.join(struct.pack('<II', n, d) for n, d in vals)
    if typ == 10:
        return len(vals), b''.join(struct.pack('<ii', n, d) for n, d in vals)
    raise ValueError(typ)


def tiff_bytes(tags, pixel_bytes):
    """Little-endian TIFF, one IFD, one strip at the end. tags: [(id, type, values)]; tag 273 gets the strip offset."""
    tags = sorted(tags, key=lambda t: t[0])
    entries = [(tid, typ) + _payload(typ, vals) for tid, typ, vals in tags]
    ifd_end = 8 + 2 + 12 * len(entries) + 4
    extra, placed = bytearray(), []
    for tid, typ, count, blob in entries:
        if len(blob) <= 4:
            placed.append((tid, typ, count, blob.ljust(4, b'\0'), None))
        else:
            placed.append((tid, typ, count, None, ifd_end + len(extra)))
            extra += blob
            if len(extra) % 2:
                extra += b'\0'
    pix = (ifd_end + len(extra) + 15) & ~15
    out = bytearray(b'II*\0' + struct.pack('<I', 8) + struct.pack('<H', len(placed)))
    for tid, typ, count, inline, off in placed:
        if tid == 273:
            inline = struct.pack('<I', pix)
        out += struct.pack('<HHI', tid, typ, count) + (inline if off is None else struct.pack('<I', off))
    out += b'\0\0\0\0' + extra
    out += b'\0' * (pix - len(out))
    return bytes(out) + pixel_bytes


def _rat(x):
    return (int(round(x * 1000000)), 1000000)


def dng_bytes(px, w, h, pattern, black=DEFAULT_BLACK, white=DEFAULT_WHITE, matrix=Z7_MATRIX,
              neutral=(1.0, 1.0, 1.0), description=''):
    pixels = array('H', px)
    if sys.byteorder != 'little':
        pixels.byteswap()
    tags = [
        (254, 4, [0]), (256, 4, [w]), (257, 4, [h]), (258, 3, [16]), (259, 3, [1]), (262, 3, [32803]),
        (271, 2, 'NIKON CORPORATION'), (272, 2, 'NIKON Z 7 RAW probe'), (273, 4, [0]), (274, 3, [1]),
        (277, 3, [1]), (278, 4, [h]), (279, 4, [w * h * 2]), (284, 3, [1]), (305, 2, 'z7_raw12_to_dng.py'),
        (33421, 3, [2, 2]), (33422, 1, [CFA_CODE[c] for c in pattern]),
        (50706, 1, [1, 4, 0, 0]), (50707, 1, [1, 1, 0, 0]), (50708, 2, 'Nikon Z 7 RAW probe'),
        (50710, 1, [0, 1, 2]), (50711, 3, [1]), (50714, 4, [black]), (50717, 4, [white]),
        (50719, 4, [0, 0]), (50720, 4, [w, h]), (50721, 10, [(m, 10000) for m in matrix]),
        (50728, 5, [_rat(x) for x in neutral]), (50778, 3, [21]), (50829, 4, [0, 0, h, w])]
    if description:
        tags.append((270, 2, description))
    return tiff_bytes(tags, pixels.tobytes())


# ---- quick-look PNG ------------------------------------------------------------------------------------------
def png_bytes(rows, w, h):
    """rows: h byte strings of w RGB8 pixels."""
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    raw = b''.join(b'\0' + bytes(r) for r in rows)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def quicklook(px, w, h, pattern, black, white, neutral, gain=None):
    """2x2 binning demosaic (R, mean of the two G, B per CFA cell), black-subtracted, white balanced by
    1/neutral, scaled, gamma 1/2.2. Returns (png bytes, width, height, gain)."""
    bw, bh = w // 2, h // 2
    pos = {}
    for i, ch in enumerate(pattern):
        pos.setdefault(ch, []).append((i >> 1, i & 1))
    (rr, rc), (br, bc) = pos['R'][0], pos['B'][0]
    (g1r, g1c), (g2r, g2c) = pos['G']
    R, G, B = [], [], []
    for by in range(bh):
        rows = (px[(2 * by) * w:(2 * by + 1) * w], px[(2 * by + 1) * w:(2 * by + 2) * w])
        R.append(rows[rr][rc::2][:bw])
        B.append(rows[br][bc::2][:bw])
        G.append([(a + b) >> 1 for a, b in zip(rows[g1r][g1c::2][:bw], rows[g2r][g2c::2][:bw])])
    scale = float(max(1, white - black))
    if gain is None:
        allg = sorted(v for row in G for v in row)
        g99 = (allg[min(len(allg) - 1, int(0.99 * len(allg)))] - black) / scale if allg else 0.0
        gain = min(64.0, max(0.25, 0.85 / g99)) if g99 > 0 else 1.0
    luts = []
    for n in neutral:
        k = gain / n / scale
        luts.append(bytes(int(255 * min(1.0, max(0.0, (v - black) * k)) ** (1 / 2.2) + 0.5) for v in range(65536)))
    out_rows = []
    for y in range(bh):
        row = bytearray(3 * bw)
        row[0::3] = bytes(map(luts[0].__getitem__, R[y]))
        row[1::3] = bytes(map(luts[1].__getitem__, G[y]))
        row[2::3] = bytes(map(luts[2].__getitem__, B[y]))
        out_rows.append(row)
    return png_bytes(out_rows, bw, bh), bw, bh, gain


# ---- command line --------------------------------------------------------------------------------------------
def slot_text(addr):
    off = addr - SLOT0
    if 0 <= off < SLOTS * SLOT_STRIDE:
        k, rem = divmod(off, SLOT_STRIDE)
        return 'slot %d%s' % (k, ' +0x%x' % rem if rem else '')
    return 'outside the slot region'


def cfa_note(head):
    size = (head['src_w'], head['src_h'])
    if size == (2070, 1166):
        return ('note: this is the 1080p raster; RGGB at the bank origin is checked against the camera\'s own MP4 '
                '(RAW recorder run 1: the other three orders give the wrong colors).')
    elif size == (3826, 2158):
        what = 'this is the 4K raster: Z7 origin (8,8) against the Z7 II (4,4), so likely unchanged'
    else:
        what = 'the Z7 1080p raster starts at sensor (6,5) against the Z7 II (2,2)'
    return ('note: the CFA phase is UNVERIFIED on the Z7; RGGB at the bank origin is the Z7 II value. %s, an odd '
            'row there, so 1080p may be GBRG at the bank origin (try --frame-cfa GBRG and compare).' % what)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('crop', type=Path, help='Z7RCnn.RAW crop file from the RAW probe')
    ap.add_argument('-o', '--out', type=Path, help='output DNG (default: the crop name with .dng)')
    ap.add_argument('--cfa', type=str.upper, choices=PATTERNS, help="the crop's own CFA pattern (overrides the rule)")
    ap.add_argument('--frame-cfa', type=str.upper, choices=PATTERNS, default='RGGB',
                    help='pattern at the bank (full-frame) origin; default RGGB (Z7 II, upstream)')
    ap.add_argument('--black', type=int, default=DEFAULT_BLACK, help='black level (default 252)')
    ap.add_argument('--white', type=int, default=DEFAULT_WHITE, help='white level (default 4095)')
    ap.add_argument('--png', type=Path, help='also write a quick-look PNG (2x2 binned, half size)')
    ap.add_argument('--png-gain', type=float, help='quick-look gain (default: auto from the green 99th percentile)')
    ap.add_argument('--neutral', type=float, nargs=3, metavar=('R', 'G', 'B'), help='AsShotNeutral (default gray world)')
    ap.add_argument('--identity-matrix', action='store_true', help='write an identity ColorMatrix1')
    ap.add_argument('--no-numpy', action='store_true', help='use the pure-Python unpack')
    a = ap.parse_args(argv)
    if not (0 <= a.black < a.white <= 65535):
        ap.error('need 0 <= black < white <= 65535')
    if a.neutral and min(a.neutral) <= 0:
        ap.error('--neutral values must be positive')
    try:
        data = a.crop.read_bytes()
    except OSError as e:
        print('cannot read %s: %s' % (a.crop, e), file=sys.stderr)
        return 2
    head = parse_crop_head(data)
    print('Z7 RAW probe crop %s: %d bytes' % (a.crop.name, len(data)))
    if head is None:
        print('error: shorter than the crop header (0x%x bytes)' % CROP_HEAD_SIZE, file=sys.stderr)
        return 2
    if head['magic'] != CROP_MAGIC:
        print('error: magic 0x%08x is not "Z7RC" (0x%08x)' % (head['magic'], CROP_MAGIC), file=sys.stderr)
        return 2
    warn = []
    if head['version'] != CROP_VERSION:
        warn.append('version %d (this tool knows 1)' % head['version'])
    if head['header_bytes'] != CROP_HEAD_BYTES or head['data_offset'] != CROP_HEAD_BYTES:
        warn.append('header_bytes %d, data_offset %d (expected 4096)' % (head['header_bytes'], head['data_offset']))
    w, h, rb, off = head['crop_w'], head['crop_h'], head['row_bytes'], head['data_offset']
    if w < 2 or h < 2 or w % 2 or rb < w * 3 // 2:
        print('error: crop %d x %d with %d-byte rows cannot be unpacked' % (w, h, rb), file=sys.stderr)
        return 2
    if head['data_bytes'] != rb * h:
        warn.append('data_bytes %d != row_bytes*crop_h %d' % (head['data_bytes'], rb * h))
    rows = max(0, len(data) - off) // rb
    if rows < h:
        warn.append('file truncated: %d of %d rows present; using %d' % (rows, h, rows & ~1))
        h = rows & ~1
        if h < 2:
            print('error: fewer than 2 complete rows', file=sys.stderr)
            return 2
    elif len(data) > off + rb * h:
        warn.append('%d bytes after the pixel data (ignored)' % (len(data) - off - rb * h))
    print('  crop %d x %d, %d-byte rows, from bank %d at 0x%08x (%s) of a %d x %d frame, stride %d, format %d, '
          'control %d' % (head['crop_w'], head['crop_h'], rb, head['bank_index'], head['bank_address'],
                          slot_text(head['bank_address']), head['src_w'], head['src_h'], head['src_stride'],
                          head['src_format'], head['geom_control']))
    print('  origin x0 %d, y0 %d in the bank; clip %d at %d ms; copy %d us; index %d before, %d after; try %d'
          % (head['x0'], head['y0'], head['clip'], head['ms'], head['copy_us'], head['index_before'],
             head['index_after'], head['tries']))
    s = dict(zip(SAMPLE_NAMES, head['sample']))
    print('  sensor mode %d, type word 0x%08x, progress %d ms; at the grab: PREVIEW index %d status %d, '
          'geometry %d x %d' % (head['sensor_mode'], head['type_word'], head['progress_ms'], s['prev_index'],
                                s['prev_status'], s['geom_w'] >> 16, s['geom_h'] >> 16))
    print('  log Z7RVP%s.DAT, crop number %d (file name on the card: Z7RC%d%d.RAW)' % (
        head['log_index'] or '', head['crop_number'], head['log_index'], head['crop_number']))
    for x in warn:
        print('  warning: ' + x)

    pattern, rule = choose_cfa(head, a.cfa, a.frame_cfa)
    print('CFA: %s; DNG CFAPattern %s' % (rule, ','.join(str(CFA_CODE[c]) for c in pattern)))
    print('  ' + cfa_note(head))

    px = unpack_raw12(data[off:off + rb * h], w, h, rb, use_numpy=False if a.no_numpy else None)
    chans, total = channel_stats(px, w, h, pattern, a.white)
    print('stats (near black = 0..%d, near white = %d..%d):' % (NEAR - 1, a.white - NEAR + 1, a.white))
    print('  %-4s %-6s %8s %5s %5s %8s %5s %5s %5s %8s %8s' % ('ch', 'pos', 'n', 'min', 'max', 'mean', 'p1', 'p50',
                                                            'p99', 'near0', 'nearwht'))
    for nm, st in list(chans.items()) + [('all', total)]:
        print('  %-4s %-6s %8d %5d %5d %8.1f %5d %5d %5d %8.4f %8.4f' % (
            nm, '(%d,%d)' % st['position'] if 'position' in st else '', st['n'], st['min'], st['max'], st['mean'],
            st['p1'], st['p50'], st['p99'], st['near_black'], st['near_white']))
    print('  black estimate from the lowest percentile: p0.1 = %d, p1 = %d (an upper bound unless part of the crop '
          'is really black; using %d)' % (total['p0_1'], total['p1'], a.black))
    g1, g2, rm, bm = (chans[n]['mean'] for n in ('G1', 'G2', 'R', 'B'))
    rel = lambda x, y: abs(x - y) / max(1.0, (x + y) / 2 - a.black) * 100      # noqa: E731
    print('  CFA check: the two G positions average %.1f / %.1f (differ %.1f%% above black); R / B %.1f / %.1f '
          '(differ %.1f%%). A G pair much closer than R/B supports the pattern (scene dependent).' % (
              g1, g2, rel(g1, g2), rm, bm, rel(rm, bm)))
    if a.neutral:
        neutral, how = tuple(x / a.neutral[1] for x in a.neutral), '--neutral'
    else:
        neutral, how = gray_world(chans, a.black)
    print('AsShotNeutral %.4f %.4f %.4f (%s)' % (neutral + (how,)))

    out = a.out or a.crop.with_suffix('.dng')
    desc = 'Z7 RAW probe crop: clip %d, bank %d, %dx%d at (%d,%d) of %dx%d, CFA %s' % (
        head['clip'], head['bank_index'], w, h, head['x0'], head['y0'], head['src_w'], head['src_h'], pattern)
    blob = dng_bytes(px, w, h, pattern, a.black, a.white, IDENTITY_MATRIX if a.identity_matrix else Z7_MATRIX,
                     neutral, desc)
    out.write_bytes(blob)
    print('wrote %s: %d x %d 16-bit CFA DNG, %d bytes (ColorMatrix1 %s)' % (
        out, w, h, len(blob), 'identity' if a.identity_matrix else 'Adobe Nikon Z 7 still matrix, not calibrated for video'))
    if a.png:
        png, pw, ph, gain = quicklook(px, w, h, pattern, a.black, a.white, neutral, a.png_gain)
        a.png.write_bytes(png)
        print('wrote %s: %d x %d quick look, gain %.2f' % (a.png, pw, ph, gain))
    return 0


if __name__ == '__main__':
    sys.exit(main())
