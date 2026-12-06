r"""Decode the original-Z7 RAM-only VR (IBIS) motion log Z7VRMOT.DAT (MIT).

The module z7-native-modules/plugins/vr_motion_log.h copies Nikon's own
body-VR history (the stabilizer chip's measured sensor position, four samples
8 ms apart per D0 reply) from main RAM and writes one file per power-on:
A:\Z7VRMOT.DAT, or the first free of Z7VRMOT1..9.DAT (header file_index). Its
C structs are the format (little-endian, natural alignment, versions 1 and 2):

  0x0000  struct z7_vmo_header (0x400 bytes): magic "Z7VM" (0x4D56375A),
          counters, boot and save times, the RAM addresses this build reads
  0x0400  768 heartbeat ticks of 40 bytes (struct z7_vmo_tick, the first
          tick_count valid): Nikon's reply counters P/C, the newest request
          time and samples, and the camera state, per worker tick outside
          sessions. Single unguarded copies: diagnostics, never motion data.
  0x7C00  data area: data_used bytes of records, each starting with
          (type, words = record length in 32-bit words): SESSION 1 (88 B),
          EVENT 2 (24 B), BATCH 3 (36 B), SNAP 4 (604 B). Records belong to
          the SESSION record before them. The file ends at file_bytes =
          0x7C00 + data_used.

BATCH = one D0 reply as Nikon stored it. ts = low 32 bits of the microsecond
time Nikon stamped when it BUILT the request. s[axis][e]: axis 0 = -X sensor
shift, 1 = -(Y1+Y2)/2, 2 = (Y2-Y1)*637/1024 (roll, in Y counts); e = 3 is the
newest sample t, 2 = t-8 ms, 1 = t-16 ms, 0 = t-24 ms; -32768 = invalid (chip
not in its active mode). Flags: 1 FIRST (first accepted poll of a session:
may predate it, continuity not claimed), 2 INVALID, 4 OVERRUN (the poll saw
C advance by more than 7: replies were lost), 8 COUNT_REVISED (Nikon later
changed the slot's interval byte; the stored byte was updated in place),
16 CONTRADICT (the same slot and time were later seen with other samples;
the stored ones are the first seen: suspect). SNAP = Nikon's three raw reply
cache entries (single unguarded copy; j bit 7 = counters or J changed, or
busy, during the copy): diagnostics only.

Version 2 (build be40e24f on): recording is the recorder phase byte (state
bit 6) only; the recorder word (bit 5) is logged but no longer counts, and
the summary reports where it was set (rec_word). Header 0xEC = stuck: the
capture (bit 2) and capture-slot (bit 3) bits the module took as stuck (in
movie mode, raw values unchanged for 60 s), 0xF0 = stuck_ms, when. In version 1 both words are reserved
and recording was bit 5 or 6 (clips from bit 5).

Sample time = ts unwrapped to 64 bits (from the session's start time and the
batch order) + --latency-us - (3 - e) * 8000. The latency from request build
to sample t is unknown (a few ms); default 0.

Overlap: replies come about every 32 ms, so consecutive batches can repeat
samples. Nikon's interval byte is floor((request time - previous request
time) / 8000), and Nikon writes it into BOTH the new slot and the previous
one, so once revised a stored count describes the interval to the NEXT
reply. The default --dedupe ts derives the same number from the request
times of consecutive batches (q); the newest min(q, 4) samples are new, the
older ones must repeat the previous batch, which is checked by value
(mismatches counted). --dedupe count uses each batch's stored count instead.
batches.csv also gives, per pair, the shift at which the samples repeat
exactly (overlap_shift) and whether the stored counts agree with q.

Scale (inferred, uncalibrated): X 54.4 nm per count (80 counts per 4.35 um
pixel), Y 60.4 nm per count (72 per pixel). The roll angle scale and the
signs against Gyroflow's convention are unknown.

Output in --out DIR (default ./<file stem>-decoded): summary.json, ticks.csv,
events.csv, batches.csv, samples.csv (one row per new sample), snaps.csv
(per raw cache entry and axis group). Exit 0, 2 when problems were found
(outputs still written), 1 when the file cannot be decoded. Gyroflow sidecar:
tools/z7_vrmot_to_gyroflow.py.
"""
import argparse
import csv
import json
import struct
import sys
from bisect import bisect_right
from pathlib import Path

MAGIC, VERSIONS = 0x4d56375a, (1, 2)
HEADER_BYTES, TICK_OFFSET, TICK_BYTES, TICKS = 0x400, 0x400, 40, 768
DATA_OFFSET, DATA_SIZE = 0x7c00, 229376
SAMPLE_US, INVALID, MASK32 = 8000, -32768, 0xffffffff
X_NM, Y_NM = 54.4, 60.4                  # per count; inferred, uncalibrated
X_COUNTS_PER_PX, Y_COUNTS_PER_PX, PIXEL_NM = 80, 72, 4350

R_SESSION, R_EVENT, R_BATCH, R_SNAP = 1, 2, 3, 4
E_START, E_END, E_STATE, E_OVERRUN = 1, 2, 3, 4
B_FIRST, B_INVALID, B_OVERRUN, B_COUNT_REVISED, B_CONTRADICT = 1, 2, 4, 8, 16
S_HALF, S_FULL, S_CAPTURE, S_SLOT, S_MOVIE, S_REC, S_PHASE, S_SESSION = (1 << i for i in range(8))
# Decoder flags on samples (above the batch flags).
F_INVALID, F_BEFORE, F_GAP, F_MISMATCH = 0x100, 0x200, 0x400, 0x800

HEADER_FLAGS = ('native', 'off (firmware mismatch)', 'data full', 'named', 'no free name', 'ticks full',
                'saves used up')
