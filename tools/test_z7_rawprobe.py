"""Synthetic Z7RVP.DAT logs and Z7RCnn.RAW crops for decode_z7_rawprobe.py and z7_raw12_to_dng.py (MIT).

LogWriter lays a log out from the C structs of z7-native-modules/plugins/raw_probe.h, packed by hand here with
struct.pack (independent of the decoder's Layout tables); LayoutTests checks the decoder's tables, enums, address
tables and phase table against the C header itself when it can be found (Z7_RAW_PROBE_H, else
../z7-native-modules/plugins/raw_probe.h, as when this file sits in tools/; skipped otherwise). The 12-bit packer here follows upstream's unpack
order (tools_zrv_cinemadng_src_dng.rs lines 303-321) inverted by hand; a minimal TIFF reader parses the DNG back.

  python test_z7_rawprobe.py                         run the tests
  python test_z7_rawprobe.py --write-samples DIR     write Z7RVP.DAT, a truncated Z7RVP1.DAT and Z7RC01.RAW
"""
import contextlib
import io
import json
import os
import re
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import decode_z7_rawprobe as rp  # noqa: E402
import z7_raw12_to_dng as rd  # noqa: E402
import z7_raw_rec_to_dng as rr  # noqa: E402

__all__ = ['LayoutTests', 'DecodeTests', 'BenchMathTests', 'NewerHeaderTests', 'TruncationTests', 'Raw12Tests',
           'CfaTests', 'DngTests', 'RawRecLogTests', 'RawRecFileTests']
M = 0xffffffff
HFIELDS = '''magic version header_bytes data_offset file_bytes data_used data_size records flags boot_ms boot_us_lo
    boot_us_hi now_ms now_us_lo now_us_hi ticks saves save_errors last_save_ms file_index clips samples index_events
    byte_samples crops crop_files crop_errors snaps bench_attempts bench_result bench_phases bench_ms movie_entries
    gated_clips early_ticks events l1_mmio max_poll_gap_ms index_skips valid_frames marker_ms trigger_delete
    bank_map_ok reserved0 raw_clips raw_frames raw_dropped raw_torn raw_late raw_errors raw_max_write_us
    cpsr'''.split()                                                      # words 0..51, then reserved[204]
CROP_ORDER = ('result clip tries bank bank_address src_w src_h stride x0 y0 crop_w crop_h copy_us index_before '
              'index_after bank_now stride_now sensor_mode type_word progress_ms span_us').split()   # e[2..22], z7_rvp_grab
# raw_probe.h values, written out here
NATIVE, NAMED, TRIGGER, MMIO_OK, BENCH_DONE = 1, 8, 64, 128, 256
E_TRIGGER, E_BENCH_START, E_BENCH_END, E_TRIGGER_DELETE, E_MOVIE, E_REC_START, E_REC_END = 1, 2, 3, 4, 5, 6, 7
E_NO_MMIO, E_CROP_FILE, E_CROP_SKIP, E_LEFTOVER, E_GATED = 8, 9, 10, 11, 12
B_PASS, B_GATE, B_STALL = 1, 9, 6
SNAP_LOAD, SNAP_MOVIE, SNAP_REC_START, SNAP_REC_END, SNAP_BENCH = 1, 2, 3, 4, 5
SLOT0, STRIDE = 0x44c00000, 0x220d000
BANKS = [SLOT0 + k * STRIDE for k in range(4)]
VSLOT, MEDIA, L1, LAYOUT0, MODEB = 0xa29f8b58, 0xa18016dc, 0xa2a04000, 0xa18d1f28, 0xa261e83c
PSTOP = 0xa261d6f0                     # RVP_PSTOP, Nikon's stop-pending word
GEOM, PREV, PRIM = 0x20069500, 0x20069a00, 0x20069800
W1080, H1080, S1080 = 2070, 1166, 3120


def find_c_header():
    env = os.environ.get('Z7_RAW_PROBE_H')
    for p in ([Path(env)] if env else []) + [HERE.parent / 'z7-native-modules' / 'plugins' / 'raw_probe.h']:
        if p.is_file():
            return p
    return None


C_HEADER = find_c_header()


# ---- C header parsing (for LayoutTests) ----------------------------------------------------------------------
def c_text(path):
    t = path.read_text(encoding='utf-8')
    t = re.sub(r'/\*.*?\*/', ' ', t, flags=re.S)
    return re.sub(r'//[^\n]*', ' ', t)


def c_eval(expr, names):
    e = re.sub(r'\b(0[xX][0-9a-fA-F]+|\d+)[uU]\b', r'\1', expr.strip())
    e = re.sub(r'RVP_POOL\(([^()]*)\)', r'(RVP_POOLS+0x68*(\1))', e)
    return eval(e.replace('/', '//'), {'__builtins__': {}}, dict(names))


def c_enums(text):
    names = {}
    for body in re.findall(r'\benum\s*\{(.*?)\}\s*;', text, flags=re.S):
        for item in body.split(','):
            m = re.match(r'\s*(RVP_\w+)\s*=\s*(.+?)\s*$', item, flags=re.S)
            if m:
                names[m.group(1)] = c_eval(m.group(2), names)
    return names


def c_struct(text, name, enums):
    m = re.search(r'struct\s+%s\s*\{(.*?)\}\s*;' % name, text, flags=re.S)
    sizes = {'uint32_t': 4, 'uint16_t': 2, 'uint8_t': 1}
    fields, off = [], 0
    for decl in m.group(1).split(';'):
        decl = decl.strip()
        if not decl:
            continue
        if decl.startswith('struct z7_rvp_rec'):
            for f, sz in (('type', 2), ('words', 2), ('ms', 4)):
                fields.append((f, off, 1, sz))
                off += sz
            continue
        typ, rest = decl.split(None, 1)
        sz = sizes[typ]
        for d in rest.split(','):
            mm = re.match(r'(\w+)(?:\[(.+)\])?$', d.strip())
            n = c_eval(mm.group(2), enums) if mm.group(2) else 1
            off = (off + sz - 1) // sz * sz
            fields.append((mm.group(1), off, n, sz))
            off += n * sz
    return fields, off


def c_static_sizes(text):
    return {m.group(1): int(m.group(2).rstrip('uU'), 0)
            for m in re.finditer(r'_Static_assert\(sizeof\(struct (\w+)\)==(\w+),', text)}


def c_table(text, name, enums):
    m = re.search(r'static const uint32_t %s\[\]\[2\]=\{(.*?)\};' % name, text, flags=re.S)
    return [(c_eval(a, enums), c_eval(n, enums)) for a, n in re.findall(r'\{([^{}]+?),\s*(\w+)\}', m.group(1))]


# ---- packing, by hand from the C structs ---------------------------------------------------------------------
def pack12(values):
    """Upstream order inverted: p0 = b0 | (b1 & 15) << 8, p1 = b1 >> 4 | b2 << 4."""
    out = bytearray()
    for i in range(0, len(values), 2):
        p0, p1 = values[i], values[i + 1]
        out += bytes((p0 & 0xff, (p0 >> 8) | (p1 & 15) << 4, p1 >> 4))
    return bytes(out)


