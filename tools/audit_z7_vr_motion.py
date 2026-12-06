"""RAM-only body-VR (IBIS) motion logger (plugins/vr_motion_log.h): offline audit (MIT).

Runs the compiled --vr-motion module on the real stock C 3.80 MAIN image under
Unicorn with the trap-fire fixture (audit_z7_trap_fire.FireUnit) and drives
the real worker hook z7_tl_combined_worker (z7_tl_worker, persistence_worker,
then z7_vmo_worker) once per fake second. Supplied: Nikon's millisecond clock
(the fixture's), the microsecond time 0x101B329C (clock x 1000 plus a 64-bit
offset), the delay 0x1017081E (advances the fake clock, runs the scenario
timeline and the history model) and the card file calls (open finds existing
files; create, write, close, clean). A model of Nikon's body-VR history fills
the eight request slots (64-bit request times, int16 samples stored as
sign-extended words, interval bytes), the reply counters P/C/W, the slot index
J and the raw reply cache, as the C 3.80 reply handler does: a completed
request publishes its samples, C and P step together and J moves on to the
next slot, whose request time is already newer than its samples.

Every module->Nikon call is attributed to the module function it came from
(a code hook on each module instruction that can leave module code, found by
disassembly). Writes outside the stack and the module, and reads of Nikon RAM
outside the documented words, are checked by PC in every run; a few runs also
track every write (ownership of module variables) or every read (counts,
mid-copy changes). Unicorn 2.1.4 caveat: some memory hooks change how the
module runs (the IT-block state after a hooked access inside an IT block): a
write hook ranged over the module's memory (v3: batches stored twice) and an
unranged read hook (v5: an invalid-instruction stop in z7_vmo_state). The
layouts used here (read hooks on Nikon RAM only, write hooks outside the stack
and the module, one unranged write hook for the ownership runs) are checked by
the 'hook neutrality' scenario: identical module memory, file calls and saved
file with each layout and with no memory hooks, on every build audited. Checks
(numbers as in the audit brief): 1 native calls and no BodyVr code, 2 memory,
3 firmware check (19 range hashes recomputed from the stock image, literal
values, mutations), 4 busy polls, 5 slot J, order, dedupe, ts 0, 6 mid-copy
changes, 7 batch flags, 8 batch contents, 9..12 sessions, caps, recording,
gates, 13 buffer and tick array full, 14..16 naming and save rules, 17 the
saved file layout; plus early ticks, count revisions and contradictions,
yield timing after slow steps, heartbeat contents and self-tests that break
the module or the firmware on purpose and require the matching check to fail.
Module v5 (file format 2): an idle session end clears the press latch; the REC
word is logged only (state bit 5) and recording is the phase byte; capture
byte and capture-pending word held at one raw value for 60 s in movie mode are
taken as stuck (header stuck 0xEC, stuck_ms 0xF0), never in photo mode.
No camera, card or chip access.
"""
import argparse
import bisect
import gc
import hashlib
import json
import re
import struct
import sys
import time
import traceback
from pathlib import Path

import capstone
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

from audit_z7_capture_admission import BASE as ROM, STACK, STOP
from audit_z7_trap_fire import BASE, FireUnit
from audit_z7_vr_survey import FORBIDDEN as SURVEY_SENDERS
from prepare_flash_review import ROOT

BUILD = ROOT / '.private/builds/20261206-vr-motion-02/vr-motion'
OUT = ROOT / '.private/builds/20261206-vr-motion-02/checks/vr-motion-audit.json'
STOCK = ROOT / '.private/builds/20261020-laptop-01/stock-main.bin'
SOURCE = ROOT / 'z7-native-modules/plugins/vr_motion_log.h'

# Nikon RAM the module reads (vr_motion_log.h).
TS, AX, COUNTS, HIST_END = 0xa235b690, (0xa235b6d0, 0xa235b750, 0xa235b7d0), 0xa235b850, 0xa235b858
J, P, C, W = 0xa18b5928, 0xa18b6070, 0xa18b6074, 0xa18b6078
RAW, RAW_BYTES = 0xa23630b4, 3 * 0xc0
HALF, FULL, CAPTURE, SLOT, MOVIE, REC, PHASE = 0xa18b89e0, 0xa18b89e4, 0xa18b83c0, 0xa238bb28, 0xa201d510, 0xa18e2a5c, 0xa18152dc
RAM_VR, FOCAL, LENS = 0xa24e33fc, 0xa24e25a8, 0xa24e2600
DOCUMENTED = [(TS, HIST_END), (J, J + 1), (P, W + 4), (RAW, RAW + RAW_BYTES), (HALF, HALF + 4), (FULL, FULL + 4),
              (CAPTURE, CAPTURE + 1), (SLOT, SLOT + 4), (MOVIE, MOVIE + 1), (REC, REC + 4), (PHASE, PHASE + 1),
              (RAM_VR, RAM_VR + 4), (FOCAL, FOCAL + 4), (LENS, LENS + 4)]
PROTECTED = [(TS, HIST_END), (J, J + 1), (P, W + 4), (RAW, RAW + RAW_BYTES)]       # history and controls
ADDRESSES = [TS, AX[0], AX[1], AX[2], COUNTS, J, P, C, W, RAW, HALF, FULL, CAPTURE, SLOT, REC, PHASE]

# Native entry points (Thumb bit cleared, as the code hook sees them).
CLOCK, US, DELAY = 0x101f50cc, 0x101b329c, 0x1017081e
OPEN, CREATE, WRITE, CLOSE, CLEAN = 0x1027bfa2, 0x1027c0da, 0x1027c048, 0x1027bfcc, 0x101e9f38
VMO_ALLOW = {CLOCK: 'clock', US: 'microsecond time', DELAY: 'delay', OPEN: 'open', CREATE: 'create',
             WRITE: 'write', CLOSE: 'close', CLEAN: 'clean'}
FILES = {OPEN: 'open', CREATE: 'create', WRITE: 'write', CLOSE: 'close', CLEAN: 'clean'}
SENDERS = {0x100f1f9e, 0x101c692a, 0x100b5e32, 0x10115c74, 0x100b6054} | set(SURVEY_SENDERS)
NO_EXEC = ((0x100b5000, 0x100b7000), (0x100f1000, 0x100f4000))
NIKON_CODE = (0x10000000, 0x13ffffff)

US0 = 7 << 32                           # microsecond time = US0 + clock * 1000
HIST_US0 = (3 << 32) + 0xf0000000       # Nikon's request times; the high word steps after ~8400 requests
C0, S0 = 0x0001ffc0, 5                  # counters start 64 below a 16-bit wrap; J not tied to C
DATA, TICKS, RESERVE = 229376, 768, 1024
MAGIC, VERSION = 0x4d56375a, 2
END_IDLE, END_CAP, END_GATE, END_FULL = 1, 2, 3, 4
B_FIRST, B_INVALID, B_OVERRUN, B_REVISED, B_CONTRADICT = 1, 2, 4, 8, 16
F_NATIVE, F_OFF, F_FULL, F_NAMED, F_NO_NAME, F_TICKS_FULL, F_SAVES_USED = 1, 2, 4, 8, 16, 32, 64
S_HALF, S_FULL, S_CAPTURE, S_SLOT, S_MOVIE, S_REC, S_PHASE, S_SESSION = 1, 2, 4, 8, 16, 32, 64, 128
E_START, E_END, E_STATE, E_OVERRUN = 1, 2, 3, 4

HEADER = ('magic version header_bytes data_offset file_bytes data_used data_size records flags boot_ms boot_us_lo '
          'boot_us_hi now_ms ticks sessions batches polls accepted busy unstable overruns invalid snaps events saves '
          'save_errors last_save_ms file_index tick_count tick_bytes tick_offset max_poll_gap_ms gated_sessions yields '
          'marker_ms last_session_ms c_first c_last now_us_lo now_us_hi').split()
EXTRA = ('contradictions', 'count_revisions', 'early_ticks', 'stuck', 'stuck_ms')    # 0xE0..0xF0 (format 2)
TICK = ('ms', 'us', 'p', 'c', 'ts', 'state', 'lens', 'focal', 'vr', 'j', 'x', 'y', 'z', 'pad')
SESSION = ('start_ms end_ms start_us_lo start_us_hi end_us_lo end_us_hi start_state end_state end_reason polls '
           'accepted busy unstable batches overruns invalid c_start c_end max_dc max_poll_gap_ms snaps').split()
SIZES = {1: 88, 2: 24, 3: 36, 4: 604}
RAW_PATTERN = bytes((i * 13 + 7) & 255 for i in range(RAW_BYTES))
assert len(HEADER) == 40 and len(SESSION) == 21


def vmo_name(k):
    return 'A:' + chr(92) + 'Z7VRMOT' + (str(k) if k else '') + '.DAT'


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


# ---------------------------------------------------------------- file layout (independent of the module)
def header_of(b):
    h = dict(zip(HEADER, struct.unpack_from('<40I', b, 0)))
    h['addresses'] = list(struct.unpack_from('<16I', b, 0xa0))
    h.update(zip(EXTRA, struct.unpack_from('<5I', b, 0xe0)))
    h['reserved_zero'] = not any(b[0xf4:0x400])
    return h


def parse(b):
    """Header 0x400, 768 ticks of 40 bytes at 0x400, records at 0x7C00; walk until data_used."""
    h = header_of(b)
    ticks = [dict(zip(TICK, struct.unpack_from('<7IHBB4h', b, 0x400 + 40 * i))) for i in range(min(h['tick_count'], TICKS))]
    recs, off, base = [], 0, 0x7c00
    while off < h['data_used']:
        a = base + off
        if a + 2 > len(b):
            raise ValueError('record header past the end of the data at %d' % off)
        t, words = b[a], b[a + 1]
        if SIZES.get(t) != 4 * words or a + 4 * words > len(b):
            raise ValueError('bad record type %d words %d at data offset %d' % (t, words, off))
        if t == 1:
            r = dict(zip(SESSION, struct.unpack_from('<21I', b, a + 4)), index=struct.unpack_from('<H', b, a + 2)[0])
        elif t == 2:
            ms, us, state, c = struct.unpack_from('<4I', b, a + 4)
            r = dict(kind=struct.unpack_from('<H', b, a + 2)[0], ms=ms, us=us, state=state, c=c, j=b[a + 20],
                     w=b[a + 21], p_minus_c=b[a + 22], aux=b[a + 23])
        elif t == 3:
            c, flags = struct.unpack_from('<HH', b, a + 8)
            s = struct.unpack_from('<12h', b, a + 12)
            r = dict(slot=b[a + 2], count=b[a + 3], ts=struct.unpack_from('<I', b, a + 4)[0], c=c, flags=flags,
                     s=[list(s[0:4]), list(s[4:8]), list(s[8:12])])
        else:
            ms, us, p, c, w, j = struct.unpack_from('<6I', b, a + 4)
            r = dict(index=struct.unpack_from('<H', b, a + 2)[0], ms=ms, us=us, p=p, c=c, w=w, j=j, raw=bytes(b[a + 28:a + 604]))
        r['type'] = t; r['offset'] = off
        recs.append(r)
        off += 4 * words
    return dict(header=h, ticks=ticks, records=recs, end=off, size=len(b))


def sessions_of(recs):
    out, orphans = [], []
    for r in recs:
        if r['type'] == 1:
            out.append(dict(rec=r, items=[]))
        elif out:
            out[-1]['items'].append(r)
        else:
            orphans.append(r)
    return out, orphans


# ---------------------------------------------------------------- Nikon's body-VR history
class History:
    def __init__(self, f, period=32, per_step=1, running=True):
        self.f, self.period, self.per_step, self.running = f, period, per_step, running
        self.done = 0; self.req = {}; self.by_ts = {}; self.bad = {}; self.force = {}
        self.next_ms = f.clock + period
        f.u.mem_write(TS, bytes(HIST_END - TS))
        f.write(P, C0); f.write(C, C0); f.write(W, 0); f.wbyte(J, S0)
        self.put_ts(S0, self.ts(0)); self.put_raw()

    @staticmethod
    def ts(n):
        return HIST_US0 + 32000 * n + (n * 7919) % 997

    @staticmethod
    def sample(n, a, e):
        return (n * 131 + a * 1031 + e * 257 + 17) % 60001 - 30000

    @staticmethod
    def count(n):
        return (n * 37 + 11) & 255

    @staticmethod
    def slot(n):
        return (S0 + n) & 7

    def j(self):
        return (S0 + self.done) & 7

    def c(self):
        return (C0 + self.done) & 0xffffffff

    def put_ts(self, k, t):
        self.f.u.mem_write(TS + 8 * k, struct.pack('<Q', t))

    def put_raw(self):
        self.f.u.mem_write(RAW, struct.pack('<I', self.c()) + RAW_PATTERN[4:])

    def complete(self):
        n = self.done; k = self.slot(n); u = self.f.u
        s = [[self.sample(n, a, e) for e in range(4)] for a in range(3)]
        if n in self.bad:
            a, e = self.bad[n]; s[a][e] = -32768
        for a in range(3):
            u.mem_write(AX[a] + 16 * k, struct.pack('<4i', *s[a]))
        u.mem_write(COUNTS + k, bytes([self.count(n)]))
        self.req[n] = dict(slot=k, ts=self.ts(n), count=self.count(n), s=s)
        self.by_ts[self.ts(n) & 0xffffffff] = n
        self.done += 1
        u.mem_write(P, struct.pack('<3I', self.c(), self.c(), 0))
        u.mem_write(J, bytes([self.j()]))
        self.put_ts(self.j(), self.ts(self.done)); self.put_raw()

    def controls(self):
        self.f.u.mem_write(P, struct.pack('<3I', self.c(), self.c(), 0)); self.f.u.mem_write(J, bytes([self.j()]))
        for a, v in self.force.items():
            v = v(self) if callable(v) else v
            if a == J:
                self.f.u.mem_write(J, bytes([v]))
            else:
                self.f.write(a, v)

    def advance(self, now):
        n0 = self.done
        while self.running and now >= self.next_ms:
            for _ in range(self.per_step):
                self.complete()
            self.next_ms += self.period
        if self.force and self.done != n0:
            self.controls()

    def jump(self, n):
        for _ in range(n):
            self.complete()
        if self.force:
            self.controls()

    def start(self, now):
        self.running = True; self.next_ms = now + self.period

    def n_window(self, c):
        """Requests visible to a poll that saw C = c: the seven slots other than J."""
        cc = (c - C0) & 0xffffffff
        return set(range(max(0, cc - 7), cc))


