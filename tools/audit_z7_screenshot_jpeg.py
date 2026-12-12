"""Compiled screenshot JPEG storage audit support (MIT). No camera or card."""
import struct
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_PC
ID=(114<<19)|(203<<5)
AREA=0xa5000000
PATH='A:'+chr(92)+'DCIM'+chr(92)+'114NCZ_7'+chr(92)+'DSC_0203.JPG'
OK=0x04390080

def shot_fixture(parent,symbols):
    class ShotUnit(parent):
        jpeg_base=0;jpeg_bypass=False;jpeg_mode=False
        def hook(self,u,address,size,context):
            if self.jpeg_base and self.jpeg_bypass and address==((self.jpeg_base+symbols['z7_shot_save_jpeg'])&~1):
                self.ret(4);return
            if self.jpeg_mode:
                a=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
                sp=u.reg_read(UC_ARM_REG_SP);fault=self.jpeg_fault
                def ret(x=0):self.ret(x)
                if address==0x10331302:ret();return
                if address==0x1031e546:
                    spec,result=struct.unpack('<2I',u.mem_read(sp,8));self.jpeg_events.append(('reserve',a[0],a[1],struct.unpack('<I',u.mem_read(spec+16,4))[0]))
                    u.mem_write(result,struct.pack('<5I',1,1,ID,0,0));ret(OK+9 if fault=='reserve' else OK);return
                if address==0x103f7d6c:self.jpeg_events.append(('object',));ret(0 if fault=='object' else AREA+0x30000);return
                if address==0x103f80ce:ret(AREA+0x31000);return
                if address==0x1027bfa2 and self.cstring(a[0]).startswith('A:'+chr(92)+'DCIM'):
                    path=self.cstring(a[0]);exists=(fault=='jpg-collision' and path.endswith('.JPG')) or (fault=='nef-collision' and path.endswith('.NEF'))
                    self.jpeg_events.append(('exists',path));ret(77 if exists else 0x80000041 if fault=='stat-error' else 0x80000010);return
                if address==0x1027bfcc:ret();return
                if address==0x103f7e20:self.jpeg_events.append(('open',));ret(OK+9 if fault=='open' else OK);return
                if address==0x103f7f1c:
                    self.jpeg_events.append(('write',a[2]));u.mem_write(a[3],struct.pack('<I',a[2]-1 if fault=='short' else a[2]));ret(OK+9 if fault=='write' else OK);return
                if address==0x103f7b98:self.jpeg_events.append(('abort',));ret();return
                if address==0x103f7a4c:self.jpeg_events.append(('release',));ret();return
                if address==0x1031dcd4:self.jpeg_events.append(('rollback',));ret();return
                if address==0x1026fadc:
                    status=struct.unpack('<I',u.mem_read(sp,4))[0];self.jpeg_events.append(('finalize',a[1],a[2],status))
                    if status or fault=='finalize':ret(3);return
                    if fault=='no-notice':ret();return
                    u.mem_write(AREA+0x32000,struct.pack('<4I',ID,1,0,0xdeadbeef))
                    u.reg_write(UC_ARM_REG_R0,0x041e0002);u.reg_write(UC_ARM_REG_R1,AREA+0x32000)
                    u.reg_write(UC_ARM_REG_R2,0);u.reg_write(UC_ARM_REG_R3,0)
                    u.reg_write(UC_ARM_REG_PC,self.jpeg_base+symbols['z7_ip_still']);return
                if address==0x103f815a:self.jpeg_events.append(('invalidate',));ret();return
                if address==0x1035fe92:self.jpeg_events.append(('parse',));ret(0 if fault=='parse' else 1);return
                if address==0x104db210:self.jpeg_events.append(('index',a[0],tuple(struct.unpack('<3I',u.mem_read(a[1],12)))));ret();return
            super().hook(u,address,size,context)
    return ShotUnit

