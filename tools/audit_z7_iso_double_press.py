"""Auto ISO double-press (Custom Setting f8) audit: row, gesture and Z7ISO.DAT (MIT).

f8 is a row in Starlight's copy of Nikon's Custom Settings list
(starlight_menu.h), right after Nikon's f7 and before the f9/f10 module rows,
label slot 52, on the RAW movie menu line (--iso-double-press) and in the
combined --wonderlantern build. Its value z7_iso_on lives in its own file
A:\\Z7ISO.DAT, written by its own worker; Display settings are not involved.

Two parts, both on the exact compiled module (Z7APP.BIN):

 1. Unit (audit_splash_image.NativePNG on exact stock C 3.80 MAIN): the row
    preparer iso_prepare (with Starlight's event template supplied the way
    slv_prepare builds it), the paint callback (f8 and the restored f7), the
    OK toggle, the GUI gesture z7_iso_gui with the WonderLantern timing rules,
    and the file worker z7_iso_worker. Supplied boundaries: Nikon's clock,
    the switch object samples, photo/movie mode, menu and eligibility
    queries, the Auto ISO setter (0x101D61EE) and the card file calls. The
    stock scalar getter (0x104065A4) runs as is.
 2. Host loader (--host; audit_z7_pixel_nikon.NikonUnit, as audit_z7_starlight):
    the module loaded by the original-Z7 module host, the published list
    (rows, records, events, every other module row in place), OK on the row,
    the value file through the module worker tick, and a stock-window
    mismatch that must leave the whole list Nikon's.

No camera, no card.
"""
import argparse,hashlib,json,struct,time
from pathlib import Path
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3
from audit_splash_image import NativePNG,STOCK_SHA

MODULE_BASE=0xa9000000
AUTO_ISO=0xa24e3278             # photo Auto ISO (property 0x508), stock descriptor target
REVERSE=0xa24f1930              # f7 Reverse indicators (property 0x106E)
ISO_PATH='A:'+chr(92)+'Z7ISO.DAT'
ISO_MAGIC=0x5349375a            # "Z7IS"
CS_OBJECT,CS_META,CS_CONTROLS,CS_MAPS,CS_CALLBACKS=0xa18367fc,0xa18719e8,0x112d6ae8,0x11307af4,0x1066cb0c
LABELS=0xa2019e78
F7_NATIVE,F7_ID,G1_ID,SLOT=44,0x1979,0x1a69,52
SLV_EVENTS=40   # starlight_menu.h: event entries per row
OFF_IMAGE,ON_IMAGE,F8_CODE,F8_CODE_ON=0xd1,0xd2,0x76e,0x7b0
F7_PLAIN,F7_STAR,F7_VALUE_1,F7_VALUE_0=0x76d,0x7af,0x2e2,0x2e3
BAD_WINDOW=22                   # iso_prepare: an ISO window differs from stock


def record(value,magic=ISO_MAGIC,version=1,check=None):
    c=(ISO_MAGIC^(1<<8)^(value*0x9e3779b1))&0xffffffff if check is None else check
    return struct.pack('<4I',magic,version,value,c)


def layout(c):
    """Module rows of Starlight's list copy for a build configuration: a14,
    a15, d9, d13 and (native placement) d14-d17 sit above group f; f8, f9,
    f10 follow Nikon's f7."""
    a14,a15,d13,f9,f10,np=(int(bool(c.get(k))) for k in ('trap_a14','wide_af_detect','focal_display','af_on_function','subselector_nav','native_placement'))
    rows=dict(f8=45+1+a14+a15+d13+4*np,d9=28+a14+a15)
    if a14:rows['a14']=13
    if a15:rows['a15']=14
    if d13:rows['d13']=rows['d9']+4
    if np:
        for k in range(4):rows['d%d'%(14+k)]=rows['d9']+5+k
    if f9:rows['f9']=rows['f8']+1
    if f10:rows['f10']=rows['f8']+1+f9
    return rows,51+len(rows)


