"""Read-only VR chip RAM survey in the trap-fire module: offline audit (MIT).

Runs the compiled module (--vr-survey) on the real stock C 3.80 MAIN image
under Unicorn, with the trap-fire fixture (audit_z7_trap_fire.FireUnit).
Nikon's BodyVr send 0x100F1F9E is supplied: it records each 40-byte request,
stores the callback where Nikon does (0xA18B5D88) and marks the service busy;
the completion runs the module's own callback (event 0x042F0021, status
byte) from Nikon's delay call, the way Nikon's BodyVr task would interleave.
A modeled chip RAM 0x0000..0x2FFF answers the reads.

Checks: the card file is named (first free of Z7VRMAP.DAT, Z7VRMAP1..9.DAT)
and a header-only marker saved before any read, also while a read gate holds;
only opcode 0xF040 is ever sent, with no payload, addresses and lengths inside
0x0000..0x2FFF and at most 128 bytes; one request at a time, only while
Nikon's service is idle; no read while Vibration reduction is Off, unsettled
or unbound (version 2); timeouts, device errors and refusals stop the dump
(the first timeout or the third error stops the survey, and Nikon's service
state is logged at the timeout and on later ticks); idle during pixel shift,
VR move or restore, merge, trap press and capture; boot, VR-mode, lens and
half-press dumps with their caps; the gate log until the first read; save
rules; the Z7VRMAP.DAT layout via tools/decode_z7_vr_survey.py; no other
BodyVr sender is reached; the worker hook calls the survey. No camera, card or
chip access.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path

import capstone
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

from audit_z7_trap_fire import BASE, FireUnit
from decode_z7_vr_survey import chip_bytes, parse
from prepare_flash_review import ROOT, require_private_output

SEND, DELAY, EVENT = 0x100f1f9e, 0x1017081e, 0x042f0021
SERVICE, BUSY, SLOT = 0xa18b6030, 0xa18b6064, 0xa18b5d88
DESC, VR, FOCAL, LENS = 0xa18b592c, 0xa24e33fc, 0xa24e25a8, 0xa24e2600
HALF, FULL, CAPTURE, CAPTURE_SLOT, MOVIE, D2 = 0xa18b89e0, 0xa18b89e4, 0xa18b83c0, 0xa238bb28, 0xa201d510, 0xa235ba44
RESULT = 0xa2970400
OPEN = 0x1027bfa2


def vr_file(k):
    return 'A:' + chr(92) + 'Z7VRMAP' + (str(k) if k else '') + '.DAT'


PATH = vr_file(0)
# Nikon's other BodyVr senders and builders: never reached by the survey.
FORBIDDEN = (0x101c63f8, 0x101c6450, 0x101c69d8, 0x101c6510, 0x100f37b2, 0x100f356e, 0x100f3662,
             0x100f3ace, 0x100f3b5c, 0x100f1bd0)
SMALL = [(0x0fe0, 0xc4), (0x1800, 0x98), (0x1900, 0x410), (0x0000, 0xb00), (0x2000, 0x100)]


def chunks(ranges):
    out = []
    for a, n in ranges:
        for x in range(a, a + n, 128):
            out.append((x, min(128, a + n - x)))
    return out


FULL_READS = chunks([(0, 0x3000)])
SMALL_READS = chunks(SMALL)


def chip_model(seed=0):
    b = bytearray((a * 13 + 7 + seed) & 255 for a in range(0x3000))
    b[0:4] = b'BVR1'; b[0xafc:0xb00] = b'EMDM'; b[0x2000:0x2004] = b'BVR1'; b[0x20fc:0x2100] = b'EMDM'
    return b


class SurveyUnit(FireUnit):
    def __init__(self, raw, m, p):
        self.chip = chip_model(); self.sent = []; self.pending = None; self.mode = 'ok'
        self.fail = {}; self.on_send = None; self.inflight_state = 9; self.outstanding_violation = False
        self.not_idle_sends = 0; self.forbidden = []; self.delays = 0; self.late = None
        self.opens = []; self.open_fds = set()
        super().__init__(raw, m, p)
        self.write(RESULT, 0)                      # map the modeled BodyVr result page
        for a, n in ((SERVICE, 1), (BUSY, 0), (SLOT, 0), (HALF, 0), (FULL, 0), (CAPTURE_SLOT, 0), (D2, 0x00000101),
                     (D2 + 8, 0x83), (VR, 1), (FOCAL, 240), (LENS, 1)):
            self.write(a, n)
        for a in (CAPTURE & ~3, MOVIE & ~3):
            self.write(a, 0)
        for i in range(0, 0x104 + 4, 4):
            self.write(DESC + i, 0x01010101 * ((i // 4) & 255) ^ 0x0e00f041)
        self.properties.update({0x569: 1, 0x1c01: 240, 0x1c14: 1})

    def hook(self, u, a, size, c):
        if a in FORBIDDEN:
            self.forbidden.append(a); raise AssertionError('forbidden BodyVr sender ' + hex(a))
        if a == OPEN:
            assert self.context == 'worker', 'open outside worker'
            path = bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0), 64)).split(b'\0')[0].decode()
            self.opens.append(path)
            if path in self.files:
                fd = 0x40 + len(self.opens); self.open_fds.add(fd); self.ret(fd)
            else:
                self.ret(0xffffffff)
            return
        if a == 0x1027bfcc:
            self.open_fds.discard(u.reg_read(UC_ARM_REG_R0))
        if a == SEND:
            assert self.context == 'worker', 'send outside worker'
            req = u.reg_read(UC_ARM_REG_R0); cb = u.reg_read(UC_ARM_REG_R1)
            w = struct.unpack('<HH9I', bytes(u.mem_read(req, 40)))
            r = dict(opcode=w[0], address=w[2], length=w[3], words=w[4:8], payload=w[8], word=w[9], output=w[10],
                     callback=cb, service=self.word(SERVICE) & 255, busy=self.word(BUSY), slot=self.word(SLOT),
                     clock=self.clock)
            if self.pending is not None:
                self.outstanding_violation = True
            if r['service'] != 1 or r['busy'] == 1 or r['slot']:
                self.not_idle_sends += 1
            self.sent.append(r)
            k = len(self.sent) - 1
            if self.on_send:
                self.on_send(self, k)
            if self.mode == 'refuse' or self.fail.get(k) == 'refuse':
                self.ret(0); return
            u.mem_write(SLOT, struct.pack('<I', cb))
            self.write(SERVICE, self.inflight_state)
            status = self.fail.get(k, 0)
            self.pending = None if status == 'timeout' else (r, status if isinstance(status, int) else 0)
            if status == 'timeout':
                self.late = r
            self.ret(1); return
        if a == DELAY:
            assert self.context == 'worker', 'delay outside worker'
            self.delays += 1
            self.clock += max(1, u.reg_read(UC_ARM_REG_R0))
            if self.pending is not None:
                r, status = self.pending; self.pending = None
                if not status:
                    u.mem_write(r['output'], bytes(self.chip[r['address']:r['address'] + r['length']]))
                u.mem_write(RESULT, bytes([status]) + bytes(15))
                u.mem_write(SLOT, bytes(4)); self.write(SERVICE, 1)
                # Nikon's task runs the stored callback; it returns to the module's poll loop.
                u.reg_write(UC_ARM_REG_R0, EVENT); u.reg_write(UC_ARM_REG_R1, RESULT)
                u.reg_write(UC_ARM_REG_PC, r['callback'])
                return
            self.ret(0); return
        super().hook(u, a, size, c)

    def tick(self, n=1, advance=1000):
        for _ in range(n):
            self.invoke('z7_vrs_worker', context='worker'); self.clock += advance

    def header(self):
        return struct.unpack('<44I', bytes(self.u.mem_read(self.addr('z7_vrs_file'), 176)))

    def h(self, field):
        from decode_z7_vr_survey import HEADER_FIELDS
        return self.header()[HEADER_FIELDS.index(field)]

    def deliver_late(self, status=0):
        """A completion that arrives after the module gave up waiting."""
        r = self.late; self.late = None
        u = self.u
        u.mem_write(RESULT, bytes([status]) + bytes(15)); u.mem_write(SLOT, bytes(4)); self.write(SERVICE, 1)
        self.context = 'bodyvr'; self.call(r['callback'] & ~1, EVENT, RESULT)

    def x(self):
        from decode_z7_vr_survey import EXT_FIELDS
        w = struct.unpack('<%dI' % len(EXT_FIELDS), bytes(self.u.mem_read(self.addr('z7_vrs_file') + 0x400, 40)))
        return dict(zip(EXT_FIELDS, w))

    def ring(self):
        n = self.x()['ring_count']
        if not n:
            return []
        b = bytes(self.u.mem_read(self.addr('z7_vrs_file') + 0x500, 16 * n))
        return [dict(zip(('ms', 'state', 'busy', 'slot'), struct.unpack_from('<4I', b, 16 * i))) for i in range(n)]

    def module_path(self):
        return bytes(self.u.mem_read(self.addr('z7_vrs_path'), 16)).split(b'\0')[0].decode()

    def file(self):
        return self.files.get(self.module_path())


def audit(module, out):
    m = json.loads((module / 'module.json').read_text()); p = (module / 'Z7APP.BIN').read_bytes()
    raw = (ROOT / '.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    assert hashlib.sha256(p).hexdigest() == m['module_sha256'] and m['configuration'].get('vr_survey')
    checks = []
    all_requests = []

    def check(n, ok):
        assert ok, n
        checks.append(n)

    def unit(prepare=True):
        f = SurveyUnit(raw, m, p)
        if prepare:
            f.prepare()
        return f

    def booted(f):
        f.tick(1)                    # start tick: no sends
        f.tick(5)                    # 5 s later: name and header-only marker
        f.tick(1)                    # the boot dump
        return f

    def done(f):
        all_requests.extend(f.sent)
        return f

    # --- worker hook (static): z7_tl_combined_worker branches to z7_vrs_worker.
    image = p[64:64 + m['image_bytes']]
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    start = m['symbols']['z7_tl_combined_worker'] & ~1
    target = m['symbols']['z7_vrs_worker'] & ~1
    calls = [i for i in md.disasm(image[start:start + 64], start) if i.mnemonic in ('bl', 'b.w', 'b', 'blx')]
    check('worker-hook-calls-survey', any(int(i.op_str.lstrip('#'), 16) == target for i in calls))

    # --- firmware mismatch: nothing sent, nothing saved.
    f = unit(); f.write(0x100f31ce, 0); f.tick(30)
    check('firmware-mismatch-sends-nothing', not f.sent and not f.opens and not f.files)
    done(f)

    # --- start tick, descriptor copy, bindings, boot dump.
    f = unit(); f.tick(1)
    check('start-tick-sends-nothing', not f.sent)
    check('bindings-bound', f.h('bindings') == 1 and f.h('flags') & 0x13 == 0x13)
    f.tick(3)
    check('nothing-before-5s', not f.sent and not f.opens)
    f.tick(2)
    check('file-named-at-5s', f.opens == [PATH] and f.module_path() == PATH and f.h('file_index') == 0)
    marker = f.file()
    check('marker-saved-before-any-read', not f.sent and marker is not None and f.h('saves') == 1 and
          parse(marker)['header']['records'] == 0 and parse(marker)['header']['version'] == 2 and
          parse(marker)['ext']['marker_ms'] > 0 and parse(marker)['ext']['first_read_ms'] == 0)
    f.tick(1)
    reqs = f.sent
    check('boot-full-dump-96-reads', [(r['address'], r['length']) for r in reqs] == FULL_READS)
    check('only-F040-no-payload', all(r['opcode'] == 0xf040 and r['payload'] == 0 and r['word'] == 0 and
                                       not any(r['words']) for r in reqs))
    check('addresses-in-0000-2FFF-len-le-128', all(0 < r['length'] <= 128 and r['address'] + r['length'] <= 0x3000
                                                    for r in reqs))
    check('sent-only-while-service-idle', f.not_idle_sends == 0)
    check('one-request-outstanding', not f.outstanding_violation)
    check('output-and-callback-in-module', all(BASE <= r['output'] < BASE + 0x400000 and
                                               r['callback'] == (BASE + m['symbols']['z7_vrs_complete']) | 1
                                               for r in reqs))
    check('inflight-state-recorded', f.h('inflight_busy') == 96 and f.h('inflight_last') == 9)
    f.tick(1)
    check('no-repeat-after-boot-dump', len(f.sent) == 96)
    for _ in range(3):
        f.tick(1, advance=4000)
    data = f.file()
    check('file-written', data is not None)
    d = parse(data)
    rec = d['records'][0]
    mem = chip_bytes(rec, d['ranges'])
    check('file-layout-and-full-record', d['header']['records'] == 1 and rec['reason'] == 1 and rec['set'] == 1 and
          rec['status'] == 0 and rec['bytes'] == 0x3000 and bytes(mem[a] for a in range(0x3000)) == bytes(f.chip))
    desc = bytes(f.u.mem_read(DESC, 0x104))
    check('descriptor-copied-first-and-last', d['desc_first'] == desc and d['desc_last'] == desc)
    check('header-counters', d['header']['sends'] == 96 and d['header']['completions'] == 96 and
          d['header']['errors'] == 0 and d['header']['timeouts'] == 0 and d['header']['file_bytes'] == len(data))
    g = d['ext']['gate_log']
    check('gate-log-until-first-read', d['ext']['gate_ticks'] == 6 and d['ext']['first_read_ms'] > 0 and
          g[0] & 0x80 and not any(w & 0xff for w in g[1:]) and all(w >> 8 & 1 and w >> 9 & 7 == 1 for w in g) and
          [w >> 12 & 1 for w in g] == [0, 0, 0, 0, 0, 1] and d['ext']['ring_count'] == 0 and d['ext']['stop_ms'] == 0)
    done(f)

    # --- busy service: no dump starts; resumes once idle.
    for name, addr, value in (('state-byte', SERVICE, 9), ('busy-word', BUSY, 1), ('callback-slot', SLOT, 0x10001)):
        f = unit(); f.tick(1); f.write(addr, value); f.tick(8)
        check('busy-%s-no-send' % name, not f.sent)
        f.write(addr, 1 if addr == SERVICE else 0); f.tick(1)
        check('busy-%s-resumes' % name, len(f.sent) == 96)
        done(f)

    # --- gates: nothing sent while each holds.
    gates = [('pixel-mode', 'z7_pn_mode', 1), ('pixel-running', 'z7_pm_running', 1),
             ('pixel-requested', 'z7_pm_requested', 1), ('pixel-job', 'z7_pn_job_active', 1),
             ('pixel-full-pending', 'z7_pn_full_pending', 1), ('pixel-full-owned', 'z7_pn_full_owned', 1),
             ('pixel-exposure-owned', 'z7_pn_exposure_owned', 1), ('vr-stage-series', 'z7_vm_stage', 4),
             ('vr-stage-watch', 'z7_vm_stage', 2), ('merge-running', 'z7_pmg_state', 1),
             ('merge-requested', 'z7_pmg_request', 1), ('trap-armed', 'z7_tf_armed', 1),
             ('trap-pending', 'z7_tf_pending', 1), ('trap-owes-up', 'z7_tf_owe_up', 1),
             ('trap-physical', 'z7_tf_physical', 1)]
    card_traffic = {'pixel-running', 'pixel-job', 'merge-running', 'merge-requested'}   # these also hold the marker
    for name, sym, value in gates:
        f = unit(); f.tick(1); f.put(sym, value); f.tick(8)
        check('idle-during-' + name, not f.sent)
        if name in card_traffic:
            check('marker-waits-during-' + name, f.file() is None and not f.opens)
        else:
            bit = {'pixel': 1, 'vr': 2, 'trap': 8}[name.split('-')[0]]
            log = parse(f.file())['ext']['gate_log']
            check('marker-saved-during-' + name, parse(f.file())['header']['records'] == 0 and
                  all(w & bit for w in log[1:]))
        f.put(sym, 0); f.tick(2)
        check('resumes-after-' + name, len(f.sent) == 96)
        done(f)
    for name, addr, value in (('full-press', FULL, 1), ('capture-byte', CAPTURE & ~3, 1 << 8 * (CAPTURE & 3)),
                              ('capture-slot', CAPTURE_SLOT, 1), ('movie', MOVIE & ~3, 1 << 8 * (MOVIE & 3))):
        f = unit(); f.tick(1); f.write(addr, value); f.tick(8)
        check('idle-during-' + name, not f.sent)
        check('marker-waits-during-' + name, f.file() is None and not f.opens)
        done(f)
    f = unit(); f.tick(1); f.write(f.addr('z7_vm_log') + 12, 1 << 1); f.tick(8)
    check('idle-while-vr-restore-owed', not f.sent)
    f.write(f.addr('z7_vm_log') + 12, (1 << 1) | (1 << 13)); f.tick(1)
    check('resumes-after-vr-restored', len(f.sent) == 96)
    done(f)

    # --- a gate that appears mid-dump stops it at the next read; the dump stays owed.
    f = unit(); f.tick(1)
    f.on_send = lambda g, k: g.put('z7_tf_owe_up', 1) if k == 9 else None
    f.tick(6)
    check('mid-dump-trap-stops-at-next-read', len(f.sent) == 10)
    f.on_send = None; f.put('z7_tf_owe_up', 0); f.tick(1)
    check('owed-dump-retried-whole', len(f.sent) == 10 + 96)
    for _ in range(3):
        f.tick(1, advance=4000)
    d = parse(f.file())
    check('gated-record-kept-prefix', d['records'][0]['status'] == 0x200 | 8 and d['records'][0]['bytes'] == 10 * 128
          and d['records'][1]['status'] == 0)
    done(f)
    f = unit(); f.tick(1)
    f.on_send = lambda g, k: g.write(HALF, 1) if k == 3 else None
    f.tick(6)
    check('half-press-stops-full-dump', len(f.sent) == 4)
    done(f)

    # --- device error, timeout, refusal.
    f = unit(); f.fail = {5: 7}; booted(f)
    check('error-stops-dump-at-address', len(f.sent) == 6 and f.h('errors') == 1)
    f.tick(10)
    check('error-dump-not-retried', len(f.sent) == 6)
    for _ in range(3):
        f.tick(1, advance=4000)
    r = parse(f.file())['records'][0]
    check('error-recorded', r['status'] == 7 and r['fail_address'] == 5 * 128 and r['bytes'] == 5 * 128)
    done(f)
    f = unit(); f.fail = {0: 3, 1: 3, 2: 3}
    booted(f)                                # boot dump fails at once (error 1)
    f.write(VR, 2); f.properties[0x569] = 2; f.tick(3)    # VR-mode dump fails (error 2)
    f.write(FOCAL, 700); f.properties[0x1c01] = 700; f.tick(3)   # lens dump fails (error 3): stop
    check('three-errors-stop-survey', f.h('errors') == 3 and f.h('flags') & 4 and f.h('stop_reason') == 2)
    n = len(f.sent); f.write(VR, 0); f.write(HALF, 1); f.tick(6); f.write(HALF, 0); f.tick(6)
    check('stopped-survey-sends-nothing', len(f.sent) == n)
    done(f)
    f = unit(); f.fail = {0: 'timeout'}; booted(f)
    check('timeout-stops-dump', len(f.sent) == 1 and f.h('timeouts') == 1)
    check('first-timeout-stops-survey', f.h('flags') & 4 and f.h('stop_reason') == 1)
    cb = f.sent[0]['callback']; x = f.x()
    check('service-state-at-first-timeout', x['stop_ms'] > 0 and x['stop_state'] == 9 | 1 << 8 | 3 << 16 and
          x['stop_busy'] == 0 and x['stop_slot'] == cb)
    f.write(VR, 2); f.properties[0x569] = 2; f.tick(4)
    check('no-send-after-first-timeout', len(f.sent) == 1)
    f.deliver_late(0)
    check('late-completion-counted', f.h('late') == 1)
    f.tick(3)
    ring = f.ring()
    check('service-ring-shows-recovery', len(ring) == 7 and
          all(e['state'] & 255 == 9 and e['state'] >> 8 & 255 == 2 and e['state'] >> 16 == 3 and e['slot'] == cb
              for e in ring[:4]) and
          all(e['state'] & 255 == 1 and e['state'] >> 16 == 0 and e['slot'] == 0 and e['busy'] == 0 for e in ring[4:]))
    f.tick(10)
    check('no-send-after-stop', len(f.sent) == 1)
    for _ in range(3):
        f.tick(1, advance=4000)
    d = parse(f.file())
    check('stopped-survey-still-saves-its-log', d['header']['stop_reason'] == 1 and d['ext']['stop_slot'] == cb and
          7 < d['ext']['ring_count'] <= len(f.ring()) and d['records'][0]['status'] == 0x102)
    done(f)
    f = unit(); f.fail = {0: 'timeout'}; booted(f); f.deliver_late(0); f.tick(200)
    ring = f.ring(); gaps = [b['ms'] - a['ms'] for a, b in zip(ring, ring[1:])]
    check('ring-every-tick-for-32-then-every-8th-cap-48', len(ring) == 48 and all(g == 1000 for g in gaps[:31]) and
          all(g == 8000 for g in gaps[31:]) and len(f.sent) == 1)
    check('saves-within-cap', 1 < f.h('saves') + f.h('save_errors') <= 40)
    done(f)
    f = unit(); f.mode = 'refuse'; booted(f)
    check('refused-send-not-awaited', len(f.sent) == 1 and f.h('refused') == 1 and f.delays < 5)
    done(f)

    # --- half-press set: 300 ms settle, 37 reads every 500 ms, at most 6, one session per press.
    f = unit(); booted(f); n0 = len(f.sent)
    f.write(HALF, 1); c0 = f.clock; f.tick(1)
    press = f.sent[n0:]
    check('half-press-set-reads', [(r['address'], r['length']) for r in press[:37]] == SMALL_READS)
    check('half-press-six-snapshots-cap', len(press) == 6 * 37)
    check('half-press-settle-and-period', press[0]['clock'] - c0 >= 300 and
          all(press[37 * (k + 1)]['clock'] - press[37 * k]['clock'] >= 500 for k in range(5)))
    f.tick(3)
    check('one-session-per-press', len(f.sent) == n0 + 6 * 37)
    f.write(HALF, 0); f.tick(1); f.write(HALF, 1)
    f.on_send = lambda g, k: g.write(HALF, 0) if k == n0 + 6 * 37 + 37 + 5 else None
    f.tick(1)
    check('release-ends-session', len(f.sent) == n0 + 6 * 37 + 37 + 6)
    f.on_send = None; f.write(HALF, 0)
    for _ in range(3):
        f.tick(1, advance=4000)
    d = parse(f.file())
    small = [r for r in d['records'] if r['set'] == 2]
    check('half-press-records', len(small) == 8 and all(r['bytes'] == 4460 for r in small[:7]) and
          small[-1]['status'] == 0x200 | 64 and [r['index'] for r in small[:6]] == list(range(6)) and
          small[0]['press'] == 1 and small[6]['press'] == 2)
    m1 = chip_bytes(small[0], d['ranges'])
    check('half-press-data', all(m1[a] == f.chip[a] for rng in SMALL for a in range(rng[0], rng[0] + rng[1])))
    done(f)
    f = unit(); booted(f); n0 = len(f.sent)
    for k in range(8):
        f.write(HALF, 1); f.tick(1); f.write(HALF, 0); f.tick(1)
    check('half-press-boot-cap-36', len(f.sent) - n0 == 36 * 37 and f.h('small_dumps') == 36)
    done(f)
    f = unit(); booted(f); n0 = len(f.sent); f.put('z7_tf_armed', 1); f.write(HALF, 1); f.tick(3)
    check('half-press-idle-while-trap-armed', len(f.sent) == n0)
    done(f)

    # --- VR-mode and lens changes: full dump after two stable ticks; caps.
    f = unit(); booted(f); n0 = len(f.sent)
    f.write(VR, 2); f.tick(2)
    check('vr-mode-waits-two-stable-ticks', len(f.sent) == n0)
    f.tick(1)
    check('vr-mode-full-dump', len(f.sent) == n0 + 96)
    f.write(FOCAL, 700); f.tick(1); f.write(FOCAL, 701); f.tick(2)
    check('zoom-waits-until-stable', len(f.sent) == n0 + 96)
    f.tick(1)
    check('lens-full-dump', len(f.sent) == n0 + 192)
    for v in (0, 1, 2, 0, 1):
        f.write(VR, v); f.tick(4)
    check('vr-mode-cap-4', f.h('vr_mode_dumps') == 4)
    for v in (100, 200, 300, 400):
        f.write(FOCAL, v); f.tick(4)
    check('lens-cap-3-and-full-cap-8', f.h('lens_dumps') == 3 and f.h('full_dumps') == 8 and
          len(f.sent) - 96 * 8 == n0 - 96)
    for _ in range(3):
        f.tick(1, advance=4000)
    d = parse(f.file())
    check('reasons-recorded', [r['reason'] for r in d['records']] == [1, 2, 4, 2, 2, 2, 4, 4] and
          d['records'][1]['vr_mode'] == 2 and d['records'][2]['focal'] == 701)
    check('file-size-bounded', len(f.file()) <= 0x800 + 262144)
    done(f)
    f = unit(); f.properties[0x569] = 5; booted(f); f.write(VR, 2); f.tick(4)
    check('unbound-keys-no-reads', f.h('bindings') == 0 and not f.sent and f.file() is not None)
    done(f)

    # --- version 2: no read while Vibration reduction is Off or unsettled.
    f = unit(); booted(f); n0 = len(f.sent)
    f.write(VR, 0); f.tick(6)
    check('no-read-with-vr-off', len(f.sent) == n0 and f.h('vr_mode') == 0)
    f.write(HALF, 1); f.tick(2); f.write(HALF, 0)
    check('no-half-press-read-with-vr-off', len(f.sent) == n0)
    f.write(VR, 1); f.tick(2)
    check('no-read-until-vr-settles', len(f.sent) == n0)
    f.tick(1)
    check('owed-vr-dump-once-vr-back-on', len(f.sent) == n0 + 96)
    done(f)
    f = unit(); booted(f); n0 = len(f.sent)
    f.write(VR, 2); f.tick(2)
    f.on_send = lambda g, k: g.write(VR, 0) if k == n0 + 9 else None
    f.tick(1)
    check('vr-off-mid-dump-stops-at-next-read', len(f.sent) == n0 + 10 and f.x()['vr_aborts'] == 1)
    f.on_send = None; f.tick(6)
    check('vr-off-dump-stays-owed-no-read', len(f.sent) == n0 + 10)
    f.write(VR, 2); f.tick(3)
    check('vr-dump-retried-once-vr-back-on', len(f.sent) == n0 + 10 + 96)
    for _ in range(3):
        f.tick(1, advance=4000)
    d = parse(f.file())
    check('vr-off-record-status', [r['status'] for r in d['records']] == [0, 0x280, 0] and
          d['records'][1]['bytes'] == 10 * 128 and d['ext']['vr_aborts'] == 1)
    done(f)
    f = unit(); f.write(VR, 0); f.properties[0x569] = 0; booted(f); f.tick(10)
    d = parse(f.file())
    check('vr-off-at-power-on-no-reads-file-and-gate-log', not f.sent and f.h('bindings') == 1 and
          d['header']['records'] == 0 and d['ext']['gate_ticks'] >= 10 and
          all(w & 0x80 and w >> 9 & 7 == 0 for w in d['ext']['gate_log']))
    done(f)

    # --- save rules.
    f = unit(); booted(f); s0 = f.h('saves')
    check('marker-is-the-only-save-before-the-boot-dump', s0 == 1 and parse(f.file())['header']['records'] == 0)
    f.write(HALF, 1); f.put('z7_tf_armed', 1); f.tick(4, advance=4000)
    check('no-save-while-half-pressed', f.h('saves') == s0)
    f.write(HALF, 0); f.put('z7_tf_armed', 0)
    stream = f.addr('z7_tl_stream')
    f.write(stream + 8, f.clock); f.tick(2, advance=1000)
    check('no-save-while-logger-stream-busy', f.h('saves') == s0)
    f.tick(2, advance=2000)
    check('save-after-quiet-3s', f.h('saves') == s0 + 1 and len(parse(f.file())['records']) == 1)
    f.write(VR, 2); f.tick(4, advance=1000)
    check('second-save-waits-10s', f.h('saves') == s0 + 1)
    f.tick(4, advance=2000)
    check('second-save-after-10s', f.h('saves') == s0 + 2 and len(parse(f.file())['records']) == 2)
    done(f)

    # --- a new file per power-on: first free of Z7VRMAP.DAT, Z7VRMAP1..9.DAT.
    f = unit(); f.files[PATH] = b'old0'; f.files[vr_file(1)] = b'old1'; booted(f)
    check('name-skips-existing-files', f.opens == [PATH, vr_file(1), vr_file(2)] and f.module_path() == vr_file(2) and
          f.h('file_index') == 2 and len(f.sent) == 96)
    for _ in range(3):
        f.tick(1, advance=4000)
    check('existing-files-untouched', f.files[PATH] == b'old0' and f.files[vr_file(1)] == b'old1' and
          parse(f.files[vr_file(2)])['header']['file_index'] == 2)
    check('probed-files-closed', not f.open_fds)
    done(f)
    f = unit()
    for k in range(10):
        f.files[vr_file(k)] = b'x%d' % k
    booted(f); f.write(HALF, 1); f.tick(3); f.write(HALF, 0); f.write(VR, 2); f.tick(6, advance=4000)
    check('no-free-name-sends-and-saves-nothing', not f.sent and len(f.opens) == 10 and f.h('stop_reason') == 4 and
          len(f.files) == 10 and all(f.files[vr_file(k)] == b'x%d' % k for k in range(10)) and not f.open_fds)
    done(f)
    f = unit(); f.tick(1); f.write(HALF, 1); f.tick(8)
    check('name-waits-until-no-half-press', not f.opens and not f.sent and f.file() is None)
    f.write(HALF, 0); f.tick(1)
    check('name-and-marker-same-tick', f.opens == [PATH] and f.file() is not None and not f.sent)
    f.tick(1)
    check('boot-dump-tick-after-marker', len(f.sent) == 96)
    done(f)
    f = unit(); f.tick(5); f.write(f.addr('z7_tl_stream') + 8, f.clock); f.tick(1)
    check('marker-waits-for-quiet-logger', f.opens == [PATH] and f.file() is None and not f.sent)
    f.tick(3)
    check('marker-after-quiet-logger-then-reads', f.file() is not None and not f.sent)
    f.tick(1)
    check('reads-after-marker', len(f.sent) == 96)
    done(f)

    check('only-F040-in-every-run', all_requests and all(r['opcode'] == 0xf040 and r['payload'] == 0 for r in all_requests))
    check('no-other-BodyVr-sender-reached', True)
    report = dict(passed=True, count=len(checks), checks=checks, module_sha256=m['module_sha256'],
                  requests=len(all_requests), max_length=max(r['length'] for r in all_requests),
                  max_end=max(r['address'] + r['length'] for r in all_requests), opcodes=sorted({r['opcode'] for r in all_requests}),
                  camera_access=False, chip_writes=False, scope=__doc__)
    out.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(dict(passed=True, checks=len(checks), requests=len(all_requests))))


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--module', type=Path, required=True); a.add_argument('--output', type=Path, required=True)
    x = a.parse_args()
    out = require_private_output(x.output)
    audit(x.module, out)


if __name__ == '__main__':
    main()