BATCH_FLAGS = ('FIRST', 'INVALID', 'OVERRUN', 'COUNT_REVISED', 'CONTRADICT')
SAMPLE_FLAGS = {F_INVALID: 'SAMPLE_INVALID', F_BEFORE: 'BEFORE_SESSION', F_GAP: 'GAP_BEFORE',
                F_MISMATCH: 'OVERLAP_MISMATCH'}
EVENT_KINDS = {E_START: 'start', E_END: 'end', E_STATE: 'state', E_OVERRUN: 'overrun'}
END_REASONS = {0: 'open', 1: 'idle', 2: 'still limit 30 s', 3: 'gate', 4: 'buffer full'}
STATE_BITS = ('half', 'full', 'capture', 'capture slot', 'movie', 'rec', 'rec phase', 'session')
GATE_BITS = ('pixel shift', 'vr test', 'merge', 'trap')
VR_MODES = {0: 'Off', 1: 'Normal', 2: 'Sport'}
ADDRESS_NAMES = ('ts', 'axis0', 'axis1', 'axis2', 'counts', 'J', 'P', 'C', 'W', 'raw cache', 'half', 'full',
                 'capture', 'capture slot', 'rec', 'rec phase')


class VrmotError(ValueError):
    """The file cannot be decoded at all (too short, wrong magic or version)."""


class Layout:
    """A C struct as (name, struct format) fields, packed little-endian with no padding."""

    def __init__(self, fields):
        self.spec = tuple(fields)
        self.names = [(n, 1 if f[-1] == 's' else int(f[:-1] or 1)) for n, f in self.spec]
        self.st = struct.Struct('<' + ''.join(f for _, f in self.spec))
        self.size = self.st.size

    def unpack(self, buf, off=0):
        vals, out, i = self.st.unpack_from(buf, off), {}, 0
        for name, n in self.names:
            out[name] = vals[i] if n == 1 else list(vals[i:i + n])
            i += n
        return out

    def offsets(self):
        """(name, offset, bytes) per field, as C lays them out."""
        res, off = [], 0
        for name, f in self.spec:
            size = struct.calcsize('<' + f)
            res.append((name, off, size))
            off += size
        return res


HEADER = Layout((
    ('magic', 'I'), ('version', 'I'), ('header_bytes', 'I'), ('data_offset', 'I'),
    ('file_bytes', 'I'), ('data_used', 'I'), ('data_size', 'I'), ('records', 'I'),
    ('flags', 'I'), ('boot_ms', 'I'), ('boot_us_lo', 'I'), ('boot_us_hi', 'I'),
    ('now_ms', 'I'), ('ticks', 'I'), ('sessions', 'I'), ('batches', 'I'),
    ('polls', 'I'), ('accepted', 'I'), ('busy', 'I'), ('unstable', 'I'),
    ('overruns', 'I'), ('invalid', 'I'), ('snaps', 'I'), ('events', 'I'),
    ('saves', 'I'), ('save_errors', 'I'), ('last_save_ms', 'I'), ('file_index', 'I'),
    ('tick_count', 'I'), ('tick_bytes', 'I'), ('tick_offset', 'I'), ('max_poll_gap_ms', 'I'),
    ('gated_sessions', 'I'), ('yields', 'I'), ('marker_ms', 'I'), ('last_session_ms', 'I'),
    ('c_first', 'I'), ('c_last', 'I'), ('now_us_lo', 'I'), ('now_us_hi', 'I'),
    ('addresses', '16I'),
    ('contradictions', 'I'), ('count_revisions', 'I'), ('early_ticks', 'I'), ('stuck', 'I'),
    ('stuck_ms', 'I'), ('reserved', '195I')))
TICK = Layout((('ms', 'I'), ('us', 'I'), ('p', 'I'), ('c', 'I'), ('ts', 'I'), ('state', 'I'), ('lens', 'I'),
               ('focal', 'H'), ('vr', 'B'), ('j', 'B'), ('x', 'h'), ('y', 'h'), ('z', 'h'), ('pad', 'h')))
BATCH = Layout((('type', 'B'), ('words', 'B'), ('slot', 'B'), ('count', 'B'), ('ts', 'I'), ('c', 'H'),
                ('flags', 'H'), ('s', '12h')))
EVENT = Layout((('type', 'B'), ('words', 'B'), ('kind', 'H'), ('ms', 'I'), ('us', 'I'), ('state', 'I'),
                ('c', 'I'), ('j', 'B'), ('w', 'B'), ('p_minus_c', 'B'), ('aux', 'B')))
SESSION = Layout((('type', 'B'), ('words', 'B'), ('index', 'H'), ('start_ms', 'I'), ('end_ms', 'I'),
                  ('start_us_lo', 'I'), ('start_us_hi', 'I'), ('end_us_lo', 'I'), ('end_us_hi', 'I'),
                  ('start_state', 'I'), ('end_state', 'I'), ('end_reason', 'I'), ('polls', 'I'),
                  ('accepted', 'I'), ('busy', 'I'), ('unstable', 'I'), ('batches', 'I'), ('overruns', 'I'),
                  ('invalid', 'I'), ('c_start', 'I'), ('c_end', 'I'), ('max_dc', 'I'), ('max_poll_gap_ms', 'I'),
                  ('snaps', 'I')))
SNAP = Layout((('type', 'B'), ('words', 'B'), ('index', 'H'), ('ms', 'I'), ('us', 'I'), ('p', 'I'), ('c', 'I'),
               ('w', 'I'), ('j', 'I'), ('raw', '576s')))
LAYOUTS = {'z7_vmo_header': HEADER, 'z7_vmo_tick': TICK, 'z7_vmo_batch': BATCH, 'z7_vmo_event': EVENT,
           'z7_vmo_session': SESSION, 'z7_vmo_snap': SNAP}
RECORDS = {R_SESSION: ('session', SESSION), R_EVENT: ('event', EVENT), R_BATCH: ('batch', BATCH),
           R_SNAP: ('snap', SNAP)}