class IsoFixture(NativePNG):
    def __init__(self,raw,packet,meta):
        super().__init__(raw)
        self.u.mem_map(0xa1910000,0x1000000);self.u.mem_map(MODULE_BASE,0x400000)
        image=bytearray(packet[64:64+meta['image_bytes']])
        for off in meta['relocations']:struct.pack_into('<I',image,off,struct.unpack_from('<I',image,off)[0]+MODULE_BASE)
        self.u.mem_write(MODULE_BASE,bytes(image));self.meta=meta
        self.clock,self.mode,self.movie,self.menu,self.eligible=0,0x1d,0,0,1
        self.sets=[];self.records={};self.file_events=[];self.short_write=False;self.fail_close=False
        self.paint_fixture=False;self.widgets={};self.setter_stores=True
        rows,self.rows=layout(meta['configuration']);self.index=rows['f8']
        self.op('z7_settings_defaults',self.address('z7_menu_settings'))
    def address(self,name):return MODULE_BASE+self.meta['symbols'][name]
    def read(self,at):return struct.unpack('<I',self.u.mem_read(at,4))[0]
    def write(self,at,value):self.u.mem_write(at,struct.pack('<I',value&0xffffffff))
    def named(self,name):return self.read(self.address(name))
    def op(self,name,*args):return self.call(self.address(name),*args)
    def publish(self):
        """slv_prepare's event template (Peaking's list, OK -> slv_toggle,
        0x3A0), then the f8 preparer and the publish step's two words."""
        source=self.read(CS_MAPS+29*4)
        for i in range(40):
            row=list(struct.unpack('<4I',self.u.mem_read(source+i*16,16)))
            if row[0] in (0x239,0x252,0x25f):row[1]=self.address('slv_toggle');row[3]=0x3a0
            self.u.mem_write(self.address('slv_events')+i*16,struct.pack('<4I',*row))
            if row[0]==0x2f2:break
        status=self.op('iso_prepare',CS_CONTROLS)
        self.write(self.address('z7_iso_menu'),status);self.write(self.address('z7_iso_ready'),int(status==0))
        return status
    def hook(self,u,address,size,context):
        r0,r1,r2,r3=(u.reg_read(reg) for reg in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3))
        if self.paint_fixture and address in (0x103fcf3a,0x103fcf5c,0x103fb344,0x103fb314,0x104f9530):
            if address==0x103fcf3a:self.ret(int((r1,r2) in self.widgets))
            elif address==0x103fcf5c:self.ret(self.widgets.get((r1,r2),0))
            elif address==0x103fb344:self.write(r0+8,r1);self.ret(0)
            elif address==0x103fb314:self.ret(1)
            else:self.ret(0x22)
        elif address in (0x1027bfa2,0x1027c0da):
            path=bytes(u.mem_read(r0,40)).split(b'\0',1)[0].decode()
            assert path==ISO_PATH,('foreign file access',path)
            self.file_events.append(('open' if address==0x1027bfa2 else 'create',path))
            self.ret(0x31 if address==0x1027c0da or path in self.records else 0x80000010)
        elif address==0x1027c018:
            data=self.records[ISO_PATH][:r2];u.mem_write(r1,data);self.write(r3,len(data));self.file_events.append(('read',len(data)));self.ret(0)
        elif address==0x1027c048:
            count=r2-1 if self.short_write else r2;self.records[ISO_PATH]=bytes(u.mem_read(r1,count));self.write(r3,count);self.file_events.append(('write',count));self.ret(0)
        elif address==0x1027bfcc:self.ret(int(self.fail_close))
        elif address in (0x101e9f76,0x101e9f38):self.ret(0)
        elif address==0x101f50cc:u.mem_write(r0,struct.pack('<II',0,self.clock));self.ret(0)
        elif address==0x1015ba56:self.ret(self.mode if r0==2 else self.movie)
        elif address==0x10406238:self.ret(self.menu)
        elif address in (0x1012978c,0x10129908):self.ret(self.eligible)
        elif address==0x101d61ee:
            self.sets.append((r0,r1))
            if r0==0x508 and self.setter_stores:self.write(AUTO_ISO,r1)
            self.ret(1)
        else:super().hook(u,address,size,context)
    def enable(self,on=True):self.write(self.address('z7_iso_on'),int(on))
    def sample(self,when,held,other=0,dial=0):
        self.clock=when&0xffffffff
        self.write(0xa1f90ab8,0x20000000 if held else 0)
        self.write(0xa1f90aa4,other)
        self.write(0xa1f90af4,dial) # switch object +0x54
        before=bytes(self.u.mem_read(0xa1f90aa0,0x150))
        self.op('z7_iso_gui')
        assert before==bytes(self.u.mem_read(0xa1f90aa0,0x150)),'native switch bytes changed'
    def sequence(self,events):
        for t,held in events:self.sample(t,held)
    def tick(self,n=1):
        for _ in range(n):self.op('z7_iso_worker')


