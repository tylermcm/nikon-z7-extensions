"""Offline Z7 C 3.80 screenshot DCF entry-shape probes (MIT).

Executes stock allocator entry 0x1031E546 and finalizer 0x1026FADC.
Card context lookup, DCF core, mutexes, file completion/release and notification
consumer are supplied boundaries. This does NOT execute actual allocation,
file I/O, rollback, metadata parsing or the playback index consumer.
No camera/card access; no firmware bytes appear in the report.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP
from audit_splash_image import NativePNG, STOCK_SHA, MEM, STACK
from prepare_flash_review import require_private_output

OK = 0x04390080
ID = (114 << 19) | (203 << 5)
FLAGS, DATE, SPEC, RESULT, OBJECT = (MEM + x for x in (0, 64, 128, 256, 512))

class DCFFixture(NativePNG):
    def __init__(self, raw, core_result=OK, close_result=OK, flush_result=OK):
        super().__init__(raw)
        self.events = []
        self.core_result, self.close_result, self.flush_result = core_result, close_result, flush_result
        self.u.mem_write(SPEC, struct.pack('<10I', 1, 0, 0, 0, 12345, 0, 0, 0, 0, 0))
        self.u.mem_write(RESULT, bytes(64))

    def words(self, addr, count):
        return list(struct.unpack('<' + 'I' * count, self.u.mem_read(addr, count * 4)))

    def hook(self, u, address, size, context):
        args = [u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
        sp = u.reg_read(UC_ARM_REG_SP)
        if address == 0x1031fcb0:
            self.events.append(('context', args[0])); self.ret(MEM + 1024)
        elif address in (0x10262fb2, 0x10262ffa):
            self.events.append(('lock' if address == 0x10262fb2 else 'unlock',)); self.ret(0)
        elif address == 0x10251dbe:
            self.events.append(('snapshot', args[0])); u.mem_write(args[1], bytes(124)); self.ret(OK)
        elif address == 0x1031d4a6:
            # Entry + downstream ID constructor execute; simulate only allocation core.
            _, result = self.words(sp, 2)
            self.events.append(('core', args[0], args[1], args[2], args[3], self.words(result, 5)))
            u.mem_write(result + 8, struct.pack('<I', ID)); self.ret(self.core_result)
        elif address == 0x1031d638:
            self.events.append(('publish-reservation', args[0], self.words(args[1], 5))); self.ret(0)
        elif address == 0x103f7b98:
            self.events.append(('abort-object', args[0])); self.ret(0)
        elif address == 0x103f7e32:
            self.events.append(('finish-object', args[0], args[2], args[3])); self.ret(self.close_result)
        elif address == 0x103f7a4c:
            self.events.append(('release', args[0])); self.ret(0)
        elif address == 0x1031f0ee:
            self.events.append(('flush-policy', args[0])); self.ret(0)
        elif address == 0x103f7efc:
            self.events.append(('flush', args[0])); self.ret(self.flush_result)
        elif address == 0x1027f8cc:
            self.events.append(('notice', args[0], self.words(args[1], 3))); self.ret(0)
        else:
            super().hook(u, address, size, context)

    def reserve(self, flags=FLAGS, date=DATE):
        self.u.mem_write(STACK, struct.pack('<2I', SPEC, RESULT))
        return self.call(0x1031e546, 0, 2, flags, date)

    def finalize(self, status=0, low=12345, high=0, identity=ID):
        self.u.mem_write(STACK, struct.pack('<I', status))
        return self.call(0x1026fadc, OBJECT, identity, low, high)


def audit(raw):
    assert hashlib.sha256(raw).hexdigest() == STOCK_SHA
    checks = []
    def check(name, ok):
        checks.append(dict(name=name, passed=bool(ok)))
        if not ok: raise AssertionError(name)
    f = DCFFixture(raw)
    check('allocator-entry-success', f.reserve() == OK)
    check('allocator-lock-core-unlock-publication-order', [e[0] for e in f.events] == ['context', 'lock', 'snapshot', 'core', 'unlock', 'publish-reservation'])
    core = next(e for e in f.events if e[0] == 'core')
    check('allocator-six-arguments-operation-two', core[1:5] == (2, FLAGS, DATE, SPEC))
    check('allocator-initial-result-shape', core[5] == [1, 1, 0, 0, 0])
    check('allocator-success-result-id-at-plus-eight', f.words(RESULT, 5) == [1, 1, ID, 0, 0])
    for label, flags, date in [('null-flags', 0, DATE), ('null-date', FLAGS, 0)]:
        f = DCFFixture(raw); r = f.reserve(flags, date)
        check('allocator-' + label + '-refuses-before-lock', r != OK and not f.events)
    f = DCFFixture(raw, core_result=OK + 9)
    check('allocator-core-error-propagated', f.reserve() == OK + 9)
    check('allocator-core-error-unlocks-no-publication', [e[0] for e in f.events][-2:] == ['core', 'unlock'])
    f = DCFFixture(raw)
    check('finalizer-five-argument-success', f.finalize(high=1) == 0)
    check('finalizer-size-is-64-bit-register-pair', ('finish-object', OBJECT, 12345, 1) in f.events)
    check('finalizer-releases-before-notice', [e[0] for e in f.events] == ['finish-object', 'release', 'flush-policy', 'flush', 'notice'])
    check('finalizer-jpeg-notice-three-words', f.events[-1] == ('notice', 0x041e0002, [ID, 1, 0]))
    f = DCFFixture(raw)
    check('finalizer-kind-three-notice-flags', f.finalize(identity=ID | 3) == 0 and f.events[-1] == ('notice', 0x041e0002, [ID | 3, 0, 0]))
    f = DCFFixture(raw)
    check('finalizer-error-aborts-releases-no-notice', f.finalize(status=3) == 3 and [e[0] for e in f.events] == ['abort-object', 'finish-object', 'release', 'flush-policy', 'flush'])
    f = DCFFixture(raw, close_result=OK + 9)
    check('finalizer-close-error-suppresses-notice', f.finalize() == 3 and not any(e[0] == 'notice' for e in f.events))
    f = DCFFixture(raw, flush_result=OK + 9)
    check('finalizer-flush-error-suppresses-notice', f.finalize() == 3 and not any(e[0] == 'notice' for e in f.events))
    return checks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stock-main', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    checks = audit(a.stock_main.read_bytes())
    out = require_private_output(a.output); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(passed=True, checks=checks, count=len(checks), stock_sha256=STOCK_SHA, camera_access=False, card_written=False, scope=__doc__), indent=2) + '\n', encoding='utf-8')
    print(f'PASS {len(checks)} stock DCF entry-shape checks')

if __name__ == '__main__':
    main()