SNAP_ENTRY, SNAP_PAYLOAD, SNAP_GROUPS = 0xc0, 0x90, (0x08, 0x20, 0x38)


def unwrap32(lo, ref):
    """The 64-bit value with low word lo nearest to ref."""
    d = (lo - ref) & MASK32
    return ref + (d - (1 << 32) if d >= 1 << 31 else d)


def bit_names(value, names):
    return [n for i, n in enumerate(names) if value >> i & 1]


def state_names(st):
    out = bit_names(st & 0xff, STATE_BITS)
    vr = st >> 8 & 0xff
    out.append('VR ' + VR_MODES.get(vr, str(vr)))
    return out + ['gate ' + n for n in bit_names(st >> 16 & 0xf, GATE_BITS)]


def rec_mask(version):
    """State bits that mean recording: rec word or phase in version 1, the phase byte from version 2."""
    return S_REC | S_PHASE if version == 1 else S_PHASE


def category(st, rec=S_REC | S_PHASE):
    """Camera state class used for the reply-rate tables."""
    if st & rec:
        act = 'recording'
    elif st & (S_CAPTURE | S_SLOT):
        act = 'capture'
    elif st & S_FULL:
        act = 'full press'
    elif st & S_HALF:
        act = 'half press'
    else:
        act = 'idle'
    vr = st >> 8 & 0xff
    text = '%s %s, VR %s' % ('movie' if st & S_MOVIE else 'photo', act, VR_MODES.get(vr, str(vr)))
    return text + (', gated' if st >> 16 else '')


def sample_flag_names(f):
    return bit_names(f & 0xff, BATCH_FLAGS) + [n for b, n in SAMPLE_FLAGS.items() if f & b]