def bl_targets(packet,meta,function):
    """Direct BL targets (module offsets) in one compiled function."""
    from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
    fn=meta['function_details'][function];start=fn['address']&~1
    md=Cs(CS_ARCH_ARM,CS_MODE_THUMB);md.skipdata=True   # literal pools inside functions
    return {int(i.op_str.lstrip('#'),0) for i in md.disasm(packet[64+start:64+start+fn['bytes']],start) if i.mnemonic=='bl'}


def audit(raw,packet,meta):
    assert hashlib.sha256(raw).hexdigest()==STOCK_SHA
    assert hashlib.sha256(packet).hexdigest()==meta['module_sha256']
    checks=[]
    def check(name,ok):
        assert ok,name
        checks.append(dict(name=name,passed=True))
    sym=meta['symbols']
    # Row preparer, on the one shared list copy.
    f=IsoFixture(raw,packet,meta)
    check('stock-tables-prepare-f8-status-0',f.publish()==0 and f.named('z7_iso_ready')==1)
    check('no-second-custom-list-copy',not {'iso_menu_meta','iso_menu_controls','iso_menu_callbacks','z7_iso_menu_publish'}&sym.keys())
    check('default-off',f.named('z7_iso_on')==0)
    row=struct.unpack('<7I',f.u.mem_read(f.address('slv_controls')+f.index*28,28))
    nat=struct.unpack('<7I',f.u.mem_read(CS_CONTROLS+F7_NATIVE*28,28))
    check('row-%d-slot-52-no-arrow-flags-0x1a01-f7-id'%f.index,row==(SLOT,0xffff,0xffff,nat[3],0x1a01,0,F7_ID))
    check('row-events-are-iso_events',f.read(f.address('slv_maps')+f.index*4)==f.address('iso_events'))
    events=[struct.unpack('<4I',f.u.mem_read(f.address('iso_events')+i*16,16)) for i in range(40)]
    template=[struct.unpack('<4I',f.u.mem_read(f.address('slv_events')+i*16,16)) for i in range(40)]
    acts=[e for e in events if e[0] in (0x239,0x252,0x25f)]
    check('OK-and-right-call-iso_toggle-0x3a0',len(acts)==3 and all(e[1]==f.address('iso_toggle') and e[3]==0x3a0 for e in acts))
    check('other-events-are-d9-copies',all(e==t for e,t in zip(events,template) if e[0] not in (0x239,0x252,0x25f)))
    # OK: own value only.
    before=bytes(f.u.mem_read(f.address('z7_menu_settings'),44))
    f.op('iso_toggle')
    check('OK-turns-ON-display-settings-untouched',f.named('z7_iso_on')==1 and before==bytes(f.u.mem_read(f.address('z7_menu_settings'),44)))
    f.op('iso_toggle');check('OK-turns-OFF',f.named('z7_iso_on')==0 and f.named('z7_iso_menu_toggles')==2)
    check('real-stock-auto-iso-getter',f.call(0x104065a4,0x508)==0)
    f.write(AUTO_ISO,1);check('real-stock-auto-iso-getter-on',f.call(0x104065a4,0x508)==1)
    # Paint: f8 value and code; Nikon's f7 restored from its own 0x106E decision.
    f.paint_fixture=True;pool=0xa2501000;f.write(pool,f.rows)
    f.widgets={(r,c):0xa2502000+(r-(f.index-1))*512+c*128 for r in (f.index-1,f.index) for c in (0,3)}
    for reverse in (0,1):
        f.write(REVERSE,reverse)
        for on in (0,1):
            f.enable(on);f.op('iso_paint',CS_OBJECT,pool)
            check('f7-value-and-code-kept-reverse-%d-f8-%d'%(reverse,on),
                  f.read(f.widgets[(f.index-1,0)]+8)==(F7_VALUE_1 if reverse else F7_VALUE_0) and
                  f.read(f.widgets[(f.index-1,3)]+8)==(F7_PLAIN if reverse else F7_STAR))
            check('f8-value-and-code-f8-%d-reverse-%d'%(on,reverse),
                  f.read(f.widgets[(f.index,0)]+8)==(ON_IMAGE if on else OFF_IMAGE) and
                  f.read(f.widgets[(f.index,3)]+8)==(F8_CODE_ON if on else F8_CODE) and f.read(f.widgets[(f.index,3)]+0x38)==0x22)
    for w in (f.widgets[(f.index-1,0)],f.widgets[(f.index-1,3)]):f.write(w+8,0x1234)
    f.write(REVERSE,2);f.op('iso_paint',CS_OBJECT,pool)
    check('unknown-f7-value-left-to-nikon',all(f.read(f.widgets[(f.index-1,c)]+8)==0x1234 for c in (0,3)))
    f.paint_fixture=False
    # Any stock window the gesture reads, a moved f7/g1 record or a taken
    # label slot stops the row (and with it Starlight's list) from publishing.
    windows=struct.unpack('<42I',f.u.mem_read(f.address('iso_matches.windows'),168))
    check('fourteen-stock-windows',len(windows[::3])==14)
    for at in windows[::3]:
        g=IsoFixture(raw,packet,meta);g.u.mem_write(at,bytes([g.u.mem_read(at,1)[0]^1]))
        check('window-mismatch-%08x-status-22'%at,g.publish()==BAD_WINDOW and not g.named('z7_iso_ready'))
    for at,want,name in ((CS_CONTROLS+F7_NATIVE*28+24,18,'f7-id'),(CS_CONTROLS+(F7_NATIVE+1)*28+24,18,'g1-id'),(LABELS+SLOT*12,19,'label-slot-52')):
        g=IsoFixture(raw,packet,meta);g.write(at,g.read(at)^1)
        check('%s-conflict-status-%d'%(name,want),g.publish()==want and not g.named('z7_iso_ready'))
    # Gesture (WonderLantern 2f61604 timing): hold <= 250 ms, second press and
    # its release within 350 ms of the first release, sampling gap > 100 ms
    # cancels. Same cases as the first port's audit (7309747).
    def fresh():
        g=IsoFixture(raw,packet,meta);assert g.publish()==0;g.enable();g.sample(0,0);return g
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
    g=fresh();g.sequence(pair[:2]);g.op('iso_toggle');g.op('iso_toggle');g.sequence(pair[2:]);check('menu-OK-cancels-pending-pair',not g.sets)
    g=fresh();g.write(AUTO_ISO,7);g.sequence(pair);check('invalid-auto-iso-refused',not g.sets and g.named('z7_iso_refused')==1)
    g=fresh();g.setter_stores=False;g.sequence(pair);check('setter-readback-failure-counted',g.named('z7_iso_toggles')==0 and g.named('z7_iso_refused')==1)
    g=fresh();g.sample(0xfffffff0,0);g.sequence([(0x20,1),(0x50,0),(0x80,1),(0xb0,0)]);check('timer-wrap-pair',g.sets==[(0x508,1)])
    g=IsoFixture(raw,packet,meta);g.enable();g.sample(0,0);g.sequence(pair);check('unpublished-row-gesture-inactive',not g.sets)
    # A:\Z7ISO.DAT through the worker: load once, save after two quiet ticks.
    for data,name,want in ((None,'missing',0),(record(0),'saved-OFF',0),(record(1),'saved-ON',1),(b'X'*16,'damaged',0),
                           (record(1,check=0),'bad-check',0),(record(1,version=2),'version-2',0),(record(2),'value-2',0),
                           (record(1)[:12],'short',0),(record(1)+b'X','long',0)):
        g=IsoFixture(raw,packet,meta);g.publish()
        if data is not None:g.records[ISO_PATH]=data
        before=bytes(g.u.mem_read(g.address('z7_menu_settings'),44));g.tick(3)
        check('file-%s-loads-%s'%(name,'ON' if want else 'OFF'),g.named('z7_iso_on')==want and
              g.named('z7_iso_loaded')==(1 if name.startswith('saved') else 2) and not any(e[0] in ('write','create') for e in g.file_events))
        check('file-%s-display-settings-untouched'%name,before==bytes(g.u.mem_read(g.address('z7_menu_settings'),44)))
    g=IsoFixture(raw,packet,meta);g.publish();g.tick();g.op('iso_toggle');g.tick(3)
    check('not-saved-before-two-quiet-ticks',ISO_PATH not in g.records and g.named('z7_iso_saves')==0)
    g.tick();check('saved-ON-16-byte-record',g.records.get(ISO_PATH)==record(1) and g.named('z7_iso_saves')==1)
    h=IsoFixture(raw,packet,meta);h.publish();h.records[ISO_PATH]=g.records[ISO_PATH];h.tick()
    check('next-boot-restores-ON',h.named('z7_iso_on')==1)
    g.op('iso_toggle');g.tick(4);check('saved-OFF',g.records.get(ISO_PATH)==record(0) and g.named('z7_iso_saves')==2)
    g.op('iso_toggle');g.tick();g.op('iso_toggle');g.tick(6);check('back-to-saved-value-no-write',g.named('z7_iso_saves')==2)
    check('only-Z7ISO.DAT-opened',all(e[1]==ISO_PATH for e in g.file_events if e[0] in ('open','create')))
    for short,close,name in ((True,False,'short-write'),(False,True,'close-failure')):
        g=IsoFixture(raw,packet,meta);g.publish();g.tick();g.enable();g.short_write=short;g.fail_close=close;g.tick(4)
        check('file-error-%s-counted-not-saved'%name,g.named('z7_iso_errors')==1 and g.named('z7_iso_saves')==0)
    g=IsoFixture(raw,packet,meta);g.enable();g.tick(6);check('unpublished-worker-no-file-access',not g.file_events)
    # Display settings schema is main's again (no f8 flag bit).
    g.write(g.address('z7_menu_settings'),4)
    check('display-settings-reject-flag-bit-2',g.op('z7_settings_valid',g.address('z7_menu_settings'))==0)
    g.write(g.address('z7_menu_settings'),0)
    check('display-settings-accept-flags-0',g.op('z7_settings_valid',g.address('z7_menu_settings'))==1)
    # Compiled call sites.
    calls=lambda target:[n for n in meta['function_details'] if sym[target]&~1 in bl_targets(packet,meta,n)]
    check('after-GUI-callback-calls-z7_iso_gui','focal_combined_after_gui' in calls('z7_iso_gui'))
    check('starlight-paint-calls-iso_paint','slv_paint' in calls('iso_paint'))
    check('starlight-publish-calls-iso_prepare',bool(calls('iso_prepare')))   # z7_slv_menu_publish, inlined into sm_publish
    check('module-worker-calls-z7_iso_worker',bool(calls('z7_iso_worker')))
    return dict(passed=True,count=len(checks),checks=checks,module_sha256=meta['module_sha256'],stock_sha256=STOCK_SHA,camera_access=False,
                scope='Exact compiled row preparer, paint, OK toggle, GUI gesture and file worker on stock C 3.80 MAIN; real stock scalar getter. '
                      'Supplied: Starlight event template, switch/time/context, setter, drawing and file services.')


