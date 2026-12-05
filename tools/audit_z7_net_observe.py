"""MIT. Scoped packaged Z7 network observation worker and native-field audit.

Clock and five file boundaries are supplied. Radio, physical lifecycle events,
real filesystem durability and cache coherence are not simulated. No card access.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
import audit_splash_image as native
from audit_z7_net_log import Fixture as V1Fixture, BASE, STACK, native_fields
from audit_z7_network_origins import Origins
from decode_z7_net_observe import ADDRESSES, WIDTHS, FILE_BYTES, decode
from prepare_flash_review import require_private_output

GUARDS = {0x102b2674:0xa18e2038, 0x102b42a0:0xa18e2f30, 0x102cd680:0xa18e2dbc,
          0x102ce2cc:0xa286eedc, 0x1029db80:0xa18e1dfd, 0x102e92b4:0xa1808bb0}
PATHS = [f'A:\\Z7N200{i}.DAT' for i in range(1, 5)]


class Fixture(V1Fixture):
    def __init__(self, raw, meta, packet, existing=None):
        super().__init__(raw, meta, packet)
        self.files = dict(existing or {})
        self.priors = dict(self.files)
        self.handles = {}
        self.field_reads = []
        self.file_calls = []
        self.clock_calls = 0
        self.span = 2
        self.read_error = 0
        self.create_error = 0

    def read(self, u, access, address, size, value, context):
        if not self.watch:
            return
        own = (BASE <= address and address+size <= BASE+self.m['image_bytes']+self.m['bss_bytes'] or
               STACK-0x10000 <= address and address+size <= STACK+64)
        if own:
            return
        field = any(p <= address and address+size <= p+n for p, n in zip(ADDRESSES, WIDTHS))
        guard = any(p <= address and address+size <= p+4 for p in GUARDS)
        if field:
            self.field_reads.append((address, size))
        if not (own or field or guard):
            self.reads.append((hex(address), size))

    def hook(self, u, address, size, context):
        if BASE <= address < BASE+self.m['image_bytes']:
            return
        args = [u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
        self.calls.append(hex(address))
        if address == 0x101f50cc:
            t = (self.ms + (self.span if self.clock_calls else 0)) & 0xffffffff
            self.clock_calls += 1
            u.mem_write(args[0], struct.pack('<2I', 0, t))
            self.ret(0)
            return
        if address in (0x1027bfa2, 0x1027c0da):
            path = bytes(u.mem_read(args[0], 16)).split(b'\0')[0].decode()
            assert path in PATHS and args[1] == 0
            create = address == 0x1027c0da
            self.file_calls.append(('create' if create else 'open', path))
            if not create:
                assert args[2] == 0
            if create and self.create_error:
                self.ret(self.create_error)
                return
            if self.open_error:
                self.ret(self.open_error)
                return
            if not create and path not in self.files:
                self.ret(0x80000010)
                return
            if create:
                assert path not in self.priors, 'Overwrote prior session'
                self.files[path] = b''
            fd = 7 + len(self.handles)
            self.handles[fd] = (path, create)
            self.ret(fd)
            return
        if address in (0x1027c018, 0x1027c048):
            path, create = self.handles[args[0]]
            self.file_calls.append(('write' if create else 'read', path, args[2]))
            if create:
                assert address == 0x1027c048 and args[2] == FILE_BYTES
                actual = args[2]-int(self.short)
                if not self.write_error:
                    self.files[path] = bytes(u.mem_read(args[1], actual))
                result = self.write_error
            else:
                assert address == 0x1027c018 and args[2] == 192
                actual = min(args[2], len(self.files[path]))
                u.mem_write(args[1], self.files[path][:actual])
                result = self.read_error
            u.mem_write(args[3], struct.pack('<I', actual))
            self.ret(result)
            return
        if address == 0x1027bfcc:
            path, _ = self.handles.pop(args[0])
            self.file_calls.append(('close', path))
            self.ret(self.close_error)
            return
        raise AssertionError('Unexpected external call ' + hex(address))

    def worker(self, ms):
        self.ms = ms & 0xffffffff
        self.clock_calls = 0
        self.watch = True
        try:
            self.u.ctl_flush_tb()
            return self.call(BASE+self.m['symbols']['z7_net_observe_worker'])
        finally:
            self.watch = False

    def values(self, values):
        for address, width, value in zip(ADDRESSES, WIDTHS, values):
            self.u.mem_write(address, value.to_bytes(width, 'little'))

    def header(self):
        return struct.unpack('<48I', self.u.mem_read(BASE+self.m['symbols']['z7_n2_log'], 192))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--module', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    out = require_private_output(args.output)
    out.mkdir(parents=True)
    raw = (Path(__file__).resolve().parents[1]/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == native.STOCK_SHA
    meta = json.loads((args.module/'module.json').read_text())
    packet = (args.module/'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(packet).hexdigest() == meta['module_sha256']
    assert meta['configuration']['net_observe'] and meta['configuration']['net_log']
    checks, fixtures = [], []

    def check(name, passed):
        assert passed, name
        checks.append(name)

    def fresh(existing=None):
        f = Fixture(raw, meta, packet, existing)
        f.values([0]*12)
        fixtures.append(f)
        return f

    old_stack = native.STACK
    native.STACK = STACK
    try:
        native_fields(raw, check)
        class Writers(Origins):
            def __init__(self, raw):
                super().__init__(raw)
                self.u.mem_map(STACK-0x10000, 0x20000)
            def hook(self, u, a, n, c):
                if a == 0x102afafc:
                    self.ret(0)
                    return
                super().hook(u, a, n, c)
        for value in range(5):
            f = Writers(raw)
            f.call(0x1029da68, value)
            check('native-lifecycle-byte-'+str(value), bytes(f.u.mem_read(ADDRESSES[6], 1)) == bytes([value]))
            f.call(0x1029da92, value)
            check('native-activity-byte-'+str(value), bytes(f.u.mem_read(ADDRESSES[7], 1)) == bytes([value]))
        f = Writers(raw)
        f.u.mem_write(0xa18e1da8, bytes(0x500))
        f.call(0x1029f11c, 0xa18e1da8)
        check('native-owner-phase-writer', bytes(f.u.mem_read(ADDRESSES[8], 1)) == b'\x06')
        check('native-owner-service-writer', bytes(f.u.mem_read(ADDRESSES[9], 1)) == b'\x01')
        f.call(0x1029e0c0, 0xa18e1da8, 0x100)
        check('native-owner-request-writer', bytes(f.u.mem_read(ADDRESSES[10], 1)) == b'\x02')
        f.w(0xa1808bb0, 0)
        f.call(0x102e917e, 1, 0xa2909000)
        check('native-core-terminal-latch-writer', f.r(ADDRESSES[11]) == 1)
        for address, expected in GUARDS.items():
            check('guard-binding-'+hex(address), int.from_bytes(raw[address-0x10020000:address-0x10020000+4], 'little') == expected)

        # Execute the native existence service's classification of read-open
        # results. Filesystem lookup itself is supplied, not a camera test.
        from audit_z7_network_lifetime import StopAtBoundary
        class Existence(Origins):
            def __init__(self, raw, result):
                super().__init__(raw)
                self.u.mem_map(STACK-0x10000, 0x20000)
                self.result, self.exit_path = result, None
            def hook(self, u, a, n, c):
                if a in (0x1027b964, 0x1023f086):
                    self.ret(0);return
                if a == 0x1023f082:
                    self.ret(self.result);return
                if a in (0x1027bc0a, 0x1027bdba):
                    self.exit_path = a
                    raise StopAtBoundary('native existence classification boundary')
                super().hook(u, a, n, c)
        for value, target in ((0x80000010, 0x1027bdba), (0xffffffff, 0x1027bc0a), (7, 0x1027bdba)):
            f = Existence(raw, value)
            f.u.mem_write(0xa1d6c460, bytes(0xa8))
            f.u.mem_write(0xa1d6c460+0x9c, b'\x1b')
            f.w(0xa1d6c460+0x10, 0xa2909000)
            try:
                f.call(0x1027bac0, 1)
            except StopAtBoundary:
                pass
            check('native-existence-open-classification-'+hex(value), f.exit_path == target)

        f = fresh()
        f.worker(0)
        check('no-startup-file-IO', not f.file_calls)
        f.worker(50)
        check('poll-throttle', f.header()[10] == 1)
        for t in range(100, 3100, 100):
            f.worker(t)
        sample = f.files[PATHS[0]]
        d = decode(sample)
        check('initial-and-heartbeats', d['changes'] == 1 and d['events'] == 4)
        check('first-session-layout-and-CRC', d['session'] == 1 and d['record_bytes'] == 76)
        check('actual-time-span-and-poll-gap', d['entries'][-1]['read_span_ms'] == 2 and d['entries'][-1]['gap_ms'] == 100)
        saves = f.header()[18]
        for t in range(3100, 14100, 100):
            f.worker(t)
        check('RAM-heartbeats-do-not-save', f.header()[18] == saves)
        values = [2, 2, 3, 2, 1, 0x0301a8c0, 4, 3, 6, 3, 2, 1]
        f.values(values)
        f.worker(14100)
        f.worker(17100)
        d = decode(f.files[PATHS[0]])
        check('all-twelve-fields-and-IPv4', list(d['entries'][-1]['raw'].values()) == values and d['entries'][-1]['decoded']['pc_ipv4'] == '192.168.1.3')
        check('actual-worker-gap-in-RAM', f.header()[17] == 3000)
        f.values([1]+values[1:])
        f.worker(27100)
        d = decode(f.files[PATHS[0]])
        check('actual-worker-gap-flag', any(r['begin_ms'] == 17100 and r['gap_ms'] == 3000 and r['flags'] & 8 for r in d['entries']))
        check('latch-not-decoded-as-epoch', 'not an auxiliary epoch' in d['metadata'][-1]['interpretation'])

        f = fresh()
        f.worker(100000)
        check('late-module-load-still-defers-startup-file-IO', not f.file_calls)
        f.worker(103000)
        check('late-module-load-saves-after-quiet-period', f.header()[18] == 1)

        sessions = {}
        for slot in range(1, 5):
            f = fresh(sessions)
            f.worker(0)
            f.worker(3000)
            check('session-slot-'+str(slot), decode(f.files[PATHS[slot-1]])['session'] == slot and all(f.files[k] == v for k, v in sessions.items()))
            sessions = dict(f.files)
        f = fresh(sessions)
        f.worker(0)
        f.worker(3000)
        f.worker(20000)
        check('full-slots-refuse-and-scan-only-once', f.header()[20] == 8 and f.files == sessions and sum(c[0] == 'open' for c in f.file_calls) == 4)
        for bad in (b'', sample[:30], bytes(len(sample))):
            f = fresh({PATHS[0]: bad})
            f.worker(0)
            f.worker(3000)
            check('occupied-invalid-slot-never-truncated-'+str(len(bad)), f.files == f.priors and f.header()[20] in (2, 4))
        f = fresh()
        f.open_error = 0xffffffff
        f.worker(0)
        f.worker(3000)
        f.worker(13000)
        check('ambiguous-open-error-refuses-creation', f.header()[20] == 2 and not f.files and len(f.file_calls) == 1)
        f = fresh()
        f.create_error = 0xffffffff
        f.worker(0)
        f.worker(3000)
        f.worker(13000)
        check('create-error-refuses-further-file-attempts', f.header()[20] == 2 and f.header()[19] == 1 and not f.files and len(f.file_calls) == 2)
        f = fresh({PATHS[0]: sample})
        f.read_error = 1
        f.worker(0)
        f.worker(3000)
        check('header-read-error-refuses', f.header()[20] == 2 and f.files == f.priors)
        for failure in ('write_error', 'short', 'close_error'):
            f = fresh()
            setattr(f, failure, True if failure == 'short' else 1)
            f.worker(0)
            f.worker(3000)
            check(failure+'-counted', f.header()[19] == 1 and f.header()[18] == 0)
            setattr(f, failure, 0)
            f.worker(4000)
            check(failure+'-no-early-retry', f.header()[19] == 1)
            f.worker(13000)
            check(failure+'-retry-or-safe-stop', f.header()[18] == (0 if failure == 'close_error' else 1))

        f = fresh()
        for i in range(600):
            f.values([i % 3, 0, 0, 0, 0, i]+[0]*6)
            f.worker(i*100)
        f.worker(70000)
        d = decode(f.files[PATHS[0]])
        check('first-32-changes-pinned', [r['seq'] for r in d['entries'][:32]] == list(range(32)))
        check('last-224-and-lost-middle', [r['seq'] for r in d['entries'][-224:]] == list(range(d['events']-224, d['events'])) and d['dropped'] > 0)
        (out/'overflow.dat').write_bytes(f.files[PATHS[0]])
        f = fresh()
        for i in range(60):
            f.values([i % 3]+[0]*11)
            f.worker(i*10000)
        check('forty-save-attempt-cap', f.header()[18]+f.header()[19] == 40)
        f = fresh()
        f.write_error = 1
        for i in range(60):
            f.worker(i*10000)
        check('forty-write-error-cap', f.header()[19] == 40)
        f = fresh()
        f.worker(0xfffffff0)
        f.values([1]+[0]*11)
        f.worker(100)
        check('clock-wrap', f.header()[8] == 2 and f.header()[17] == 116)
        for address in GUARDS:
            f = fresh()
            f.u.mem_write(address, bytes(4))
            f.worker(0)
            f.worker(3000)
            check('guard-refuses-field-reads-'+hex(address), not f.field_reads and decode(f.files[PATHS[0]])['reason'] == 1)
        check('all-worker-stores-module-or-stack', not any(f.trace for f in fixtures))
        check('all-worker-reads-whitelisted', not any(f.reads for f in fixtures))
        allowed = {'0x101f50cc','0x1027bfa2','0x1027c018','0x1027c0da','0x1027c048','0x1027bfcc'}
        check('only-clock-and-five-file-boundaries', all(set(f.calls) <= allowed for f in fixtures))
        (out/'sample.dat').write_bytes(sample)
        (out/'decoded.json').write_text(json.dumps(decode(sample), indent=2)+'\n')
        (out/'result.json').write_text(json.dumps(dict(passed=True, count=len(checks), checks=checks,
            module_sha256=meta['module_sha256'], scope=__doc__, camera_access=False,
            supplied=['clock', 'file open/read/create/write/close', 'native writer service boundaries']), indent=2)+'\n')
        print(json.dumps(dict(passed=True, count=len(checks))))
    finally:
        native.STACK = old_stack


if __name__ == '__main__':
    main()