def _walk(data, data_used, problems):
    """Records of the data area; stops at the first inconsistency, described in problems."""
    recs, off = [], 0
    avail = max(0, min(data_used, len(data) - DATA_OFFSET))
    while off < data_used:
        where = 'at data offset 0x%x (file 0x%x, record %d)' % (off, DATA_OFFSET + off, len(recs))
        if off + 4 > data_used:
            problems.append('record walk does not end at data_used: %d stray bytes %s' % (data_used - off, where))
            break
        if off + 4 > avail:
            problems.append('file truncated inside the data area (%d of data_used %d bytes present): walk stops %s'
                            % (avail, data_used, where))
            break
        typ, words = data[DATA_OFFSET + off], data[DATA_OFFSET + off + 1]
        if typ not in RECORDS:
            problems.append('unknown record type %d %s: walk stopped' % (typ, where))
            break
        name, layout = RECORDS[typ]
        if words * 4 != layout.size:
            problems.append('%s record %s says %d words, the C struct has %d: walk stopped'
                            % (name, where, words, layout.size // 4))
            break
        if off + layout.size > data_used:
            problems.append('%s record %s runs %d bytes past data_used %d: walk does not end at data_used'
                            % (name, where, off + layout.size - data_used, data_used))
            break
        if off + layout.size > avail:
            problems.append('file truncated: %s record %s is cut off (%d of data_used %d bytes present)'
                            % (name, where, avail, data_used))
            break
        rec = layout.unpack(data, DATA_OFFSET + off)
        rec.update(rec_kind=name, record=len(recs), offset=off)
        recs.append(rec)
        off += layout.size
    return recs, off


def _rates_add(table, cat, **kw):
    row = table.setdefault(cat, dict(pairs=0, seconds=0.0, replies=0))
    for k, v in kw.items():
        row[k] = row.get(k, 0) + v
    return row


def _rates_finish(table):
    for row in table.values():
        row['seconds'] = round(row['seconds'], 3)
        row['replies_per_s'] = round(row['replies'] / row['seconds'], 2) if row['seconds'] > 0 else None
    return dict(sorted(table.items()))


def decode(data, latency_us=0, dedupe='ts'):
    """Decode a Z7VRMOT image. Raises VrmotError only when nothing can be decoded."""
    data = bytes(data)
    if dedupe not in ('ts', 'count'):
        raise ValueError('dedupe must be ts or count')
    if len(data) < HEADER_BYTES:
        raise VrmotError('the file has %d bytes, less than the 0x400-byte header' % len(data))
    h = HEADER.unpack(data)
    if h['magic'] != MAGIC:
        raise VrmotError('magic 0x%08x is not 0x%08x ("Z7VM"): not a Z7VRMOT file' % (h['magic'], MAGIC))
    if h['version'] not in VERSIONS:
        raise VrmotError('version %d: this decoder reads versions %s' % (h['version'], ', '.join(map(str, VERSIONS))))
    rec_bits = rec_mask(h['version'])
    problems, notes = [], []
    for name, want in (('header_bytes', HEADER_BYTES), ('tick_offset', TICK_OFFSET), ('tick_bytes', TICK_BYTES),
                       ('data_offset', DATA_OFFSET), ('data_size', DATA_SIZE)):
        if h[name] != want:
            problems.append('header %s is 0x%x, the C layout has 0x%x (decoded with 0x%x)' % (name, h[name], want, want))
    data_used = h['data_used']
    if data_used > DATA_SIZE or data_used % 4:
        problems.append('header data_used %d is not a multiple of 4 within the %d-byte data area' % (data_used, DATA_SIZE))
        data_used = min(data_used, DATA_SIZE) & ~3
    if h['file_bytes'] != DATA_OFFSET + h['data_used']:
        problems.append('header file_bytes %d is not 0x7C00 + data_used = %d' % (h['file_bytes'], DATA_OFFSET + h['data_used']))
    need = DATA_OFFSET + data_used
    if len(data) < need:
        problems.append('file truncated: %d bytes, the header describes %d (0x7C00 + data_used %d)' % (len(data), need, data_used))
    elif len(data) > need:
        notes.append('%d bytes after file_bytes (ignored)' % (len(data) - need))
    native = bool(h['flags'] & 1)
    boot_us = h['boot_us_hi'] << 32 | h['boot_us_lo']
    now_us = h['now_us_hi'] << 32 | h['now_us_lo']

    # Heartbeat ticks.
    n_ticks = h['tick_count']
    if n_ticks > TICKS:
        problems.append('header tick_count %d exceeds the %d tick slots' % (n_ticks, TICKS))
        n_ticks = TICKS
    room = max(0, (len(data) - TICK_OFFSET) // TICK_BYTES)
    if n_ticks > room:
        problems.append('file truncated: only %d of %d heartbeat ticks present' % (room, n_ticks))
        n_ticks = room
    ticks = []
    for i in range(n_ticks):
        t = TICK.unpack(data, TICK_OFFSET + i * TICK_BYTES)
        t['index'] = i
        t['time_us'] = unwrap32(t['us'], boot_us + ((t['ms'] - h['boot_ms']) & MASK32) * 1000) if boot_us else None
        ticks.append(t)
    if ticks and not native:
        notes.append('heartbeat ticks in a file without the native flag')

    # Records, grouped into sessions.
    recs, walk_end = _walk(data, data_used, problems)
    sessions, orphans = [], 0
    for rec in recs:
        if rec['rec_kind'] == 'session':
            start_us = rec['start_us_hi'] << 32 | rec['start_us_lo']
            end_us = rec['end_us_hi'] << 32 | rec['end_us_lo']
            is_open = rec['end_reason'] == 0 and rec['end_ms'] == 0
            s = {k: v for k, v in rec.items() if k not in ('type', 'words', 'rec_kind', 'offset', 'start_us_lo',
                                                         'start_us_hi', 'end_us_lo', 'end_us_hi')}
            s.update(start_us=start_us, end_us=None if is_open else end_us, open=is_open,
                     t_boot_s=round(((rec['start_ms'] - h['boot_ms']) & MASK32) / 1000, 3),
                     duration_s=None if is_open else round((end_us - start_us) / 1e6, 6),
                     start_state_names=state_names(rec['start_state']), end_state_names=state_names(rec['end_state']),
                     end_reason_name=END_REASONS.get(rec['end_reason'], str(rec['end_reason'])),
                     event_recs=[], batch_recs=[], snap_recs=[])
            sessions.append(s)
        elif not sessions:
            orphans += 1
        else:
            sessions[-1][rec['rec_kind'] + '_recs'].append(rec)
    if orphans:
        problems.append('%d records before the first session record' % orphans)
    for i, s in enumerate(sessions):
        if s['index'] != i:
            problems.append('session record %d has index %d' % (i, s['index']))
        if s['open']:
            problems.append('session %d was never closed (end time 0)' % s['index'])

    # Events (times from the session start, the millisecond clock picking the 32-bit epoch).
    for s in sessions:
        for e in s['event_recs']:
            e['session'] = s['index']
            e['kind_name'] = EVENT_KINDS.get(e['kind'], str(e['kind']))
            e['time_us'] = unwrap32(e['us'], s['start_us'] + ((e['ms'] - s['start_ms']) & MASK32) * 1000)
            e['t_session_s'] = round((e['time_us'] - s['start_us']) / 1e6, 6)
            if e['kind'] not in EVENT_KINDS:
                problems.append('event record %d has unknown kind %d' % (e['record'], e['kind']))
        for n in s['snap_recs']:
            n['session'] = s['index']
            n['time_us'] = unwrap32(n['us'], s['start_us'] + ((n['ms'] - s['start_ms']) & MASK32) * 1000)

    # Batches: times, overlap with the previous batch, new samples.
    samples, shift_by_q = [], {}
    count_check = dict(pairs=0, own_count_is_q=0, previous_count_is_q=0, neither=0)
    overlap = dict(pairs_checked=0, samples_compared=0, mismatched_samples=0, mismatched_batches=0)
    order_errors = after_end = stale = 0
    for s in sessions:
        prev = None
        for b in s['batch_recs']:
            b['session'] = s['index']
            b['s3'] = [b['s'][0:4], b['s'][4:8], b['s'][8:12]]
            ref = s['start_us'] if prev is None else max(s['start_us'], prev['time_us'])
            t = b['time_us'] = unwrap32(b['ts'], ref)
            dt = q = shift = None
            consecutive, n_new, mism, gap = False, 4, 0, True
            if prev is not None:
                dt = t - prev['time_us']
                if dt <= 0:
                    order_errors += 1
                else:
                    q = dt // SAMPLE_US
                    consecutive = b['slot'] == (prev['slot'] + 1) & 7 and not (b['flags'] & B_OVERRUN and b['c'] != prev['c'])
                    gap = not consecutive
                    n_new = min(4, b['count'] if dedupe == 'count' and consecutive else q)
                    if n_new < 4:
                        overlap['pairs_checked'] += 1
                        overlap['samples_compared'] += 4 - n_new
                        for e in range(4 - n_new):
                            mism += any(b['s3'][a][e] != prev['s3'][a][e + n_new] for a in range(3))
                        overlap['mismatched_samples'] += mism
                        overlap['mismatched_batches'] += mism > 0
                    matches = [k for k in range(4) if all(b['s3'][a][e] == prev['s3'][a][e + k]
                                                          for a in range(3) for e in range(4 - k))]
                    shift = matches[0] if len(matches) == 1 else (-1 if not matches else -2)
                    if consecutive:
                        key = 'q=%d' % q if q < 5 else 'q>=5'
                        hist = shift_by_q.setdefault(key, {})
                        name = {-1: 'none', -2: 'ambiguous'}.get(shift, 'shift=%d' % shift)
                        hist[name] = hist.get(name, 0) + 1
                        own, nxt = b['count'] == q & 0xff, prev['count'] == q & 0xff
                        count_check['pairs'] += 1
                        count_check['own_count_is_q'] += own
                        count_check['previous_count_is_q'] += nxt
                        count_check['neither'] += not (own or nxt)
            if s['end_us'] is not None and t > s['end_us'] + 100000:
                after_end += 1
            if t < s['start_us'] - 1000000:
                stale += 1
            b.update(t_session_s=round((t - s['start_us']) / 1e6, 6), dt_us=dt, q=q, consecutive=consecutive,
                     n_new=n_new, mismatched_samples=mism, overlap_shift=shift,
                     overlap='' if prev is None or dt is None or dt <= 0 or n_new >= 4 else ('mismatch' if mism else 'ok'))
            base = b['flags'] | (F_GAP if gap else 0) | (F_MISMATCH if mism else 0)
            for e in range(4 - n_new, 4):
                tt = t + latency_us - (3 - e) * SAMPLE_US
                vals = [b['s3'][a][e] for a in range(3)]
                f = base | (F_INVALID if INVALID in vals else 0) | (F_BEFORE if tt < s['start_us'] else 0)
                samples.append(dict(time_us=tt, t_session_s=round((tt - s['start_us']) / 1e6, 6), session=s['index'],
                                    record=b['record'], slot=b['slot'], element=e, a0=vals[0], a1=vals[1], a2=vals[2],
                                    flags=f))
            prev = b
    if order_errors:
        problems.append('%d batches are not later than the batch before them in their session' % order_errors)
    if after_end:
        problems.append('%d batches are more than 0.1 s after their session end' % after_end)
    if stale:
        notes.append('%d batches are more than 1 s older than their session start (first-poll history)' % stale)

    # Counts against the header and session counters.
    by_kind = {k: [r for r in recs if r['rec_kind'] == k] for k in ('session', 'event', 'batch', 'snap')}
    batches = by_kind['batch']
    flag_count = {n: sum(1 for b in batches if b['flags'] & 1 << i) for i, n in enumerate(BATCH_FLAGS)}
    walk_ok = walk_end == h['data_used']
    if walk_ok:
        for name, have in (('records', len(recs)), ('sessions', len(by_kind['session'])), ('events', len(by_kind['event'])),
                           ('batches', len(batches)), ('snaps', len(by_kind['snap'])), ('invalid', flag_count['INVALID']),
                           ('contradictions', flag_count['CONTRADICT'])):
            if h[name] != have:
                problems.append('header %s %d but the records give %d' % (name, h[name], have))
        overrun_events = sum(1 for e in by_kind['event'] if e['kind'] == E_OVERRUN)
        if overrun_events != h['overruns']:
            notes.append('header overruns %d, overrun events %d (an event is lost when the buffer is full)'
                         % (h['overruns'], overrun_events))
        if flag_count['COUNT_REVISED'] > h['count_revisions']:
            problems.append('%d batches flagged COUNT_REVISED but header count_revisions %d'
                            % (flag_count['COUNT_REVISED'], h['count_revisions']))
        for s in sessions:
            for name, have in (('batches', len(s['batch_recs'])), ('snaps', len(s['snap_recs'])),
                               ('invalid', sum(1 for b in s['batch_recs'] if b['flags'] & B_INVALID))):
                if s[name] != have:
                    problems.append('session %d counter %s %d but its records give %d' % (s['index'], name, s[name], have))
    else:
        notes.append('header and session counters not compared: the record walk did not reach data_used')

    clips = _clips(sessions, ticks, S_REC if h['version'] == 1 else S_PHASE)
    rates = dict(heartbeat=_heartbeat_rates(ticks, sessions, rec_bits), session=_session_rates(sessions, rec_bits))
    rec_word = None
    if h['version'] >= 2:
        evs = [e for e in by_kind['event'] if e['kind'] != E_OVERRUN]
        rec_word = dict(ticks=sum(1 for t in ticks if t['state'] & S_REC),
                        ticks_without_phase=sum(1 for t in ticks if t['state'] & S_REC and not t['state'] & S_PHASE),
                        events=sum(1 for e in evs if e['state'] & S_REC),
                        events_without_phase=sum(1 for e in evs if e['state'] & S_REC and not e['state'] & S_PHASE),
                        note='the recorder word 0xA18E2A5C is logged only (state bit 5); recording is the phase byte')
        if rec_word['ticks_without_phase'] or rec_word['events_without_phase']:
            notes.append('the recorder word was set without the phase byte in %d ticks and %d events'
                         % (rec_word['ticks_without_phase'], rec_word['events_without_phase']))
        if h['stuck']:
            notes.append('the module took %s as stuck (movie mode, unchanged 60 s), last at %.3f s after boot'
                         % ('|'.join(bit_names(h['stuck'] & 0xff, STATE_BITS)),
                            ((h['stuck_ms'] - h['boot_ms']) & MASK32) / 1000))
    elif h['stuck'] or h['stuck_ms']:
        problems.append('version 1 header words 0xEC/0xF0 are reserved but not zero')

    hd = {k: v for k, v in h.items() if k not in ('reserved', 'addresses')}
    hd.update(magic='0x%08x' % h['magic'], flags_names=bit_names(h['flags'], HEADER_FLAGS), boot_us=boot_us,
              now_us=now_us, now_s_since_boot=round(((h['now_ms'] - h['boot_ms']) & MASK32) / 1000, 3),
              reserved_nonzero=sum(1 for v in h['reserved'] if v),
              file_name='Z7VRMOT.DAT' if h['file_index'] == 0 else 'Z7VRMOT%d.DAT' % h['file_index'],
              addresses={n: '0x%08x' % a for n, a in zip(ADDRESS_NAMES, h['addresses'])})
    for s in sessions:
        dur = s['duration_s']
        s.update(n_batches=len(s['batch_recs']), n_events=len(s['event_recs']), n_snaps=len(s['snap_recs']),
                 n_first=sum(1 for b in s['batch_recs'] if b['flags'] & B_FIRST),
                 n_overrun_batches=sum(1 for b in s['batch_recs'] if b['flags'] & B_OVERRUN),
                 n_count_revised=sum(1 for b in s['batch_recs'] if b['flags'] & B_COUNT_REVISED),
                 n_contradict=sum(1 for b in s['batch_recs'] if b['flags'] & B_CONTRADICT),
                 n_samples=sum(1 for x in samples if x['session'] == s['index']),
                 c_delta=(s['c_end'] - s['c_start']) & MASK32 if not s['open'] else None,
                 accepted_ratio=round(s['accepted'] / s['polls'], 4) if s['polls'] else None,
                 clips=[c['clip'] for c in clips if c['session'] == s['index']])
        s['batches_per_s'] = round(s['n_batches'] / dur, 2) if dur else None
        s['c_per_s'] = round(s['c_delta'] / dur, 2) if dur and s['c_delta'] is not None else None
    return dict(header=hd, problems=problems, notes=notes, latency_us=latency_us, dedupe=dedupe, rec_mask=rec_bits,
                rec_word=rec_word,
                records=dict(total=len(recs), walk_end=walk_end, data_used=h['data_used'],
                             **{k: len(v) for k, v in by_kind.items()}),
                batch_flags=flag_count, overlap=overlap, overlap_shift_by_q=dict(sorted(shift_by_q.items())),
                count_check=count_check, ticks=ticks, sessions=sessions, samples=samples, clips=clips, rates=rates,
                events=by_kind['event'], batches=batches, snaps=by_kind['snap'])


def _clips(sessions, ticks, rec_bit=S_REC):
    """Movie recordings: the recording bit (5 in version 1, 6 from version 2) rising in a STATE event, or set
    at the session start."""
    clips = []
    for s in sessions:
        on = None
        if s['start_state'] & rec_bit:
            on = dict(start_us=s['start_us'], zero_source='session start (recording already on)')
            before = [t for t in ticks if t['time_us'] is not None and t['time_us'] < s['start_us']]
            if before:
                last = before[-1]
                on['last_tick_before_us'] = last['time_us']
                on['last_tick_before_recording'] = bool(last['state'] & rec_bit)
                on['zero_uncertainty_ms'] = round((s['start_us'] - last['time_us']) / 1000, 3)
        for e in s['event_recs']:
            if e['kind'] not in (E_STATE, E_END):
                continue
            rec = bool(e['state'] & rec_bit)
            if on is None and rec and e['kind'] == E_STATE:
                on = dict(start_us=e['time_us'], zero_source='state event')
            elif on is not None and (not rec or e['kind'] == E_END):
                on.update(end_us=e['time_us'], end_source='end event' if e['kind'] == E_END else 'state event',
                          recording_continued=rec)
                clips.append(dict(session=s['index'], **on))
                on = None
        if on is not None:
            last = max([s['start_us']] + [b['time_us'] for b in s['batch_recs']])
            on.update(end_us=s['end_us'] if s['end_us'] is not None else last, end_source='session end',
                      recording_continued=True)
            clips.append(dict(session=s['index'], **on))
    for k, c in enumerate(clips, 1):
        c['clip'] = k
        c['duration_s'] = round((c['end_us'] - c['start_us']) / 1e6, 6)
    return clips


def _heartbeat_rates(ticks, sessions, rec=S_REC | S_PHASE):
    """Reply rate per camera state from consecutive heartbeat ticks in the same state, no session between."""
    table, skipped = {}, dict(state_change=0, session_between=0, time_not_increasing=0)
    for t in ticks:
        _rates_add(table, category(t['state'], rec), ticks=1, invalid_ticks=int(INVALID in (t['x'], t['y'], t['z'])))
    for p, t in zip(ticks, ticks[1:]):
        dt_ms = (t['ms'] - p['ms']) & MASK32
        if not 0 < dt_ms < 1 << 31:
            skipped['time_not_increasing'] += 1
        elif any(((s['start_ms'] - p['ms']) & MASK32) < dt_ms for s in sessions):
            skipped['session_between'] += 1
        elif p['state'] != t['state']:
            skipped['state_change'] += 1
        else:
            dc = (t['c'] - p['c']) & MASK32
            _rates_add(table, category(p['state'], rec), pairs=1, seconds=dt_ms / 1000, replies=dc, active_pairs=int(dc > 0),
                       request_pairs=int(t['ts'] != p['ts']))
    return dict(by_state=_rates_finish(table), skipped_pairs=skipped)


def _session_rates(sessions, rec=S_REC | S_PHASE):
    """Reply rate (C) and batches per camera state between a session's events."""
    table = {}
    for s in sessions:
        evs = [e for e in s['event_recs'] if e['kind'] in EVENT_KINDS]
        marks, cur = [], None
        for a, b in zip(evs, evs[1:]):
            if a['kind'] != E_OVERRUN:
                cur = a['state']
                marks.append((a['time_us'], category(cur, rec)))
            if cur is None:
                continue
            dt = b['time_us'] - a['time_us']
            if dt > 0:
                _rates_add(table, category(cur, rec), pairs=1, seconds=dt / 1e6, replies=(b['c'] - a['c']) & MASK32)
        times = [m[0] for m in marks]
        for b in s['batch_recs']:
            if b['flags'] & B_FIRST or not marks:
                continue
            i = bisect_right(times, b['time_us']) - 1
            cat = marks[max(i, 0)][1]
            _rates_add(table, cat, batches=1, invalid_batches=int(bool(b['flags'] & B_INVALID)))
    return dict(by_state=_rates_finish(table))


def snap_rows(r):
    rows = []
    for n in r['snaps']:
        raw = n['raw']
        for entry in range(3):
            e = raw[entry * SNAP_ENTRY:(entry + 1) * SNAP_ENTRY]
            pay = e[:SNAP_PAYLOAD]
            s2, s4 = struct.unpack_from('<hh', pay, 2)
            for axis, g in enumerate(SNAP_GROUPS):
                v = struct.unpack_from('<10h', pay, g + 4)
                rows.append(dict(record=n['record'], session=n.get('session'), ms=n['ms'], us=n['us'],
                                 time_us=n.get('time_us'), p=n['p'], c=n['c'], w=n['w'], j=n['j'] & 0x7f,
                                 changed=int(bool(n['j'] & 0x80)), c_mod3=n['c'] % 3, entry=entry, mode=pay[0],
                                 s2=s2, s4=s4, axis=axis, flag=pay[g], t=v[0], t_8=v[1], t_16=v[2], t_24=v[3],
                                 mean8=v[4], mean16=v[5], mean32=v[6], w12=v[7], w14=v[8], w16=v[9],
                                 entry_hex=e.hex() if axis == 0 else ''))
    return rows


def _write_csv(path, fields, rows):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def _nm(v, scale):
    return '' if v == INVALID else round(v * scale, 3)


def summary(r, source=''):
    """The summary.json content."""
    skip = ('event_recs', 'batch_recs', 'snap_recs')
    sessions = [{k: v for k, v in s.items() if k not in skip} for s in r['sessions']]
    n = r['samples']
    ticks = r['ticks']
    hb = dict(ticks=len(ticks))
    if ticks:
        hb.update(first_s_since_boot=round(((ticks[0]['ms'] - r['header']['boot_ms']) & MASK32) / 1000, 3),
                  last_s_since_boot=round(((ticks[-1]['ms'] - r['header']['boot_ms']) & MASK32) / 1000, 3),
                  c_first=ticks[0]['c'], c_last=ticks[-1]['c'],
                  ticks_with_invalid_sample=sum(1 for t in ticks if INVALID in (t['x'], t['y'], t['z'])),
                  note='single unguarded copies: diagnostics only, never motion data')
    return dict(
        file=source, valid=not r['problems'], problems=r['problems'], notes=r['notes'], header=r['header'],
        records=r['records'], batches=dict(total=len(r['batches']), flags=r['batch_flags']),
        polls={k: r['header'][k] for k in ('polls', 'accepted', 'busy', 'unstable', 'max_poll_gap_ms', 'yields')},
        samples=dict(rows=len(n), dedupe=r['dedupe'], latency_us=r['latency_us'],
                     invalid=sum(1 for x in n if x['flags'] & F_INVALID),
                     before_session=sum(1 for x in n if x['flags'] & F_BEFORE),
                     first_poll=sum(1 for x in n if x['flags'] & B_FIRST),
                     contradict=sum(1 for x in n if x['flags'] & B_CONTRADICT),
                     overlap=r['overlap'], overlap_shift_by_q=r['overlap_shift_by_q'], count_check=r['count_check']),
        sessions=sessions, clips=r['clips'], reply_rate_by_state=r['rates'], heartbeat=hb, rec_word=r.get('rec_word'),
        scale=dict(x_nm_per_count=X_NM, y_nm_per_count=Y_NM, x_counts_per_px=X_COUNTS_PER_PX,
                   y_counts_per_px=Y_COUNTS_PER_PX, pixel_nm=PIXEL_NM,
                   status='inferred, uncalibrated; roll raw = (Y2-Y1)*637/1024 in Y counts, angle scale unknown; '
                          'signs against Gyroflow unconfirmed'))


def write_outputs(r, out, source=''):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'summary.json').write_text(json.dumps(summary(r, source), indent=1) + '\n', encoding='utf-8')
    boot = r['header']['boot_ms']
    rows, prev = [], None
    for t in r['ticks']:
        rows.append(dict(t, t_boot_s=round(((t['ms'] - boot) & MASK32) / 1000, 3),
                         dc='' if prev is None else (t['c'] - prev['c']) & MASK32, p_minus_c=(t['p'] - t['c']) & MASK32,
                         ts_age_us=((t['us'] - t['ts'] + (1 << 31)) & MASK32) - (1 << 31), state='0x%x' % t['state'],
                         state_names='|'.join(state_names(t['state'])),
                         category=category(t['state'], r.get('rec_mask', S_REC | S_PHASE)),
                         lens='0x%08x' % t['lens'], j=t['j'] & 0x7f, w=t['j'] >> 7,
                         invalid=int(INVALID in (t['x'], t['y'], t['z']))))
        prev = t
    _write_csv(out / 'ticks.csv', ('index', 'ms', 't_boot_s', 'us', 'time_us', 'p', 'c', 'dc', 'p_minus_c', 'ts',
                                   'ts_age_us', 'state', 'state_names', 'category', 'lens', 'focal', 'vr', 'j', 'w',
                                   'x', 'y', 'z', 'invalid'), rows)
    rows = [dict(e, state='0x%x' % e['state'], state_names=('C delta %d' % e['state'] if e['kind'] == E_OVERRUN
                                                             else '|'.join(state_names(e['state']))))
            for e in r['events']]
    _write_csv(out / 'events.csv', ('record', 'session', 'kind', 'kind_name', 'ms', 'us', 'time_us', 't_session_s',
                                    'state', 'state_names', 'c', 'j', 'w', 'p_minus_c', 'aux'), rows)
    cols = ['a%d_%d' % (a, e) for a in range(3) for e in range(4)]
    rows = [dict(b, flags='0x%x' % b['flags'], flag_names='|'.join(bit_names(b['flags'], BATCH_FLAGS)),
                 consecutive=int(b['consecutive']), **dict(zip(cols, b['s']))) for b in r['batches']]
    _write_csv(out / 'batches.csv', ['record', 'session', 'slot', 'count', 'ts', 'time_us', 't_session_s', 'dt_us', 'q',
                                     'c', 'flags', 'flag_names', 'consecutive', 'n_new', 'overlap',
                                     'mismatched_samples', 'overlap_shift'] + cols, rows)
    rows = [dict(x, axis0=x['a0'], axis1=x['a1'], axis2=x['a2'], x_nm=_nm(x['a0'], X_NM), y_nm=_nm(x['a1'], Y_NM),
                 x_px='' if x['a0'] == INVALID else round(x['a0'] / X_COUNTS_PER_PX, 4),
                 y_px='' if x['a1'] == INVALID else round(x['a1'] / Y_COUNTS_PER_PX, 4),
                 roll_raw='' if x['a2'] == INVALID else x['a2'], flags='0x%x' % x['flags'],
                 flag_names='|'.join(sample_flag_names(x['flags']))) for x in r['samples']]
    _write_csv(out / 'samples.csv', ('time_us', 't_session_s', 'session', 'record', 'slot', 'element', 'axis0', 'axis1',
                                     'axis2', 'x_nm', 'y_nm', 'x_px', 'y_px', 'roll_raw', 'flags', 'flag_names'), rows)
    _write_csv(out / 'snaps.csv', ('record', 'session', 'ms', 'us', 'time_us', 'p', 'c', 'w', 'j', 'changed', 'c_mod3',
                                   'entry', 'mode', 's2', 's4', 'axis', 'flag', 't', 't_8', 't_16', 't_24', 'mean8',
                                   'mean16', 'mean32', 'w12', 'w14', 'w16', 'entry_hex'), snap_rows(r))
    return out


def summary_text(r, source=''):
    h = r['header']
    lines = ['%s (%s): version %d, flags %s; %d sessions, %d batches, %d heartbeat ticks; saves %d (errors %d)'
             % (source or 'log', h['file_name'], h['version'], '|'.join(h['flags_names']) or 'none', len(r['sessions']),
                len(r['batches']), len(r['ticks']), h['saves'], h['save_errors'])]
    if r['problems']:
        lines.append('PROBLEMS (%d):' % len(r['problems']))
        lines += ['  - ' + p for p in r['problems']]
    else:
        lines.append('Format checks: OK (record walk ends at data_used %d)' % h['data_used'])
    lines += ['  note: ' + n for n in r['notes']]
    lines.append('Polls %d: accepted %d, busy %d, unstable %d; max poll gap %d ms; early active ticks %d, gated sessions %d'
                 % (h['polls'], h['accepted'], h['busy'], h['unstable'], h['max_poll_gap_ms'], h['early_ticks'],
                    h['gated_sessions']))
    f = r['batch_flags']
    lines.append('Batches %d: first-poll %d, invalid %d, overrun %d, count revised %d, contradict %d'
                 % (len(r['batches']), f['FIRST'], f['INVALID'], f['OVERRUN'], f['COUNT_REVISED'], f['CONTRADICT']))
    o = r['overlap']
    lines.append('Samples %d new (dedupe %s, latency %d us); overlap pairs %d, repeated samples %d, mismatched %d'
                 % (len(r['samples']), r['dedupe'], r['latency_us'], o['pairs_checked'], o['samples_compared'],
                    o['mismatched_samples']))
    if r['sessions']:
        lines.append('Sessions (start s since boot, length, end, batches, batches/s, C/s, invalid, overrun, contradict):')
        for s in r['sessions']:
            lines.append('  #%d  %8.3f s  %7s  %-16s %5d  %6s  %6s  %d  %d  %d  start: %s'
                         % (s['index'], s['t_boot_s'], '%.2f s' % s['duration_s'] if s['duration_s'] is not None else 'open',
                            s['end_reason_name'], s['n_batches'], s['batches_per_s'], s['c_per_s'], s['invalid'],
                            s['n_overrun_batches'], s['n_contradict'],
                            category(s['start_state'], r.get('rec_mask', S_REC | S_PHASE))))
    for c in r['clips']:
        extra = ''
        if 'zero_uncertainty_ms' in c:
            extra = '; recording began up to %.0f ms earlier' % c['zero_uncertainty_ms']
        lines.append('Clip %d: session %d, %.2f s, time zero from %s%s%s'
                     % (c['clip'], c['session'], c['duration_s'], c['zero_source'], extra,
                        ' (recording continued after the log)' if c['recording_continued'] else ''))
    for src in ('heartbeat', 'session'):
        for cat, row in r['rates'][src]['by_state'].items():
            if row.get('seconds'):
                lines.append('Reply rate (%s) %-32s %7s C/s over %.1f s' % (src, cat, row['replies_per_s'], row['seconds']))
    lines.append('Scale UNCALIBRATED: x %.1f nm/count, y %.1f nm/count (inferred); roll angle scale and signs unknown'
                 % (X_NM, Y_NM))
    return '\n'.join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('input', type=Path)
    p.add_argument('--out', type=Path, help='output directory (default ./<file stem>-decoded)')
    p.add_argument('--latency-us', type=int, default=0, help='request build to newest sample t, microseconds (default 0)')
    p.add_argument('--dedupe', choices=('ts', 'count'), default='ts',
                   help='new samples per batch from the request times (default) or the stored count')
    a = p.parse_args(argv)
    try:
        r = decode(a.input.read_bytes(), a.latency_us, a.dedupe)
    except (OSError, VrmotError) as e:
        print('%s: %s' % (a.input, e), file=sys.stderr)
        return 1
    out = write_outputs(r, a.out or Path.cwd() / (a.input.stem + '-decoded'), a.input.name)
    print(summary_text(r, a.input.name))
    print('Wrote %s' % out)
    return 2 if r['problems'] else 0


if __name__ == '__main__':
    sys.exit(main())