def integration(host,module,flip_window=True):
    from unicorn import UC_HOOK_CODE
    from audit_z7_pixel_nikon import NikonUnit,snapshot
    from audit_z7_lcd_shutter_sound import WAV,wav
    from audit_z7_lcd_grid_persistence import NEW,v3record
    from audit_z7_settings_files import PATHS
    from audit_z7_vr_move import SLOT as VR_SLOT,BUSY   # the fixture's worker slot; SLOT stays label slot 52
    from audit_z7_lv_boost import u32s
    from build_z7_module_host import STATE
    meta=json.loads((module/'module.json').read_text());h=json.loads((host/'module-host.emulator.json').read_text())
    raw=(host/'module-host.emulator.main.bin').read_bytes();packet=(module/'Z7APP.BIN').read_bytes();sym=meta['symbols']
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256'] and hashlib.sha256(packet).hexdigest()==meta['module_sha256']
    rows,count=layout(meta['configuration']);F8=rows['f8']
    module_files=tuple('A:'+chr(92)+n for n in ('Z7LVB.DAT','Z7SLV.DAT','Z7ISO.DAT','Z7SSN.DAT','Z7AFO.DAT','Z7WAD.DAT','Z7FLD.DAT','Z7DSTY.DAT'))
    checks=[]
    def check(n,v,detail=None):
        assert v,(n,detail)
        print('PASS '+n,flush=True);checks.append(dict(name=n,passed=True))
    def load(flip=None):
        NikonUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
        f=NikonUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
        f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
        f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
        f.file_paths=PATHS+NEW;f.u.mem_write(VR_SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
        # Module files (absent until written) are served from the start: on
        # --wonderlantern other ports read theirs while the module loads.
        f.extra_prefixes=tuple(f.extra_prefixes)+module_files
        # The load takes 9-10 minutes; two audits in parallel can pass the
        # fixture's 600 s wall budget. The instruction cap is unchanged.
        f.call_timeout_us=3600000000
        if 'z7_wad_apply' in sym:
            # a15's worker reads Nikon task slots this fixture's camera map lacks:
            # zero pages, as audit_z7_wide_af_detect.py maps them (a slot that is
            # still 0 makes a15 wait and move nothing).
            for at,size in ((0xa24f3d60,4),(0xa24f1784,4),(0xa2367974,0x400),(0xa2558af4,4),(0xa261c75c,4),(0xa255b0c4,0x1000)):
                for page in range(at&~0xffff,at+size,0x10000):
                    try:f.u.mem_read(page,4)
                    except Exception:f.u.mem_map(page,0x10000)
        if flip is not None:f.u.mem_write(flip,bytes([f.u.mem_read(flip,1)[0]^1]))
        native=tuple(u32s(f,CS_OBJECT,11))
        assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
        f.base=f.words()[12];f.symbols=sym;f.setword(40,8)
        f.reply_addr=f.base+sym['z7_vm_reply'];f.called_addr=f.base+sym['z7_vm_d2_called']
        f.setup(f.base,sym);f.write(f.base+sym['sm_lcd_rows_ready'],1)
        def skip_worker(u,address,size,context):f.ret(0)
        for name in ('z7_tl_worker','z7_rvp_worker'):
            if name in sym:f.u.hook_add(UC_HOOK_CODE,skip_worker,begin=f.base+(sym[name]&~1),end=f.base+(sym[name]&~1))
        return f,native
    t0=time.time();f,native=load();B=f.base
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,B),flush=True)
    S=lambda n:B+sym[n];word=lambda n:f.read(S(n))
    def tick(n=1):
        for _ in range(n):f.call(h['symbols']['z7_module_worker_tick'])
    restore=snapshot(f)
    # The published list.
    check('starlight-and-f8-published-status-0',word('z7_slv_menu')==0 and word('z7_iso_menu')==0 and word('z7_iso_ready')==1,
          dict(slv=word('z7_slv_menu'),iso=word('z7_iso_menu')))
    check('native-list-was-stock-before-load',native[10]==CS_META and native[4]==CS_CALLBACKS)
    meta_p,cb_p=f.read(CS_OBJECT+40),f.read(CS_OBJECT+16)
    check('list-object-points-at-starlight-meta-and-callbacks',meta_p==S('slv_meta') and cb_p==S('slv_callbacks'))
    m=u32s(f,meta_p,7);nm=u32s(f,CS_META,7)
    check('meta-%d-rows-other-words-nikon'%count,m[5]==0x80000|count and m[3]==S('slv_controls') and m[4]==S('slv_maps') and
          [m[i] for i in (0,1,2,6)]==[nm[i] for i in (0,1,2,6)],dict(meta=m))
    ctl=[u32s(f,m[3]+28*i,7) for i in range(count)];nat=[u32s(f,CS_CONTROLS+28*i,7) for i in range(51)]
    maps=u32s(f,m[4],count);nmaps=u32s(f,CS_MAPS,51)
    kept=[i for i in range(count) if i not in rows.values()]
    check('nikon-51-rows-kept-in-order-around-%s'%'-'.join(k for k,_ in sorted(rows.items(),key=lambda x:x[1])),
          [ctl[i] for i in kept]==nat and [maps[i] for i in kept]==list(nmaps))
    check('f8-row-%d-record-slot-52-no-help-0x1a01-f7-id'%F8,ctl[F8]==[SLOT,0xffff,0xffff,nat[F7_NATIVE][3],0x1a01,0,F7_ID],
          dict(row=ctl[F8],f7=nat[F7_NATIVE],f7_copy=ctl[F8-1]))
    check('f8-right-after-nikon-f7',ctl[F8-1]==nat[F7_NATIVE])
    f_rows=[F8-1,F8]+[rows[k] for k in ('f9','f10') if k in rows]
    ids=[ctl[i][6] for i in f_rows+[f_rows[-1]+1]]
    check('group-f-ids-f7-f8%s-then-g1'%''.join('-'+k for k in ('f9','f10') if k in rows),
          ids==[F7_ID]*len(f_rows)+[G1_ID] and ctl[f_rows[-1]+1]==nat[F7_NATIVE+1],dict(ids=ids))
    ev=[u32s(f,maps[F8]+16*i,4) for i in range(40)];d9=[u32s(f,S('slv_events')+16*i,4) for i in range(40)]
    end=next((i for i,e in enumerate(ev) if e[0]==0x2f2),None)
    acts=[e for e in ev[:end or 0] if e[0] in (0x239,0x252,0x25f)]
    check('f8-events-d9-copy-3-activations-call-iso_toggle-0x3a0',maps[F8]==S('iso_events') and end is not None and len(acts)==3 and
          all(e[1]==S('iso_toggle')|1 and e[3]==0x3a0 for e in acts) and all(e==q for e,q in zip(ev[:end+1],d9) if e[0] not in (0x239,0x252,0x25f)))
    slots=dict(a14=49,a15=51,d9=48,d13=55,f9=53,f10=54)
    events=dict(a14='tfa_events',a15='wad_events',d9='slv_events',d13='fdm_events',f9='afo_events',f10='ssn_events')
    for k,i in sorted(rows.items(),key=lambda x:x[1]):
        if k in ('d14','d15','d16','d17'):   # native placement: names in slots 201-204, events per row in ndm_events
            n=int(k[1:])-14
            check('%s-row-%d-slot-%d-own-events'%(k,i,201+n),ctl[i][0]==201+n and maps[i]==S('ndm_events')+n*SLV_EVENTS*16,dict(row=ctl[i]))
        elif k!='f8':check('%s-row-%d-slot-%d-own-events'%(k,i,slots[k]),ctl[i][0]==slots[k] and maps[i]==S(events[k]),dict(row=ctl[i]))
    check('label-slot-52-untouched-until-the-list-paints',not f.read(LABELS+SLOT*12))
    check('f8-off-at-load',word('z7_iso_on')==0)
    others=[n for n in ('z7_slv_on','z7_ssn_on','z7_afo_mode','z7_wad_on','z7_fdm_mode') if n in sym]
    before={n:word(n) for n in others};settings=bytes(f.u.mem_read(S('z7_menu_settings'),44))
    act=acts[0][1] if acts else S('iso_toggle')|1
    f.call(act);a1=word('z7_iso_on');f.call(act);a2=word('z7_iso_on')
    check('OK-toggles-f8-ON-then-OFF',(a1,a2)==(1,0) and word('z7_iso_menu_toggles')==2,dict(after=(a1,a2)))
    check('OK-on-f8-leaves-%s-and-display-settings'%'-'.join(others),{n:word(n) for n in others}==before and
          settings==bytes(f.u.mem_read(S('z7_menu_settings'),44)),dict(before=before,after={n:word(n) for n in others}))
    # A:\Z7ISO.DAT through the module worker tick.
    def boot(data):
        assert restore() is f
        f.sound_files.pop(ISO_PATH,None)
        if data is not None:f.sound_files[ISO_PATH]=data
        tick()
    boot(record(1));check('worker-file-ON-loads-ON',word('z7_iso_on')==1 and word('z7_iso_loaded')==1)
    tick(6);check('worker-file-ON-not-rewritten',word('z7_iso_saves')==0 and f.sound_files[ISO_PATH]==record(1))
    boot(record(0));check('worker-file-OFF-loads-OFF',word('z7_iso_on')==0 and word('z7_iso_loaded')==1)
    boot(record(1,check=0));check('worker-damaged-file-stays-OFF',word('z7_iso_on')==0 and word('z7_iso_loaded')==2)
    boot(None);tick(6)
    check('worker-no-file-OFF-nothing-written',word('z7_iso_on')==0 and word('z7_iso_loaded')==2 and ISO_PATH not in f.sound_files)
    files=dict(f.sound_files)
    f.call(act);tick(3);check('worker-not-saved-before-two-quiet-ticks',ISO_PATH not in f.sound_files)
    tick();check('worker-saves-ON-16-byte-record',f.sound_files.get(ISO_PATH)==record(1) and word('z7_iso_saves')==1,
                 dict(file=f.sound_files.get(ISO_PATH,b'').hex()))
    f.call(act);tick(4)
    check('worker-saves-OFF',f.sound_files.get(ISO_PATH)==record(0) and word('z7_iso_saves')==2 and word('z7_iso_errors')==0)
    changed=sorted(k for k in set(f.sound_files)|set(files) if k!=ISO_PATH and f.sound_files.get(k)!=files.get(k))
    check('f8-writes-no-other-file',not changed,dict(changed=changed))
    check('no-Z7ISO0-or-Z7ISO1-journal',not any(k.upper().startswith('A:'+chr(92)+'Z7ISO') and k!=ISO_PATH for k in f.sound_files))
    # One stock window the gesture reads differs at load: the whole list stays Nikon's.
    if flip_window:
        windows=struct.unpack('<42I',bytes(f.u.mem_read(S('iso_matches.windows'),168)))
        at=windows[3*6]   # photo Auto ISO descriptor: data, not code the loader runs
        g,_=load(at);Sg=lambda n:g.base+sym[n]
        check('window-%08x-mismatch-list-stays-nikon-f8-off'%at,g.read(CS_OBJECT+40)==CS_META and g.read(CS_OBJECT+16)==CS_CALLBACKS and
              g.read(Sg('z7_iso_ready'))==0 and g.read(Sg('z7_iso_menu'))==BAD_WINDOW and g.read(Sg('z7_slv_menu'))==BAD_WINDOW,
              dict(meta=g.read(CS_OBJECT+40),status=g.read(Sg('z7_slv_menu'))))
    return checks


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--stock',type=Path,required=True,help='exact stock C 3.80 MAIN')
    p.add_argument('--module',type=Path,required=True,help='--iso-double-press or --wonderlantern build (Z7APP.BIN, module.json)')
    p.add_argument('--host',type=Path,help='module host build (module-host.emulator.*): adds the host-loader part')
    p.add_argument('--output',type=Path,required=True,help='result JSON')
    a=p.parse_args();t0=time.time()
    meta=json.loads((a.module/'module.json').read_text())
    assert meta['configuration'].get('iso_double_press'),'not an f8 build'
    result=audit(a.stock.read_bytes(),(a.module/'Z7APP.BIN').read_bytes(),meta)
    unit=result['count']
    if a.host:
        result['checks'].extend(integration(a.host,a.module))
        result['host']=str(a.host)
    result.update(count=len(result['checks']),unit_checks=unit,host_checks=len(result['checks'])-unit,seconds=round(time.time()-t0))
    a.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(passed=True,checks=result['count'],unit=unit,host=result['host_checks'],seconds=result['seconds'])))
if __name__=='__main__':main()
