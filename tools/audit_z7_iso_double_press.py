"""Compiled f8 module audit (MIT): supplied switch/time/context, real scalar getter.

Executes the exact relocated card module and stock C 3.80 getter instructions.
Supplies OS eligibility/time/setter boundaries; no host or firmware is modified.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from audit_splash_image import NativePNG, STOCK_SHA

MODULE_BASE = 0xa9000000
AUTO_ISO = 0xa24e3278

class IsoFixture(NativePNG):
    def __init__(self, raw, packet, meta):
        super().__init__(raw)
        self.u.mem_map(0xa1910000, 0x1000000)
        self.u.mem_map(MODULE_BASE, 0x400000)
        image = bytearray(packet[64:64+meta['image_bytes']])
        for off in meta['relocations']:
            struct.pack_into('<I', image, off, struct.unpack_from('<I', image, off)[0]+MODULE_BASE)
        self.u.mem_write(MODULE_BASE, bytes(image))
        self.meta = meta
        self.clock, self.mode, self.movie, self.menu, self.eligible = 0, 0x1d, 0, 0, 1
        self.sets = []
        self.records = {}
        self.paint_fixture = False
        self.widgets = {}
        self.setter_stores = True
        self.op('z7_settings_defaults', self.address('z7_menu_settings'))
    def address(self, name): return MODULE_BASE+self.meta['symbols'][name]
    def read(self, at): return struct.unpack('<I',self.u.mem_read(at,4))[0]
    def write(self, at, value): self.u.mem_write(at, struct.pack('<I',value))
    def named(self,name): return self.read(self.address(name))
    def hook(self,u,address,size,context):
        if self.paint_fixture and address in (0x104ecf14,0x103fcf3a,0x103fcf5c,0x103fb344,0x103fb314,0x104f9530):
            r0,r1,r2=(u.reg_read(reg) for reg in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2))
            if address==0x104ecf14:self.ret(7)
            elif address==0x103fcf3a:self.ret(int((r1,r2) in self.widgets))
            elif address==0x103fcf5c:self.ret(self.widgets.get((r1,r2),0))
            elif address==0x103fb344:self.write(r0+8,r1);self.ret(0)
            elif address==0x103fb314:self.ret(1)
            else:self.ret(0x22)
        elif address in (0x50002000,0x50002004):
            slot=u.reg_read(UC_ARM_REG_R1);buffer=u.reg_read(UC_ARM_REG_R2)
            if address==0x50002004:
                self.records[slot]=bytes(u.mem_read(buffer,80));self.ret(0)
            elif slot in self.records:u.mem_write(buffer,self.records[slot]);self.ret(0)
            else:self.ret(1)
        elif address == 0x101f50cc:
            u.mem_write(u.reg_read(UC_ARM_REG_R0),struct.pack('<II',0,self.clock));self.ret(0)
        elif address == 0x1015ba56:
            self.ret(self.mode if u.reg_read(UC_ARM_REG_R0)==2 else self.movie)
        elif address == 0x10406238:self.ret(self.menu)
        elif address in (0x1012978c,0x10129908):self.ret(self.eligible)
        elif address == 0x101d61ee:
            key,value=u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)
            self.sets.append((key,value))
            if key==0x508 and self.setter_stores:self.write(AUTO_ISO,value)
            self.ret(1)
        else:super().hook(u,address,size,context)
    def op(self,name,*args): return self.call(self.address(name),*args)
    def enable(self,on=True):
        self.write(self.address('z7_menu_settings'),4 if on else 0)
    def sample(self,when,held,other=0,dial=0):
        self.clock=when&0xffffffff
        self.write(0xa1f90ab8,0x20000000 if held else 0)
        self.write(0xa1f90aa4,other)
        self.write(0xa1f90af4,dial) # switch object +0x54
        before=bytes(self.u.mem_read(0xa1f90aa0,0x150))
        self.op('z7_iso_gui')
        assert before==bytes(self.u.mem_read(0xa1f90aa0,0x150)), 'native switch bytes changed'
    def sequence(self,events):
        for t,held in events:self.sample(t,held)


def audit(raw,packet,meta):
    assert hashlib.sha256(raw).hexdigest()==STOCK_SHA
    assert hashlib.sha256(packet).hexdigest()==meta['module_sha256']
    checks=[]
    def check(name,ok):
        assert ok,name
        checks.append(dict(name=name,passed=True))
    f=IsoFixture(raw,packet,meta)
    f.op('z7_iso_menu_publish')
    check('stock-fingerprints-publish-f8',f.named('z7_iso_ready')==1 and f.named('z7_iso_menu_status')==0)
    check('default-off',f.named('z7_menu_settings')==0)
    f.op('iso_menu_toggle')
    check('compiled-menu-OK-enables-and-marks-dirty',f.named('z7_menu_settings')==4 and f.named('z7_settings_revision')==2)
    f.op('iso_menu_toggle')
    check('compiled-menu-OK-disables-and-marks-dirty',f.named('z7_menu_settings')==0 and f.named('z7_settings_revision')==4)
    check('ram-menu-52-rows',f.read(f.address('iso_menu_meta')+20)==0x80034)
    controls=f.address('iso_menu_controls')
    for i in range(51):
        j=i if i<45 else i+1
        check('stock-row-%d-preserved'%i, bytes(f.u.mem_read(controls+j*28,28))==bytes(f.u.mem_read(0x112d6ae8+i*28,28)))
    row=struct.unpack('<7I',f.u.mem_read(controls+45*28,28))
    check('f8-no-arrow-and-f-group',row==(50,0xffff,0xffff,1,0x1a01,0,0x1979))
    check('input-callback-untouched',f.read(0xa1829b0c)==0x1030da57)
    check('real-stock-auto-iso-getter',f.call(0x104065a4,0x508)==0)
    f.write(AUTO_ISO,1)
    check('real-stock-auto-iso-getter-on',f.call(0x104065a4,0x508)==1)
    # The copied f7 identity must not blank Nikon's original row or its changed marker.
    f.paint_fixture=True
    pool=0xa2501000;f.write(0xa18367fc+36,pool);f.write(pool,52)
    f.widgets={(44,0):0xa2502000,(44,3):0xa2502100,(45,0):0xa2502200,(45,3):0xa2502300}
    for reverse in (0,1):
        f.write(0xa24f1930,reverse)
        for enabled in (0,1):
            f.enable(enabled)
            f.op('iso_menu_paint',0xa18367fc)
            check('native-f7-value-and-badge-%d-f8-%d'%(reverse,enabled),
                  f.read(f.widgets[(44,0)]+8)==(0x2e2 if reverse else 0x2e3) and
                  f.read(f.widgets[(44,3)]+8)==(0x76d if reverse else 0x7af))
            check('f8-value-and-badge-%d-native-f7-%d'%(enabled,reverse),
                  f.read(f.widgets[(45,0)]+8)==(0xd2 if enabled else 0xd1) and
                  f.read(f.widgets[(45,3)]+8)==(0x7b0 if enabled else 0x76e))
    f.paint_fixture=False
    # All fingerprint windows and live object/metadata conflicts fail closed.
    windows=struct.unpack('<42I', f.u.mem_read(f.address('iso_matches.windows'),168))
    for at in list(windows[::3])+[0x112d6ae8,0x11307af4,0x1066cb0c,0xa18367fc,0xa18719e8]:
        g=IsoFixture(raw,packet,meta);old=bytes(g.u.mem_read(at,1));g.u.mem_write(at,bytes([old[0]^1]));g.op('z7_iso_menu_publish')
        check('fingerprint-mismatch-%08x'%at,g.named('z7_iso_ready')==0 and g.read(0xa183680c)==0x1066cb0c)
    def fresh():
        g=IsoFixture(raw,packet,meta);g.op('z7_iso_menu_publish');g.enable();g.sample(0,0);return g
    pair=[(50,1),(100,0),(150,1),(200,0)]
    g=fresh();g.enable(False);g.sequence(pair);check('off-does-not-toggle',not g.sets)
    g=fresh();g.sequence(pair[:2]);check('single-press-does-not-write',not g.sets)
    g.sequence(pair[2:]);check('double-press-toggles-on',g.sets==[(0x508,1)] and g.read(AUTO_ISO)==1 and g.named('z7_iso_toggles')==1)
    g.sequence([(250,1),(300,0),(350,1),(400,0)]);check('second-pair-toggles-off',g.sets==[(0x508,1),(0x508,0)])
    g.sample(450,0);check('release-does-not-repeat',len(g.sets)==2)
    for name,attribute,value in [('movie','movie',1),('menu','menu',1),('playback-mode','mode',0),('native-eligibility','eligible',0)]:
        g=fresh();setattr(g,attribute,value);g.sequence(pair);check(name+'-excluded',not g.sets)
    g=fresh();g.sequence(pair[:2]);g.mode=0x1e;g.sequence(pair[2:]);check('exposure-mode-change-cancels',not g.sets)
    for name,kw in [('other-switch',dict(other=1)),('command-dial',dict(dial=1))]:
        g=fresh();g.sequence(pair[:2]);g.sample(125,0,**kw);g.sequence(pair[2:]);check(name+'-cancels',not g.sets)
    g=fresh();g.sequence([(50,1),(150,1),(250,1),(350,0),(400,1),(450,0)]);check('long-first-hold-cancels',not g.sets)
    g=fresh();g.sequence([(50,1),(100,0),(150,1),(250,1),(350,1),(450,0)]);check('long-second-hold-cancels',not g.sets)
    g=fresh();g.sequence([(50,1),(100,0),(200,0),(300,0),(400,0),(451,1),(500,0)]);check('slow-pair-cancels',not g.sets)
    g=fresh();g.sequence([(50,1),(100,0),(250,1),(300,0)]);check('sampling-gap-cancels',not g.sets)
    g=fresh();g.enable(False);g.sample(50,1);g.enable();g.sequence([(100,1),(150,0)]);check('enable-while-held-no-synthetic-press',not g.sets)
    g=fresh();g.write(AUTO_ISO,7);g.sequence(pair);check('invalid-auto-iso-refused',not g.sets and g.named('z7_iso_refused')==1)
    g=fresh();g.setter_stores=False;g.sequence(pair);check('setter-readback-failure-counted',g.named('z7_iso_toggles')==0 and g.named('z7_iso_refused')==1)
    g=fresh();g.sample(0xfffffff0,0);g.sequence([(0x20,1),(0x50,0),(0x80,1),(0xb0,0)]);check('timer-wrap-pair',g.sets==[(0x508,1)])
    # Encode/decode the exact compiled preference payload (same verified journal).
    g=fresh();buf=0x50001000;dest=0x50001100
    check('enabled-setting-encodes',g.op('z7_settings_encode',g.address('z7_menu_settings'),buf,64)==1)
    check('enabled-setting-decodes',g.op('z7_settings_decode',buf,64,dest)==1 and g.read(dest)&4)
    g.u.mem_write(buf+30,b'\xff');check('damaged-setting-rejected',g.op('z7_settings_decode',buf,64,dest)==0)
    g=fresh();io=0x50003000;info=io+32;dest=io+64
    g.u.mem_write(io,struct.pack('<III',0,0x50002001,0x50002005))
    check('two-slot-journal-saves-on',g.op('z7_storage_save',io,g.address('z7_menu_settings'),info)==5 and len(g.records)==1)
    check('two-slot-journal-restores-on',g.op('z7_storage_load',io,dest,info)==0 and g.read(dest)&4)
    g.enable(False)
    check('two-slot-journal-saves-off',g.op('z7_storage_save',io,g.address('z7_menu_settings'),info)==5 and len(g.records)==2)
    check('two-slot-journal-restores-off',g.op('z7_storage_load',io,dest,info)==0 and not g.read(dest)&4)
    newest=g.read(info+8);g.records[newest]=b'X'*80
    check('damaged-newest-falls-back-to-on',g.op('z7_storage_load',io,dest,info)==0 and g.read(dest)&4)
    return dict(passed=True,count=len(checks),checks=checks,module_sha256=meta['module_sha256'],stock_sha256=STOCK_SHA,
        scope='Exact compiled module; real stock scalar getter; supplied time, switch samples, context, setter OS boundary and menu drawing/widget boundaries. No physical timing, camera or card.',camera_access=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stock',type=Path,required=True);p.add_argument('--module',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();result=audit(a.stock.read_bytes(),(a.module/'Z7APP.BIN').read_bytes(),json.loads((a.module/'module.json').read_text()))
    a.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(dict(passed=True,checks=result['count'])))
if __name__=='__main__':main()
