r"""Decode the original-Z7 RAW video probe log Z7RVP.DAT (MIT).

The probe module z7-native-modules/plugins/raw_probe.h (C 3.80) writes
A:\Z7RVP.DAT, or the first free of Z7RVP1..9.DAT (header file_index). Its C
structs are the format (little-endian; u32 words unless noted):

  0x000  struct z7_rvp_header (0x400 bytes): magic "Z7RV" (0x5652375A),
         version 1 (step 1) or 2 (step 2, the RAW recorder: RAW counters and
         the CPSR at 0xB0..0xCF, reserved before), counters, benchmark
         result, file_index.
  0x400  data area (header data_offset): data_used bytes of records. Every
         record starts with {u16 type, u16 words (record length in 32-bit
         words), u32 ms}:
           1 TABLE   w[2] table id (1 SNAP, 2 SAMPLE), w[3] count, w[4..] addresses
           2 SNAP    w[2] reason, w[3] us (low 32 bits), w[4] clip, w[5..] values in SNAP table order
           3 SAMPLE  w[2] us, w[3] clip, w[4..] values in SAMPLE table order
           4 INDEX   struct z7_rvp_index (28 B): the PREVIEW bank index (+0x74) changed
           5 BYTES   struct z7_rvp_bytes (92 B): 64 bytes of the completed bank
           6 BENCH   struct z7_rvp_bench (92 B), then one u32 per PLANNED call
                     (calls_done of them filled): per-call write microseconds
           7 EVENT   struct z7_rvp_event (28 B)
           8 CROP    26 words, w[2..22] as z7_rvp_grab fills them (w[22] span_us since
                     82cf0af, 0 before; w[23..25] zero)
           9 FRAME   struct z7_rvp_frame (36 B, version 2): one frame written to the clip's
                     A:\Z7RF<log digit><n>.RAW (record ordinal at 4096 + ordinal*3,641,344)
  INDEX, BYTES and FRAME records carry no clip number: they belong to the clip whose
  REC_START event comes before them (until its REC_END). Version 2 events:
  15 RAW_OPEN (clip, file number, RVP_RO_* result, detail), 16 RAW_CLOSE
  (RVP_RC_* reason, frames, close result, fd), 17 CPU (CPSR at the first
  worker tick), 18 RAW_SETTING (--raw-menu builds: 1 = read, A:\Z7RAW.ON
  present, value, menu status; 2 = saved, value, result, toggles). There
  RAW_OPEN result 13 OFF means the Movie shooting menu row was OFF (d: menu
  status, 0 = row published) when the clip started. The SAMPLE table adds Nikon's movie chunk queue (16 words at
  0xA1F71190) and its two chunks-in-flight words (0xA1F71D88, video and audio).
  The per-clip RAW report counts frames, missing frames (from the frame
  times), TORN/LATE/SKIP/ENDED flags (such frames are untrusted), write times
  and MB/s, and lists the BYTES samples taken from the very bank a FRAME then
  wrote: z7_raw_rec_to_dng.py --log compares them with the RAW file. A SAMPLE whose values
  are all 0xFFFFFFFF was cut by the end of recording (no MMIO read) and is
  left out of the clip summaries. EVENT 14 PSTOP (after REC_START) holds
  Nikon's stop-pending word 0xA261D6F0 at clip start: the module reads
  frame registers only while that word is 0 (upstream's rule).

Benchmark phases (z7_rvp_phase_def): 0 warm 2 MiB x 8; 1-5 sweep 128K, 256K,
512K, 1M, 2M (32 MiB each); 6 sustain 2 MiB x 128; 7 1080p frame records
3,641,344 B x 30; 8 4K frame records 12,398,592 B x 8 (7 and 8 from the
sensor frame slots). Verdict math as .private/research/20261206-raw-video/
Z7-CARD-MAP.md section 7.6 and card/bench_decode.py: MB = 10^6 bytes, so
MB/s = bytes/us; per-call min/median/p95/p99/max; least-squares fit
t = a + s/B over the sweep phases 1-5; a FIFO simulation (3 slots for 1080p,
2 for 4K) against 29.97/59.94 (1080p) and 23.976/29.97 (4K). GO: rate >=
1.25 x need, no drops and need <= 320 MB/s (400 MB/s card rating / 1.25);
MARGINAL: rate >= need and no drops; NO-GO otherwise. When phase 7 (or 8)
is present its measured whole-frame calls are the primary source (one call
= one frame); the sustained stream (phase 6, sliced into frames as
bench_decode does) is printed beside it. --ratio R models lossless
compression: need / R, and each measured whole-frame call becomes
a + (t - a) / R with a = the fitted per-call overhead (0 without a fit).

  python decode_z7_rawprobe.py Z7RVP.DAT [--json OUT.json] [--ratio 1.6]
      [--slots-1080 3] [--slots-4k 2] [--all-snaps] [--samples]

The decoder is robust to truncated files: a short header, a data area that
ends mid-record or a corrupt record length is reported, never fatal.
"""
import argparse
import json
import math
import statistics
import struct
import sys
from collections import Counter
from pathlib import Path

M32 = 0xFFFFFFFF


class Layout:
    """A C struct of naturally aligned fields, little-endian. spec tokens name:I, name:H, name:B, name:212I,
    name:64s (bytes). No padding is inserted: every struct here is naturally aligned already."""

    def __init__(self, name, spec):
        self.name, self.fields, off = name, [], 0
        for tok in spec.split():
            fname, code = tok.split(':')
            kind, n = code[-1], int(code[:-1] or 1)
            size = 1 if kind == 's' else struct.calcsize('<' + kind)
            self.fields.append((fname, kind, n, off, size))
            off += size * n
        self.size = off
        self.fmt = '<' + ''.join('%d%s' % (n, k) for _, k, n, _, _ in self.fields)
        assert struct.calcsize(self.fmt) == self.size, name

    def offsets(self):
        """[(field, offset, count, element size)]"""
        return [(f, off, n, size) for f, _, n, off, size in self.fields]

    def unpack(self, buf, off=0):
        vals, out, i = struct.unpack_from(self.fmt, buf, off), {}, 0
        for fname, kind, n, _, _ in self.fields:
            if kind == 's' or n == 1:
                out[fname] = vals[i]
                i += 1
            else:
                out[fname] = list(vals[i:i + n])
                i += n
        return out

    def unpack_partial(self, buf, off=0):
        """The fields that lie completely inside buf[off:] (for a truncated file)."""
        out, avail = {}, len(buf) - off
        for fname, kind, n, foff, size in self.fields:
            if foff + size * n > avail:
                break
            v = struct.unpack_from('<%d%s' % (n, kind), buf, off + foff)
            out[fname] = v[0] if (kind == 's' or n == 1) else list(v)
        return out


# ---- raw_probe.h enums, mirrored by name ----------------------------------------------------------------------
ENUMS = {
    'RVP_HALF': 0xa18b89e0, 'RVP_FULL': 0xa18b89e4, 'RVP_CAPTURE': 0xa18b83c0, 'RVP_CAPTURE_SLOT': 0xa238bb28,
    'RVP_MOVIE': 0xa201d510, 'RVP_PHASE': 0xa18152dc, 'RVP_MPHASE': 0xa18152e8,
    'RVP_IRQ': 0x20068210, 'RVP_IRQ2': 0x20068230, 'RVP_GEOM': 0x20069500, 'RVP_PRIM': 0x20069800,
    'RVP_PREV': 0x20069a00,
    'RVP_MASK': 0xa1806848, 'RVP_MASK2': 0xa180684c, 'RVP_CBTAB': 0xa1806810, 'RVP_VSLOT': 0xa29f8b58,
    'RVP_CONFIG': 0xa261e594, 'RVP_PCONFIG': 0xa261e550, 'RVP_PSTOP': 0xa261d6f0, 'RVP_L1': 0xa2a04000,
    'RVP_TYPE': 0xa188d630, 'RVP_SENSOR': 0xa18fa624, 'RVP_PROGRESS': 0xa1f7128c, 'RVP_MODEB': 0xa261e83c,
    'RVP_POOLS': 0xa1f1d98c, 'RVP_POOLBASE': 0xa261e6fc, 'RVP_HEAPS': 0xa1f92d0c,
    'RVP_LAYOUT0': 0xa18d1f28, 'RVP_LAYOUT1': 0xa18d2028, 'RVP_FPS0': 0xa1f71bb4, 'RVP_FPS1': 0xa1f71d80,
    'RVP_NEF': 0xa180b700, 'RVP_NEFQ': 0xa1d885b8, 'RVP_MEDIA': 0xa18016dc, 'RVP_VOLS': 0xa29e0f80,
    'RVP_SLOT0': 0x44c00000, 'RVP_SLOT_STRIDE': 0x220d000, 'RVP_SLOTS': 4,
    'RVP_SLOT_END': 0x44c00000 + 4 * 0x220d000,
    'RVP_DATA': 229376, 'RVP_NAMES': 10, 'RVP_PIECE': 0x40000,
    'RVP_FAST_MS': 20, 'RVP_FAST_N': 48, 'RVP_SLOW_MS': 500, 'RVP_CLIP_SAMPLES': 400, 'RVP_CLIP_INDEX': 1500,
    'RVP_CLIP_BYTES': 96, 'RVP_BYTES_EVERY': 64, 'RVP_CROP_AFTER_MS': 2000, 'RVP_CROP_TRIES': 20,
    'RVP_CROP_MAX_US': 20000, 'RVP_MAX_CROPS': 4, 'RVP_MAX_SNAPS': 24, 'RVP_CROP_W': 640, 'RVP_CROP_H': 360, 'RVP_CROP_ROW': 960,
    'RVP_CROP_HEAD': 4096, 'RVP_CROP_BYTES': 349696, 'RVP_STALL_US': 2000000, 'RVP_BENCH_PHASES': 9,
    'RVP_BENCH_MAX_CALLS': 256, 'RVP_MAGIC': 0x5652375a, 'RVP_CROP_MAGIC': 0x4352375a, 'RVP_VERSION': 2,
    'RVP_CROP_VERSION': 1, 'RVP_REC_QUIET_MS': 5000,
    'RVP_REC_W': 2070, 'RVP_REC_H': 1166, 'RVP_REC_STRIDE': 3120, 'RVP_REC_BYTES': 3641344, 'RVP_REC_HEAD': 4096,
    'RVP_REC_ARM': 8, 'RVP_REC_MIN_US': 25000, 'RVP_REC_ARM_GAP_US': 20000, 'RVP_REC_AFTER_MS': 500,
    'RVP_REC_MAX_FRAMES': 450, 'RVP_REC_MAX_MS': 15000, 'RVP_REC_MAX_CLIPS': 4, 'RVP_REC_LATE_US': 90000,
    'RVP_REC_STALL_US': 100000, 'RVP_REC_SLOW_US': 22000, 'RVP_REC_WARM': 2, 'RVP_REC_LOG_RESERVE': 8192, 'RVP_REC_MAGIC': 0x4652375a,
    'RVP_REC_VERSION': 1, 'RVP_XQD_OPS': 0xa18016e8, 'RVP_XQD_WRITE_OP': 0x102725eb, 'RVP_MOVQ': 0xa1f71190,
    'RVP_MOVFLIGHT': 0xa1f71cf0 + 0x98,
}
KNOWN_VERSIONS = (1, 2)
REC_TYPES = {'RVP_R_TABLE': 1, 'RVP_R_SNAP': 2, 'RVP_R_SAMPLE': 3, 'RVP_R_INDEX': 4, 'RVP_R_BYTES': 5,
             'RVP_R_BENCH': 6, 'RVP_R_EVENT': 7, 'RVP_R_CROP': 8, 'RVP_R_FRAME': 9}
TABLE_IDS = {'RVP_T_SNAP': 1, 'RVP_T_SAMPLE': 2}
SNAP_REASONS = {'RVP_SNAP_LOAD': 1, 'RVP_SNAP_MOVIE': 2, 'RVP_SNAP_REC_START': 3, 'RVP_SNAP_REC_END': 4,
                'RVP_SNAP_BENCH': 5}
EVENT_KINDS = {'RVP_E_TRIGGER': 1, 'RVP_E_BENCH_START': 2, 'RVP_E_BENCH_END': 3, 'RVP_E_TRIGGER_DELETE': 4,
               'RVP_E_MOVIE': 5, 'RVP_E_REC_START': 6, 'RVP_E_REC_END': 7, 'RVP_E_NO_MMIO': 8,
               'RVP_E_CROP_FILE': 9, 'RVP_E_CROP_SKIP': 10, 'RVP_E_LEFTOVER': 11, 'RVP_E_GATED': 12,
               'RVP_E_CROP_WAIT': 13, 'RVP_E_PSTOP': 14, 'RVP_E_RAW_OPEN': 15, 'RVP_E_RAW_CLOSE': 16, 'RVP_E_CPU': 17,
               'RVP_E_RAW_SETTING': 18}
END_REASONS = {'RVP_END_IDLE': 1, 'RVP_END_MOVIE': 2, 'RVP_END_GATE': 3, 'RVP_END_LONG': 4}
RAW_OPEN_RESULTS = {'RVP_RO_OK': 1, 'RVP_RO_GATE': 2, 'RVP_RO_EXISTS': 3, 'RVP_RO_CREATE': 4, 'RVP_RO_HEAD': 5,
                    'RVP_RO_UNNAMED': 6, 'RVP_RO_CLIPS': 7, 'RVP_RO_GEOM': 8, 'RVP_RO_RATE': 9, 'RVP_RO_MEDIA': 10,
                    'RVP_RO_LOG': 11, 'RVP_RO_STUCK': 12, 'RVP_RO_OFF': 13}
RAW_CLOSE_REASONS = {'RVP_RC_END': 1, 'RVP_RC_GATE': 2, 'RVP_RC_CAP': 3, 'RVP_RC_GEOM': 4, 'RVP_RC_TIME': 5,
                     'RVP_RC_LOGFULL': 6, 'RVP_RC_SLOW': 7, 'RVP_RC_ERROR': 8, 'RVP_RC_WRITE': 8, 'RVP_RC_SHORT': 9,
                     'RVP_RC_STALL': 10}
