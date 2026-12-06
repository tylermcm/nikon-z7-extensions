"""Synthetic Z7VRMOT.DAT logs for tools/decode_z7_vrmot.py and tools/z7_vrmot_to_gyroflow.py (MIT).

LogWriter lays a file out from the C structs of z7-native-modules/plugins/vr_motion_log.h, packed by hand here
(independent of the decoder's tables); LayoutTests checks the decoder's tables against the C header itself. Run
directly, or in the unit suite (python -m unittest discover -s tests) through tests/test_decode_z7_vrmot.py.
"""
import contextlib
import csv
import io
import json
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import decode_z7_vrmot as vd  # noqa: E402
import z7_vrmot_to_gyroflow as gf  # noqa: E402

__all__ = ['LayoutTests', 'DecodeTests', 'HeartbeatTests', 'ConverterTests', 'Version2Tests']

C_HEADER = HERE.parent / 'z7-native-modules' / 'plugins' / 'vr_motion_log.h'
M = 0xffffffff
HFIELDS = '''magic version header_bytes data_offset file_bytes data_used data_size records flags boot_ms boot_us_lo
    boot_us_hi now_ms ticks sessions batches polls accepted busy unstable overruns invalid snaps events saves
    save_errors last_save_ms file_index tick_count tick_bytes tick_offset max_poll_gap_ms gated_sessions yields
    marker_ms last_session_ms c_first c_last now_us_lo now_us_hi'''.split()          # words 0..39, addresses 40..55
HTAIL = ('contradictions', 'count_revisions', 'early_ticks', 'stuck', 'stuck_ms')     # words 56..60 (0xE0)
SESSION_COUNTERS = ('polls', 'accepted', 'busy', 'unstable', 'batches', 'overruns', 'invalid', 'c_start', 'c_end',
                    'max_dc', 'max_poll_gap_ms', 'snaps')
VR_NORMAL, VR_OFF = 1 << 8, 0
HALF, FULL, CAPTURE, SLOT, MOVIE, REC, PHASE, SESSION = 1, 2, 4, 8, 16, 32, 64, 128
FIRST, INVALID, OVERRUN, REVISED, CONTRADICT = 1, 2, 4, 8, 16
BATCH0 = 88 + 24        # data offset of the first batch after a SESSION record and its START event


def motion(t_us):
    """Distinct per-axis counts for a sample time on the 8 ms grid."""
    n = t_us // 8000
    return n % 1000 - 500, n * 7 % 900 - 450, n * 13 % 400 - 200


