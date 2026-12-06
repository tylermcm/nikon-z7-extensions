"""RAW video probe step 1 (plugins/raw_probe.h): offline audit (MIT).

Runs the compiled --raw-probe module on the real stock C 3.80 MAIN image under
Unicorn with the trap-fire fixture (audit_z7_trap_fire.FireUnit) and drives the
real worker hook z7_tl_combined_worker (z7_tl_worker, persistence_worker, then
z7_rvp_worker) once per fake second, as tools/audit_z7_vr_motion.py does for
the motion logger. Supplied: the millisecond clock 0x101F50CD and microsecond
time 0x101B329D (one fake microsecond counter), the delay 0x1017081F (advances
it, runs the scenario timeline and the sensor model), the card file calls
(open finds existing files; create, write, close, delete; writes take time at a
modeled card speed; faults injected on request), clean 0x101E9F39 and
invalidate 0x101E9F77 (recorded, line ranges as the stock helpers compute
them), heap alloc 0x1016FE39 / free 0x1016FE4B (one region with guard bytes).

Sensor model: the frame source MMIO (status 0x20068210/230, GEOMETRY
0x20069500, PRIMARY 0x20069800, PREVIEW 0x20069A00) is RAM written by the model
at every delay and tick: format 2, control 2, w<<16, h<<16, stride
(w*3/2+15)&~15, eight bank registers = the four slots 0x44C00000 + k*0x220D000
repeated, status 3, index cycling 0..3 every 33.3 ms (or 16.7 ms), address and
cursor. 1080p 2070x1166 stride 3120; 4K 3826x2158 stride 5744. The slot region
is mapped and every word of a bank holds its own address. The page table at
0xA2A04000 maps sections 0x44C..0x4D4 as identity normal memory
((s<<20)|0x14426) and section 0x200 as a device section. A clip is the movie
byte 0xA201D510 = 1, then the phase byte 0xA18152DC = 1, at stop 3 for 1 s,
then 0. The sensor writes bank i while the index is i. Nikon's stop-pending
word 0xA261D6F0 is RAM the scenarios set (0 unless a case changes it); an MMIO
read is allowed only while it is 0 (raw_probe.h at commit 4ef34f8).

IRQ windows: the worker is entered in SVC mode with CPSR.I clear (Unicorn
starts with it set; then every cpsie would be skipped). Code hooks on each
cpsid/cpsie and on each join after an irq_on track the IRQ-off windows; every
MMIO read must happen with CPSR.I set inside a window, no native call or base
worker step may run inside one, and CPSR.I is back to its entry value when
the worker returns. One scenario enters with CPSR.I already set (the bmi
skip path). The static part walks every path from each cpsid in the binary.

Every module->Nikon call is attributed to the module function it came from
(code hooks on each module instruction that can leave module code). Memory
hooks: Nikon RAM reads outside the documented words, every MMIO read, every
read of the slot region, writes outside the stack, the module and the heap
region (heap stores are checked with guard bytes and a hash after free). The
'hook neutrality' scenario shows the hook layouts change nothing. Checks are
numbered as the audit brief (1 firmware check .. 11 bytes samples), plus a
no-.BIN-name check, the IRQ-window checks and negative tests that make each
checker fail on purpose. No camera, card or chip access.
"""
import argparse
import bisect
import copy
import gc
import hashlib
import json
import re
import struct
import sys
import time
import traceback
from array import array
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_MAIN = Path(r'C:\Users\Tyler\Documents\WonderLanternZ7')
if (_HERE / 'audit_z7_trap_fire.py').exists():                  # copied into tools/
    ROOT = _HERE.parent
    IN_TOOLS = True
else:                                                            # run from the scratch folder
    ROOT = _MAIN
    IN_TOOLS = False
    sys.path.insert(0, str(ROOT / 'tools'))

import capstone
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP)

from audit_z7_capture_admission import BASE as ROM, STACK, STOP
from audit_z7_trap_fire import BASE, FireUnit

EXPECT_SHA = 'cfd5be9e8d3e19de300297cd1b1d77283091752674073015bc56125caa6ec739'
if IN_TOOLS or not (_HERE / 'build-cfd5be9e').exists():
    BUILD = ROOT / '.private/builds/20261206-raw-probe-01/raw-probe'
    OUT = ROOT / '.private/builds/20261206-raw-probe-01/checks/raw-probe-audit.json'
    SOURCE = ROOT / 'z7-native-modules/plugins/raw_probe.h'
else:                                          # the scratch copy pins the build and its source (commit 4ef34f8)
    BUILD = _HERE / 'build-cfd5be9e'
    OUT = _HERE / 'raw-probe-audit.json'
    SOURCE = _HERE / 'raw_probe.4ef34f8.h'
STOCK = ROOT / '.private/builds/20261020-laptop-01/stock-main.bin'

# ---------------------------------------------------------------- addresses (raw_probe.h)
HALF, FULL, CAPTURE, SLOTW = 0xa18b89e0, 0xa18b89e4, 0xa18b83c0, 0xa238bb28
MOVIE, PHASE, MPHASE = 0xa201d510, 0xa18152dc, 0xa18152e8
IRQ, IRQ2, GEOM, PRIM, PREV = 0x20068210, 0x20068230, 0x20069500, 0x20069800, 0x20069a00
MASK, MASK2, CBTAB, VSLOT = 0xa1806848, 0xa180684c, 0xa1806810, 0xa29f8b58
CONFIG, PCONFIG, PSTOP, L1 = 0xa261e594, 0xa261e550, 0xa261d6f0, 0xa2a04000
TYPE, SENSOR, PROGRESS, MODEB = 0xa188d630, 0xa18fa624, 0xa1f7128c, 0xa261e83c
POOLS, POOLBASE, HEAPS = 0xa1f1d98c, 0xa261e6fc, 0xa1f92d0c
LAYOUT0, LAYOUT1, FPS0, FPS1 = 0xa18d1f28, 0xa18d2028, 0xa1f71bb4, 0xa1f71d80
NEF, NEFQ, MEDIA, VOLS = 0xa180b700, 0xa1d885b8, 0xa18016dc, 0xa29e0f80
SLOT0, SLOT_STRIDE, NSLOT = 0x44c00000, 0x220d000, 4
SLOT_END = SLOT0 + NSLOT * SLOT_STRIDE
MMIO_LO, MMIO_HI = 0x20068000, 0x2006a000
HEAP_LO, HEAP_HI = 0xa3800000, 0xa3a10000           # the fake heap region (guards around the one allocation)
HEAP_PTR = HEAP_LO + 0x8048                          # deliberately not 64-aligned
MMIO_ENTRY = (0x200 << 20) | 0xc12                  # L1[0x200]: a section entry for the MMIO section
NORMAL = 0x14426                                    # identity normal memory: (s<<20)|0x14426

# Native entry points (Thumb bit cleared, as the code hook sees them).
CLOCK, US, DELAY = 0x101f50cc, 0x101b329c, 0x1017081e
OPEN, CREATE, WRITE, CLOSE, DELETE = 0x1027bfa2, 0x1027c0da, 0x1027c048, 0x1027bfcc, 0x1027c128
CLEAN, INVAL, ALLOC, FREE = 0x101e9f38, 0x101e9f76, 0x1016fe38, 0x1016fe4a
FILES = {OPEN: 'open', CREATE: 'create', WRITE: 'write', CLOSE: 'close', DELETE: 'delete'}
CACHE = {CLEAN: 'clean', INVAL: 'invalidate'}
RVP_ALLOW = {CLOCK: 'clock', US: 'microsecond time', DELAY: 'delay', OPEN: 'open', CREATE: 'create', WRITE: 'write',
             CLOSE: 'close', DELETE: 'delete', CLEAN: 'clean', INVAL: 'invalidate', ALLOC: 'heap alloc', FREE: 'heap free'}
NIKON_CODE = (0x10000000, 0x13ffffff)

US0 = 7 << 32                                       # microsecond time = US0 + fake microseconds
DATA, MAGIC, VERSION, CROP_MAGIC = 229376, 0x5652375a, 1, 0x4352375a
PIECE = 0x40000
CROP_HEAD, CROP_W, CROP_H = 4096, 640, 360
R_TABLE, R_SNAP, R_SAMPLE, R_INDEX, R_BYTES, R_BENCH, R_EVENT, R_CROP = range(1, 9)
SNAP_LOAD, SNAP_MOVIE, SNAP_REC_START, SNAP_REC_END, SNAP_BENCH = 1, 2, 3, 4, 5
(E_TRIGGER, E_BENCH_START, E_BENCH_END, E_TRIGGER_DELETE, E_MOVIE, E_REC_START, E_REC_END, E_NO_MMIO, E_CROP_FILE,
 E_CROP_SKIP, E_LEFTOVER, E_GATED, E_CROP_WAIT, E_PSTOP) = range(1, 15)
END_IDLE, END_MOVIE, END_GATE, END_LONG = 1, 2, 3, 4
(B_NONE, B_PASS, B_MEM, B_CREATE, B_WRITE, B_SHORT, B_STALL, B_CLOSE, B_DELETE, B_GATE, B_NO_BANK_MAP) = range(11)
C_KEPT, C_MOVED, C_CHANGED, C_SLOW = 1, 2, 3, 4
PUT_GATED, PUT_CUT = 0x52565047, 0x54554356
N_RANGES, N_LITERALS = 24, 19
CROP_MAX_US = 20000
F_NATIVE, F_OFF, F_FULL, F_NAMED, F_NO_NAME, F_SAVES_USED, F_TRIGGER, F_MMIO_OK, F_BENCH_DONE = (1 << i for i in range(9))
PHASES = [(0x200000, 8, 0), (0x20000, 256, 0), (0x40000, 128, 0), (0x80000, 64, 0), (0x100000, 32, 0),
          (0x200000, 16, 0), (0x200000, 128, 0), (3641344, 30, 1), (12398592, 8, 1)]
GEOMS = {'1080': (2070, 1166), '4k': (3826, 2158)}
RUN = 'A:' + chr(92) + 'Z7RVB.RUN'

HEADER = ('magic version header_bytes data_offset file_bytes data_used data_size records flags boot_ms boot_us_lo '
          'boot_us_hi now_ms now_us_lo now_us_hi ticks saves save_errors last_save_ms file_index clips samples '
          'index_events byte_samples crops crop_files crop_errors snaps bench_attempts bench_result bench_phases '
          'bench_ms movie_entries gated_clips early_ticks events l1_mmio max_poll_gap_ms index_skips valid_frames '
          'marker_ms trigger_delete bank_map_ok reserved0').split()
BENCH = ('phase call_bytes calls calls_done source create_us close_us delete_us fd close_r delete_r result fail_call '
         'fail_ret fail_actual start_us_lo start_us_hi end_us_lo end_us_hi start_ms end_ms').split()
CROPREC = ('result clip tries bank_index bank w h stride x0 y0 cw ch copy_us next after bank_now stride_now sensor_mode '
           'type_word progress_ms span').split()
CROPHEAD = ('magic version header_bytes data_offset data_bytes crop_w crop_h row_bytes src_w src_h src_stride src_format '
            'x0 y0 bank_index bank_address clip ms us_lo us_hi copy_us index_before index_after tries geom_control '
            'sensor_mode type_word progress_ms').split()
assert len(HEADER) == 44 and len(BENCH) == 21 and len(CROPREC) == 21 and len(CROPHEAD) == 28

GATES = [('z7_pn_mode', 1), ('z7_pm_running', 1), ('z7_pm_requested', 1), ('z7_pn_job_active', 1),
         ('z7_pn_full_pending', 1), ('z7_pn_full_owned', 1), ('z7_pn_exposure_owned', 1), ('z7_vm_stage', 2),
         ('z7_pmg_state', 1), ('z7_pmg_request', 1), ('z7_tf_armed', 1), ('z7_tf_pending', 1), ('z7_tf_owe_up', 1),
         ('z7_tf_physical', 1)]


def bs():
    return chr(92)


def path_vp(k):
    return 'A:' + bs() + 'Z7RVP' + (str(k) if k else '') + '.DAT'


def path_vb(k):
    return 'A:' + bs() + 'Z7RVB%d.DAT' % k


def path_rc(log, n):
    return 'A:' + bs() + 'Z7RC%d%d.RAW' % (log, n)


def stride_of(w):
    return (w * 3 // 2 + 15) & ~15


def fnv(raw, a, n):
    h = 0x811c9dc5
    for i in range(n):
        h = ((h ^ struct.unpack_from('<I', raw, a - ROM + 4 * i)[0]) * 0x01000193) & 0xffffffff
    return h


def inside(a, ranges, size=1):
    return any(lo <= a and a + size <= hi for lo, hi in ranges)


def gaps(ranges, lo, hi):
    out = []
    for a, b in sorted(ranges):
        if a > lo:
            out.append((lo, a))
        lo = max(lo, b)
    if lo < hi:
        out.append((lo, hi))
    return out


def merge(ranges):
    out = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def lines(a, n):
    """Cache lines the stock clean/invalidate helpers touch for (a, n) up to 0x45000: from a & ~63 while < a + n + 64."""
    lo = a & ~63
    last = lo + ((a + n + 64 - 1 - lo) // 64) * 64
    return lo, last + 64


# ---------------------------------------------------------------- expected address tables (from the header enums)
def pool(p):
    return POOLS + 0x68 * p


SNAP_SPANS = [(MOVIE, 1), (PHASE, 1), (MPHASE, 1), (MODEB, 1), (SENSOR, 1), (TYPE, 1), (PROGRESS, 1), (PSTOP, 1),
              (VSLOT, 2), (CBTAB, 16), (LAYOUT0, 12), (LAYOUT1, 44), (POOLBASE + 4 * 0x10, 1), (POOLBASE + 4 * 0x2e, 7),
              (pool(0x10), 12), (pool(0x2e), 12), (pool(0x2f), 12), (pool(0x30), 12), (pool(0x31), 12), (pool(0x33), 12),
              (pool(0x34), 12), (HEAPS, 10), (L1 + 4 * 0x200, 1), (L1 + 4 * (SLOT0 >> 20), 9), (CONFIG, 17), (PCONFIG, 17),
              (FPS0, 5), (FPS1, 33), (MEDIA, 3), (NEF, 2), (NEFQ, 1), (VOLS, 68)]
SAMPLE_SPANS = [(PROGRESS, 1), (TYPE, 1), (PHASE, 1), (MPHASE, 1), (PSTOP, 1), (SENSOR, 1), (MASK, 2), (NEF, 2), (NEFQ, 1),
                (IRQ, 1), (IRQ2, 1), (GEOM + 0x14, 3), (GEOM + 0x2c, 1), (PREV + 0x08, 1), (PREV + 0x3c, 1),
                (PREV + 0x50, 12), (PRIM + 0x08, 1), (PRIM + 0x3c, 1), (PRIM + 0x50, 12)]


def expand(spans, cap):
    out = []
    for a, n in spans:
        for i in range(n):
            if len(out) < cap:
                out.append(a + 4 * i)
    return out


SNAP_ADDRS = expand(SNAP_SPANS, 384)
SAMPLE_ADDRS = expand(SAMPLE_SPANS, 64)
MMIO_DOC = {a for a in SAMPLE_ADDRS if MMIO_LO <= a < MMIO_HI} | {PREV + 0x70, PREV + 0x74, PREV + 0x78, PREV + 0x7c,
                                                                   PRIM + 0x74}
L1_DOC = [(L1 + 4 * 0x200, L1 + 4 * 0x201), (L1 + 4 * (SLOT0 >> 20), L1 + 4 * (((SLOT_END - 1) >> 20) + 1))]
RAM_DOC = merge([(a, a + 4) for a in SNAP_ADDRS + SAMPLE_ADDRS if not MMIO_LO <= a < MMIO_HI] +
                [(HALF, HALF + 4), (FULL, FULL + 4), (CAPTURE, CAPTURE + 1), (SLOTW, SLOTW + 4), (MOVIE, MOVIE + 1),
                 (PHASE, PHASE + 1)] + L1_DOC)


# ---------------------------------------------------------------- file layouts (independent of the module)
def header_of(b):
    h = dict(zip(HEADER, struct.unpack_from('<44I', b, 0)))
    h['reserved_zero'] = not any(b[0xb0:0x400])
    return h


def parse(b):
    """Header 0x400, then records (u16 type, u16 words, u32 ms) walked until data_used."""
    h = header_of(b)
    recs, off, base = [], 0, 0x400
    snap_n = sample_n = None
    while off < h['data_used']:
        a = base + off
        if a + 8 > len(b):
            raise ValueError('record header past the end of the file at data offset %d' % off)
        t, words, ms = struct.unpack_from('<HHI', b, a)
        n = 4 * words
        if not words or a + n > len(b):
            raise ValueError('record type %d words %d at data offset %d runs past the end' % (t, words, off))
        w = struct.unpack_from('<%dI' % words, b, a)
        r = dict(type=t, words=words, ms=ms, offset=off)
        if t == R_TABLE:
            r.update(kind=w[2], n=w[3], addrs=list(w[4:]))
            want = 16 + 4 * w[3]
            if w[2] == 1:
                snap_n = w[3]
            elif w[2] == 2:
                sample_n = w[3]
        elif t == R_SNAP:
            r.update(reason=w[2], us=w[3], clip=w[4], values=list(w[5:]))
            want = 20 + 4 * (snap_n if snap_n is not None else -99)
        elif t == R_SAMPLE:
            r.update(us=w[2], clip=w[3], values=list(w[4:]))
            want = 16 + 4 * (sample_n if sample_n is not None else -99)
        elif t == R_INDEX:
            us, prev, now, primary, flags, address, cursor, status = struct.unpack_from('<IBBBBIII', b, a + 8)
            r.update(us=us, prev=prev, now=now, primary=primary, flags=flags, address=address, cursor=cursor, status=status)
            want = 28
        elif t == R_BYTES:
            us, bank, address, offset, row = struct.unpack_from('<5I', b, a + 8)
            r.update(us=us, bank=bank, address=address, boff=offset, row=row, data=bytes(b[a + 28:a + 92]))
            want = 92
        elif t == R_BENCH:
            r.update(zip(BENCH, w[2:23]))
            r['us'] = list(w[23:23 + r['calls']])
            want = 92 + 4 * r['calls']
        elif t == R_EVENT:
            r.update(kind=w[2], a=w[3], b=w[4], c=w[5], d=w[6])
            want = 28
        elif t == R_CROP:
            r.update(zip(CROPREC, w[2:23]))
            r['tail_zero'] = not any(w[23:])
            want = 104
        else:
            raise ValueError('unknown record type %d at data offset %d' % (t, off))
        if want != n:
            raise ValueError('record type %d at data offset %d: %d bytes, expected %d' % (t, off, n, want))
        recs.append(r)
        off += n
    return dict(header=h, records=recs, end=off, size=len(b))


def crop_header(b):
    h = dict(zip(CROPHEAD, struct.unpack_from('<28I', b, 0)))
    h['banks'] = list(struct.unpack_from('<8I', b, 0x70))
    h['sample'] = list(struct.unpack_from('<64I', b, 0x90))
    h['log_index'], h['crop_number'] = struct.unpack_from('<2I', b, 0x190)
    h['rest_zero'] = not any(b[0x198:CROP_HEAD])
    return h


def geom_ok(cfg):
    """Independent model of z7_rvp_geom (header lines 30-34 and its comment): returns the bank spans or None."""
    w, h = cfg['w'] >> 16, cfg['h'] >> 16
    if cfg['format'] != 2 or cfg['control'] != 2 or cfg['status'] != 3 or cfg['index'] >= 4:
        return None
    if cfg['w'] & 0xffff or cfg['h'] & 0xffff or not (64 <= w <= 8256 and 64 <= h <= 5504):
        return None
    if cfg['stride'] != stride_of(w):
        return None
    n = cfg['stride'] * h
    if n + 128 > SLOT_STRIDE:
        return None
    spans = []
    for i in range(4):
        b = cfg['banks'][i]
        if cfg['banks'][i + 4] != b or b & 63 or b < SLOT0 or b + n + 128 > SLOT_END or b in cfg['banks'][:i]:
            return None
        for s in range(b >> 20, ((b + n + 127) >> 20) + 1):
            if cfg['l1'].get(s, 0) ^ (s << 20) not in (0x14422, 0x14426):
                return None
        spans.append((b, b + n + 128))
    return spans


# ---------------------------------------------------------------- module context
class Ctx:
    def __init__(self, build):
        self.build = build
        self.m = json.loads((build / 'module.json').read_text())
        self.p = (build / 'Z7APP.BIN').read_bytes()
        self.raw = STOCK.read_bytes()
        self.sha = hashlib.sha256(self.p).hexdigest()
        assert self.sha == self.m['module_sha256'], 'Z7APP.BIN does not match module.json'
        assert self.m['configuration'].get('raw_probe'), 'not a --raw-probe build'
        self.image = self.p[64:64 + self.m['image_bytes']]
        self.code_end = BASE + self.m['image_bytes']
        self.mod_end = BASE + self.m['image_bytes'] + self.m['bss_bytes']
        fd = self.m['function_details']
        self.funcs = sorted((BASE + (v['address'] & ~1), BASE + (v['address'] & ~1) + v['bytes'], k) for k, v in fd.items())
        self.starts = [x[0] for x in self.funcs]
        self.rvp = [(lo, hi) for lo, hi, k in self.funcs if k.startswith('z7_rvp_')]
        assert any(k == 'z7_rvp_worker' for _, _, k in self.funcs)
        syms = sorted((v & ~1, k) for k, v in self.m['symbols'].items())
        self.sym_off = [o for o, _ in syms]; self.sym_name = [k for _, k in syms]
        self.cache = {}; self.rvp_cache = {}
        self.exits, self.yield_back = exit_sites(self)
        self.cpsid, self.cpsie, self.joins, self.mrs, self.cps_other = irq_sites(self)
        self.source_sha_built = self.m['source_inputs_sha256'].get('z7-native-modules/plugins/raw_probe.h')
        s = self.m['symbols']
        rv = [(BASE + v, k) for k, v in s.items() if k.startswith('z7_rvp_') and not k.endswith(('_worker', '_state', '_snap',
              '_card_block', '_write', '_crop_write', '_bench', '_alloc', '_gates', '_bytes', '_identity', '_name', '_put'))]
        self.rvp_vars = rv

    def func(self, pc):
        if pc in self.cache:
            return self.cache[pc]
        i = bisect.bisect_right(self.starts, pc) - 1
        if i >= 0 and pc < self.funcs[i][1]:
            name = self.funcs[i][2]
        elif BASE <= pc < self.code_end:
            name = self.owner(pc - BASE) + '?'
        else:
            name = hex(pc)
        self.cache[pc] = name
        return name

    def rvp_pc(self, pc):
        v = self.rvp_cache.get(pc)
        if v is None:
            v = self.rvp_cache[pc] = any(lo <= pc < hi for lo, hi in self.rvp)
        return v

    def owner(self, off):
        i = bisect.bisect_right(self.sym_off, off) - 1
        return self.sym_name[i] if i >= 0 else '?'


def irq_sites(ctx):
    """cpsid/cpsie/mrs sites in z7_rvp_* code; a join is the instruction after a cpsie (the bmi skip target)."""
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB); md.skipdata = True
    cpsid, cpsie, mrs, other = [], [], [], []
    for lo, hi, k in ctx.funcs:
        for i in md.disasm(ctx.image[lo - BASE:hi - BASE], lo):
            if i.mnemonic == 'cpsid' and k.startswith('z7_rvp_'):
                cpsid.append(i.address)
            elif i.mnemonic == 'cpsie' and k.startswith('z7_rvp_'):
                cpsie.append(i.address)
            elif i.mnemonic == 'mrs' and k.startswith('z7_rvp_'):
                mrs.append(i.address)
            elif i.mnemonic.startswith(('cps', 'msr')) or (i.mnemonic == 'mrs' and not k.startswith('z7_rvp_')):
                other.append((hex(i.address), k, i.mnemonic, i.op_str))
    return sorted(cpsid), sorted(cpsie), sorted(a + 2 for a in cpsie), sorted(mrs), other


def exit_sites(ctx):
    """As audit_z7_vr_motion.exit_sites, for z7_rvp_* code."""
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB); md.skipdata = True
    pw = ctx.m['symbols']['persistence_worker'] & ~1
    exits, back = set(), set()
    sweeps = [(0, len(ctx.image), '')] + [(lo - BASE, hi - BASE, k) for lo, hi, k in ctx.funcs]
    for lo, hi, name in sweeps:
        for i in md.disasm(ctx.image[lo:hi], BASE + lo):
            m, op = i.mnemonic, i.op_str
            if m == '.byte':
                continue
            root = re.sub(r'(eq|ne|cs|hs|cc|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le|al)?(\.w|\.n)?$', '', m)
            imm = op.startswith('#')
            if root in ('bx', 'blx') and not imm and op != 'lr':
                exits.add(i.address)
            elif root in ('b', 'bl', 'blx') and imm and not BASE <= int(op[1:], 16) < ctx.code_end:
                exits.add(i.address)
            elif op.startswith('pc,') and not root.startswith(('pop', 'ldm')):
                exits.add(i.address)
            if name.startswith('z7_rvp_') and m == 'bl' and imm and int(op[1:], 16) == BASE + pw:
                back.add(i.address + i.size)
    return sorted(exits), sorted(back)