FRAME_FLAGS = {'RVP_F_TORN': 1, 'RVP_F_LATE': 2, 'RVP_F_SKIP': 4, 'RVP_F_ENDED': 8}
RO_TEXT = {1: 'opened', 2: 'not opened: recording not live, a capture or a module gate (d=1: after the create, '
           'closed empty)', 3: 'not opened: the file exists', 4: 'create failed', 5: 'header write failed',
           6: 'not opened: the log has no name', 7: 'not opened: 4 RAW clips already this power-on',
           8: 'not opened: a bank is not identity-mapped for a whole record', 9: 'not armed: frame period too short '
           '(above 30 fps)', 10: 'not opened: not XQD media', 11: 'not opened: log too full',
           12: 'not opened: an earlier close failed',
           13: 'not opened: RAW movie recording is OFF in the Movie shooting menu'}
RC_TEXT = {1: 'recording ended', 2: 'a capture, a module gate or not live', 3: '450-frame cap', 4: 'frame geometry '
           'changed', 5: '15 s cap', 6: 'log nearly full', 7: 'card not keeping up (average write over 22 ms from the third write)',
           8: 'write error', 9: 'short write', 10: 'one write over 100 ms'}
BENCH_RESULTS = {'RVP_B_NONE': 0, 'RVP_B_PASS': 1, 'RVP_B_MEM': 2, 'RVP_B_CREATE': 3, 'RVP_B_WRITE': 4,
                 'RVP_B_SHORT': 5, 'RVP_B_STALL': 6, 'RVP_B_CLOSE': 7, 'RVP_B_DELETE': 8, 'RVP_B_GATE': 9,
                 'RVP_B_NO_BANK_MAP': 10}
CROP_RESULTS = {'RVP_C_KEPT': 1, 'RVP_C_MOVED': 2, 'RVP_C_CHANGED': 3, 'RVP_C_SLOW': 4}
# z7_rvp_put() results besides 0 and the native error codes (CROP_FILE event b, log save errors)
PUT_RESULTS = {'RVP_PUT_GATED': 0x52565047, 'RVP_PUT_CUT': 0x54554356}
STATE_BITS = {'RVP_S_HALF': 1 << 0, 'RVP_S_FULL': 1 << 1, 'RVP_S_CAPTURE': 1 << 2, 'RVP_S_SLOT': 1 << 3,
              'RVP_S_MOVIE': 1 << 4, 'RVP_S_PHASE': 1 << 5, 'RVP_S_REC': 1 << 6}
GATE_BITS = {'RVP_G_PIXEL': 1 << 0, 'RVP_G_VR': 1 << 1, 'RVP_G_MERGE': 1 << 2, 'RVP_G_TRAP': 1 << 3}
HEADER_FLAGS = {'RVP_NATIVE': 1 << 0, 'RVP_OFF': 1 << 1, 'RVP_FULL_DATA': 1 << 2, 'RVP_NAMED': 1 << 3,
                'RVP_NO_NAME': 1 << 4, 'RVP_SAVES_USED': 1 << 5, 'RVP_TRIGGER': 1 << 6, 'RVP_MMIO_OK': 1 << 7,
                'RVP_BENCH_DONE': 1 << 8}
ALL_ENUMS = {}
for _g in (ENUMS, REC_TYPES, TABLE_IDS, SNAP_REASONS, EVENT_KINDS, END_REASONS, BENCH_RESULTS, CROP_RESULTS,
           PUT_RESULTS, STATE_BITS, GATE_BITS, HEADER_FLAGS, RAW_OPEN_RESULTS, RAW_CLOSE_REASONS, FRAME_FLAGS):
    ALL_ENUMS.update(_g)


def _short(group, prefix):
    return {v: k[len(prefix):] for k, v in group.items()}


REC_NAME = _short(REC_TYPES, 'RVP_R_')
TABLE_NAME = _short(TABLE_IDS, 'RVP_T_')
SNAP_NAME = _short(SNAP_REASONS, 'RVP_SNAP_')
EVENT_NAME = _short(EVENT_KINDS, 'RVP_E_')
END_NAME = _short(END_REASONS, 'RVP_END_')
BENCH_NAME = _short(BENCH_RESULTS, 'RVP_B_')
CROP_NAME = _short(CROP_RESULTS, 'RVP_C_')
RO_NAME = _short(RAW_OPEN_RESULTS, 'RVP_RO_')
RC_NAME = _short(RAW_CLOSE_REASONS, 'RVP_RC_')        # 8 -> WRITE (RVP_RC_ERROR is the same value)


def flag_names(f):
    return [k[len('RVP_F_'):] for k, v in FRAME_FLAGS.items() if f & v]


CPU_MODES = {0x10: 'USR', 0x11: 'FIQ', 0x12: 'IRQ', 0x13: 'SVC', 0x16: 'MON', 0x17: 'ABT', 0x1a: 'HYP', 0x1b: 'UND',
             0x1f: 'SYS'}


def cpsr_text(v):
    m = v & 0x1f
    return '0x%08x: mode %s%s, IRQ %s, FIQ %s%s' % (
        v, CPU_MODES.get(m, '0x%02x' % m), ' (unprivileged: cpsid/cpsie do nothing)' if m == 0x10 else '',
        'masked' if v & 0x80 else 'enabled', 'masked' if v & 0x40 else 'enabled', ', Thumb' if v & 0x20 else '')
PUT_NAME = {0x52565047: 'GATED: card busy before create, nothing made', 0x54554356: 'CUT: card busy, file closed short'}
NOT_DELETED = 0xfffffffe        # bench delete_r / LEFTOVER b: card busy at that moment, file left on the card
SKIPPED = 0xffffffff            # every SAMPLE value: recording ended between the module's two checks, nothing read

A = ENUMS
SLOT0, SLOT_STRIDE, SLOTS, SLOT_END = A['RVP_SLOT0'], A['RVP_SLOT_STRIDE'], A['RVP_SLOTS'], A['RVP_SLOT_END']
SLOT_BASES = tuple(SLOT0 + k * SLOT_STRIDE for k in range(SLOTS))
GEOM, PREV, PRIM = A['RVP_GEOM'], A['RVP_PREV'], A['RVP_PRIM']
HEADER_BYTES = 0x400

# ---- C structs ---------------------------------------------------------------------------------------------
HEADER_WORDS = (
    'magic version header_bytes data_offset file_bytes data_used data_size records flags boot_ms boot_us_lo '
    'boot_us_hi now_ms now_us_lo now_us_hi ticks saves save_errors last_save_ms file_index clips samples '
    'index_events byte_samples crops crop_files crop_errors snaps bench_attempts bench_result bench_phases '
    'bench_ms movie_entries gated_clips early_ticks events l1_mmio max_poll_gap_ms index_skips valid_frames '
    'marker_ms trigger_delete bank_map_ok reserved0 raw_clips raw_frames raw_dropped raw_torn raw_late raw_errors '
    'raw_max_write_us cpsr').split()
RAW_HEADER_WORDS = HEADER_WORDS[HEADER_WORDS.index('raw_clips'):]     # 0xB0..0xCF, version 2 (reserved in version 1)
HEADER = Layout('z7_rvp_header', ' '.join(w + ':I' for w in HEADER_WORDS) + ' reserved:204I')
RESERVED_AT = 4 * len(HEADER_WORDS)                                   # 0xD0
REC = 'type:H words:H ms:I'
RECORD = Layout('z7_rvp_rec', REC)
EVENT = Layout('z7_rvp_event', REC + ' kind:I a:I b:I c:I d:I')
INDEX = Layout('z7_rvp_index', REC + ' us:I prev:B now:B primary:B flags:B address:I cursor:I status:I')
BYTES = Layout('z7_rvp_bytes', REC + ' us:I bank:I address:I offset:I row:I data:64s')
BENCH = Layout('z7_rvp_bench', REC + ' phase:I call_bytes:I calls:I calls_done:I source:I create_us:I close_us:I '
               'delete_us:I fd:I close_r:I delete_r:I result:I fail_call:I fail_ret:I fail_actual:I start_us_lo:I '
               'start_us_hi:I end_us_lo:I end_us_hi:I start_ms:I end_ms:I')
FRAME = Layout('z7_rvp_frame', REC + ' seen_us:I gap_us:I write_us:I ordinal:I actual:I bank:B cur:B after:B flags:B '
               'result:I')
RF_HEAD = Layout('z7_rvp_rf_head', 'magic:I version:I header_bytes:I record_bytes:I w:I h:I stride:I format:I '
                 'frame_bytes:I clip:I log_index:I file_number:I sensor_mode:I type_word:I us_lo:I us_hi:I ms:I '
                 'control:I period_us:I reserved0:I banks:8I')
LAYOUTS = {L.name: L for L in (HEADER, RECORD, EVENT, INDEX, BYTES, BENCH, FRAME, RF_HEAD)}
CROP_WORDS = ('result clip tries bank bank_address src_w src_h stride x0 y0 crop_w crop_h copy_us index_before '
              'index_after bank_now stride_now sensor_mode type_word progress_ms span_us').split()   # w[2..22]
CROP_RECORD_WORDS = 26          # z7_rvp_alloc(RVP_R_CROP, 8 + 4*24): w[23..25] stay zero
# span_us (w[22]): microseconds from seeing the index change to the end of the copy (0 in builds before 82cf0af);
# from 65760e4 it starts just before the index read that saw the change and ends after the post-copy check
MIN_BYTES = {1: 16, 2: 20, 3: 16, 4: INDEX.size, 5: BYTES.size, 6: BENCH.size, 7: EVENT.size, 8: 8 + 4 * 20,
             9: FRAME.size}


# ---- address tables (z7_rvp_tables), mirrored for labels and as a fallback ----------------------------------
def _pool(p):
    return A['RVP_POOLS'] + 0x68 * p


POOL_IDS = (0x10, 0x2e, 0x2f, 0x30, 0x31, 0x33, 0x34)
SNAP_SPEC = (
    ('RVP_MOVIE', A['RVP_MOVIE'], 1), ('RVP_PHASE', A['RVP_PHASE'], 1), ('RVP_MPHASE', A['RVP_MPHASE'], 1),
    ('RVP_MODEB', A['RVP_MODEB'], 1), ('RVP_SENSOR', A['RVP_SENSOR'], 1), ('RVP_TYPE', A['RVP_TYPE'], 1),
    ('RVP_PROGRESS', A['RVP_PROGRESS'], 1), ('RVP_PSTOP', A['RVP_PSTOP'], 1), ('RVP_VSLOT', A['RVP_VSLOT'], 2),
    ('RVP_CBTAB', A['RVP_CBTAB'], 16), ('RVP_LAYOUT0', A['RVP_LAYOUT0'], 12), ('RVP_LAYOUT1', A['RVP_LAYOUT1'], 44),
    ('RVP_POOLBASE[0x10]', A['RVP_POOLBASE'] + 4 * 0x10, 1), ('RVP_POOLBASE[0x2e]', A['RVP_POOLBASE'] + 4 * 0x2e, 7),
) + tuple(('RVP_POOL(0x%02x)' % p, _pool(p), 12) for p in POOL_IDS) + (
    ('RVP_HEAPS', A['RVP_HEAPS'], 10), ('RVP_L1[0x200]', A['RVP_L1'] + 4 * 0x200, 1),
    ('RVP_L1[0x%03x]' % (SLOT0 >> 20), A['RVP_L1'] + 4 * (SLOT0 >> 20), 9),
    ('RVP_CONFIG', A['RVP_CONFIG'], 17), ('RVP_PCONFIG', A['RVP_PCONFIG'], 17), ('RVP_FPS0', A['RVP_FPS0'], 5),
    ('RVP_FPS1', A['RVP_FPS1'], 33), ('RVP_MEDIA', A['RVP_MEDIA'], 3), ('RVP_NEF', A['RVP_NEF'], 2),
    ('RVP_NEFQ', A['RVP_NEFQ'], 1), ('RVP_VOLS', A['RVP_VOLS'], 68))
SAMPLE_SPEC_V1 = (
    ('RVP_PROGRESS', A['RVP_PROGRESS'], 1), ('RVP_TYPE', A['RVP_TYPE'], 1), ('RVP_PHASE', A['RVP_PHASE'], 1),
    ('RVP_MPHASE', A['RVP_MPHASE'], 1), ('RVP_PSTOP', A['RVP_PSTOP'], 1), ('RVP_SENSOR', A['RVP_SENSOR'], 1),
    ('RVP_MASK', A['RVP_MASK'], 2), ('RVP_NEF', A['RVP_NEF'], 2), ('RVP_NEFQ', A['RVP_NEFQ'], 1),
    ('RVP_IRQ', A['RVP_IRQ'], 1), ('RVP_IRQ2', A['RVP_IRQ2'], 1), ('RVP_GEOM+0x14', GEOM + 0x14, 3),
    ('RVP_GEOM+0x2c', GEOM + 0x2c, 1),
    ('RVP_PREV+0x08', PREV + 0x08, 1), ('RVP_PREV+0x3c', PREV + 0x3c, 1), ('RVP_PREV+0x50', PREV + 0x50, 12),
    ('RVP_PRIM+0x08', PRIM + 0x08, 1), ('RVP_PRIM+0x3c', PRIM + 0x3c, 1), ('RVP_PRIM+0x50', PRIM + 0x50, 12))
MOVQ, MOVFLIGHT = A['RVP_MOVQ'], A['RVP_MOVFLIGHT']
SAMPLE_SPEC = SAMPLE_SPEC_V1 + (('RVP_MOVQ', MOVQ, 16), ('RVP_MOVFLIGHT', MOVFLIGHT, 2))   # version 2