def jpeg_checks(f,restore,check):
    b=f.jpeg_base;s=f.symbols;addr=lambda n:b+s[n]
    restore();f.u.mem_write(0xa18d2750,struct.pack('<I',addr('z7_ip_still')|1))
    check('jpeg-stock-fingerprints-and-owned-hook-pass',f.call(addr('z7_shot_jpeg_guard'))==1)
    f.u.mem_write(0x103f7f1c,b'\0')
    check('jpeg-changed-write-fingerprint-fails-closed',f.call(addr('z7_shot_jpeg_guard'))==0)
    restore()
    # Dedicated fixture workspace; bytes are supplied to isolate lifecycle cost.
    try:f.u.mem_read(AREA,4)
    except Exception:f.u.mem_map(AREA,0x100000)
    layout=struct.unpack('<6I',f.u.mem_read(addr('z7_shot_jpeg_layout'),24))
    size,used,out,date,mpf,work=layout
    check('jpeg-workspace-fits-one-buffer-tail',work+720*480*4+192<1280*1024*4)
    for fault in ('ok','reserve','object','jpg-collision','nef-collision','stat-error','open','short','write','finalize','parse','no-notice'):
        restore();f.jpeg_mode=True;f.jpeg_fault=fault;f.jpeg_events=[]
        for p in (0xa18b89e4,0xa18b83c0,0xa188d78c,0xa238bb28,0xa238c22c):f.u.mem_write(p,bytes(4))
        f.u.mem_write(AREA,bytes(size));lengths=[1040,4,4,4]
        f.u.mem_write(AREA+used,struct.pack('<4I',*lengths))
        f.u.mem_write(AREA+out,struct.pack('<4I',*(AREA+x for x in (0x40000,0x50000,0x60000,0x70000))))
        f.u.mem_write(AREA+0x31000,PATH.encode()+b'\0')
        result=f.call(addr('z7_shot_jpeg_store'),AREA);events=[e[0] for e in f.jpeg_events]
        if fault=='ok':
            check('jpeg-native-lifecycle-reserve-write-finalize-invalidate-parse-replay',result==1 and events[-5:]==['object','invalidate','release','parse','index'],f.jpeg_events)
            check('jpeg-index-only-after-parser-and-exact-original-payload',f.jpeg_events[-1]==('index',0x041e0002,(ID,1,0)))
            check('jpeg-six-parts-exact-size',sum(e[1] for e in f.jpeg_events if e[0]=='write')==sum(lengths)+128)
            check('jpeg-own-notice-skips-photo-pose-bookkeeping',f.read(addr('z7_ip_last_key'))==0)
        else:
            check('jpeg-'+fault+'-fails-without-index',result!=1 and 'index' not in events,f.jpeg_events)
            if fault in ('jpg-collision','nef-collision','stat-error'):
                check('jpeg-'+fault+'-never-opens-or-removes',events[-2:]==['release','rollback'] and not any(e in events for e in ('open','write','abort')))
            if fault=='open':check('jpeg-open-error-aborts-and-releases-without-second-rollback',events[-2:]==['abort','release'] and 'rollback' not in events)
            if fault in ('short','write'):check('jpeg-'+fault+'-uses-error-finalizer-once',sum(e=='finalize' for e in events)==1 and next(e for e in f.jpeg_events if e[0]=='finalize')[3]==3 and 'rollback' not in events)
            if fault in ('finalize','parse','no-notice'):check('jpeg-'+fault+'-retains-finished-file-and-number','rollback' not in events and 'abort' not in events)
        check('jpeg-'+fault+'-clears-deferral-state',f.read(addr('z7_shot_jpeg_active'))==0 and f.read(addr('z7_shot_jpeg_pending'))==0)
    restore();f.jpeg_bypass=False
    f.u.mem_write(0xa18d2750,struct.pack('<I',addr('z7_ip_still')|1))
    for p in (0xa18b89e4,0xa18b83c0,0xa188d78c,0xa238bb28,0xa238c22c):f.u.mem_write(p,bytes(4))
    for key,value in [('z7_shot_file',AREA),('z7_shot_capacity',720*480*4),('z7_shot_file_bytes',122+720*480*4)]:
        f.u.mem_write(addr(key),struct.pack('<I',value))
    check('jpeg-small-fallback-buffer-refuses-without-allocation',f.call(addr('z7_shot_save_jpeg'))==3)
    restore();f.jpeg_mode=True;f.jpeg_fault='ok';f.jpeg_events=[]
    f.u.mem_write(addr('z7_shot_jpeg_active'),struct.pack('<I',ID))
    f.u.mem_write(AREA+0x32000,struct.pack('<3I',ID+32,1,0))
    f.call(addr('z7_ip_still'),0x041e0002,AREA+0x32000,0,0)
    check('jpeg-unrelated-photo-notice-forwards',f.jpeg_events[-1][0]=='index' and f.read(addr('z7_shot_jpeg_pending'))==0)
    f.jpeg_mode=False

def direct_audit(stock_main,module,output):
    """Relocate the exact packet without initializing unrelated display features."""
    import hashlib,json
    from pathlib import Path
    from audit_splash_image import NativePNG,STOCK_SHA
    from audit_z7_pixel_nikon import snapshot
    from prepare_flash_review import require_private_output
    raw=Path(stock_main).read_bytes();assert hashlib.sha256(raw).hexdigest()==STOCK_SHA
    m=json.loads((Path(module)/'module.json').read_text());packet=(Path(module)/'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256']
    class Direct(NativePNG):
        report={}
        def hook(self,u,address,size,context):
            if address in (0x101e9f38,0x101e9f76):self.ret(0);return
            super().hook(u,address,size,context)
        def read(self,a):return struct.unpack('<I',self.u.mem_read(a,4))[0]
        def cstring(self,p):return bytes(self.u.mem_read(p,64)).split(b'\0')[0].decode('ascii')
    f=shot_fixture(Direct,m['symbols'])(raw);f.symbols=m['symbols'];f.jpeg_base=0xa9701000;f.jpeg_bypass=True
    image=bytearray(packet[64:64+m['image_bytes']])
    for off in m['relocations']:
        struct.pack_into('<I',image,off,struct.unpack_from('<I',image,off)[0]+f.jpeg_base)
    f.u.mem_map(f.jpeg_base,(m['image_bytes']+m['bss_bytes']+4095)&~4095);f.u.mem_write(f.jpeg_base,bytes(image))
    f.u.mem_map(0xa2300000,0x100000)
    restore=snapshot(f);checks=[]
    def check(name,ok,detail=None):
        checks.append(dict(name=name,passed=bool(ok)))
        print(('PASS ' if ok else 'FAIL ')+name,flush=True)
        if not ok:raise AssertionError((name,detail))
    jpeg_checks(f,restore,check)
    out=require_private_output(Path(output))
    out.write_text(json.dumps(dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],camera_access=False,
        scope='Relocated exact module JPEG lifecycle and fingerprints, supplied native services; installed loader is covered separately.'),indent=2)+'\n')
    print('PASS',len(checks),'compiled JPEG checks')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--stock-main',required=True);p.add_argument('--module',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();direct_audit(a.stock_main,a.module,a.output)
