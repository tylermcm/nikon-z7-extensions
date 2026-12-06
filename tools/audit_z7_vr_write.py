"""VR write test 1 (plugins/vr_write_test.h) in the VR survey build: offline audit (MIT).

Runs the compiled module (--vr-write) on the real stock C 3.80 MAIN image
under Unicorn with the survey's fixture (audit_z7_vr_survey.SurveyUnit):
Nikon's BodyVr send is supplied, and a modeled stabilizer chip answers F040
reads and applies F041 writes when they complete. The chip model is this
camera's survey 1 boot dump (block A = Nikon's ROM table, block B = this
unit's calibration); the descriptor table is the one survey 2 copied.

Checks: nothing is written before about 20 s, before the survey's boot dump,
or unless block A is Nikon's table, the descriptor says F1 sub 0, the field
reads Nikon's bytes and A:\\Z7VRWR.DAT did not exist and was created first;
only F040 and F041; every F041 is chip 0x005E, 2 bytes, value 100 or 50, with
the chip's own 0x0060..0x0065 as the other payload bytes; one request at a
time, only while Nikon's service is idle; the order no-op, A+B check, 50, A+B
check, 30 s hold with field checks, 100, A+B check, full dump; the chip ends
as it started; failures (misdirected write, device error, timeout, refusals,
rewrite during the hold, half-press, VR Off) end with the undo or with no
request at all; at most 12 writes; result and survey files decode. No
camera, card or chip access.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

from audit_z7_vr_survey import DESC, FULL, HALF, SERVICE, SLOT, VR, SurveyUnit
from decode_z7_vr_survey import chip_bytes, parse
from decode_z7_vr_write import parse as parse_result
from prepare_flash_review import ROOT, require_private_output

DELAY, RESULT, EVENT, CREATE = 0x1017081e, 0xa2970400, 0x042f0021, 0x1027c0da
WRITE_PATH = 'A:' + chr(92) + 'Z7VRWR.DAT'
RESEARCH = ROOT / '.private/research/20261205-ibis-stops'
CHIP = (RESEARCH / 'vr-survey-log-01/dec-Z7VRMAP1/rec000_boot_full.bin').read_bytes()
DESC_TABLE = (RESEARCH / 'vr-survey-log-02/Z7VRMAP2.DAT').read_bytes()[0x100:0x204]
A_DEFAULT = (RESEARCH / 'data/vr_paramA_default.bin').read_bytes()[:0xb00]
assert len(CHIP) == 0x3000 and CHIP[:0xb00] == A_DEFAULT and DESC_TABLE[0xa8:0xac] == b'\x00\xf1\xf1\x00'
FIELD = [(0x58, 16)]
AB = [(a, min(128, e - a)) for s, n in ((0, 0xb00), (0x2000, 0x100)) for e in (s + n,) for a in range(s, e, 128)]
FULL_READS = [(a, 128) for a in range(0, 0x3000, 128)]


class WriteUnit(SurveyUnit):
    def __init__(self, raw, m, p, chip=CHIP, desc=DESC_TABLE):
        self.misdirect = 0; self.creates = []; self.payloads = {}
        super().__init__(raw, m, p)
        self.chip = bytearray(chip)
        self.u.mem_write(DESC, bytes(desc))

    def hook(self, u, a, size, c):
        if a == CREATE:
            path = bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0), 64)).split(b'\0')[0].decode()
            self.creates.append((path, len(self.sent)))
        if a == 0x100f1f9e:
            req = u.reg_read(UC_ARM_REG_R0)
            w = struct.unpack('<HH9I', bytes(u.mem_read(req, 40)))
            if w[0] == 0xf041:
                self.payloads[len(self.sent)] = bytes(u.mem_read(w[8], 8))
        if a == DELAY and self.pending is not None and self.pending[0]['opcode'] == 0xf041:
            self.delays += 1
            self.clock += max(1, u.reg_read(UC_ARM_REG_R0))
            r, status = self.pending; self.pending = None
            if not status:
                k = self.sent.index(r)
                at = r['address'] + self.misdirect
                self.chip[at:at + r['length']] = self.payloads[k][:r['length']]
            u.mem_write(RESULT, bytes([status]) + bytes(15))
            u.mem_write(SLOT, bytes(4)); self.write(SERVICE, 1)
            u.reg_write(UC_ARM_REG_R0, EVENT); u.reg_write(UC_ARM_REG_R1, RESULT)
            u.reg_write(UC_ARM_REG_PC, r['callback'])
            return
        super().hook(u, a, size, c)

    def result(self):
        return parse_result(bytes(self.u.mem_read(self.addr('z7_vrw_result'), 0x400)))

    def state(self):
        return self.get('z7_vrw_state')

    def writes(self):
        return [(k, r) for k, r in enumerate(self.sent) if r['opcode'] == 0xf041]

    def values(self):
        return [self.payloads[k][0] | self.payloads[k][1] << 8 for k, _ in self.writes()]

    def run(self, ticks=90, until_done=True):
        for _ in range(ticks):
            self.tick(1)
            if until_done and self.state() == 4:
                break


def audit(module, out):
    m = json.loads((module / 'module.json').read_text()); p = (module / 'Z7APP.BIN').read_bytes()
    raw = (ROOT / '.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    assert hashlib.sha256(p).hexdigest() == m['module_sha256'] and m['configuration'].get('vr_write')
    assert m['configuration'].get('vr_survey')
    checks, every = [], []

    def check(n, ok):
        assert ok, n
        checks.append(n)

    def unit(**kw):
        f = WriteUnit(raw, m, p, **kw)
        f.prepare()
        return f

    def done(f):
        every.extend(f.sent)
        check('%d-only-f040-f041' % len(checks), all(r['opcode'] in (0xf040, 0xf041) for r in f.sent))
        for k, r in f.writes():
            pl = f.payloads[k]
            ok = r['address'] == 0x5e and r['length'] == 2 and pl[:2] in (b'\x64\x00', b'\x32\x00')
            check('%d-write-%d-is-0x005e-2-bytes-100-or-50' % (len(checks), k), ok)
        check('%d-one-request-at-a-time' % len(checks), not f.outstanding_violation)
        check('%d-sent-only-while-idle' % len(checks), f.not_idle_sends == 0)
        check('%d-at-most-12-writes' % len(checks), len(f.writes()) <= 12)
        return f

    def seq(f, start=0):
        return [(r['opcode'], r['address'], r['length']) for r in f.sent[start:]]

    # --- 1. the full pass.
    f = unit()
    f.run(19, until_done=False)
    check('nothing-written-before-20s', not f.writes() and f.state() == 0)
    check('boot-dump-first', seq(f) == [(0xf040, a, n) for a, n in FULL_READS])
    f.run()
    res = f.result()
    w = f.writes()
    check('three-writes-100-50-100', f.values() == [100, 50, 100] and res['writes'] == 3)
    check('payload-tail-is-chip-0060-0065', all(f.payloads[k][2:] == CHIP[0x60:0x66] for k, _ in w))
    first = w[0][0]
    check('field-read-just-before-first-write', seq(f)[first - 1] == (0xf040, 0x58, 16))
    creates = [k for path, k in f.creates if path == WRITE_PATH]
    check('result-file-created-before-first-write', creates and creates[0] <= first)
    after = lambda k: [(a, n) for _, a, n in seq(f)[k + 1:k + 1 + len(AB)]]
    check('a-b-check-after-each-write', all(after(k) == AB for k, _ in w))
    hold = [r for r in f.sent[w[1][0] + 1 + len(AB):w[2][0]] if r['opcode'] == 0xf040]
    check('hold-field-checks', len(hold) >= 12 and all((r['address'], r['length']) == (0x58, 16) for r in hold))
    gap = f.sent[w[2][0]]['clock'] - f.sent[w[1][0]]['clock']
    check('hold-about-30s', 30000 <= gap <= 33000)
    check('final-full-dump-last', [(a, n) for _, a, n in seq(f)[w[2][0] + 1 + len(AB):]] == FULL_READS)
    check('chip-ends-as-it-started', bytes(f.chip) == CHIP)
    check('result-completed', res['stop'] == 1 and res['state'] == 4 and res['flags'] == 63 and res['undo_tries'] == 1
          and res['hold_bad'] == 0 and res['hold_checks'] == len(hold) and res['a_crc'] == 0x04fa93e9)
    check('result-snapshots', res['before'] == CHIP[0x58:0x68] and res['after_noop'] == CHIP[0x58:0x68] and
          res['after_test'] == CHIP[0x58:0x5e] + b'\x32\x00' + CHIP[0x60:0x68] and res['after_undo'] == CHIP[0x58:0x68])
    check('result-descriptor-entries', res['desc_write'] == DESC_TABLE[0xa8:0xb4] and res['desc_read'] == DESC_TABLE[0xe4:0xf0])
    card = parse_result(f.files[WRITE_PATH])
    check('result-file-on-card-final', card['stop'] == 1 and card['flags'] == 63 and card['saves'] >= 1)
    f.tick(15, advance=2000)
    d = parse(f.files[f.module_path()])
    recs = [r for r in d['records'] if r['reason'] == 5]
    check('survey-file-holds-write-records', [r['set'] for r in recs][:1] == [4] and
          sum(r['set'] == 3 for r in recs) == 3 and recs[-1]['set'] == 1 and all(r['status'] == 0 for r in recs))
    t = [r for r in recs if r['set'] == 3][1]
    check('survey-record-shows-50', chip_bytes(t, d['ranges'])[0x5e] == 0x32)
    n = len(f.sent); f.run(20, until_done=False)
    check('never-again-this-power-on', not any(r['opcode'] == 0xf041 for r in f.sent[n:]))
    files = dict(f.files)
    done(f)

    # --- 2. the next power-on with Z7VRWR.DAT on the card: reads only.
    f = unit(); f.files.update(files); f.run(60)
    check('ran-before-no-write', not f.writes() and f.result()['stop'] == 2 and
          not any(path == WRITE_PATH for path, _ in f.creates))
    done(f)

    # --- 3. preconditions that stop before any write and any result file.
    for name, chip, desc, stop in (
            ('a-not-nikon', CHIP[:0x100] + bytes([CHIP[0x100] ^ 1]) + CHIP[0x101:], DESC_TABLE, 3),
            ('descriptor-sub-1', CHIP, DESC_TABLE[:0xab] + b'\x01' + DESC_TABLE[0xac:], 4),
            ('read-entry-wrong', CHIP, DESC_TABLE[:0xe6] + b'\xf1' + DESC_TABLE[0xe7:], 4)):
        f = unit(chip=chip, desc=desc); f.run(60)
        check(name + '-no-write', not f.writes() and f.result()['stop'] == stop and
              not any(path == WRITE_PATH for path, _ in f.creates) and WRITE_PATH not in f.opens)
        done(f)
    f = unit(); f.run(19, until_done=False); f.chip[0x60] ^= 1; f.run(60)
    check('field-changed-after-boot-no-write', not f.writes() and f.result()['stop'] == 5 and WRITE_PATH not in f.files)
    done(f)
    f = unit(); f.write(SERVICE, 9); f.run(60, until_done=False)
    check('busy-service-nothing', not f.sent)
    done(f)
    f = unit(); f.run(19, until_done=False); f.write(VR, 0); f.run(30, until_done=False)
    check('vr-off-no-write', not f.writes())
    f.write(VR, 1); f.run(80)
    check('vr-normal-again-runs', f.values() == [100, 50, 100] and f.result()['stop'] == 1)
    done(f)

    # --- 4. a misdirected no-op write is caught before 50 is sent.
    f = unit(); f.misdirect = 0x100; f.run(60)
    check('misdirected-noop-stops', f.values() == [100] and f.result()['stop'] == 10)
    done(f)

    # --- 5. device error on the test write: undo, then the final dump.
    f = unit(); f.on_send = lambda g, k: g.fail.__setitem__(k, 5) if g.sent[k]['opcode'] == 0xf041 and \
        len(g.writes()) == 2 else None
    f.run(80)
    res = f.result()
    check('test-write-error-undone', f.values() == [100, 50, 100] and res['stop'] == 11 and res['flags'] & 16 and
          bytes(f.chip) == CHIP)
    done(f)

    # --- 6. timeout on the test write: no request after it, undo owed.
    def timeout_test_write(g, k):
        if g.sent[k]['opcode'] == 0xf041 and len(g.writes()) == 2:
            g.fail[k] = 'timeout'
            g.chip[0x5e] = 0x32          # worst case: the chip applied it
    f = unit(); f.on_send = timeout_test_write; f.run(80)
    k2 = f.writes()[1][0]
    res = f.result()
    check('timeout-stops-all-requests', len(f.sent) == k2 + 1 and res['stop'] == 14 and res['state'] == 4 and
          f.h('stop_reason') == 1)
    check('timeout-result-saved', parse_result(f.files[WRITE_PATH])['stop'] == 14)
    done(f)

    # --- 7. the chip rewrites the value during the hold.
    def rewrite(g, k):
        r = g.sent[k]
        if r['opcode'] == 0xf040 and (r['address'], r['length']) == (0x58, 16) and len(g.writes()) == 2:
            g.hold_reads = getattr(g, 'hold_reads', 0) + 1
            if g.hold_reads == 3:
                g.chip[0x5e] = 0x64
    f = unit(); f.on_send = rewrite; f.run(80)
    res = f.result()
    check('rewrite-during-hold-undone', res['stop'] == 13 and res['hold_bad'] == 1 and f.values() == [100, 50, 100]
          and res['flags'] & 16 and bytes(f.chip) == CHIP)
    done(f)

    # --- 8. half-press during the hold: nothing sent while pressed, undo after.
    f = unit(); f.run(19, until_done=False)
    for _ in range(30):
        f.tick(1)
        if len(f.writes()) == 2:
            break
    f.tick(3); f.write(HALF, 1); n = len(f.sent); f.tick(8)
    check('half-press-holds-everything', len(f.sent) == n)
    f.write(HALF, 0); f.run(80)
    check('half-press-then-undo', f.values() == [100, 50, 100] and f.result()['stop'] == 1 and bytes(f.chip) == CHIP)
    done(f)

    # --- 9. VR Off from mid-hold past 30 s: undo waits for Normal.
    f = unit(); f.run(19, until_done=False)
    for _ in range(30):
        f.tick(1)
        if len(f.writes()) == 2:
            break
    f.tick(5); f.write(VR, 0); n = len(f.sent); f.tick(40)
    check('vr-off-holds-undo', len(f.sent) == n and f.state() == 2)
    f.write(VR, 1); f.run(80)
    check('vr-normal-then-undo', f.values() == [100, 50, 100] and f.result()['stop'] == 1 and bytes(f.chip) == CHIP)
    done(f)

    # --- 10. undo refused every time: 10 tries, then stop.
    f = unit(); f.on_send = lambda g, k: g.fail.__setitem__(k, 'refuse') if g.sent[k]['opcode'] == 0xf041 and \
        len(g.writes()) >= 3 else None
    f.run(120)
    res = f.result()
    check('undo-refused-ten-tries', f.values() == [100, 50] + [100] * 10 and res['stop'] == 14 and res['undo_tries'] == 10)
    done(f)

    # --- 11. half-press after the no-op write: 50 is never sent.
    f = unit(); f.on_send = lambda g, k: g.write(HALF, 1) if g.sent[k]['opcode'] == 0xf041 else None
    f.run(80)
    check('gate-mid-sequence-no-test-value', f.values() == [100] and f.result()['stop'] == 16)
    done(f)

    # --- 12. a full press holds the start.
    f = unit(); f.run(19, until_done=False); f.write(FULL, 1); f.run(20, until_done=False)
    check('full-press-holds-start', not f.writes())
    done(f)

    check('all-runs-only-f040-f041', all(r['opcode'] in (0xf040, 0xf041) for r in every))
    check('all-writes-0x005e-2-bytes', all(r['address'] == 0x5e and r['length'] == 2 for r in every if r['opcode'] == 0xf041))
    summary = dict(module_sha256=m['module_sha256'], passed=True, count=len(checks), checks=checks,
                   requests=len(every), writes=sum(r['opcode'] == 0xf041 for r in every),
                   opcodes=sorted({r['opcode'] for r in every}))
    out = require_private_output(out); out.mkdir(parents=True)
    (out / 'audit.json').write_text(json.dumps(summary, indent=1) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in summary.items() if k != 'checks'}))


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('module', type=Path)
    a.add_argument('--output', type=Path, required=True)
    x = a.parse_args()
    audit(x.module, x.output)


if __name__ == '__main__':
    main()