def expand(spec, cap):
    """z7_rvp_span: consecutive words, stopping at the list capacity."""
    out = []
    for _, a, n in spec:
        for i in range(n):
            if len(out) < cap:
                out.append(a + 4 * i)
    return out


SNAP_ADDRS = expand(SNAP_SPEC, 384)       # 340 words
SAMPLE_ADDRS = expand(SAMPLE_SPEC, 64)    # 63 words (version 2)
SAMPLE_ADDRS_V1 = expand(SAMPLE_SPEC_V1, 64)    # 45 words (version 1 logs)
MIRRORS = {1: {1: SNAP_ADDRS, 2: SAMPLE_ADDRS_V1}, 2: {1: SNAP_ADDRS, 2: SAMPLE_ADDRS}}
MIRROR = MIRRORS[2]


def mirror(r):
    """The decoder's table mirror for this log's version (version 2 when unknown)."""
    return MIRRORS.get(r.get('header', {}).get('version'), MIRROR)

# Benchmark phases (z7_rvp_phase_def): call bytes, calls, source (0 heap buffer, 1 frame slots).
PHASE_DEF = ((0x200000, 8, 0), (0x20000, 256, 0), (0x40000, 128, 0), (0x80000, 64, 0), (0x100000, 32, 0),
             (0x200000, 16, 0), (0x200000, 128, 0), (3641344, 30, 1), (12398592, 8, 1))
PHASE_NAMES = ('warm', 'sweep128k', 'sweep256k', 'sweep512k', 'sweep1m', 'sweep2m', 'sustain', 'frame1080',
               'frame4k')
SWEEP_PHASES = (1, 2, 3, 4, 5)
SUSTAIN_PHASE = 6
FRAME_1080, FRAME_4K = 3641344, 12398592       # 64 + 3120 x 1166 and 64 + 5744 x 2158, rounded up to 4 KiB
TARGETS = (('1080p 29.97', FRAME_1080, 30000 / 1001, '1080', 7), ('1080p 59.94', FRAME_1080, 60000 / 1001, '1080', 7),
           ('4K 23.976', FRAME_4K, 24000 / 1001, '4k', 8), ('4K 29.97', FRAME_4K, 30000 / 1001, '4k', 8))
GO_MARGIN = 1.25
CARD_RATED_WRITE = 400.0          # Sony QD-G120F, MB/s
LONG_RUN_BYTES = 2_000_000_000
STD_RATES = (23.976, 24.0, 25.0, 29.97, 30.0, 47.952, 48.0, 50.0, 59.94, 60.0, 100.0, 119.88, 120.0)
SENSOR_SEEN = {7: '1080p24', 5: '4K24/30', 9: 'idle LV'}     # camera-observed sensor mode words


def _build_labels():
    L = {}

    def put(a, text, expect=None):
        if a not in L:
            L[a] = (text, expect)

    put(A['RVP_VSLOT'], 'RVP_VSLOT: IRQ 0x5E vector slot (native handler)', 0x1010BACF)
    put(A['RVP_VSLOT'] + 4, 'RVP_VSLOT+0x04: IRQ 0x5F vector slot (native companion handler)', 0x1010BA7D)
    put(A['RVP_MOVIE'], 'RVP_MOVIE: movie mode (byte)')
    put(A['RVP_PHASE'], 'RVP_PHASE: encoder phase (byte; 1 = recording)')
    put(A['RVP_MPHASE'], 'RVP_MPHASE: movie phase')
    put(A['RVP_MODEB'], 'RVP_MODEB: memory mode byte (1 = movie layout)')
    put(A['RVP_SENSOR'], 'RVP_SENSOR: sensor mode (seen 7 = 1080p24, 5 = 4K24/30, 9 = idle LV)')
    put(A['RVP_TYPE'], 'RVP_TYPE: capture type (byte)')
    put(A['RVP_PROGRESS'], 'RVP_PROGRESS: clip progress ms')
    put(A['RVP_PSTOP'], 'RVP_PSTOP: pending stop')
    put(A['RVP_MASK'], 'RVP_MASK: IRQ enabled-bit mask (RVP_CBTAB+0x38)')
    put(A['RVP_MASK2'], 'RVP_MASK2: second mask (RVP_CBTAB+0x3c)')
    put(A['RVP_CBTAB'] + 0x14, 'RVP_CBTAB+0x14: bit 0x40 callback (candidate)')
    put(A['RVP_LAYOUT0'] + 8, 'RVP_LAYOUT0+0x08: movie lease record (non-zero in movie mode)')
    for p in range(0x2e, 0x35):
        put(A['RVP_POOLBASE'] + 4 * p, 'RVP_POOLBASE[0x%02x]: pool 0x%02x base' % (p, p))
    put(A['RVP_POOLBASE'] + 4 * 0x10, 'RVP_POOLBASE[0x10]: pool 0x10 base')
    for p in POOL_IDS:
        b = _pool(p)
        put(b + 4, 'RVP_POOL(0x%02x)+0x04: base' % p)
        put(b + 8, 'RVP_POOL(0x%02x)+0x08: size' % p)
        put(b + 0x20, 'RVP_POOL(0x%02x)+0x20: deferred-free byte (0 = frees deferred)' % p)
    for k in (0, 1):
        b = A['RVP_HEAPS'] + 20 * k
        for o, what in ((0, 'id'), (4, 'size'), (8, 'base')):
            put(b + o, 'RVP_HEAPS heap %d +0x%02x: %s' % (k, o, what))
    for s in (0x200,) + tuple(range(SLOT0 >> 20, (SLOT0 >> 20) + 9)):
        put(A['RVP_L1'] + 4 * s, 'RVP_L1[0x%03x]: section 0x%08x' % (s, s << 20))
    put(A['RVP_MEDIA'], 'RVP_MEDIA: media (byte)')
    put(A['RVP_MEDIA'] + 8, 'RVP_MEDIA+0x08: file ops table', 0xA18016E8)
    put(A['RVP_NEF'], 'RVP_NEF: NEF encoder state (byte; 1 or 2 = busy)')
    put(A['RVP_NEF'] + 4, 'RVP_NEF+0x04: NEF handle')
    put(A['RVP_NEFQ'], 'RVP_NEFQ: NEF completion mailbox')
    for k in (0, 1):
        b = A['RVP_VOLS'] + 0x88 * k
        put(b + 0x18, 'RVP_VOLS volume %d +0x18: read op (card volume: 0x1025c27d)' % k)
        put(b + 0x1c, 'RVP_VOLS volume %d +0x1c: write op (card volume: 0x1025c323)' % k)
        put(b + 0x3c, 'RVP_VOLS volume %d +0x3c: sector size (low u16)' % k)
    put(A['RVP_FPS1'] + 4, 'RVP_FPS1+0x04: fps numerator? (candidate)')
    put(A['RVP_FPS1'] + 8, 'RVP_FPS1+0x08: fps denominator? (candidate)')
    put(A['RVP_FPS1'] + 0x6c, 'RVP_FPS1+0x6c: format selector? (candidate)')
    put(GEOM + 0x14, 'RVP_GEOM+0x14: format (2 = packed RAW12)')
    put(GEOM + 0x18, 'RVP_GEOM+0x18: width << 16')
    put(GEOM + 0x1c, 'RVP_GEOM+0x1c: height << 16')
    put(GEOM + 0x2c, 'RVP_GEOM+0x2c: control')
    for base, nm in ((PREV, 'RVP_PREV'), (PRIM, 'RVP_PRIM')):
        put(base + 0x08, nm + '+0x08: stride')
        put(base + 0x3c, nm + '+0x3c: select')
        for i in range(8):
            put(base + 0x50 + 4 * i, '%s+0x%02x: bank %d' % (nm, 0x50 + 4 * i, i))
        put(base + 0x70, nm + '+0x70: status')
        put(base + 0x74, nm + '+0x74: index')
        put(base + 0x78, nm + '+0x78: address')
        put(base + 0x7c, nm + '+0x7c: cursor')
    put(A['RVP_IRQ'], 'RVP_IRQ: IRQ 0x5E status (bit 0x40 = frame tail)')
    put(A['RVP_IRQ2'], 'RVP_IRQ2: second status')
    for name, a, n in SNAP_SPEC + SAMPLE_SPEC:
        for i in range(n):
            put(a + 4 * i, name if i == 0 else '%s+0x%02x' % (name, 4 * i))
    return L


LABELS = _build_labels()


def label(addr):
    return LABELS.get(addr, ('?', None))[0]


# ---- small decoders ----------------------------------------------------------------------------------------
def bits(value, group, prefix):
    return [k[len(prefix):] for k, v in group.items() if value & v]


def state_text(st):
    """z7_rvp_state(): press/capture/movie bits, gates << 16; the bench gate adds bit 31."""
    names = bits(st & 0xffff, STATE_BITS, 'RVP_S_') + ['gate:' + g for g in bits(st >> 16, GATE_BITS, 'RVP_G_')]
    if st & 0x80000000:
        names.append('bench-gate')
    return '0x%08x [%s]' % (st, ' '.join(names) or 'idle')


def l1_text(e, section=None):
    t = e & 3
    if t == 0:
        return 'fault'
    if t == 1:
        return 'page table at 0x%08x' % (e & 0xfffffc00)
    base, attrs = e & 0xfff00000, e & 0x000fffff
    s = 'section -> 0x%08x attrs 0x%05x%s' % (base, attrs, ' PXN' if t == 3 else '')
    if section is not None:
        ident = (base >> 20) == section
        s += ', identity' if ident else ', NOT identity'
        if ident and attrs in (0x14422, 0x14426):
            s += ', normal %s' % ('cacheable' if attrs == 0x14426 else 'non-cacheable')
    return s


def mmio_ok(e):
    """z7_rvp_mmio_ok() on an L1[0x200] word."""
    if (e & 3) == 0:
        return False
    return not ((e & 3) == 2 and (e >> 20) != 0x200)


def identity_ok(e, section):
    """z7_rvp_identity() on one section."""
    return (e ^ (section << 20)) in (0x14422, 0x14426)


def unpack12(b):
    """Nikon packed RAW12 ("format 2"), 2 pixels in 3 bytes, in upstream's order (MIT Z7 II converter,
    tools_zrv_cinemadng_src_dng.rs lines 303-321, unpack_raw12): p0 = b0 | (b1 & 15) << 8, p1 = b1 >> 4 | b2 << 4."""
    out = []
    for i in range(0, len(b) - 2, 3):
        b0, b1, b2 = b[i], b[i + 1], b[i + 2]
        out.append(b0 | (b1 & 15) << 8)
        out.append(b1 >> 4 | b2 << 4)
    return out


def slot_of(addr):
    """(k, offset) of an address inside the slot region 0x44C00000 + k*0x220D000, else None."""
    if addr is None:
        return None
    off = addr - SLOT0
    if 0 <= off < SLOTS * SLOT_STRIDE:
        return divmod(off, SLOT_STRIDE)
    return None


def pct(v, p):
    """Nearest-rank percentile (card/bench_decode.py)."""
    v = sorted(v)
    return v[min(len(v) - 1, max(0, int(math.ceil(p / 100 * len(v))) - 1))]


def nearest_rate(fps):
    return min(STD_RATES, key=lambda f: abs(f - fps)) if fps else None


def u64(lo, hi):
    return (lo or 0) | (hi or 0) << 32


def hx(v):
    return None if v is None else '0x%08x' % v


# ---- the walk ------------------------------------------------------------------------------------------------
def decode_header(data, r):
    if len(data) < HEADER.size:
        r['problems'].append('file is %d bytes, shorter than the 0x400-byte header: fields past the end are missing'
                             % len(data))
        h = HEADER.unpack_partial(data)
    else:
        h = HEADER.unpack(data)
    out = {k: v for k, v in h.items() if k != 'reserved'}
    if 'reserved' in h and any(h['reserved']):
        nz = [i for i, v in enumerate(h['reserved']) if v]
        r['problems'].append('reserved header words not zero at %s' % ', '.join(
            '0x%x' % (RESERVED_AT + 4 * i) for i in nz[:8]))
    if 'magic' in h and h['magic'] != A['RVP_MAGIC']:
        r['problems'].append('magic 0x%08x is not "Z7RV" (0x5652375a): not a probe log?' % h['magic'])
    if 'version' in h and h['version'] not in KNOWN_VERSIONS:
        r['problems'].append('version %d: this decoder knows versions 1 and 2' % h['version'])
    if h.get('version') == 1:
        nz = [k for k in RAW_HEADER_WORDS if out.get(k)]
        if nz:
            r['problems'].append('version 1 log with words set at 0x%x..0x%x (reserved in version 1): %s' % (
                4 * HEADER_WORDS.index('raw_clips'), RESERVED_AT - 1, ', '.join(nz)))
        for k in RAW_HEADER_WORDS:
            out.pop(k, None)
    if 'cpsr' in out:
        out['cpsr_text'] = cpsr_text(out['cpsr']) if out['cpsr'] else 'not logged'
    for k in ('header_bytes', 'data_offset'):
        if k in h and h[k] != HEADER_BYTES:
            r['problems'].append('%s is 0x%x, expected 0x400' % (k, h[k]))
    if 'flags' in h:
        out['flags_names'] = bits(h['flags'], HEADER_FLAGS, 'RVP_')
    if 'file_index' in h:
        k = h['file_index']
        out['file_name'] = 'Z7RVP.DAT' if k == 0 else 'Z7RVP%d.DAT' % k
    if 'boot_us_hi' in h:
        out['boot_us'] = u64(h['boot_us_lo'], h['boot_us_hi'])
    if 'now_us_hi' in h:
        out['now_us'] = u64(h['now_us_lo'], h['now_us_hi'])
    if 'bench_result' in h:
        out['bench_result_name'] = BENCH_NAME.get(h['bench_result'], '?')
    if 'l1_mmio' in h:
        out['l1_mmio_text'] = l1_text(h['l1_mmio'], 0x200) if h['l1_mmio'] else 'not read (no clip yet)'
    if 'file_bytes' in h:
        if h['file_bytes'] > len(data):
            r['problems'].append('file is %d bytes but the header says file_bytes %d: truncated copy'
                                 % (len(data), h['file_bytes']))
        elif h['file_bytes'] < len(data):
            r['notes'].append('%d bytes after file_bytes (ignored)' % (len(data) - h['file_bytes']))
    if 'data_size' in h and 'data_used' in h and h['data_used'] > h['data_size']:
        r['problems'].append('data_used %d is larger than data_size %d' % (h['data_used'], h['data_size']))
    if 'data_size' in h and h['data_size'] != A['RVP_DATA']:
        r['notes'].append('data_size %d (this build: %d)' % (h['data_size'], A['RVP_DATA']))
    r['header'] = out
    return h