class LogWriter:
    def __init__(self):
        self.recs = []

    def rec(self, typ, ms, payload):
        n = 8 + len(payload)
        assert n % 4 == 0
        self.recs.append(struct.pack('<HHI', typ, n // 4, ms) + payload)

    def table(self, ms, tid, addrs):
        self.rec(1, ms, struct.pack('<II', tid, len(addrs)) + struct.pack('<%dI' % len(addrs), *addrs))

    def snap(self, ms, reason, us, clip, values):
        self.rec(2, ms, struct.pack('<III', reason, us, clip) + struct.pack('<%dI' % len(values), *values))

    def sample(self, ms, us, clip, values):
        self.rec(3, ms, struct.pack('<II', us, clip) + struct.pack('<%dI' % len(values), *values))

    def index(self, ms, us, prev, now, primary, flags, address, cursor, status):
        self.rec(4, ms, struct.pack('<IBBBBIII', us, prev & 0xff, now, primary, flags, address, cursor, status))

    def bytes_(self, ms, us, bank, address, offset, row, data):
        assert len(data) == 64
        self.rec(5, ms, struct.pack('<5I', us, bank, address, offset, row) + data)

    def bench(self, ms, phase, call_bytes, calls, times, result=B_PASS, source=0, fail_call=M, fail_ret=0,
              fail_actual=0, start_us=10_000_000, start_ms=12000):
        end_us = start_us + sum(times) + 4400
        body = struct.pack('<21I', phase, call_bytes, calls, len(times), source, 900, 2000, 1500,
                           0x10001 if times else 0xffffffff, 0, 0, result, fail_call, fail_ret, fail_actual,
                           start_us & M, start_us >> 32, end_us & M, end_us >> 32, start_ms,
                           start_ms + (end_us - start_us) // 1000)
        slots = list(times) + [0] * (calls - len(times))
        self.rec(6, ms, body + struct.pack('<%dI' % calls, *slots))

    def event(self, ms, kind, a=0, b=0, c=0, d=0):
        self.rec(7, ms, struct.pack('<5I', kind, a, b, c, d))

    def crop(self, ms, **f):
        self.rec(8, ms, struct.pack('<24I', *([f.get(k, 0) for k in CROP_ORDER] + [0, 0, 0])))

    def frame(self, ms, seen, gap, write_us, ordinal, actual, bank, cur, after, flags, result=0):
        self.rec(9, ms, struct.pack('<5I4BI', seen & M, gap, write_us, ordinal, actual, bank, cur, after, flags, result))

    def build(self, **head):
        data = b''.join(self.recs)
        h = dict(magic=0x5652375a, version=2, header_bytes=0x400, data_offset=0x400, file_bytes=0x400 + len(data),
                 data_used=len(data), data_size=229376, records=len(self.recs))
        h.update(head)
        words = [h.get(k, 0) for k in HFIELDS] + [0] * 204
        return struct.pack('<256I', *words) + data


def snap_values(over=None):
    v = {a: (a * 2654435761) & M for a in rp.SNAP_ADDRS}
    v.update({VSLOT: 0x1010bacf, VSLOT + 4: 0x1010ba7d, MEDIA + 8: 0xa18016e8, L1 + 4 * 0x200: 0x20000c12,
              MODEB: 0, LAYOUT0 + 8: 0})
    for s in range(0x44c, 0x455):
        v[L1 + 4 * s] = (s << 20) | 0x14426
    v.update(over or {})
    return [v[a] for a in rp.SNAP_ADDRS]


def sample_values(index, progress, **over):
    v = {a: 0 for a in rp.SAMPLE_ADDRS}
    v.update({0xa1f7128c: progress, 0xa18152dc: 1, 0xa18fa624: 7, GEOM + 0x14: 2, GEOM + 0x18: W1080 << 16,
              GEOM + 0x1c: H1080 << 16, GEOM + 0x2c: 2, 0x20068210: 0x40})
    for base in (PREV, PRIM):
        v[base + 0x08] = S1080
        v[base + 0x3c] = 1
        for i in range(8):
            v[base + 0x50 + 4 * i] = BANKS[i % 4]
        v[base + 0x70], v[base + 0x74] = 3, index
        v[base + 0x78], v[base + 0x7c] = BANKS[index], BANKS[index] + 0x378200
    v.update(over)
    return [v[a] for a in rp.SAMPLE_ADDRS]


CFA_VALUES = {(0, 0): 1000, (0, 1): 2000, (1, 0): 2010, (1, 1): 600}   # RGGB-like bank-origin means for BYTES
PERIOD = 33367
US0 = M - 2_000_000          # the INDEX microseconds wrap during the clip


def model_us(size, a=400, mbps=250):
    return int(round(a + size / mbps))


def bench_phases(w, stall_us=60000, start_ms=12100):
    t = start_ms
    for p, (size, calls, src) in enumerate(rp.PHASE_DEF):
        times = [model_us(size)] * calls
        if p == 6:
            times[40] += stall_us
        w.bench(t, p, size, calls, times, source=src, start_ms=t)
        t += 400


def full_log(clip_frames=300, skip_at=100):
    w = LogWriter()
    w.table(5000, 1, rp.SNAP_ADDRS)
    w.table(5000, 2, rp.SAMPLE_ADDRS)
    w.snap(5000, SNAP_LOAD, 5_000_000, 0, snap_values())
    w.event(5200, E_TRIGGER, 1)
    w.event(12000, E_BENCH_START, 1, 0)
    w.snap(12050, SNAP_BENCH, 12_050_000, 0, snap_values())
    bench_phases(w)
    w.event(16000, E_BENCH_END, B_PASS, 9, 4000, 1)
    w.event(16000, E_TRIGGER_DELETE, 0)
    w.event(20000, E_MOVIE, 1, 0x10, 7, 1)
    w.snap(20000, SNAP_MOVIE, 20_000_000, 0, snap_values({MODEB: 1, LAYOUT0 + 8: 0xa2865348}))
    w.event(25000, E_REC_START, 1, 0x70, 0, 7)
    w.event(25000, 14, 1, 0)                                          # PSTOP (65760e4): word 0 at clip start
    w.snap(25000, SNAP_REC_START, 25_000_000, 1, snap_values({MODEB: 1, LAYOUT0 + 8: 0xa2865348}))
    ms, idx, us = 25000, 0, US0
    nbytes, row = 0, 3
    for i in range(clip_frames):
        prev, step = idx, (2 if i == skip_at else 1)
        idx = (idx + step) % 4
        us = (us + PERIOD * step) & M
        ms += 33 * step
        w.index(ms, us, 0xff if i == 0 else prev, idx, (idx + 3) % 4, 1 if (i == skip_at) else 0, BANKS[idx],
                BANKS[idx] + 0x378200, 3)
        if i % 5 == 0:
            w.sample(ms, us, 1, sample_values(idx, ms - 25000))
        if i in (1, 2, 3, 64):
            off = row * S1080 + (S1080 // 2 // 192) * 192
            vals = [CFA_VALUES[(row & 1, j & 1)] + (j >> 1) for j in range(43)]
            data = pack12(vals[:42]) + bytes([vals[42] & 0xff])
            w.bytes_(ms, us, prev, BANKS[prev] + off, off, row, data)
            nbytes += 1
            row += 97
        if i == 70:
            w.crop(ms, result=1, clip=1, tries=1, bank=prev, bank_address=BANKS[prev], src_w=W1080, src_h=H1080,
                   stride=S1080, x0=712, y0=402, crop_w=640, crop_h=360, copy_us=900, index_before=idx,
                   index_after=idx, bank_now=BANKS[prev], stride_now=S1080, sensor_mode=7, type_word=0x18,
                   progress_ms=ms - 25000, span_us=1500)
    w.event(ms + 100, E_REC_END, 1, 1, ms + 100 - 25000, clip_frames)
    w.snap(ms + 100, SNAP_REC_END, 36_000_000, 1, snap_values({MODEB: 1, LAYOUT0 + 8: 0xa2865348}))
    w.event(ms + 6000, E_CROP_FILE, 1, 0, 349696, 52000)
    head = dict(flags=NATIVE | NAMED | TRIGGER | MMIO_OK | BENCH_DONE, boot_ms=3000, boot_us_lo=3_000_000,
                now_ms=ms + 6000, ticks=900, saves=5, last_save_ms=ms + 6000, file_index=0, clips=1,
                samples=sum(1 for r in w.recs if r[0] == 3), index_events=clip_frames, byte_samples=nbytes, crops=1,
                crop_files=1, snaps=sum(1 for r in w.recs if r[0] == 2), bench_attempts=1, bench_result=B_PASS,
                bench_phases=9, bench_ms=4000, movie_entries=1, events=sum(1 for r in w.recs if r[0] == 7),
                l1_mmio=0x20000c12, max_poll_gap_ms=3, index_skips=1, valid_frames=clip_frames - 2,
                marker_ms=5300, bank_map_ok=1)
    return w, head


def crop_file(width=640, height=360, x0=712, y0=402, pixels=None, stride=None):
    stride = stride or width * 3 // 2
    pixels = pixels if pixels is not None else [(x * 5 + y * 11) % 4096 for y in range(height) for x in range(width)]
    rows = b''.join(pack12(pixels[y * width:(y + 1) * width]).ljust(stride, b'\0') for y in range(height))
    head = dict(magic=0x4352375a, version=1, header_bytes=4096, data_offset=4096, data_bytes=stride * height,
                crop_w=width, crop_h=height, row_bytes=stride, src_w=W1080, src_h=H1080, src_stride=S1080,
                src_format=2, x0=x0, y0=y0, bank_index=2, bank_address=BANKS[2], clip=1, ms=27000, us_lo=1234,
                copy_us=900, index_before=3, index_after=3, tries=1, geom_control=2, sensor_mode=7,
                type_word=0x18, progress_ms=2100)
    words = ([head.get(k, 0) for k in rd.CROP_FIELDS] + BANKS * 2 + sample_values(3, 2100) +
             [0] * (64 - len(rp.SAMPLE_ADDRS)))
    words += [0, 1, 0, 0]                                     # log_index, crop_number, reserved
    return struct.pack('<104I', *words).ljust(4096, b'\0') + rows, pixels


TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 10: 8}


def read_tiff(b):
    """Minimal little-endian TIFF reader: {tag: (type, values)}, tag order, next IFD offset."""
    assert b[:4] == b'II*\0'
    ifd = struct.unpack_from('<I', b, 4)[0]
    n = struct.unpack_from('<H', b, ifd)[0]
    tags, order = {}, []
    for i in range(n):
        e = ifd + 2 + 12 * i
        tid, typ, cnt, val = struct.unpack_from('<HHII', b, e)
        size = TYPE_SIZE[typ] * cnt
        raw = b[e + 8:e + 8 + size] if size <= 4 else b[val:val + size]
        if typ == 2:
            v = raw.rstrip(b'\0').decode('ascii')
        elif typ in (1, 7):
            v = tuple(raw)
        elif typ == 3:
            v = struct.unpack('<%dH' % cnt, raw)
        elif typ == 4:
            v = struct.unpack('<%dI' % cnt, raw)
        elif typ == 5:
            x = struct.unpack('<%dI' % (2 * cnt), raw)
            v = tuple(zip(x[0::2], x[1::2]))
        else:
            x = struct.unpack('<%di' % (2 * cnt), raw)
            v = tuple(zip(x[0::2], x[1::2]))
        tags[tid] = (typ, v)
        order.append(tid)
    return tags, order, struct.unpack_from('<I', b, ifd + 2 + 12 * n)[0]


def quiet(fn, *a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        r = fn(*a, **k)
    return r, buf.getvalue()


# ---- tests ---------------------------------------------------------------------------------------------------
class LayoutTests(unittest.TestCase):
    def test_sizes_match_static_asserts(self):
        self.assertEqual(rp.HEADER.size, 0x400)
        self.assertEqual((rp.EVENT.size, rp.INDEX.size, rp.BYTES.size, rp.BENCH.size), (28, 28, 92, 92))
        self.assertEqual((rp.FRAME.size, rp.RF_HEAD.size, rp.RESERVED_AT), (36, 0x70, 0xd0))
        self.assertEqual(len(rp.SAMPLE_ADDRS_V1), 45)
        self.assertEqual(rd.crop_file_bytes(640, 360), 349696)
        self.assertEqual(rp.ENUMS['RVP_CROP_BYTES'], 349696)
        self.assertEqual(rd.CROP_HEAD_SIZE, 0x1a0)
        self.assertEqual(len(rp.SNAP_ADDRS), 340)
        self.assertEqual(len(rp.SAMPLE_ADDRS), 63)
        self.assertEqual(len(rd.SAMPLE_NAMES), len(rp.SAMPLE_ADDRS))
        self.assertEqual(rp.HEADER_WORDS, HFIELDS)
        self.assertEqual(rp.CROP_WORDS, CROP_ORDER)
        self.assertEqual(len(LogWriter().build()), 0x400)

    def _c(self):
        if C_HEADER is None:
            self.skipTest('raw_probe.h not found (set Z7_RAW_PROBE_H)')
        text = c_text(C_HEADER)
        return text, c_enums(text)

    def test_enums_match_c_header(self):
        text, enums = self._c()
        for name, value in rp.ALL_ENUMS.items():
            self.assertIn(name, enums, name)
            self.assertEqual(value, enums[name], name)
        for group in ('RVP_R_', 'RVP_E_', 'RVP_B_', 'RVP_C_', 'RVP_SNAP_', 'RVP_END_', 'RVP_S_', 'RVP_G_', 'RVP_PUT_',
                      'RVP_RO_', 'RVP_RC_', 'RVP_F_', 'RVP_REC_'):
            missing = [k for k in enums if k.startswith(group) and k not in rp.ALL_ENUMS]
            self.assertEqual(missing, [], group)
        self.assertEqual(enums['RVP_CROP_BYTES'], rd.crop_file_bytes(enums['RVP_CROP_W'], enums['RVP_CROP_H']))
        self.assertEqual(enums['RVP_CROP_HEAD'], rd.CROP_HEAD_BYTES)
        self.assertEqual(enums['RVP_CROP_MAGIC'], rd.CROP_MAGIC)

    def test_structs_match_c_header(self):
        text, enums = self._c()
        asserted = c_static_sizes(text)
        self.assertEqual(asserted, {'z7_rvp_header': 0x400, 'z7_rvp_event': 28, 'z7_rvp_index': 28,
                                    'z7_rvp_bytes': 92, 'z7_rvp_bench': 92, 'z7_rvp_frame': 36})
        for name, layout in rp.LAYOUTS.items():
            fields, size = c_struct(text, name, enums)
            self.assertEqual(layout.offsets(), fields, name)
            self.assertEqual(layout.size, size, name)
            if name in asserted:
                self.assertEqual(layout.size, asserted[name], name)
        fields, size = c_struct(text, 'z7_rvp_crop_head', enums)
        self.assertEqual(rd.CROP_HEAD_LAYOUT, fields)
        self.assertEqual(rd.CROP_HEAD_SIZE, size)

    def test_tables_and_phases_match_c_header(self):
        text, enums = self._c()
        self.assertEqual([(a, n) for _, a, n in rp.SNAP_SPEC], c_table(text, 'snap', enums))
        self.assertEqual([(a, n) for _, a, n in rp.SAMPLE_SPEC], c_table(text, 'sample', enums))
        m = re.search(r'z7_rvp_phase_def\[RVP_BENCH_PHASES\]=\{(.*?)\};', text, flags=re.S)
        phases = [tuple(c_eval(x, enums) for x in t) for t in re.findall(r'\{(\w+),(\w+),(\w+)\}', m.group(1))]
        self.assertEqual(tuple(phases), rp.PHASE_DEF)
        grab = text[text.index('static void z7_rvp_grab'):text.index('static void z7_rvp_clip')]
        self.assertEqual(c_eval(re.search(r'z7_rvp_alloc\(RVP_R_CROP,([^)]*)\)', grab).group(1), enums) // 4,
                         rp.CROP_RECORD_WORDS)
        cmap = {'result': 'result', 'clip': 'clip', 'tries': 'tries', 'b': 'bank', 'g->banks[b]': 'bank_address',
                'w': 'src_w', 'h': 'src_h', 'g->stride': 'stride', 'x0': 'x0', 'y0': 'y0', 'cw': 'crop_w',
                'ch': 'crop_h', 'c->copy_us': 'copy_us', 'next': 'index_before', 'after': 'index_after',
                'bank_now': 'bank_now', 'stride_now': 'stride_now', 'c->sensor_mode': 'sensor_mode',
                'c->type_word': 'type_word', 'c->progress_ms': 'progress_ms',
                'span>0xffffffffu ? 0xffffffffu : (uint32_t)span': 'span_us'}
        assigned = {int(i): cmap[e.strip()] for i, e in re.findall(r'\be\[(\d+)\]=([^;]+);', grab)}
        self.assertEqual([assigned[i] for i in range(2, 2 + len(assigned))], rp.CROP_WORDS)
        self.assertIn('span>=RVP_CROP_MAX_US ? RVP_C_SLOW', grab)
        self.assertIn('"RAW"', text[text.index('static void z7_rvp_crop_write'):])


class DecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        w, head = full_log()
        cls.data = w.build(**head)
        cls.r = rp.decode(cls.data)

    def test_header_and_counts(self):
        r = self.r
        self.assertEqual(r['problems'], [])
        self.assertEqual(r['notes'], [])
        h = r['header']
        self.assertEqual(h['file_name'], 'Z7RVP.DAT')
        self.assertEqual(h['flags_names'], ['NATIVE', 'NAMED', 'TRIGGER', 'MMIO_OK', 'BENCH_DONE'])
        self.assertEqual(h['bench_result_name'], 'PASS')
        self.assertIn('section -> 0x20000000', h['l1_mmio_text'])
        self.assertEqual(r['counts']['BENCH'], 9)
        self.assertEqual(r['counts']['INDEX'], 300)
        self.assertEqual(r['counts']['CROP'], 1)
        self.assertEqual(r['data_end'], len(self.data))

    def test_events_and_tables(self):
        r = self.r
        kinds = [e['kind_name'] for e in r['events']]
        self.assertEqual(kinds[:4], ['TRIGGER', 'BENCH_START', 'BENCH_END', 'TRIGGER_DELETE'])
        self.assertEqual(rp.event_text(r['events'][-1]), 'crop 1 file Z7RC01.RAW: written, 349696 bytes, 52000 us')
        self.assertEqual(r['tables'][1], rp.SNAP_ADDRS)
        self.assertEqual(r['tables'][2], rp.SAMPLE_ADDRS)

    def test_snapshots_labelled(self):
        r = self.r
        self.assertEqual([s['reason_name'] for s in r['snapshots']], ['LOAD', 'BENCH', 'MOVIE', 'REC_START', 'REC_END'])
        chk = r['snap_checks'][0]
        ex = {x['address']: x['ok'] for x in chk['expect']}
        self.assertEqual(ex, {'0xa29f8b58': True, '0xa29f8b5c': True, '0xa18016e4': True})
        self.assertTrue(chk['l1_0x200']['module_mmio_ok'])
        self.assertEqual(chk['slot_sections_identity'], '9 of 9 logged sections identity normal memory')
        self.assertTrue(rp.label(VSLOT).startswith('RVP_VSLOT: IRQ 0x5E'))
        self.assertEqual(rp.label(0xa1f1d98c + 0x68 * 0x30 + 8), 'RVP_POOL(0x30)+0x08: size')
        self.assertEqual(rp.label(0xa261e6fc + 4 * 0x33), 'RVP_POOLBASE[0x33]: pool 0x33 base')
        self.assertEqual(rp.label(0xa261e594 + 8), 'RVP_CONFIG+0x08')
        self.assertEqual(rp.label(L1 + 4 * 0x44d), 'RVP_L1[0x44d]: section 0x44d00000')
        self.assertEqual(r['snap_checks'][2]['mode_byte'], '0x00000001')

    def test_clip_summary(self):
        c = self.r['clips'][0]
        self.assertEqual((c['clip'], c['end_reason'], c['changes']), (1, 'IDLE', 300))
        g = c['geometry'][0]
        self.assertEqual((g['format'], g['width'], g['height'], g['control'], g['prev_stride'], g['stride_formula']),
                         (2, 2070, 1166, 2, 3120, 3120))
        self.assertTrue(g['prev_stride_ok'])
        b = c['prev_banks'][0]
        self.assertEqual(b['match'], 'equal 0x44C00000 + k*0x220D000, k = 0..3 in order')
        self.assertTrue(b['repeat'])
        self.assertEqual(c['module_check'], [{'count': 60, 'refusals': ['accepted']}])
        self.assertEqual(c['prev_cursor_rel'], [('bank[now] +0x378200', 60)])
        x = c['index']
        self.assertEqual(x['events'], 300)
        self.assertEqual(x['interval_us']['median'], PERIOD)
        self.assertEqual(x['nearest_rate'], 29.97)
        self.assertAlmostEqual(x['fps_median'], 29.97, places=2)
        self.assertEqual((x['skips'], x['long_gaps'], x['first_prev']), (1, 1, 0xff))
        self.assertEqual(x['cursor_rel'], [('bank[now] +0x378200', 300)])
        self.assertEqual(x['primary_minus_now'], [('3', 300)])

    def test_bytes_unpacked_with_row_parity(self):
        rec = self.r['bytes'][0]                      # row 3: an odd row (G2, B in the RGGB-like test scene)
        self.assertEqual(rec['values'][:4], [2010, 600, 2011, 601])
        self.assertEqual(len(rec['values']), 42)
        self.assertEqual(rec['tail_byte'], (2010 + 21) & 0xff)
        self.assertEqual(self.r['bytes'][1]['values'][:4], [1000, 2000, 1001, 2001])
        y = self.r['clips'][0]['bytes']
        self.assertEqual(y['samples'], 4)
        self.assertEqual([row['row'] for row in y['rows']], [3, 100, 197, 294])
        self.assertEqual([row['row_parity'] for row in y['rows']], [1, 0, 1, 0])
        self.assertEqual({row['col'] for row in y['rows']}, {1024})
        self.assertEqual(y['means'], [[1010.0, 2010.0], [2020.0, 610.0]])
        self.assertTrue(y['cfa_hint'].startswith('G likely on the anti-diagonal'))

    def test_crop_record(self):
        c = self.r['crops'][0]
        self.assertEqual((c['result_name'], c['x0'], c['y0'], c['crop_w'], c['crop_h'], c['crop_number']),
                         ('KEPT', 712, 402, 640, 360, 1))
        cc = self.r['clips'][0]['crops'][0]
        self.assertEqual(cc['cfa_shift'], (0, 0))
        self.assertAlmostEqual(cc['copy_frames'], 900 / PERIOD, places=3)

    def test_bench_report_and_verdicts(self):
        b = self.r['bench_report']
        self.assertEqual(len(b), 1)
        b = b[0]
        ph = {q['phase']: q for q in b['phases']}
        self.assertEqual(ph[6]['max_us'], model_us(2 << 20) + 60000)
        self.assertEqual(ph[6]['median_us'], model_us(2 << 20))
        self.assertAlmostEqual(ph[7]['mbps'], FRAME_RATE_1080, places=1)
        self.assertEqual(ph[8]['calls_done'], 8)
        self.assertEqual(ph[0]['source'], 'heap buffer')
        self.assertEqual(ph[7]['source'], 'frame slots')
        self.assertAlmostEqual(b['fit']['overhead_us'], 400, delta=2)
        self.assertAlmostEqual(b['fit']['stream_mbps'], 250, delta=0.5)
        v = {(x['target'], x['primary']): x['verdict'] for x in b['verdicts']}
        self.assertEqual(v[('1080p 29.97', True)], 'GO')
        self.assertEqual(v[('1080p 59.94', True)], 'MARGINAL')
        self.assertEqual(v[('4K 23.976', True)], 'NO-GO')
        self.assertEqual(v[('4K 29.97', True)], 'NO-GO')
        self.assertEqual(v[('1080p 29.97', False)], 'GO')
        self.assertEqual(v[('1080p 59.94', False)], 'NO-GO')
        prim = [x for x in b['verdicts'] if x['primary']]
        self.assertTrue(all(x['source'].endswith('whole-frame calls') for x in prim))
        self.assertTrue(any('sustained-stream replay is worse' in n for n in b['notes']))
        self.assertTrue(any('short run' in n for n in b['notes']))

    def test_ratio_changes_4k(self):
        r = rp.decode(self.data, ratio=1.6)
        v = {x['target']: x['verdict'] for x in r['bench_report'][0]['verdicts'] if x['primary']}
        self.assertEqual(v['4K 23.976'], 'GO')
        self.assertEqual(v['4K 29.97'], 'MARGINAL')

    def test_report_and_json_cli(self):
        out = io.StringIO()
        rp.report(self.r, out)
        text = out.getvalue()
        for s in ('== benchmark ==', 'MARGINAL', 'nearest 29.97', 'RVP_VSLOT: IRQ 0x5E', 'Z7RC01.RAW',
                  'G likely on the anti-diagonal'):
            self.assertIn(s, text)
        text.encode('ascii')
        with tempfile.TemporaryDirectory() as d:
            log, js = Path(d) / 'Z7RVP.DAT', Path(d) / 'out.json'
            log.write_bytes(self.data)
            code, printed = quiet(rp.main, [str(log), '--json', str(js), '--ratio', '1.0'])
            self.assertEqual(code, 0)
            j = json.loads(js.read_text(encoding='utf-8'))
            self.assertEqual(j['header']['file_name'], 'Z7RVP.DAT')
            self.assertEqual(len(j['records']), len(self.r['records']))
            self.assertEqual(j['snapshots'][0]['values']['0xa29f8b58'], 0x1010bacf)
            self.assertEqual(j['samples'][0]['frame_regs']['width'], 2070)
            self.assertEqual(j['bench_report'][0]['verdicts'][0]['verdict'], 'GO')


FRAME_RATE_1080 = rp.FRAME_1080 / model_us(rp.FRAME_1080)


class BenchMathTests(unittest.TestCase):
    def test_fifo(self):
        self.assertEqual(rp.fifo([10_000] * 10, 50, 3), (10, 1, 0))
        # one 100 ms frame at 50 fps (20 ms period) with 3 slots: frames 1..4 arrive while it is written
        n, worst, dropped = rp.fifo([100_000] + [1_000] * 9, 50, 3)
        self.assertEqual((n, worst), (10, 3))
        self.assertEqual(dropped, 2)

    def test_stream_service_and_fit(self):
        self.assertEqual(rp.stream_service([(100, 10)] * 10, 250), [25.0, 25.0, 25.0, 25.0])
        a, b = rp.fit([(s, 400 + s / 250) for s in (1 << 17, 1 << 18, 1 << 19, 1 << 20, 1 << 21)])
        self.assertAlmostEqual(a, 400)
        self.assertAlmostEqual(b, 250)
        self.assertIsNone(rp.fit([(1, 2)]))

    def test_verdict_rules(self):
        self.assertEqual(rp.verdict(140, 100, 0), 'GO')
        self.assertEqual(rp.verdict(124, 100, 0), 'MARGINAL')
        self.assertEqual(rp.verdict(140, 100, 1), 'NO-GO')
        self.assertEqual(rp.verdict(99, 100, 0), 'NO-GO')
        self.assertEqual(rp.verdict(500, 330, 0), 'MARGINAL')       # need above 320 MB/s is never GO

    def test_gated_attempt_then_pass(self):
        w = LogWriter()
        w.table(5000, 1, rp.SNAP_ADDRS)
        w.table(5000, 2, rp.SAMPLE_ADDRS)
        w.event(12000, E_BENCH_START, 1, 0)
        w.bench(12100, 0, 0x200000, 8, [], result=B_GATE, fail_ret=0x80000001)
        w.event(12100, E_BENCH_END, B_GATE, 0, 5, 1)
        w.event(30000, E_BENCH_START, 2, 0)
        bench_phases(w, start_ms=30100)
        w.event(34000, E_BENCH_END, B_PASS, 9, 4000, 2)
        r = rp.decode(w.build(bench_attempts=2, bench_result=B_PASS, bench_phases=9))
        self.assertEqual(r['problems'], [])
        rep = r['bench_report']
        self.assertEqual([x['attempt'] for x in rep], [1, 2])
        self.assertEqual(rep[0]['end']['result'], 'GATE')
        self.assertEqual(rep[0]['phases'][0]['fail']['state'], '0x80000001 [HALF bench-gate]')
        self.assertEqual(rep[0]['verdicts'], [])
        self.assertEqual(len(rep[1]['phases']), 9)
        self.assertEqual(rep[1]['end']['result'], 'PASS')


class NewerHeaderTests(unittest.TestCase):
    """raw_probe.h additions after 0a1a515 (82cf0af, c588faa): CROP result 4 SLOW with span_us at e[22], EVENT 13
    CROP_WAIT, CROP_FILE put codes GPVR/VCUT, BENCH delete_r 0xfffffffe (deferred, GATE), LEFTOVER b 0xfffffffe,
    all-ones SAMPLE records (skipped); 65760e4: EVENT 14 PSTOP (stop-pending word at clip start)."""

    def log(self):
        w = LogWriter()
        w.table(5000, 1, rp.SNAP_ADDRS)
        w.table(5000, 2, rp.SAMPLE_ADDRS)
        w.event(9000, E_REC_START, 1, 0x70, 0, 7)
        w.event(9000, 14, 1, 0)                                       # PSTOP: word 0 at clip start
        w.sample(9001, 100, 1, sample_values(0, 1))
        w.sample(9021, 20100, 1, [M] * len(rp.SAMPLE_ADDRS))
        w.crop(9030, result=4, clip=1, tries=1, bank=0, bank_address=BANKS[0], src_w=W1080, src_h=H1080,
               stride=S1080, x0=712, y0=402, crop_w=640, crop_h=360, copy_us=1200, index_before=1, index_after=1,
               bank_now=BANKS[0], stride_now=S1080, span_us=21000)
        w.snap(9100, 4, 90000, 1, snap_values({PSTOP: 1}))           # REC_END snapshot: stop requested
        w.event(9100, E_REC_END, 1, 1, 100, 1)
        w.event(15000, 13, 1, 1)
        w.event(15500, 13, 1, 2)
        w.event(16000, E_CROP_FILE, 1, 0x54554356, 349696, 900)
        w.event(16500, E_CROP_FILE, 2, 0x52565047, 349696, 10)
        w.event(17000, E_LEFTOVER, 3, 0xfffffffe)
        # a phase that wrote everything but whose delete was deferred: delete_r 0xfffffffe, result GATE
        w.rec(6, 18000, struct.pack('<21I', 0, 0x200000, 8, 8, 0, 900, 2000, 0, 0x10001, 0, 0xfffffffe, B_GATE, M,
                                    0, 0, 1000, 0, 80000, 0, 18000, 18080) + struct.pack('<8I', *([9000] * 8)))
        return rp.decode(w.build())

    def test_crop_slow_and_span(self):
        r = self.log()
        self.assertEqual(r['problems'], [])
        x = r['crops'][0]
        self.assertEqual((x['result'], x['result_name'], x['span_us'], x['copy_us']), (4, 'SLOW', 21000, 1200))
        self.assertNotIn('crop_number', x)                            # not kept: no file
        out = io.StringIO()
        rp.report(r, out)
        self.assertIn('copy 1200 us (span 21000 us)', out.getvalue())
        self.assertEqual(rp.span_text(0), 'span not logged')         # builds before 82cf0af

    def test_events_and_put_codes(self):
        texts = [rp.event_text(e) for e in self.log()['events']]
        self.assertIn('crop 1: card busy before create, nothing made; wait 1 (given up at 3)', texts)
        self.assertIn('crop 1: card busy before create, nothing made; wait 2 (given up at 3)', texts)
        self.assertTrue(any('error 0x54554356 (CUT: card busy, file closed short)' in t for t in texts))
        self.assertTrue(any('error 0x52565047 (GATED: card busy before create, nothing made)' in t for t in texts))
        self.assertIn('leftover A:\\Z7RVB3.DAT not deleted: card busy', texts)

    def test_deferred_bench_delete(self):
        q = self.log()['bench_report'][0]['phases'][0]
        self.assertEqual(q['result'], 'GATE')
        self.assertEqual(q['left_on_card'], 'Z7RVB1.DAT not deleted: press, capture or recording at that moment')
        self.assertEqual(q['mbps'], round(8 * 0x200000 / 72000, 2))

    def test_pstop_event(self):
        r = self.log()
        e = [x for x in r['events'] if x['kind'] == 14][0]
        self.assertEqual(e['kind_name'], 'PSTOP')
        self.assertIn('stop-pending word 0xA261D6F0 = 0x00000000 at start', rp.event_text(e))
        c = r['clips'][0]
        self.assertEqual((c['pstop_start'], c['pstop_end'], c['pstop_changed']), ('0x00000000', '0x00000001', True))
        self.assertNotIn('pstop_odd_samples', c)
        out = io.StringIO()
        rp.report(r, out)
        self.assertIn('changed: stop requested', out.getvalue())

    def test_pstop_nonzero_no_frame_reads(self):
        w = LogWriter()
        w.table(5000, 1, rp.SNAP_ADDRS)
        w.table(5000, 2, rp.SAMPLE_ADDRS)
        w.event(9000, E_REC_START, 1, 0x70, 0, 7)
        w.event(9000, 14, 1, 0x00000004)
        w.event(9100, E_REC_END, 1, 1, 100, 0)
        w.event(10000, E_REC_START, 2, 0x70, 0, 7)                    # word zero, no reads: not this reason
        w.event(10000, 14, 2, 0)
        w.event(10100, E_REC_END, 2, 1, 100, 0)
        r = rp.decode(w.build())
        c1, c2 = r['clips']
        self.assertEqual(c1['pstop_start'], '0x00000004')
        self.assertEqual(c1['no_frame_reads'], 'no frame reads: stop-pending word nonzero at start (likely reason)')
        self.assertNotIn('no_frame_reads', c2)
        out = io.StringIO()
        rp.report(r, out)
        self.assertIn('stop-pending word: 0x00000004 at start', out.getvalue())
        self.assertIn('no frame reads: stop-pending word nonzero at start', out.getvalue())

    def test_all_ones_sample_skipped(self):
        r = self.log()
        self.assertTrue(r['samples'][1]['skipped'])
        c = r['clips'][0]
        self.assertEqual((c['samples'], c['skipped_samples']), (1, 1))
        self.assertEqual(c['geometry'][0]['width'], 2070)
        out = io.StringIO()
        rp.report(r, out)
        self.assertIn('1 skipped (all 0xFFFFFFFF', out.getvalue())


class TruncationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        w, head = full_log(clip_frames=80)
        cls.data = w.build(**head)

    def test_mid_record(self):
        cut = self.data[:-10]
        r = rp.decode(cut)
        self.assertTrue(any('ends mid-record' in p or 'data ends mid-record' in p for p in r['problems']),
                        r['problems'])
        self.assertTrue(any('truncated' in p for p in r['problems']))
        self.assertIsNotNone(r['partial_record'])
        self.assertEqual(len(r['records']), len(rp.decode(self.data)['records']) - 1)
        rp.report(r, io.StringIO())

    def test_header_only_and_short(self):
        for n in (0, 3, 100, 0x3ff, 0x400, 0x404, 0x409):
            r = rp.decode(self.data[:n])
            self.assertTrue(r['problems'], n)
            rp.report(r, io.StringIO())
            rp.to_json(r)

    def test_every_cut_point_survives(self):
        for n in list(range(0x400, len(self.data), 211)) + [len(self.data) - k for k in range(1, 12)]:
            r = rp.decode(self.data[:n])
            rp.report(r, io.StringIO())

    def test_corrupt_length_stops_walk(self):
        bad = bytearray(self.data)
        off = 0x400 + struct.unpack_from('<H', bad, 0x402)[0] * 4       # second record
        struct.pack_into('<HH', bad, off, 7, 0)
        r = rp.decode(bytes(bad))
        self.assertTrue(any('claims 0 words' in p for p in r['problems']))
        self.assertEqual(len(r['records']), 1)

    def test_unknown_type_skipped(self):
        w = LogWriter()
        w.rec(42, 100, b'\0' * 8)
        w.event(200, E_TRIGGER, 0)
        r = rp.decode(w.build())
        self.assertEqual(r['counts'], {'type42': 1, 'EVENT': 1})
        self.assertTrue(any('unknown type 42' in p for p in r['problems']))

    def test_no_table_uses_mirror(self):
        w = LogWriter()
        w.sample(100, 1, 1, sample_values(0, 0))
        r = rp.decode(w.build())
        self.assertTrue(any('mirror' in p for p in r['problems']))
        self.assertEqual(rp.frame_regs(r['samples'][0]['view'])['width'], 2070)


class Raw12Tests(unittest.TestCase):
    def test_upstream_order_by_hand(self):
        self.assertEqual(list(rd.unpack_raw12(bytes([0xbc, 0x3a, 0x12]), 2, 1, 3, use_numpy=False)), [0xabc, 0x123])
        self.assertEqual(rp.unpack12(bytes([0xbc, 0x3a, 0x12])), [0xabc, 0x123])
        self.assertEqual(pack12([0xabc, 0x123]), bytes([0xbc, 0x3a, 0x12]))

    def test_ramp_round_trip(self):
        w, h = 64, 6
        vals = [(x * 67 + y * 1031) % 4096 for y in range(h) for x in range(w)]
        packed = b''.join(pack12(vals[y * w:(y + 1) * w]) for y in range(h))
        self.assertEqual(rd.pack_raw12(vals, w, h), packed)
        paths = [False] + ([True] if rd._np is not None else [])
        for use_np in paths:
            self.assertEqual(list(rd.unpack_raw12(packed, w, h, w * 3 // 2, use_numpy=use_np)), vals, use_np)

    def test_stride_padding_ignored(self):
        w, h, stride = 8, 3, 16             # (8*3/2 + 15) & ~15 = 16
        vals = list(range(100, 100 + w * h))
        packed = rd.pack_raw12(vals, w, h, stride)
        self.assertEqual(len(packed), stride * h)
        for use_np in [False] + ([True] if rd._np is not None else []):
            self.assertEqual(list(rd.unpack_raw12(packed, w, h, stride, use_numpy=use_np)), vals)
        with self.assertRaises(ValueError):
            rd.unpack_raw12(packed, 7, h, stride)


class CfaTests(unittest.TestCase):
    def test_shift_rule(self):
        self.assertEqual([rd.shift_cfa('RGGB', dy, dx) for dy, dx in ((0, 0), (0, 1), (1, 0), (1, 1))],
                         ['RGGB', 'GRBG', 'GBRG', 'BGGR'])
        for p in rd.PATTERNS:
            self.assertEqual(rd.shift_cfa(rd.shift_cfa(p, 1, 1), 1, 1), p)
            self.assertEqual(rd.shift_cfa(p, 2, 4), p)
        self.assertEqual(rd.shift_cfa('GBRG', 1, 0), 'RGGB')

    def test_choose(self):
        self.assertEqual(rd.choose_cfa({'y0': 402, 'x0': 712})[0], 'RGGB')
        self.assertEqual(rd.choose_cfa({'y0': 403, 'x0': 712})[0], 'GBRG')
        self.assertEqual(rd.choose_cfa({'y0': 5, 'x0': 6}, frame_cfa='GBRG')[0], 'RGGB')
        self.assertEqual(rd.choose_cfa({'y0': 402, 'x0': 712}, cfa='bggr')[0], 'BGGR')


class DngTests(unittest.TestCase):
    def convert(self, crop, *args):
        with tempfile.TemporaryDirectory() as d:
            src, dng, png = Path(d) / 'Z7RC01.RAW', Path(d) / 'out.dng', Path(d) / 'out.png'
            src.write_bytes(crop)
            code, text = quiet(rd.main, [str(src), '-o', str(dng), '--png', str(png)] + list(args))
            self.assertEqual(code, 0, text)
            return dng.read_bytes(), png.read_bytes(), text

    def test_crop_file_to_dng(self):
        crop, vals = crop_file()
        self.assertEqual(len(crop), 349696)
        dng, png, text = self.convert(crop)
        tags, order, nxt = read_tiff(dng)
        self.assertEqual(order, sorted(order))
        self.assertEqual(nxt, 0)
        t = {k: v for k, (_, v) in tags.items()}
        self.assertEqual((t[256], t[257], t[258], t[259], t[262], t[277], t[278]),
                         ((640,), (360,), (16,), (1,), (32803,), (1,), (360,)))
        self.assertEqual(t[279], (640 * 360 * 2,))
        self.assertEqual(t[33421], (2, 2))
        self.assertEqual(t[33422], (0, 1, 1, 2))
        self.assertEqual(t[50706], (1, 4, 0, 0))
        self.assertEqual(t[50708], 'Nikon Z 7 RAW probe')
        self.assertEqual((t[50714], t[50717]), ((252,), (4095,)))
        self.assertEqual(t[50721], tuple((m, 10000) for m in rd.Z7_MATRIX))
        self.assertEqual(rd.Z7II_MATRIX, rd.Z7_MATRIX)
        self.assertEqual(len(t[50728]), 3)
        self.assertEqual(t[50829], (0, 0, 360, 640))
        off, n = t[273][0], t[279][0]
        self.assertEqual(off + n, len(dng))
        self.assertEqual(list(struct.unpack('<%dH' % (640 * 360), dng[off:off + n])), vals)
        self.assertIn('RGGB at the bank origin shifted by (y0 & 1, x0 & 1) = (0,0) -> RGGB', text)
        self.assertIn("checked against the camera's own MP4", text)
        self.assertIn('1080p raster', text)
        self.assertIn('black estimate from the lowest percentile', text)
        self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
        w, h = struct.unpack('>II', png[16:24])
        self.assertEqual((w, h), (320, 180))
        idat_len = struct.unpack('>I', png[33:37])[0]
        self.assertEqual(png[37:41], b'IDAT')
        self.assertEqual(len(zlib.decompress(png[41:41 + idat_len])), 180 * (1 + 320 * 3))

    def test_odd_origin_shifts_pattern_and_identity_matrix(self):
        crop, _ = crop_file(width=16, height=8, x0=712, y0=403)
        dng, _, text = self.convert(crop, '--identity-matrix', '--black', '0')
        t = {k: v for k, (_, v) in read_tiff(dng)[0].items()}
        self.assertEqual(t[33422], (1, 2, 0, 1))                   # GBRG
        self.assertEqual(t[50714], (0,))
        self.assertEqual(t[50721], tuple((m, 10000) for m in rd.IDENTITY_MATRIX))
        self.assertIn('-> GBRG', text)

    def test_stats_and_numpy_paths_agree(self):
        vals = [rd.DEFAULT_BLACK + (300 if (y & 1, x & 1) == (0, 0) else 900 if (y + x) & 1 else 150)
                for y in range(8) for x in range(16)]
        vals[0], vals[1] = 0, 4095
        packed = rd.pack_raw12(vals, 16, 8)
        px = rd.unpack_raw12(packed, 16, 8, 24, use_numpy=False)
        if rd._np is not None:
            self.assertEqual(list(rd.unpack_raw12(packed, 16, 8, 24, use_numpy=True)), list(px))
        chans, total = rd.channel_stats(px, 16, 8, 'RGGB')
        self.assertEqual(list(chans), ['R', 'G1', 'G2', 'B'])
        self.assertEqual((chans['G1']['min'], chans['G1']['max']), (rd.DEFAULT_BLACK + 900, 4095))
        self.assertEqual(chans['R']['min'], 0)
        self.assertEqual(total['n'], 128)
        self.assertAlmostEqual(total['near_black'], 1 / 128)
        self.assertAlmostEqual(total['near_white'], 1 / 128)
        neutral, _ = rd.gray_world(chans, rd.DEFAULT_BLACK)
        self.assertEqual(neutral[1], 1.0)

    def test_truncated_and_bad_crops(self):
        crop, _ = crop_file(width=16, height=8)
        _, _, text = self.convert(crop[:-20])
        self.assertIn('file truncated: 7 of 8 rows present; using 6', text)
        _, _, text = self.convert(crop[:-30])
        self.assertIn('file truncated: 6 of 8 rows present; using 6', text)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'bad.RAW'
            p.write_bytes(b'\0' * 500)
            code, _ = quiet(rd.main, [str(p)])
            self.assertEqual(code, 2)
            p.write_bytes(crop[:100])
            code, _ = quiet(rd.main, [str(p)])
            self.assertEqual(code, 2)


# ---- step 2: the RAW recorder ---------------------------------------------------------------------------------
E_RAW_OPEN, E_RAW_CLOSE, E_CPU = 15, 16, 17
RO_OK, RO_RATE, RC_END, RC_SLOW = 1, 9, 1, 7
F_LATE, F_SKIP = 2, 4
REC_BYTES = 3641344
MOVQ, MOVFLIGHT = 0xa1f71190, 0xa1f71d88
RF_FIELDS = ('magic version header_bytes record_bytes w h stride format frame_bytes clip log_index file_number '
             'sensor_mode type_word us_lo us_hi ms control period_us reserved0').split()     # z7_rvp_rf_head, 0x00..0x4c


def bytes_off(row):
    return row * S1080 + (S1080 // 2 // 192) * 192


def patched_samples(index, progress, over):
    """sample_values with some words set by address."""
    vals = sample_values(index, progress)
    pos = {a: k for k, a in enumerate(rp.SAMPLE_ADDRS)}
    for a, v in over.items():
        vals[pos[a]] = v
    return vals


def raw_log(frames=40, missing_after=10, late_at=20, bytes_at=(5, 30), close=(RC_END, 0), file_index=0):
    """A version 2 log: one clip, 20 INDEX changes while arming, RAW_OPEN, FRAME records (one frame missing after
    missing_after, LATE at late_at), BYTES right before the FRAME of the same bank at bytes_at, RAW_CLOSE."""
    w = LogWriter()
    w.table(5000, 1, rp.SNAP_ADDRS)
    w.table(5000, 2, rp.SAMPLE_ADDRS)
    w.event(5000, E_CPU, 0x6000001f)
    w.event(25000, E_REC_START, 1, 0x70, 0, 7)
    w.event(25000, 14, 1, 0)
    ms, us, idx, nsamp = 25000, US0, 0, 0
    for i in range(20):
        prev, idx = idx, (idx + 1) % 4
        us, ms = (us + PERIOD) & M, ms + 33
        w.index(ms, us, 0xff if i == 0 else prev, idx, (idx + 3) % 4, 0, BANKS[idx], BANKS[idx] + 0x378200, 3)
        if i % 5 == 0:
            w.sample(ms, us, 1, patched_samples(idx, ms - 25000, {MOVQ + 8: i, MOVFLIGHT: i & 1}))
    w.event(ms, E_RAW_OPEN, 1, 1, RO_OK, 33000)
    row, checks = 3, []
    for j in range(frames):
        step = 2 if j == missing_after else 1
        idx = (idx + step) % 4
        us, ms = (us + PERIOD * step) & M, ms + 33 * step
        bank = (idx + 3) % 4
        if j in bytes_at:
            data = bytes((j * 7 + t) & 0xff for t in range(64))
            w.bytes_(ms, us, bank, BANKS[bank] + bytes_off(row), bytes_off(row), row, data)
            checks.append((j, bytes_off(row), data))
            row += 97
        w.frame(ms, us, 1200, 13400, j, REC_BYTES, bank, idx, idx, (F_LATE if j == late_at else 0) |
                (F_SKIP if step > 1 else 0))
        if j % 15 == 0:
            w.sample(ms, us, 1, patched_samples(idx, ms - 25000, {MOVQ + 8: 20 + j, MOVFLIGHT: 1}))
    w.event(ms + 5, E_RAW_CLOSE, close[0], frames, close[1], 0x10003)
    w.event(ms + 10, E_REC_END, 1, 1, ms + 10 - 25000, 20 + frames)
    head = dict(flags=NATIVE | NAMED | MMIO_OK, file_index=file_index, clips=1, now_ms=ms + 10,
                samples=sum(1 for r in w.recs if r[0] == 3), index_events=20 + frames,
                byte_samples=len(bytes_at), events=sum(1 for r in w.recs if r[0] == 7), l1_mmio=0x20000c12,
                valid_frames=20 + frames, raw_clips=1, raw_frames=frames, raw_dropped=1 if missing_after < frames else 0,
                raw_late=1 if late_at < frames else 0, raw_errors=1 if close[1] else 0, raw_max_write_us=13400,
                cpsr=0x6000001f)
    return w, head, checks


def rf_file(frames, w=W1080, h=H1080, stride=S1080, record=REC_BYTES, tail=b'', log_index=0, number=1, clip=1):
    head = dict(magic=0x4652375a, version=1, header_bytes=4096, record_bytes=record, w=w, h=h, stride=stride, format=2,
                frame_bytes=stride * h, clip=clip, log_index=log_index, file_number=number, sensor_mode=7,
                type_word=0x18, us_lo=1234, us_hi=0, ms=26000, control=2, period_us=33000, reserved0=0)
    hb = struct.pack('<28I', *([head[f] for f in RF_FIELDS] + BANKS * 2)).ljust(4096, b'\0')
    return hb + b''.join(bytes(f).ljust(record, b'\0') for f in frames) + tail


class RawRecLogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        w, head, cls.checks = raw_log()
        cls.data = w.build(**head)
        cls.r = rp.decode(cls.data)
        cls.x = cls.r['clips'][0]['raw']

    def test_clean_decode(self):
        r = self.r
        self.assertEqual(r['problems'], [])
        self.assertEqual(r['notes'], [])
        self.assertEqual(r['counts']['FRAME'], 40)
        self.assertEqual(r['header']['raw_frames'], 40)
        self.assertIn('mode SYS', r['header']['cpsr_text'])
        self.assertEqual(r['tables'][2], rp.SAMPLE_ADDRS)

    def test_raw_summary(self):
        x = self.x
        self.assertEqual(x['file'], 'Z7RF01.RAW')
        self.assertEqual(x['period_lower_bound_us'], 33000)
        self.assertEqual((x['frames'], x['missing'], x['expected']), (40, 1, 41))
        self.assertEqual(x['missing_at'], [{'after_ordinal': 9, 'missing': 1}])
        self.assertEqual(x['flags'], {'LATE': 1, 'SKIP': 1})
        self.assertEqual((x['trusted'], x['untrusted_ordinals']), (39, [20]))
        self.assertTrue(x['ordinals_ok'])
        self.assertEqual(x['nearest_rate'], 29.97)
        self.assertEqual(x['write_us']['median'], 13400)
        self.assertAlmostEqual(x['write_mbps_median'], 271.7, places=1)
        self.assertEqual(x['closes'][0]['reason'], 'END')
        self.assertEqual(x['problems'], [])
        self.assertEqual([(c['ordinal'], c['offset'], bytes(c['data'])) for c in x['byte_checks']],
                         [(j, off, d) for j, off, d in self.checks])

    def test_movq_summary(self):
        q = self.r['clips'][0]['movq']
        self.assertEqual(q['changing_words'][0]['offset'], 8)
        self.assertEqual(q['samples'], 7)
        self.assertGreater(q['video_in_flight'], 0.5)

    def test_report_and_json(self):
        buf = io.StringIO()
        rp.report(self.r, buf)
        text = buf.getvalue()
        self.assertIn('RAW recorder: 1 file(s) named, 40 frames written', text)
        self.assertIn('clip 1 RAW file Z7RF01.RAW opened: frame period at least 33000 us', text)
        self.assertIn('RAW file closed: END (recording ended), 40 frames, close ok', text)
        self.assertIn('40 of 41 frames', text)
        self.assertIn('CPSR at the first worker tick 0x6000001f: mode SYS', text)
        json.dumps(rp.to_json(self.r))

    def test_problems(self):
        w, head, _ = raw_log(frames=12, close=(RC_SLOW, 0x80000001))
        head['raw_frames'] = 11
        r = rp.decode(w.build(**head))
        x = r['clips'][0]['raw']
        self.assertIn('close returned 0x80000001: no more RAW files this power-on', x['problems'])
        self.assertIn('header raw_frames 11, 12 FRAME records', r['notes'])
        w2 = LogWriter()
        w2.frame(100, 1, 0, 13000, 0, REC_BYTES, 0, 1, 1, 0)
        r2 = rp.decode(w2.build())
        self.assertIn('1 FRAMES records outside a REC_START/REC_END pair', r2['problems'])

    def test_rate_event_text(self):
        e = {'kind': 15, 'kind_name': 'RAW_OPEN', 'a': 2, 'b': 0, 'c': RO_RATE, 'd': 16600}
        self.assertIn('not armed: frame period too short', rp.event_text(e))
        self.assertIn('16600', rp.event_text(e))

    def test_raw_menu_event_text(self):
        off = {'kind': 15, 'kind_name': 'RAW_OPEN', 'a': 1, 'b': 0, 'c': rp.RAW_OPEN_RESULTS['RVP_RO_OFF'], 'd': 0}
        self.assertIn('OFF not opened: RAW movie recording is OFF in the Movie shooting menu (menu row published)',
                      rp.event_text(off))
        off['d'] = 4
        self.assertIn('(menu row not published (status 4))', rp.event_text(off))
        read = {'kind': 18, 'kind_name': 'RAW_SETTING', 'a': 1, 'b': 1, 'c': 1, 'd': 0}
        self.assertEqual(rp.event_text(read),
                         'RAW movie recording read: A:\\Z7RAW.ON present, setting ON, menu row published')
        saved = {'kind': 18, 'kind_name': 'RAW_SETTING', 'a': 2, 'b': 0, 'c': 0, 'd': 2}
        self.assertEqual(rp.event_text(saved), 'RAW movie recording saved OFF (A:\\Z7RAW.ON deleted): ok, 2 toggles')
        saved.update(b=1, c=rp.PUT_RESULTS['RVP_PUT_GATED'])
        self.assertIn('ON (A:\\Z7RAW.ON written): error 0x52565047 (GATED', rp.event_text(saved))

    def test_version1_log(self):
        w = LogWriter()
        w.table(5000, 2, rp.SAMPLE_ADDRS_V1)
        w.sample(5000, 1, 0, [0] * 45)
        r = rp.decode(w.build(version=1, samples=1))
        self.assertEqual(r['problems'], [])
        self.assertNotIn('raw_frames', r['header'])
        r = rp.decode(w.build(version=1, samples=1, raw_frames=3))
        self.assertTrue(any('reserved in version 1' in p for p in r['problems']))
        r = rp.decode(w.build(version=3, samples=1))
        self.assertTrue(any('knows versions 1 and 2' in p for p in r['problems']))


class RawRecFileTests(unittest.TestCase):
    def run_tool(self, d, frames, log=None, extra=(), **kw):
        p = Path(d) / 'Z7RF01.RAW'
        p.write_bytes(rf_file(frames, **kw))
        args = [str(p), '--json', str(Path(d) / 'out.json')] + list(extra)
        if log is not None:
            (Path(d) / 'Z7RVP.DAT').write_bytes(log)
            args += ['--log', str(Path(d) / 'Z7RVP.DAT')]
        code, text = quiet(rr.main, args)
        return code, text, (json.loads((Path(d) / 'out.json').read_text()) if code == 0 else None)

    def test_byte_checks_against_the_log(self):
        w, head, checks = raw_log(frames=4, missing_after=99, late_at=3, bytes_at=(1, 3))
        frames = [bytearray(S1080 * H1080) for _ in range(4)]
        for j, off, data in checks:
            frames[j][off:off + 64] = data if j != 3 else bytes(64)      # record 3 (LATE) differs
        with tempfile.TemporaryDirectory() as d:
            code, text, js = self.run_tool(d, frames, w.build(**head), tail=b'\1' * 1000)
        self.assertEqual(code, 0, text)
        self.assertEqual(js['records'], 4)
        self.assertEqual([(c['ordinal'], c['trusted'], c['result']) for c in js['log']['byte_checks']],
                         [(1, True, 'match'), (3, False, 'MISMATCH')])
        self.assertIn('1 match, 0 mismatch in trusted frames, 1 mismatch in untrusted frames', text)
        self.assertIn('the cut last record (1000 bytes) is skipped', text)
        self.assertEqual(js['frames'][3]['flags'], ['LATE'])
        self.assertTrue(js['frames'][3]['same_as_prev'])     # records 2 and 3 are both all zero
        self.assertFalse(js['frames'][1]['same_as_prev'])

    def test_small_frames_to_dng_and_png(self):
        fw, fh, st = 64, 32, 96
        frames = []
        for k in range(3):
            px = [252 + ((x * 37 + y * 11 + k * 101) % 3000) for y in range(fh) for x in range(fw)]
            frames.append(pack12(px))
        frames[1] = frames[0]
        with tempfile.TemporaryDirectory() as d:
            code, text, js = self.run_tool(d, frames, extra=['--dng', '--png', '--frames', '0-1,2', '--every', '2'],
                                           w=fw, h=fh, stride=st, record=4096)
            out = Path(d) / 'Z7RF01_frames'
            names = sorted(p.name for p in out.iterdir())
            tags, _, _ = read_tiff((out / 'Z7RF01_000000.dng').read_bytes())
        self.assertEqual(code, 0, text)
        self.assertIn('w 64 (the recorder writes 2070)', text)
        self.assertEqual(names, ['Z7RF01_000000.dng', 'Z7RF01_000000.png', 'Z7RF01_000002.dng', 'Z7RF01_000002.png'])
        self.assertEqual((tags[256][1][0], tags[257][1][0]), (64, 32))
        self.assertTrue(js['frames'][1]['same_as_prev'])
        self.assertFalse(js['frames'][2]['same_as_prev'])

    def test_bad_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'x.RAW'
            p.write_bytes(b'\0' * 50)
            self.assertEqual(quiet(rr.main, [str(p)])[0], 2)
            p.write_bytes(rf_file([])[:4096].replace(struct.pack('<I', 0x4652375a), b'XXXX', 1))
            self.assertEqual(quiet(rr.main, [str(p)])[0], 2)
        self.assertEqual(rr.parse_frames('0-3,7,9-20', 10), [0, 1, 2, 3, 7, 9])


def write_samples(d):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    w, head = full_log()
    data = w.build(**head)
    (d / 'Z7RVP.DAT').write_bytes(data)
    (d / 'Z7RVP1.DAT').write_bytes(data[:len(data) * 2 // 3])
    width, height = 640, 360
    px = []
    for y in range(height):
        for x in range(width):
            v = 252 + int(1600 * (x / width)) + int(800 * (y / height))
            if (y & 1, x & 1) == (0, 0):
                v = 252 + int(2200 * (1 - x / width))                    # R
            elif (y & 1, x & 1) == (1, 1):
                v = 252 + int(1400 * (y / height))                       # B
            px.append(min(4095, v))
    crop, _ = crop_file(pixels=px)
    (d / 'Z7RC01.RAW').write_bytes(crop)
    for f in sorted(d.iterdir()):
        print('%s %d bytes' % (f, f.stat().st_size))


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--write-samples':
        write_samples(sys.argv[2])
    else:
        unittest.main()