class LogWriter:
    """A Z7VRMOT.DAT image as the module writes it (struct z7_vmo_header, ticks, records)."""

    def __init__(self, boot_ms=2000, boot_us=7_000_000, flags=1 | 8):
        self.h = dict(magic=0x4d56375a, version=1, header_bytes=0x400, data_offset=0x7c00, data_size=229376,
                      flags=flags, boot_ms=boot_ms, boot_us_lo=boot_us & M, boot_us_hi=boot_us >> 32, tick_bytes=40,
                      tick_offset=0x400, saves=1)
        self.n = dict.fromkeys(('records', 'sessions', 'events', 'batches', 'snaps', 'invalid', 'contradictions',
                                'count_revisions', 'overruns'), 0)
        self.ticks, self.data, self.sessions = [], bytearray(), []

    def _add(self, raw, kind):
        off = len(self.data)
        self.data += raw
        self.n['records'] += 1
        self.n[kind] += 1
        return off

    def session(self, start_ms, start_us, end_ms, end_us, start_state, end_state, end_reason=1, **kw):
        s = dict(index=len(self.sessions), start_ms=start_ms, start_us=start_us, end_ms=end_ms, end_us=end_us,
                 start_state=start_state, end_state=end_state, end_reason=end_reason, **dict.fromkeys(SESSION_COUNTERS, 0))
        s.update(kw)
        s['offset'] = self._add(bytes(88), 'sessions')
        self.sessions.append(s)
        return s

    def event(self, kind, ms, us, state, c, j=0, w=0, pmc=0):
        self._add(struct.pack('<BBHIIIIBBBB', 2, 6, kind, ms, us & M, state, c & M, j, w, pmc, 0), 'events')
        if kind == 4:
            self.n['overruns'] += 1
            self.sessions[-1]['overruns'] += 1

    def batch(self, slot, count, ts, c, flags, s):
        vals = [v for axis in s for v in axis]
        flags |= INVALID if -32768 in vals else 0
        self._add(struct.pack('<BBBBIHH12h', 3, 9, slot, count, ts & M, c & 0xffff, flags, *vals), 'batches')
        cur = self.sessions[-1]
        cur['batches'] += 1
        cur['invalid'] += bool(flags & INVALID)
        self.n['invalid'] += bool(flags & INVALID)
        self.n['contradictions'] += bool(flags & CONTRADICT)
        self.n['count_revisions'] += bool(flags & REVISED)

    def snap(self, ms, us, p, c, w=0, j=0, raw=bytes(576)):
        cur = self.sessions[-1]
        self._add(struct.pack('<BBHIIIIII576s', 4, 151, cur['index'], ms, us & M, p, c, w, j, raw), 'snaps')
        cur['snaps'] += 1

    def tick(self, ms, us, p, c, ts, state, lens=0x1234, focal=50, vr=1, j=0, x=0, y=0, z=0):
        self.ticks.append(struct.pack('<7IHBB4h', ms, us & M, p, c, ts & M, state, lens, focal, vr, j, x, y, z, 0))

    def set_batch_flags(self, i, add):
        off = BATCH0 + 36 * i + 10
        struct.pack_into('<H', self.data, off, struct.unpack_from('<H', self.data, off)[0] | add)
        self.n['contradictions'] += bool(add & CONTRADICT)

    def build(self, cut=None, **override):
        data = bytearray(self.data)
        for s in self.sessions:
            struct.pack_into('<BBH21I', data, s['offset'], 1, 22, s['index'], s['start_ms'], s['end_ms'],
                             s['start_us'] & M, s['start_us'] >> 32, s['end_us'] & M, s['end_us'] >> 32,
                             s['start_state'], s['end_state'], s['end_reason'], *(s[k] for k in SESSION_COUNTERS))
        h = dict(self.h, data_used=len(data), file_bytes=0x7c00 + len(data), tick_count=len(self.ticks),
                 ticks=len(self.ticks), **self.n)
        h.update(override)
        words = [0] * 256
        for i, name in enumerate(HFIELDS):
            words[i] = h.get(name, 0)
        words[40:56] = range(0xa0000000, 0xa0000010)
        for i, name in enumerate(HTAIL):
            words[56 + i] = h.get(name, 0)
        out = bytearray(struct.pack('<256I', *words)) + bytearray(768 * 40)
        for i, t in enumerate(self.ticks):
            out[0x400 + 40 * i:0x400 + 40 * (i + 1)] = t
        out += data
        return bytes(out if cut is None else out[:cut])