def walk(data, h, r):
    start = h.get('data_offset', HEADER_BYTES)
    if start < HEADER_BYTES or start > len(data):
        start = HEADER_BYTES
    used = h.get('data_used')
    avail = max(0, len(data) - start)
    if used is None:
        end = len(data)
        r['problems'].append('no data_used in the header: walking to the end of the file')
    elif used > avail:
        end = len(data)
        r['problems'].append('data area truncated: data_used %d, only %d bytes present' % (used, avail))
    else:
        end = start + used
    ctx = {'clip': None, 'attempt': None, 'last_phase': None, 'kept': 0, 'warned': set()}
    off, i = start, 0
    while off < end:
        if end - off < 8:
            r['problems'].append('data area ends inside a record header at file offset 0x%x (%d bytes left)'
                                 % (off, end - off))
            r['partial_record'] = {'offset': off, 'bytes': end - off}
            break
        typ, words, ms = struct.unpack_from('<HHI', data, off)
        n = 4 * words
        name = REC_NAME.get(typ, 'type%d' % typ)
        if words < 2:
            r['problems'].append('record %d at file offset 0x%x (%s) claims %d words: corrupt, walk stopped'
                                 % (i, off, name, words))
            r['partial_record'] = {'offset': off, 'type': typ, 'words': words}
            break
        if off + n > end:
            r['problems'].append('data ends mid-record: record %d (%s) at file offset 0x%x needs %d bytes, %d left'
                                 % (i, name, off, n, end - off))
            r['partial_record'] = {'offset': off, 'type': typ, 'type_name': name, 'words': words, 'ms': ms,
                                   'bytes_left': end - off}
            break
        rec = {'i': i, 'offset': off, 'type': typ, 'type_name': name, 'words': words, 'ms': ms}
        if typ not in REC_NAME:
            r['problems'].append('record %d at 0x%x: unknown type %d (%d words), skipped' % (i, off, typ, words))
            r['unknown'].append(rec)
        elif n < MIN_BYTES[typ]:
            r['problems'].append('record %d at 0x%x: %s is %d bytes, needs at least %d; skipped'
                                 % (i, off, name, n, MIN_BYTES[typ]))
            r['unknown'].append(rec)
        else:
            _decode_record(data, off, rec, ctx, r)
        r['records'].append(rec)
        off += n
        i += 1
    r['data_end'] = off
    r['counts'] = dict(Counter(x['type_name'] for x in r['records']))


def _table(r, tid):
    t = r['tables'].get(tid)
    if t is None:
        if ('mirror', tid) not in r['_warned']:
            r['_warned'].add(('mirror', tid))
            r['problems'].append('no %s TABLE record before its first use: using the decoder\'s mirror of raw_probe.h'
                                 % TABLE_NAME.get(tid, tid))
        return mirror(r)[tid]
    return t