class Trigger:
    def __init__(self, addr, action, nth=1, label=''):
        self.addr, self.action, self.nth, self.label = addr, action, nth, label
        self.count = 0; self.pre = None; self.post = None; self.clock = None


# ---------------------------------------------------------------- the emulated camera
class Ctx:
    def __init__(self, build):
        self.build = build
        self.m = json.loads((build / 'module.json').read_text())
        self.p = (build / 'Z7APP.BIN').read_bytes()
        self.raw = STOCK.read_bytes()
        self.sha = hashlib.sha256(self.p).hexdigest()
        assert self.sha == self.m['module_sha256'], 'Z7APP.BIN does not match module.json'
        assert self.m['configuration'].get('vr_motion'), 'not a --vr-motion build'
        self.image = self.p[64:64 + self.m['image_bytes']]
        self.code_end = BASE + self.m['image_bytes']
        self.mod_end = BASE + self.m['image_bytes'] + self.m['bss_bytes']
        fd = self.m['function_details']
        self.funcs = sorted((BASE + (v['address'] & ~1), BASE + (v['address'] & ~1) + v['bytes'], k) for k, v in fd.items())
        self.starts = [x[0] for x in self.funcs]
        self.vmo = [(lo, hi) for lo, hi, k in self.funcs if k.startswith('z7_vmo_')]
        assert any(k == 'z7_vmo_worker' for _, _, k in self.funcs)
        syms = sorted((v & ~1, k) for k, v in self.m['symbols'].items())
        self.sym_off = [o for o, _ in syms]; self.sym_name = [k for _, k in syms]
        self.cache = {}
        self.exits, self.yield_back = exit_sites(self)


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

    def vmo_pc(self, pc):
        for lo, hi in self.vmo:
            if lo <= pc < hi:
                return True
        return False

    def owner(self, off):
        i = bisect.bisect_right(self.sym_off, off) - 1
        return self.sym_name[i] if i >= 0 else '?'


def exit_sites(ctx):
    """Every module instruction that can leave module code for Nikon code (register branches and calls, pc writes
    other than returns, immediate branches outside the image), found by sweeping the whole image and every function
    from its start with literal pools skipped. A code hook on each marks the next Nikon instruction as an entry from
    that function; no per-block hook on module code is needed. Extra sites (data decoded as a branch) are harmless.
    Also the instruction after each 'bl persistence_worker' in z7_vmo_* code: the yield has returned there."""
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
            if name.startswith('z7_vmo_') and m == 'bl' and imm and int(op[1:], 16) == BASE + pw:
                back.add(i.address + i.size)
    return sorted(exits), sorted(back)


