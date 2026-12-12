"""Offline Z7 C 3.80 screenshot DCF entry-shape probes (MIT).

Executes stock allocator entry, ordinary JPEG saver, open/write/finish methods,
finalizer, abort/rollback wrappers, invalidate/refresh and completion consumer.
Card/map data, filesystem, state storage, metadata parser and index storage
are supplied boundaries. No actual allocation, physical I/O or JPEG parsing.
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


class SaveFixture(NativePNG):
    """Stock normal JPEG saver, object methods and dispatcher; FS/state boundaries."""
    def __init__(self, raw, fail=None, short=False):
        super().__init__(raw); self.events=[]; self.fail=fail; self.short=short; self.valid=0
        self.u.mem_map(0xa2800000,0x100000)
        self.u.mem_write(SPEC,struct.pack('<6I',ID,0,0,0,100,0))
        self.u.mem_write(OBJECT,struct.pack('<IHHI',MEM+4096,0,0,17))
        self.u.mem_write(OBJECT+0x68,b'\x03')
        self.u.mem_write(MEM+4096,b'A:\\DCIM\\114NCZ_7\\DSC_0203.JPG\0')
        self.u.mem_write(MEM+8192,bytes(range(100)))
        self.u.mem_write(0xa18d2750,struct.pack('<I',0x104db211))
    def hook(self,u,address,size,context):
        a=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        sp=u.reg_read(UC_ARM_REG_SP)
        if address==0x104db210 and a[0]!=0x041e0002: self.ret(0)
        elif address in (0x10270ece,0x10270ed4): self.ret(0)
        elif address==0x1031f05e: self.ret(OK)
        elif address==0x1016fef2: self.ret(1)
        elif address==0x103f7dee: self.ret(0)
        elif address==0x1026b6f6: self.ret(0)
        elif address==0x103f7d6c: self.events.append(('lookup',a[0])); self.ret(OBJECT)
        elif address==0x103f706c: self.ret(MEM+4096)
        elif address==0x10260cc0: self.ret(0x20)
        elif address in (0x1027bfa2,0x1027c364):
            self.events.append(('open',a[0],a[1])); self.ret(0x80000002 if self.fail=='open' else 17)
        elif address==0x1031eaa4: self.ret(OK+9)  # no cluster padding
        elif address==0x1026f700: self.ret(0)
        elif address==0x1026f6ae:
            u.mem_write(a[3],struct.pack('<3I',MEM+8192,100,0)); self.ret(0)
        elif address==0x101e9f38: self.ret(0)
        elif address==0x1027c3a2:
            self.events.append(('write',a[0],a[1],a[2],bytes(u.mem_read(a[1],a[2])).hex()))
            u.mem_write(a[3],struct.pack('<I',a[2]-1 if self.short else a[2]))
            self.ret(0x80000002 if self.fail=='write' else 0)
        elif address==0x1027c3dc: self.events.append(('close',a[0])); self.ret(0)
        elif address==0x103f7724: self.events.append(('finish-state',a[1],a[2],a[3])); self.ret(OK)
        elif address==0x103f7a4c: self.events.append(('release',a[0])); self.ret(0)
        elif address==0x103f7b98: self.events.append(('abort',a[0])); self.ret(0)
        elif address==0x1031f0ee: self.ret(0)
        elif address==0x103f7efc: self.events.append(('flush',a[0])); self.ret(OK+9 if self.fail=='flush' else OK)
        elif address==0x10309938: self.ret(3)
        elif address==0x104db182: self.ret(1)
        elif address==0x104db594: self.ret(MEM+12288)
        elif address==0x102748e8:
            self.events.append(('index',a[1],a[2],a[3],struct.unpack('<I',u.mem_read(sp,4))[0])); self.ret(0x042a0080)
        elif address==0x1031fa20: self.ret(0)
        elif address==0x10260d80: self.ret(self.valid)
        elif address==0x10260d92: self.valid=0; self.events.append(('invalidate',)); self.ret(0)
        elif address==0x10260dd4: self.ret(0)
        elif address==0x1035fcd4: self.ret(0)
        elif address==0x1033972c: self.ret(MEM+16384)
        elif address==0x10170a80: u.mem_write(a[0],bytes(a[1])); self.ret(a[0])
        elif address==0x1032475c: self.events.append(('parse',a[1])); self.valid=1; self.ret(1)
        elif address==0x10339730: self.ret(0)
        else: super().hook(u,address,size,context)


class CleanupFixture(NativePNG):
    def __init__(self,raw,state=3,remove_ok=True):
        super().__init__(raw);self.events=[];self.remove_ok=remove_ok
        self.u.mem_write(OBJECT+0x68,bytes([state]))
    def hook(self,u,address,size,context):
        a=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        if address in (0x10270ece,0x10270ed4): self.ret(0)
        elif address==0x103f7150:
            state=u.mem_read(OBJECT+0x68,1)[0]
            u.mem_write(a[1],struct.pack('<I',OK+8 if state==5 else OK));self.ret(OBJECT)
        elif address==0x10260ab6: self.ret(0)
        elif address==0x103f7a76:
            self.events.append(('remove-file',))
            if self.remove_ok:u.mem_write(OBJECT+0x68,b'\x05')
            self.ret(OK if self.remove_ok else OK+9)
        elif address==0x103f7a4c:self.events.append(('release',));self.ret(0)
        elif address==0x1031fcb0:self.ret(MEM+1024)
        elif address==0x1025247c:self.events.append(('rollback-map',a[1]));self.ret(OK)
        elif address in (0x10262fb2,0x10262ffa,0x1031cf32,0x10254960,0x102627d6):self.ret(0)
        elif address==0x10252f80:self.ret(1)
        else:super().hook(u,address,size,context)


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
    f=SaveFixture(raw)
    check('normal-native-jpeg-saver-completes',f.call(0x1026f79e,0,0,SPEC)==0)
    check('native-save-order-open-raw-write-close-release-flush-index', [e[0] for e in f.events]==['lookup','open','write','close','finish-state','release','flush','index'])
    write=next(e for e in f.events if e[0]=='write')
    check('z7-write-takes-raw-pointer-not-z72-request',write[1:4]==(17,MEM+8192,100) and write[4]==bytes(range(100)).hex())
    check('native-index-gets-id-and-flags',f.events[-1]==('index',0,ID,1,0))
    for failure in ('open','write','flush'):
        f=SaveFixture(raw,fail=failure);r=f.call(0x1026f79e,0,0,SPEC)
        check('normal-saver-'+failure+'-error-no-index',r==3 and not any(e[0]=='index' for e in f.events))
        check('normal-saver-'+failure+'-releases-object-once',sum(e[0]=='release' for e in f.events)==1)
        if failure!='flush': check('normal-saver-'+failure+'-aborts-id',('abort',ID) in f.events)
    f=SaveFixture(raw,short=True)
    check('native-writer-short-success-is-not-detected',f.call(0x1026f79e,0,0,SPEC)==0)
    check('native-position-uses-actual-short-count',struct.unpack('<I',f.u.mem_read(OBJECT+0x10,4))[0]==99)
    # The custom writer must reject actual != requested, unlike the stock part loop.
    f=SaveFixture(raw);f.valid=1
    check('invalidate-native-object-entry',f.call(0x103f815a,OBJECT)==0 and f.valid==0)
    check('refresh-executes-parser-before-return',f.call(0x1035fe92,ID)==1 and ('parse',ID) in f.events)
    f.events=[]
    check('refresh-cached-metadata-does-not-parse-again',f.call(0x1035fe92,ID)==1 and not any(e[0]=='parse' for e in f.events))
    for state,ok,expected in [(5,True,['rollback-map','release']),(3,True,['remove-file','rollback-map','release']),(3,False,['remove-file','release'])]:
        f=CleanupFixture(raw,state,ok);f.call(0x103f7b98,ID)
        check('native-abort-state%d-remove%d-ownership'%(state,ok),[e[0] for e in f.events]==expected)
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