def _decode_record(data, off, rec, ctx, r):
    typ, words = rec['type'], rec['words']
    if typ == 1:
        tid, count = struct.unpack_from('<II', data, off + 8)
        if count > words - 4:
            r['problems'].append('TABLE %d claims %d addresses, record holds %d' % (tid, count, words - 4))
            count = words - 4
        addrs = list(struct.unpack_from('<%dI' % count, data, off + 16))
        rec.update(table=tid, table_name=TABLE_NAME.get(tid, '?'), count=count, addresses=addrs)
        if tid in r['tables']:
            r['notes'].append('TABLE %d logged again at record %d (the later one is used)' % (tid, rec['i']))
        r['tables'][tid] = addrs
        mt = mirror(r)
        if tid in mt and addrs != mt[tid]:
            r['problems'].append('%s TABLE (%d addresses) differs from the decoder mirror (%d): labels may be off'
                                 % (TABLE_NAME[tid], count, len(mt[tid])))
    elif typ in (2, 3):
        if typ == 2:
            reason, us, clip = struct.unpack_from('<III', data, off + 8)
            first, tid = 5, 1
            rec.update(reason=reason, reason_name=SNAP_NAME.get(reason, '?'), us=us, clip=clip)
        else:
            us, clip = struct.unpack_from('<II', data, off + 8)
            first, tid = 4, 2
            rec.update(us=us, clip=clip)
        values = list(struct.unpack_from('<%dI' % (words - first), data, off + 4 * first))
        table = _table(r, tid)
        if len(values) != len(table):
            key = ('count', tid)
            if key not in r['_warned']:
                r['_warned'].add(key)
                r['problems'].append('%s record %d has %d values, its table %d addresses'
                                     % (rec['type_name'], rec['i'], len(values), len(table)))
        rec['values'] = values
        rec['view'] = dict(zip(table, values))
        if typ == 3 and values and all(v == SKIPPED for v in values):
            rec['skipped'] = True       # recording ended between the module's two checks: no registers read
        (r['snapshots'] if typ == 2 else r['samples']).append(rec)
    elif typ == 4:
        rec.update({k: v for k, v in INDEX.unpack(data, off).items() if k not in ('type', 'words', 'ms')})
        rec['clip'] = ctx['clip']
        r['index'].append(rec)
    elif typ == 5:
        rec.update({k: v for k, v in BYTES.unpack(data, off).items() if k not in ('type', 'words', 'ms')})
        rec['values'] = unpack12(rec['data'])
        rec['tail_byte'] = rec['data'][63]
        rec['clip'] = ctx['clip']
        r['bytes'].append(rec)
    elif typ == 6:
        b = {k: v for k, v in BENCH.unpack(data, off).items() if k not in ('type', 'words', 'ms')}
        room = words - BENCH.size // 4
        done = b['calls_done']
        if done > room:
            r['problems'].append('BENCH phase %d: calls_done %d but room for %d times' % (b['phase'], done, room))
            done = room
        if room != b['calls']:
            r['notes'].append('BENCH phase %d: %d time slots for %d planned calls' % (b['phase'], room, b['calls']))
        b['times'] = list(struct.unpack_from('<%dI' % done, data, off + BENCH.size))
        b['result_name'] = BENCH_NAME.get(b['result'], '?')
        if ctx['attempt'] is None or (ctx['last_phase'] is not None and b['phase'] <= ctx['last_phase']):
            ctx['attempt'] = (ctx['attempt'] or 0) + 1
        ctx['last_phase'] = b['phase']
        b['attempt'] = ctx['attempt']
        rec.update(b)
        r['bench'].append(rec)
    elif typ == 7:
        e = {k: v for k, v in EVENT.unpack(data, off).items() if k not in ('type', 'words', 'ms')}
        rec.update(e)
        rec['kind_name'] = EVENT_NAME.get(e['kind'], '?')
        k = rec['kind_name']
        if k == 'REC_START':
            ctx['clip'] = e['a']
        elif k == 'REC_END':
            ctx['clip'] = None
        elif k == 'BENCH_START':
            ctx['attempt'], ctx['last_phase'] = e['a'], None
        elif k == 'BENCH_END':
            rec['attempt'] = ctx['attempt']
        elif k == 'RAW_CLOSE':
            rec['clip'] = ctx['clip']
        r['events'].append(rec)
    elif typ == 8:
        n = min(len(CROP_WORDS), words - 2)
        vals = struct.unpack_from('<%dI' % n, data, off + 8)
        rec.update(dict(zip(CROP_WORDS, vals)))
        rec.setdefault('span_us', 0)
        rec['result_name'] = CROP_NAME.get(rec['result'], '?')
        if words != CROP_RECORD_WORDS:
            r['notes'].append('CROP record %d has %d words (expected %d)' % (rec['i'], words, CROP_RECORD_WORDS))
        if words > 23 and any(struct.unpack_from('<%dI' % (words - 23), data, off + 92)):
            r['notes'].append('CROP record %d: reserved words 23..%d not zero' % (rec['i'], words - 1))
        if rec['result'] == CROP_RESULTS['RVP_C_KEPT']:
            ctx['kept'] += 1
            rec['crop_number'] = ctx['kept']
        r['crops'].append(rec)
    elif typ == 9:
        rec.update({k: v for k, v in FRAME.unpack(data, off).items() if k not in ('type', 'words', 'ms')})
        rec['flag_names'] = flag_names(rec['flags'])
        rec['clip'] = ctx['clip']
        if words != FRAME.size // 4:
            r['notes'].append('FRAME record %d has %d words (expected %d)' % (rec['i'], words, FRAME.size // 4))
        r['frames'].append(rec)


# ---- clip analysis ---------------------------------------------------------------------------------------
def frame_regs(v):
    g = v.get

    def chan(b):
        return {'stride': g(b + 0x08), 'select': g(b + 0x3c), 'banks': [g(b + 0x50 + 4 * i) for i in range(8)],
                'status': g(b + 0x70), 'index': g(b + 0x74), 'address': g(b + 0x78), 'cursor': g(b + 0x7c)}
    wr, hr = g(GEOM + 0x18), g(GEOM + 0x1c)
    return {'format': g(GEOM + 0x14), 'w_raw': wr, 'h_raw': hr,
            'width': None if wr is None else wr >> 16, 'height': None if hr is None else hr >> 16,
            'control': g(GEOM + 0x2c), 'irq': g(A['RVP_IRQ']), 'irq2': g(A['RVP_IRQ2']),
            'mask': g(A['RVP_MASK']), 'mask2': g(A['RVP_MASK2']), 'phase': g(A['RVP_PHASE']),
            'mphase': g(A['RVP_MPHASE']), 'progress': g(A['RVP_PROGRESS']), 'type': g(A['RVP_TYPE']),
            'sensor': g(A['RVP_SENSOR']), 'pstop': g(A['RVP_PSTOP']), 'nef': g(A['RVP_NEF']),
            'nef_handle': g(A['RVP_NEF'] + 4), 'nefq': g(A['RVP_NEFQ']), 'prev': chan(PREV), 'prim': chan(PRIM)}


def stride_formula(w):
    return (w * 3 // 2 + 15) & ~15


def geom_check(f, ch):
    """Why z7_rvp_geom() would refuse this sample (empty list = it would accept; the page-table identity check
    of the banks is not visible in a sample and is checked from the snapshots instead)."""
    why = []
    vals = (f['format'], f['w_raw'], f['h_raw'], f['control'], ch['stride'], ch['status'], ch['index'])
    if None in vals or None in ch['banks']:
        return ['not sampled']
    if f['format'] != 2:
        why.append('format %d' % f['format'])
    if f['control'] != 2:
        why.append('control %d' % f['control'])
    if ch['status'] != 3:
        why.append('status %d' % ch['status'])
    if ch['index'] >= SLOTS:
        why.append('index %d' % ch['index'])
    if (f['w_raw'] & 0xffff) or (f['h_raw'] & 0xffff):
        why.append('low halves of w/h not zero')
    w, h = f['width'], f['height']
    if not (64 <= w <= 8256 and 64 <= h <= 5504):
        why.append('size %dx%d out of range' % (w, h))
    if ch['stride'] != stride_formula(w):
        why.append('stride %d != formula %d' % (ch['stride'], stride_formula(w)))
    size = ch['stride'] * h
    if size + 128 > SLOT_STRIDE:
        why.append('frame larger than a slot')
    banks = ch['banks']
    for i in range(SLOTS):
        b = banks[i]
        if banks[i + 4] != b:
            why.append('bank %d != bank %d' % (i + 4, i))
        if b & 63:
            why.append('bank %d not 64-aligned' % i)
        if b < SLOT0 or b + size + 128 > SLOT_END:
            why.append('bank %d outside the slot region' % i)
        if b in banks[:i]:
            why.append('bank %d repeats' % i)
    return why


def bank_info(banks):
    if None in banks:
        return {'text': 'not sampled'}
    four = banks[:4]
    rel = []
    for b in four:
        s = slot_of(b)
        rel.append('outside' if s is None else ('slot %d' % s[0] + (' +0x%x' % s[1] if s[1] else '')))
    if list(four) == list(SLOT_BASES):
        match = 'equal 0x44C00000 + k*0x220D000, k = 0..3 in order'
    elif sorted(four) == list(SLOT_BASES):
        match = 'equal the four slot bases, other order'
    else:
        match = 'do NOT equal the slot bases'
    repeat = all(banks[i + 4] == banks[i] for i in range(4))
    return {'banks': [hx(b) for b in banks], 'slots': rel, 'match': match, 'repeat': repeat,
            'text': '%s; banks 4..7 %s' % (match, 'repeat 0..3' if repeat else 'do NOT repeat 0..3')}


def rel_bank(x, banks, now, prev):
    """Where x lies relative to the bank registers: ('bank[now]', offset) etc."""
    if x is None or None in banks[:4]:
        return None
    for j in range(4):
        if banks[j] <= x < banks[j] + SLOT_STRIDE:
            if j == now:
                tag = 'bank[now]'
            elif j == prev:
                tag = 'bank[prev]'
            else:
                tag = 'bank[now+%d]' % ((j - now) % 4) if now is not None and now < 4 else 'bank[%d]' % j
            return tag, x - banks[j]
    return 'outside the banks', x


def top(counter, n=6, fmt=str):
    return [(fmt(k), v) for k, v in counter.most_common(n)]


def index_summary(recs, banks):
    out = {'events': len(recs)}
    if not recs:
        return out
    us = [x['us'] for x in recs]
    d = [(b - a) & M32 for a, b in zip(us, us[1:])]
    if d:
        med = statistics.median(d)
        mean = sum(d) / len(d)
        out['interval_us'] = {'min': min(d), 'median': med, 'mean': round(mean, 1), 'p95': pct(d, 95), 'max': max(d)}
        out['fps_median'] = round(1e6 / med, 3) if med else None
        out['fps_mean'] = round(1e6 / mean, 3) if mean else None
        out['nearest_rate'] = nearest_rate(out['fps_median'])
        out['long_gaps'] = sum(1 for x in d if med and x > 1.5 * med)
        out['short_gaps'] = sum(1 for x in d if med and x < 0.5 * med)
        out['duration_s'] = round(sum(d) / 1e6, 3)
    sk = [x for x in recs if x['flags'] & 1]
    out['skips'] = len(sk)
    out['skip_list'] = [{'ms': x['ms'], 'prev': x['prev'], 'now': x['now']} for x in sk[:12]]
    out['first_prev'] = recs[0]['prev']
    out['transitions'] = top(Counter('%s->%d' % ('-' if x['prev'] == 0xff else x['prev'], x['now']) for x in recs), 8)
    out['primary_minus_now'] = top(Counter((x['primary'] - x['now']) % 4 for x in recs
                                           if x['primary'] < 4 and x['now'] < 4), 4)
    out['status'] = top(Counter(x['status'] for x in recs), 4, hx)
    for key in ('cursor', 'address'):
        c = Counter()
        for x in recs:
            rb = rel_bank(x[key], banks, x['now'], x['prev'])
            c[('-',) if rb is None else (rb[0], '+0x%x' % rb[1])] += 1
        out[key + '_rel'] = top(c, 5, lambda k: ' '.join(k))
    return out


def bytes_summary(recs, stride):
    out = {'samples': len(recs)}
    if not recs:
        return out
    sums = [[0, 0], [0, 0]]
    cnts = [[0, 0], [0, 0]]
    zero = same = 0
    prev = None
    rows = []
    for x in recs:
        v = x['values']
        colb = x['offset'] - x['row'] * stride if stride else None
        col = colb * 2 // 3 if colb is not None and colb >= 0 and colb % 3 == 0 else None
        x['col'] = col
        if not any(v):
            zero += 1
        if prev is not None and v == prev:
            same += 1
        prev = v
        rp = x['row'] & 1
        for j, val in enumerate(v):
            cp = ((col or 0) + j) & 1
            sums[rp][cp] += val
            cnts[rp][cp] += 1
        rows.append({'ms': x['ms'], 'bank': x['bank'], 'row': x['row'], 'row_parity': rp, 'col': col,
                     'min': min(v), 'max': max(v), 'mean_even_col': round(statistics.mean(v[0::2]), 1),
                     'mean_odd_col': round(statistics.mean(v[1::2]), 1), 'first': v[:8]})
    means = [[round(sums[a][b] / cnts[a][b], 1) if cnts[a][b] else None for b in (0, 1)] for a in (0, 1)]
    out.update(zero_samples=zero, repeated_samples=same, means=means, rows=rows,
               col_known=all(x.get('col') is not None for x in recs))
    if None not in means[0] + means[1]:
        anti, diag = abs(means[0][1] - means[1][0]), abs(means[0][0] - means[1][1])
        out['cfa_hint'] = ('G likely on the anti-diagonal (RGGB or BGGR at the bank origin)' if anti < diag else
                           'G likely on the diagonal (GRBG or GBRG at the bank origin)')
        out['cfa_hint'] += ': |m01-m10| %.1f vs |m00-m11| %.1f (scene dependent)' % (anti, diag)
    return out


REC_BYTES = A['RVP_REC_BYTES']
UNTRUSTED = FRAME_FLAGS['RVP_F_TORN'] | FRAME_FLAGS['RVP_F_LATE'] | FRAME_FLAGS['RVP_F_ENDED']


def rf_name(file_index, n):
    return 'Z7RF%d%d.RAW' % (file_index, n)


def frame_trusted(f):
    """A frame whose record in the RAW file can be believed: written whole, no error, not TORN/LATE/ENDED."""
    return not (f['flags'] & UNTRUSTED) and not f['result'] and f['actual'] == REC_BYTES


def raw_summary(c, file_index=0):
    """The RAW recorder in one clip: open/close events, FRAME records, the BYTES samples that match a frame."""
    opens, closes, frames = c['raw_open'], c['raw_close'], c['frames']
    if not (opens or closes or frames):
        return None
    out = {'opens': [], 'closes': [], 'problems': []}
    for e in opens:
        out['opens'].append({'ms': e['ms'], 'file_number': e['b'], 'file': rf_name(file_index, e['b']) if e['b'] else None,
                             'result': RO_NAME.get(e['c'], '?'), 'text': RO_TEXT.get(e['c'], '?'), 'detail': e['d']})
    ok = [e for e in opens if e['c'] == RAW_OPEN_RESULTS['RVP_RO_OK']]
    if len(ok) > 1:
        out['problems'].append('%d RAW files opened in one clip' % len(ok))
    if ok:
        out['file'] = rf_name(file_index, ok[-1]['b'])
        out['open_ms'] = ok[-1]['ms']
        out['period_lower_bound_us'] = ok[-1]['d']
    for e in closes:
        out['closes'].append({'ms': e['ms'], 'reason': RC_NAME.get(e['a'], '?'), 'text': RC_TEXT.get(e['a'], '?'),
                              'frames': e['b'], 'close_result': e['c'], 'fd': e['d']})
        if e['c']:
            out['problems'].append('close returned 0x%08x: no more RAW files this power-on' % e['c'])
    if ok and not closes:
        out['problems'].append('RAW file opened but no RAW_CLOSE event in the clip')
    out['frames'] = n = len(frames)
    if closes and closes[-1]['b'] != n:
        out['problems'].append('RAW_CLOSE says %d frames, %d FRAME records' % (closes[-1]['b'], n))
    if not frames:
        return out
    ords = [f['ordinal'] for f in frames]
    out['ordinals_ok'] = ords == list(range(n))
    if not out['ordinals_ok']:
        out['problems'].append('FRAME ordinals are not 0..%d in order' % (n - 1))
    out['bytes_written'] = sum(f['actual'] for f in frames)
    out['short'] = sum(1 for f in frames if f['actual'] != REC_BYTES)
    out['errors'] = sum(1 for f in frames if f['result'])
    out['flags'] = dict(Counter(nm for f in frames for nm in f['flag_names']))
    out['trusted'] = sum(1 for f in frames if frame_trusted(f))
    out['untrusted_ordinals'] = [f['ordinal'] for f in frames if not frame_trusted(f)][:40]
    w = [f['write_us'] for f in frames]
    out['write_us'] = {'min': min(w), 'median': statistics.median(w), 'mean': round(sum(w) / n, 1), 'p95': pct(w, 95),
                       'max': max(w)}
    out['write_mbps_median'] = round(REC_BYTES / out['write_us']['median'], 1) if out['write_us']['median'] else None
    out['write_mbps_mean'] = round(REC_BYTES * n / sum(w), 1) if sum(w) else None
    gaps = [f['gap_us'] for f in frames if f['gap_us']]
    if gaps:
        out['poll_gap_us'] = {'median': statistics.median(gaps), 'max': max(gaps)}
    d = [(b['seen_us'] - a['seen_us']) & M32 for a, b in zip(frames, frames[1:])]
    if d:
        med = statistics.median(d)
        out['interval_us'] = {'min': min(d), 'median': med, 'p95': pct(d, 95), 'max': max(d)}
        out['fps'] = round(1e6 / med, 3) if med else None
        out['nearest_rate'] = nearest_rate(out['fps'])
        if med:
            steps = [max(1, int(round(x / med))) for x in d]
            out['missing'] = sum(s - 1 for s in steps)        # frames the camera made between two written ones
            out['expected'] = sum(steps) + 1
            out['missing_at'] = [{'after_ordinal': frames[k]['ordinal'], 'missing': s - 1}
                                 for k, s in enumerate(steps) if s > 1][:20]
            span = sum(d) + med
            out['span_s'] = round(span / 1e6, 3)
            out['write_duty'] = round(sum(w) / span, 3)
            out['need_mbps'] = round(REC_BYTES / med, 1)
    pairs = []
    by_i = {f['i']: f for f in frames}
    for b in c['bytes']:
        f = by_i.get(b['i'] + 1)
        if f is not None and f['bank'] == b['bank']:
            pairs.append({'ordinal': f['ordinal'], 'offset': b['offset'], 'row': b['row'], 'bank': b['bank'],
                          'data': b['data'], 'trusted': frame_trusted(f)})
    out['byte_checks'] = pairs
    return out


def movq_summary(live):
    """Nikon's movie chunk queue (16 words at 0xA1F71190, layout not mapped) and the chunks-in-flight words
    (video, audio) over the clip's samples: which words changed, and how often a chunk was in flight."""
    rows = [x['view'] for x in live if MOVQ in x['view']]
    if not rows:
        return None
    words = []
    for k in range(16):
        v = [x.get(MOVQ + 4 * k) for x in rows]
        v = [y for y in v if y is not None]
        if v and min(v) != max(v):
            words.append({'offset': 4 * k, 'min': min(v), 'max': max(v), 'distinct': len(set(v))})
    out = {'samples': len(rows), 'changing_words': words}
    for nm, a in (('video', MOVFLIGHT), ('audio', MOVFLIGHT + 4)):
        v = [x.get(a) for x in rows if x.get(a) is not None]
        if v:
            out[nm + '_in_flight'] = round(sum(1 for y in v if y) / len(v), 3)
            out[nm + '_values'] = top(Counter(v), 4, hx)
    return out


def summarize_clips(r):
    clips = {}
    fi = r['header'].get('file_index', 0) or 0

    def clip(c):
        return clips.setdefault(c, {'clip': c, 'start': None, 'end': None, 'no_mmio': None, 'pstop': None, 'samples': [],
                                    'index': [], 'bytes': [], 'crops': [], 'snaps': [], 'frames': [], 'raw_open': [],
                                    'raw_close': [], 'file_index': fi})
    for e in r['events']:
        if e['kind_name'] in ('REC_START', 'REC_END', 'NO_MMIO', 'PSTOP'):
            clip(e['a'])[{'REC_START': 'start', 'REC_END': 'end', 'NO_MMIO': 'no_mmio',
                          'PSTOP': 'pstop'}[e['kind_name']]] = e
        elif e['kind_name'] == 'RAW_OPEN':
            clip(e['a'])['raw_open'].append(e)
        elif e['kind_name'] == 'RAW_CLOSE':
            if e.get('clip') is None:
                r['problems'].append('RAW_CLOSE event at %d ms outside a REC_START/REC_END pair' % e['ms'])
            else:
                clip(e['clip'])['raw_close'].append(e)
    for s in r['samples']:
        clip(s['clip'])['samples'].append(s)
    for key in ('index', 'bytes', 'frames'):
        loose = 0
        for x in r[key]:
            if x['clip'] is None:
                loose += 1
            else:
                clip(x['clip'])[key].append(x)
        if loose:
            r['problems'].append('%d %s records outside a REC_START/REC_END pair' % (loose, key.upper()))
    for c in r['crops']:
        clip(c['clip'])['crops'].append(c)
    for s in r['snapshots']:
        if s['clip']:
            clip(s['clip'])['snaps'].append(s)
    return [summarize_clip(clips[c]) for c in sorted(clips)]


def summarize_clip(c):
    s = {'clip': c['clip']}
    st, en = c['start'], c['end']
    if st:
        s.update(start_ms=st['ms'], start_state=state_text(st['b']), start_progress=st['c'], start_sensor=st['d'])
    if en:
        s.update(end_ms=en['ms'], end_reason=END_NAME.get(en['b'], '?'), duration_ms=en['c'], changes=en['d'])
    if c['no_mmio']:
        s['no_mmio'] = l1_text(c['no_mmio']['b'], 0x200)
    live = [x for x in c['samples'] if not x.get('skipped')]
    if c['pstop']:
        p0 = c['pstop']['b']
        s['pstop_start'] = hx(p0)
        odd = [x for x in live if x['view'].get(A['RVP_PSTOP'], 0) != 0]
        if odd:
            s['pstop_odd_samples'] = len(odd)   # the module's live check should make this impossible
        end = [x for x in c['snaps'] if x['reason_name'] == 'REC_END' and A['RVP_PSTOP'] in x['view']]
        if end:
            p1 = end[-1]['view'][A['RVP_PSTOP']]
            s['pstop_end'] = hx(p1)
            s['pstop_changed'] = p1 != p0
        if c['start'] and not c['index'] and p0:
            s['no_frame_reads'] = 'no frame reads: stop-pending word nonzero at start (likely reason)'
    regs = [frame_regs(x['view']) for x in live]
    s['samples'] = len(regs)
    s['skipped_samples'] = len(c['samples']) - len(live)
    if regs:
        us = [x['us'] for x in live]
        s['sample_span_s'] = round(((us[-1] - us[0]) & M32) / 1e6, 3)
        geo = Counter()
        for f in regs:
            w = f['width']
            geo[(f['format'], w, f['height'], None if f['w_raw'] is None else f['w_raw'] & 0xffff,
                 None if f['h_raw'] is None else f['h_raw'] & 0xffff, f['control'], f['prev']['stride'],
                 f['prim']['stride'], None if w is None else stride_formula(w))] += 1
        s['geometry'] = [{'count': n, 'format': k[0], 'width': k[1], 'height': k[2], 'w_low': k[3], 'h_low': k[4],
                          'control': k[5], 'prev_stride': k[6], 'prim_stride': k[7], 'stride_formula': k[8],
                          'prev_stride_ok': k[6] == k[8], 'prim_stride_ok': k[7] == k[8]}
                         for k, n in geo.most_common()]
        for ch in ('prev', 'prim'):
            bc = Counter(tuple(f[ch]['banks']) for f in regs)
            s[ch + '_banks'] = [dict(bank_info(list(k)), count=n) for k, n in bc.most_common(3)]
            s[ch + '_status'] = top(Counter(f[ch]['status'] for f in regs), 4, hx)
            s[ch + '_index'] = top(Counter(f[ch]['index'] for f in regs), 6, hx)
            s[ch + '_select'] = top(Counter(f[ch]['select'] for f in regs), 3, hx)
            cur = Counter()
            for f in regs:
                q = f[ch]
                rb = rel_bank(q['cursor'], q['banks'], q['index'], None)
                cur[('-',) if rb is None else (rb[0], '+0x%x' % rb[1])] += 1
            s[ch + '_cursor_rel'] = top(cur, 4, lambda k: ' '.join(k))
        acc = Counter(tuple(geom_check(f, f['prev'])) for f in regs)
        s['module_check'] = [{'count': n, 'refusals': list(k) or ['accepted']} for k, n in acc.most_common(4)]
        for key in ('irq', 'irq2', 'mask', 'mask2', 'phase', 'mphase', 'type', 'sensor', 'pstop', 'nef', 'nefq'):
            s[key] = top(Counter(f[key] for f in regs), 4, hx)
        prog = [f['progress'] for f in regs if f['progress'] is not None]
        if prog:
            s['progress_ms'] = (prog[0], prog[-1])
    bank_tuple = None
    if regs:
        bank_tuple = Counter(tuple(f['prev']['banks']) for f in regs).most_common(1)[0][0]
    s['index'] = index_summary(c['index'], list(bank_tuple) if bank_tuple else [None] * 8)
    stride = None
    if regs:
        stride = Counter(f['prev']['stride'] for f in regs).most_common(1)[0][0]
    s['bytes'] = bytes_summary(c['bytes'], stride)
    med = s['index'].get('interval_us', {}).get('median')
    crops = []
    for x in c['crops']:
        d = {k: x[k] for k in ['i', 'ms', 'result', 'result_name'] + CROP_WORDS if k in x}
        d['cfa_shift'] = (x['y0'] & 1, x['x0'] & 1)
        if med:
            d['copy_frames'] = round(x['copy_us'] / med, 3)
            longest = max(x['copy_us'], x['span_us'])
            if longest >= 3 * med:
                d['warning'] = ('%d us from the index change to the end of the copy is 3 or more frame intervals: '
                                'the index could have wrapped' % longest)
        if 'crop_number' in x:
            d['crop_number'] = x['crop_number']
        crops.append(d)
    s['crops'] = crops
    s['snaps'] = [(x['reason_name'], x['ms']) for x in c['snaps']]
    s['movq'] = movq_summary(live)
    s['raw'] = raw_summary(c, c.get('file_index', 0))
    return s


# ---- benchmark -------------------------------------------------------------------------------------------
def fit(points):
    """Least squares t = a + s / B over (bytes, median_us) points (card/bench_decode.py). Returns a_us, B_MBps."""
    n = len(points)
    if n < 2:
        return None
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    sxx = sum((p[0] - mx) ** 2 for p in points)
    if not sxx:
        return None
    slope = sum((p[0] - mx) * (p[1] - my) for p in points) / sxx
    return my - slope * mx, (1 / slope if slope > 0 else float('inf'))


def stream_service(calls, frame):
    """card/bench_decode.py simulate(), first half: per-frame service times from a call stream [(bytes, us)]
    in order, bytes consumed proportionally, so stalls land where they happened."""
    seq = [(b, t) for b, t in calls if b]
    total = sum(b for b, _ in seq)
    n = total // frame if frame else 0
    if not n:
        return []
    service, i, rem = [], 0, seq[0][0]
    for _ in range(n):
        need, t = frame, 0.0
        while need:
            take = min(need, rem)
            t += seq[i][1] * take / seq[i][0]
            need -= take
            rem -= take
            if not rem and i + 1 < len(seq):
                i += 1
                rem = seq[i][0]
        service.append(t)
    return service


def fifo(service, fps, slots):
    """card/bench_decode.py simulate(), second half: one writer, a frame every 1/fps, at most `slots` frames
    in the system. Returns frames simulated, max frames in the system, frames dropped."""
    period = 1e6 / fps
    finish, worst, dropped, busy_until = [], 0, 0, 0.0
    for k, s in enumerate(service):
        arrive = k * period
        in_system = sum(1 for f in finish if f > arrive) + 1
        if in_system > slots:
            dropped += 1
            continue
        worst = max(worst, in_system)
        busy_until = max(arrive, busy_until) + s
        finish.append(busy_until)
    return len(service), worst, dropped


def verdict(rate, need, dropped):
    if rate >= GO_MARGIN * need and not dropped and need <= CARD_RATED_WRITE / GO_MARGIN:
        return 'GO'
    if rate >= need and not dropped:
        return 'MARGINAL'
    return 'NO-GO'


def phase_summary(p):
    t = p['times']
    n = len(t)
    b = p['call_bytes'] * n
    us = sum(t)
    out = {'phase': p['phase'], 'name': PHASE_NAMES[p['phase']] if p['phase'] < len(PHASE_NAMES) else '?',
           'call_bytes': p['call_bytes'], 'calls': p['calls'], 'calls_done': p['calls_done'],
           'source': 'frame slots' if p['source'] else 'heap buffer', 'bytes': b, 'write_us': us,
           'mbps': round(b / us, 2) if us else 0.0, 'result': p['result_name'], 'create_us': p['create_us'],
           'close_us': p['close_us'], 'delete_us': p['delete_us'], 'fd': hx(p['fd']), 'close_r': hx(p['close_r']),
           'delete_r': hx(p['delete_r']), 'attempt': p['attempt'], 'ms': p['ms']}
    if n:
        out.update(min_us=min(t), median_us=statistics.median(t), p95_us=pct(t, 95), p99_us=pct(t, 99), max_us=max(t))
        out['saturated'] = sum(1 for x in t if x == M32)
    if p['delete_r'] == NOT_DELETED:
        out['left_on_card'] = 'Z7RVB%d.DAT not deleted: press, capture or recording at that moment' % (p['phase'] + 1)
    if p['fail_call'] != M32:
        out['fail'] = {'call': p['fail_call'], 'ret': hx(p['fail_ret']), 'actual': p['fail_actual']}
    elif p['result'] == BENCH_RESULTS['RVP_B_GATE']:
        out['fail'] = {'call': None, 'ret': hx(p['fail_ret']), 'state': state_text(p['fail_ret'])}
    s_us, e_us = u64(p['start_us_lo'], p['start_us_hi']), u64(p['end_us_lo'], p['end_us_hi'])
    if s_us and e_us >= s_us and p['end_ms']:
        wall_ms = (p['end_ms'] - p['start_ms']) & M32
        out['wall_us'] = e_us - s_us
        out['wall_mbps'] = round(b / (e_us - s_us), 2) if e_us > s_us else None
        out['us_per_ms'] = round((e_us - s_us) / wall_ms, 1) if wall_ms else None
    if p['phase'] < len(PHASE_DEF) and (p['call_bytes'], p['calls'], p['source']) != PHASE_DEF[p['phase']]:
        out['note'] = 'call size/count/source differ from z7_rvp_phase_def %s' % (PHASE_DEF[p['phase']],)
    return out


def bench_report(bench, events, ratio=1.0, slots=None):
    slots = slots or {'1080': 3, '4k': 2}
    attempts = {}
    for p in bench:
        attempts.setdefault(p['attempt'], []).append(p)
    ends = {e.get('attempt'): e for e in events if e['kind_name'] == 'BENCH_END'}
    out = []
    for a, recs in attempts.items():
        phases = [phase_summary(p) for p in recs]
        byp = {p['phase']: (p, q) for p, q in zip(recs, phases)}
        rep = {'attempt': a, 'phases': phases, 'ratio': ratio, 'slots': dict(slots), 'notes': []}
        e = ends.get(a)
        if e:
            rep['end'] = {'result': BENCH_NAME.get(e['a'], '?'), 'phases_passed': e['b'], 'ms': e['c'],
                          'attempts': e['d']}
        pts = [(byp[k][0]['call_bytes'], byp[k][1]['median_us']) for k in SWEEP_PHASES
               if k in byp and byp[k][1].get('median_us') is not None]
        f = fit(pts)
        a_us = 0.0
        if f:
            a_us = max(0.0, f[0])
            rep['fit'] = {'overhead_us': round(f[0], 1), 'stream_mbps': round(f[1], 2) if f[1] != float('inf') else None,
                          'points': len(pts)}
            preds = []
            for nm, size, ph in (('2 MiB call', 2 << 20, None), ('1080p frame record', FRAME_1080, 7),
                                 ('4K frame record', FRAME_4K, 8)):
                d = {'name': nm, 'bytes': size, 'predicted_mbps': round(size / (f[0] + size / f[1]), 2)}
                if ph in byp and byp[ph][1]['write_us']:
                    d['measured_mbps'] = byp[ph][1]['mbps']
                preds.append(d)
            rep['predictions'] = preds
        sustain = byp.get(SUSTAIN_PHASE)
        verdicts = []
        for name, frame, fps, key, ph in TARGETS:
            need = frame * fps / 1e6 / ratio
            rows = []
            if ph in byp and byp[ph][0]['times']:
                t = byp[ph][0]['times']
                service = [min(a_us, x) + (x - min(a_us, x)) / ratio for x in t]
                rate = len(t) * (frame / ratio) / sum(service) if sum(service) else 0.0
                n, worst, dropped = fifo(service, fps, slots[key])
                rows.append({'source': 'phase %d whole-frame calls' % ph, 'rate_mbps': round(rate, 2)})
                rows[-1].update(frames=n, worst=worst, dropped=dropped)
            if sustain and sustain[0]['times']:
                calls = [(sustain[0]['call_bytes'], x) for x in sustain[0]['times']]
                rate = sustain[1]['mbps']
                n, worst, dropped = fifo(stream_service(calls, int(frame / ratio)), fps, slots[key])
                rows.append({'source': 'phase 6 sustained stream', 'rate_mbps': rate, 'frames': n, 'worst': worst,
                             'dropped': dropped})
            for i, row in enumerate(rows):
                row.update(target=name, frame_bytes=frame, fps=round(fps, 3), need_mbps=round(need, 2),
                           have=round(row['rate_mbps'] / need, 3) if need else None, slots=slots[key],
                           verdict=verdict(row['rate_mbps'], need, row['dropped']), primary=(i == 0))
                verdicts.append(row)
        rep['verdicts'] = verdicts
        order = {'GO': 0, 'MARGINAL': 1, 'NO-GO': 2}
        for name, *_ in TARGETS:
            vs = [v for v in verdicts if v['target'] == name]
            if len(vs) == 2 and order[vs[1]['verdict']] > order[vs[0]['verdict']]:
                rep['notes'].append('%s: the sustained-stream replay is worse (%s) than the whole-frame calls (%s): '
                                    'stalls the short whole-frame phase did not show' % (name, vs[1]['verdict'],
                                                                                        vs[0]['verdict']))
        if sustain and sustain[1]['bytes'] < LONG_RUN_BYTES:
            rep['notes'].append('short run: %d MB sustained is inside a card write cache; confirm with a long run'
                                % (sustain[1]['bytes'] // 1000000))
        if any(v['source'].startswith('phase') and 'whole' in v['source'] for v in verdicts):
            rep['notes'].append('whole-frame simulations cover only the 30 (1080p) / 8 (4K) measured calls')
        if ratio != 1.0:
            rep['notes'].append('ratio %.2f: whole-frame calls modeled as a + (t - a) / ratio, a = %.0f us' % (ratio, a_us))
        out.append(rep)
    return out


# ---- top level -------------------------------------------------------------------------------------------
def decode(data, ratio=1.0, slots=None):
    data = bytes(data)
    r = {'file_bytes': len(data), 'problems': [], 'notes': [], 'header': {}, 'records': [], 'counts': {},
         'tables': {}, 'events': [], 'snapshots': [], 'samples': [], 'index': [], 'bytes': [], 'bench': [],
         'crops': [], 'frames': [], 'unknown': [], 'partial_record': None, '_warned': set()}
    h = decode_header(data, r)
    walk(data, h, r)
    r['clips'] = summarize_clips(r)
    r['bench_report'] = bench_report(r['bench'], r['events'], ratio, slots)
    r['snap_checks'] = [snap_checks(s) for s in r['snapshots']]
    check_counts(h, r)
    del r['_warned']
    return r


def snap_checks(s):
    v = s['view']
    out = {'i': s['i'], 'reason': s['reason_name'], 'clip': s['clip'], 'ms': s['ms'], 'expect': []}
    for a, (text, expect) in LABELS.items():
        if expect is not None and a in v:
            out['expect'].append({'address': hx(a), 'label': text, 'value': hx(v[a]), 'expected': hx(expect),
                                  'ok': v[a] == expect})
    e = v.get(A['RVP_L1'] + 4 * 0x200)
    if e is not None:
        out['l1_0x200'] = {'value': hx(e), 'text': l1_text(e, 0x200), 'module_mmio_ok': mmio_ok(e)}
    sec = []
    for s0 in range(SLOT0 >> 20, (SLOT0 >> 20) + 9):
        e = v.get(A['RVP_L1'] + 4 * s0)
        if e is not None:
            sec.append(identity_ok(e, s0))
    if sec:
        out['slot_sections_identity'] = '%d of %d logged sections identity normal memory' % (sum(sec), len(sec))
    for k, a in (('mode_byte', A['RVP_MODEB']), ('lease_record', A['RVP_LAYOUT0'] + 8), ('movie', A['RVP_MOVIE']),
                 ('sensor', A['RVP_SENSOR'])):
        if a in v:
            out[k] = hx(v[a])
    return out


def check_counts(h, r):
    c = r['counts']
    for key, rec, exact in (('samples', 'SAMPLE', True), ('byte_samples', 'BYTES', True), ('snaps', 'SNAP', True),
                            ('index_events', 'INDEX', False), ('events', 'EVENT', False)):
        if key in h:
            n = c.get(rec, 0)
            if (n != h[key]) if exact else (n > h[key]):
                r['notes'].append('header %s %d, %d %s records in the file' % (key, h[key], n, rec))
    if 'records' in h and h['records'] != len(r['records']):
        r['notes'].append('header records %d, %d walked' % (h['records'], len(r['records'])))
    if 'crops' in h:
        kept = sum(1 for x in r['crops'] if x['result'] == CROP_RESULTS['RVP_C_KEPT'])
        if kept != h['crops']:
            r['notes'].append('header crops %d, %d KEPT crop records' % (h['crops'], kept))
    hd = r['header']
    if 'raw_frames' in hd:
        if hd['raw_frames'] != c.get('FRAME', 0):
            r['notes'].append('header raw_frames %d, %d FRAME records' % (hd['raw_frames'], c.get('FRAME', 0)))
        named = sum(1 for e in r['events'] if e['kind_name'] == 'RAW_OPEN' and e['b'])
        if hd['raw_clips'] != named:
            r['notes'].append('header raw_clips %d, %d RAW_OPEN events with a file number' % (hd['raw_clips'], named))
        for key, flag in (('raw_torn', 'TORN'), ('raw_late', 'LATE')):
            n = sum(1 for f in r['frames'] if flag in f['flag_names'])
            if hd[key] != n:
                r['notes'].append('header %s %d, %d FRAME records flagged %s' % (key, hd[key], n, flag))


def menu_status_text(s):
    """z7_rvm_menu: 0 once the Movie shooting menu row is published, else the
    check that failed (raw_movie_menu.h rvm_prepare)."""
    return 'menu row published' if s == 0 else 'menu row not published (status %d)' % s


def event_text(e, file_index=0):
    k, a, b, c, d = e['kind_name'], e['a'], e['b'], e['c'], e['d']
    if k == 'TRIGGER':
        return 'trigger file A:\\Z7RVB.RUN %s' % ('present: benchmark armed' if a else 'absent')
    if k == 'BENCH_START':
        return 'benchmark attempt %d announced, state %s' % (a, state_text(b))
    if k == 'BENCH_END':
        return 'benchmark ended: %s, %d phases passed, %d ms, attempts %d' % (BENCH_NAME.get(a, a), b, c, d)
    if k == 'TRIGGER_DELETE':
        return 'trigger file delete returned 0x%08x' % a
    if k == 'MOVIE':
        return 'movie mode %s, state %s, sensor %d%s, mode byte 0x%08x' % (
            'on' if a else 'off', state_text(b), c, ' (%s)' % SENSOR_SEEN[c] if c in SENSOR_SEEN else '', d)
    if k == 'REC_START':
        return 'clip %d start, state %s, progress %d ms, sensor %d%s' % (
            a, state_text(b), c, d, ' (%s)' % SENSOR_SEEN[d] if d in SENSOR_SEEN else '')
    if k == 'REC_END':
        return 'clip %d end: %s, %d ms, %d index changes' % (a, END_NAME.get(b, b), c, d)
    if k == 'NO_MMIO':
        return 'clip %d: L1[0x200] 0x%08x (%s): frame source not read' % (a, b, l1_text(b, 0x200))
    if k == 'CROP_FILE':
        return 'crop %d file Z7RC%d%d.RAW: %s, %d bytes, %d us' % (
            a, file_index, a, 'written' if b == 0 else 'error 0x%08x%s' % (b, ' (%s)' % PUT_NAME[b] if b in PUT_NAME
                                                                         else ''), c, d)
    if k == 'CROP_WAIT':
        return 'crop %d: card busy before create, nothing made; wait %d (given up at 3)' % (a, b)
    if k == 'CROP_SKIP':
        return 'crop %d: Z7RC%d%d.RAW exists, not written' % (a, file_index, a)
    if k == 'LEFTOVER':
        return 'leftover A:\\Z7RVB%d.DAT %s' % (a, 'not deleted: card busy' if b == NOT_DELETED else
                                                'deleted, result 0x%08x' % b)
    if k == 'GATED':
        return 'clip not probed: %s' % state_text(a)
    if k == 'PSTOP':
        return ('clip %d: stop-pending word 0xA261D6F0 = 0x%08x at start (frame registers read only while it holds '
                'this value)' % (a, b))
    if k == 'RAW_OPEN':
        what = RO_TEXT.get(c, 'result %d' % c)
        name = ' %s' % rf_name(file_index, b) if b else ''
        if c == RAW_OPEN_RESULTS['RVP_RO_OK']:
            return 'clip %d RAW file%s opened: frame period at least %d us (%.2f fps or less)' % (
                a, name, d, 1e6 / d if d else 0.0)
        detail = {RAW_OPEN_RESULTS['RVP_RO_RATE']: 'period lower bound %d us' % d,
                  RAW_OPEN_RESULTS['RVP_RO_MEDIA']: 'ops table 0x%08x' % d,
                  RAW_OPEN_RESULTS['RVP_RO_LOG']: 'data_used %d' % d,
                  RAW_OPEN_RESULTS['RVP_RO_GEOM']: 'bank 0x%08x' % d,
                  RAW_OPEN_RESULTS['RVP_RO_CREATE']: 'create returned 0x%08x' % d,
                  RAW_OPEN_RESULTS['RVP_RO_HEAD']: 'write returned 0x%08x' % d,
                  RAW_OPEN_RESULTS['RVP_RO_GATE']: 'after the create: file closed empty' if d else 'before the create',
                  RAW_OPEN_RESULTS['RVP_RO_OFF']: menu_status_text(d)
                  }.get(c, 'detail 0x%08x' % d)
        return 'clip %d RAW file%s: %s %s (%s)' % (a, name, RO_NAME.get(c, '?'), what, detail)
    if k == 'RAW_CLOSE':
        return 'RAW file closed: %s (%s), %d frames, close %s, fd 0x%08x' % (
            RC_NAME.get(a, a), RC_TEXT.get(a, '?'), b, 'ok' if c == 0 else 'FAILED 0x%08x' % c, d)
    if k == 'CPU':
        return 'CPSR at the first worker tick %s' % cpsr_text(a)
    if k == 'RAW_SETTING':
        if a == 1:
            return 'RAW movie recording read: A:\\Z7RAW.ON %s, setting %s, %s' % (
                'present' if b else 'absent', 'ON' if c else 'OFF', menu_status_text(d))
        if a == 2:
            return 'RAW movie recording saved %s: %s, %d toggles' % (
                'ON (A:\\Z7RAW.ON written)' if b else 'OFF (A:\\Z7RAW.ON deleted)',
                'ok' if c == 0 else 'error 0x%08x%s' % (c, ' (%s)' % PUT_NAME[c] if c in PUT_NAME else ''), d)
    return 'kind %d: 0x%08x 0x%08x 0x%08x 0x%08x' % (e['kind'], a, b, c, d)


# ---- report ------------------------------------------------------------------------------------------------
def report(r, out=sys.stdout, all_snaps=False, all_samples=False):
    def p(*a):
        print(*a, file=out)
    h = r['header']
    fi = h.get('file_index', 0) or 0
    p('Z7 RAW probe log: %d bytes' % r['file_bytes'])
    p('\n== header ==')
    if not h:
        p('  (no header)')
    keys = [k for k in HEADER_WORDS if k in h]
    for i in range(0, len(keys), 4):
        p('  ' + '  '.join('%s=%s' % (k, hx(h[k]) if k in ('magic', 'flags', 'l1_mmio', 'trigger_delete')
                                       else h[k]) for k in keys[i:i + 4]))
    if 'flags_names' in h:
        p('  flags: %s' % (' '.join(h['flags_names']) or '-'))
    if 'file_name' in h:
        p('  file: %s (file_index %d)   boot_us %d   now_us %d' % (h['file_name'], fi, h.get('boot_us', 0),
                                                                    h.get('now_us', 0)))
    if 'bench_result_name' in h:
        p('  benchmark: %s after %d attempt(s), %d phases passed, %d ms; bank map identity: %s' % (
            h['bench_result_name'], h.get('bench_attempts', 0), h.get('bench_phases', 0), h.get('bench_ms', 0),
            h.get('bank_map_ok')))
    if 'l1_mmio_text' in h:
        p('  L1[0x200] (MMIO section): %s' % h['l1_mmio_text'])
    if 'cpsr_text' in h:
        p('  CPSR at the first worker tick: %s' % h['cpsr_text'])
    if 'raw_clips' in h:
        p('  RAW recorder: %d file(s) named, %d frames written, %d dropped, %d TORN, %d LATE, %d errors, longest '
          'write %d us' % (h['raw_clips'], h['raw_frames'], h['raw_dropped'], h['raw_torn'], h['raw_late'],
                           h['raw_errors'], h['raw_max_write_us']))
    if r['problems']:
        p('\n== problems (%d) ==' % len(r['problems']))
        for x in r['problems']:
            p('  ! ' + x)
    if r['notes']:
        p('\n== notes ==')
        for x in r['notes']:
            p('  - ' + x)
    p('\n== records ==')
    p('  ' + '  '.join('%s %d' % kv for kv in sorted(r['counts'].items())) + '   (data walked to file offset 0x%x)'
      % r.get('data_end', 0))

    p('\n== events (time order) ==')
    for e in sorted(r['events'], key=lambda e: (e['ms'], e['i'])):
        p('  %9d ms  %-14s %s' % (e['ms'], e['kind_name'], event_text(e, fi)))

    p('\n== tables ==')
    for tid in sorted(r['tables']):
        t = r['tables'][tid]
        same = t == mirror(r).get(tid)
        p('  %s table: %d addresses (%s the decoder mirror of raw_probe.h)' % (TABLE_NAME.get(tid, tid), len(t),
                                                                               'matches' if same else 'DIFFERS from'))
        runs = []
        for a in t:
            if runs and a == runs[-1][0] + 4 * runs[-1][1]:
                runs[-1][1] += 1
            else:
                runs.append([a, 1])
        for a, n in runs:
            p('    0x%08x x%-3d %s' % (a, n, label(a)))

    p('\n== snapshots ==')
    prev = None
    for s, chk in zip(r['snapshots'], r['snap_checks']):
        p('  -- snapshot %s (record %d, %d ms, us %d, clip %d) --' % (s['reason_name'], s['i'], s['ms'], s['us'],
                                                                      s['clip']))
        for x in chk['expect']:
            p('    %s %s = %s (expect %s) %s' % (x['address'], x['label'], x['value'], x['expected'],
                                                'ok' if x['ok'] else 'DIFFERS'))
        if 'l1_0x200' in chk:
            q = chk['l1_0x200']
            p('    L1[0x200] = %s: %s; module MMIO check %s' % (q['value'], q['text'],
                                                               'passes' if q['module_mmio_ok'] else 'FAILS'))
        if 'slot_sections_identity' in chk:
            p('    slot region L1[0x44c..0x454]: ' + chk['slot_sections_identity'])
        full = all_snaps or prev is None
        p('    %s' % ('all words:' if full else 'changed since the previous snapshot:'))
        n = 0
        for a, v in s['view'].items():
            if full or prev.get(a) != v:
                extra = ''
                for sec in (0x200,) + tuple(range(SLOT0 >> 20, (SLOT0 >> 20) + 9)):
                    if a == A['RVP_L1'] + 4 * sec:
                        extra = '  [%s]' % l1_text(v, sec)
                old = '' if full or prev is None else '  (was 0x%08x)' % prev.get(a, 0)
                p('      0x%08x = 0x%08x  %s%s%s' % (a, v, label(a), old, extra))
                n += 1
        if not n:
            p('      (none)')
        prev = s['view']

    p('\n== clips ==')
    if not r['clips']:
        p('  (no clips)')
    for c in r['clips']:
        report_clip(c, r, p, all_samples)

    p('\n== benchmark ==')
    if not r['bench_report']:
        p('  (no BENCH records)')
    for b in r['bench_report']:
        report_bench(b, p)

    p('\n== crop records ==')
    if not r['crops']:
        p('  (none)')
    for x in r['crops']:
        p('  %8d ms clip %d try %d: %s  bank %d 0x%08x  src %dx%d stride %d  crop %dx%d at (%d,%d)  copy %d us '
          '(%s)  index %d->%s  bank now 0x%08x stride now %d  sensor %d type 0x%08x progress %d%s' % (
              x['ms'], x['clip'], x['tries'], x['result_name'], x['bank'], x['bank_address'], x['src_w'], x['src_h'],
              x['stride'], x['crop_w'], x['crop_h'], x['x0'], x['y0'], x['copy_us'], span_text(x['span_us']),
              x['index_before'],
              '-' if x['index_after'] == M32 else x['index_after'], x['bank_now'], x['stride_now'], x['sensor_mode'],
              x['type_word'], x['progress_ms'],
              '  -> file Z7RC%d%d.RAW' % (fi, x['crop_number']) if 'crop_number' in x else ''))
    if r['problems']:
        p('\n%d problem(s); see the problems section above.' % len(r['problems']))


def span_text(us):
    """CROP w[22]; builds before 82cf0af leave it 0."""
    return 'span %d us' % us if us else 'span not logged'


def report_clip(c, r, p, all_samples):
    p('  -- clip %d --' % c['clip'])
    if 'start_ms' in c:
        p('    start %d ms, state %s, progress %d, sensor %d' % (c['start_ms'], c['start_state'], c['start_progress'],
                                                              c['start_sensor']))
    if 'end_ms' in c:
        p('    end %d ms: %s after %d ms, %d index changes' % (c['end_ms'], c['end_reason'], c['duration_ms'],
                                                              c['changes']))
    if 'no_mmio' in c:
        p('    NO MMIO: ' + c['no_mmio'])
    if 'pstop_start' in c:
        p('    stop-pending word: %s at start%s%s' % (
            c['pstop_start'], ', %s at the REC_END snapshot (%s)' % (
                c['pstop_end'], 'changed: stop requested; no frame registers read after that' if c['pstop_changed']
                else 'unchanged') if 'pstop_end' in c else '',
            '  ! %d samples read with a different value' % c['pstop_odd_samples'] if 'pstop_odd_samples' in c
            else ''))
    if 'no_frame_reads' in c:
        p('    ' + c['no_frame_reads'])
    p('    samples: %d%s%s' % (c['samples'], ' over %.3f s' % c['sample_span_s'] if 'sample_span_s' in c else '',
                            ', plus %d skipped (all 0xFFFFFFFF: recording ended between the two checks, no '
                            'registers read)' % c['skipped_samples'] if c['skipped_samples'] else ''))
    for g in c.get('geometry', []):
        p('      x%-4d format %s  %sx%s (low halves %s/%s)  control %s  PREVIEW stride %s%s  PRIMARY stride %s%s  '
          '(formula %s)' % (g['count'], g['format'], g['width'], g['height'], g['w_low'], g['h_low'], g['control'],
                            g['prev_stride'], '' if g['prev_stride_ok'] else ' (!)', g['prim_stride'],
                            '' if g['prim_stride_ok'] else ' (!)', g['stride_formula']))
    for ch, nm in (('prev', 'PREVIEW'), ('prim', 'PRIMARY')):
        for b in c.get(ch + '_banks', []):
            p('      %s banks x%d: %s' % (nm, b['count'], b['text']))
            if 'banks' in b:
                p('        %s  (%s)' % (' '.join(b['banks']), ', '.join(b['slots'])))
        if ch + '_status' in c:
            p('      %s status %s  index %s  select %s  cursor %s' % (nm, c[ch + '_status'], c[ch + '_index'],
                                                                     c[ch + '_select'], c[ch + '_cursor_rel']))
    for m in c.get('module_check', []):
        p('      module frame check x%d: %s' % (m['count'], ', '.join(m['refusals'])))
    for key in ('irq', 'irq2', 'mask', 'mask2', 'phase', 'mphase', 'type', 'sensor', 'pstop', 'nef', 'nefq'):
        if key in c:
            p('      %-6s %s' % (key, c[key]))
    if 'progress_ms' in c:
        p('      progress %d -> %d ms' % c['progress_ms'])
    rows = [s for s in r['samples'] if s['clip'] == c['clip'] and not s.get('skipped')]
    show = rows if all_samples else rows[:3] + (rows[-1:] if len(rows) > 3 else [])
    for s in show:
        f = frame_regs(s['view'])
        q = f['prev']
        p('      sample %7d ms us %10d: %sx%s fmt %s ctl %s  PREV stride %s st %s idx %s addr %s cur %s  IRQ %s' % (
            s['ms'], s['us'], f['width'], f['height'], f['format'], f['control'], q['stride'], q['status'], q['index'],
            hx(q['address']), hx(q['cursor']), hx(f['irq'])))
    if len(rows) > len(show):
        p('      (%d more samples; --samples prints all)' % (len(rows) - len(show)))
    x = c['index']
    p('    INDEX events: %d' % x['events'])
    if 'interval_us' in x:
        iv = x['interval_us']
        p('      interval us: min %d median %s mean %s p95 %d max %d  ->  %s fps (median), %s fps (mean), nearest %s'
          % (iv['min'], iv['median'], iv['mean'], iv['p95'], iv['max'], x['fps_median'], x['fps_mean'],
             x['nearest_rate']))
        p('      skips (flag 1) %d, gaps > 1.5x median %d, < 0.5x median %d, span %.3f s' % (
            x['skips'], x['long_gaps'], x['short_gaps'], x['duration_s']))
        p('      transitions %s  primary-now %s  status %s' % (x['transitions'], x['primary_minus_now'], x['status']))
        p('      cursor %s  address %s' % (x['cursor_rel'], x['address_rel']))
        for sk in x['skip_list']:
            p('      skip at %d ms: %d -> %d' % (sk['ms'], sk['prev'], sk['now']))
    y = c['bytes']
    p('    BYTES samples: %d' % y['samples'])
    if y['samples']:
        p('      all-zero %d, same as previous %d; mean by (row parity, column parity) %s%s' % (
            y['zero_samples'], y['repeated_samples'], y['means'], '' if y['col_known'] else ' (column unknown)'))
        if 'cfa_hint' in y:
            p('      ' + y['cfa_hint'])
        for row in y['rows'][:6]:
            p('      %7d ms bank %d row %d (%s) col %s: min %d max %d mean even/odd col %.1f/%.1f first %s' % (
                row['ms'], row['bank'], row['row'], 'odd' if row['row_parity'] else 'even', row['col'], row['min'],
                row['max'], row['mean_even_col'], row['mean_odd_col'], row['first']))
    for cr in c['crops']:
        p('    crop try %d: %s, %dx%d at (%d,%d), CFA shift (y0&1, x0&1) = %s, copy %d us%s, index change to copy '
          'end: %s%s' % (
            cr['tries'], cr['result_name'], cr['crop_w'], cr['crop_h'], cr['x0'], cr['y0'], cr['cfa_shift'],
            cr['copy_us'], ' = %.3f frame intervals' % cr['copy_frames'] if 'copy_frames' in cr else '',
            span_text(cr['span_us']),
            '  ! ' + cr['warning'] if 'warning' in cr else ''))
    if c['snaps']:
        p('    snapshots: %s' % ', '.join('%s at %d ms' % s for s in c['snaps']))
    q = c.get('movq')
    if q:
        p('    Nikon movie chunk queue over %d samples: video chunk in flight %s of samples, audio %s; changing queue '
          'words %s' % (q['samples'], q.get('video_in_flight'), q.get('audio_in_flight'),
                        ', '.join('+0x%02x %d..%d (%d values)' % (w['offset'], w['min'], w['max'], w['distinct'])
                                  for w in q['changing_words']) or 'none'))
    report_raw(c.get('raw'), p)


def report_raw(x, p):
    if not x:
        return
    p('    RAW recorder:')
    for o in x['opens']:
        p('      %7d ms open %s%s: %s (detail %d)' % (o['ms'], o['result'], ' ' + o['file'] if o['file'] else '',
                                                    o['text'], o['detail']))
    for cl in x['closes']:
        p('      %7d ms close %s (%s): %d frames, close result 0x%08x' % (cl['ms'], cl['reason'], cl['text'],
                                                                         cl['frames'], cl['close_result']))
    if x['frames']:
        p('      %d frames in %s, %d bytes; %d trusted, %d short, %d write errors; flags %s%s' % (
            x['frames'], x.get('file', '?'), x['bytes_written'], x['trusted'], x['short'], x['errors'],
            x['flags'] or 'none', '' if x['ordinals_ok'] else '  ! ordinals out of order'))
        if x['untrusted_ordinals']:
            p('      untrusted ordinals (TORN/LATE/ENDED/short/error): %s' % x['untrusted_ordinals'])
        wu = x['write_us']
        p('      write us: min %d median %s mean %s p95 %d max %d  ->  %s MB/s (median call), %s MB/s (all calls)' % (
            wu['min'], wu['median'], wu['mean'], wu['p95'], wu['max'], x['write_mbps_median'], x['write_mbps_mean']))
        if 'interval_us' in x:
            iv = x['interval_us']
            p('      frame interval us: min %d median %s p95 %d max %d -> %s fps (nearest %s), stream needs %s MB/s, '
              'card busy %.1f%% of the time' % (iv['min'], iv['median'], iv['p95'], iv['max'], x['fps'],
                                                  x['nearest_rate'], x.get('need_mbps'), 100 * x.get('write_duty', 0)))
        if 'missing' in x:
            p('      %d of %d frames over %.3f s written; %d missing%s' % (
                x['frames'], x['expected'], x['span_s'], x['missing'],
                ' (after ordinals %s)' % ', '.join('%d: %d' % (m['after_ordinal'], m['missing'])
                                                   for m in x['missing_at']) if x['missing_at'] else ''))
        if 'poll_gap_us' in x:
            p('      poll gap before a change: median %s us, max %d us' % (x['poll_gap_us']['median'],
                                                                         x['poll_gap_us']['max']))
        p('      BYTES samples of written banks: %d (check them against the file: z7_raw_rec_to_dng.py --log)' %
          len(x['byte_checks']))
    for msg in x['problems']:
        p('      ! ' + msg)


def report_bench(b, p):
    p('  -- attempt %s --' % b['attempt'])
    if 'end' in b:
        e = b['end']
        p('    ended %s, %d phases passed, %d ms' % (e['result'], e['phases_passed'], e['ms']))
    p('    %-2s %-10s %9s %9s %10s %8s | %7s %8s %8s %8s %8s | %6s %6s %6s  %s' % (
        'ph', 'name', 'call_B', 'done/plan', 'bytes', 'MB/s', 'min_us', 'med_us', 'p95_us', 'p99_us', 'max_us',
        'create', 'close', 'delete', 'result'))
    for q in b['phases']:
        p('    %-2d %-10s %9d %4d/%-4d %10d %8.1f | %7s %8s %8s %8s %8s | %6d %6d %6d  %s%s%s' % (
            q['phase'], q['name'], q['call_bytes'], q['calls_done'], q['calls'], q['bytes'], q['mbps'],
            q.get('min_us', '-'), q.get('median_us', '-'), q.get('p95_us', '-'), q.get('p99_us', '-'),
            q.get('max_us', '-'), q['create_us'], q['close_us'], q['delete_us'], q['result'],
            ('  fail %s' % q['fail']) if 'fail' in q else '', ('  ' + q['note']) if 'note' in q else ''))
        if 'left_on_card' in q:
            p('       ' + q['left_on_card'])
    clk = [(q['phase'], q['us_per_ms'], q.get('wall_mbps')) for q in b['phases'] if q.get('us_per_ms')]
    if clk:
        p('    clock check (us per ms, ~1000 expected) and wall MB/s incl. create/close/delete: %s' % ', '.join(
            'ph%d %.1f/%s' % c for c in clk))
    if 'fit' in b:
        f = b['fit']
        p('    call-size fit (phases 1-5, median per call): overhead %.0f us, streaming %s MB/s (card rated %.0f)' % (
            f['overhead_us'], f['stream_mbps'], CARD_RATED_WRITE))
        for d in b['predictions']:
            p('      one-call write of %9d B (%s): predicted %.1f MB/s%s' % (
                d['bytes'], d['name'], d['predicted_mbps'],
                ', measured %.1f MB/s' % d['measured_mbps'] if 'measured_mbps' in d else ''))
    else:
        p('    call-size fit: not enough sweep phases')
    p('    verdicts (compression ratio %.2f, GO needs %.2fx and need <= %.0f MB/s; slots 1080p %d, 4K %d):' % (
        b['ratio'], GO_MARGIN, CARD_RATED_WRITE / GO_MARGIN, b['slots']['1080'], b['slots']['4k']))
    for v in b['verdicts']:
        p('    %s %-12s need %6.1f MB/s  have %6.1f MB/s %5.2fx  sim %3d frames, max %d of %d slots, dropped %-3d '
          '-> %-8s (%s)' % ('*' if v['primary'] else ' ', v['target'], v['need_mbps'], v['rate_mbps'], v['have'],
                            v['frames'], v['worst'], v['slots'], v['dropped'], v['verdict'], v['source']))
    if not b['verdicts']:
        p('    (no sustained or whole-frame phase: no verdict)')
    else:
        p('    (* = primary: measured whole-frame calls when present)')
    for n in b['notes']:
        p('    note: ' + n)


def jsonable(x):
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items() if k != 'view'}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, (bytes, bytearray)):
        return x.hex()
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, set):
        return sorted(jsonable(v) for v in x)
    return x


def to_json(r):
    j = jsonable(r)
    j['records'] = [{k: rec[k] for k in ('i', 'offset', 'type', 'type_name', 'words', 'ms')} for rec in r['records']]
    j['labels'] = {hx(a): t for a, (t, _) in LABELS.items()}
    j['tables'] = {TABLE_NAME.get(k, str(k)): [hx(a) for a in v] for k, v in r['tables'].items()}
    for key in ('snapshots', 'samples'):
        for s_out, s_in in zip(j[key], r[key]):
            s_out['values'] = {hx(a): v for a, v in s_in['view'].items()}
    for s_out, s_in in zip(j['samples'], r['samples']):
        s_out['frame_regs'] = jsonable(frame_regs(s_in['view']))
    return j


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('log', type=Path, help='Z7RVP.DAT (or Z7RVPn.DAT)')
    ap.add_argument('--json', type=Path, help='write everything machine-readable here')
    ap.add_argument('--ratio', type=float, default=1.0, help='expected lossless compression ratio (default 1.0)')
    ap.add_argument('--slots-1080', type=int, default=3, help='frame slots for 1080p in the FIFO simulation')
    ap.add_argument('--slots-4k', type=int, default=2, help='frame slots for 4K in the FIFO simulation')
    ap.add_argument('--all-snaps', action='store_true', help='print every snapshot in full (default: changes)')
    ap.add_argument('--samples', action='store_true', help='print every SAMPLE record')
    a = ap.parse_args(argv)
    if a.ratio <= 0:
        ap.error('--ratio must be positive')
    try:
        data = a.log.read_bytes()
    except OSError as e:
        print('cannot read %s: %s' % (a.log, e), file=sys.stderr)
        return 1
    r = decode(data, a.ratio, {'1080': a.slots_1080, '4k': a.slots_4k})
    report(r, sys.stdout, a.all_snaps, a.samples)
    if a.json:
        a.json.write_text(json.dumps(to_json(r), indent=1), encoding='utf-8')
        print('\nJSON: %s' % a.json)
    return 0


if __name__ == '__main__':
    sys.exit(main())