# ---------------------------------------------------------------- the sensor model
class Sensor:
    def __init__(self, f, mode='1080', period=33333):
        self.f = f; self.mode = None; self.period = period; self.t0 = 0; self.offset = 0; self.idxfn = None
        self.over = {}; self.bank_over = None; self.version = 0; self.index = None; self.key = None
        self.changes = []; self.left = {}; self.filled = set()
        self.set_mode(mode, period, fill=False)

    def set_mode(self, mode, period=None, fill=True):
        self.mode = mode; self.w, self.h = GEOMS[mode]; self.stride = stride_of(self.w)
        if period:
            self.period = period
        self.version += 1
        if fill:
            self.fill()
        self.sync()

    def restart(self):
        self.t0 = self.f._us; self.offset = 0; self.version += 1; self.sync()

    def banks(self):
        return [SLOT0 + k * SLOT_STRIDE for k in range(4)]

    def bank_regs(self):
        b = self.banks()
        return list(self.bank_over) if self.bank_over is not None else b + b

    def fill(self):
        """Each word of a bank holds its own address (stride * h + 128 bytes, plus the next line)."""
        key = (self.mode,)
        if key in self.filled:
            return
        n = self.stride * self.h + 256
        for b in self.banks():
            self.f.u.mem_write(b, array('I', range(b, b + n, 4)).tobytes())
        self.filled.add(key)

    def cur(self):
        n = (self.f._us - self.t0) // self.period + self.offset
        return self.idxfn(n) if self.idxfn else n % 4

    def bump(self, k):
        self.offset += k; self.sync()

    def config(self):
        """What z7_rvp_geom would read now (from the registers as written)."""
        w = lambda a: self.f.word(a)
        return dict(format=w(GEOM + 0x14), w=w(GEOM + 0x18), h=w(GEOM + 0x1c), control=w(GEOM + 0x2c),
                    stride=w(PREV + 0x08), status=w(PREV + 0x70), index=w(PREV + 0x74),
                    banks=[w(PREV + 0x50 + 4 * i) for i in range(8)], l1=self.f.l1)

    def sync(self):
        idx = self.cur()
        key = (idx, self.version)
        if key == self.key:
            return
        if idx != self.index:
            self.f.seq += 1
            self.changes.append((self.f.seq, self.f._us, self.index, idx))
            if self.index is not None:
                self.left[self.index] = self.f.seq
        self.index = idx; self.key = key
        regs = self.bank_regs()
        for base in (PREV, PRIM):
            w = [0] * 32
            w[0x08 // 4] = self.stride; w[0x3c // 4] = 1
            for i in range(8):
                w[(0x50 + 4 * i) // 4] = regs[i]
            w[0x70 // 4] = 3; w[0x74 // 4] = idx
            w[0x78 // 4] = (regs[idx % 8] + 0x40 * (idx + 1)) & 0xffffffff
            w[0x7c // 4] = 0x100 + idx
            for a, v in self.over.items():
                if base <= a < base + 0x80:
                    w[(a - base) // 4] = v
            self.f.u.mem_write(base, struct.pack('<32I', *w))
        g = [0] * 12
        g[0x14 // 4] = 2; g[0x18 // 4] = self.w << 16; g[0x1c // 4] = self.h << 16; g[0x2c // 4] = 2
        for a, v in self.over.items():
            if GEOM <= a < GEOM + 0x30:
                g[(a - GEOM) // 4] = v
        self.f.u.mem_write(GEOM, struct.pack('<12I', *g))
        self.f.u.mem_write(IRQ, struct.pack('<I', self.over.get(IRQ, 0x40)))
        self.f.u.mem_write(IRQ2, struct.pack('<I', self.over.get(IRQ2, 0)))


class Trigger:
    def __init__(self, cond, action, label='', once=True):
        self.cond, self.action, self.label, self.once = cond, action, label, once
        self.fired = 0


# ---------------------------------------------------------------- the emulated camera
class Unit(FireUnit):
    clock = property(lambda s: s._us // 1000, lambda s, v: setattr(s, '_us', int(v) * 1000))

    def __init__(self, ctx, label, layout='default', files=None, l1_mmio=MMIO_ENTRY, stub_base=False, speed=90,
                 map_slots=True, mode='1080', period=33333, heap_fail=False, irq_entry=0):
        self.ctx, self.label, self.layout = ctx, label, layout
        self._us = 0; self.seq = 0
        self.timeline = []; self.tseq = 0; self.applied = {}
        self.pending = None; self.cur_src = None; self.trans = {}
        self.fds = {}; self.created = set(); self.next_fd = 0x40; self.speed = speed       # card bytes per microsecond
        self.ops = []; self.saves = []; self.cut_saves = []; self.fault = None; self.slow_yield = 0
        self.stub_base = stub_base; self.heap_fail = heap_fail; self.heap_live = None; self.heap_hash = None
        self.heap_bad = []; self.bad_writes = []; self.foreign_writes = []; self.ram_reads = set(); self.rom_reads = set()
        self.ram_reads_any = 0; self.mmio_reads = 0; self.mmio_bad = []; self.mmio_log = []; self.mmio_addr_bad = set()
        self.slot_reads = 0; self.slot_bad = []; self.slot_log_on = False; self.slot_log = []
        self.triggers = []; self.base_calls = []; self.yield_returns = []; self.yield_ret = None
        self.delays = array('q'); self.delay_ms = {}; self.nat = {}; self.phase_log = [(0, 0)]; self.movie_log = [(0, 0)]
        self.after_check = None; self.first_tick = None; self.limit = 8000000; self.tick_log = []
        self.l1 = {}; self.mmio_watch = []; self.crop_trigger = None; self.grab_id = 0; self.last_inval = None
        self.check_done_us = None; self.bench_bytes = {}; self.crop_files = []; self.invals = []
        self.copy_rate = 0.0; self._copy_acc = 0.0; self.grab_reads = 0; self.expect_violation = False
        self.allow_live_heap = False; self.phase_drop_reads = []
        self.irq_entry = irq_entry; self.win = None; self.irq_bad = []; self.irq_call_bad = []; self.irq_restore_bad = []
        self.win_count = 0; self.win_max_mmio = 0; self.win_sites = {}; self.cps_exec = {'cpsid': 0, 'cpsie': 0}
        self.cur_site = None; self.us_action = None; self.trace_on = False; self.trace = []; self.mmio_log_on = False
        self.pstop_log = [(0, 0)]; self.slot_in_window = 0; self.preset_win = None
        self.seen_site = None; self.seen_log = array('q')
        super().__init__(ctx.raw, ctx.m, ctx.p)
        u = self.u
        handles = list(u._callbacks)
        assert len(handles) == 2, 'fixture hook layout changed'
        u.hook_del(handles[1])
        u.mem_map(MMIO_LO, MMIO_HI - MMIO_LO)
        if map_slots:
            u.mem_map(SLOT0, SLOT_END - SLOT0 + 0x1000)
        u.mem_map(HEAP_LO, HEAP_HI - HEAP_LO)
        u.mem_write(HEAP_LO, b'\xa5' * (HEAP_HI - HEAP_LO))
        self.heap_hash = hashlib.sha256(bytes(u.mem_read(HEAP_LO, HEAP_HI - HEAP_LO))).hexdigest()
        u.hook_add(UC_HOOK_CODE, self.hook, begin=NIKON_CODE[0], end=NIKON_CODE[1])
        for a in ctx.exits:
            u.hook_add(UC_HOOK_CODE, self.on_exit, begin=a, end=a)
        for a in ctx.yield_back:
            u.hook_add(UC_HOOK_CODE, self.on_yield_back, begin=a, end=a)
        for name in ('z7_tl_worker', 'persistence_worker'):
            a = self.addr(name) & ~1
            u.hook_add(UC_HOOK_CODE, self.on_base, name, begin=a, end=a)
        for a in ctx.cpsid:
            u.hook_add(UC_HOOK_CODE, self.on_cpsid, begin=a, end=a)
        for a in ctx.cpsie:
            u.hook_add(UC_HOOK_CODE, self.on_cpsie, begin=a, end=a)
        for a in ctx.joins:
            u.hook_add(UC_HOOK_CODE, self.on_join, begin=a, end=a)
        if layout != 'bare':
            if layout == 'rom':
                u.hook_add(UC_HOOK_MEM_READ, self.on_read_rom, begin=ROM, end=ROM + len(ctx.raw) - 1)
                u.hook_add(UC_HOOK_MEM_READ, self.on_read, begin=0xa0000000, end=0xa7ffffff)
            else:
                for lo, hi in gaps(RAM_DOC, 0xa0000000, 0xa8000000):
                    u.hook_add(UC_HOOK_MEM_READ, self.on_read, begin=max(0xa0000000, lo - 3), end=hi - 1)
            u.hook_add(UC_HOOK_MEM_READ, self.on_mmio, begin=MMIO_LO, end=MMIO_HI - 1)
            u.hook_add(UC_HOOK_MEM_READ, self.on_slot, begin=SLOT0, end=SLOT_END - 1)
            wr = [(0, HEAP_LO), (HEAP_HI, STACK), (STACK + 0x10000, BASE), (ctx.mod_end, 0x100000000)]
            if layout == 'own':
                wr.append((BASE, ctx.mod_end))        # also module memory: z7_rvp_* stores only to z7_rvp_* variables
            for lo, hi in wr:
                u.hook_add(UC_HOOK_MEM_WRITE, self.on_write, begin=lo, end=hi - 1)
        if files:
            self.files.update({k: bytes(v) for k, v in files.items()})
        self.prepare()
        for a in (HALF, FULL, SLOTW):
            self.write(a, 0)
        for a in (CAPTURE, MOVIE, PHASE):
            self.wbyte(a, 0)
        for s in range(SLOT0 >> 20, ((SLOT_END - 1) >> 20) + 1):
            self.set_l1(s, (s << 20) | NORMAL)
        self.set_l1(0x200, l1_mmio)
        self.sensor = Sensor(self, mode, period)

    # --- memory helpers
    def wbyte(self, a, v):
        try:
            self.u.mem_read(a, 1)
        except Exception:
            self.u.mem_map(a & ~0xfff, 4096)
        self.u.mem_write(a, bytes([v & 255]))

    def byte(self, a):
        return self.u.mem_read(a, 1)[0]

    def set_l1(self, s, v):
        self.l1[s] = v; self.write(L1 + 4 * s, v)

    def cstr(self, a):
        out = b''
        while len(out) < 64:
            try:
                chunk = bytes(self.u.mem_read(a + len(out), 16))
            except Exception:
                chunk = bytes(self.u.mem_read(a + len(out), 1))
            if b'\0' in chunk:
                return (out + chunk.split(b'\0')[0]).decode('latin-1')
            out += chunk
        return out.decode('latin-1')

    def hdr(self):
        return header_of(bytes(self.u.mem_read(self.addr('z7_rvp_file'), 0x400)))

    def memory_file(self):
        used = struct.unpack('<I', self.u.mem_read(self.addr('z7_rvp_file') + 0x14, 4))[0]
        return bytes(self.u.mem_read(self.addr('z7_rvp_file'), 0x400 + min(used, DATA)))

    def gates(self):
        return {n: self.get(n) for n, _ in GATES}

    def streams(self):
        a = self.addr('z7_tl_stream')
        return [struct.unpack('<3I', self.u.mem_read(a + 12 * i, 12)) for i in range(3)]

    def state(self):
        return dict(phase=self.byte(PHASE), movie=self.byte(MOVIE), half=self.word(HALF), full=self.word(FULL),
                    capture=self.byte(CAPTURE), slot=self.word(SLOTW), gates=self.gates(), streams=self.streams())

    # --- scenario helpers
    def at(self, t, fn, tag=None):
        self.tseq += 1
        self.timeline.append((t, self.tseq, fn, tag)); self.timeline.sort(key=lambda x: (x[0], x[1]))

    def run_timeline(self):
        while self.timeline and self.timeline[0][0] <= self.clock:
            t, _, fn, tag = self.timeline.pop(0)
            fn()
            if tag:
                self.applied[tag] = self.clock

    def set_phase(self, v):
        self.wbyte(PHASE, v); self.phase_log.append((self._us, v))

    def set_movie(self, v):
        self.wbyte(MOVIE, v); self.movie_log.append((self._us, v))

    def half(self, on):
        self.write(HALF, 1 if on else 0)

    def set_pstop(self, v):
        self.write(PSTOP, v); self.pstop_log.append((self._us, v))

    def clip_at(self, t, length, mode='1080', period=33333, stop=1000, tag='clip', movie_before=3000):
        if movie_before is not None:
            self.at(t - movie_before, lambda: self.set_movie(1), tag + '-movie')

        def start():
            self.sensor.set_mode(mode, period); self.sensor.restart(); self.set_phase(1)
        self.at(t, start, tag + '-start')
        self.at(t + length, lambda: self.set_phase(3), tag + '-stop')
        self.at(t + length + stop, lambda: self.set_phase(0), tag + '-end')

    def tick(self, n=1, advance=1000):
        for _ in range(n):
            self.run_timeline(); self.sensor.sync()
            if self.first_tick is None:
                self.first_tick = self.clock
            self.tick_log.append(self._us)
            self.invoke('z7_tl_combined_worker', context='worker')
            self.check_heap_idle()
            self._us += advance * 1000

    def until(self, t, advance=1000):
        while self.clock < t:
            self.tick(1, advance)

    def call(self, address, *args):
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.u.reg_write(reg, value)
        self.u.reg_write(UC_ARM_REG_SP, STACK + 0xff00); self.u.reg_write(UC_ARM_REG_LR, STOP | 1)
        cpsr = self.u.reg_read(UC_ARM_REG_CPSR)
        cpsr = (cpsr | 0x80) if self.irq_entry else (cpsr & ~0x80)
        self.u.reg_write(UC_ARM_REG_CPSR, (cpsr & ~0x1f) | 0x13)          # SVC mode: cps takes effect
        self.pending = None; self.win = self.preset_win; self.preset_win = None
        self.u.emu_start(address | 1, STOP, timeout=600 * 1000000)
        pc = self.u.reg_read(UC_ARM_REG_PC)
        assert pc == STOP, 'call did not return (pc %s)' % hex(pc)
        after = self.u.reg_read(UC_ARM_REG_CPSR)
        if bool(after & 0x80) != bool(self.irq_entry) or self.win is not None:
            if len(self.irq_restore_bad) < 20:
                self.irq_restore_bad.append((self.clock, hex(cpsr), hex(after), self.win and hex(self.win['site'])))
        return self.u.reg_read(UC_ARM_REG_R0)

    # --- hooks
    def on_exit(self, u, address, size, data):
        self.pending = address

    def on_yield_back(self, u, address, size, data):
        if address == self.yield_ret:
            self.yield_returns.append(self._us); self.yield_ret = None

    def on_cpsid(self, u, address, size, data):
        self.cps_exec['cpsid'] += 1
        if self.win is not None and len(self.irq_call_bad) < 20:
            self.irq_call_bad.append(('nested cpsid', hex(address - BASE), hex(self.win['site'])))
        self.win = dict(site=address - BASE, us=self._us, mmio=0)
        self.win_sites[address - BASE] = self.win_sites.get(address - BASE, 0) + 1

    def on_cpsie(self, u, address, size, data):
        self.cps_exec['cpsie'] += 1

    def on_join(self, u, address, size, data):
        w = self.win
        if w is None:
            return
        self.win = None; self.win_count += 1
        self.win_max_mmio = max(self.win_max_mmio, w['mmio'])
        if self._us != w['us'] and len(self.irq_call_bad) < 20:
            self.irq_call_bad.append(('time advanced inside a window', hex(w['site']), self._us - w['us']))

    def on_base(self, u, address, size, name):
        if self.win is not None and len(self.irq_call_bad) < 20:
            self.irq_call_bad.append(('base step inside an IRQ-off window', name, hex(self.win['site'])))
        lr = u.reg_read(UC_ARM_REG_LR)
        via = self.ctx.func(lr & ~1)
        self.base_calls.append((name, self._us, via))
        if via.startswith('z7_rvp_'):
            if name == 'z7_tl_worker' and self.slow_yield:
                self._us += self.slow_yield * 1000; self.run_timeline(); self.sensor.sync()
            if name == 'persistence_worker':
                self.yield_ret = lr & ~1
        if self.stub_base:
            self.ret(0)

    def rvp_now(self, u):
        return self.ctx.rvp_pc(u.reg_read(UC_ARM_REG_PC))

    def on_read(self, u, access, addr, size, value, data):
        pc = u.reg_read(UC_ARM_REG_PC)
        if not self.ctx.rvp_pc(pc):
            return
        self.ram_reads_any += 1
        if self.check_done_us is not None or not inside(addr, RAM_DOC, size):
            self.ram_reads.add((hex(addr), size, self.ctx.func(pc), self.check_done_us is not None))

    def on_read_rom(self, u, access, addr, size, value, data):
        pc = u.reg_read(UC_ARM_REG_PC)
        if self.ctx.rvp_pc(pc):
            self.rom_reads.add((addr, size))

    def on_mmio(self, u, access, addr, size, value, data):
        pc = u.reg_read(UC_ARM_REG_PC)
        rvp = self.ctx.rvp_pc(pc)
        self.mmio_reads += 1
        ph, mv = self.byte(PHASE), self.byte(MOVIE)
        e = self.l1.get(0x200, 0)
        mapped = (e & 3) == 1 or ((e & 3) == 2 and e >> 20 == 0x200)
        ps = self.word(PSTOP) == 0
        ok = rvp and ph == 1 and mv != 0 and mapped and ps and size == 4 and not addr & 3
        if not ok and len(self.mmio_bad) < 200:
            self.mmio_bad.append((hex(addr), size, self.ctx.func(pc), self.clock, ph, mv, hex(e), ps))
        cpsr = u.reg_read(UC_ARM_REG_CPSR)
        if (not cpsr & 0x80 or self.win is None) and len(self.irq_bad) < 50:
            self.irq_bad.append((hex(addr), self.ctx.func(pc), self.clock, hex(cpsr), self.win is not None))
        if self.win is not None:
            self.win['mmio'] += 1
        if self.mmio_log_on:
            self.mmio_log.append((self._us, addr))
        if self.trace_on and (not self.trace or self.trace[-1][0] != 'mmio'):
            self.trace.append(('mmio', addr))
        if addr not in MMIO_DOC:
            self.mmio_addr_bad.add((hex(addr), self.ctx.func(pc)))
        for t in self.mmio_watch:
            if (not t.once or not t.fired) and t.cond(addr):
                t.fired += 1; t.action()

    def on_slot(self, u, access, addr, size, value, data):
        pc = u.reg_read(UC_ARM_REG_PC)
        if not self.ctx.rvp_pc(pc):
            return
        self.slot_reads += 1
        if self.win is not None:
            self.slot_in_window += 1
        if self.trace_on and (not self.trace or self.trace[-1][0] != 'slot'):
            self.trace.append(('slot', addr))
        bank = (addr - SLOT0) // SLOT_STRIDE
        crop = bool(self.last_inval and self.last_inval[1] > 64)
        if crop:
            self.grab_reads += 1
            if self.copy_rate:
                self._copy_acc += self.copy_rate
                if self._copy_acc >= 1.0:
                    k = int(self._copy_acc); self._copy_acc -= k; self.advance_us(k)
            t = self.crop_trigger
            if t is not None and t.fired < self.grab_id and self.grab_reads >= getattr(t, 'at', 1) and                     (not hasattr(t, 'grabs') or self.grab_id in t.grabs):
                t.fired = self.grab_id; t.action()
        prob = None
        if self.byte(PHASE) != 1 or not self.byte(MOVIE):
            prob = 'slot read outside a clip'
        elif self.sensor.index == bank:
            prob = 'read of the bank the sensor is writing (index %d)' % bank
        else:
            fresh = self.sensor.left.get(bank, -1)
            for seq, lo, hi in reversed(self.invals):
                if seq <= fresh:
                    break
                if lo <= addr and addr + size <= hi:
                    break
            else:
                seq = None
            if seq is None or seq <= fresh:
                prob = 'no invalidate covering it since the bank was last written'
        if prob and len(self.slot_bad) < 50:
            self.slot_bad.append((hex(addr), size, prob, self.ctx.func(pc), self.clock, self.grab_id if crop else 0))
        if self.slot_log_on:
            self.slot_log.append((self.seq, addr, size))

    def on_write(self, u, access, addr, size, value, data):
        pc = u.reg_read(UC_ARM_REG_PC)
        if not self.ctx.rvp_pc(pc):
            return
        if STACK <= addr and addr + size <= STACK + 0x10000:
            return
        if BASE <= addr and addr + size <= self.ctx.mod_end:
            owner = self.ctx.owner(addr - BASE)
            if not owner.startswith('z7_rvp_') and len(self.foreign_writes) < 20:
                self.foreign_writes.append((hex(pc), hex(addr), owner))
            return
        if HEAP_LO <= addr < HEAP_HI and self.heap_live and self.heap_live[0] <= addr and addr + size <= self.heap_live[1]:
            return
        if len(self.bad_writes) < 50:
            self.bad_writes.append((hex(pc), hex(addr), size, self.ctx.func(pc), self.clock))

    def hook(self, u, a, size, c):
        if self.pending is not None:
            self.cur_src = self.ctx.func(self.pending); self.cur_site = self.pending - BASE; self.pending = None
            key = (a, self.cur_src); self.trans[key] = self.trans.get(key, 0) + 1
            if self.win is not None and len(self.irq_call_bad) < 20:
                self.irq_call_bad.append(('native call inside an IRQ-off window', hex(a), hex(self.win['site'])))
        rvp = bool(self.cur_src) and self.cur_src.startswith('z7_rvp_')
        if rvp and a in RVP_ALLOW:
            k = (a, self.check_done_us is not None)
            self.nat[k] = self.nat.get(k, 0) + 1
        if a == DELAY:
            self.on_delay(u, rvp); return
        if a == US:
            u.mem_write(u.reg_read(UC_ARM_REG_R0), struct.pack('<Q', US0 + self._us))
            if rvp:
                if self.cur_site == self.seen_site:
                    self.seen_log.append(self._us)
                if self.trace_on:
                    self.trace.append(('us', self.cur_site))
                if self.us_action:
                    self.us_action(self.cur_site)
            self.ret(0); return
        if a == CLOCK:
            u.mem_write(u.reg_read(UC_ARM_REG_R0), struct.pack('<2I', 0, self.clock)); self.ret(0); return
        if a in FILES:
            self.file_call(u, a, rvp); return
        if a in CACHE:
            self.cache_call(u, a, rvp); return
        if a in (ALLOC, FREE):
            self.heap_call(u, a, rvp); return
        super().hook(u, a, size, c)

    def advance_us(self, us):
        self._us += int(us)
        if self.limit and self.clock > self.limit:
            raise AssertionError('scenario ran past its time limit %d' % self.limit)
        self.run_timeline(); self.sensor.sync()

    def on_delay(self, u, rvp):
        ms = u.reg_read(UC_ARM_REG_R0)
        if rvp:
            self.delays.append(self._us); self.delay_ms[ms] = self.delay_ms.get(ms, 0) + 1
        self.advance_us(max(1, ms) * 1000)
        self.ret(0)

    def file_call(self, u, a, rvp):
        r0, r1, r2, r3 = (u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        kind = FILES[a]
        e = dict(kind=kind, us=self._us, src=self.cur_src, rvp=rvp, seq=self.seq)
        e['path'] = self.fds.get(r0) if kind in ('write', 'close') else self.cstr(r0)   # known to the fault hooks
        if rvp:
            e['st'] = self.state()
            e['phase_end'] = self.last_phase_end()
        act = self.fault(kind, e, (r0, r1, r2, r3)) if (self.fault and rvp) else None
        act = act or {}
        if kind == 'open':
            e['path'] = path = self.cstr(r0)
            if path in self.files and not act.get('ret'):
                fd = self.next_fd; self.next_fd += 1; self.fds[fd] = path; e['fd'] = fd; ret = fd
            else:
                ret = act.get('ret', 0xffffffff)
            self.advance_us(500)
        elif kind == 'create':
            e['path'] = path = self.cstr(r0)
            if 'ret' in act:
                ret = act['ret']
            else:
                self.files[path] = b''
                fd = self.next_fd; self.next_fd += 1; self.fds[fd] = path; e['fd'] = fd; ret = fd
                self.created.add(fd)
            self.advance_us(3000)
        elif kind == 'write':
            path = self.fds.get(r0)
            assert path is not None, 'write to a file descriptor that is not open'
            e.update(path=path, size=r2, src_addr=r1, fd=r0)
            bench = path.startswith('A:' + bs() + 'Z7RVB')
            if bench:
                data = None
                self.files[path] = self.files.get(path, b'')
                self.bench_bytes[path] = self.bench_bytes.get(path, 0) + r2
            else:
                data = bytes(u.mem_read(r1, r2))
                self.files[path] += data
            actual = act.get('actual', r2)
            u.mem_write(r3, struct.pack('<I', actual))
            ret = act.get('ret', 0)
            self.advance_us(act.get('dt_us', 100 + r2 / self.speed))
        elif kind == 'close':
            e['path'] = path = self.fds.pop(r0, None); e['fd'] = r0
            made = r0 in self.created; self.created.discard(r0); e['created'] = made
            ret = act.get('ret', 0)
            if rvp and made and path and path.startswith('A:' + bs() + 'Z7RVP') and ret == 0:
                data = self.files[path]
                full = len(data) >= 0x400 and struct.unpack_from('<I', data, 0x10)[0] == len(data)   # header file_bytes
                (self.saves if full else self.cut_saves).append(dict(us=self._us, path=path, data=data))
            if rvp and made and path and path.startswith('A:' + bs() + 'Z7RC'):
                self.crop_files.append(dict(us=self._us, path=path, data=self.files[path]))
            self.advance_us(1000)
        else:
            e['path'] = path = self.cstr(r0)
            if 'ret' in act:
                ret = act['ret']
            elif path in self.files:
                del self.files[path]; ret = 0
            else:
                ret = 0x80000002
            self.advance_us(2000)
        e['ret'] = ret
        self.ret(ret)
        self.ops.append(e)

    def cache_call(self, u, a, rvp):
        r0, r1 = u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1)
        kind = CACHE[a]
        self.seq += 1
        e = dict(kind=kind, us=self._us, src=self.cur_src, rvp=rvp, a=r0, n=r1, seq=self.seq)
        if rvp and kind == 'invalidate':
            cfg = self.sensor.config()
            e['spans'] = geom_ok(cfg)
            e['phase'] = self.byte(PHASE)
            lo, hi = lines(r0, r1) if r1 <= 0x45000 else (0, 0x100000000)
            self.invals.append((self.seq, r0, r0 + r1))
            if self.trace_on:
                self.trace.append(('inval', r1))
            if r1 > 64 and not (self.last_inval and self.last_inval[1] > 64 and self.last_inval[0] + self.last_inval[1] == r0):
                self.grab_id += 1; self.grab_reads = 0; self._copy_acc = 0.0
            self.last_inval = (r0, r1)
        if rvp and kind == 'clean':
            e['heap'] = self.heap_live
        self.ops.append(e)
        self.ret(0)

    def heap_call(self, u, a, rvp):
        r0, r1 = u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1)
        if a == ALLOC:
            e = dict(kind='alloc', us=self._us, src=self.cur_src, rvp=rvp, size=r0, heap=r1)
            if self.heap_live is not None or self.heap_fail or not rvp:
                ret = 0
            else:
                now = hashlib.sha256(bytes(u.mem_read(HEAP_LO, HEAP_HI - HEAP_LO))).hexdigest()
                if now != self.heap_hash:
                    self.heap_bad.append(('heap region changed while nothing was allocated', self.clock))
                ret = HEAP_PTR; self.heap_live = (HEAP_PTR, HEAP_PTR + r0)
            e['ret'] = ret
        else:
            e = dict(kind='free', us=self._us, src=self.cur_src, rvp=rvp, ptr=r0)
            if self.heap_live is None or r0 != self.heap_live[0]:
                self.heap_bad.append(('free of %#x, live %r' % (r0, self.heap_live), self.clock))
            else:
                lo, hi = self.heap_live
                pre = bytes(u.mem_read(HEAP_LO, lo - HEAP_LO)); post = bytes(u.mem_read(hi, HEAP_HI - hi))
                if pre != b'\xa5' * len(pre) or post != b'\xa5' * len(post):
                    self.heap_bad.append(('bytes outside the allocation changed', self.clock))
                self.heap_live = None
                self.heap_hash = hashlib.sha256(bytes(u.mem_read(HEAP_LO, HEAP_HI - HEAP_LO))).hexdigest()
            ret = 0
        self.ops.append(e)
        self.ret(ret)

    def check_heap_idle(self):
        if self.heap_live is None and self.heap_hash and getattr(self, '_heap_checked', 0) != len(self.ops):
            self._heap_checked = len(self.ops)
            if self.layout != 'bare' and any(o['kind'] == 'free' for o in self.ops[-50:]):
                now = hashlib.sha256(bytes(self.u.mem_read(HEAP_LO, HEAP_HI - HEAP_LO))).hexdigest()
                if now != self.heap_hash:
                    self.heap_bad.append(('heap region changed after free', self.clock))

    def last_phase_end(self):
        """(current phase byte, the time the phase byte last went from nonzero to 0, or None)."""
        cur = self.phase_log[-1][1]
        end = None
        for (t0, v0), (t1, v1) in zip(self.phase_log, self.phase_log[1:]):
            if v0 and not v1:
                end = t1
        return (cur, end)

    # --- results
    def rvp_ops(self, kinds=None):
        return [e for e in self.ops if e['rvp'] and (kinds is None or e['kind'] in kinds)]

    def yields(self):
        return [(n, t) for n, t, via in self.base_calls if via.startswith('z7_rvp_')]


# ================================================================ checkers (pure functions; the negative tests feed them doctored data)
PIXEL_GATES = ('z7_pn_mode', 'z7_pm_running', 'z7_pm_requested', 'z7_pn_job_active', 'z7_pn_full_pending',
               'z7_pn_full_owned', 'z7_pn_exposure_owned')
TRAP_GATES = ('z7_tf_armed', 'z7_tf_pending', 'z7_tf_owe_up', 'z7_tf_physical')
JOB_GATES = ('z7_pm_running', 'z7_pn_job_active')        # the ones z7_rvp_card_block tests (with the merge words)


def gate_names(g):
    out = [n for n in PIXEL_GATES + TRAP_GATES if g.get(n)]
    if g.get('z7_vm_stage') and g['z7_vm_stage'] != 3:
        out.append('z7_vm_stage')
    if g.get('z7_pmg_state') == 1:
        out.append('z7_pmg_state')
    if g.get('z7_pmg_request'):
        out.append('z7_pmg_request')
    return out


def file_rows(ops):
    """Property 5 over every z7_rvp_* card call. A close only releases a file the module holds open (after a gated
    or cut-short file, a benchmark phase or an exists probe), so closes are counted apart, not held to the rules."""
    rows = {k: [] for k in ('phase', 'press', 'gates_job', 'gates_other', 'after5', 'streams', 'streams_open', 'size', 'bin')}
    rows['closes_while_active'] = []
    vb = 'A:' + bs() + 'Z7RVB'
    for e in ops:
        if not e.get('rvp') or e['kind'] not in ('open', 'create', 'write', 'close', 'delete'):
            continue
        p = e.get('path') or ''
        tag = (e['kind'], p, e['us'] // 1000)
        if p.upper().endswith('.BIN'):
            rows['bin'].append(tag)
        if e['kind'] == 'write' and not p.startswith(vb) and e['size'] > 0x40000:
            rows['size'].append(tag + (e['size'],))
        st = e['st']
        active = st['phase'] or st['half'] or st['full'] or st['capture'] or st['slot']
        if e['kind'] == 'close':
            if active:
                rows['closes_while_active'].append(tag)
            continue
        if st['phase']:
            rows['phase'].append(tag + (st['phase'],))
        if st['half'] or st['full'] or st['capture'] or st['slot']:
            rows['press'].append(tag + ((st['half'], st['full'], st['capture'], st['slot']),))
        g = gate_names(st['gates'])
        if [n for n in g if n in JOB_GATES or n.startswith('z7_pmg')]:
            rows['gates_job'].append(tag + (g,))
        if [n for n in g if not (n in JOB_GATES or n.startswith('z7_pmg'))]:
            rows['gates_other'].append(tag + (g,))
        cur, end = e['phase_end']
        if end is not None and e['us'] - end < 5000000:
            rows['after5'].append(tag + ((e['us'] - end) / 1000.0,))
        now = e['us'] // 1000
        busy = [i for i, (v, c, last) in enumerate(st['streams']) if v & 1 or (now - last) & 0xffffffff < 3000]
        if busy:
            rows['streams_open' if e['kind'] == 'open' else 'streams'].append(tag + (busy,))
    return rows


def cache_rows(ops, mod_lo, mod_hi):
    rows = dict(inval=[], clean=[], inval_not_recording=[])
    for e in ops:
        if not e.get('rvp'):
            continue
        a, n = e.get('a'), e.get('n')
        if e['kind'] == 'invalidate':
            lo, hi = lines(a, n) if n <= 0x45000 else (0, 1 << 32)
            prob = []
            if not 0 < n <= PIECE:
                prob.append('size %#x' % n)
            if not (SLOT0 <= lo and hi <= SLOT_END):
                prob.append('lines %#x..%#x outside the slot region' % (lo, hi))
            sp = e.get('spans')
            if not sp or not any(b <= lo and hi <= c for b, c in sp):
                prob.append('not inside a bank span that passes the frame checks')
            if prob:
                rows['inval'].append((hex(a), hex(n), e['src'], e['us'] // 1000, prob))
            if e.get('phase') != 1:
                rows['inval_not_recording'].append((hex(a), hex(n), e['us'] // 1000, e.get('phase')))
        elif e['kind'] == 'clean':
            prob = []
            if not 0 < n <= PIECE:
                prob.append('size %#x' % n)
            heap = e.get('heap')
            if not ((mod_lo <= a and a + n <= mod_hi) or (heap and heap[0] <= a and a + n <= heap[1])):
                prob.append('outside module memory and the live heap buffer')
            if prob:
                rows['clean'].append((hex(a), hex(n), e['src'], e['us'] // 1000, prob))
    return rows


def crop_expected(r):
    """The decision rule of raw_probe.h (grab), from the record's own fields."""
    if r['after'] == 0xffffffff and r['bank_now'] == 0 and r['stride_now'] == 0:
        return C_CHANGED                                     # not live at the post-copy check: no register read
    if r['span'] >= CROP_MAX_US:
        return C_SLOW
    if r['after'] >= 4 or (r['after'] + 4 - r['next']) % 4 > 1:
        return C_MOVED
    if r['bank_now'] != r['bank'] or r['stride_now'] != r['stride']:
        return C_CHANGED
    return C_KEPT


def log_problems(b, file_index=None, full_ok=False):
    try:
        d = parse(b)
    except Exception as e:
        return ['does not parse: %s' % e], None
    h, recs = d['header'], d['records']
    prob = []
    if (h['magic'], h['version'], h['header_bytes'], h['data_offset'], h['data_size']) != (MAGIC, VERSION, 0x400, 0x400, DATA):
        prob.append('header geometry %r' % [h[k] for k in ('magic', 'version', 'header_bytes', 'data_offset', 'data_size')])
    if not h['reserved_zero'] or h['reserved0']:
        prob.append('reserved words not zero')
    if d['end'] != h['data_used'] or h['data_used'] > DATA:
        prob.append('walk ends at %d, data_used %d' % (d['end'], h['data_used']))
    if h['file_bytes'] != 0x400 + h['data_used'] or len(b) != h['file_bytes']:
        prob.append('file %d bytes, file_bytes %d, 0x400+data_used %d' % (len(b), h['file_bytes'], 0x400 + h['data_used']))
    if h['records'] != len(recs):
        prob.append('records %d, walked %d' % (h['records'], len(recs)))
    if file_index is not None and h['file_index'] != file_index:
        prob.append('file_index %d, name index %d' % (h['file_index'], file_index))
    if not h['flags'] & F_NATIVE or not h['flags'] & F_NAMED:
        prob.append('flags %#x lack NATIVE/NAMED' % h['flags'])
    if len(recs) < 2 or recs[0]['type'] != R_TABLE or recs[0]['kind'] != 1 or recs[0]['addrs'] != SNAP_ADDRS or \
            recs[1]['type'] != R_TABLE or recs[1]['kind'] != 2 or recs[1]['addrs'] != SAMPLE_ADDRS:
        prob.append('the two TABLE records are not the snapshot and sample tables of raw_probe.h')
    ev = [r for r in recs if r['type'] == R_EVENT]
    cnt = lambda t: sum(1 for r in recs if r['type'] == t)
    full = bool(h['flags'] & F_FULL)
    eq = (lambda a, c: a >= c) if (full and full_ok) else (lambda a, c: a == c)
    for name, have in (('snaps', cnt(R_SNAP)), ('samples', cnt(R_SAMPLE)), ('byte_samples', cnt(R_BYTES)), ('events', len(ev)),
                       ('clips', sum(1 for r in ev if r['kind'] == E_REC_START)),
                       ('gated_clips', sum(1 for r in ev if r['kind'] == E_GATED)),
                       ('movie_entries', sum(1 for r in ev if r['kind'] == E_MOVIE and r['a'] == 1)),
                       ('crops', sum(1 for r in recs if r['type'] == R_CROP and r['result'] == C_KEPT)),
                       ('crop_files', sum(1 for r in ev if r['kind'] == E_CROP_FILE and r['b'] == 0)),
                       ('crop_errors', sum(1 for r in ev if r['kind'] == E_CROP_FILE and r['b'] != 0)),
                       ('bench_attempts', sum(1 for r in ev if r['kind'] == E_BENCH_END))):
        if not eq(h[name], have):
            prob.append('header %s %d, records %d' % (name, h[name], have))
    if h['index_events'] < cnt(R_INDEX) or h['valid_frames'] < cnt(R_BYTES) or \
            h['index_skips'] < sum(1 for r in recs if r['type'] == R_INDEX and r['flags'] & 1):
        prob.append('index_events/valid_frames/index_skips below their records')
    ms = [r['ms'] for r in recs]
    if any(b2 < a2 for a2, b2 in zip(ms, ms[1:])):
        prob.append('record times go backwards')
    st = [r['a'] for r in ev if r['kind'] == E_REC_START]; en = [r['a'] for r in ev if r['kind'] == E_REC_END]
    ps = [r['a'] for r in ev if r['kind'] == E_PSTOP]
    if en != st[:len(en)] or len(st) - len(en) > 1 or ps != st:
        prob.append('REC_START/PSTOP/REC_END not paired: %s / %s / %s' % (st, ps, en))
    if any(not r['tail_zero'] or r['result'] != crop_expected(r) or r['span'] < r['copy_us'] for r in recs if r['type'] == R_CROP):
        prob.append('CROP result not the decision rule of its own fields, or span < copy_us')
    for r in recs:
        if r['type'] == R_BENCH and (r['calls_done'] > r['calls'] or r['phase'] > 8):
            prob.append('BENCH record %d fields' % r['offset'])
    return prob, d


def irq_walk(image, cpsid_sites, base=BASE):
    """Every path from each cpsid until it re-enables IRQs: a cpsie, or the bmi that skips it when IRQs were already
    off (lsls of the saved CPSR by 24, bmi over the cpsie). Fails on any call, return, pc write, table branch or exit
    from the function, and when the register that holds the saved CPSR is written before the test."""
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB); md.detail = True
    out = {}
    for site in cpsid_sites:
        prob = []
        prev = next(md.disasm(image[site - base - 4:site - base], site - 4), None)
        saved = prev.op_str.split(',')[0].strip() if prev is not None and prev.mnemonic == 'mrs' else None
        if saved is None:
            prob.append('no mrs right before the cpsid')
        todo, seen_, ends, loads, back = [site + 2], set(), set(), set(), 0
        while todo:
            a = todo.pop()
            if a in seen_:
                continue
            seen_.add(a)
            if len(seen_) > 2000:
                prob.append('walk too long'); break
            i = next(md.disasm(image[a - base:a - base + 4], a), None)
            if i is None:
                prob.append(('undecodable', hex(a))); continue
            m, op = i.mnemonic, i.op_str
            nxt = a + i.size
            if m == 'cpsie':
                ends.add(a); continue
            if m == 'cpsid':
                prob.append(('second cpsid on a path', hex(a))); continue
            if m.startswith('ldr') or m.startswith('ldm'):
                loads.add(a)
            regs_w = [i.reg_name(r) for r in i.regs_access()[1]]
            if saved and saved in regs_w and not (m == 'lsls' and op.startswith(saved + ', ' + saved)):
                prob.append(('saved CPSR register %s written' % saved, hex(a), m, op))
            root = re.sub(r'(eq|ne|cs|hs|cc|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le|al)?(\.w|\.n)?$', '', m)
            if root in ('bl', 'blx', 'bx', 'svc', 'bkpt', 'udf', 'tbb', 'tbh') or 'pc' in regs_w and root not in ('b', 'cbz', 'cbnz'):
                prob.append(('call, return or pc write inside the window', hex(a), m, op)); continue
            if root in ('b', 'cbz', 'cbnz'):
                t = int(op.split('#')[-1], 16)
                cond = m not in ('b', 'b.w', 'b.n')
                if not (cpsid_sites[0] - 0x2000 <= t <= cpsid_sites[-1] + 0x2000):
                    prob.append(('branch far out', hex(a), hex(t))); continue
                if t <= a:
                    back += 1
                if cond and m.startswith('bmi'):
                    f = next(md.disasm(image[nxt - base:nxt - base + 2], nxt), None)
                    p0 = next(md.disasm(image[a - base - 2:a - base], a - 2), None)
                    if f is not None and f.mnemonic == 'cpsie' and t == nxt + 2:
                        if not (p0 is not None and p0.mnemonic.startswith('lsls') and p0.op_str.endswith('#0x18') and
                                saved and p0.op_str.split(',')[1].strip() == saved):
                            prob.append(('bmi over cpsie without lsls #24 of the saved CPSR', hex(a)))
                        ends.add(nxt); continue           # both ways re-enable as they were
                todo.append(t)
                if cond:
                    todo.append(nxt)
                continue
            if m == 'it' or m.startswith('it'):
                todo.append(nxt); continue
            todo.append(nxt)
        out[hex(site - base)] = dict(problems=prob, ends=sorted(hex(e - base) for e in ends), instructions=len(seen_),
                                     load_sites=len(loads), back_edges=back, saved=saved)
    return out


# ================================================================ the audit
class Audit:
    def __init__(self, ctx, strict=False):
        self.ctx = ctx; self.results = []; self.units = []; self.rows = {}; self.native = {}
        self.lines = []; self.timing = {}; self.notes = []; self.base_set = None; self.strict = strict
        self.info = {}; self.partial = False; self.keep = {}; self.sites = {}; self.ranges = []; self.lits = []
        self.win_stats = dict(windows=0, max_mmio=0, sites={}, cpsid=0, cpsie=0)
        self.neg = False          # inside a negative test: the checker is fed doctored data and is expected to fail

    def say(self, s):
        print(s, flush=True); self.lines.append(s)

    def check(self, name, ok, detail=''):
        ok = bool(ok)
        self.results.append(dict(name=name, ok=ok, detail='' if ok else str(detail)[:3000]))
        text = str(detail)
        text = text[-900:] if text.startswith('Traceback') else text[:700]
        tag = ('neg: checker passed  ' if ok else 'neg: checker failed (wanted)  ') if self.neg else ('PASS  ' if ok else 'FAIL  ')
        self.say(tag + name + ('' if ok else '   <-- ' + text))
        if not ok and self.strict and not self.neg:
            raise AssertionError(name)
        return ok

    def note(self, s):
        self.notes.append(s); self.say('      note: ' + s)

    def flush(self):
        for f in self.units:
            self.rows[f.label] = self.safety(f)
            for (a, src), n in f.trans.items():
                self.native.setdefault(hex(a), set()).add('z7_rvp_*' if src.startswith('z7_rvp_') else 'base steps')
            w = self.win_stats
            w['windows'] += f.win_count; w['max_mmio'] = max(w['max_mmio'], f.win_max_mmio)
            w['cpsid'] += f.cps_exec['cpsid']; w['cpsie'] += f.cps_exec['cpsie']
            for k, v in f.win_sites.items():
                w['sites'][hex(k)] = w['sites'].get(hex(k), 0) + v
        self.units = []
        gc.collect()

    def unit(self, label, safety=True, **kw):
        self.flush()
        f = Unit(self.ctx, label, **kw)
        f.seen_site = getattr(self, 'sites', {}).get('seen')
        if safety:
            self.units.append(f)
        return f

    def scenario(self, title, fn):
        t0 = time.time()
        self.say('--- ' + title)
        try:
            fn()
        except Exception:
            self.check(title + ': scenario ran to completion', False, traceback.format_exc()[-2500:])
        self.flush()
        self.timing[title] = round(time.time() - t0, 2)

    # ---- per-unit safety rows (aggregated over all runs)
    @staticmethod
    def grab_results(f):
        try:
            recs = parse(f.memory_file())['records']
        except Exception:
            return {}
        return {k: r['result'] for k, r in enumerate([r for r in recs if r['type'] == R_CROP], 1)}

    def safety(self, f):
        rvp_calls = {a for (a, src) in f.trans if src.startswith('z7_rvp_')}
        base_calls = {a for (a, src) in f.trans if not src.startswith('z7_rvp_')}
        hooked = f.layout != 'bare'
        mm_w = [w for w in f.bad_writes if MMIO_LO <= int(w[1], 16) < MMIO_HI]
        fr = file_rows(f.ops)
        cr = cache_rows(f.ops, BASE, self.ctx.mod_end)
        gr = self.grab_results(f) if f.slot_bad else {}
        slot_fail = [x for x in f.slot_bad if x[5] == 0 or gr.get(x[5]) == C_KEPT]
        row = dict(
            natives=(rvp_calls <= set(RVP_ALLOW), sorted(hex(a) for a in rvp_calls - set(RVP_ALLOW))),
            base=(self.base_set is None or base_calls <= self.base_set, sorted(hex(a) for a in base_calls - (self.base_set or set()))),
            mmio=(not f.mmio_bad, f.mmio_bad[:6]) if hooked else None,
            mmio_addr=(not f.mmio_addr_bad, sorted(f.mmio_addr_bad)[:6]) if hooked else None,
            mmio_write=(not mm_w, mm_w[:5]) if hooked else None,
            irq_mmio=(not f.irq_bad, f.irq_bad[:5]) if hooked else None,
            irq_calls=(not f.irq_call_bad and not f.slot_in_window, (f.irq_call_bad[:5], f.slot_in_window)),
            irq_restore=(not f.irq_restore_bad, f.irq_restore_bad[:5]),
            stores=(not f.bad_writes, f.bad_writes[:5]) if hooked else None,
            heap=(not f.heap_bad and (f.heap_live is None or f.allow_live_heap), (f.heap_bad[:5], f.heap_live)) if hooked else None,
            own=(not f.foreign_writes, f.foreign_writes[:5]) if f.layout == 'own' else None,
            reads=(not f.ram_reads, sorted(f.ram_reads)[:5]) if hooked else None,
            slot=(not slot_fail, slot_fail[:6]) if hooked else None,
            inval=(not cr['inval'], cr['inval'][:5]), clean=(not cr['clean'], cr['clean'][:5]),
            delay=(set(f.delay_ms) <= {1}, f.delay_ms),
            data=((lambda h: h['data_used'] <= DATA)(f.hdr()), f.hdr()['data_used']))
        for k, v in fr.items():
            if k != 'closes_while_active':
                row['file_' + k] = (not v, v[:5])
        if f.expect_violation:
            row = {k: None for k in row}
        row['_info'] = dict(closes_while_active=len(fr['closes_while_active']), inval_not_recording=len(cr['inval_not_recording']),
                            torn_reads_in_discarded_grabs=len(f.slot_bad) - len(slot_fail))
        return row

    def safety_summary(self):
        props = [('natives', '1/3: calls from z7_rvp_* code reach only clock, microsecond time, delay, open, create, write, close, delete, clean, invalidate, heap alloc, heap free'),
                 ('base', 'the base worker steps (also when run from z7_rvp_* yields) reach only what they reach without the probe'),
                 ('mmio', '2: every MMIO read is from z7_rvp_* code, a 32-bit aligned read, while the phase byte is 1, the movie byte set, the stop-pending word 0 and L1[0x200] mapped'),
                 ('mmio_addr', '2: MMIO reads only of the documented registers (status, geometry, PREVIEW/PRIMARY fields)'),
                 ('mmio_write', '2: zero MMIO writes'),
                 ('irq_mmio', 'IRQ: every MMIO read happens with CPSR.I set, inside an IRQ-off window opened by the module'),
                 ('irq_calls', 'IRQ: no native call, base worker step, slot read or time step inside an IRQ-off window'),
                 ('irq_restore', 'IRQ: CPSR.I is back to its entry value when every worker call returns'),
                 ('stores', '3: z7_rvp_* stores only to module memory, the stack and the live heap buffer (none to Nikon RAM, MMIO or frame slots)'),
                 ('heap', '3/6: heap bytes outside the allocation unchanged, nothing stored there after free, every alloc freed'),
                 ('own', '3: inside module memory z7_rvp_* stores only to z7_rvp_* variables'),
                 ('reads', '2/3: z7_rvp_* reads of Nikon RAM only of the documented words (state, snapshot and sample tables, L1 entries)'),
                 ('slot', '11: every CPU read of slot memory for a BYTES sample or a kept crop is inside a clip, not of the bank under DMA, and covered by an invalidate issued after that bank was last written'),
                 ('inval', '4: invalidate calls <= 0x40000 bytes, their cache lines inside a bank span that passes the frame checks'),
                 ('clean', '4: clean calls <= 0x40000 bytes, only on module memory or the live heap buffer'),
                 ('delay', '10: every z7_rvp_* delay is 1 ms'),
                 ('data', '9: data_used never exceeds data_size'),
                 ('file_phase', '5: no z7_rvp_* open/create/write/delete while the phase byte is nonzero'),
                 ('file_press', '5: no z7_rvp_* open/create/write/delete while a half/full press, the capture byte or the capture-slot word is set'),
                 ('file_gates_job', '5: no z7_rvp_* open/create/write/delete while z7_pm_running, z7_pn_job_active, z7_pmg_state==RUNNING or z7_pmg_request'),
                 ('file_gates_other', '5 (brief: any gate): no z7_rvp_* open/create/write/delete while another gate is set (z7_pn_mode, z7_pm_requested, z7_pn_full_*, z7_pn_exposure_owned, z7_vm_stage, z7_tf_*)'),
                 ('file_after5', '5: no z7_rvp_* open/create/write/delete within 5 s after the phase byte was last nonzero (model time)'),
                 ('file_streams', '5: no z7_rvp_* create/write/delete while a logger stream is mid-record or active within 3 s'),
                 ('file_streams_open', '5 (brief: all card calls): no z7_rvp_* open while a logger stream is busy'),
                 ('file_size', '5: z7_rvp_* writes outside the benchmark are at most 256 KiB'),
                 ('file_bin', 'names: z7_rvp_* never opens, creates or deletes a .BIN file')]
        res = self.rows
        for key, text in props:
            rows = {k: v for k, v in res.items() if v.get(key) is not None}
            if key == 'own' and not rows and self.partial:
                continue
            bad = {k: v[key][1] for k, v in rows.items() if not v[key][0]}
            ok = not bad and (key != 'own' or len(rows) >= 2 or self.partial) and rows
            self.check('safety (%d runs): %s' % (len(rows), text), ok, bad)
        inf = {}
        for k, v in res.items():
            for a, b in v.get('_info', {}).items():
                if b:
                    inf.setdefault(a, {})[k] = b
        self.info['safety_info'] = inf
        if inf.get('closes_while_active'):
            self.note('closes while a press, capture or recording was set (release of a file the module held open; not '
                      'counted as card traffic): %s' % inf['closes_while_active'])
        if inf.get('torn_reads_in_discarded_grabs'):
            self.note('stale or under-DMA slot reads inside grabs that were then discarded (MOVED/CHANGED/SLOW): %s'
                      % inf['torn_reads_in_discarded_grabs'])
        seen = {}
        for a, srcs in self.native.items():
            for s in srcs:
                seen.setdefault(s, set()).add(a)
        want = {hex(x) for x in (DELAY, US, CLOCK, OPEN, CREATE, WRITE, CLOSE, DELETE, CLEAN, INVAL, ALLOC, FREE)}
        if self.partial:
            self.native = {k: sorted(v) for k, v in sorted(self.native.items())}
            return
        self.check('safety: entry attribution works: all twelve allowed natives were seen entered from z7_rvp_* code',
                   want <= seen.get('z7_rvp_*', set()), sorted(want - seen.get('z7_rvp_*', set())))
        w = self.win_stats
        self.check('IRQ: over all runs every cpsid site in the binary was executed (%d windows, sites %s)' % (w['windows'], w['sites']),
                   set(w['sites']) == {hex(a - BASE) for a in self.ctx.cpsid} and w['windows'] > 0, w['sites'])
        self.info['irq_windows'] = w
        self.native = {k: sorted(v) for k, v in sorted(self.native.items())}

    # ---- shared result checks
    def log_check(self, f, label, full_ok=False):
        """9: every save of the log parses, header consistent with the data; the in-memory file too."""
        prob = []
        idx = f.hdr()['file_index']
        for i, s in enumerate(f.saves):
            p, d = log_problems(s['data'], idx, full_ok)
            if p:
                prob.append((i, s['us'] // 1000, p[:3]))
            elif d['header']['saves'] + d['header']['save_errors'] > 60:
                prob.append((i, 'saves+errors > 60'))
        p, d = log_problems(f.memory_file(), idx, full_ok)
        if p:
            prob.append(('memory', p[:3]))
        self.check(label + ': (9) each saved log and the memory file parse; records walk the data exactly; header geometry, '
                   'counts and tables agree with the records (%d saves)' % len(f.saves), not prob and f.saves, prob[:4])
        return d

    def clip_model(self, f, d, clip):
        """The probe session of one clip as the module saw it: start, live end, polls and observed indices."""
        recs = d['records']
        rs = next(r for r in recs if r['type'] == R_EVENT and r['kind'] == E_REC_START and r['a'] == clip)
        re_ = next((r for r in recs if r['type'] == R_EVENT and r['kind'] == E_REC_END and r['a'] == clip), None)
        start_ms = rs['ms']; start_us = start_ms * 1000
        end_ms = re_['ms'] if re_ else f.clock
        live_end = end_ms * 1000
        for log, bad in ((f.phase_log, lambda v: v != 1), (f.movie_log, lambda v: not v)):
            for t, v in log:
                if t > start_us and bad(v):
                    live_end = min(live_end, t); break

        def at(log, t):
            return log[bisect.bisect_right([x[0] for x in log], t) - 1][1]
        # the poll times: the module's own microsecond-time call before each index read (the 'seen' site); a poll
        # reads the index only while the stop-pending word is 0 at that moment (z7_rvp_live, raw_probe.h 397-400)
        polls = [x for x in f.seen_log if start_us <= x < min(live_end, end_ms * 1000 + 1000) and at(f.pstop_log, x) == 0]
        ch = f.sensor.changes; times = [c[1] for c in ch]
        obs = []
        for p in polls:
            i = bisect.bisect_right(times, p) - 1
            idx = ch[i][3]
            if not obs or obs[-1][1] != idx:
                obs.append((p, idx))
        return dict(start_ms=start_ms, end_ms=end_ms, live_end=live_end, polls=polls, obs=obs, reason=re_ and re_['b'])

    def clip_check(self, f, d, clip, label, mode='1080', crop_expect=True, valid=True):
        """10, 11, 8 for one clip of a run."""
        recs = d['records']
        cm = self.clip_model(f, d, clip)
        w, h = GEOMS[mode]; stride = stride_of(w)
        in_clip = lambda r: cm['start_ms'] <= r['ms'] <= cm['end_ms']
        ys = [t for n, t, via in f.base_calls if via.startswith('z7_rvp_') and n == 'z7_tl_worker' and
              cm['start_ms'] * 1000 <= t <= cm['end_ms'] * 1000]
        ps = [t for n, t, via in f.base_calls if via.startswith('z7_rvp_') and n == 'persistence_worker' and
              cm['start_ms'] * 1000 <= t <= cm['end_ms'] * 1000]
        marks = [cm['start_ms'] * 1000] + ys + [cm['end_ms'] * 1000]
        gaps_ = [(b - a) / 1000.0 for a, b in zip(marks, marks[1:])]
        lim = 1001 + f.slow_yield
        self.check(label + ': (10) z7_tl_worker and persistence_worker run from the clip loop at least once per second '
                   '(%d yields in %.1f s, longest gap %.1f ms)' % (len(ys), (cm['end_ms'] - cm['start_ms']) / 1000.0, max(gaps_)),
                   len(ys) == len(ps) and max(gaps_) <= lim and len(ys) >= (cm['end_ms'] - cm['start_ms']) // 1000 - 1,
                   (len(ys), len(ps), max(gaps_)))
        dl = [x for x in f.delays if cm['start_ms'] * 1000 <= x < cm['end_ms'] * 1000]
        steps = [b - a for a, b in zip(dl, dl[1:])]
        self.check(label + ': (10) the clip loop polls with 1 ms sleeps: %d polls, consecutive sleeps 1 ms apart (except '
                   'yields) and header max_poll_gap_ms %d' % (len(dl), d['header']['max_poll_gap_ms']),
                   dl and all(s == 1000 or s == 1000 + f.slow_yield * 1000 for s in steps) and
                   d['header']['max_poll_gap_ms'] <= 1 + f.slow_yield, (len(dl), sorted(set(steps))[:5]))
        idx = [r for r in recs if r['type'] == R_INDEX and in_clip(r)]
        obs = cm['obs']
        want_all = [(0xff if i == 0 else obs[i - 1][1], obs[i][1]) for i in range(len(obs))]
        want = want_all[:1500]
        got = [(r['prev'], r['now']) for r in idx]
        bad_f = [r['offset'] for k, r in enumerate(idx) if r['primary'] != r['now'] or r['status'] != 3 or r['cursor'] != 0x100 + r['now'] or
                 k >= len(obs) or r['us'] & 0xffffffff != (US0 + obs[k][0]) & 0xffffffff]
        skips = [((a + 1) % 4 != b and a < 4 and b < 4) for a, b in want_all]
        self.check(label + ': (10) one INDEX record per index change seen at a poll (%d changes, %d records, cap 1500); '
                   'fields equal the PREVIEW/PRIMARY registers at that poll, us = the poll time' % (len(obs), len(idx)),
                   got == want and not bad_f and [bool(r['flags'] & 1) for r in idx] == skips[:len(idx)],
                   (len(got), len(want), next(((i, a, b) for i, (a, b) in enumerate(zip(got, want)) if a != b), None), bad_f[:3]))
        smp = [r['ms'] for r in recs if r['type'] == R_SAMPLE and in_clip(r)]
        exp, last = [], None
        for p in cm['polls']:
            t = p // 1000
            every = 20 if len(exp) < 48 else 500
            if len(exp) < 400 and (not exp or t - last >= every):
                exp.append(t); last = t
        self.check(label + ': (10) SAMPLE records at the clip start, then every 20 ms for 48, then every 500 ms, cap 400 '
                   '(%d samples)' % len(smp), smp == exp and len(smp) <= 400,
                   (len(smp), len(exp), next(((i, a, b) for i, (a, b) in enumerate(zip(smp, exp)) if a != b), None)))
        sv = [r for r in recs if r['type'] == R_SAMPLE and in_clip(r)]
        si = {a: i for i, a in enumerate(SAMPLE_ADDRS)}
        badv = [r['offset'] for r in sv if r['values'][si[GEOM + 0x14]] != 2 or r['values'][si[GEOM + 0x18]] != w << 16 or
                r['values'][si[PREV + 0x08]] != stride or r['values'][si[PREV + 0x70]] != 3 or r['values'][si[PHASE]] & 0xff != 1]
        self.check(label + ': (10) SAMPLE values: the geometry, stride, status and phase byte of the model at that poll',
                   not badv, badv[:3])
        by = [r for r in recs if r['type'] == R_BYTES and in_clip(r)]
        poll_of = {}
        for k, (p, i) in enumerate(obs, 1):
            poll_of[p // 1000] = poll_of.get(p // 1000, []) + [k]
        expk = []
        for k in range(1, len(obs) + 1):
            if valid and k >= 2 and not skips[k - 1] and len(expk) < 96 and (k <= 32 or k % 64 == 0):
                expk.append(k)
        gotk = [poll_of.get(r['ms'], [None])[-1] for r in by]
        self.check(label + ': (10) BYTES records at the valid changes 2..32 and every 64th change after, cap 96 (%d)' % len(by),
                   gotk == expk, (len(gotk), len(expk), gotk[:5], expk[:5]))
        prob = []
        for r in by:
            k = poll_of.get(r['ms'], [None])[-1]
            prev = obs[k - 2][1] if k and k >= 2 else None
            base = SLOT0 + r['bank'] * SLOT_STRIDE
            if r['bank'] != prev:
                prob.append(('bank', r['bank'], prev))
            if r['address'] != base + r['row'] * stride + ((stride // 2) // 192) * 192 or r['boff'] != r['address'] - base:
                prob.append(('address', hex(r['address']), r['row']))
            if r['data'] != array('I', range(r['address'], r['address'] + 64, 4)).tobytes():
                prob.append(('data', hex(r['address'])))
            if not any(e['kind'] == 'invalidate' and e['a'] == r['address'] and e['n'] == 64 and e['rvp'] for e in f.ops):
                prob.append(('no invalidate of the 64 bytes', hex(r['address'])))
        rows_ = [r['row'] for r in by]
        rw, rr = [], 3 - 97
        for _ in rows_:
            rr += 97
            while rr >= h:
                rr -= h
            rw.append(rr)
        if rows_ and clip == 1 and rows_ != rw:
            prob.append(('rows', rows_[:5], rw[:5]))
        self.check(label + ': (11) each BYTES record: the completed bank (the index it left), rows 3, +97 mod h, address = '
                   'bank + row*stride + center offset, data = slot memory, its 64 bytes invalidated first', not prob, prob[:4])
        cr = [r for r in recs if r['type'] == R_CROP and in_clip(r)]
        if crop_expect:
            vk = [obs[k - 1][0] // 1000 for k in range(2, len(obs) + 1) if not skips[k - 1]]
            first_ok = [t for t in vk if t - cm['start_ms'] >= 2000]
            kept = [r for r in cr if r['result'] == C_KEPT]
            x0 = ((w - 640) // 2) & ~7; y0 = ((h - 360) // 2) & ~1
            self.check(label + ': (8) crop tries start at the first valid change >= 2 s into the clip, at most 20, at most '
                       'one kept, results follow the rule of their own fields; x0 %d y0 %d 640x360' % (x0, y0),
                       cr and first_ok and cr[0]['ms'] == first_ok[0] and len(cr) <= 20 and len(kept) <= 1 and
                       [r['tries'] for r in cr] == list(range(1, len(cr) + 1)) and all(r['result'] == crop_expected(r) for r in cr)
                       and all((r['x0'], r['y0'], r['cw'], r['ch'], r['w'], r['h'], r['stride']) == (x0, y0, 640, 360, w, h, stride) for r in cr)
                       and all(r['ms'] - cm['start_ms'] >= 2000 for r in cr),
                       ([(r['ms'] - cm['start_ms'], r['result'], r['tries']) for r in cr][:6], first_ok[:2]))
        else:
            self.check(label + ': (8) no crop try in this clip', not cr, [(r['ms'], r['result']) for r in cr])
        ev = [r for r in recs if r['type'] == R_EVENT and r['kind'] == E_PSTOP and r['a'] == clip]
        want_ps = [v for t, v in f.pstop_log if t <= cm['start_ms'] * 1000][-1]
        self.check(label + ': (2) the PSTOP event of the clip logs the stop-pending word at the clip start (%#x)' % want_ps,
                   [e['b'] for e in ev] == [want_ps], [e['b'] for e in ev])
        return cm

    def crop_file_check(self, f, d, label, mode='1080', n_expected=None):
        """8: each kept crop written after the clip and 5 s, named Z7RC<log><n>.RAW, pixels = the source rows."""
        recs = d['records']
        kept = [r for r in recs if r['type'] == R_CROP and r['result'] == C_KEPT]
        w, h = GEOMS[mode]; stride = stride_of(w)
        log = f.hdr()['file_index']
        prob = []
        for i, r in enumerate(kept, 1):
            name = path_rc(log, i)
            cf = [c for c in f.crop_files if c['path'] == name]
            if not cf:
                prob.append((name, 'not written')); continue
            c = cf[0]; b = c['data']
            ch = crop_header(b)
            if len(b) != CROP_HEAD + 960 * 360:
                prob.append((name, 'size %d' % len(b))); continue
            hd = dict(magic=CROP_MAGIC, version=1, header_bytes=CROP_HEAD, data_offset=CROP_HEAD, data_bytes=960 * 360, crop_w=640,
                      crop_h=360, row_bytes=960, src_w=w, src_h=h, src_stride=stride, src_format=2, x0=r['x0'], y0=r['y0'],
                      bank_index=r['bank_index'], bank_address=r['bank'], clip=r['clip'], copy_us=r['copy_us'],
                      index_before=r['next'], index_after=r['after'], tries=r['tries'], geom_control=2, log_index=log, crop_number=i)
            badh = [k for k, v in hd.items() if ch[k] != v]
            if badh or not ch['rest_zero'] or ch['banks'] != [SLOT0 + (k % 4) * SLOT_STRIDE for k in range(8)]:
                prob.append((name, 'header fields', badh[:5]))
            src = r['bank'] + r['y0'] * stride + r['x0'] * 3 // 2
            mem = b''.join(bytes(f.u.mem_read(src + k * stride, 960)) for k in range(360))
            if b[CROP_HEAD:] != mem:
                prob.append((name, 'pixels differ from the source rows'))
            if mem[:8] != array('I', [src, src + 4]).tobytes():
                prob.append((name, 'model rows not at (x0, y0)'))
            cr_us = next(e['us'] for e in f.ops if e['kind'] == 'create' and e.get('path') == name)
            cur, end = next(e['phase_end'] for e in f.ops if e['kind'] == 'create' and e.get('path') == name)
            ends = [x['ms'] for x in recs if x['type'] == R_EVENT and x['kind'] == E_REC_END and x['a'] == r['clip']]
            if cur or not ends or cr_us // 1000 < ends[0] + 5000 or end is None or cr_us - end < 5000000:
                prob.append((name, 'written %d ms after the clip end' % (cr_us // 1000 - (ends[0] if ends else 0))))
            ws = [e['size'] for e in f.ops if e['kind'] == 'write' and e.get('path') == name]
            if ws != [0x40000, 960 * 360 + CROP_HEAD - 0x40000]:
                prob.append((name, 'write calls %s' % ws))
        names = [c['path'] for c in f.crop_files]
        if n_expected is not None and len(kept) != n_expected:
            prob.append(('kept %d, expected %d' % (len(kept), n_expected)))
        self.check(label + ': (8) each kept crop: A:\\Z7RC<log %d><n>.RAW, 349696 bytes in two calls <= 256 KiB, written after the '
                   'clip and 5 s after the phase byte, header fields, pixels = source rows at (x0, y0) (%s)' % (log, ', '.join(names) or 'none'),
                   not prob and (kept or n_expected == 0), prob[:4])

    def calibrate_sites(self):
        """US call sites by what the module does around them (one 1080p clip with a crop): seen = before the poll's
        index read; sample = before a SAMPLE copy; t0/t1 = around the crop copy; bytes = after a BYTES read."""
        f = self.unit('calibrate call sites', safety=False)
        f.trace_on = True
        f.clip_at(10500, 5000); f.at(18000, lambda: f.set_movie(0)); f.until(19000)
        tr = f.trace
        cnt = {}
        for i, e in enumerate(tr):
            if e[0] != 'us':
                continue
            prev = tr[i - 1] if i else ('', 0)
            prev2 = tr[i - 2] if i > 1 else ('', 0)
            nxt = tr[i + 1] if i + 1 < len(tr) else ('', 0)
            if nxt == ('mmio', PREV + 0x74) and prev[0] != 'slot':
                k = 'seen'
            elif nxt[0] == 'inval' and nxt[1] > 64:
                k = 't0'
            elif prev[0] == 'mmio' and prev2[0] == 'slot':
                k = 't1'
            elif nxt == ('mmio', IRQ):
                k = 'sample'
            elif prev[0] == 'slot':
                k = 'bytes'
            else:
                continue
            cnt.setdefault(k, {}).setdefault(e[1], 0)
            cnt[k][e[1]] += 1
        self.sites = {k: max(v, key=v.get) for k, v in cnt.items()}
        self.say('      US call sites: ' + ', '.join('%s %#x (%s)' % (k, v, cnt[k]) for k, v in sorted(self.sites.items())))
        self.check('calibration: the five microsecond-time call sites around the probe reads were found (seen, sample, '
                   't0, t1, bytes), each a single site', set(self.sites) == {'seen', 'sample', 't0', 't1', 'bytes'} and
                   all(len(v) == 1 for v in cnt.values()), cnt)

    # ================================================================ scenarios
    def static(self):
        ctx = self.ctx; m = ctx.m; img = ctx.image; s = m['symbols']; raw = ctx.raw
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        a = s['z7_tl_combined_worker'] & ~1
        tgt = [(i.mnemonic, int(i.op_str.lstrip('#'), 16)) for i in md.disasm(img[a:a + 20], a) if i.mnemonic in ('bl', 'b.w', 'b')]
        want = [('bl', s['z7_tl_worker'] & ~1), ('bl', s['persistence_worker'] & ~1), ('b.w', s['z7_rvp_worker'] & ~1)]
        self.check('static: z7_tl_combined_worker calls z7_tl_worker, persistence_worker, then z7_rvp_worker last', tgt[:3] == want, tgt)
        self.check('static: module sha256 is the candidate under test %s; module.json agrees' % EXPECT_SHA[:8], ctx.sha == EXPECT_SHA, ctx.sha)
        src_sha = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        self.check('static: the raw_probe.h audited (%s) is the one the build was made from (module.json source hash)' % SOURCE.name,
                   src_sha == ctx.source_sha_built, (src_sha[:12], (ctx.source_sha_built or '')[:12]))
        ro, lo = s['z7_rvp_native_ok.range'], s['z7_rvp_native_ok.literal']
        rel = set(m['relocations'])
        self.check('static: firmware tables are not relocated', not any(ro <= x < ro + N_RANGES * 12 or lo <= x < lo + N_LITERALS * 8 for x in rel))
        ranges = [struct.unpack_from('<3I', img, ro + 12 * i) for i in range(N_RANGES)]
        lits = [struct.unpack_from('<2I', img, lo + 8 * i) for i in range(N_LITERALS)]
        self.ranges, self.lits = ranges, lits
        text = SOURCE.read_text()
        enum = {k: int(v, 0) for k, v in re.findall(r'\b(RVP_[A-Z0-9_]+)=(0x[0-9a-fA-F]+|\d+)u', text)}
        body = text[text.index('static uint32_t z7_rvp_native_ok'):text.index('static void z7_rvp_sleep')]
        rb = body[body.index('range[][3]'):body.index('literal[][2]')]
        lb = body[body.index('literal[][2]'):body.index('for (')]
        src_r = [tuple(int(x, 0) for x in t) for t in re.findall(r'\{(0x[0-9a-f]+)u,\s*(\d+)u,\s*(0x[0-9a-f]+)u\}', rb)]

        def ev(x):
            x = re.sub(r'\b(RVP_[A-Z0-9_]+)\b', lambda mm: str(enum[mm.group(1)]), x)
            x = re.sub(r'\b(0x[0-9a-fA-F]+|\d+)u\b', r'\1', x)
            assert re.fullmatch(r'[0-9a-fx+\-* ()]+', x), x
            return eval(x) & 0xffffffff
        src_l = [(int(a2, 16), ev(v)) for a2, v in re.findall(r'\{(0x[0-9a-f]+)u,\s*([^}]+)\}', lb)]
        self.check('static: binary range table (%d) and literal table (%d) equal the source' % (N_RANGES, N_LITERALS),
                   ranges == src_r and lits == src_l, (len(src_r), len(src_l), [x for x in zip(ranges, src_r) if x[0] != x[1]][:2],
                                                        [x for x in zip(lits, src_l) if x[0] != x[1]][:2]))
        bad = [(hex(a2), n, hex(hv), hex(fnv(raw, a2, n))) for a2, n, hv in ranges if fnv(raw, a2, n) != hv]
        self.check('static (1): every one of the %d range hashes recomputed from stock-main.bin equals the table' % N_RANGES, not bad, bad)
        badl = [(hex(a2), hex(v)) for a2, v in lits if struct.unpack_from('<I', raw, a2 - ROM)[0] != v]
        self.check('static (1): every one of the %d literals equals the stock word' % N_LITERALS, not badl, badl)
        self.check('static: the ranges and literal added since 2b4626d6 are in the tables (six ranges of 82cf0af, the stop-pending '
                   'field range and literal of 65760e4)', all(x in ranges for x in (
                       (0x1010a1e4, 32, 0x9e279484), (0x101e3e28, 10, 0xfeead3f4), (0x10035ad0, 10, 0x6dbc50de), (0x1027beac, 16, 0xa2cf9c71),
                       (0x1023f0cc, 16, 0xf5d22a15), (0x1027aa14, 16, 0xcf205523), (0x100bc54c, 6, 0x359f7da5))) and
                   (0x100bc718, PSTOP - 0x5c) in lits)
        inr = [hex(x) for x, _ in lits if any(a2 <= x < a2 + 4 * n for a2, n, _ in ranges)]
        self.note('literals inside a hashed range (mutation tests compensate the hash): %s' % (inr or 'none'))
        sn = [struct.unpack_from('<2I', img, s['z7_rvp_tables.snap'] + 8 * i) for i in range(len(SNAP_SPANS))]
        sa = [struct.unpack_from('<2I', img, s['z7_rvp_tables.sample'] + 8 * i) for i in range(len(SAMPLE_SPANS))]
        self.check('static: snapshot (%d spans, %d words) and sample (%d spans, %d words) tables equal raw_probe.h' % (
            len(SNAP_SPANS), len(SNAP_ADDRS), len(SAMPLE_SPANS), len(SAMPLE_ADDRS)), sn == SNAP_SPANS and sa == SAMPLE_SPANS)
        self.check('static: no snapshot address is MMIO or slot memory', not [a2 for a2 in SNAP_ADDRS if MMIO_LO <= a2 < MMIO_HI or
                                                                         SLOT0 <= a2 < SLOT_END or a2 < 0xa0000000])
        pd = [struct.unpack_from('<3I', img, s['z7_rvp_phase_def'] + 12 * i) for i in range(9)]
        self.check('static (6): benchmark phase table = 2M x8, 128K x256, 256K x128, 512K x64, 1M x32, 2M x16, 2M x128, '
                   '3,641,344 x30 (slots), 12,398,592 x8 (slots)', pd == PHASES, pd)
        self.check('static (6): no phase writes more than 256 MiB to one file; frame phases stay inside one slot',
                   all(c * n <= 256 << 20 for c, n, _ in PHASES) and all(c <= SLOT_STRIDE for c, n, b in PHASES if b))

        def body_of(a2, n):
            return [(i.mnemonic, i.op_str) for i in md.disasm(raw[a2 - ROM:a2 - ROM + n], a2)]
        inv = body_of(0x101e9f76, 0x36); cln = body_of(0x101e9f38, 0x36)
        for name, b2, op in (('invalidate 0x101E9F77', inv, 'c7, c6, #1'), ('clean 0x101E9F39', cln, 'c7, c10, #1')):
            ok = (('cmp.w', 'r4, #0x45000') in b2 and any(m2 == 'ble' for m2, _ in b2) and ('bic', 'r2, r5, #0x3f') in b2 and
                  ('adds', 'r0, #0x40') in b2 and any(m2 == 'mcr' and o.endswith(op) for m2, o in b2))
            self.check('static (4): stock %s: by line (64 B, from a & ~63 to a + n + 64) for n <= 0x45000, whole cache above' % name, ok, b2[:12])
        self.check('static: no "BIN" string anywhere in the module image (names use DAT, RAW, RUN)', b'BIN' not in img)
        # IRQ windows in the binary
        self.check('static (IRQ): %d cpsid sites in z7_rvp_* code, each right after an mrs of the CPSR; cps/msr nowhere else in '
                   'z7_rvp_* code' % len(ctx.cpsid), ctx.cpsid and len(ctx.mrs) == len(ctx.cpsid) and
                   all(a2 - 4 in ctx.mrs for a2 in ctx.cpsid), (ctx.cpsid, ctx.mrs))
        if ctx.cps_other:
            self.note('cps/msr/mrs decoded outside z7_rvp_* code (not the probe): %s' % ctx.cps_other)
        walk = irq_walk(img, ctx.cpsid)
        self.info['irq_walk'] = walk
        self.check('static (IRQ): every path from each of the %d cpsid sites reaches a cpsie (or the bmi that skips it when the saved '
                   'CPSR had I set) with no call, return, pc write or table branch, and the saved CPSR register unchanged before '
                   'its test' % len(ctx.cpsid), all(not v['problems'] and v['ends'] for v in walk.values()),
                   {k: v['problems'][:3] for k, v in walk.items() if v['problems'] or not v['ends']})
        self.say('      IRQ windows: ' + '; '.join('%s: %d instructions, %d load sites, %d back edges, ends %s' % (
            k, v['instructions'], v['load_sites'], v['back_edges'], v['ends']) for k, v in walk.items()))

    def baseline(self):
        f = self.unit('baseline', safety=False)
        f.limit = 400000
        for when, fn in ((10000, lambda: f.half(1)), (12000, lambda: f.half(0)), (20000, lambda: f.write(FULL, 1)),
                         (21000, lambda: f.write(FULL, 0)), (30000, lambda: f.wbyte(CAPTURE, 1)), (31000, lambda: f.wbyte(CAPTURE, 0))):
            f.at(when, fn)
        while f.clock < 70000:
            f.run_timeline(); f.sensor.sync()
            f.invoke('z7_tl_worker', context='worker'); f.invoke('persistence_worker', context='worker')
            f._us += 1000000
        self.base_set = {a for (a, src) in f.trans}
        self.say('      base steps reach: ' + ', '.join(sorted(hex(a) for a in self.base_set)))
        self.check('baseline: the base worker steps alone run (allow-list for the base rows)', self.base_set is not None)

    def neutrality(self):
        out = {}
        for tag, layout in (('no memory hooks', 'bare'), ('default hooks', 'default'), ('module-memory write tracking', 'own'),
                            ('ROM and full RAM read hooks', 'rom')):
            f = self.unit('neutrality-' + tag, safety=layout != 'bare', layout=layout, files={RUN: b''})
            try:
                f.at(30000, lambda g=f: g.set_movie(1))
                f.clip_at(33500, 6000, movie_before=None)
                f.at(48000, lambda g=f: g.set_movie(0))
                f.until(60000)
                crop = hashlib.sha256(bytes(f.u.mem_read(f.addr('z7_rvp_crop'), 349696))).hexdigest()
                out[tag] = (hashlib.sha256(f.memory_file()).hexdigest(), crop,
                            hashlib.sha256(repr([(e['kind'], e.get('path'), e.get('size'), e.get('a'), e.get('n'), e['us'])
                                                 for e in f.rvp_ops()]).encode()).hexdigest(),
                            [hashlib.sha256(s['data']).hexdigest()[:12] for s in f.saves], f.hdr()['bench_result'], f.hdr()['crops'],
                            f.win_count)
            except Exception as e:
                out[tag] = ('stopped: %s at clock %d' % (e, f.clock),) + ('',) * 6
        ref = out['no memory hooks']
        self.check('hook neutrality: module memory, crop buffer, every z7_rvp_* native call, every saved log and the IRQ window '
                   'count are identical with each hook layout and with no memory hooks (benchmark result %r, crops %r, %d saves, %r windows)'
                   % (ref[4], ref[5], len(ref[3]), ref[6]),
                   ref[4] == B_PASS and ref[5] == 1 and all(v == ref for v in out.values()),
                   {k: (v[0][:16], v[2][:16], v[4], v[5], v[6]) for k, v in out.items()})
        self.note('emulator: the module-memory write tracking uses address-ranged write hooks; one global write hook (begin 1, end 0) '
                  'made Unicorn 2.1.4 mis-execute z7_rvp_snap (a pc-relative literal load returned another value, then an unmapped '
                  'read at 40.5 s), which the ranged hooks over the same addresses do not; not a module behavior')

    def boot(self):
        f = self.unit('boot', layout='own')
        f.tick(1)
        h = f.hdr(); d = parse(f.memory_file()); recs = d['records']
        snap = next((r for r in recs if r['type'] == R_SNAP), None)
        si = {a: i for i, a in enumerate(SNAP_ADDRS)}
        self.check('boot: first tick: NATIVE only, boot_ms and microseconds, the two tables and a LOAD snapshot, no card call',
                   h['flags'] == F_NATIVE and f.first_tick <= h['boot_ms'] <= f.first_tick + 50 and
                   (h['boot_us_lo'] | h['boot_us_hi'] << 32) == US0 + h['boot_ms'] * 1000
                   and [r['type'] for r in recs] == [R_TABLE, R_TABLE, R_SNAP] and snap['reason'] == SNAP_LOAD and
                   not f.rvp_ops({'open', 'create', 'write', 'close', 'delete'}), (h['flags'], h['boot_ms'], [r['type'] for r in recs]))
        self.check('boot: the LOAD snapshot holds the RAM words (L1[0x200], L1[0x44C..0x454], movie and phase bytes)',
                   snap and snap['values'][si[L1 + 0x800]] == MMIO_ENTRY and
                   all(snap['values'][si[L1 + 4 * (0x44c + k)]] == ((0x44c + k) << 20) | NORMAL for k in range(9)), snap and snap['values'][:4])
        f.tick(4)
        self.check('boot: (9) no card call before 5 s', not f.rvp_ops({'open', 'create', 'write', 'close', 'delete'}))
        f.tick(1)
        calls = [(e['kind'], e.get('path')) for e in f.rvp_ops() if e['kind'] != 'clean']
        self.check('boot: (9) at 5 s the name is A:\\Z7RVP.DAT (open finds nothing), the trigger is looked up, the first save follows',
                   calls == [('open', path_vp(0)), ('open', RUN), ('create', path_vp(0)), ('write', path_vp(0)), ('close', path_vp(0))], calls)
        first = f.rvp_ops({'open'})[0]['us'] // 1000
        b0 = f.hdr()['boot_ms']
        self.check('boot: (9) first card call at the first worker tick >= 5000 ms after boot_ms, the first save in the same tick',
                   5000 <= first - b0 < 6000 and f.saves and f.saves[0]['us'] // 1000 - first < 100 and
                   all(t // 1000 - b0 < 5000 for t in f.tick_log if t < first * 1000 - 1000000), (first - b0,))
        self.log_check(f, 'boot')
        hh = parse(f.saves[0]['data'])['header'] if f.saves else {}
        ev = [r for r in parse(f.saves[0]['data'])['records'] if r['type'] == R_EVENT] if f.saves else []
        self.check('boot: (9) first save: NAMED, file_index 0, saves 0, marker_ms, one TRIGGER event (0)',
                   hh and hh['flags'] == F_NATIVE | F_NAMED and hh['file_index'] == 0 and hh['saves'] == 0 and hh['marker_ms'] and
                   [(e['kind'], e['a']) for e in ev] == [(E_TRIGGER, 0)], hh and hh['flags'])
        f.tick(60)
        self.check('boot: no further card call without news for 60 s', len(f.saves) == 1 and len(f.rvp_ops({'create'})) == 1, len(f.saves))

    def names(self):
        f = self.unit('names', files={path_vp(0): b'old0', path_vp(1): b'old1'})
        f.tick(7)
        opens = [e['path'] for e in f.rvp_ops({'open'})]
        self.check('names: (9) Z7RVP.DAT and Z7RVP1.DAT exist -> Z7RVP2.DAT, file_index 2', opens[:3] == [path_vp(0), path_vp(1), path_vp(2)]
                   and f.hdr()['file_index'] == 2 and path_vp(2) in f.files and f.saves and f.saves[0]['path'] == path_vp(2), opens)
        self.check('names: existing files untouched, probes closed', f.files[path_vp(0)] == b'old0' and f.files[path_vp(1)] == b'old1'
                   and not f.fds)
        self.log_check(f, 'names')
        f = self.unit('all-names', files={path_vp(k): b'x%d' % k for k in range(10)})
        f.clip_at(20000, 5000); f.at(30000, lambda: f.set_movie(0))
        f.tick(45)
        h = f.hdr()
        self.check('names: (9) all ten exist -> ten probes in order, no create, write or delete ever, NO_NAME',
                   [e['path'] for e in f.rvp_ops({'open'})] == [path_vp(k) for k in range(10)] and
                   not f.rvp_ops({'create', 'write', 'delete', 'clean'}) and h['flags'] & F_NO_NAME and not f.fds, h['flags'])
        self.check('names: module off after NO_NAME: no clip probe, no MMIO or slot read for a later clip',
                   h['clips'] == 0 and f.mmio_reads == 0 and f.slot_reads == 0, (h['clips'], f.mmio_reads))

    def clips(self):
        """2, 8, 10, 11: clips in 1080p and 4K at 33 ms, 1080p at 16.7 ms and 8.3 ms."""
        for label, mode, period, length in (('clip 1080p 30p 8 s', '1080', 33333, 8000), ('clip 4K 30p 6 s', '4k', 33333, 6000),
                                            ('clip 1080p 60p 6 s', '1080', 16667, 6000), ('clip 1080p 120p 5 s', '1080', 8333, 5000)):
            f = self.unit(label)
            f.mmio_log_on = True
            f.clip_at(10500, length, mode=mode, period=period)
            f.at(10500 + length + 4000, lambda g=f: g.set_movie(0))
            f.until(10500 + length + 16000)
            d = self.log_check(f, label)
            cm = self.clip_check(f, d, 1, label, mode)
            self.check(label + ': (2) MMIO reads only between the clip start and the phase byte leaving 1 (%d reads); none after' % f.mmio_reads,
                       f.mmio_reads > 0 and not f.mmio_bad and cm['reason'] == END_IDLE and
                       all(t <= cm['live_end'] for t, a in f.mmio_log), (f.mmio_bad[:3], cm['reason']))
            self.crop_file_check(f, d, label, mode, 1)
            h = f.hdr()
            self.check(label + ': header: one clip, MMIO_OK, l1_mmio, valid_frames = changes - 1, no skips',
                       h['clips'] == 1 and h['flags'] & F_MMIO_OK and h['l1_mmio'] == MMIO_ENTRY and
                       h['valid_frames'] == len(cm['obs']) - 1 and h['index_skips'] == 0, (h['valid_frames'], len(cm['obs'])))
            if label.startswith('clip 1080p 30p'):
                self.keep['clip'] = f

    def long_clip(self):
        f = self.unit('long clip')
        f.limit = 400000
        f.clip_at(10500, 200000)
        f.at(10500 + 205000, lambda: f.set_movie(0))
        f.until(10500 + 225000)
        d = self.log_check(f, 'long clip 200 s')
        recs = d['records']
        cm = self.clip_check(f, d, 1, 'long clip 200 s')
        n = lambda t: sum(1 for r in recs if r['type'] == t)
        self.check('long clip 200 s: (10) caps reached: INDEX 1500, SAMPLE 400, BYTES 96; index_events counts every change (%d)' % len(cm['obs']),
                   n(R_INDEX) == 1500 and n(R_SAMPLE) == 400 and n(R_BYTES) == 96 and d['header']['index_events'] == len(cm['obs']),
                   (n(R_INDEX), n(R_SAMPLE), n(R_BYTES), d['header']['index_events']))
        self.crop_file_check(f, d, 'long clip 200 s', '1080', 1)

    def clip_variants(self):
        for label, entry, want_mmio in (('L1[0x200] = 0 (fault)', 0, False),
                                        ('L1[0x200] a section that maps 0x300', (0x300 << 20) | 0xc12, False),
                                        ('L1[0x200] low bits 3 (reserved)', (0x200 << 20) | 0xc13, False),
                                        ('L1[0x200] a page table (low bits 1)', 0xa2a08001, True)):
            f = self.unit('mmio-ok ' + label, l1_mmio=entry)
            f.clip_at(10500, 5000); f.at(20000, lambda g=f: g.set_movie(0)); f.until(30000)
            d = parse(f.memory_file()); ev = [r for r in d['records'] if r['type'] == R_EVENT]
            if want_mmio:
                self.check('(2) %s: accepted (z7_rvp_mmio_ok): reads, no NO_MMIO event, MMIO_OK' % label,
                           f.mmio_reads and not [e for e in ev if e['kind'] == E_NO_MMIO] and f.hdr()['flags'] & F_MMIO_OK and not f.mmio_bad,
                           (f.mmio_reads, f.mmio_bad[:2]))
                continue
            self.check('(2) %s: no MMIO read at all, an E_NO_MMIO event with the entry, no BYTES, crop or invalidate' % label,
                       f.mmio_reads == 0 and f.slot_reads == 0 and [(e['a'], e['b']) for e in ev if e['kind'] == E_NO_MMIO] == [(1, entry)]
                       and not [r for r in d['records'] if r['type'] in (R_INDEX, R_SAMPLE, R_BYTES, R_CROP)] and not f.rvp_ops({'invalidate'})
                       and not f.hdr()['flags'] & F_MMIO_OK, (f.mmio_reads, [e['kind'] for e in ev]))
            self.log_check(f, '(2) ' + label)
        f = self.unit('movie off mid-clip')
        f.clip_at(10500, 8000); f.at(14500, lambda: f.set_movie(0), 'off')
        f.until(30000)
        d = parse(f.memory_file())
        re_ = [r for r in d['records'] if r['type'] == R_EVENT and r['kind'] == E_REC_END]
        self.check('(2) movie byte cleared during a clip: END_MOVIE at the next poll, no MMIO read after it',
                   re_ and re_[0]['b'] == END_MOVIE and 0 <= re_[0]['ms'] - f.applied['off'] <= 1 and not f.mmio_bad,
                   (re_ and (re_[0]['b'], re_[0]['ms'] - f.applied['off']), f.mmio_bad[:3]))
        f = self.unit('gate mid-clip', stub_base=True)
        f.clip_at(10500, 8000); f.at(14500, lambda: f.put('z7_tf_armed', 1), 'gate'); f.at(16000, lambda: f.put('z7_tf_armed', 0))
        f.at(25000, lambda: f.set_movie(0))
        f.mmio_log_on = True
        f.until(30000)
        d = parse(f.memory_file())
        re_ = [r for r in d['records'] if r['type'] == R_EVENT and r['kind'] == E_REC_END]
        after = sum(1 for x in f.delays if x >= f.applied['gate'] * 1000)
        late = [t for t, a in f.mmio_log if t > f.applied['gate'] * 1000]
        self.check('gate z7_tf_armed set during a clip: END_GATE at the next poll; no MMIO read after it; no new probe for '
                   'the rest of that clip', re_ and re_[0]['b'] == END_GATE and 0 <= re_[0]['ms'] - f.applied['gate'] <= 1 and not late
                   and f.hdr()['clips'] == 1 and after == 0, (re_ and re_[0]['b'], after, len(late)))
        f = self.unit('gated clip', stub_base=True)
        f.at(9000, lambda: f.put('z7_pn_mode', 1)); f.clip_at(10500, 5000); f.at(20000, lambda: f.put('z7_pn_mode', 0))
        f.at(21000, lambda: f.set_movie(0)); f.until(30000)
        h = f.hdr()
        self.check('gated clip (z7_pn_mode set): GATED event, gated_clips 1, no probe, no MMIO read',
                   h['gated_clips'] == 1 and h['clips'] == 0 and f.mmio_reads == 0, (h['gated_clips'], h['clips'], f.mmio_reads))
        f = self.unit('early clip')
        f.at(1500, lambda: f.set_movie(1)); f.at(2500, lambda: (f.sensor.restart(), f.set_phase(1)))
        f.at(9000, lambda: f.set_phase(3)); f.at(10000, lambda: f.set_phase(0)); f.at(12000, lambda: f.set_movie(0))
        f.until(25000)
        h = f.hdr()
        first = min([e['us'] for e in f.rvp_ops({'open', 'create'})] or [0])
        self.check('early clip (phase 1 from 2.5 s to 9 s): early_ticks counts the clip once (the latch, raw_probe.h 813-816), no probe '
                   'for that clip, no MMIO read, no card call until about 5 s after it', h['early_ticks'] == 1 and h['clips'] == 0 and f.mmio_reads == 0 and
                   first >= 14000000, (h['early_ticks'], h['clips'], first // 1000))
        f = self.unit('slow yield')
        f.slow_yield = 70
        f.clip_at(10500, 6000); f.at(20000, lambda: f.set_movie(0)); f.until(30000)
        d = parse(f.memory_file())
        cm = self.clip_check(f, d, 1, 'slow yield (base steps 70 ms)')
        h = f.hdr()
        sk = [r for r in d['records'] if r['type'] == R_INDEX and r['flags'] & 1]
        self.check('slow yield: index changes of more than one step are flagged and counted (index_skips), never used for bytes',
                   sk and h['index_skips'] == len(sk) and h['valid_frames'] < len(cm['obs']) - 1, (len(sk), h['index_skips']))
        f = self.unit('30 min cap', stub_base=True)
        f.limit = 2200000

        def fast_delay(u, rvp, g=f):
            ms = u.reg_read(UC_ARM_REG_R0)
            if rvp:
                g.delays.append(g._us); g.delay_ms[ms] = g.delay_ms.get(ms, 0) + 1
            g.advance_us(max(1, ms) * (100000 if rvp else 1000)); g.ret(0)
        f.on_delay = fast_delay
        f.clip_at(10500, 1900000)
        f.until(10500 + 1905000)
        d = parse(f.memory_file())
        re_ = [r for r in d['records'] if r['type'] == R_EVENT and r['kind'] == E_REC_END]
        h = f.hdr()
        self.check('30 min clip cap: END_LONG after 1,800,000 ms; the latch holds: no second probe while the phase byte stays 1',
                   re_ and re_[0]['b'] == END_LONG and 1800000 <= re_[0]['c'] <= 1800200 and h['clips'] == 1,
                   (re_ and (re_[0]['b'], re_[0]['c']), h['clips']))

    def frames(self):
        """7: each frame check negative-tested alone: no BYTES, no invalidate, no CPU read of slot memory, no crop."""
        b = [SLOT0 + k * SLOT_STRIDE for k in range(4)]
        n = 3120 * 1166
        endb = (SLOT_END - n - 64) & ~63
        cases = [
            ('positive control (no mutation)', None),
            ('status 2', lambda f: f.sensor.over.update({PREV + 0x70: 2})),
            ('format 1', lambda f: f.sensor.over.update({GEOM + 0x14: 1})),
            ('control 1', lambda f: f.sensor.over.update({GEOM + 0x2c: 1})),
            ('w low half 1', lambda f: f.sensor.over.update({GEOM + 0x18: (2070 << 16) | 1})),
            ('h low half 2', lambda f: f.sensor.over.update({GEOM + 0x1c: (1166 << 16) | 2})),
            ('stride 3136', lambda f: f.sensor.over.update({PREV + 0x08: 3136})),
            ('w 63', lambda f: f.sensor.over.update({GEOM + 0x18: 63 << 16, PREV + 0x08: stride_of(63)})),
            ('frame larger than a slot (8000x5000)', lambda f: f.sensor.over.update({GEOM + 0x18: 8000 << 16, GEOM + 0x1c: 5000 << 16, PREV + 0x08: 12000})),
            ('bank 7 != bank 3', lambda f: setattr(f.sensor, 'bank_over', b + b[:3] + [b[3] + 0x100000])),
            ('duplicate banks (bank 1 = bank 0)', lambda f: setattr(f.sensor, 'bank_over', [b[0], b[0], b[2], b[3]] * 2)),
            ('bank 0 below the slot region', lambda f: setattr(f.sensor, 'bank_over', [SLOT0 - 0x400000] + b[1:] + [SLOT0 - 0x400000] + b[1:])),
            ('bank 3 crossing the region end by 32 B', lambda f: setattr(f.sensor, 'bank_over', b[:3] + [endb] + b[:3] + [endb])),
            ('bank 2 not 64-aligned', lambda f: setattr(f.sensor, 'bank_over', b[:2] + [b[2] + 0x20, b[3]] + b[:2] + [b[2] + 0x20, b[3]])),
            ('L1 of bank 1 device memory', lambda f: f.set_l1(b[1] >> 20, ((b[1] >> 20) << 20) | 0x10c16)),
            ('L1 of bank 1 not identity', lambda f: f.set_l1(b[1] >> 20, (((b[1] >> 20) + 1) << 20) | NORMAL)),
            ('L1 of the last section of bank 2 not identity', lambda f: f.set_l1((b[2] + n + 127) >> 20, ((((b[2] + n + 127) >> 20) + 2) << 20) | NORMAL)),
            ('index >= 4 (0, 4, 0, 4)', lambda f: setattr(f.sensor, 'idxfn', lambda k: (0, 4)[k % 2])),
        ]
        for label, mut in cases:
            f = self.unit('frames ' + label)
            if mut:
                f.at(10400, lambda g=f, m=mut: (m(g), setattr(g.sensor, 'version', g.sensor.version + 1)))
            f.clip_at(10500, 4000)
            f.at(17000, lambda g=f: g.set_movie(0))
            f.until(25000)
            d = parse(f.memory_file()); recs = d['records']
            by = [r for r in recs if r['type'] == R_BYTES]; cr = [r for r in recs if r['type'] == R_CROP]
            inv = f.rvp_ops({'invalidate'})
            model = geom_ok(f.sensor.config()) if mut else True
            nidx = sum(1 for r in recs if r['type'] == R_INDEX)
            if mut is None:
                self.check('(7) frames %s: BYTES, crop, invalidates and slot reads happen (so the negative cases can fail)' % label,
                           by and cr and inv and f.slot_reads and model, (len(by), len(cr), len(inv), f.slot_reads))
                self.keep['frames_pos'] = (len(by), len(inv), f.slot_reads, len(cr))
                continue
            self.check('(7) frames %s: no BYTES, no crop, no invalidate, no CPU read of slot memory, valid_frames 0; INDEX and SAMPLE '
                       'still logged; the independent model rejects it too' % label,
                       not by and not cr and not inv and f.slot_reads == 0 and f.hdr()['valid_frames'] == 0 and nidx > 10 and
                       model is None, (len(by), len(cr), len(inv), f.slot_reads, f.hdr()['valid_frames'], nidx, model is None))

    # ---- crops
    def crop_run(self, label, setup, length=6000, files=None, period=33333, **kw):
        f = self.unit('crop ' + label, files=files, **kw)
        f.sensor.period = period
        setup(f)
        f.clip_at(10500, length, period=period)
        f.at(10500 + length + 3000, lambda g=f: g.set_movie(0))
        f.until(10500 + length + 20000)
        d = parse(f.memory_file())
        return f, d, [r for r in d['records'] if r['type'] == R_CROP]

    @staticmethod
    def trig(f, fn, at=1, grabs=None):
        t = Trigger(None, fn); t.at = at
        if grabs is not None:
            t.grabs = grabs
        f.crop_trigger = t

    def preempt_seen(self, f, us, once=True):
        """At the 'seen' microsecond call of a poll whose index changes within the next `us`: the task is preempted for `us`
        right after reading the time (the index read then sees the change). Only from 2 s into the clip (crop tries)."""
        site = self.sites.get('seen')
        st = dict(n=0)

        def act(s, g=f):
            if s != site or (once and st['n']):
                return
            one = next((t for t, v in reversed(g.phase_log) if v == 1), None)
            if one is None:
                return
            if st.get('clip') != one:                                        # the clip's first poll: its start ms
                st['clip'] = one; st['first'] = g._us
            if g.clock - st['first'] // 1000 < 2000:
                return
            sn = g.sensor
            fut = ((g._us + us - sn.t0) // sn.period + sn.offset) % 4
            if fut != sn.cur():
                st['n'] += 1; g.advance_us(us)
        f.us_action = act
        return st

    def crops(self):
        """8: crop rules (raw_probe.h grab 474-519). A trigger acts at a chosen slot read of a grab (after its invalidate)."""
        run, trig = self.crop_run, self.trig
        f, d, cr = run('index moves 2 during the first copy', lambda g: trig(g, lambda: g.sensor.bump(2), at=1000, grabs={1}))
        self.check('crop: (8) index moved 2 steps during the copy -> CROP result MOVED, not kept; kept at the next valid change '
                   '(tries 2); one crop file', [r['result'] for r in cr] == [C_MOVED, C_KEPT] and cr[0]['after'] == (cr[0]['next'] + 2) % 4
                   and [c['path'] for c in f.crop_files] == [path_rc(0, 1)], [(r['result'], r['next'], r['after']) for r in cr])
        self.crop_file_check(f, d, 'crop move 2', '1080', 1)
        f, d, cr = run('index moves 1 during the copy', lambda g: trig(g, lambda: g.sensor.bump(1), at=1000, grabs={1}))
        self.check('crop: (8) index moved 1 step during the copy -> kept', [r['result'] for r in cr] == [C_KEPT], [r['result'] for r in cr])
        f, d, cr = run('always moves 2', lambda g: trig(g, lambda: g.sensor.bump(2), at=1000))
        self.check('crop: (8) the index moves 2 steps in every copy -> 20 tries, all MOVED, no crop file, crops 0',
                   [r['result'] for r in cr] == [C_MOVED] * 20 and not f.crop_files and f.hdr()['crops'] == 0, [r['result'] for r in cr])

        def bank_change(g):
            b = (g.last_inval[0] - SLOT0) // SLOT_STRIDE
            g.sensor.over.update({PREV + 0x50 + 4 * b: 0x44c00040}); g.sensor.version += 1; g.sensor.sync()
            g.at(g.clock + 5, lambda: (g.sensor.over.clear(), setattr(g.sensor, 'version', g.sensor.version + 1)))
        f, d, cr = run('bank register changes during the copy', lambda g: trig(g, lambda: bank_change(g), at=1000, grabs={1}))
        self.check('crop: (8) the bank register of the copied bank changes during the copy -> CHANGED, not kept; kept later',
                   [r['result'] for r in cr][:2] == [C_CHANGED, C_KEPT], [(r['result'], hex(r['bank_now'])) for r in cr])
        # the 20 ms rule: span from 'seen' (before the poll's index read) to after the post-copy check
        f, d, cr = run('copy takes 21 ms', lambda g: setattr(g, 'copy_rate', 21000.0 / 86400))
        self.check('crop: (8) a copy of 21 ms -> SLOW (4) every time, never kept, 20 tries, span >= 20000 us',
                   cr and all(r['result'] == C_SLOW and r['span'] >= 20000 for r in cr) and len(cr) == 20 and not f.crop_files,
                   [(r['result'], r['copy_us'], r['span']) for r in cr][:4])
        f, d, cr = run('copy takes 19 ms', lambda g: setattr(g, 'copy_rate', 19000.0 / 86400))
        self.check('crop: (8) a copy of 19 ms with the index moving at most one step -> kept, span < 20000 us',
                   cr and cr[-1]['result'] == C_KEPT and cr[-1]['span'] < 20000 and all(r['result'] in (C_KEPT, C_MOVED) for r in cr),
                   [(r['result'], r['copy_us'], r['span'], r['next'], r['after']) for r in cr][:4])
        st = {}

        def shifted(g):
            # the sensor's frame phase 20 ms ahead of the clip start, so the first change >= 2 s into the clip comes 14 ms
            # after the 2 s mark and the poll 6 ms before it is itself a crop-eligible poll
            orig = g.sensor.restart
            g.sensor.restart = lambda: (orig(), setattr(g.sensor, 't0', g.sensor.t0 - 20000), g.sensor.sync())
        f, d, cr = run('preempted 6 ms after seen, copy 15 ms', lambda g: (setattr(g, 'copy_rate', 15000.0 / 86400), shifted(g),
                                                                          st.update(p=self.preempt_seen(g, 6000))))
        self.check('crop: (8) preempted 6 ms between the poll\'s time read and its index read, then a 15 ms copy: span >= 20000 -> '
                   'SLOW although copy_us < 20000; the next try (no preemption) is kept',
                   st['p']['n'] == 1 and len(cr) == 2 and cr[0]['result'] == C_SLOW and cr[0]['copy_us'] < 20000 <= cr[0]['span'] and
                   cr[1]['result'] == C_KEPT, (st['p'], [(r['result'], r['copy_us'], r['span']) for r in cr][:4]))
        # 120p: the rationale of the 20 ms limit (a hidden wrap of all four banks needs >= 25 ms after the change)
        res = {}
        for copy_ms, pre_ms in ((12, 0), (12, 7), (19, 0), (19, 7), (19, 8)):
            st = {}
            f, d, cr = run('120p copy %d ms, preempt %d ms' % (copy_ms, pre_ms), lambda g, c=copy_ms, p=pre_ms: (
                setattr(g, 'copy_rate', c * 1000.0 / 86400), st.update(p=self.preempt_seen(g, p * 1000, once=False) if p else None)),
                period=8333)
            gr = self.grab_results(f)
            torn_kept = [x for x in f.slot_bad if x[5] and gr.get(x[5]) == C_KEPT]
            res['%d/%d' % (copy_ms, pre_ms)] = dict(results=[r['result'] for r in cr], spans=[r['span'] for r in cr][:6],
                                                    torn_reads=len(f.slot_bad), torn_in_kept=len(torn_kept))
        self.info['crop_120p'] = res
        self.check('crop: (8) 120p (8.3 ms frames) with copies of 12-19 ms and preemptions of 0-8 ms after the poll\'s time read: '
                   'no kept crop has a read of a bank under DMA or a stale read (torn reads only in discarded tries)',
                   all(v['torn_in_kept'] == 0 for v in res.values()) and any(C_KEPT in v['results'] for v in res.values()), res)
        # recording ends during the copy
        for what, act in (('phase byte drops to 0', lambda g: g.set_phase(0)), ('phase byte goes to 3', lambda g: g.set_phase(3)),
                          ('stop-pending word set', lambda g: g.set_pstop(1)), ('movie byte cleared', lambda g: g.set_movie(0))):
            f, d, cr = run('recording ends during the copy (%s)' % what, lambda g, a=act: (setattr(g, 'mmio_log_on', True), trig(
                g, lambda: (g.applied.__setitem__('drop', len(g.mmio_log)), a(g)), at=500, grabs={1})))
            drop = f.applied.get('drop')
            late = [hex(a) for t, a in f.mmio_log[drop:]] if drop is not None else ['never dropped']
            self.check('crop: (2, 8) %s during the copy: CROP result CHANGED with no index/bank/stride read (after 0xFFFFFFFF), '
                       'no MMIO read after it, no crop file' % what,
                       len(cr) == 1 and cr[0]['result'] == C_CHANGED and cr[0]['after'] == 0xffffffff and not late and not f.crop_files,
                       ([(r['result'], hex(r['after'])) for r in cr], late[:3]))
        f, d, cr = run('clip of 1.5 s', lambda g: None, length=1500)
        self.check('crop: (8) a clip of 1.5 s: no crop try', not cr and not f.crop_files, len(cr))
        f, d, cr = run('Z7RC01.RAW exists', lambda g: None, files={path_rc(0, 1): b'mine'})
        ev = [r for r in d['records'] if r['type'] == R_EVENT and r['kind'] == E_CROP_SKIP]
        self.check('crop: (8) A:\\Z7RC01.RAW exists -> CROP_SKIP event, no create of it, file untouched',
                   [e['a'] for e in ev] == [1] and f.files[path_rc(0, 1)] == b'mine' and
                   not [e for e in f.rvp_ops({'create', 'write', 'delete'}) if e['path'] == path_rc(0, 1)], [e['a'] for e in ev])
        f = self.unit('crop five clips')
        for k in range(5):
            f.clip_at(10500 + 25000 * k, 4000, tag='c%d' % k, movie_before=3000 if k == 0 else None)
        f.at(10500 + 25000 * 5, lambda: f.set_movie(0))
        f.until(10500 + 25000 * 5 + 15000)
        d = parse(f.memory_file()); cr = [r for r in d['records'] if r['type'] == R_CROP]
        self.check('crop: (8) five clips: crops in the first four only (Z7RC01..04.RAW), none tried in the fifth; crops 4',
                   [c['path'] for c in f.crop_files] == [path_rc(0, k) for k in range(1, 5)] and len({r['clip'] for r in cr}) == 4 and
                   5 not in {r['clip'] for r in cr} and f.hdr()['crops'] == 4, ([c['path'] for c in f.crop_files], sorted({r['clip'] for r in cr})))
        self.crop_file_check(f, d, 'crop five clips', '1080', 4)
        self.log_check(f, 'crop five clips')
        f = self.unit('crop back-to-back')
        f.clip_at(10500, 4000); f.clip_at(19000, 4000, tag='c2', movie_before=None); f.at(30000, lambda: f.set_movie(0))
        f.until(45000)
        cf = f.crop_files
        e2 = [t for t, v in f.phase_log if v == 0][-1]
        self.check('crop: (8) a second clip 3 s after the first: the first clip\'s crop is written >= 5 s after the second ends, '
                   'the second clip tries none (one pending)', cf and cf[0]['us'] - e2 >= 5000000 and
                   len({r['clip'] for r in parse(f.memory_file())['records'] if r['type'] == R_CROP}) == 1, cf and (cf[0]['us'] - e2) / 1000)
        f, d, cr = run('log index 1', lambda g: None, files={path_vp(0): b'x'})
        ch = crop_header(f.crop_files[0]['data']) if f.crop_files else {}
        self.check('crop: (8) with A:\\Z7RVP.DAT taken (log Z7RVP1.DAT) the crop is A:\\Z7RC11.RAW and its header log_index is 1',
                   [c['path'] for c in f.crop_files] == [path_rc(1, 1)] and ch.get('log_index') == 1, ([c['path'] for c in f.crop_files], ch.get('log_index')))
        # 4ef34f8: crop_write stamps log_index when it writes (raw_probe.h 663-665), so a crop grabbed before the log was named
        # (a half press held from power-on blocks naming; the clip check runs before naming in the worker) still agrees
        f = self.unit('crop before naming', files={path_vp(0): b'x'})
        f.at(0, lambda: f.half(1)); f.clip_at(7500, 5000, movie_before=3000); f.at(7700, lambda: f.half(0))
        f.at(17000, lambda: f.set_movie(0)); f.until(35000)
        named_at = next((e['us'] // 1000 for e in f.rvp_ops({'open'}) if e.get('path') == path_vp(0)), None)
        d = parse(f.memory_file()); cr = [r for r in d['records'] if r['type'] == R_CROP]
        ch = crop_header(f.crop_files[0]['data']) if f.crop_files else {}
        self.check('crop: (8, 4ef34f8) a crop grabbed before the log was named (first naming open at %s ms, after the clip): the file is '
                   'A:\\Z7RC11.RAW and its header log_index is 1 (stamped at write time)' % named_at,
                   cr and named_at is not None and cr[0]['ms'] < named_at and [c['path'] for c in f.crop_files] == [path_rc(1, 1)] and
                   ch.get('log_index') == 1 and f.hdr()['file_index'] == 1,
                   ([(r['ms'], r['result']) for r in cr][:2], named_at, [c['path'] for c in f.crop_files], ch.get('log_index')))

    def stop_pending(self):
        """2 (4ef34f8): MMIO only while the stop-pending word 0xA261D6F0 is 0 (raw_probe.h 397-400)."""
        f = self.unit('stop-pending nonzero from before the clip')
        f.mmio_log_on = True
        f.at(8000, lambda: f.set_pstop(0x5a5a0001)); f.clip_at(10500, 6000); f.at(20000, lambda: f.set_movie(0))
        f.until(30000)
        d = parse(f.memory_file()); recs = d['records']
        ev = [(r['a'], r['b']) for r in recs if r['type'] == R_EVENT and r['kind'] == E_PSTOP]
        re_ = [r['b'] for r in recs if r['type'] == R_EVENT and r['kind'] == E_REC_END]
        self.check('stop-pending: nonzero (0x5A5A0001) from before the clip: no MMIO read at all in that clip, no INDEX, SAMPLE, '
                   'BYTES or crop record, no invalidate, no slot read; PSTOP event logs the value; the clip still ends END_IDLE',
                   f.mmio_reads == 0 and not [r for r in recs if r['type'] in (R_INDEX, R_SAMPLE, R_BYTES, R_CROP)] and
                   not f.rvp_ops({'invalidate'}) and f.slot_reads == 0 and ev == [(1, 0x5a5a0001)] and re_ == [END_IDLE],
                   (f.mmio_reads, ev, re_))
        self.log_check(f, 'stop-pending from start')
        f = self.unit('stop-pending set mid-clip')
        f.mmio_log_on = True
        f.clip_at(10500, 8000); f.at(14000, lambda: f.set_pstop(1), 'set'); f.at(23000, lambda: f.set_movie(0))
        f.until(32000)
        d = parse(f.memory_file()); recs = d['records']
        t = f.applied['set'] * 1000
        late = [hex(a) for tt, a in f.mmio_log if tt >= t]
        late_r = [r['type'] for r in recs if r['type'] in (R_INDEX, R_SAMPLE, R_BYTES, R_CROP) and r['ms'] * 1000 > t]
        self.check('stop-pending: 0 at the clip start, set to 1 at 3.5 s and kept: MMIO reads before, none after for the rest of '
                   'the clip; no record from frame registers after it; the crop (taken at 2 s) is still written',
                   [hex(a) for tt, a in f.mmio_log if tt < t] and not late and not late_r and f.crop_files,
                   (len(late), late[:3], late_r[:3]))
        f = self.unit('stop-pending set and cleared mid-clip')
        f.mmio_log_on = True
        f.clip_at(10500, 8000); f.at(14000, lambda: f.set_pstop(1), 'set'); f.at(15000, lambda: f.set_pstop(0), 'clear')
        f.at(23000, lambda: f.set_movie(0))
        f.until(32000)
        t0, t1 = f.applied['set'] * 1000, f.applied['clear'] * 1000
        between = [a for tt, a in f.mmio_log if t0 <= tt < t1]
        resumed = [a for tt, a in f.mmio_log if tt >= t1]
        self.check('stop-pending: set at 3.5 s, cleared at 4.5 s: no MMIO read while it is nonzero', not between, len(between))
        self.info['stop_pending_cleared_reads_resume'] = len(resumed)
        self.note('stop-pending set then cleared within one clip: reads resume after it is 0 again (%d reads after); the rule is '
                  '"read only while it is 0" (raw_probe.h 27-28, 397-400), not a latch for the rest of the clip' % len(resumed))
        f = self.unit('stop-pending two clips')
        f.at(8000, lambda: f.set_pstop(7)); f.clip_at(10500, 4000); f.at(17000, lambda: f.set_pstop(0)); f.clip_at(22000, 4000, tag='c2',
                                                                                                                movie_before=None)
        f.at(30000, lambda: f.set_movie(0)); f.until(40000)
        ev = [(r['a'], r['b']) for r in parse(f.memory_file())['records'] if r['type'] == R_EVENT and r['kind'] == E_PSTOP]
        self.check('stop-pending: one PSTOP event per clip with the word at that clip\'s start (7, then 0); clip 1 read nothing, '
                   'clip 2 read', ev == [(1, 7), (2, 0)] and f.mmio_reads > 0 and not f.mmio_bad, (ev, f.mmio_reads))

    def call_site_drops(self):
        """2 (82cf0af/65760e4): no MMIO read once recording ends, wherever it ends relative to the module's calls."""
        if not self.sites:
            self.check('call-site drops: call sites known', False, self.sites); return
        for site_name, what, act, nth in (('seen', 'phase byte 0', lambda g: g.set_phase(0), 1500),
                                          ('seen', 'stop-pending set', lambda g: g.set_pstop(1), 1500),
                                          ('sample', 'phase byte 0', lambda g: g.set_phase(0), 5),
                                          ('sample', 'stop-pending set', lambda g: g.set_pstop(1), 5),
                                          ('sample', 'movie byte cleared', lambda g: g.set_movie(0), 5)):
            f = self.unit('drop at %s call: %s' % (site_name, what))
            f.mmio_log_on = True
            site = self.sites[site_name]; st = dict(n=0, at=None)

            def us_act(s, g=f, site=site, st=st, act=act, nth=nth):
                if s != site or st['at'] is not None:
                    return
                st['n'] += 1
                if st['n'] >= nth:
                    st['at'] = g._us; st['k'] = len(g.mmio_log); act(g)
            f.us_action = us_act
            f.clip_at(10500, 5000); f.at(20000, lambda g=f: g.set_movie(0)); f.until(30000)
            late = [hex(a) for t, a in f.mmio_log[st['k']:]] if st['at'] is not None else []   # reads after the drop, in order
            recs = parse(f.memory_file())['records']
            extra = ''
            ok = st['at'] is not None and not late
            if site_name == 'sample':
                sm = [r for r in recs if r['type'] == R_SAMPLE]
                ok = ok and len(sm) == nth and all(v == 0xffffffff for v in sm[-1]['values']) and \
                    not any(v == 0xffffffff for r in sm[:-1] for v in r['values'][:3])
                extra = '; that SAMPLE record holds all ones and is the last one'
            self.check('drops: (2) %s at the %s microsecond call (between the caller\'s check and the IRQ-off reads): no MMIO read '
                       'after it%s' % (what, site_name, extra), ok, (st, late[:4]))
        # the race between grab's live check and its invalidate (no IRQ-off around native calls)
        f = self.unit('drop at the crop t0 call')
        site = self.sites['t0']; st = dict(at=None)

        def t0_act(s, g=f):
            if s == site and st['at'] is None:
                st['at'] = g._us; g.set_phase(3)
        f.us_action = t0_act
        f.clip_at(10500, 5000); f.at(20000, lambda: f.set_movie(0)); f.until(30000)
        cr = [r for r in parse(f.memory_file())['records'] if r['type'] == R_CROP]
        nr = cache_rows(f.ops, BASE, self.ctx.mod_end)['inval_not_recording']
        self.info['invalidate_after_recording_ended'] = len(nr)
        self.check('drops: (8) recording ends between the crop\'s live check and its invalidate: CROP CHANGED, not kept, no crop file',
                   cr and cr[0]['result'] == C_CHANGED and not f.crop_files, [(r['result'], hex(r['after'])) for r in cr])
        self.note('race: when recording ends between z7_rvp_grab\'s live check (raw_probe.h 480) and its invalidate pieces (482), '
                  'the invalidates still run on the bank rows (%d calls here, phase byte 3); the same holds for z7_rvp_bytes (460, '
                  '464). Harmless only if nothing writes those lines through the cache after recording; not modeled' % len(nr))
        res = {}
        for name, cond in (('INDEX window (PRIMARY +0x74)', lambda a: a == PRIM + 0x74),
                           ('frame checks (GEOMETRY +0x14)', lambda a: a == GEOM + 0x14),
                           ('sample (status +0x210)', lambda a: a == IRQ)):
            g = self.unit('drop inside a window at ' + name, safety=False)
            t = Trigger(cond, lambda gg=g: gg.set_phase(0), once=True)
            g.at(13000, lambda gg=g, tt=t: gg.mmio_watch.append(tt))
            g.clip_at(10500, 6000); g.at(20000, lambda gg=g: gg.set_movie(0)); g.until(30000)
            res[name] = len(g.mmio_bad)
        self.info['inside_window_drop_reads'] = res
        self.note('a phase byte written by another core in the middle of an IRQ-off group of reads is not seen until the next '
                  'group (reads after the write: %s); IRQs off only exclude this core\'s task switches' % res)

    def irq(self):
        f = self.unit('IRQs already off at entry', irq_entry=1)
        f.clip_at(10500, 5000); f.at(20000, lambda: f.set_movie(0)); f.until(30000)
        h = f.hdr()
        self.check('IRQ: worker entered with CPSR.I set: the probe runs as usual (reads, crop), cpsie never executes (the bmi skips '
                   'it), CPSR.I still set at every return', f.mmio_reads and h['crops'] == 1 and f.cps_exec['cpsie'] == 0 and
                   f.cps_exec['cpsid'] == f.win_count > 0 and not f.irq_restore_bad, (f.cps_exec, f.win_count, f.irq_restore_bad[:2]))
        f = self.unit('IRQs on at entry', layout='own')
        f.clip_at(10500, 5000); f.at(20000, lambda: f.set_movie(0)); f.until(30000)
        self.check('IRQ: worker entered with CPSR.I clear: every window opened by cpsid is closed by its cpsie (%d windows, at most %d '
                   'MMIO reads in one)' % (f.win_count, f.win_max_mmio),
                   f.cps_exec['cpsid'] == f.cps_exec['cpsie'] == f.win_count > 0 and not f.irq_bad and not f.irq_restore_bad,
                   (f.cps_exec, f.win_count))
        self.info['max_mmio_reads_per_window'] = f.win_max_mmio

    # ---- benchmark
    def bench_unit(self, label, files=None, **kw):
        fl = {RUN: b''}
        fl.update(files or {})
        return self.unit('bench ' + label, files=fl, **kw)

    def bench_seq(self, f, attempt=1):
        """The z7_rvp_* card/heap/cache calls of benchmark attempt n: from its first leftover probe to the next attempt."""
        ops = [e for e in f.rvp_ops() if e['kind'] in ('open', 'create', 'write', 'close', 'delete', 'clean', 'alloc', 'free')]
        starts = [i for i, e in enumerate(ops) if e['kind'] == 'open' and e.get('path') == path_vb(1)]
        if len(starts) < attempt:
            return None, ops
        i0 = starts[attempt - 1]
        i1 = starts[attempt] if len(starts) > attempt else len(ops)
        return ops[i0:i1], ops

    def bench_expect(self, raw, buf, leftovers=(), stop=None):
        seq = []
        for k in range(1, 10):
            seq.append(('open', path_vb(k), None, None))
            if k in leftovers:
                seq += [('close', path_vb(k), None, None), ('delete', path_vb(k), None, None)]
        seq.append(('alloc', None, 0x2000c0, None))
        seq += [('clean', None, 0x40000, buf + 0x40000 * i) for i in range(8)]
        for p, (call, calls, bank) in enumerate(PHASES):
            if stop is not None and p >= stop:
                break
            seq.append(('create', path_vb(p + 1), None, None))
            for i in range(calls):
                seq.append(('write', path_vb(p + 1), call, SLOT0 + (i % 4) * SLOT_STRIDE if bank else buf))
            seq += [('close', path_vb(p + 1), None, None), ('delete', path_vb(p + 1), None, None)]
        seq.append(('free', None, None, raw))
        return seq

    @staticmethod
    def shape(e):
        k = e['kind']
        if k in ('open', 'create', 'close', 'delete'):
            return (k, e.get('path'), None, None)
        if k == 'write':
            return (k, e.get('path'), e['size'], e['src_addr'])
        if k == 'clean':
            return (k, None, e['n'], e['a'])
        if k == 'alloc':
            return (k, None, e['size'], None)
        return (k, None, None, e['ptr'])

    @staticmethod
    def events(f, kinds):
        return [(r['kind'], r['a'], r['b']) for r in parse(f.memory_file())['records'] if r['type'] == R_EVENT and r['kind'] in kinds]

    def bench_pass(self):
        f = self.bench_unit('pass', layout='own')
        f.until(40000)
        h = f.hdr(); d = parse(f.memory_file()); recs = d['records']
        ev = [r for r in recs if r['type'] == R_EVENT]
        seg, ops = self.bench_seq(f)
        raw = HEAP_PTR; buf = (raw + 63) & ~63
        want = self.bench_expect(raw, buf)
        got = [self.shape(e) for e in seg if e['kind'] != 'delete' or e.get('path') != RUN][:len(want)] if seg else []
        diff = next(((i, a, b) for i, (a, b) in enumerate(zip(got, want)) if a != b), None)
        self.check('bench pass: (6) leftover probes Z7RVB1..9.DAT, alloc 0x2000C0, clean 2 MiB in 8 pieces, then per phase: create '
                   'Z7RVBn.DAT, the exact call sizes and counts (heap buffer, then slot k = i mod 4 for phases 7-8), close, delete; free',
                   seg and got == want, (len(got), len(want), diff))
        dels = [e for e in seg or [] if e['kind'] == 'delete' and e.get('path') == RUN]
        start_ms = next(e['ms'] for e in ev if e['kind'] == E_BENCH_START)
        self.check('bench pass: (6) BENCH_START at %d ms: >= 12 s after start, >= 6 s idle, photo mode; the benchmark runs on the next '
                   'tick; the BENCH_START save precedes it on the card' % start_ms,
                   start_ms - h['boot_ms'] >= 12000 and seg and any(s['us'] < seg[0]['us'] and E_BENCH_START in
                   [r['kind'] for r in parse(s['data'])['records'] if r['type'] == R_EVENT] for s in f.saves) and
                   0 < seg[0]['us'] // 1000 - start_ms <= 1100, (start_ms, seg and seg[0]['us'] // 1000))
        self.check('bench pass: (6) the trigger A:\\Z7RVB.RUN is deleted after PASS (TRIGGER_DELETE 0); header PASS, 9 phases, '
                   'attempts 1, BENCH_DONE, bank_map_ok 1; a save follows', dels and dels[0]['ret'] == 0 and RUN not in f.files and
                   h['bench_result'] == B_PASS and h['bench_phases'] == 9 and h['bench_attempts'] == 1 and h['flags'] & F_BENCH_DONE and
                   h['bank_map_ok'] == 1 and h['trigger_delete'] == 0 and [e['a'] for e in ev if e['kind'] == E_TRIGGER_DELETE] == [0] and
                   f.saves and f.saves[-1]['us'] > dels[0]['us'], (h['bench_result'], h['bench_phases'], h['flags']))
        br = [r for r in recs if r['type'] == R_BENCH]
        badr = [r['phase'] for r in br if r['result'] != B_PASS or r['calls_done'] != r['calls'] or r['close_r'] or r['delete_r'] or
                r['fail_call'] != 0xffffffff or r['us'] != [int(100 + r['call_bytes'] / f.speed)] * r['calls'] or
                (r['call_bytes'], r['calls'], r['source']) != PHASES[r['phase']]]
        self.check('bench pass: (6) nine BENCH records, phases 0..8, PASS, every call timed (us[] = the modeled call time)',
                   [r['phase'] for r in br] == list(range(9)) and not badr, badr)
        self.check('bench pass: (6) at most 256 MiB in one file (largest %d MiB); every phase file deleted, none left on the card'
                   % (max(f.bench_bytes.values()) >> 20), max(f.bench_bytes.values()) <= 256 << 20 and
                   not [k for k in f.files if k.startswith('A:' + bs() + 'Z7RVB') and k != RUN], f.bench_bytes)
        frame = [e for e in seg if e['kind'] == 'write' and e['size'] in (3641344, 12398592)]
        self.check('bench pass: (6) frame-size writes read only the slot region (each call inside one slot) and come after the page '
                   'table check passed; no CPU read of the slots', frame and all(SLOT0 <= e['src_addr'] and e['src_addr'] + e['size'] <= SLOT_END and
                   (e['src_addr'] - SLOT0) % SLOT_STRIDE == 0 for e in frame) and f.slot_reads == 0, len(frame))
        y = [t for n, t, via in f.base_calls if via == 'z7_rvp_bench' and n == 'z7_tl_worker']
        b0, b1 = seg[0]['us'], [e for e in seg if e['kind'] == 'free'][0]['us']
        marks = [b0] + y + [b1]
        gap = max(b - a for a, b in zip(marks, marks[1:])) / 1e6
        self.info['bench_longest_no_yield_s'] = gap
        self.note('benchmark at %d MB/s modeled: %.1f s; other worker steps run between phases only; longest stretch without them '
                  '%.2f s (phase 6, 256 MiB in one phase; raw_probe.h 764-769)' % (f.speed, (b1 - b0) / 1e6, gap))
        f.until(100000)
        self.check('bench pass: (6) no second benchmark in the same power-on', len(self.bench_seq(f, 2)[0] or []) == 0 and
                   f.hdr()['bench_attempts'] == 1)
        self.log_check(f, 'bench pass')

    def bench_cases(self):
        f = self.bench_unit('no trigger')
        del f.files[RUN]
        f.until(60000)
        self.check('bench: (6) without A:\\Z7RVB.RUN no benchmark: no alloc, no Z7RVBn file call, no TRIGGER flag',
                   not f.rvp_ops({'alloc'}) and not [e for e in f.rvp_ops() if (e.get('path') or '').startswith('A:' + bs() + 'Z7RVB') and
                   e.get('path') != RUN] and not f.hdr()['flags'] & F_TRIGGER)
        for label, setup, busy_until, need_gap in (
                ('press until 18 s', lambda g: (g.at(4100, lambda: g.half(1)), g.at(18100, lambda: g.half(0))), 18100, 6000),
                ('movie mode until 25 s', lambda g: (g.at(4100, lambda: g.set_movie(1)), g.at(25100, lambda: g.set_movie(0))), 25100, 6000),
                ('z7_tf_armed until 22 s', lambda g: (g.at(4100, lambda: g.put('z7_tf_armed', 1)), g.at(22100, lambda: g.put('z7_tf_armed', 0))), 22100, 6000),
                ('capture-slot word until 20 s', lambda g: (g.at(4100, lambda: g.write(SLOTW, 1)), g.at(20100, lambda: g.write(SLOTW, 0))), 20100, 6000),
                ('AF stream busy until 24 s', lambda g: [g.at(4100 + 1000 * k, lambda gg=g: gg.write(gg.addr('z7_tl_stream') + 8, gg.clock)) for k in range(21)], 24100, 3000)):
            f = self.bench_unit(label, stub_base=True)
            setup(f)
            f.until(60000)
            ev = [r for r in parse(f.memory_file())['records'] if r['type'] == R_EVENT and r['kind'] == E_BENCH_START]
            seg, _ = self.bench_seq(f)
            margin = ev[0]['ms'] - busy_until if ev else None
            self.info.setdefault('bench_idle_margin_ms', {})[label] = margin
            self.check('bench: (6) %s: BENCH_START only >= %d s after the activity ended (model time), then PASS' % (label, need_gap // 1000),
                       ev and margin >= need_gap and f.hdr()['bench_result'] == B_PASS and seg,
                       dict(bench_start_ms=ev and ev[0]['ms'], activity_end_ms=busy_until, margin_ms=margin))
        f = self.bench_unit('page table fails')
        f.set_l1(0x4a0, (0x4a1 << 20) | NORMAL)
        f.until(40000)
        h = f.hdr(); seg, _ = self.bench_seq(f)
        self.check('bench: (6) one slot-region section not identity: phases 0-6 run, then NO_BANK_MAP; no frame-size write, no '
                   'Z7RVB8/9 file; trigger deleted; heap freed; bank_map_ok 0',
                   h['bench_result'] == B_NO_BANK_MAP and h['bench_phases'] == 7 and h['bank_map_ok'] == 0 and
                   not [e for e in seg if e['kind'] == 'write' and SLOT0 <= e['src_addr'] < SLOT_END] and
                   not [e for e in seg if e.get('path') in (path_vb(8), path_vb(9)) and e['kind'] != 'open'] and
                   RUN not in f.files and [e['kind'] for e in seg].count('free') == 1, (h['bench_result'], h['bench_phases']))
        f = self.bench_unit('heap alloc fails', heap_fail=True)
        f.until(40000)
        h = f.hdr(); seg, _ = self.bench_seq(f)
        self.check('bench: (6) heap alloc returns 0 -> MEM, no phase file created, no free, trigger deleted',
                   h['bench_result'] == B_MEM and not [e for e in seg if e['kind'] == 'free' or (e['kind'] in ('create', 'write') and
                                                        (e.get('path') or '').startswith('A:' + bs() + 'Z7RVB'))] and RUN not in f.files
                   and h['flags'] & F_BENCH_DONE, (h['bench_result'], [(e['kind'], e.get('path')) for e in seg][-6:]))
        f = self.bench_unit('leftover', files={path_vb(3): b'old'})
        f.until(40000)
        seg, _ = self.bench_seq(f)
        ev = self.events(f, {E_LEFTOVER})
        want = self.bench_expect(HEAP_PTR, (HEAP_PTR + 63) & ~63, leftovers=(3,))
        got = [self.shape(e) for e in seg if e.get('path') != RUN][:len(want)]
        self.check('bench: (6) leftover Z7RVB3.DAT -> LEFTOVER event (3, 0) and deleted before the alloc; then PASS',
                   [(a, b) for k, a, b in ev] == [(3, 0)] and got == want and f.hdr()['bench_result'] == B_PASS, ev)
        for label, code, fault in (
                ('create < 0', B_CREATE, lambda k, e, r: {'ret': 0x80000001} if k == 'create' and e['path'] == path_vb(3) else None),
                ('write ret != 0', B_WRITE, 'write'), ('short actual', B_SHORT, 'short'), ('call over 2 s', B_STALL, 'stall'),
                ('close != 0', B_CLOSE, lambda k, e, r: {'ret': 5} if k == 'close' and e.get('path') == path_vb(3) else None),
                ('delete != 0', B_DELETE, lambda k, e, r: {'ret': 6} if k == 'delete' and e['path'] == path_vb(3) else None)):
            f = self.bench_unit('fault ' + label)
            cnt = [0]
            if isinstance(fault, str):
                kind = fault

                def fault(k, e, r, kind=kind, cnt=cnt, g=f):
                    if k != 'write' or g.fds.get(r[0]) != path_vb(3):
                        return None
                    cnt[0] += 1
                    if cnt[0] != 6:
                        return None
                    return {'write': {'ret': 0x80000003}, 'short': {'actual': r[2] - 512}, 'stall': {'dt_us': 2100000}}[kind]
            f.fault = fault
            f.until(40000)
            h = f.hdr(); seg, _ = self.bench_seq(f)
            br = [r for r in parse(f.memory_file())['records'] if r['type'] == R_BENCH]
            p2 = [r for r in br if r['phase'] == 2]
            seg = seg or []
            w3 = [e for e in seg if e['kind'] == 'write' and e['path'] == path_vb(3)]
            closed = [e for e in seg if e['kind'] == 'close' and e.get('path') == path_vb(3)]
            deleted = [e for e in seg if e['kind'] == 'delete' and e['path'] == path_vb(3)]
            later = [e for e in seg if e['kind'] == 'create' and e['path'] in [path_vb(k) for k in range(4, 10)]]
            ok_file = (not w3 and not closed and not deleted) if code == B_CREATE else (closed and deleted)
            ok_calls = code in (B_CREATE, B_CLOSE, B_DELETE) or (len(w3) == 6 and p2 and p2[0]['fail_call'] == 5 and p2[0]['calls_done'] == 6)
            self.check('bench: (6) fault "%s" in phase 2: result %d in the header, BENCH_END and the phase record; %s; no later phase; '
                       'heap freed; trigger deleted; BENCH_DONE' % (label, code, 'no file' if code == B_CREATE else 'the file closed and deleted'),
                       h['bench_result'] == code and p2 and p2[0]['result'] == code and ok_file and ok_calls and not later and
                       [e['kind'] for e in seg].count('free') == 1 and RUN not in f.files and h['flags'] & F_BENCH_DONE and
                       h['bench_phases'] == 2, (h['bench_result'], p2 and (p2[0]['result'], p2[0]['fail_call'], p2[0]['calls_done']),
                                                 len(w3), len(closed), len(deleted), len(later), h['bench_phases']))

    def bench_gates(self):
        """6, c588faa: a gate mid-phase; phase files deleted only when nothing is pressed, capturing or recording; retries."""
        def gated(label, act, kind='write', release_ms=1500, files=None, nth=10, phase_file=2, undo=None):
            f = self.bench_unit(label, files=files)
            cnt = [0]

            def rel(g):
                g.half(0)
                if g.byte(PHASE):
                    g.set_phase(0)
                if g.byte(MOVIE):
                    g.set_movie(0)

            def fault(k, e, r, g=f):
                path = g.fds.get(r[0]) if k in ('write', 'close') else e.get('path')
                if k == kind and path == path_vb(phase_file):
                    cnt[0] += 1
                    if cnt[0] == nth:
                        act(g); g.at(g.clock + release_ms, lambda: (undo or rel)(g), 'rel')
                return None
            f.fault = fault
            return f
        f = gated('press mid-phase', lambda g: g.half(1))
        f.until(70000)
        h = f.hdr(); recs = parse(f.memory_file())['records']
        s1, _ = self.bench_seq(f, 1); s2, _ = self.bench_seq(f, 2)
        p1 = [r for r in recs if r['type'] == R_BENCH and r['phase'] == 1]
        ev = [(k, a) for k, a, b in self.events(f, {E_BENCH_START, E_BENCH_END, E_LEFTOVER, E_TRIGGER_DELETE})]
        self.check('bench gate: (6) a half press during phase 1: GATE before the next call, the file closed and NOT deleted '
                   '(delete_r 0xFFFFFFFE), heap freed, trigger kept', s1 and p1 and p1[0]['result'] == B_GATE and p1[0]['calls_done'] == 10 and
                   p1[0]['delete_r'] == 0xfffffffe and [e['kind'] for e in s1 if e.get('path') == path_vb(2)][-1] == 'close' and
                   'free' in [e['kind'] for e in s1], (p1 and (p1[0]['result'], p1[0]['calls_done'], hex(p1[0]['delete_r']))))
        self.check('bench gate: (6) retried in the same power-on after a fresh 6 s idle: a new BENCH_START, the leftover Z7RVB2.DAT '
                   'deleted first, then PASS; trigger deleted; attempts 2', s2 and h['bench_attempts'] == 2 and h['bench_result'] == B_PASS
                   and ev == [(E_BENCH_START, 1), (E_BENCH_END, B_GATE), (E_BENCH_START, 2), (E_LEFTOVER, 2), (E_BENCH_END, B_PASS),
                              (E_TRIGGER_DELETE, 0)] and RUN not in f.files, ev)
        bs_ms = [r['ms'] for r in recs if r['type'] == R_EVENT and r['kind'] == E_BENCH_START]
        self.check('bench gate: (6) the retry starts >= 6 s after the press was released (model time)',
                   len(bs_ms) == 2 and bs_ms[1] - f.applied['rel'] >= 6000, (bs_ms, f.applied.get('rel')))
        self.log_check(f, 'bench gate press')
        f = gated('movie mode mid-phase', lambda g: g.set_movie(1))
        f.until(32000)
        p1 = [r for r in parse(f.memory_file())['records'] if r['type'] == R_BENCH and r['phase'] == 1]
        s1, _ = self.bench_seq(f, 1)
        self.check('bench gate: (6) movie mode during phase 1 (nothing pressed or recording): GATE, file closed and deleted',
                   p1 and p1[0]['result'] == B_GATE and p1[0]['delete_r'] == 0 and
                   [e['kind'] for e in s1 if e.get('path') == path_vb(2)][-2:] == ['close', 'delete'], p1 and hex(p1[0]['delete_r']))
        f = gated('recording mid-phase', lambda g: (g.set_movie(1), g.set_phase(1)), release_ms=3000)
        f.until(32000)
        p1 = [r for r in parse(f.memory_file())['records'] if r['type'] == R_BENCH and r['phase'] == 1]
        self.check('bench gate: (82cf0af) recording starts during phase 1: GATE, the file closed and NOT deleted, no card call '
                   'while the phase byte is set except that close', p1 and p1[0]['result'] == B_GATE and p1[0]['delete_r'] == 0xfffffffe and
                   not [e for e in f.rvp_ops({'open', 'create', 'write', 'delete'}) if e['st']['phase']], p1 and hex(p1[0]['delete_r']))
        f = gated('press at the close of a complete phase', lambda g: g.half(1), kind='close', nth=1, phase_file=3)
        f.until(70000)
        recs = parse(f.memory_file())['records']
        p2 = [r for r in recs if r['type'] == R_BENCH and r['phase'] == 2]
        ev = [(k, a, b) for k, a, b in self.events(f, {E_BENCH_END, E_LEFTOVER})]
        self.check('bench gate: (c588faa) a press arriving after a phase\'s last write (at its close): the file is not deleted '
                   '(delete_r 0xFFFFFFFE) and the phase PASS becomes GATE; the retry deletes the leftover Z7RVB3.DAT, then PASS',
                   p2 and p2[0]['result'] == B_GATE and p2[0]['calls_done'] == 128 and p2[0]['delete_r'] == 0xfffffffe and
                   ev[:1] == [(E_BENCH_END, B_GATE, 2)] and (E_LEFTOVER, 3, 0) in ev and f.hdr()['bench_result'] == B_PASS,
                   (p2 and (p2[0]['result'], p2[0]['calls_done'], hex(p2[0]['delete_r'])), ev))
        f = gated('press during the leftover probes', lambda g: g.half(1), kind='open', nth=1, phase_file=3,
                  files={path_vb(3): b'old'})
        f.until(70000)
        s1, _ = self.bench_seq(f, 1)
        ev = self.events(f, {E_LEFTOVER, E_BENCH_END})
        p0 = [r for r in parse(f.memory_file())['records'] if r['type'] == R_BENCH]
        k1 = [self.shape(e)[:2] for e in s1 or []]
        self.check('bench gate: (c588faa) a press at the leftover probe of Z7RVB3.DAT: LEFTOVER (3, 0xFFFFFFFE), no delete, no '
                   'probe of Z7RVB4..9 while pressed, the attempt ends GATE before any create; the retry deletes it and passes',
                   ev[:2] == [(E_LEFTOVER, 3, 0xfffffffe), (E_BENCH_END, B_GATE, 0)] and ('delete', path_vb(3)) not in k1 and
                   not [x for x in k1 if x[0] == 'open' and x[1] in [path_vb(k) for k in range(4, 10)]] and
                   not [x for x in k1 if x[0] == 'create' and (x[1] or '').startswith('A:' + bs() + 'Z7RVB')] and
                   (E_LEFTOVER, 3, 0) in ev and f.hdr()['bench_result'] == B_PASS,
                   (ev, k1[:8]))
        f = self.bench_unit('three gated attempts')
        cnt = [0]

        def fault(k, e, r, g=f):
            if k == 'write' and (g.fds.get(r[0]) or '').startswith('A:' + bs() + 'Z7RVB'):
                cnt[0] += 1
                if cnt[0] % 40 == 3:
                    g.half(1); g.at(g.clock + 1200, lambda: g.half(0))
        f.fault = fault
        f.until(150000)
        h = f.hdr()
        self.check('bench gate: (6) three gated attempts: attempts 3, then no fourth; BENCH_DONE; trigger kept',
                   h['bench_attempts'] == 3 and h['bench_result'] == B_GATE and h['flags'] & F_BENCH_DONE and RUN in f.files and
                   len(self.bench_seq(f, 4)[0] or []) == 0, (h['bench_attempts'], h['bench_result'], RUN in f.files))
        left = sorted(k for k in f.files if k.startswith('A:' + bs() + 'Z7RVB') and k != RUN)
        self.info['three_gates_left_on_card'] = left
        f = self.bench_unit('error while pressed')
        cnt = [0]

        def fault2(k, e, r, g=f):
            if k == 'write' and g.fds.get(r[0]) == path_vb(3):
                cnt[0] += 1
                if cnt[0] == 6:
                    g.half(1); g.at(g.clock + 3000, lambda: g.half(0), 'rel')
                    return {'ret': 0x80000003}
            return None
        f.fault = fault2
        f.until(60000)
        h = f.hdr(); seg, _ = self.bench_seq(f)
        rel = f.applied.get('rel')
        tdel = [e for e in f.rvp_ops({'delete'}) if e['path'] == RUN]
        p2 = [r for r in parse(f.memory_file())['records'] if r['type'] == R_BENCH and r['phase'] == 2]
        ev = [(k, a) for k, a, b in self.events(f, {E_BENCH_END, E_TRIGGER_DELETE})]
        self.check('bench: (c588faa trigger-due path) a write error while a press is held: WRITE; the phase file is closed and not '
                   'deleted (delete_r 0xFFFFFFFE); the trigger is not deleted during the press but by the worker once the card is free, '
                   'then a save', h['bench_result'] == B_WRITE and p2 and p2[0]['delete_r'] == 0xfffffffe and tdel and rel and
                   tdel[0]['us'] // 1000 >= rel and not tdel[0]['st']['half'] and ev == [(E_BENCH_END, B_WRITE), (E_TRIGGER_DELETE, 0)]
                   and f.saves and f.saves[-1]['us'] > tdel[0]['us'],
                   (h['bench_result'], p2 and hex(p2[0]['delete_r']), tdel and tdel[0]['us'] // 1000, rel, ev))
        left = sorted(k for k in f.files if k.startswith('A:' + bs() + 'Z7RVB') and k != RUN)
        self.info['error_while_pressed_left_on_card'] = left
        self.note('a benchmark that ends with an error while a press is held leaves its phase file on the card (%s) and deletes the '
                  'trigger afterwards, so no later attempt removes it (raw_probe.h 729-731, 775-780; the header 17-18 says "left for '
                  'the next attempt or the restore script")' % left)
        f = self.bench_unit('press during the BENCH_START save')
        f.expect_violation = True
        state = dict(done=False)

        def fault3(k, e, r, g=f):
            if k == 'create' and e['path'] == path_vp(0) and not state['done'] and g.saves:
                ev = [x for x in parse(g.memory_file())['records'] if x['type'] == R_EVENT]
                if ev and ev[-1]['kind'] == E_BENCH_START:
                    state['done'] = True; g.half(1); g.at(g.clock + 800, lambda: g.half(0), 'rel')
            return None
        f.fault = fault3
        f.until(60000)
        seg, _ = self.bench_seq(f)
        ok_saves = [s for s in f.saves if seg and s['us'] < seg[0]['us']]
        last = parse(ok_saves[-1]['data']) if ok_saves else None
        has = last and E_BENCH_START in [r['kind'] for r in last['records'] if r['type'] == R_EVENT]
        on_card = len(f.files.get(path_vp(0), b'')) if seg else None
        self.check('bench: (6) a press during the BENCH_START save (create done, write cut): the benchmark does not start until a '
                   'BENCH_START save has completed', state['done'] and seg and has,
                   dict(gated=state['done'], bench_ran=bool(seg), last_good_save_has_bench_start=bool(has),
                        bench_started_ms=seg and seg[0]['us'] // 1000, press_released_ms=f.applied.get('rel')))
        self.info['bench_start_save_gated'] = dict(bench_ran=bool(seg), last_good_save_before_bench_has_bench_start=bool(has))

    # ---- crop file gating (c588faa)
    def crop_gating(self):
        def unit(label, n_gates=1, cut=False, skip_file=False, clips=1):
            f = self.unit('crop gating ' + label)
            st = dict(gates=0, cut=0, per={})

            def fault(k, e, r, g=f):
                p = e.get('path') if k == 'open' else g.fds.get(r[0]) if k == 'write' else None
                if k == 'open' and p and p.startswith('A:' + bs() + 'Z7RC') and st['per'].get(p, 0) < n_gates and not cut:
                    st['per'][p] = st['per'].get(p, 0) + 1   # each crop name: a press at its first n_gates exists probes
                    st['gates'] += 1; g.half(1); g.at(g.clock + 1500, lambda: g.half(0))
                    if skip_file and st['gates'] == 1:
                        g.at(g.clock + 100, lambda: g.files.__setitem__(path_rc(0, 1), b'user'))
                if k == 'write' and p and p.startswith('A:' + bs() + 'Z7RC') and cut and not st['cut']:
                    st['cut'] = 1; g.half(1); g.at(g.clock + 1500, lambda: g.half(0))
                return None
            f.fault = fault
            for k in range(clips):
                f.clip_at(10500 + 30000 * k, 4000, tag='c%d' % k, movie_before=3000 if k == 0 else None)
            f.at(10500 + 30000 * clips - 10000, lambda: f.set_movie(0))
            f.until(10500 + 30000 * clips + 20000)
            return f, self.events(f, {E_CROP_WAIT, E_CROP_FILE, E_CROP_SKIP}), st
        f, ev, st = unit('gated once at create')
        cr = [e for e in f.rvp_ops({'create', 'write'}) if (e.get('path') or '').startswith('A:' + bs() + 'Z7RC')]
        self.check('crop file: (c588faa) a press seen before create: nothing made, CROP_WAIT (1, 1), the crop stays pending and is '
                   'written once the card is free: CROP_FILE (1, 0), crop_errors 0, the full 349696-byte file',
                   ev == [(E_CROP_WAIT, 1, 1), (E_CROP_FILE, 1, 0)] and f.hdr()['crop_errors'] == 0 and
                   len(f.files.get(path_rc(0, 1), b'')) == 349696 and not [e for e in cr if e['st']['half']], ev)
        f, ev, st = unit('gated three times', n_gates=3)
        self.check('crop file: (c588faa) gated before create three times: CROP_WAIT (1, 1), (1, 2), then given up: CROP_FILE '
                   '(1, PUT_GATED), crop_errors 1, no file created',
                   ev == [(E_CROP_WAIT, 1, 1), (E_CROP_WAIT, 1, 2), (E_CROP_FILE, 1, PUT_GATED)] and f.hdr()['crop_errors'] == 1 and
                   path_rc(0, 1) not in f.files and not [e for e in f.rvp_ops({'create'}) if e['path'] == path_rc(0, 1)], ev)
        f, ev, st = unit('cut after the first chunk', cut=True)
        calls = [(e['kind'], e.get('size')) for e in f.rvp_ops({'create', 'write', 'close'}) if e.get('path') == path_rc(0, 1)]
        self.check('crop file: (c588faa) a press between the chunks: no second write, the file closed, CROP_FILE (1, PUT_CUT), '
                   'crop_errors 1, not retried', calls == [('create', None), ('write', 0x40000), ('close', None)] and
                   ev == [(E_CROP_FILE, 1, PUT_CUT)] and f.hdr()['crop_errors'] == 1, (calls, ev))
        self.info['crop_cut_left_on_card_bytes'] = len(f.files.get(path_rc(0, 1), b''))
        self.note('a crop cut short by a press leaves a %d-byte A:\\Z7RC01.RAW on the card (raw_probe.h 617-626, 672-674)'
                  % len(f.files.get(path_rc(0, 1), b'')))
        f, ev, st = unit('skip resets the wait count', skip_file=True, clips=2)
        self.check('crop file: (65760e4) gated once, then the name taken: CROP_SKIP resets the wait count, so the next clip\'s crop '
                   'gated once logs CROP_WAIT (2, 1) and is then written',
                   ev == [(E_CROP_WAIT, 1, 1), (E_CROP_SKIP, 1, 0), (E_CROP_WAIT, 2, 1), (E_CROP_FILE, 2, 0)], ev)

    # ---- property 5
    def card_rules(self):
        f = self.unit('press during a log save')
        st2 = dict(n=0, size=None)

        def fault2(k, e, r, g=f):
            if k == 'create' and e['path'] == path_vp(0):
                st2['n'] += 1
                if st2['n'] == 2:
                    g.half(1); g.at(g.clock + 1500, lambda: g.half(0), 'rel')
            if k == 'close' and g.fds.get(r[0]) == path_vp(0) and st2['n'] == 2 and st2['size'] is None:
                st2['size'] = len(g.files[path_vp(0)])
            return None
        f.fault = fault2
        f.at(9000, lambda: f.set_movie(1)); f.at(30000, lambda: f.set_movie(0))
        f.until(60000)
        seq = [(e['kind'], e['st']['half']) for e in f.rvp_ops({'create', 'write', 'close'}) if e.get('path') == path_vp(0)]
        h = f.hdr()
        self.check('card: (82cf0af/c588faa) a press between the create and the write of a log save: no write, the file closed, '
                   'save_errors 1, saved again later', seq[3:6] == [('create', 0), ('close', 1), ('create', 0)] and h['save_errors'] == 1
                   and h['saves'] >= 2, (seq[:8], h['save_errors'], h['saves']))
        self.info['log_bytes_on_card_after_cut_save'] = st2['size']
        self.note('a log save cut after its create leaves A:\\Z7RVP.DAT empty (%s bytes) until the next save; the previous save\'s '
                  'data is gone from the card meanwhile (raw_probe.h 613-626, 645)' % st2['size'])
        f = self.unit('gated clip end between ticks', stub_base=True)
        f.at(9100, lambda: f.put('z7_pn_mode', 1)); f.at(9100, lambda: f.set_movie(1))
        f.at(12100, lambda: (f.sensor.restart(), f.set_phase(1))); f.at(15100, lambda: f.set_phase(3))
        f.at(16050, lambda: f.set_phase(0), 'end'); f.at(16050, lambda: f.put('z7_pn_mode', 0))
        f.at(30000, lambda: f.set_movie(0))
        f.expect_violation = True
        f.until(40000)
        end = f.applied['end'] * 1000
        calls = [e for e in f.rvp_ops({'open', 'create', 'write', 'delete'}) if e['us'] > end]
        m = (calls[0]['us'] - end) / 1000.0 if calls else None
        self.info['unprobed_clip_card_margin_ms'] = m
        self.check('card: (5) after an unprobed (gated) clip whose phase byte returns to 0 between worker ticks: the first card call '
                   'comes >= 5 s after the phase byte was last nonzero (model time)', calls and m >= 5000,
                   ('first call %.0f ms after the phase byte went to 0; z7_rvp_rec_ms is set only at the worker tick that saw the '
                    'phase byte (raw_probe.h 805) for clips the probe does not follow' % m) if m is not None else None)
        for gate, value in (('z7_pn_mode', 1), ('z7_tf_armed', 1), ('z7_vm_stage', 2), ('z7_pm_requested', 1)):
            f = self.unit('save while %s' % gate, stub_base=True)
            f.expect_violation = True
            f.at(9000, lambda g=f, n=gate, v=value: g.put(n, v)); f.at(9500, lambda g=f: g.set_movie(1))
            f.at(12000, lambda g=f: g.set_movie(0)); f.at(40000, lambda g=f, n=gate: g.put(n, 0))
            f.until(40000)
            w = [e for e in f.rvp_ops({'open', 'create', 'write'}) if gate in gate_names(e['st']['gates'])]
            self.check('card: (5, brief: any gate) no log file call while %s=%d is held' % (gate, value), not w,
                       '%d open/create/write calls while it was set: z7_rvp_card_block (raw_probe.h 287-291) tests only z7_pm_running, '
                       'z7_pn_job_active, z7_pmg_state and z7_pmg_request' % len(w))
        f = self.unit('naming while the AF stream is busy')
        f.expect_violation = True
        for k in range(12):
            f.at(1100 + 1000 * k, lambda g=f: g.write(g.addr('z7_tl_stream') + 8, g.clock))
        f.until(20000)
        op = [e for e in f.rvp_ops({'open'}) if e['path'] in (path_vp(0), RUN)]
        cr = [e for e in f.rvp_ops({'create'})]
        self.check('card: (5, brief: all card calls) no open while a logger stream is busy (naming at 5 s with AF events)',
                   op and not [e for e in op if file_rows([e])['streams_open']],
                   'naming opens at %s ms while the AF stream was active (raw_probe.h 820-823 test z7_rvp_card_block, not '
                   'z7_rvp_quiet); the first create waited until %s ms' % ([e['us'] // 1000 for e in op], cr and cr[0]['us'] // 1000))

    def mixed(self):
        """5: a long run with every kind of activity; the safety rows check every z7_rvp_* card call."""
        f = self.unit('mixed activity', stub_base=True, files={RUN: b''})
        f.limit = 2000000
        stream = f.addr('z7_tl_stream')
        t = 45000
        for cycle in range(40):
            k = cycle % 10
            if k == 0:
                f.at(t, lambda: f.half(1)); f.at(t + 1200, lambda: f.half(0))
            elif k == 1:
                f.at(t, lambda: f.wbyte(CAPTURE, 1)); f.at(t + 800, lambda: f.wbyte(CAPTURE, 0))
            elif k == 2:
                f.at(t, lambda: f.write(SLOTW, 1)); f.at(t + 3000, lambda: f.write(SLOTW, 0))
            elif k == 3:
                f.clip_at(t + 3000, 6000, tag='m%d' % cycle); f.at(t + 14000, lambda: f.set_movie(0)); t += 10000
            elif k == 4:
                f.at(t, lambda: f.put('z7_pmg_request', 1)); f.at(t + 4000, lambda: f.put('z7_pmg_request', 0))
            elif k == 5:
                f.at(t, lambda: f.put('z7_pm_running', 1)); f.at(t + 5000, lambda: f.put('z7_pm_running', 0))
            elif k == 6:
                f.at(t, lambda: f.write(stream + 12, f.streams()[1][0] | 1)); f.at(t + 2000, lambda: f.write(stream + 12, (f.streams()[1][0] | 1) + 1))
                for j in range(3):
                    f.at(t + 2000 * j, lambda: f.write(stream + 8, f.clock))
            elif k == 7:
                f.clip_at(t + 3000, 4000, mode='4k', tag='m%d' % cycle); f.at(t + 11000, lambda: f.set_movie(0)); t += 8000
            elif k == 8:
                f.at(t, lambda: f.set_movie(1)); f.at(t + 2000, lambda: f.set_movie(0))
            else:
                f.at(t, lambda: f.write(FULL, 1)); f.at(t + 700, lambda: f.write(FULL, 0))
            t += 17000
        f.until(t + 60000)
        h = f.hdr()
        self.check('mixed activity: the run did what it should: benchmark PASS, clips probed, crops written, many saves (%d saves, '
                   '%d clips, %d crop files)' % (len(f.saves), h['clips'], h['crop_files']),
                   h['bench_result'] == B_PASS and h['clips'] == 8 and h['crop_files'] == 4 and len(f.saves) >= 20, (h['bench_result'], h['clips'], h['crop_files']))
        self.log_check(f, 'mixed activity', full_ok=True)

    def save_cap(self):
        f = self.unit('save cap', stub_base=True, files={RUN: b''})
        f.limit = 3000000
        for k in range(75):
            f.at(40000 + 16000 * k, lambda g=f: g.set_movie(1)); f.at(40000 + 16000 * k + 1000, lambda g=f: g.set_movie(0))
        T = 40000 + 16000 * 75
        f.clip_at(T + 5000, 5000); f.at(T + 14000, lambda: f.set_movie(0))
        f.until(T + 40000)
        h = f.hdr()
        creates = [e for e in f.rvp_ops({'create'}) if e['path'] == path_vp(0)]
        self.check('save cap: (9) at most 60 log saves, SAVES_USED, no log create after the 60th (also not after the benchmark or a '
                   'later crop); the crop file is still written (%d saves)' % len(f.saves),
                   len(f.saves) == 60 and len(creates) == 60 and h['saves'] == 60 and h['flags'] & F_SAVES_USED and
                   h['crop_files'] == 1 and h['bench_result'] == B_PASS, (len(f.saves), len(creates), h['saves'], h['crop_files']))
        prev = None; prob = []
        for s in f.saves:
            if prev is not None and s['us'] - prev['us'] < 15000000:
                ev = [r['kind'] for r in parse(s['data'])['records'] if r['type'] == R_EVENT]
                if not set(ev[-3:]) & {E_TRIGGER, E_BENCH_START, E_BENCH_END, E_TRIGGER_DELETE, E_CROP_FILE}:
                    prob.append((s['us'] // 1000, (s['us'] - prev['us']) // 1000))
            prev = s
        self.check('save cap: (9) periodic saves at least 15 s apart (forced saves only at naming, benchmark start/end, after a crop)',
                   not prob, prob[:5])

    # ---- property 1
    def mismatch_unit(self, label, patches, safety=True):
        f = self.unit(label, safety=safety, layout='rom', stub_base=True, files={RUN: b''})
        for a, v in patches:
            f.u.mem_write(a, struct.pack('<I', v))
        f.tick(1)
        f.check_done_us = f._us
        f.clip_at(8000, 4000); f.at(13000, lambda: f.set_movie(0)); f.at(15000, lambda: f.half(1)); f.at(16000, lambda: f.half(0))
        f.until(30000)
        h = f.hdr()
        nat = {hex(a): n for (a, after), n in f.nat.items() if a != CLOCK}
        reads = sorted(f.rom_reads)
        checked = [(a, a + 4 * n) for a, n, _ in self.ranges] + [(a, a + 4) for a, _ in self.lits]
        outside = [hex(a) for a, n in reads if not inside(a, checked, n)]
        ok = (h['flags'] == F_OFF and h['ticks'] == 0 and h['data_used'] == 0 and not f.rvp_ops() and not nat and
              f.mmio_reads == 0 and f.slot_reads == 0 and f.ram_reads_any == 0 and not outside and f.win_count == 0)
        return f, ok, dict(flags=h['flags'], ops=len(f.rvp_ops()), natives=nat, mmio=f.mmio_reads, ram=f.ram_reads_any,
                           rom_outside=outside[:4], clock_calls=sum(n for (a, x), n in f.nat.items() if a == CLOCK))

    def mismatch(self):
        raw = self.ctx.raw
        word = lambda a: struct.unpack_from('<I', raw, a - ROM)[0]
        lits = {a for a, _ in self.lits}
        P = 0x01000193; PI = pow(P, -1, 1 << 32)
        bad = []
        for i, (a, n, hv) in enumerate(self.ranges):
            k = n // 2
            while a + 4 * k in lits:
                k = (k + 1) % n
            x = a + 4 * k
            f, ok, info = self.mismatch_unit('mismatch range %d' % i, [(x, word(x) ^ 0x00010000)])
            if not ok:
                bad.append((hex(a), info))
        self.check('firmware check: (1) each of the %d hashed ranges changed in turn -> OFF; after the check no Nikon RAM read, no '
                   'MMIO or slot access, no IRQ window, no file call, no native call but the clock, no ROM read outside the checked words'
                   % len(self.ranges), not bad, bad[:3])
        bad = []
        for j, (a, v) in enumerate(self.lits):
            new = v ^ 0x00000100
            patches = [(a, new)]
            rs = next((r for r in self.ranges if r[0] <= a < r[0] + 4 * r[1]), None)
            if rs:
                ws = [word(rs[0] + 4 * i) for i in range(rs[1])]
                k = (a - rs[0]) // 4
                st = [0x811c9dc5]
                for wv in ws:
                    st.append(((st[-1] ^ wv) * P) & 0xffffffff)
                if k + 1 < rs[1] and rs[0] + 4 * (k + 1) not in lits:
                    s_new = ((st[k] ^ new) * P) & 0xffffffff
                    patches.append((a + 4, st[k + 1] ^ s_new ^ ws[k + 1]))
                else:
                    want_prev = ((st[k + 1] * PI) & 0xffffffff) ^ new
                    patches.append((a - 4, ((want_prev * PI) & 0xffffffff) ^ st[k - 1]))
                pr = bytearray(raw)
                for pa, pv in patches:
                    struct.pack_into('<I', pr, pa - ROM, pv)
                assert fnv(bytes(pr), rs[0], rs[1]) == rs[2]
            f, ok, info = self.mismatch_unit('mismatch literal %d' % j, patches)
            if not ok:
                bad.append((hex(a), info))
        self.check('firmware check: (1) each of the %d literal words changed in turn (range hashes kept equal where it lies in a '
                   'range) -> OFF, same silence' % len(self.lits), not bad, bad[:3])
        f, ok, info = self.mismatch_unit('mismatch none', [], safety=False)
        self.check('firmware check: (1) control: the unchanged stock-main.bin passes the check in the emulator (NATIVE) with %d '
                   'ranges and %d literals' % (len(self.ranges), len(self.lits)), f.hdr()['flags'] & F_NATIVE and not ok, info)
        self.note('after a mismatch the worker still calls Nikon\'s millisecond clock once per tick (z7_pn_now before the off test, '
                  'raw_probe.h 800-802); the header comment (61-62) allows the module\'s own clock')

    # ---- negative tests: each checker must fail on doctored data
    def selftests(self):
        f0 = self.keep.get('clip')
        raw = self.ctx.raw
        a = self.ranges[0][0] - 4
        assert not any(r[0] <= a < r[0] + 4 * r[1] for r in self.ranges)
        f, ok, info = self.mismatch_unit('selftest unchecked word', [(a, struct.unpack_from('<I', raw, a - ROM)[0] ^ 1)], safety=False)
        self.check('negative (1): a changed word outside the checked ranges keeps the module on -> the firmware-check assertion fails',
                   not ok and f.hdr()['flags'] & F_NATIVE, info)
        f = self.unit('selftest mmio', safety=False)
        f.clip_at(10500, 3000); f.at(10400, lambda: f.l1.__setitem__(0x200, 0)); f.until(20000)
        self.check('negative (2): MMIO checker flags reads made while L1[0x200] is (believed) unmapped', f.mmio_bad, len(f.mmio_bad))
        f = self.unit('selftest stop-pending', safety=False)
        real = f.word
        f.word = lambda addr, w=real: 1 if addr == PSTOP else w(addr)
        f.clip_at(10500, 3000); f.until(20000)
        self.check('negative (2): MMIO checker flags reads made while the stop-pending word is (believed) nonzero',
                   f.mmio_bad and all(not x[7] for x in f.mmio_bad), f.mmio_bad[:2])
        self.check('negative (2): an MMIO write record fails the mmio_write row', [w for w in [('0x0', hex(PREV + 0x74), 4, 'x', 0)]
                                                                                  if MMIO_LO <= int(w[1], 16) < MMIO_HI])
        # IRQ: a cpsid turned into a nop -> reads with CPSR.I clear
        f = self.unit('selftest cpsid nop', safety=False)
        site = self.ctx.cpsid[0]
        f.u.mem_write(site, b'\x00\xbf')
        f.clip_at(10500, 3000); f.until(20000)
        self.check('negative (IRQ): the cpsid at %#x replaced by a nop -> the IRQ checker flags MMIO reads with CPSR.I clear'
                   % (site - BASE), f.irq_bad and any(not int(x[3], 16) & 0x80 for x in f.irq_bad), f.irq_bad[:2])
        f = self.unit('selftest window open at entry', safety=False)
        f.tick(1)
        f.preset_win = dict(site=0, us=f._us, mmio=0)
        f.tick(1)
        self.check('negative (IRQ): a native call made while a window is (believed) open is flagged', f.irq_call_bad, f.irq_call_bad[:2])
        img = bytearray(self.ctx.image)
        s0 = self.ctx.cpsid[0] - BASE
        img[s0 + 2:s0 + 6] = b'\x98\x47\x00\xbf'                    # blx r3; nop over the instruction after the cpsid
        w = irq_walk(bytes(img), [self.ctx.cpsid[0]])
        self.check('negative (IRQ): the static walk flags a blx placed inside a window', w[hex(s0)]['problems'], w)
        img = bytearray(self.ctx.image)
        e0 = self.ctx.cpsie[0] - BASE
        img[e0 - 2:e0] = b'\x00\xbf'                                # the bmi before a cpsie replaced: the walk runs on
        w = irq_walk(bytes(img), self.ctx.cpsid)
        self.check('negative (IRQ): the static walk does not accept a window whose skip test was removed (path runs past)',
                   any(v['problems'] or not v['ends'] for v in w.values()) or w != self.info.get('irq_walk'),
                   {k: (v['problems'][:1], v['ends']) for k, v in w.items()})
        # 3: stores
        f = self.unit('selftest store', safety=False)
        base = f.addr('z7_rvp_file')
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        s = self.ctx.m['symbols']['z7_rvp_alloc'] & ~1
        ins = list(md.disasm(self.ctx.image[s:s + 0x80], s))
        hit = None
        for i, x in enumerate(ins):
            if x.mnemonic == 'ldr' and '[pc, #' in x.op_str:
                la = ((x.address + 4) & ~3) + int(x.op_str.split('#')[1].rstrip(']'), 16)
                v = struct.unpack_from('<I', bytes(f.u.mem_read(BASE + la, 4)))[0]
                if v == base:
                    hit = (la, None)
            if x.mnemonic in ('movw', 'movt') and hit is None:
                pass
        if hit:
            f.u.mem_write(BASE + hit[0], struct.pack('<I', 0xa3000000))
            try:
                f.tick(3)
            except Exception:
                pass
            self.check('negative (3): z7_rvp_alloc record pointer redirected to Nikon RAM 0xA3000000 -> the store row fails',
                       f.bad_writes, f.bad_writes[:2])
        else:
            f.u.reg_write(UC_ARM_REG_PC, self.ctx.rvp[0][0])
            f.on_write(f.u, 0, 0xa3000000, 4, 0, None)
            f.on_write(f.u, 0, BASE + self.ctx.m['symbols']['z7_rvp_file'], 4, 0, None)
            self.check('negative (3): (no literal for the record pointer found, hook-level test) a z7_rvp_* store to Nikon RAM '
                       '0xA3000000 is flagged, one to its own file buffer is not', len(f.bad_writes) == 1, f.bad_writes[:2])
        rows = cache_rows([dict(kind='invalidate', rvp=True, a=0x44000000, n=64, src='x', us=0, spans=None, phase=1),
                           dict(kind='invalidate', rvp=True, a=SLOT0, n=0x45001, src='x', us=0, spans=[(SLOT0, SLOT0 + 0x400000)], phase=1),
                           dict(kind='clean', rvp=True, a=0xa1000000, n=64, src='x', us=0, heap=None),
                           dict(kind='clean', rvp=True, a=BASE, n=0x40001, src='x', us=0, heap=None)], BASE, self.ctx.mod_end)
        self.check('negative (4): cache checker flags an invalidate outside the slots, one of 0x45001 bytes, a clean of Nikon RAM and '
                   'a clean of 0x40001 bytes', len(rows['inval']) == 2 and len(rows['clean']) == 2, rows)
        if f0:
            ops = copy.deepcopy([e for e in f0.ops if e['kind'] == 'write' and e['rvp']][:1])
            prob = {}
            for key, mut in (('phase', lambda e: e['st'].__setitem__('phase', 1)), ('press', lambda e: e['st'].__setitem__('half', 1)),
                             ('gates_job', lambda e: e['st']['gates'].__setitem__('z7_pm_running', 1)),
                             ('gates_other', lambda e: e['st']['gates'].__setitem__('z7_tf_armed', 1)),
                             ('after5', lambda e: e.__setitem__('phase_end', (0, e['us'] - 4000000))),
                             ('streams', lambda e: e['st'].__setitem__('streams', [(1, 0, 0)] * 3)),
                             ('size', lambda e: e.__setitem__('size', 0x40001)), ('bin', lambda e: e.__setitem__('path', 'A:' + bs() + 'Z7RC01.BIN'))):
                e = copy.deepcopy(ops[0]); mut(e)
                prob[key] = bool(file_rows([e])[key])
            clean = file_rows(ops)
            self.check('negative (5): file checker passes the real call and flags it once doctored: phase, press, job gate, other gate, '
                       'within 5 s, busy stream, 256 KiB + 1, .BIN', all(prob.values()) and not any(v for k, v in clean.items()), prob)
            d = parse(f0.memory_file())
            raw_b = f0.saves[-1]['data']
            bad = bytearray(raw_b); struct.pack_into('<H', bad, 0x400 + 2, 5)
            p1, _ = log_problems(bytes(bad), 0)
            bad2 = bytearray(raw_b); struct.pack_into('<I', bad2, 0x54, header_of(raw_b)['samples'] + 1)
            p2, _ = log_problems(bytes(bad2), 0)
            self.check('negative (9): log checker flags a wrong record length and a wrong header count', p1 and p2, (p1[:1], p2[:1]))
            r = next(r for r in d['records'] if r['type'] == R_CROP)
            r2 = dict(r); r2['span'] = 20000
            self.check('negative (8): the crop rule model gives SLOW for span 20000 and the logged result for the real record',
                       crop_expected(r2) == C_SLOW and crop_expected(r) == r['result'])
            n0 = len(self.results)
            saved = self.results[:]
            dd = copy.deepcopy(d)
            for r in dd['records']:
                if r['type'] == R_BYTES:
                    r['row'] += 1; r['address'] += 3120; break
            for r in dd['records']:
                if r['type'] == R_SAMPLE:
                    r['ms'] += 1; break
            by_ = [r for r in dd['records'] if r['type'] == R_BYTES]
            if len(by_) > 2:
                by_[2]['ms'] += 1          # a BYTES record one ms off its change: no longer at a valid change
            idx = [i for i, r in enumerate(dd['records']) if r['type'] == R_INDEX]
            del dd['records'][idx[5]]
            cr = [r for r in dd['records'] if r['type'] == R_CROP]
            if cr:
                cr[0]['tries'] = 3
            for r in dd['records']:
                if r['type'] == R_EVENT and r['kind'] == E_PSTOP:
                    r['b'] = 9
            keep_by = list(f0.base_calls)
            f0.base_calls = [x for x in f0.base_calls if not (x[1] // 1000000 % 3 == 0 and x[2].startswith('z7_rvp_'))]
            self.neg = True
            try:
                self.clip_check(f0, dd, 1, 'NEG')
            finally:
                self.neg = False
            f0.base_calls = keep_by
            neg = self.results[n0:]
            self.results = saved
            failed = [r['name'] for r in neg if not r['ok']]
            want = ['yields', 'INDEX', 'SAMPLE records', 'BYTES records', 'each BYTES', 'crop tries', 'PSTOP event']
            self.check('negative (8, 10, 11): clip checkers fail on doctored records: a missing yield, a missing INDEX, a SAMPLE 1 ms '
                       'late, a BYTES row off by one, a crop try renumbered, a wrong PSTOP value', all(any(w in n for n in failed) for w in want), failed)
            c = f0.crop_files[0]
            keep = c['data']; c['data'] = keep[:5000] + bytes([keep[5000] ^ 1]) + keep[5001:]
            n0 = len(self.results); saved = self.results[:]
            self.neg = True
            try:
                self.crop_file_check(f0, d, 'NEG', '1080', 1)
            finally:
                self.neg = False
            neg = self.results[n0:]; self.results = saved; c['data'] = keep
            self.check('negative (8): crop-file checker flags one changed pixel byte', neg and not neg[0]['ok'], neg and neg[0]['detail'][:200])
            g = self.unit('selftest slot', safety=False)
            g.invals = type('L', (list,), {'append': lambda self, x: None})()
            g.clip_at(10500, 3000); g.until(16000)
            self.check('negative (11): slot-read checker flags reads with no invalidate since the bank was written', g.slot_bad, len(g.slot_bad))
        want = self.bench_expect(HEAP_PTR, (HEAP_PTR + 63) & ~63)
        got = [x for x in want if not (x[0] == 'delete' and x[1] == path_vb(5))]
        self.check('negative (6): the benchmark sequence comparison fails when one phase file is not deleted', got != want)
        pos = self.keep.get('frames_pos')
        self.check('negative (7): the positive frame control has BYTES, invalidates and slot reads, so the "none" assertion fails on it',
                   pos and pos[0] and pos[1] and pos[2], pos)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--build', type=Path, default=BUILD, help='module directory (Z7APP.BIN, module.json)')
    a.add_argument('--out', type=Path, default=OUT, help='JSON result; the log goes next to it (.log)')
    a.add_argument('--overwrite', action='store_true', help='replace an existing result')
    a.add_argument('--strict', action='store_true', help='stop at the first failing check')
    a.add_argument('--only', action='append', default=[], help='run only scenarios whose title contains this (repeatable); '
                   'static, baseline and call-site calibration always run')
    x = a.parse_args()
    out = x.out.resolve()
    allowed = [(ROOT / '.private').resolve()] + ([] if IN_TOOLS else [_HERE])
    if not any(out.is_relative_to(p) for p in allowed):
        raise SystemExit('--out must be inside %s' % ' or '.join(map(str, allowed)))
    if out.exists() and not x.overwrite:
        raise SystemExit('%s exists; pass --overwrite to replace it' % out)
    t0 = time.time()
    ctx = Ctx(x.build.resolve())
    au = Audit(ctx, x.strict)
    au.partial = bool(x.only)
    au.say('raw-probe audit: build %s sha256 %s, source %s' % (ctx.build, ctx.sha, SOURCE))
    always = ('static', 'baseline (base steps alone)', 'call-site calibration')
    for title, fn in (('static', au.static), ('baseline (base steps alone)', au.baseline), ('call-site calibration', au.calibrate_sites),
                      ('hook neutrality', au.neutrality), ('boot, naming, first save', au.boot), ('names', au.names),
                      ('clips', au.clips), ('long clip', au.long_clip), ('clip variants', au.clip_variants),
                      ('frame checks', au.frames), ('crops', au.crops), ('stop-pending word', au.stop_pending),
                      ('call-site drops', au.call_site_drops), ('IRQ windows', au.irq), ('benchmark pass', au.bench_pass),
                      ('benchmark cases', au.bench_cases), ('benchmark gates', au.bench_gates), ('crop file gating', au.crop_gating),
                      ('card rules', au.card_rules), ('mixed activity', au.mixed), ('save cap', au.save_cap),
                      ('firmware mismatch', au.mismatch), ('negative tests', au.selftests)):
        if x.only and title not in always and not any(o in title for o in x.only):
            continue
        au.scenario(title, fn)
    au.scenario('safety over all runs', au.safety_summary)
    failed = [r['name'] for r in au.results if not r['ok']]
    secs = round(time.time() - t0, 1)
    report = dict(passed=not failed, partial=bool(x.only), count=len(au.results), failed=len(failed), failures=failed, seconds=secs,
                  module_sha256=ctx.sha, build=str(ctx.build), stock_sha256=hashlib.sha256(ctx.raw).hexdigest(),
                  source=str(SOURCE), source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(), checks=au.results,
                  scenario_seconds=au.timing, native_calls_seen=au.native, info=au.info, notes=au.notes, camera_access=False,
                  card_access=False, chip_writes=False, scope=__doc__)
    au.say('%s: %d checks, %d failed, %.1f s' % ('PASSED' if not failed else 'FAILED', len(au.results), len(failed), secs))
    for n in failed:
        au.say('  failed: ' + n)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str) + '\n', encoding='utf-8', newline='\n')
    out.with_suffix('.log').write_text('\n'.join(au.lines) + '\n', encoding='utf-8', newline='\n')
    raise SystemExit(0 if not failed else 1)


if __name__ == '__main__':
    main()