class Unit(FireUnit):
    def __init__(self, ctx, label, model=True, period=32, per_step=1, running=True, files=None, watch_reads=False,
                 own_writes=False, bare=False):
        self.ctx, self.label = ctx, label
        self.timeline = []; self.seq = 0; self.trans = {}; self.cur_src = None; self.pending = None
        self.watch_reads, self.own_writes, self.bare = watch_reads, own_writes, bare
        self.file_log = []; self.fds = {}; self.next_fd = 0x40; self.saves = []
        self.base_calls = []; self.forbidden = []; self.bad_writes = []; self.foreign_writes = []
        self.undocumented = set(); self.protected_reads = 0; self.vmo_ram_reads = 0; self.vmo_ram_writes = 0
        self.triggers = []; self.undo = []; self.poll_log = []; self.tick_log = []; self.max_used = 0
        self.fault = None; self.limit = 8000000; self.slow_yield = 0; self.yield_ret = None; self.yield_returns = []
        self.rec_on_at = None; self.rec_off_at = None; self.applied = {}; self.first_tick = None
        self.stub_base = False; self.rec_offs = []
        super().__init__(ctx.raw, ctx.m, ctx.p)
        u = self.u
        handles = list(u._callbacks)
        assert len(handles) == 2, 'fixture hook layout changed'
        u.hook_del(handles[1])                     # the fixture's per-instruction hook: Nikon code only
        u.hook_add(UC_HOOK_CODE, self.hook, begin=NIKON_CODE[0], end=NIKON_CODE[1])
        for a in ctx.exits:                        # module -> Nikon transfers (see exit_sites)
            u.hook_add(UC_HOOK_CODE, self.on_exit, begin=a, end=a)
        for a in ctx.yield_back:
            u.hook_add(UC_HOOK_CODE, self.on_yield_back, begin=a, end=a)
        for name in ('z7_tl_worker', 'persistence_worker'):
            a = self.addr(name) & ~1
            u.hook_add(UC_HOOK_CODE, self.on_base, name, begin=a, end=a)
        # Memory hooks. Unicorn 2.1.4 caveat found here: some hooks change how the module runs (after a hooked access
        # inside an IT block the IT state is left set, so the next instructions run as if still inside it): a write
        # hook ranged over the module's own memory (v3: batches stored twice) and an unranged read hook (v5: invalid
        # instruction in z7_vmo_state). So reads are hooked on Nikon RAM only and the ownership runs use an unranged
        # write hook; the 'hook neutrality' scenario compares every layout used here with no memory hooks at all.
        #   Reads: every read of 0xA0000000..0xA3FFFFFF when watch_reads (counts, mid-copy triggers); otherwise only
        #   reads outside the documented words (plus 3 bytes before each gap, for reads that run over an end).
        #   Writes: everywhere except the stack and the module; all of them when own_writes (ownership check).
        if bare:
            pass
        else:
            if watch_reads:
                u.hook_add(UC_HOOK_MEM_READ, self.on_read, begin=0xa0000000, end=0xa3ffffff)
            else:
                for lo, hi in gaps(DOCUMENTED, 0xa0000000, 0xa4000000):
                    u.hook_add(UC_HOOK_MEM_READ, self.on_read, begin=max(0xa0000000, lo - 3), end=hi - 1)
            if own_writes:
                u.hook_add(UC_HOOK_MEM_WRITE, self.on_write)
            else:
                for lo, hi in ((0, STACK), (STACK + 0x10000, BASE), (ctx.mod_end, 0x100000000)):
                    u.hook_add(UC_HOOK_MEM_WRITE, self.on_write, begin=lo, end=hi - 1)
        if files:
            self.files.update(files)
        self.prepare()
        for a in (HALF, FULL, SLOT, REC, LENS, FOCAL, RAM_VR):
            self.write(a, 0)
        for a in (CAPTURE, MOVIE, PHASE):
            self.wbyte(a, 0)
        self.write(RAM_VR, 1); self.write(FOCAL, 50); self.write(LENS, 0x1234)
        for a, b in PROTECTED:
            self.ensure(a, b - a)
        self.model = History(self, period, per_step, running) if model else None

    # --- memory helpers
    def ensure(self, a, n):
        for page in range(a & ~0xfff, a + n, 0x1000):
            try:
                self.u.mem_read(page, 1)
            except Exception:
                self.u.mem_map(page, 0x1000)

    def wbyte(self, a, v):
        try:
            self.u.mem_read(a, 1)
        except Exception:
            self.u.mem_map(a & ~0xfff, 4096)
        self.u.mem_write(a, bytes([v & 255]))

    def byte(self, a):
        return self.u.mem_read(a, 1)[0]

    def cstr(self, a):
        out = b''
        while len(out) < 64:
            try:
                chunk = bytes(self.u.mem_read(a + len(out), 16))
            except Exception:
                chunk = bytes(self.u.mem_read(a + len(out), 1))
            if b'\0' in chunk:
                return (out + chunk.split(b'\0')[0]).decode()
            out += chunk
        return out.decode()

    def hdr(self):
        return header_of(bytes(self.u.mem_read(self.addr('z7_vmo_file'), 0x400)))

    def memory_file(self):
        used = struct.unpack('<I', self.u.mem_read(self.addr('z7_vmo_file') + 0x14, 4))[0]
        return bytes(self.u.mem_read(self.addr('z7_vmo_file'), 0x7c00 + min(used, DATA)))

    def counters(self):
        w = struct.unpack('<24I', self.u.mem_read(self.addr('z7_vmo_file'), 96))
        return dict(data_used=w[5], batches=w[15], polls=w[16], accepted=w[17], busy=w[18], unstable=w[19])

    # --- scenario helpers
    def at(self, t, fn, tag=None):
        self.seq += 1
        self.timeline.append((t, self.seq, fn, tag)); self.timeline.sort(key=lambda x: (x[0], x[1]))

    def run_timeline(self):
        while self.timeline and self.timeline[0][0] <= self.clock:
            t, _, fn, tag = self.timeline.pop(0)
            fn()
            if tag:
                self.applied[tag] = self.clock

    def half(self, on):
        self.write(HALF, 1 if on else 0)

    def recording(self, on, phase=False):
        if phase:
            self.wbyte(PHASE, 1 if on else 0)
        else:
            self.write(REC, 1 if on else 0)
        if not phase:                               # v5: the REC word is logged only
            return
        if on:
            self.rec_on_at = self.clock; self.rec_off_at = None
        else:
            self.rec_off_at = self.clock; self.rec_offs.append(self.clock)

    def press_at(self, t, hold, tag='p'):
        self.at(t, lambda: self.half(1), tag + '-down')
        if hold is not None:
            self.at(t + hold, lambda: self.half(0), tag + '-up')

    def tick(self, n=1, advance=1000):
        assert self.watch_reads or not self.triggers, 'read triggers need watch_reads'
        for _ in range(n):
            self.run_timeline()
            if self.model:
                self.model.advance(self.clock)
            if self.first_tick is None:
                self.first_tick = self.clock
            self.tick_log.append(self.ram_state())
            self.poll_log.append((self.clock, struct.unpack('<I', self.u.mem_read(C, 4))[0], self.counters(), 'tick'))
            self.invoke('z7_tl_combined_worker', context='worker')
            self.max_used = max(self.max_used, self.counters()['data_used'])
            self.clock += advance

    def until(self, t, advance=1000):
        while self.clock < t:
            self.tick(1, advance)

    def ram_state(self):
        w = lambda a: struct.unpack('<I', self.u.mem_read(a, 4))[0]
        j = self.byte(J); newest = (j + 7) & 7
        sx = lambda a: struct.unpack('<i', self.u.mem_read(a + 16 * newest + 12, 4))[0]
        return dict(clock=self.clock, p=w(P), c=w(C), w=w(W), j=j, ts=w(TS + 8 * newest), x=sx(AX[0]), y=sx(AX[1]),
                    z=sx(AX[2]), lens=w(LENS), focal=w(FOCAL) & 0xffff, vr=w(RAM_VR) & 255)

    def call(self, address, *args):
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.u.reg_write(reg, value)
        self.u.reg_write(UC_ARM_REG_SP, STACK + 0xff00); self.u.reg_write(UC_ARM_REG_LR, STOP | 1)
        self.pending = None
        self.u.emu_start(address | 1, STOP, timeout=300 * 1000000)
        pc = self.u.reg_read(UC_ARM_REG_PC)
        assert pc == STOP, 'call did not return (pc %s)' % hex(pc)
        return self.u.reg_read(UC_ARM_REG_R0)

    # --- hooks
    def on_exit(self, u, address, size, data):
        self.pending = address

    def on_yield_back(self, u, address, size, data):
        if address == self.yield_ret:
            self.yield_returns.append(self.clock); self.yield_ret = None

    def on_base(self, u, address, size, name):
        lr = u.reg_read(UC_ARM_REG_LR)
        via = self.ctx.func(lr & ~1)
        self.base_calls.append((name, self.clock, via))
        if via.startswith('z7_vmo_'):
            if name == 'z7_tl_worker' and self.slow_yield:
                self.clock += self.slow_yield
            if name == 'persistence_worker':
                self.yield_ret = lr & ~1
        if self.stub_base:
            self.ret(0)

    def on_read(self, u, access, addr, size, value, data):
        if not 0xa0000000 <= addr <= 0xa3ffffff:
            return
        pc = u.reg_read(UC_ARM_REG_PC)
        if not BASE <= pc < self.ctx.code_end:
            return
        if inside(addr, PROTECTED, size):
            self.protected_reads += 1
        if not self.ctx.vmo_pc(pc):
            return
        self.vmo_ram_reads += 1
        if not inside(addr, DOCUMENTED, size):
            self.undocumented.add((hex(addr), size, self.ctx.func(pc)))
        for t in self.triggers:
            if t.pre is None and addr == t.addr:
                t.count += 1
                if t.count == t.nth:
                    t.pre = self.counters(); t.clock = self.clock
                    t.action()

    def on_write(self, u, access, addr, size, value, data):
        pc = u.reg_read(UC_ARM_REG_PC)
        if not self.ctx.vmo_pc(pc):
            return
        if STACK <= addr and addr + size <= STACK + 0x10000:
            return
        if BASE <= addr and addr + size <= self.ctx.mod_end:
            owner = self.ctx.owner(addr - BASE)
            if not owner.startswith('z7_vmo_') and len(self.foreign_writes) < 20:
                self.foreign_writes.append((hex(pc), hex(addr), owner))
            return
        if 0xa0000000 <= addr <= 0xa3ffffff:
            self.vmo_ram_writes += 1
        if len(self.bad_writes) < 20:
            self.bad_writes.append((hex(pc), hex(addr), size, self.ctx.func(pc)))

    def hook(self, u, a, size, c):
        if self.pending is not None:
            self.cur_src = self.ctx.func(self.pending); self.pending = None
            key = (a, self.cur_src); self.trans[key] = self.trans.get(key, 0) + 1
        if a in SENDERS or inside(a, NO_EXEC):
            self.forbidden.append((hex(a), self.cur_src, self.clock))
            raise AssertionError('Nikon BodyVr/command code executed at %s (from %s)' % (hex(a), self.cur_src))
        if a == DELAY:
            self.on_delay(u); return
        if a == US:
            u.mem_write(u.reg_read(UC_ARM_REG_R0), struct.pack('<Q', US0 + self.clock * 1000)); self.ret(0); return
        if a in FILES:
            self.file_call(u, a); return
        super().hook(u, a, size, c)

    def on_delay(self, u):
        ms = u.reg_read(UC_ARM_REG_R0)
        k = self.counters()
        if self.cur_src and self.cur_src.startswith('z7_vmo_'):
            self.poll_log.append((self.clock, struct.unpack('<I', u.mem_read(C, 4))[0], k, 'poll'))
        self.max_used = max(self.max_used, k['data_used'])
        for t in self.triggers:
            if t.pre is not None and t.post is None:
                t.post = k
        for fn in self.undo:
            fn()
        self.undo = []
        self.clock += max(1, ms)
        if self.limit and self.clock > self.limit:
            raise AssertionError('scenario ran past its time limit %d' % self.limit)
        self.run_timeline()
        if self.model:
            self.model.advance(self.clock)
        self.ret(0)

    def file_call(self, u, a):
        r0, r1, r2, r3 = (u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        vmo = bool(self.cur_src) and self.cur_src.startswith('z7_vmo_')
        e = dict(kind=FILES[a], clock=self.clock, src=self.cur_src, vmo=vmo)
        if a == OPEN:
            e['path'] = path = self.cstr(r0)
            if path in self.files:
                fd = self.next_fd; self.next_fd += 1; self.fds[fd] = path; e['fd'] = fd; self.ret(fd)
            else:
                self.ret(0xffffffff)
        elif a == CREATE:
            e['path'] = path = self.cstr(r0)
            if vmo:
                self.saves.append(dict(clock=self.clock, path=path, ram=dict(
                    half=self.word(HALF), full=self.word(FULL), capture=self.byte(CAPTURE), slot=self.word(SLOT),
                    rec=self.word(REC), phase=self.byte(PHASE)), streams=[struct.unpack('<3I', u.mem_read(
                        self.addr('z7_tl_stream') + 12 * i, 12)) for i in range(3)], jobs=[self.get(n) for n in (
                        'z7_pm_running', 'z7_pn_job_active', 'z7_pmg_state', 'z7_pmg_request')],
                    rec_off=self.rec_off_at, rec_on=self.rec_on_at, data=None))
            if vmo and self.fault == 'create':
                self.ret(0x80000001)
            else:
                self.files[path] = b''
                fd = self.next_fd; self.next_fd += 1; self.fds[fd] = path; e['fd'] = fd; self.ret(fd)
        elif a == WRITE:
            path = self.fds.get(r0)
            assert path is not None, 'write to a file descriptor that is not open'
            data = bytes(u.mem_read(r1, r2)); e.update(path=path, size=r2)
            self.files[path] += data
            u.mem_write(r3, struct.pack('<I', len(data))); self.ret(0)
            if vmo and self.saves:
                self.saves[-1]['data'] = data
        elif a == CLOSE:
            e['path'] = self.fds.pop(r0, None); self.ret(0)
        else:
            e['size'] = r1; self.ret(0)
        self.file_log.append(e)

    # --- results
    def vmo_files(self, kinds=None):
        return [e for e in self.file_log if e['vmo'] and (kinds is None or e['kind'] in kinds)]

    def yields(self):
        return [(n, t) for n, t, via in self.base_calls if via.startswith('z7_vmo_')]


# ---------------------------------------------------------------- the audit
class Audit:
    def __init__(self, ctx, strict=False):
        self.ctx = ctx; self.results = []; self.units = []; self.base_set = None; self.strict = strict
        self.rows = {}; self.native = {}
        self.lines = []; self.timing = {}; self.notes = []

    def say(self, s):
        print(s, flush=True); self.lines.append(s)

    def check(self, name, ok, detail=''):
        ok = bool(ok)
        self.results.append(dict(name=name, ok=ok, detail='' if ok else str(detail)[:3000]))
        text = str(detail)
        text = text[-900:] if text.startswith('Traceback') else text[:600]
        self.say(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <-- ' + text))
        if not ok and self.strict:
            raise AssertionError(name)
        return ok

    def flush(self):
        """Keep the safety facts of the finished runs and free their emulators."""
        for f in self.units:
            self.rows[f.label] = self.safety(f)
            for (a, src), n in f.trans.items():
                self.native.setdefault(hex(a), set()).add('z7_vmo_*' if src.startswith('z7_vmo_') else 'base steps')
        self.units = []
        gc.collect()

    def unit(self, label, safety=True, **kw):
        self.flush()
        f = Unit(self.ctx, label, **kw)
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

    # ---- generic consistency of a saved or in-memory file
    def layout(self, f, b, label):
        """17: walk the records; header geometry; SNAP raw = Nikon's cache when copied."""
        try:
            d = parse(b)
        except Exception as e:
            self.check(label + ': file parses (17)', False, e)
            return None
        h = d['header']
        prob = []
        if (h['magic'], h['version'], h['header_bytes'], h['data_offset'], h['data_size'], h['tick_offset'],
                h['tick_bytes']) != (MAGIC, VERSION, 0x400, 0x7c00, DATA, 0x400, 40):
            prob.append('header geometry %r' % [h[k] for k in ('magic', 'version', 'header_bytes', 'data_offset',
                                                               'data_size', 'tick_offset', 'tick_bytes')])
        if d['end'] != h['data_used']:
            prob.append('walk ends at %d, data_used %d' % (d['end'], h['data_used']))
        if h['data_used'] > DATA:
            prob.append('data_used > data_size')
        if len(b) != 0x7c00 + h['data_used']:
            prob.append('file %d bytes, header+ticks+data_used %d' % (len(b), 0x7c00 + h['data_used']))
        if h['records'] != len(d['records']):
            prob.append('records %d, walked %d' % (h['records'], len(d['records'])))
        if h['addresses'] != ADDRESSES or not h['reserved_zero']:
            prob.append('address table or reserved words from 0xF4')
        if getattr(f, 'expect_stuck', False):
            if not h['stuck'] or h['stuck'] & ~(S_CAPTURE | S_SLOT) or not h['stuck_ms']:
                prob.append('stuck %#x stuck_ms %d: expected capture/slot bits and a time' % (h['stuck'], h['stuck_ms']))
        elif h['stuck'] or h['stuck_ms']:
            prob.append('stuck %#x stuck_ms %d with no word held 60 s' % (h['stuck'], h['stuck_ms']))
        kinds = [r['type'] for r in d['records']]
        for k, name in ((1, 'sessions'), (3, 'batches'), (4, 'snaps'), (2, 'events')):
            if h[name] != kinds.count(k):
                prob.append('%s %d, records %d' % (name, h[name], kinds.count(k)))
        sess, orphans = sessions_of(d['records'])
        if orphans:
            prob.append('records before the first session')
        tot = dict(polls=0, accepted=0, busy=0, unstable=0, batches=0, overruns=0, invalid=0, snaps=0)
        for i, s in enumerate(sess):
            r, items = s['rec'], s['items']
            if r['index'] != i:
                prob.append('session index %d at %d' % (r['index'], i))
            for k in tot:
                tot[k] += r[k]
            if r['polls'] != r['accepted'] + r['busy'] + r['unstable']:
                prob.append('session %d polls do not add up' % i)
            if r['batches'] != sum(x['type'] == 3 for x in items) or r['snaps'] != sum(x['type'] == 4 for x in items):
                prob.append('session %d batch/snap counts' % i)
            if r['invalid'] != sum(x['type'] == 3 and any(v == -32768 for a in x['s'] for v in a) for x in items):
                prob.append('session %d invalid count' % i)
            if r['end_reason'] not in (1, 2, 3, 4):
                prob.append('session %d end reason %d' % (i, r['end_reason']))
                continue
            if not (items and items[0]['type'] == 2 and items[0]['kind'] == E_START and items[1]['type'] == 4 and
                    items[-1]['type'] == 2 and items[-1]['kind'] == E_END and items[-2]['type'] == 4):
                prob.append('session %d is not START, SNAP .. SNAP, END' % i)
            if r['start_us_lo'] | r['start_us_hi'] << 32 != US0 + 1000 * r['start_ms'] or \
                    r['end_us_lo'] | r['end_us_hi'] << 32 != US0 + 1000 * r['end_ms']:
                prob.append('session %d microsecond times' % i)
            if not r['start_state'] & S_SESSION or not r['end_state'] & S_SESSION:
                prob.append('session %d state words lack the session bit' % i)
        for k, v in tot.items():
            if h[k] != v:
                prob.append('header %s %d, sessions %d' % (k, h[k], v))
        bad_snaps = [r['offset'] for r in d['records'] if r['type'] == 4 and
                     (r['raw'] != struct.pack('<I', r['c']) + RAW_PATTERN[4:] or bool(r['j'] & 0x80) != (r['p'] != r['c'] or r['w'] != 0)
                      or r['us'] != (US0 + 1000 * r['ms']) & 0xffffffff)]
        bad_events = [r['offset'] for r in d['records'] if r['type'] == 2 and r['us'] != (US0 + 1000 * r['ms']) & 0xffffffff]
        if bad_snaps and not getattr(f, 'snap_mutation', False):
            prob.append('SNAP raw or counters differ from Nikon RAM at copy time: offsets %s' % bad_snaps[:5])
        if bad_events:
            prob.append('event microsecond times %s' % bad_events[:5])
        self.check(label + ': saved file parses; records end exactly at data_used; header totals; format 2: stuck, '
                   'stuck_ms, reserved from 0xF4 zero (17)', not prob, prob[:6])
        return d

    @staticmethod
    def accepted_cs(f, r):
        """C seen by each accepted poll of session r, in order (the last poll has no delay after it)."""
        log = f.poll_log
        i0 = next((i for i, e in enumerate(log) if e[3] == 'tick' and e[0] == r['start_ms']), None)
        if i0 is None:
            return None
        cs, base, prev, i = [], log[i0][2], log[i0][2], i0 + 1
        while i < len(log) and log[i][3] == 'poll' and log[i][0] <= r['end_ms']:
            k = log[i][2]
            if k['accepted'] == prev['accepted'] + 1:
                cs.append(log[i][1])
            prev = k; i += 1
        if r['accepted'] - (prev['accepted'] - base['accepted']) == 1:
            cs.append(r['c_end'])
        return cs

    def batches(self, f, d, label, revised=None, contradict=None, complete=True):
        """5, 7, 8: every batch equals Nikon's history; order; dedupe; slot J; flags."""
        model = f.model; revised = revised or {}; contradict = contradict or set()
        sess, _ = sessions_of(d['records'])
        logs = f.poll_log
        prob = []; seen = set(); stored_before = set()
        for si, s in enumerate(sess):
            r = s['rec']
            acc_cs = self.accepted_cs(f, r)
            if acc_cs is None:
                prob.append('session %d: no tick snapshot at its start' % si); acc_cs = []
            first_c = acc_cs[0] if acc_cs else None
            over_cs = set()
            for a, b in zip(acc_cs, acc_cs[1:]):
                if (b - a) & 0xffffffff > 7:
                    over_cs.add(b & 0xffff)
            expect = set()
            for c in acc_cs:
                expect |= model.n_window(c)
            expect -= stored_before
            groups, cur = [], []
            for x in s['items']:
                if x['type'] == 3 and cur and cur[-1]['c'] == x['c']:
                    cur.append(x)
                elif x['type'] == 3:
                    if cur:
                        groups.append(cur)
                    cur = [x]
                else:
                    if cur:
                        groups.append(cur)
                    cur = []
            if cur:
                groups.append(cur)
            got = set()
            for g in groups:
                ns = []
                for b in g:
                    n = model.by_ts.get(b['ts'])
                    if n is None or model.req[n]['slot'] != b['slot']:
                        prob.append('session %d: batch slot %d ts %08x is no completed request' % (si, b['slot'], b['ts'])); continue
                    req = model.req[n]
                    cc = next((x for x in range(n + 1, n + 8) if (C0 + x) & 0xffff == b['c']), None)
                    if cc is None:
                        prob.append('session %d: batch n=%d copied at c=%d, not while visible' % (si, n, b['c'])); continue
                    if b['slot'] == (S0 + cc) & 7:
                        prob.append('session %d: slot J stored (n=%d)' % (si, n))
                    want_count = revised.get(n, req['count'])
                    if b['count'] != want_count or b['s'] != req['s']:
                        prob.append('session %d: batch n=%d contents differ' % (si, n))
                    key = (b['slot'], b['ts'])
                    if key in seen:
                        prob.append('session %d: (slot %d, ts %08x) stored twice' % (si, b['slot'], b['ts']))
                    seen.add(key); got.add(n); ns.append(n)
                    want = 0
                    if first_c is not None and b['c'] == first_c & 0xffff:
                        want |= B_FIRST
                    if any(v == -32768 for a in req['s'] for v in a):
                        want |= B_INVALID
                    if b['c'] in over_cs:
                        want |= B_OVERRUN
                    if n in revised:
                        want |= B_REVISED
                    if n in contradict:
                        want |= B_CONTRADICT
                    if b['flags'] != want:
                        prob.append('session %d: batch n=%d flags %d, expected %d' % (si, n, b['flags'], want))
                if ns != sorted(ns) or len(set(ns)) != len(ns):
                    prob.append('session %d: poll batches not oldest to newest: %s' % (si, ns))
                cc = next((x for x in range(ns[-1] + 1, ns[-1] + 8) if (C0 + x) & 0xffff == g[0]['c']), None) if ns else None
                if cc is not None:
                    jj = (S0 + cc) & 7
                    order = [(model.req[n]['slot'] - jj) & 7 for n in ns]
                    if order != sorted(order) or 0 in order:
                        prob.append('session %d: slots not (J+1)..(J+7) order' % si)
            missing = expect - got
            if r['end_reason'] == END_FULL and acc_cs and missing and not got - expect and \
                    min(missing) > max(got, default=-1) and missing <= model.n_window(acc_cs[-1]):
                expect = got                              # the buffer filled during the last poll: its newest are lost
            if complete and got != expect:
                prob.append('session %d: stored %d batches, expected %d (missing %s, extra %s)' % (
                    si, len(got), len(expect), sorted(expect - got)[:6], sorted(got - expect)[:6]))
            stored_before |= got
        self.check(label + ': every batch equals the synthetic history (ts low, c low 16, slot, count, samples) (8)',
                   not [x for x in prob if 'contents' in x or 'no completed' in x], [x for x in prob if 'contents' in x or 'no completed' in x][:6])
        self.check(label + ': slot J never stored; (J+1)..(J+7) oldest to newest; each (slot, ts) once; complete (5)',
                   not [x for x in prob if 'slot J' in x or 'order' in x or 'twice' in x or 'stored ' in x or 'visible' in x],
                   [x for x in prob if 'slot J' in x or 'order' in x or 'twice' in x or 'stored ' in x or 'visible' in x][:6])
        self.check(label + ': batch flags FIRST/INVALID/OVERRUN/REVISED/CONTRADICT exactly as expected (7)',
                   not [x for x in prob if 'flags' in x], [x for x in prob if 'flags' in x][:6])
        return seen

    # ---- safety over every unit (1, 2)
    def safety(self, f):
        vmo_calls = {a for (a, src) in f.trans if src.startswith('z7_vmo_')}
        base_calls = {a for (a, src) in f.trans if not src.startswith('z7_vmo_')}
        return dict(
            calls=(vmo_calls <= set(VMO_ALLOW), sorted(hex(a) for a in vmo_calls - set(VMO_ALLOW))),
            base=(self.base_set is None or base_calls <= self.base_set,
                  sorted(hex(a) for a in base_calls - (self.base_set or set()))),
            senders=(not f.forbidden, f.forbidden[:5]),
            writes=(not f.bad_writes and not f.vmo_ram_writes, f.bad_writes[:5]),
            own=(not f.foreign_writes, f.foreign_writes[:5]) if f.own_writes else None,
            reads=(not f.undocumented, sorted(f.undocumented)[:5]),
            used=(f.max_used <= DATA and f.counters()['data_used'] <= DATA, f.max_used),
            stuck=None if getattr(f, 'expect_stuck', False) or f.bare else
            ((lambda h: (not h['stuck'] and not h['stuck_ms'], (h['stuck'], h['stuck_ms'])))(f.hdr())))

    # ================================================================ scenarios
    def static(self):
        ctx = self.ctx; m = ctx.m; img = ctx.image
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        s = m['symbols']['z7_tl_combined_worker'] & ~1
        ins = [i for i in md.disasm(img[s:s + 32], s)]
        tgt = [(i.mnemonic, int(i.op_str.lstrip('#'), 16)) for i in ins if i.mnemonic in ('bl', 'b.w', 'b')]
        want = [('bl', m['symbols']['z7_tl_worker'] & ~1), ('bl', m['symbols']['persistence_worker'] & ~1),
                ('b.w', m['symbols']['z7_vmo_worker'] & ~1)]
        self.check('static: z7_tl_combined_worker calls z7_tl_worker, persistence_worker, then z7_vmo_worker last',
                   tgt[:3] == want, tgt)
        # firmware tables: binary, source and stock image agree
        ro = m['symbols']['z7_vmo_native_ok.range']; lo = m['symbols']['z7_vmo_native_ok.literal']
        rel = set(m['relocations'])
        self.check('static: firmware tables are not relocated', not any(ro <= x < ro + 19 * 12 or lo <= x < lo + 64 for x in rel))
        ranges = [struct.unpack_from('<3I', img, ro + 12 * i) for i in range(19)]
        lits = [struct.unpack_from('<2I', img, lo + 8 * i) for i in range(8)]
        self.ranges, self.lits = ranges, lits
        text = SOURCE.read_text()
        body = text[text.index('static uint32_t z7_vmo_native_ok'):text.index('static void z7_vmo_sleep')]
        src_r = [tuple(int(x, 0) for x in t) for t in re.findall(r'\{(0x[0-9a-f]+)u,\s*(\d+)u,\s*(0x[0-9a-f]+)u\}', body)]
        names = dict(VMO_P=P, VMO_RAW=RAW, VMO_J=J, VMO_TS=TS, VMO_REC=REC, VMO_PHASE=PHASE)
        src_l = [(int(a, 16), names[n] - (4 if minus else 0)) for a, n, minus in
                 re.findall(r'\{(0x[0-9a-f]+)u,\s*(VMO_[A-Z]+)(-4u)?\}', body)]
        self.check('static: binary range table (19) and literal table (8) equal the source', ranges == src_r and
                   lits == src_l and len(ranges) == 19 and len(lits) == 8, (len(src_r), len(src_l)))
        bad = [(hex(a), n, hex(hv), hex(fnv(ctx.raw, a, n))) for a, n, hv in ranges if fnv(ctx.raw, a, n) != hv]
        self.check('static: every range hash recomputed from stock-main.bin equals the table (3)', not bad, bad)
        badl = [(hex(a), hex(v)) for a, v in lits if struct.unpack_from('<I', ctx.raw, a - ROM)[0] != v]
        self.check('static: every literal equals the stock word (3)', not badl, badl)
        self.check('static: ranges cover %d words, the literals lie inside ranges' % sum(n for _, n, _ in ranges),
                   all(any(a <= x < a + 4 * n for a, n, _ in ranges) for x, _ in lits))

    def neutrality(self):
        """The memory hooks only observe: the same sessions (a half press with an invalid sample and a history jump, a
        phase recording, a capture-pending word stuck in movie mode) and saves give the same bytes with each hook
        layout this audit uses and with no memory hooks at all."""
        out = {}
        for tag, kw in (('no memory hooks', dict(bare=True)), ('default hooks', {}), ('module-memory write tracking',
                        dict(own_writes=True)), ('full read watch', dict(watch_reads=True))):
            f = self.unit('neutrality-' + tag, safety=tag != 'no memory hooks', **kw)
            f.expect_stuck = True
            try:
                f.tick(10); T = f.clock; m = f.model
                m.bad[m.done + 30] = (2, 1)
                f.half(1); f.at(T + 2345, lambda g=f: g.half(0)); f.at(T + 1500, lambda mm=m: mm.jump(10))
                f.at(T + 6000, lambda g=f: g.recording(1, True)); f.at(T + 9000, lambda g=f: g.recording(0, True))
                f.at(T + 12000, lambda g=f: g.wbyte(MOVIE, 1)); f.at(T + 12500, lambda g=f: g.write(SLOT, 1))
                f.at(T + 80000, lambda g=f: (g.write(SLOT, 0), g.wbyte(MOVIE, 0)))
                f.until(T + 100000)
                h = f.hdr()
                out[tag] = (hashlib.sha256(f.memory_file()).hexdigest(), [(e['kind'], e['clock']) for e in f.file_log],
                            hashlib.sha256(f.files.get(vmo_name(0), b'')).hexdigest(), h['sessions'], len(f.saves),
                            h['stuck'], h['invalid'], h['overruns'])
            except Exception as e:
                out[tag] = ('stopped: %s at clock %d' % (e, f.clock),) + ('',) * 7
        ref = out['no memory hooks']
        self.check('hook neutrality: module memory, file calls and saved file are identical with each hook layout and '
                   'with no memory hooks (%d sessions, %d saves, stuck %r, invalid %r, overruns %r)' % ref[3:],
                   ref[3:] == (3, ref[4], S_SLOT, 1, 1) and ref[4] >= 3 and all(v == ref for v in out.values()),
                   {k: (v[0][:40], v[2][:12]) + v[3:] for k, v in out.items()})

    def baseline(self):
        """The base steps alone (no z7_vmo_worker): every Nikon entry they reach becomes their allow-list."""
        f = self.unit('baseline', safety=False)
        f.limit = 400000
        events = [(10000, lambda: f.half(1)), (12000, lambda: f.half(0)), (20000, lambda: f.write(FULL, 1)),
                  (21000, lambda: f.write(FULL, 0)), (30000, lambda: f.wbyte(CAPTURE, 1)), (31000, lambda: f.wbyte(CAPTURE, 0)),
                  (40000, lambda: f.write(SLOT, 1)), (41000, lambda: f.write(SLOT, 0)), (50000, lambda: f.recording(1)),
                  (60000, lambda: f.recording(0))]
        t = 70000
        for when, fn in events:
            f.at(when, fn)
        while f.clock < t + 60000:
            f.run_timeline(); f.model.advance(f.clock)
            f.invoke('z7_tl_worker', context='worker'); f.invoke('persistence_worker', context='worker')
            f.clock += 1000
        self.base_set = {a for (a, src) in f.trans}
        self.check('baseline: base worker steps alone reach no BodyVr or command-queue code', not f.forbidden and
                   not (self.base_set & SENDERS) and not any(inside(a, NO_EXEC) for a in self.base_set),
                   sorted(hex(a) for a in self.base_set))
        self.notes.append('base steps reach: ' + ', '.join(sorted(hex(a) for a in self.base_set)))
        self.say('      base steps reach: ' + ', '.join(sorted(hex(a) for a in self.base_set)))

    def boot_name(self):
        f = self.unit('boot', own_writes=True)
        f.tick(1)
        h = f.hdr()
        self.check('boot: first tick: NATIVE only, boot time and microseconds, address table, no file call',
                   h['flags'] == F_NATIVE and h['boot_ms'] == 100 and h['boot_us_lo'] | h['boot_us_hi'] << 32 == US0 + 100000
                   and h['addresses'] == ADDRESSES and not f.vmo_files(), h)
        f.tick(4)
        self.check('boot: no file call before 5 s (14)', not f.vmo_files() and f.clock == 5100)
        f.tick(1)
        calls = f.vmo_files()
        self.check('boot: at 5 s the name is A:\\Z7VRMOT.DAT (open finds nothing) and the first save follows (14)',
                   [(e['kind'], e.get('path')) for e in calls] == [('open', vmo_name(0)), ('clean', None), ('create', vmo_name(0)),
                                                                     ('write', vmo_name(0)), ('close', vmo_name(0))], calls)
        self.check('boot: first file call 5000 ms after the first worker tick (14)', calls and calls[0]['clock'] - f.first_tick == 5000)
        d = self.layout(f, f.files[vmo_name(0)], 'boot first save')
        h = d['header'] if d else {}
        self.check('boot: first save is header only (data_used 0, no records), NAMED, file_index 0, marker_ms (15)',
                   d and h['data_used'] == 0 and h['records'] == 0 and h['flags'] == F_NATIVE | F_NAMED and
                   h['file_index'] == 0 and h['marker_ms'] == 5100 and h['saves'] == 0, h)
        f.tick(60)
        self.check('boot: no further saves without new data for 60 s', len(f.saves) == 1)
        f.tick(65)
        self.check('boot: heartbeat-only save after 120 s', len(f.saves) == 2 and f.saves[1]['clock'] - f.saves[0]['clock'] >= 120000,
                   [s['clock'] for s in f.saves])

    def names(self):
        f = self.unit('names', files={vmo_name(0): b'old0', vmo_name(1): b'old1'}, own_writes=True)
        f.tick(7)
        opens = [e['path'] for e in f.vmo_files({'open'})]
        self.check('names: Z7VRMOT.DAT and Z7VRMOT1.DAT exist -> Z7VRMOT2.DAT (14)', opens == [vmo_name(0), vmo_name(1), vmo_name(2)]
                   and f.hdr()['file_index'] == 2 and vmo_name(2) in f.files and parse(f.files[vmo_name(2)])['header']['file_index'] == 2, opens)
        self.check('names: existing files untouched, probes closed', f.files[vmo_name(0)] == b'old0' and
                   f.files[vmo_name(1)] == b'old1' and not f.fds)
        f = self.unit('all-names', files={vmo_name(k): b'x%d' % k for k in range(10)})
        f.press_at(20000, 2000); f.at(40000, lambda: f.recording(1)); f.at(45000, lambda: f.recording(0))
        f.tick(200)
        h = f.hdr()
        self.check('names: all ten exist -> ten probes in order, no create or write ever, NO_NAME (14)',
                   [e['path'] for e in f.vmo_files({'open'})] == [vmo_name(k) for k in range(10)] and
                   not f.vmo_files({'create', 'write', 'clean'}) and h['flags'] & F_NO_NAME and not f.fds and
                   all(f.files[vmo_name(k)] == b'x%d' % k for k in range(10)) and len(f.vmo_files({'open'})) == 10, h['flags'])
        self.check('names: module off after NO_NAME (no session, no history read after naming)', h['sessions'] == 0)

    def early(self):
        f = self.unit('early')
        f.press_at(1600, 6000)                # down at the 2100 tick, held across the 5 s mark
        f.tick(5)
        h = f.hdr()
        self.check('early: no session in the first 5 s; the active ticks (2100, 3100, 4100) counted in early_ticks (v2/v3)',
                   h['sessions'] == 0 and h['early_ticks'] == 3 and not f.vmo_files(), (h['sessions'], h['early_ticks']))
        f.tick(1)
        d = parse(f.memory_file())
        s = sessions_of(d['records'])[0]
        self.check('early: a press still held at 5 s starts a session at the 5100 tick', len(s) == 1 and
                   s[0]['rec']['start_ms'] == 5100 and s[0]['rec']['end_reason'] == END_IDLE, [x['rec'] for x in s])
        f.tick(15)
        first = f.saves[0] if f.saves else None
        self.check('early: the first save waits for the session end and quiet streams, and holds the session (v2)',
                   first and first['clock'] > s[0]['rec']['end_ms'] and first['data'] and
                   header_of(first['data'])['data_used'] > 0, first and first['clock'])
        d = self.layout(f, f.files[vmo_name(0)], 'early')
        if d:
            self.batches(f, d, 'early')
        g = self.unit('early-release')
        g.press_at(1600, 2000); g.tick(10)
        self.check('early: a press released before 5 s never starts a session', g.hdr()['sessions'] == 0 and
                   g.hdr()['early_ticks'] == 2, g.hdr()['early_ticks'])

    def rec_before_name(self):
        for phase in (False, True):
            tag = 'phase byte' if phase else 'REC word'
            f = self.unit('rec-before-name-' + tag)
            f.at(1600, lambda: f.recording(1, phase)); f.at(9600, lambda: f.recording(0, phase), 'off')
            f.tick(20)
            off = f.applied['off']
            calls = f.vmo_files()
            if not phase:                          # v5: the REC word blocks nothing and starts nothing
                h = f.hdr()
                self.check('recording before naming (REC word, v5): the word blocks nothing: named at the 5 s tick while it '
                           'is set, the first save follows; no session, no early tick',
                           [(e['kind'], e['clock']) for e in calls[:5]] == [('open', 5100), ('clean', 5100), ('create', 5100),
                                                                            ('write', 5100), ('close', 5100)] and
                           h['sessions'] == 0 and h['early_ticks'] == 0, ([(e['kind'], e['clock']) for e in calls[:5]],
                                                                          h['sessions'], h['early_ticks']))
                continue
            self.check('recording before naming (%s): no open/create/write until 3 s after recording ends (v2)' % tag,
                       calls and min(e['clock'] for e in calls) >= off + 3000,
                       (off, [(e['kind'], e['clock']) for e in calls[:3]]))
            r = parse(f.memory_file())['records'][0]
            self.check('recording before naming (%s): session from the 5 s tick, ends 0.5 s after the recording' % tag,
                       f.hdr()['sessions'] == 1 and r['start_ms'] == 5100 and 490 <= r['end_ms'] - off <= 520, r)

    def half_session(self):
        f = self.unit('half', own_writes=True)
        f.tick(10)
        T = f.clock
        f.half(1)                                  # pressed between the 9100 and 10100 ticks
        f.at(T + 2345, lambda: f.half(0), 'up')
        f.tick(1)
        h = f.hdr()
        d = parse(f.memory_file())
        r = d['records'][0]
        up = f.applied['up']
        self.check('half press: session starts on the next worker tick (9)', h['sessions'] == 1 and r['start_ms'] == T and
                   r['start_state'] & 0xff == S_HALF | S_SESSION, r)
        self.check('half press: ends 0.5 s after release, END_IDLE (9)', r['end_reason'] == END_IDLE and
                   490 <= r['end_ms'] - up <= 520, (r['end_reason'], r['end_ms'] - up))
        self.check('half press: polls every 10 ms (9)', r['max_poll_gap_ms'] == 10 and
                   abs(r['polls'] - ((r['end_ms'] - r['start_ms']) // 10 + 1)) <= 1, (r['polls'], r['max_poll_gap_ms']))
        y = f.yields()
        tl = [t for n, t in y if n == 'z7_tl_worker']; pw = [t for n, t in y if n == 'persistence_worker']
        self.check('half press: z7_tl_worker and persistence_worker each once per second during the session (9)',
                   tl == pw == [T + 1000, T + 2000] and h['yields'] == 2, y)
        self.check('half press: START, one STATE event at the release, END', [x['kind'] for x in d['records'] if x['type'] == 2] ==
                   [E_START, E_STATE, E_END])
        f.tick(12)
        self.check('half press: data save 15 s after the first save, once the streams are quiet', len(f.saves) == 2 and
                   f.saves[1]['clock'] - f.saves[0]['clock'] >= 15000, [s['clock'] for s in f.saves])
        b = f.files[vmo_name(0)]
        d = self.layout(f, b, 'half press saved')
        if d:
            self.batches(f, d, 'half press')
            bad = [t for t in d['ticks'] if not any(
                t['ms'] == x['clock'] and t['p'] == x['p'] and t['c'] == x['c'] and t['ts'] == x['ts'] and
                (t['x'], t['y'], t['z']) == (x['x'], x['y'], x['z']) and t['lens'] == x['lens'] and t['focal'] == x['focal']
                and t['vr'] == x['vr'] and t['j'] == x['j'] and t['us'] == (US0 + 1000 * t['ms']) & 0xffffffff for x in f.tick_log)]
            self.check('half press: heartbeats equal Nikon RAM at each tick (newest slot J-1)', d['ticks'] and not bad, bad[:3])

    def slow_yield(self):
        f = self.unit('slow-yield')
        f.slow_yield = 1500
        f.tick(10)
        T = f.clock
        f.half(1); f.at(T + 8000, lambda: f.half(0))
        f.tick(1)
        ent = [t for n, t, via in f.base_calls if n == 'z7_tl_worker' and via.startswith('z7_vmo_')]
        pw = [t for n, t, via in f.base_calls if n == 'persistence_worker' and via.startswith('z7_vmo_')]
        ret = f.yield_returns
        gaps = [b - a for a, b in zip(ret, ent[1:])]
        self.check('slow yield (steps take 1.5 s): next yield 1000 ms after the previous one returned, never back to back (v3)',
                   len(ent) >= 3 and len(ret) >= len(ent) - 1 and all(1000 <= g <= 1010 for g in gaps) and
                   all(b - a >= 2500 for a, b in zip(ent, ent[1:])), (ent, ret))
        self.check('slow yield: both steps run in each yield; header yields', len(pw) == len(ent) and f.hdr()['yields'] == len(ent),
                   (len(pw), len(ent), f.hdr()['yields']))

    def still_cap(self):
        f = self.unit('cap')
        f.tick(10)
        T = f.clock
        f.half(1); f.at(T + 40000, lambda: f.half(0), 'up')
        f.tick(1)
        r = parse(f.memory_file())['records'][0]
        self.check('40 s half press: session ends at 30 s with END_CAP (10)', r['end_reason'] == END_CAP and
                   30000 <= r['end_ms'] - r['start_ms'] <= 30010, (r['end_reason'], r['end_ms'] - r['start_ms']))
        self.check('40 s half press: snapshots every 5 s (7), 29 yields', r['snaps'] == 7 and f.hdr()['yields'] == 29,
                   (r['snaps'], f.hdr()['yields']))
        f.until(T + 39500)
        self.check('40 s half press: no new session while it stays held; END_CAP keeps the latch (10, latch b)', f.hdr()['sessions'] == 1 and 'up' not in f.applied)
        f.until(T + 43000)
        self.check('40 s half press: none after the release either (latch b)', f.hdr()['sessions'] == 1 and 'up' in f.applied)
        f.half(1); f.tick(1)
        self.check('40 s half press: a new press starts the next session (10, latch b)', f.hdr()['sessions'] == 2)
        f.half(0); f.tick(25)
        d = self.layout(f, f.files[vmo_name(0)], 'cap saved')
        if d:
            self.batches(f, d, 'cap')

    def recordings(self):
        """v5: recording is the phase byte. The REC word is logged (state bit 5) but starts no session, holds none and
        blocks no save; rec_ms, the 30 s cap and the 3 s save cooldown follow the phase byte only."""
        for label, length in (('PHASE byte 35 s', 35000), ('PHASE byte 8 s', 8000)):
            f = self.unit('rec-' + label)
            f.tick(10)
            T = f.clock
            f.recording(1, True); f.at(T + length, lambda: f.recording(0, True), 'off')
            f.tick(1)
            r = parse(f.memory_file())['records'][0]
            off = f.applied['off']
            if length > 30000:
                self.check('recording (%s): the session runs past 30 s (11)' % label, r['end_ms'] - r['start_ms'] > 30000,
                           r['end_ms'] - r['start_ms'])
            self.check('recording (%s): ends 0.5 s after recording stops, END_IDLE (11)' % label,
                       r['start_ms'] == T and r['end_reason'] == END_IDLE and 490 <= r['end_ms'] - off <= 520,
                       'end_reason %d, ended %d ms after recording stopped (session %d ms)' % (
                           r['end_reason'], r['end_ms'] - off, r['end_ms'] - r['start_ms']))
            f.tick(25)
            sv = [s for s in f.saves if s['clock'] > r['start_ms']]
            self.check('recording (%s): next save >= 3 s after recording (16)' % label, sv and sv[0]['clock'] - off >= 3000,
                       [s['clock'] - off for s in sv])
            d = self.layout(f, f.files[vmo_name(0)], 'recording %s saved' % label)
            if d:
                self.batches(f, d, 'recording %s' % label)
        # stills are capped 30 s from the end of a recording
        f = self.unit('rec-cap-from-end')
        f.tick(10)
        T = f.clock
        f.recording(1, True); f.half(1)
        f.at(T + 20000, lambda: f.recording(0, True), 'off'); f.at(T + 70000, lambda: f.half(0), 'up')
        f.tick(1)
        r = parse(f.memory_file())['records'][0]
        off = f.applied['off']
        self.check('recording (PHASE byte 20 s, half press held 70 s): END_CAP 30 s after the recording ends, not after the '
                   'start (11)', f.hdr()['sessions'] == 1 and r['start_ms'] == T and r['end_reason'] == END_CAP and
                   29990 <= r['end_ms'] - off <= 30010, (r['end_reason'], r['end_ms'] - off, r['end_ms'] - r['start_ms']))
        f.until(T + 72000)
        # the REC word: logged only. Twin runs with and without it must save at the same times.
        runs = {}
        for tag in ('REC word 40 s', 'twin without REC'):
            f = self.unit('rec-' + tag)
            f.tick(8)                                       # 8100
            if tag.startswith('REC'):
                f.at(8600, lambda g=f: g.recording(1), 'on'); f.at(48600, lambda g=f: g.recording(0), 'off')
            f.at(9600, lambda g=f: g.half(1), 'down'); f.at(11100, lambda g=f: g.half(0), 'up')
            f.tick(50)
            runs[tag] = f
        f, g = runs['REC word 40 s'], runs['twin without REC']
        on, off, up = f.applied['on'], f.applied['off'], f.applied['up']
        d = parse(f.memory_file())
        sess = [x for x in d['records'] if x['type'] == 1]
        gs = [x for x in parse(g.memory_file())['records'] if x['type'] == 1]
        r = sess[0] if sess else {}
        self.check('recording (REC word, v5): the word alone starts no session (the 9100 tick); with a half press the session '
                   'starts at the 10100 tick and ends 0.5 s after the release, END_IDLE: the word holds nothing',
                   len(sess) == 1 and r['start_ms'] == 10100 and r['end_reason'] == END_IDLE and 490 <= r['end_ms'] - up <= 520
                   and r['start_state'] & S_REC and len(gs) == 1 and (gs[0]['start_ms'], gs[0]['end_ms']) == (r['start_ms'], r['end_ms']),
                   (len(sess), r and (r['start_ms'], r['end_ms'] - up, r['end_reason'], r['start_state'])))
        bad = [(t['ms'], t['state']) for t in d['ticks'] if bool(t['state'] & S_REC) != (on <= t['ms'] < off)]
        n5 = sum(1 for t in d['ticks'] if t['state'] & S_REC)
        self.check('recording (REC word, v5): heartbeats show state bit 5 exactly while the word is set', not bad and n5 >= 35,
                   (n5, bad[:5]))
        fs = [x['clock'] for x in f.saves]; gsv = [x['clock'] for x in g.saves]
        during = [x for x in f.saves if on <= x['clock'] < off and x['ram']['rec'] and x['data']]
        self.check('recording (REC word, v5): a due save is not blocked by the word: saves at the same times as the twin '
                   'without it, and a data save while it is set', fs == gsv and during and
                   header_of(during[0]['data'])['data_used'] > 0, (fs, gsv))
        d = self.layout(f, f.files[vmo_name(0)], 'recording REC word saved')
        if d:
            self.batches(f, d, 'recording REC word')

    def latch(self):
        """v5: a session that ends idle clears the latch, so a press within about 1 s of its end starts the next one
        (camera run 1: such a press was missed whole). END_CAP keeps the latch (see the 30 s cap scenario)."""
        f = self.unit('latch')
        f.tick(10)
        T = f.clock
        f.half(1)
        f.at(T + 3000, lambda: f.half(0), 'up1'); f.at(T + 3600, lambda: f.half(1), 'down2')
        f.at(T + 8600, lambda: f.half(0), 'up2')
        f.until(T + 12000)
        sess = [x for x in parse(f.memory_file())['records'] if x['type'] == 1]
        ok = len(sess) == 2 and all(x['end_reason'] == END_IDLE for x in sess)
        self.check('latch (a): half press 3 s, released 0.6 s, pressed 5 s -> two sessions, both END_IDLE',
                   ok, [(x['start_ms'], x['end_ms'], x['end_reason']) for x in sess])
        if ok:
            s1, s2 = sess
            self.check('latch (a): the first ends 0.5 s after its release; the second starts at the next worker tick and '
                       'ends 0.5 s after its release', s1['start_ms'] == T and 490 <= s1['end_ms'] - f.applied['up1'] <= 520
                       and s2['start_ms'] == s1['end_ms'] + 1000 and s2['start_ms'] >= f.applied['down2'] and
                       490 <= s2['end_ms'] - f.applied['up2'] <= 520, (s1['end_ms'] - f.applied['up1'],
                                                                       s2['start_ms'] - s1['end_ms'], s2['end_ms'] - f.applied['up2']))
        f.tick(20)
        d = self.layout(f, f.files[vmo_name(0)], 'latch saved')
        if d:
            self.batches(f, d, 'latch')

    def stuck(self):
        """v5: the capture byte and the capture-pending word always count in photo mode. In movie mode (movie byte set),
        set and with both raw values unchanged for 60 s, they are taken as stuck (header stuck, stuck_ms) and count no
        more until a raw value changes or movie mode ends. No press unless stated. (a) SLOT word, (b) CAPTURE byte."""
        for case, name, bit, key, setter in (('a', 'SLOT word', S_SLOT, 'slot', lambda g, v: g.write(SLOT, v)),
                                             ('b', 'CAPTURE byte', S_CAPTURE, 'capture', lambda g, v: g.wbyte(CAPTURE, v))):
            f = self.unit('stuck-' + name)
            f.expect_stuck = True
            f.tick(20)                                      # named, first save done
            f.wbyte(MOVIE, 1)                               # movie mode throughout
            S = f.clock + 400
            f.at(S, lambda g=f, w=setter: w(g, 1), 'set')
            f.at(S + 80000, lambda g=f: g.half(1), 'down'); f.at(S + 83000, lambda g=f: g.half(0), 'up')
            f.at(S + 150000, lambda g=f, w=setter: w(g, 0), 'clear')
            f.at(S + 165000, lambda g=f, w=setter: w(g, 1), 'set2')
            f.at(S + 215000, lambda g=f, w=setter: w(g, 0), 'clear2')
            f.until(S + 59000)
            h0 = f.hdr()
            f.until(S + 79000)
            h1 = f.hdr()
            f.until(S + 240000)
            h2 = f.hdr()
            ap = f.applied
            d = parse(f.memory_file())
            sess = [x for x in d['records'] if x['type'] == 1]
            ticks = [x['clock'] for x in f.tick_log]
            t1 = min(t for t in ticks if t >= ap['set'])       # timeline events between ticks apply at the next tick
            want = min(t for t in ticks if t >= t1 + 60000)
            tag = 'stuck (%s, movie mode, %s held at one raw value)' % (case, name)
            s1 = sess[0] if sess else None
            self.check(tag + ': set with no press it is ACTIVE: a session from the next tick, END_CAP at 30 s; none more '
                       'while it stays set; stuck and stuck_ms 0 before 60 s',
                       s1 and s1['start_ms'] == t1 and s1['start_state'] & bit and s1['end_reason'] == END_CAP and
                       30000 <= s1['end_ms'] - s1['start_ms'] <= 30010 and h0['sessions'] == 1 and
                       (h0['stuck'], h0['stuck_ms']) == (0, 0), (s1 and (s1['start_ms'] - t1, s1['end_reason'],
                                                                        s1['end_ms'] - s1['start_ms']), h0['sessions'], h0['stuck']))
            self.check(tag + ': 60 s after it was set the header has stuck = its bit and stuck_ms = the first tick 60 s after '
                       'the first tick that saw it', h1['stuck'] == bit and h1['stuck_ms'] == want and
                       60000 <= want - ap['set'] <= 61100, (h1['stuck'], h1['stuck_ms'], want, want - ap['set']))
            pre = [x['clock'] for x in f.saves if ap['set'] < x['clock'] < want]
            post = [x for x in f.saves if want <= x['clock'] < ap['down']]
            self.check(tag + ': the session data save waits while the word counts, then comes once it is stuck, with the '
                       'word still set', not pre and post and post[0]['clock'] - want <= 3000 and post[0]['ram'][key] and
                       post[0]['data'] and header_of(post[0]['data'])['sessions'] == 1,
                       (pre, [x['clock'] - want for x in post][:3]))
            hb = [(t['ms'], t['state']) for t in d['ticks'] if t1 <= t['ms'] < ap['clear']]
            badhb = [(m, st) for m, st in hb if bool(st & bit) != (m < want)]
            self.check(tag + ': heartbeats show the bit until it is stuck, then not while it stays set', hb and not badhb,
                       badhb[:4])
            s2 = sess[1] if len(sess) > 1 else None
            t_down = min(t for t in ticks if t >= ap['down'])
            self.check(tag + ': a half press while it is still set (stuck) starts a new session, without the stuck bit; '
                       'END_IDLE 0.5 s after the release', s2 and s2['start_ms'] == t_down and s2['start_state'] & S_HALF and
                       not s2['start_state'] & bit and s2['end_reason'] == END_IDLE and 490 <= s2['end_ms'] - ap['up'] <= 520,
                       s2 and (s2['start_ms'] - t_down, hex(s2['start_state']), s2['end_reason'], s2['end_ms'] - ap['up']))
            s3 = sess[2] if len(sess) > 2 else None
            t_set2 = min(t for t in ticks if t >= ap['set2'])
            blocked = [x['clock'] for x in f.saves if ap['set2'] < x['clock'] < ap['clear2']]
            after = [x for x in f.saves if ap['clear2'] <= x['clock'] <= ap['clear2'] + 5000]
            self.check(tag + ': cleared and set again it counts again: a new session from the next tick (END_CAP 30 s), no '
                       'save while it is set, a save once it clears; stuck and stuck_ms unchanged',
                       s3 and s3['start_ms'] == t_set2 and s3['start_state'] & bit and s3['end_reason'] == END_CAP and
                       30000 <= s3['end_ms'] - s3['start_ms'] <= 30010 and not blocked and after and
                       header_of(after[0]['data'])['sessions'] == 3 and h2['sessions'] == 3 and
                       (h2['stuck'], h2['stuck_ms']) == (bit, want),
                       (s3 and (s3['start_ms'] - t_set2, s3['end_reason'], s3['end_ms'] - s3['start_ms']), blocked,
                        [x['clock'] - ap['clear2'] for x in after], h2['sessions'], h2['stuck'], h2['stuck_ms'] - want))
            dd = self.layout(f, f.files[vmo_name(0)], tag + ' saved')
            if dd:
                self.batches(f, dd, tag)

    def held_run(self, label, movie, events, until, expect_stuck=False):
        """SLOT word scenarios for the stuck rule: events are (ms after the set, raw SLOT value or None, movie or None)."""
        f = self.unit(label)
        f.expect_stuck = expect_stuck
        f.tick(20)
        f.wbyte(MOVIE, movie)
        S = f.clock + 400
        for dt, slot, mv in events:
            def go(g=f, v=slot, m=mv):
                if v is not None:
                    g.write(SLOT, v)
                if m is not None:
                    g.wbyte(MOVIE, m)
            f.at(S + dt, go, 'e%d' % dt)
        marks = {}
        for t in sorted(set(until)):
            f.until(S + t)
            marks[t] = f.hdr()
        ticks = [x['clock'] for x in f.tick_log]
        return f, S, ticks, marks

    def stuck_cases(self):
        """(c) changing raw values, (d) photo mode, (e) photo mode in the middle restarts the timer."""
        # (c) movie mode, SLOT alternating 1 and 2 every 20 s for 150 s
        ev = [(0, 1, None)] + [(20000 * k, 1 + k % 2, None) for k in range(1, 8)] + [(150000, 0, None)]
        f, S, ticks, marks = self.held_run('stuck-c-changing', 1, ev, [170000])
        ap = f.applied; on, off = ap['e0'], ap['e150000']
        h = marks[170000]
        sess = [x for x in parse(f.memory_file())['records'] if x['type'] == 1]
        blocked = [x['clock'] for x in f.saves if on < x['clock'] < off]
        after = [x['clock'] - off for x in f.saves if off <= x['clock'] <= off + 5000]
        hb = [t for t in parse(f.memory_file())['ticks'] if on <= t['ms'] < off]
        self.check('stuck (c, movie mode, SLOT changing between 1 and 2 every 20 s for 150 s): never taken as stuck (stuck, '
                   'stuck_ms 0); one session, END_CAP 30 s; no save while it is set, a save once it clears; heartbeats '
                   'keep bit 3', (h['stuck'], h['stuck_ms']) == (0, 0) and len(sess) == 1 and sess[0]['end_reason'] == END_CAP
                   and not blocked and after and hb and all(t['state'] & S_SLOT for t in hb),
                   ((h['stuck'], h['stuck_ms']), len(sess), blocked, after))
        # (d) photo mode, SLOT held 150 s
        f, S, ticks, marks = self.held_run('stuck-d-photo', 0, [(0, 1, None), (150000, 0, None)], [149000, 170000])
        ap = f.applied; on, off = ap['e0'], ap['e150000']
        h0, h = marks[149000], marks[170000]
        sess = [x for x in parse(f.memory_file())['records'] if x['type'] == 1]
        blocked = [x['clock'] for x in f.saves if on < x['clock'] < off]
        after = [x for x in f.saves if off <= x['clock'] <= off + 5000]
        self.check('stuck (d, photo mode, SLOT held 150 s): never stuck (stuck, stuck_ms 0); one session, END_CAP 30 s; '
                   'saves blocked until it clears, then a save holding the session',
                   (h0['stuck'], h0['stuck_ms'], h['stuck'], h['stuck_ms']) == (0, 0, 0, 0) and len(sess) == 1 and
                   sess[0]['end_reason'] == END_CAP and not blocked and after and after[0]['data'] and
                   header_of(after[0]['data'])['sessions'] == 1,
                   ((h['stuck'], h['stuck_ms']), len(sess), blocked, [x['clock'] - off for x in after]))
        d = self.layout(f, f.files[vmo_name(0)], 'stuck (d) saved')
        if d:
            self.batches(f, d, 'stuck (d)')
        # (e) movie mode, SLOT held; photo mode from 50 s to 70 s while still held; movie mode again
        ev = [(0, 1, None), (50000, None, 0), (70000, None, 1), (200000, 0, None)]
        f, S, ticks, marks = self.held_run('stuck-e-photo-gap', 1, ev, [65000, 75000, 125000, 210000], expect_stuck=True)
        ap = f.applied; back = ap['e70000']
        last_photo = max(t for t in ticks if t < back)            # the last tick that read photo mode
        want = min(t for t in ticks if t >= last_photo + 60000)
        hs = [(t, marks[t]['stuck'], marks[t]['stuck_ms']) for t in (65000, 75000, 125000, 210000)]
        self.check('stuck (e, movie mode, SLOT held; photo mode 50..70 s while held; movie again): the timer restarts: not '
                   'stuck at 65, 75 or 125 s; stuck = bit 3 exactly 60 s after the last '
                   'photo-mode reading (%d ms after the first movie-mode tick)' % (want - back),
                   [x[1] for x in hs[:3]] == [0, 0, 0] and hs[3][1] == S_SLOT and hs[3][2] == want and
                   want - last_photo == 60000 and want - back >= 59000, (hs, want - back))
        d = self.layout(f, f.files[vmo_name(0)], 'stuck (e) saved')
        if d:
            self.batches(f, d, 'stuck (e)')

    def gates(self):
        """Gate values are set by hand here. They belong to the pixel-shift, merge, trap and VR-move features, which
        would act on them (z7_vm_stage 2 is a running VR move test that sends BodyVr requests, z7_pn_mode 1 runs the
        pixel-shift setup loop), so z7_tl_worker and persistence_worker return at once in these runs."""
        for name, value, bit in GATES:
            if name not in self.ctx.m['symbols']:
                self.check('gate %s exists in the build' % name, False); continue
            required = (name, value) in REQUIRED
            f = self.unit('gate-block-%s-%d' % (name, value))
            f.stub_base = True
            f.tick(10)
            f.put(name, value); f.half(1); f.tick(3)
            h = f.hdr()
            self.check('gate %s=%d blocks the start; gated_sessions 1 (12)' % (name, value), h['sessions'] == 0 and
                       h['gated_sessions'] == 1, (h['sessions'], h['gated_sessions']))
            f.half(0); f.tick(1); f.put(name, 0); f.half(1)
            f.at(f.clock + 300, lambda g=f: g.half(0)); f.tick(2)
            self.check('gate %s=%d cleared: the next press starts a session' % (name, value), f.hdr()['sessions'] == 1)
            if not required:
                continue
            f = self.unit('gate-end-%s' % name)
            f.stub_base = True
            f.tick(10)
            T = f.clock
            f.half(1)
            f.at(T + 1505, lambda n=name, v=value, g=f: g.put(n, v), 'gate')
            f.tick(1)
            r = parse(f.memory_file())['records'][0]
            g = f.applied['gate']
            self.check('gate %s=%d ends a running session with END_GATE (12)' % (name, value), r['end_reason'] == END_GATE and
                       0 <= r['end_ms'] - g <= 10 and r['end_state'] >> 16 & bit, (r['end_reason'], r['end_ms'] - g, hex(r['end_state'])))

    def busy(self):
        f = self.unit('busy')
        f.tick(10)
        T = f.clock
        f.half(1)
        m = f.model
        wins = []

        def window(t0, t1, what, a, value):
            f.at(t0, lambda: (m.force.__setitem__(a, value), m.controls()))
            f.at(t1, lambda: (m.force.pop(a), m.controls()))
            wins.append((t0, t1, what))
        window(T + 300, T + 400, 'P != C', P, lambda mm: (mm.c() + 1) & 0xffffffff)
        window(T + 600, T + 700, 'W != 0', W, 1)
        window(T + 900, T + 1000, 'J = 8', J, 8)
        window(T + 1200, T + 1300, 'J = 0xFF', J, 0xff)
        f.at(T + 2000, lambda: f.half(0))
        f.tick(1)
        prob = []
        log = f.poll_log
        for t0, t1, what in wins:
            idx = [i for i, e in enumerate(log) if e[3] == 'poll' and t0 <= e[0] < t1]
            for i in idx:
                k, prev = log[i][2], log[i - 1][2]
                if k['busy'] != prev['busy'] + 1 or k['batches'] != prev['batches'] or k['accepted'] != prev['accepted']:
                    prob.append((what, log[i][0]))
            if len(idx) != 10:
                prob.append((what, 'polls in window: %d' % len(idx)))
        r = parse(f.memory_file())['records'][0]
        self.check('busy: P != C, W != 0, J > 7 -> polls counted busy, no batch stored, while history kept changing (4)',
                   not prob and r['busy'] == 40 and r['batches'] > 0, (prob[:5], r['busy']))
        f.tick(20)
        d = self.layout(f, f.files[vmo_name(0)], 'busy saved')
        if d:
            self.batches(f, d, 'busy')

    def mid_copy(self):
        f = self.unit('mid-copy', watch_reads=True)
        f.tick(10)
        T = f.clock
        f.half(1)
        m = f.model; u = f.u

        def arm(kind):
            def go():
                t = Trigger(None, None, label=kind)

                def setup():                             # the poll's first control read: J is what this poll copies around
                    j = f.byte(J); last = 7 if j != 7 else 6; k = (j + 1) & 7
                    at_end = COUNTS + last               # the last read of the first copy
                    acts = {'P': (at_end, lambda: mutate(P, 4, 1)), 'C': (at_end, lambda: mutate(C, 4, 1)),
                        'J': (at_end, lambda: mutate(J, 1, 1)), 'W': (at_end, lambda: mutate(W, 4, 1)),
                        'ts low word': (at_end, lambda: mutate(TS + 8 * k, 4, 1)),
                        'ts high word between its two reads': (TS + 8 * k, lambda: mutate(TS + 8 * k + 4, 4, 1)),
                        'sample axis 0': (at_end, lambda: mutate(AX[0] + 16 * k + 4, 4, 3)),
                        'sample axis 2': (at_end, lambda: mutate(AX[2] + 16 * ((j + 4) & 7) + 12, 4, -5)),
                        # the hook runs before the read it watches, so not the count being read right now
                        'count byte': (at_end, lambda: mutate(COUNTS + (k if k != last else (k + 1) & 7), 1, 1))}
                    t.addr, t.action = acts[kind]
                    t.j = j

                def mutate(addr, size, delta):
                    old = bytes(u.mem_read(addr, size))
                    v = (int.from_bytes(old, 'little') + delta) & ((1 << 8 * size) - 1)
                    u.mem_write(addr, v.to_bytes(size, 'little'))
                    f.undo.append(lambda: u.mem_write(addr, old))
                f.triggers.append(Trigger(P, setup, label='setup'))
                f.triggers.append(t)
            return go
        kinds = ['P', 'C', 'J', 'W', 'ts low word', 'ts high word between its two reads', 'sample axis 0', 'sample axis 2',
                 'count byte']
        for i, kind in enumerate(kinds):
            f.at(T + 205 + 200 * i, arm(kind))
        f.at(T + 2500, lambda: f.half(0))
        f.tick(1)
        trig = [t for t in f.triggers if t.label != 'setup']
        prob = [(t.label, t.pre and t.post and (t.post['unstable'] - t.pre['unstable'], t.post['batches'] - t.pre['batches'],
                 t.post['accepted'] - t.pre['accepted'])) for t in trig
                if not (t.pre and t.post and t.post['unstable'] == t.pre['unstable'] + 1 and t.post['batches'] == t.pre['batches']
                        and t.post['accepted'] == t.pre['accepted'] and t.post['polls'] == t.pre['polls'])]
        self.check('mid-copy: a change to P, C, J, W, a timestamp (low, or high between its two reads), a sample or a count '
                   'during the copy -> poll unstable, nothing stored from it (6)', len(trig) == len(kinds) and not prob, prob)
        h = f.hdr()
        self.check('mid-copy: rejected polls record no contradiction or revision', h['contradictions'] == 0 and
                   h['count_revisions'] == 0 and h['unstable'] == len(kinds), (h['unstable'], h['contradictions'], h['count_revisions']))
        f.tick(20)
        d = self.layout(f, f.files[vmo_name(0)], 'mid-copy saved')
        if d:
            self.batches(f, d, 'mid-copy')
        g = self.unit('snap-busy', watch_reads=True)
        g.snap_mutation = True
        g.tick(10)
        T = g.clock
        g.half(1)

        def snapj():
            old = g.byte(J); g.u.mem_write(J, bytes([(old + 1) & 7])); g.undo.append(lambda: g.u.mem_write(J, bytes([old])))
        g.triggers.append(Trigger(RAW + 300, snapj, label='J during snap'))
        g.at(T + 1000, lambda: g.half(0))
        g.tick(1)
        snaps = [r for r in parse(g.memory_file())['records'] if r['type'] == 4]
        self.check('snapshot: J changed during the raw copy -> j bit 7 set (v2)', snaps and snaps[0]['j'] & 0x80 and
                   not any(s['j'] & 0x80 for s in snaps[1:]), [s['j'] for s in snaps])

    def flags(self):
        f = self.unit('flags', own_writes=True)
        f.tick(10)
        T = f.clock
        m = f.model
        n_bad = m.done + 60                        # completes about 1.9 s later, inside the session
        m.bad[n_bad] = (1, 2)
        f.half(1)
        f.at(T + 1505, lambda: m.jump(10), 'jump')
        f.at(T + 2500, lambda: f.half(0))
        f.tick(1)
        f.until(T + 21000)                         # about 600 requests pass between the sessions
        f.half(1)
        f.at(f.clock + 1500, lambda: f.half(0))
        f.tick(1)
        f.until(T + 35000)
        f.half(1)                                  # the third session starts busy for 55 ms
        f.at(f.clock, lambda: (m.force.__setitem__(W, 1), m.controls()))
        f.at(f.clock + 55, lambda: (m.force.pop(W), m.controls()))
        f.at(f.clock + 1500, lambda: f.half(0))
        f.tick(1)
        f.tick(25)
        d = parse(f.files[vmo_name(0)])
        sess, _ = sessions_of(d['records'])
        s0, s1, s2 = (s['rec'] for s in sess[:3])
        b0 = [x for x in sess[0]['items'] if x['type'] == 3]
        inv = [x for x in b0 if x['flags'] & B_INVALID]
        self.check('flags: a -32768 sample -> VMO_B_INVALID on that batch only (7)', len(inv) == 1 and
                   m.by_ts[inv[0]['ts']] == n_bad and d['header']['invalid'] == 1 and s0['invalid'] == 1,
                   [(m.by_ts.get(x['ts']), x['flags']) for x in inv])
        ov = [x for x in b0 if x['flags'] & B_OVERRUN]
        evs = [x for x in sess[0]['items'] if x['type'] == 2 and x['kind'] == E_OVERRUN]
        self.check('flags: C +10 between accepted polls -> OVERRUN on that poll\'s 7 batches and one OVERRUN event (state 10) (7)',
                   len(ov) == 7 and len({x['c'] for x in ov}) == 1 and len(evs) == 1 and evs[0]['state'] == 10 and
                   s0['overruns'] == 1 and s0['max_dc'] == 10, (len(ov), [e['state'] for e in evs], s0['max_dc']))
        fst = [x for x in b0 if x['flags'] & B_FIRST]
        self.check('flags: the first accepted poll\'s batches carry FIRST, no others (7)', fst and
                   all(x['c'] == s0['c_start'] & 0xffff for x in fst) and
                   all(not x['flags'] & B_FIRST for x in b0 if x['c'] != s0['c_start'] & 0xffff))
        b1 = [x for x in sess[1]['items'] if x['type'] == 3]
        self.check('flags: next session after C advanced by ~600: no OVERRUN, FIRST on its first poll (7)',
                   (s1['c_start'] - s0['c_end']) & 0xffffffff > 500 and s1['overruns'] == 0 and s1['max_dc'] <= 1 and
                   not any(x['flags'] & B_OVERRUN for x in b1) and any(x['flags'] & B_FIRST for x in b1),
                   ((s1['c_start'] - s0['c_end']) & 0xffffffff, s1['overruns'], s1['max_dc']))
        b2 = [x for x in sess[2]['items'] if x['type'] == 3]
        f2 = [x for x in b2 if x['flags'] & B_FIRST]
        self.check('flags: a session starting busy gives FIRST to its first accepted poll (7)',
                   s2['busy'] >= 5 and f2 and len({x['c'] for x in f2}) == 1 and f2[0]['c'] != s2['c_start'] & 0xffff,
                   (s2['busy'], len(f2)))
        self.layout(f, f.files[vmo_name(0)], 'flags saved')
        self.batches(f, d, 'flags')

    def fresh(self):
        f = self.unit('fresh', running=False)
        f.tick(10)
        T = f.clock
        f.half(1)
        f.at(T + 100, lambda: f.model.start(f.clock), 'start')
        f.at(T + 1500, lambda: f.half(0))
        f.tick(1)
        d = parse(f.memory_file())
        b = [x for x in d['records'] if x['type'] == 3]
        r = d['records'][0]
        self.check('fresh history: ts 0 slots skipped; first batch is the first completed request; none missed (5)',
                   b and f.model.by_ts.get(b[0]['ts']) == 0 and r['accepted'] > 5 and all(x['ts'] for x in b) and
                   len(b) == f.model.done, (len(b), f.model.done))
        f.tick(20)
        dd = self.layout(f, f.files[vmo_name(0)], 'fresh saved')
        if dd:
            self.batches(f, dd, 'fresh history')

    def revisions(self):
        f = self.unit('revisions', own_writes=True)
        f.tick(10)
        T = f.clock
        f.half(1)
        m = f.model; u = f.u
        revised, contradict, info = {}, set(), {}

        def change_count():
            n = m.done - 3; k = m.slot(n); new = (m.req[n]['count'] + 0x41) & 255
            u.mem_write(COUNTS + k, bytes([new])); revised[n] = new; info['c1'] = n

        def change_sample(tag, delta):
            def go():
                n = info.get('s1', m.done - 4); k = m.slot(n)
                v = struct.unpack('<i', u.mem_read(AX[1] + 16 * k + 8, 4))[0] + delta
                u.mem_write(AX[1] + 16 * k + 8, struct.pack('<i', v)); contradict.add(n); info[tag] = n
            return go
        f.at(T + 505, change_count)
        f.at(T + 605, change_sample('s1', 7))
        f.at(T + 625, change_sample('s2', 9))
        f.at(T + 1000, lambda: f.half(0))
        f.tick(1)
        h = f.hdr()
        d = parse(f.memory_file())
        bs = {m.by_ts[x['ts']]: x for x in d['records'] if x['type'] == 3}
        n1, n2 = info['c1'], info['s1']
        self.check('count revision: a stored (slot, ts) seen with a new count byte -> count updated, COUNT_REVISED, header +1 (v2)',
                   n1 in bs and bs[n1]['count'] == revised[n1] and bs[n1]['flags'] & B_REVISED and h['count_revisions'] == 1,
                   (bs.get(n1), h['count_revisions']))
        self.check('contradiction: same (slot, ts) with other samples, twice -> CONTRADICT once, header +1, first samples kept (v2)',
                   n2 in bs and bs[n2]['flags'] & B_CONTRADICT and h['contradictions'] == 1 and bs[n2]['s'] == m.req[n2]['s']
                   and info.get('s2') == n2, (bs.get(n2), h['contradictions']))
        f.tick(20)
        dd = self.layout(f, f.files[vmo_name(0)], 'revisions saved')
        if dd:
            self.batches(f, dd, 'revisions', revised=revised, contradict=contradict)

    def full(self):
        f = self.unit('full', period=10, per_step=7)
        f.tick(10)
        f.half(1)
        f.tick(1)
        h = f.hdr()
        d = parse(f.memory_file())
        r = d['records'][0]
        self.check('buffer full: session ends END_FULL, FULL_DATA flag, data_used <= data_size (13)',
                   r['end_reason'] == END_FULL and h['flags'] & F_FULL and DATA - 1060 < h['data_used'] <= DATA,
                   (r['end_reason'], h['flags'], h['data_used']))
        self.check('buffer full: the closing SNAP and END event still fit (the reserve)', d['records'][-1]['type'] == 2 and
                   d['records'][-1]['kind'] == E_END and d['records'][-2]['type'] == 4 and d['end'] == h['data_used'])
        f.model.running = False
        f.half(0); f.tick(2); f.half(1); f.tick(2); f.half(0)
        h2 = f.hdr()
        self.check('buffer full: no further sessions (13)', h2['sessions'] == 1 and h2['gated_sessions'] == 0 and
                   h2['data_used'] == h['data_used'], (h2['sessions'], h2['data_used']))
        n0 = h2['tick_count']
        f.tick(100)
        self.check('buffer full: heartbeats continue (13)', f.hdr()['tick_count'] > n0)
        while f.hdr()['tick_count'] < TICKS and f.clock < 4000000:
            f.tick(50)
        f.tick(130)                                   # a heartbeat-only save comes within 120 s
        h3 = f.hdr()
        self.check('buffer full: the tick array fills to 768, TICKS_FULL, then stops (13)', h3['tick_count'] == TICKS and
                   h3['flags'] & F_TICKS_FULL, (h3['tick_count'], h3['flags']))
        self.check('buffer full: data_used never exceeded data_size during the run (13)', f.max_used <= DATA, f.max_used)
        d = self.layout(f, f.files[vmo_name(0)], 'full saved')
        if d:
            self.batches(f, d, 'buffer full')
            self.check('buffer full: the saved file holds all 768 heartbeats and FULL_DATA', len(d['ticks']) == TICKS and
                       d['header']['flags'] & F_FULL, (len(d['ticks']), d['header']['flags']))

    def heartbeat(self):
        f = self.unit('heartbeat', running=False)
        f.at(100 + 550 * 1000, lambda: f.write(RAM_VR, 2))
        f.at(100 + 553 * 1000, lambda: f.write(RAM_VR, 1))
        f.tick(601)
        ks = [round((t['ms'] - 100) / 1000) for t in parse(f.memory_file())['ticks']]
        want = list(range(1, 513)) + sorted(set(k for k in range(513, 601) if k % 8 == 0) | {550, 553})
        self.check('heartbeats: every tick for 512 ticks, then every 8th tick or on a state change', ks == want,
                   (len(ks), [k for k in ks if k > 505][:20]))

    def save_rules(self):
        f = self.unit('save-rules', period=320)        # 3 requests/s: the buffer must not fill here
        f.limit = 6000000
        stream = f.addr('z7_tl_stream')
        f.get_stream = lambda i: struct.unpack('<I', f.u.mem_read(stream + 12 * i, 4))[0]
        t = 10000
        for cycle in range(96):
            kind = cycle % 8
            if kind == 0:
                f.press_at(t, 1000)
            elif kind == 1:
                f.at(t, lambda: f.wbyte(CAPTURE, 1)); f.at(t + 800, lambda: f.wbyte(CAPTURE, 0))
            elif kind == 2:                                            # phase 4 s; the REC word stays set 6 s longer
                f.at(t, lambda: (f.recording(1), f.recording(1, True))); f.at(t + 4000, lambda: f.recording(0, True))
                f.at(t + 10000, lambda: f.recording(0))
            elif kind == 3:
                hold = 45000 if cycle < 8 else 5000                    # first round: held 15 s past the 30 s cap
                f.press_at(t, hold)
                t += hold
            elif kind == 4:
                hold = 31500 if cycle < 8 else 3000
                f.at(t, lambda: f.write(SLOT, 1)); f.at(t + hold, lambda: f.write(SLOT, 0)); t += hold
            elif kind == 5:
                f.press_at(t, 600)                                     # the input stream is mid-record for 28 s
                f.at(t + 2000, lambda: f.write(stream + 12, f.get_stream(1) | 1))
                f.at(t + 30000, lambda: f.write(stream + 12, (f.get_stream(1) | 1) + 1)); t += 30000
            elif kind == 6:
                f.at(t, lambda: f.recording(1, True)); f.at(t + 2500, lambda: f.recording(0, True))
            else:
                f.press_at(t, 500)                                     # AF stream activity every 2 s for 20 s
                for k in range(10):
                    f.at(t + 1000 + 2000 * k, lambda: f.write(stream + 8, f.clock))
                t += 20000
            t += 16000
        while f.clock < t + 300000:
            f.tick(1)
        sess = sessions_of(parse(f.memory_file())['records'])[0]
        spans = [(s['rec']['start_ms'], s['rec']['end_ms']) for s in sess]
        prob = []
        prev = None
        for i, s in enumerate(f.saves):
            c = s['clock']
            if any(a <= c <= b for a, b in spans):
                prob.append((i, c, 'during a session'))
            if any(v for k, v in s['ram'].items() if k != 'rec'):  # v5: the REC word blocks no save
                prob.append((i, c, 'press/capture/recording active %r' % s['ram']))
            if s['jobs'][0] or s['jobs'][1] or s['jobs'][2] == 1 or s['jobs'][3]:
                prob.append((i, c, 'pixel-shift/merge job'))
            for v, cnt, last in s['streams']:
                if v & 1 or c - last < 3000:
                    prob.append((i, c, 'logger stream not quiet'))
            last_off = max([o for o in f.rec_offs if o <= c], default=None)
            if last_off is not None and c - last_off < 3000 - 20:
                prob.append((i, c, 'within 3 s after recording (%d ms)' % (c - last_off)))
            h = header_of(s['data'])
            if prev is not None:
                ph = header_of(prev['data'])
                new = (h['data_used'], h['records'], h['count_revisions'], h['contradictions']) != \
                      (ph['data_used'], ph['records'], ph['count_revisions'], ph['contradictions'])
                gap = c - prev['clock']
                if gap < (15000 if new else 120000):
                    prob.append((i, c, 'gap %d after the previous save (new session data: %s)' % (gap, new)))
            prev = s
        self.check('save rules: no save during a session, press, capture, recording, 3 s after recording, a job, or a busy '
                   'logger stream; 15 s after new data, 120 s for heartbeats only (16)', not prob and len(f.saves) > 20,
                   (len(f.saves), prob[:6]))
        h = f.hdr()
        self.check('save rules: at most 60 saves, SAVES_USED, no file call after the 60th (16)', len(f.saves) == 60 and
                   h['saves'] == 60 and h['flags'] & F_SAVES_USED and
                   not [e for e in f.vmo_files() if e['clock'] > f.saves[-1]['clock']], (len(f.saves), h['saves'], h['flags']))
        seq = [e['kind'] for e in f.vmo_files() if e['kind'] != 'open']
        self.check('save rules: each save is clean, create, write of file_bytes, close', seq == ['clean', 'create', 'write', 'close'] * len(f.saves)
                   and all(s['data'] and len(s['data']) == header_of(s['data'])['file_bytes'] == 0x7c00 + header_of(s['data'])['data_used']
                           for s in f.saves))
        d = self.layout(f, f.files[vmo_name(0)], 'save-rules final file')
        if d:
            self.batches(f, d, 'save rules')

    def save_error(self):
        f = self.unit('save-error', own_writes=True)
        f.tick(10)
        f.half(1); f.at(f.clock + 1000, lambda: f.half(0)); f.tick(5)
        c0 = f.clock
        f.fault = 'create'
        f.tick(20)
        h = f.hdr()
        bad = [e['clock'] for e in f.vmo_files({'create'}) if e['clock'] >= c0]
        seq = [e['kind'] for e in f.vmo_files() if e['clock'] >= c0 and e['kind'] != 'open']
        f.fault = None
        c1 = f.clock
        f.tick(20)
        h2 = f.hdr()
        good = [e['clock'] for e in f.vmo_files({'create'}) if e['clock'] >= c1]
        last = f.saves[-1]['data'] if f.saves else None
        ok = (bad and h['save_errors'] == len(bad) and h['saves'] == 1 and seq == ['clean', 'create'] * len(bad) and
              all(15000 <= b - a <= 16000 for a, b in zip(bad, bad[1:])) and good and 15000 <= good[0] - bad[-1] <= 16000 and
              h2['saves'] == 2 and h2['save_errors'] == len(bad) and last and header_of(last)['data_used'] > 0 and
              header_of(last)['save_errors'] == len(bad))
        self.check('save error: each failed create counts save_errors, no write or close after it, retry every 15 s; the '
                   'next good save holds the session and the error count', ok,
                   (bad, good[:1], h['save_errors'], h2['saves'], h2['save_errors'], seq[:6]))

    def mismatch_unit(self, label, patches, safety=True):
        f = self.unit(label, safety=safety, watch_reads=True)
        for a, v in patches:
            f.u.mem_write(a, struct.pack('<I', v))
        f.press_at(10000, 3000); f.at(20000, lambda: f.recording(1)); f.at(25000, lambda: f.recording(0))
        f.tick(40)
        h = f.hdr()
        ok = h['flags'] == F_OFF and not f.vmo_files() and f.protected_reads == 0 and f.vmo_ram_reads == 0 and \
            h['ticks'] == 0 and h['sessions'] == 0 and h['data_used'] == 0
        return f, ok, (h['flags'], len(f.vmo_files()), f.protected_reads, f.vmo_ram_reads)

    def mismatch(self):
        raw = self.ctx.raw
        word = lambda a: struct.unpack_from('<I', raw, a - ROM)[0]
        rg = self.ranges
        mid = rg[10]
        cases = [('first range, first word', rg[0][0]), ('middle range, middle word', mid[0] + 4 * (mid[1] // 2)),
                 ('last range, last word', rg[-1][0] + 4 * (rg[-1][1] - 1))]
        lits = {a for a, _ in self.lits}
        for label, a in cases:
            assert a not in lits
            f, ok, info = self.mismatch_unit('mismatch-' + label, [(a, word(a) ^ 0x00010000)])
            self.check('firmware mismatch (%s %s): VMO_OFF, no file call, no history/control or other RAM read (3)' % (label, hex(a)), ok, info)
        # a literal changed with the next word compensated: the range hash still matches, only the literal check fires
        a, v = self.lits[0]
        rs = next(r for r in rg if r[0] <= a < r[0] + 4 * r[1])
        assert a + 4 < rs[0] + 4 * rs[1] and a + 4 not in lits
        h = 0x811c9dc5
        for i in range((a - rs[0]) // 4):
            h = ((h ^ word(rs[0] + 4 * i)) * 0x01000193) & 0xffffffff
        s_old = ((h ^ word(a)) * 0x01000193) & 0xffffffff
        new = v ^ 0x00000100
        s_new = ((h ^ new) * 0x01000193) & 0xffffffff
        comp = s_old ^ s_new ^ word(a + 4)
        patched = bytearray(raw); struct.pack_into('<II', patched, a - ROM, new, comp)
        same_hash = fnv(bytes(patched), rs[0], rs[1]) == rs[2]
        f, ok, info = self.mismatch_unit('mismatch-literal', [(a, new), (a + 4, comp)])
        self.check('firmware mismatch (literal %s changed, range hash kept equal): VMO_OFF, no file call, no RAM read (3)' % hex(a),
                   same_hash and ok, (same_hash, info))

    def selftests(self):
        """The audit must fail on a broken module or firmware."""
        raw = self.ctx.raw
        all_r = self.ranges
        a = all_r[0][0] - 4
        assert not any(r[0] <= a < r[0] + 4 * r[1] for r in all_r)
        f, ok, info = self.mismatch_unit('selftest-unchecked-word', [(a, struct.unpack_from('<I', raw, a - ROM)[0] ^ 1)], safety=False)
        self.check('self-test: a changed word outside the checked ranges keeps the module on, so the mismatch assertion fails as it must',
                   not ok and f.hdr()['flags'] & F_NATIVE, info)
        # module calls the BodyVr send instead of the microsecond time
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        s = self.ctx.m['symbols']['z7_vmo_worker'] & ~1
        ins = list(md.disasm(self.ctx.image[s:s + self.ctx.m['function_details']['z7_vmo_worker']['bytes']], s))
        movw = [i for i in ins if i.mnemonic == 'movw' and i.op_str.endswith('#0x329d')]
        movt = [i for i in ins if i.mnemonic == 'movt' and i.op_str.endswith('#0x101b')]
        if movw and movt:
            g = self.unit('selftest-sender', safety=False)
            g.u.mem_write(BASE + movw[0].address, bytes.fromhex('41f69f71'))     # movw r1, #0x1f9f
            g.u.mem_write(BASE + movt[0].address, bytes.fromhex('c1f20f01'))     # movt r1, #0x100f
            dis = [i.op_str for i in md.disasm(bytes(g.u.mem_read(BASE + movw[0].address, 4)), 0)] + \
                  [i.op_str for i in md.disasm(bytes(g.u.mem_read(BASE + movt[0].address, 4)), 0)]
            try:
                g.tick(10); g.half(1); g.tick(1)
            except Exception:
                pass
            sf = self.safety(g)
            self.check('self-test: module patched to call the BodyVr send 0x100F1F9F -> check 1 fails as it must',
                       dis == ['r1, #0x1f9f', 'r1, #0x100f'] and not sf['senders'][0] and not sf['calls'][0], (dis, sf['senders'], sf['calls']))
        else:
            self.check('self-test: microsecond-time movw/movt found for the sender patch', False)
        # module's buffer pointer redirected into Nikon RAM
        s = self.ctx.m['symbols']['z7_vmo_alloc'] & ~1
        ins = list(md.disasm(self.ctx.image[s:s + 0x60], s))
        lit = None
        for i, x in enumerate(ins):
            if lit or x.mnemonic != 'ldr' or '[pc, #' not in x.op_str:
                continue
            reg = x.op_str.split(',')[0]
            for y in ins[i + 1:i + 4]:
                if y.mnemonic == 'add' and y.op_str == reg + ', pc':
                    la = ((x.address + 4) & ~3) + int(x.op_str.split('#')[1].rstrip(']'), 16)
                    v = struct.unpack_from('<I', self.ctx.image, la)[0]
                    if (v + y.address + 4) & 0xffffffff == self.ctx.m['symbols']['z7_vmo_file']:
                        lit = (la, y.address + 4)
                    break
        if lit:
            g = self.unit('selftest-ram-write', safety=False)
            g.u.mem_write(BASE + lit[0], struct.pack('<I', (0xa3000000 - (BASE + lit[1])) & 0xffffffff))
            g.tick(10); g.half(1); g.at(g.clock + 300, lambda: g.half(0))
            try:
                g.tick(1)
            except Exception:
                pass
            sf = self.safety(g)
            self.check('self-test: module buffer pointer redirected to Nikon RAM 0xA3000000 -> check 2 fails as it must',
                       not sf['writes'][0], sf['writes'])
        else:
            self.check('self-test: z7_vmo_alloc buffer literal found', False)

    def safety_summary(self):
        props = [('calls', '1: calls from z7_vmo_* code reach only clock, microsecond time, delay, open, create, write, close, clean'),
                 ('base', '1: calls from the base steps (also inside sessions) stay in what they reach without the logger'),
                 ('senders', '1: no BodyVr send/queue entry and no execution in 0x100B5000..7000 or 0x100F1000..4000'),
                 ('writes', '2: z7_vmo_* writes only module memory and the stack; no write to Nikon RAM'),
                 ('own', '2: z7_vmo_* writes only z7_vmo_* variables'),
                 ('reads', '2: z7_vmo_* Nikon RAM accesses are reads of the documented words only'),
                 ('used', '13: data_used never exceeds data_size'),
                 ('stuck', 'format 2: header stuck and stuck_ms stay 0 in every run that holds no capture/slot word 60 s')]
        res = self.rows
        for key, text in props:
            rows = {k: v for k, v in res.items() if v[key] is not None}
            if key == 'own' and not rows and self.partial:
                continue                                  # --only run without a tracked scenario
            bad = {k: v[key][1] for k, v in rows.items() if not v[key][0]}
            ok = not bad and (key != 'own' or len(rows) >= 5)
            self.check('safety (%d runs%s): %s' % (len(rows), ' with module-memory write tracking: ' + ', '.join(rows)
                                                   if key == 'own' else '', text), ok, bad)
        seen = {}
        for (a, src) in ((a, s) for a, srcs in self.native.items() for s in srcs):
            seen.setdefault(src, set()).add(a)
        want = {hex(x) for x in (DELAY, US, CREATE, WRITE, CLOSE, CLEAN)}
        self.check('safety: entry attribution works: delay, microsecond time, clean, create, write, close were seen '
                   'entered from z7_vmo_* code', want <= seen.get('z7_vmo_*', set()), sorted(seen.get('z7_vmo_*', set())))
        self.native = {k: sorted(v) for k, v in sorted(self.native.items())}


GATES = [('z7_pn_mode', 1, 1), ('z7_pm_running', 1, 1), ('z7_pmg_request', 1, 4), ('z7_tf_armed', 1, 8), ('z7_vm_stage', 2, 2),
         ('z7_pm_requested', 1, 1), ('z7_pn_job_active', 1, 1), ('z7_pn_full_pending', 1, 1), ('z7_pn_full_owned', 1, 1),
         ('z7_pn_exposure_owned', 1, 1), ('z7_vm_stage', 4, 2), ('z7_pmg_state', 1, 4), ('z7_tf_pending', 1, 8),
         ('z7_tf_owe_up', 1, 8), ('z7_tf_physical', 1, 8)]
REQUIRED = {('z7_pn_mode', 1), ('z7_pm_running', 1), ('z7_pmg_request', 1), ('z7_tf_armed', 1), ('z7_vm_stage', 2)}


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--build', type=Path, default=BUILD, help='module directory (Z7APP.BIN, module.json)')
    a.add_argument('--out', type=Path, default=OUT, help='JSON result inside .private/; the log goes next to it (.log)')
    a.add_argument('--overwrite', action='store_true', help='replace an existing result')
    a.add_argument('--strict', action='store_true', help='stop at the first failing check')
    a.add_argument('--only', action='append', default=[], help='run only scenarios whose title contains this (repeatable); '
                   'static and baseline always run')
    x = a.parse_args()
    out = x.out.resolve()
    if not out.is_relative_to((ROOT / '.private').resolve()):
        raise SystemExit('--out must be inside .private/')
    if out.exists() and not x.overwrite:
        raise SystemExit('%s exists; pass --overwrite to replace it' % out)
    t0 = time.time()
    ctx = Ctx(x.build.resolve())
    au = Audit(ctx, x.strict)
    au.partial = bool(x.only)
    au.say('vr-motion audit: build %s sha256 %s' % (ctx.build, ctx.sha))
    for title, fn in (('static', au.static), ('baseline (base steps alone)', au.baseline),
                      ('hook neutrality', au.neutrality), ('boot, naming, first save', au.boot_name), ('names', au.names), ('early ticks', au.early),
                      ('recording before naming', au.rec_before_name), ('half-press session', au.half_session),
                      ('slow yield', au.slow_yield), ('30 s cap', au.still_cap), ('recordings', au.recordings),
                      ('latch', au.latch), ('stuck capture/slot', au.stuck), ('stuck rule cases', au.stuck_cases),
                      ('gates', au.gates), ('busy polls', au.busy), ('mid-copy changes', au.mid_copy),
                      ('batch flags', au.flags), ('fresh history', au.fresh), ('count revisions, contradictions', au.revisions),
                      ('buffer full', au.full), ('heartbeat schedule', au.heartbeat), ('save rules', au.save_rules),
                      ('save error', au.save_error), ('firmware mismatch', au.mismatch), ('self-tests', au.selftests)):
        if x.only and title not in ('static', 'baseline (base steps alone)') and not any(o in title for o in x.only):
            continue
        au.scenario(title, fn)
    au.scenario('safety over all runs', au.safety_summary)
    failed = [r['name'] for r in au.results if not r['ok']]
    secs = round(time.time() - t0, 1)
    report = dict(passed=not failed, partial=bool(x.only), count=len(au.results), failed=len(failed), failures=failed, seconds=secs,
                  module_sha256=ctx.sha, build=str(ctx.build), stock_sha256=hashlib.sha256(ctx.raw).hexdigest(),
                  checks=au.results, scenario_seconds=au.timing, native_calls_seen=getattr(au, 'native', {}),
                  notes=au.notes, camera_access=False, card_access=False, chip_writes=False, scope=__doc__)
    au.say('%s: %d checks, %d failed, %.1f s' % ('PASSED' if not failed else 'FAILED', len(au.results), len(failed), secs))
    for n in failed:
        au.say('  failed: ' + n)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\n')
    out.with_suffix('.log').write_text('\n'.join(au.lines) + '\n', encoding='utf-8', newline='\n')
    raise SystemExit(0 if not failed else 1)


if __name__ == '__main__':
    main()