def emit_batches(w, ts_list, slot0=0, c0=100, first=0, revise=True, value=motion):
    """Batches for consecutive request times, counts as Nikon leaves them: floor(dt / 8000) of the slot's own
    interval, rewritten to the next interval (flag COUNT_REVISED) once the next reply differs."""
    qs = [4] + [(b - a) // 8000 for a, b in zip(ts_list, ts_list[1:])]
    for i, ts in enumerate(ts_list):
        count, flags = qs[i] & 0xff, FIRST if i < first else 0
        if revise and i + 1 < len(ts_list) and qs[i + 1] != qs[i]:
            count, flags = qs[i + 1] & 0xff, flags | REVISED
        s = [[value(ts - (3 - e) * 8000)[a] for e in range(4)] for a in range(3)]
        w.batch((slot0 + i) & 7, count, ts, c0 + i, flags, s)


def photo_log(ts, value=motion, revise=True, first=0, start_ms=12000, start_us=17_000_000, length_ms=1000):
    w = LogWriter()
    w.session(start_ms, start_us, start_ms + length_ms, start_us + length_ms * 1000, HALF | VR_NORMAL | SESSION,
              VR_NORMAL | SESSION, c_start=200, c_end=231, polls=100, accepted=98, busy=1, unstable=1)
    w.event(1, start_ms, start_us, HALF | VR_NORMAL, 200)
    emit_batches(w, ts, first=first, revise=revise, value=value)
    w.event(2, start_ms + length_ms, start_us + length_ms * 1000, VR_NORMAL | SESSION, 231)
    return w


def movie_log(rec_at_start=False, rec_on_ms=200, rec_off_ms=1200, end_ms=1700, first=3, rec=REC, version=1):
    w = LogWriter()
    w.h['version'] = version
    start_ms, start_us = 12000, 17_000_000
    w.tick(11000, 16_000_000, 10, 10, 15_990_000, MOVIE | VR_NORMAL)
    st = MOVIE | VR_NORMAL | (rec if rec_at_start else HALF)
    w.session(start_ms, start_us, start_ms + end_ms, start_us + end_ms * 1000, st | SESSION, MOVIE | VR_NORMAL | SESSION)
    w.event(1, start_ms, start_us, st, 0)
    ts = [start_us - 64_000 + 32_000 * i for i in range((end_ms + 64) // 32)]
    emit_batches(w, ts, first=first)
    if not rec_at_start:
        w.event(3, start_ms + rec_on_ms, start_us + rec_on_ms * 1000, MOVIE | rec | VR_NORMAL | SESSION, 6)
    w.event(3, start_ms + rec_off_ms, start_us + rec_off_ms * 1000, MOVIE | VR_NORMAL | SESSION, 37)
    w.event(2, start_ms + end_ms, start_us + end_ms * 1000, MOVIE | VR_NORMAL | SESSION, 53)
    return w, ts, start_us


def c_layouts(path):
    """(name, offset, bytes) per field of each struct z7_vmo_*, laid out as C does, and the asserted sizes."""
    text = re.sub(r'/\*.*?\*/', '', path.read_text(encoding='utf-8'), flags=re.S)
    sizes = {'uint8_t': 1, 'int8_t': 1, 'uint16_t': 2, 'int16_t': 2, 'uint32_t': 4, 'int32_t': 4, 'uint64_t': 8}
    consts = {'VMO_RAW_BYTES': 3 * 0xc0}
    out = {}
    for m in re.finditer(r'struct (z7_vmo_\w+)\s*\{(.*?)\};', text, re.S):
        off, fields = 0, []
        for decl in filter(None, (d.strip() for d in m.group(2).split(';'))):
            typ, rest = decl.split(None, 1)
            for name in rest.split(','):
                name = name.strip()
                n = 1
                for d in re.findall(r'\[(\w+)\]', name):
                    n *= consts[d] if d in consts else int(d, 0)
                off = -(-off // sizes[typ]) * sizes[typ]
                fields.append((name.split('[')[0], off, sizes[typ] * n))
                off += sizes[typ] * n
        out[m.group(1)] = fields
    asserted = {k: int(v, 0) for k, v in re.findall(r'sizeof\(struct (z7_vmo_\w+)\)\s*==\s*(\w+)', text)}
    return out, asserted


def run_main(fn, argv):
    buf, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        code = fn(argv)
    return code, buf.getvalue() + err.getvalue()


class LayoutTests(unittest.TestCase):
    def test_layout_matches_c_header(self):
        if not C_HEADER.exists():
            self.skipTest('vr_motion_log.h not in this checkout')
        layouts, asserted = c_layouts(C_HEADER)
        for name, layout in vd.LAYOUTS.items():
            self.assertEqual(layout.offsets(), layouts[name], name)
            self.assertEqual(layout.size, asserted[name], name)
        self.assertEqual(vd.HEADER.size + vd.TICKS * vd.TICK.size, vd.DATA_OFFSET)

    def test_writer_matches_decoder(self):
        self.assertEqual(len(LogWriter().build()), 0x7c00)
        names = [n for n, _, _ in vd.HEADER.offsets()]
        self.assertEqual((names[:40], tuple(names[41:46])), (HFIELDS, HTAIL))
        self.assertEqual(vd.HEADER.offsets()[41][1], 0xe0)


class DecodeTests(unittest.TestCase):
    def test_round_trip(self):
        w = photo_log([16_936_000 + 32_000 * i for i in range(32)], first=3)
        for i in range(3):
            w.tick(3000 + 1000 * i, 8_000_000 + 1_000_000 * i, 50 + 31 * i, 50 + 31 * i, 7_990_000 + 1_000_000 * i,
                   VR_NORMAL)
        raw = bytearray(576)
        raw[0], raw[8] = 8, 0x21
        struct.pack_into('<10h', raw, 0x0c, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20)
        w.snap(13000, 18_000_000, 231, 231, j=3, raw=bytes(raw))
        r = vd.decode(w.build())
        self.assertEqual(r['problems'], [])
        h = r['header']
        self.assertEqual((h['file_name'], h['flags_names']), ('Z7VRMOT.DAT', ['native', 'named']))
        self.assertEqual(h['addresses']['ts'], '0xa0000000')
        s = r['sessions'][0]
        self.assertEqual((s['duration_s'], s['n_batches'], s['batches_per_s'], s['c_per_s']), (1.0, 32, 32.0, 31.0))
        self.assertEqual((s['n_first'], s['accepted_ratio'], s['end_reason_name']), (3, 0.98, 'idle'))
        times = [x['time_us'] for x in r['samples']]
        self.assertEqual(len(times), 128)
        self.assertEqual(times[0], 16_936_000 - 24_000)
        self.assertEqual({b - a for a, b in zip(times, times[1:])}, {8000})
        x = r['samples'][40]
        self.assertEqual((x['a0'], x['a1'], x['a2']), motion(x['time_us']))
        self.assertTrue(r['samples'][0]['flags'] & vd.F_BEFORE and r['samples'][0]['flags'] & FIRST)
        row = vd.snap_rows(r)[0]
        self.assertEqual((row['mode'], row['flag'], row['t'], row['t_24'], row['mean32'], row['w16'], row['j']),
                         (8, 0x21, 11, 14, 17, 20, 3))
        rate = r['rates']['heartbeat']['by_state']['photo idle, VR Normal']
        self.assertEqual((rate['pairs'], rate['replies_per_s']), (2, 31.0))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'Z7VRMOT.DAT'
            path.write_bytes(w.build())
            code, text = run_main(vd.main, [str(path), '--out', str(Path(d) / 'out')])
            self.assertEqual(code, 0, text)
            self.assertIn('Format checks: OK', text)
            j = json.loads((Path(d) / 'out' / 'summary.json').read_text(encoding='utf-8'))
            self.assertTrue(j['valid'])
            self.assertEqual((j['samples']['rows'], j['batches']['flags']['FIRST'], j['sessions'][0]['n_batches']),
                             (128, 3, 32))
            counts = {}
            for name in ('ticks', 'events', 'batches', 'samples', 'snaps'):
                with open(Path(d) / 'out' / (name + '.csv'), newline='', encoding='utf-8') as f:
                    counts[name] = len(list(csv.DictReader(f)))
            self.assertEqual(counts, dict(ticks=3, events=2, batches=32, samples=128, snaps=9))
            with open(Path(d) / 'out' / 'samples.csv', newline='', encoding='utf-8') as f:
                first = next(csv.DictReader(f))
            self.assertAlmostEqual(float(first['x_nm']), int(first['axis0']) * 54.4, places=3)
            self.assertIn('FIRST', first['flag_names'])

    def test_record_walk_and_truncation(self):
        w = photo_log([17_032_000 + 32_000 * i for i in range(3)])
        data = w.build()
        self.assertEqual(vd.decode(data)['problems'], [])
        cut = vd.decode(data[:-10])
        self.assertTrue(any('truncated' in p for p in cut['problems']), cut['problems'])
        self.assertEqual((len(cut['batches']), len(cut['sessions'])), (3, 1))
        bad = bytearray(data)
        bad[0x7c00 + BATCH0 + 1] = 8
        r = vd.decode(bytes(bad))
        self.assertTrue(any('says 8 words' in p for p in r['problems']), r['problems'])
        self.assertEqual(r['records']['total'], 2)
        bad[0x7c00 + BATCH0:0x7c00 + BATCH0 + 2] = bytes((9, 9))
        self.assertTrue(any('unknown record type 9' in p for p in vd.decode(bytes(bad))['problems']))
        short = w.build(data_used=len(w.data) - 4, file_bytes=0x7c00 + len(w.data) - 4)
        self.assertTrue(any('past data_used' in p for p in vd.decode(short)['problems']))
        self.assertTrue(any('file_bytes' in p for p in vd.decode(w.build(file_bytes=99))['problems']))
        self.assertIn('header batches 5 but the records give 3', vd.decode(w.build(batches=5))['problems'])
        w.tick(3000, 8_000_000, 1, 1, 1, VR_NORMAL)
        w.tick(4000, 9_000_000, 2, 2, 2, VR_NORMAL)
        r = vd.decode(w.build(cut=0x400 + 40 + 5))
        self.assertTrue(any('only 1 of 2 heartbeat ticks' in p for p in r['problems']), r['problems'])
        for broken in (data[:100], b'XXXX' + data[4:], data[:4] + struct.pack('<I', 9) + data[8:]):
            with self.assertRaises(vd.VrmotError):
                vd.decode(broken)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'cut.DAT'
            p.write_bytes(data[:-10])
            self.assertEqual(run_main(vd.main, [str(p), '--out', str(Path(d) / 'o')])[0], 2)
            p.write_bytes(b'XXXX' + data[4:])
            code, text = run_main(vd.main, [str(p), '--out', str(Path(d) / 'o2')])
            self.assertEqual(code, 1)
            self.assertIn('not a Z7VRMOT file', text)

    def test_time_unwrap_across_32bit_wrap(self):
        start_us, start_ms = (2 << 32) - 50_000, 11000
        w = LogWriter(boot_ms=1000, boot_us=start_us - 10_000_000)
        w.tick(start_ms - 500, start_us - 500_000, 1, 1, start_us - 510_000, VR_NORMAL)
        w.tick(start_ms + 2000, start_us + 2_000_000, 70, 70, start_us + 1_990_000, VR_NORMAL)
        w.session(start_ms, start_us, start_ms + 1000, start_us + 1_000_000, HALF | VR_NORMAL | SESSION,
                  VR_NORMAL | SESSION)
        w.event(1, start_ms, start_us, HALF | VR_NORMAL, 0)
        ts = [start_us - 40_000 + 32_000 * i for i in range(10)]
        emit_batches(w, ts, first=2)
        w.event(3, start_ms + 400, start_us + 400_000, VR_NORMAL | SESSION, 12)
        w.event(2, start_ms + 1000, start_us + 1_000_000, VR_NORMAL | SESSION, 31)
        r = vd.decode(w.build())
        self.assertEqual(r['problems'], [])
        self.assertEqual([b['time_us'] for b in r['batches']], ts)
        self.assertEqual([e['time_us'] for e in r['events']], [start_us, start_us + 400_000, start_us + 1_000_000])
        self.assertEqual([t['time_us'] for t in r['ticks']], [start_us - 500_000, start_us + 2_000_000])
        times = [x['time_us'] for x in r['samples']]
        self.assertEqual(times, list(range(ts[0] - 24_000, ts[-1] + 1, 8000)))
        self.assertGreater(times[-1], 2 << 32)

    def test_overlap_dedupe_by_request_time(self):
        ts = [17_032_000]
        for ms in (32, 24, 16, 40, 8, 32):
            ts.append(ts[-1] + ms * 1000)
        r = vd.decode(photo_log(ts).build())
        self.assertEqual(r['problems'], [])
        self.assertEqual([b['n_new'] for b in r['batches']], [4, 4, 3, 2, 4, 1, 4])
        times = [x['time_us'] for x in r['samples']]
        self.assertEqual(times, sorted({t - k * 8000 for t in ts for k in range(4)}))
        self.assertEqual(r['overlap'], dict(pairs_checked=3, samples_compared=6, mismatched_samples=0,
                                            mismatched_batches=0))
        self.assertEqual(r['count_check'], dict(pairs=6, own_count_is_q=1, previous_count_is_q=6, neither=0))
        shifts = r['overlap_shift_by_q']
        self.assertEqual((shifts['q=1'], shifts['q=2'], shifts['q=3']), ({'shift=1': 1}, {'shift=2': 1}, {'shift=3': 1}))
        self.assertEqual(sum(b['flags'] & REVISED > 0 for b in r['batches']), 5)
        # The stored counts, revised to the next interval, would misplace samples; unrevised ones agree.
        self.assertNotEqual([x['time_us'] for x in vd.decode(photo_log(ts).build(), dedupe='count')['samples']], times)
        plain = photo_log(ts, revise=False).build()
        self.assertEqual(vd.decode(plain, dedupe='count')['samples'], vd.decode(plain)['samples'])
        # A repeated sample that differs is counted, its batch flagged.
        w = photo_log(ts)
        struct.pack_into('<h', w.data, BATCH0 + 36 * 2 + 12, 999)
        r = vd.decode(w.build())
        self.assertEqual((r['overlap']['mismatched_samples'], r['overlap']['mismatched_batches']), (1, 1))
        self.assertEqual(r['batches'][2]['overlap'], 'mismatch')
        self.assertTrue(all(x['flags'] & vd.F_MISMATCH for x in r['samples'] if x['record'] == r['batches'][2]['record']))
        r = vd.decode(photo_log(ts).build(), latency_us=3000)
        self.assertEqual([x['time_us'] for x in r['samples']], [t + 3000 for t in times])

    def test_invalid_samples(self):
        ts = [17_032_000 + 32_000 * i for i in range(8)]

        def value(t):
            v = motion(t)
            return (v[0], -32768, v[2]) if t == ts[5] else v
        r = vd.decode(photo_log(ts, value=value).build())
        self.assertEqual(r['problems'], [])
        self.assertEqual((r['batch_flags']['INVALID'], r['header']['invalid']), (1, 1))
        bad = [x for x in r['samples'] if x['flags'] & vd.F_INVALID]
        self.assertEqual([(x['time_us'], x['a1']) for x in bad], [(ts[5], -32768)])
        with tempfile.TemporaryDirectory() as d:
            vd.write_outputs(r, d)
            with open(Path(d) / 'samples.csv', newline='', encoding='utf-8') as f:
                row = [x for x in csv.DictReader(f) if x['time_us'] == str(ts[5])][0]
        self.assertEqual((row['y_nm'], row['y_px'], row['x_nm'] != ''), ('', '', True))
        self.assertIn('SAMPLE_INVALID', row['flag_names'])
        lines, info = gf.convert(r, 25, session=0)
        self.assertEqual(info['dropped']['invalid'], 1)
        self.assertNotIn(-32768 * 60.4, [i['shiftYNm'] for m in lines for i in m['frame'].get('ibis', [])])

    def test_overrun_gap_and_events(self):
        w = LogWriter()
        w.session(12000, 17_000_000, 13000, 18_000_000, HALF | VR_NORMAL | SESSION, VR_NORMAL | SESSION, max_dc=9)
        w.event(1, 12000, 17_000_000, HALF | VR_NORMAL, 100)
        for i in range(4):
            t = 17_032_000 + 32_000 * i
            w.batch(i, 4, t, 101 + i, 0, [[motion(t - (3 - e) * 8000)[a] for e in range(4)] for a in range(3)])
        w.event(4, 12300, 17_300_000, 9, 113)
        t = 17_032_000 + 32_000 * 6
        w.batch(6, 4, t, 113, OVERRUN, [[motion(t - (3 - e) * 8000)[a] for e in range(4)] for a in range(3)])
        w.event(2, 13000, 18_000_000, VR_NORMAL | SESSION, 131)
        r = vd.decode(w.build())
        self.assertEqual((r['problems'], r['notes']), ([], []))
        b = r['batches'][4]
        self.assertEqual((b['consecutive'], b['n_new'], b['dt_us']), (False, 4, 96_000))
        self.assertTrue(all(x['flags'] & vd.F_GAP and x['flags'] & OVERRUN for x in r['samples'][-4:]))
        self.assertFalse(any(x['flags'] & vd.F_GAP for x in r['samples'][4:16]))
        self.assertEqual((r['batch_flags']['OVERRUN'], r['header']['overruns'], r['sessions'][0]['overruns']), (1, 1, 1))
        with tempfile.TemporaryDirectory() as d:
            vd.write_outputs(r, d)
            with open(Path(d) / 'events.csv', newline='', encoding='utf-8') as f:
                ev = list(csv.DictReader(f))
        self.assertEqual([(e['kind_name'], e['state_names']) for e in ev][1], ('overrun', 'C delta 9'))


class HeartbeatTests(unittest.TestCase):
    def test_reply_rate_per_state(self):
        w = LogWriter(boot_ms=0, boot_us=1_000_000)
        c = 0
        plan = [(VR_NORMAL, 31)] * 5 + [(VR_OFF, 0)] * 4 + [(MOVIE | VR_NORMAL, 30)] * 4
        for i, (st, dc) in enumerate(plan):
            c += dc if i else 0
            ms = 1000 * (i + 1) + (2500 if i >= 11 else 0)        # a 2.5 s session between ticks 10 and 11
            w.tick(ms, 1_000_000 + ms * 1000, c, c, ms * 1000, st, x=-32768 if i == 6 else 0)
        start_ms = 11_500
        start_us = 1_000_000 + start_ms * 1000
        w.session(start_ms, start_us, start_ms + 2500, start_us + 2_500_000, MOVIE | HALF | VR_NORMAL | SESSION,
                  MOVIE | VR_NORMAL | SESSION)
        w.event(1, start_ms, start_us, MOVIE | HALF | VR_NORMAL, 1000)
        w.event(3, start_ms + 500, start_us + 500_000, MOVIE | HALF | REC | VR_NORMAL | SESSION, 1015)
        w.event(2, start_ms + 2500, start_us + 2_500_000, MOVIE | VR_NORMAL | SESSION, 1077)
        r = vd.decode(w.build())
        self.assertEqual(r['problems'], [])
        hb = r['rates']['heartbeat']
        self.assertEqual(hb['skipped_pairs'], dict(state_change=2, session_between=1, time_not_increasing=0))
        by = hb['by_state']
        self.assertEqual((by['photo idle, VR Normal']['pairs'], by['photo idle, VR Normal']['replies_per_s']), (4, 31.0))
        self.assertEqual((by['photo idle, VR Off']['pairs'], by['photo idle, VR Off']['replies_per_s'],
                          by['photo idle, VR Off']['invalid_ticks']), (3, 0.0, 1))
        self.assertEqual((by['movie idle, VR Normal']['pairs'], by['movie idle, VR Normal']['replies_per_s']), (2, 30.0))
        se = r['rates']['session']['by_state']
        self.assertEqual(se['movie half press, VR Normal']['replies_per_s'], 30.0)
        self.assertEqual(se['movie recording, VR Normal']['replies_per_s'], 31.0)
        self.assertEqual([(c['clip'], c['duration_s'], c['zero_source']) for c in r['clips']], [(1, 2.0, 'state event')])


class ConverterTests(unittest.TestCase):
    def frames(self, lines):
        return [m['frame'] for m in lines]

    def earliest(self, lines):
        return min(i['sampleTimestampUs'] for f in self.frames(lines) for i in f.get('ibis', []))

    def test_shape_time_zero_and_values(self):
        w, ts, start_us = movie_log()
        r = vd.decode(w.build())
        self.assertEqual(r['problems'], [])
        zero = start_us + 200_000
        self.assertEqual((r['clips'][0]['start_us'], r['clips'][0]['duration_s']), (zero, 1.0))
        lines, info = gf.convert(r, 25, clip=1, source='Z7VRMOT.DAT')
        self.assertEqual((len(lines), info['frames'], info['samples'], info['frames_without_samples']), (25, 25, 125, 0))
        head = lines[0]
        self.assertEqual((head['magicString'], head['protocolVersion']), ('GyroflowProtobuf', 1))
        cam, clip = head['header']['camera'], head['header']['clip']
        self.assertEqual((cam['cameraBrand'], cam['pixelPitchXNm'], cam['pixelPitchYNm']), ('Nikon', 4350, 4350))
        self.assertTrue(json.loads(cam['additionalData'])['z7_vrmot']['uncalibrated'])
        self.assertEqual((clip['frameWidth'], clip['frameHeight'], clip['recordFrameRate'], clip['durationUs']),
                         (3840, 2160, 25, 1_000_000.0))
        self.assertTrue(all('header' not in m for m in lines[1:]))
        frames = self.frames(lines)
        self.assertEqual([f['frameNumber'] for f in frames], list(range(1, 26)))
        self.assertEqual(frames[0]['ibis'][0], dict(sampleTimestampUs=0.0, shiftXNm=round(motion(zero)[0] * 54.4, 3),
                                                    shiftYNm=round(motion(zero)[1] * 60.4, 3)))
        self.assertEqual([i['sampleTimestampUs'] for i in frames[0]['ibis']], [0.0, 8000.0, 16000.0, 24000.0, 32000.0])
        for f in frames:
            for i in f['ibis']:
                self.assertTrue(0 <= i['sampleTimestampUs'] - f['startTimestampUs'] < 40_000)
                self.assertNotIn('rollAngleDegrees', i)
                self.assertEqual(i['shiftXNm'], round(motion(zero + int(i['sampleTimestampUs']))[0] * 54.4, 3))
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / 'Z7VRMOT.DAT'
            src.write_bytes(w.build())
            out = Path(d) / 'clip.jsonl'
            code, text = run_main(gf.main, [str(src), '--clip', '1', '--fps', '25', '--out', str(out)])
            self.assertEqual(code, 0, text)
            self.assertIn('UNCALIBRATED', text)
            raw = out.read_text(encoding='utf-8').splitlines()
            self.assertEqual(len(raw), 25)
            self.assertEqual([json.loads(x) for x in raw], json.loads(json.dumps(lines)))
            self.assertIsNone(re.search(r'":"-?[0-9]', raw[3]), 'numbers must not be quoted')
            self.assertEqual(run_main(gf.main, [str(src), '--clip', '5', '--fps', '25', '--out', str(out)])[0], 1)

    def test_frame_rule_matches_reader_at_29_97(self):
        r = vd.decode(movie_log()[0].build())
        lines, info = gf.convert(r, 29.97, clip=1)
        interval = 1e6 / gf.f32(29.97)
        self.assertEqual(info['frames'], 29)
        for f in self.frames(lines):
            self.assertEqual(f['startTimestampUs'], (f['frameNumber'] - 1) * interval)
            for i in f.get('ibis', []):
                self.assertTrue(0 <= i['sampleTimestampUs'] - f['startTimestampUs'] < interval)
        self.assertEqual(info['samples'], sum(1 for k in range(125) if k * 8000 < 29 * interval))

    def test_signs_roll_offset(self):
        r = vd.decode(movie_log()[0].build())
        base = self.frames(gf.convert(r, 25, clip=1)[0])[0]['ibis'][1]
        flip = self.frames(gf.convert(r, 25, clip=1, sign_x=-1, sign_y=-1, roll_deg_per_count=0.01)[0])[0]['ibis'][1]
        self.assertEqual((flip['shiftXNm'], flip['shiftYNm']), (-base['shiftXNm'], -base['shiftYNm']))
        zero = r['clips'][0]['start_us']
        self.assertEqual(flip['rollAngleDegrees'], round(motion(zero + 8000)[2] * 0.01, 3))
        late = self.frames(gf.convert(r, 25, clip=1, offset_ms=8)[0])[0]['ibis'][0]
        self.assertEqual((late['sampleTimestampUs'], late['shiftXNm']), (0.0, base['shiftXNm']))

    def test_session_start_zero_and_first_poll(self):
        w, ts, start_us = movie_log(rec_at_start=True)
        r = vd.decode(w.build())
        c = r['clips'][0]
        self.assertEqual((c['start_us'], c['zero_uncertainty_ms'], c['last_tick_before_recording']), (start_us, 1000.0, False))
        self.assertTrue(c['zero_source'].startswith('session start'))
        lines, info = gf.convert(r, 25, clip=1, offset_ms=-100)
        self.assertTrue(any('up to 1000 ms' in x for x in info['warnings']))
        self.assertEqual((self.earliest(lines), info['dropped']['first_poll']), (108_000.0, 12))
        lines, info = gf.convert(r, 25, clip=1, offset_ms=-100, include_first=True)
        self.assertEqual((self.earliest(lines), info['dropped']['first_poll']), (12_000.0, 0))

    def test_contradict_excluded_and_session_without_recording(self):
        w = movie_log()[0]
        w.set_batch_flags(10, CONTRADICT)
        r = vd.decode(w.build())
        self.assertEqual((r['problems'], r['batch_flags']['CONTRADICT']), ([], 1))
        self.assertEqual(gf.convert(r, 25, clip=1)[1]['dropped']['contradict'], 4)
        self.assertEqual(gf.convert(r, 25, clip=1, include_contradict=True)[1]['samples'], 125)
        r = vd.decode(photo_log([17_032_000 + 32_000 * i for i in range(31)]).build())
        lines, info = gf.convert(r, 25, session=0)
        self.assertTrue(any('no recording' in x for x in info['warnings']))
        self.assertEqual((info['zero_source'], info['frames'], self.frames(lines)[0]['ibis'][0]['sampleTimestampUs']),
                         ('session start', 25, 8000.0))
        with self.assertRaises(ValueError):
            gf.convert(r, 25, session=3)


class Version2Tests(unittest.TestCase):
    """Format version 2 (module be40e24f on): recording = phase byte, rec word logged only, stuck bits."""

    def test_phase_byte_is_recording(self):
        w, ts, start_us = movie_log(rec=PHASE, version=2)
        r = vd.decode(w.build())
        self.assertEqual(r['problems'], [])
        self.assertEqual([(c['clip'], c['duration_s'], c['zero_source']) for c in r['clips']], [(1, 1.0, 'state event')])
        self.assertEqual(r['clips'][0]['start_us'], start_us + 200_000)
        self.assertIn('movie recording, VR Normal', r['rates']['session']['by_state'])
        lines, info = gf.convert(r, 25, clip=1)
        self.assertEqual(info['frames'], 25)

    def test_rec_word_alone_is_not_recording(self):
        w = movie_log(rec=REC, version=2)[0]
        w.tick(14000, 19_000_000, 60, 60, 18_990_000, MOVIE | REC | VR_NORMAL)
        r = vd.decode(w.build())
        self.assertEqual((r['problems'], r['clips']), ([], []))
        self.assertNotIn('movie recording, VR Normal', r['rates']['session']['by_state'])
        rw = r['rec_word']
        self.assertEqual((rw['ticks'], rw['ticks_without_phase'], rw['events'], rw['events_without_phase']), (1, 1, 1, 1))
        self.assertTrue(any('recorder word was set without the phase byte' in n for n in r['notes']))
        self.assertEqual(vd.decode(movie_log(rec=REC)[0].build())['rec_word'], None)    # version 1: not reported

    def test_stuck_bits(self):
        w = movie_log(rec=PHASE, version=2)[0]
        r = vd.decode(w.build(stuck=SLOT, stuck_ms=2000 + 75_500))
        self.assertEqual(r['problems'], [])
        self.assertEqual((r['header']['stuck'], r['header']['stuck_ms']), (SLOT, 77_500))
        self.assertTrue(any('capture slot as stuck' in n and '75.500 s' in n for n in r['notes']))
        r = vd.decode(movie_log()[0].build(stuck=SLOT))
        self.assertTrue(any('reserved but not zero' in x for x in r['problems']))

    def test_versions(self):
        for v in (1, 2):
            self.assertEqual(vd.decode(movie_log(version=v)[0].build())['header']['version'], v)
        with self.assertRaises(vd.VrmotError):
            vd.decode(movie_log()[0].build(version=3))


if __name__ == '__main__':
    unittest.main()
