"""Scoped original-Z7 trap-fire fixture (MIT). Real stock MAIN and linked code.

OS alarm/flag/clock, files and AF posting are supplied. Native input dispatcher,
half/full callbacks and AF report handler execute. Nikon's release-busy
condition set is read through the same bitmap the original predicate 0x100600C4
tests; that predicate executes here. No injected certificate. No camera, card,
hardware timing or physical capture proof.
"""
import argparse,hashlib,json,struct
from pathlib import Path
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_CPSR,UC_ARM_REG_PC
from audit_z7_capture_admission import Admission,STACK,STOP
from prepare_flash_review import ROOT,require_private_output

BASE=0xb5000000
REPORT=STACK+0x1000
EVENT=0x04260011
COND=0xa2903000
class FireUnit(Admission):
    def __init__(self,raw,m,p):
        self.m=m;self.calls_seen=[];self.context='setup';self.af_posts=[];self.wakes=[]
        self.alarm_starts=[];self.down_entries=0;self.up_entries=0;self.forwarded=[]
        self.publish_observed=[];self.rom_states=[];self.property_reads=[]
        self.file_fault=None;self.file_writes=0
        self.down_versions=[];self.up_versions=[];self.stuck=None
        super().__init__(raw)
        image=bytearray(p[64:64+m['image_bytes']])
        for off in m['relocations']:struct.pack_into('<I',image,off,BASE+struct.unpack_from('<I',image,off)[0])
        self.u.mem_map(BASE,(m['image_bytes']+m['bss_bytes']+4095)&~4095);self.u.mem_write(BASE,bytes(image))
        self.symbols=m['symbols'];self.clock=100
    def addr(self,n):return BASE+self.symbols[n]
    def get(self,n):return self.word(self.addr(n))
    def put(self,n,v):self.write(self.addr(n),v)
    def invoke(self,n,*args,context='input'):
        self.context=context
        return self.call(self.addr(n),*args)
    def ret(self,v):
        self.u.reg_write(UC_ARM_REG_CPSR,self.u.reg_read(UC_ARM_REG_CPSR)&~0x0600fc00)
        super().ret(v)
    def hook(self,u,a,size,c):
        args=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        if a in (0x1027c0da,0x1027c048,0x1027bfcc):
            assert self.context=='worker','file service outside worker'
            if a==0x1027c0da and self.file_fault=='open':self.ret(0x80000001);return
            if a==0x1027c048:
                self.file_writes+=1
                if self.file_fault=='short':
                    u.mem_write(args[3],struct.pack('<I',args[2]-1));self.ret(0);return
            if a==0x1027bfcc and self.file_fault=='close':self.ret(1);return
        if a==0x101ecfb0:raise AssertionError('trap entered SDK capture')
        if a in (0x10062a36,0x10060a0c):
            assert self.context=='input'
            if a==0x10062a36:self.down_entries+=1;self.down_versions.append(self.get('z7_tf_version')&1)
            else:self.up_entries+=1;self.up_versions.append(self.get('z7_tf_version')&1)
            # A Nikon edge that never returns: abandon the whole input call.
            if self.stuck==a:u.reg_write(UC_ARM_REG_PC,STOP|1);return
        if a in (0x10062a52,0x100609d8):self.forwarded.append(a)
        if a==0x1005f756:self.calls_seen.append(('input',args[0],self.context))
        if a==0x1005f7fc:
            assert self.context=='af';self.af_posts.append(args[:3]);self.ret(0);return
        if a==0x1017088c:
            self.wakes.append((args[:2],self.context))
            if self.context=='af':self.publish_observed.append((self.get('z7_tf_pending'),self.get('z7_tf_mail_epoch')))
            self.ret(1);return
        if a==0x10035ebc:self.ret(123);return
        if a==0x100363f4:self.alarm_starts.append(args[:2]);self.ret(0);return
        if a in (0x10036468,0x1017095a,0x10170944,0x1017093e):self.ret(1);return
        if a==0x104065a4:
            assert self.context=='worker','property on '+self.context
            self.property_reads.append(args[0]);self.ret(self.properties.get(args[0],0));return
        if self.context in ('af','alarm') and a in (0x101c3400,0x101c344c,0x101c345c,0x1027c0da,0x1027c048):
            raise AssertionError('forbidden callback service '+hex(a))
        super().hook(u,a,size,c)
    def prepare(self):
        for a in (0xa238c22c,0xa238c284,0xa238c238,0xa24e33f4,0xa238bb28,0xa24e2e24,0xa24e1b84,0xa24e2e20,0xa24e1b80,
                  0xa238b7c0,0xa238b878,0xa181f91c):self.write(a,0)
        for a in (0xa18b83c0,0xa201d510,0xa18237c6,0xa238b7c5,0xa238b87d):self.write(a&~3,0)
        self.write(0xa182ed2c,4);self.write(0xa183de04,4)
        self.write(0xa18b899c,COND);self.write(COND,0);self.write(0xa201d4ec,40)
        for i,fn in enumerate((0x10062a53,0x10062a37,0x10060a0d,0x100609d9,0x100609c7,0x100609b7)):
            self.write(0xa238c140+4*i,fn)
        self.write(0xa238c140+56,0x1005f78d)
        self.write(0xa238c1b4,self.addr('z7_pn_input_dispatch')|1)
        self.write(0xa1882a78,0x10061673)
        self.invoke('z7_tl_install',context='worker')
        self.invoke('z7_td_worker',context='worker')
    def edge(self,slot):
        # Nikon's button task stores the slot's one handler before signaling.
        self.write(0xa238c140+4*slot,(0x10062a53,0x10062a37,0x10060a0d,0x100609d9)[slot])
        if slot in (0,3):self.write(0xa18b89e0,int(slot==0));self.write(0xa238c22c,int(slot==0));self.write(0xa238c284,4 if slot==0 else 0)
        if slot in (1,2):self.write(0xa18b89e4,int(slot==1))
        self.invoke('z7_pn_input_dispatch',1<<slot)
    def focus(self,code=2,service=True):
        b=bytearray(0xbc);b[0]=code;b[1]=1;self.u.mem_write(REPORT,bytes(b))
        self.invoke('z7_tl_af',EVENT,REPORT,context='af')
        if service:self.invoke('z7_tf_input')
    def record(self):
        n=self.word(self.addr('z7_tf_log')+16);slot=(n-1 if n<=16 else 16+(n-17)%112)
        return struct.unpack('<34I',self.u.mem_read(self.addr('z7_tf_log')+64+slot*136,136))

def audit(module,out):
    m=json.loads((module/'module.json').read_text());p=(module/'Z7APP.BIN').read_bytes()
    raw=(ROOT/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    assert hashlib.sha256(p).hexdigest()==m['module_sha256']
    checks=[]
    def check(n,ok):assert ok,n;checks.append(n)
    def fresh():f=FireUnit(raw,m,p);f.prepare();return f
    def armed():f=fresh();f.invoke('z7_td_set',1,context='ui');f.edge(0);return f
    f=fresh();check('boot-Off',not f.get('z7_td_enabled'));f.focus();check('Off-no-down',f.down_entries==0)
    check('boot-conditions-bound-and-ready',f.get('z7_tf_conditions_bound')==1 and f.get('z7_tf_ready')==1)
    f=armed();f.focus();check('one-native-full-down',f.down_entries==1 and f.events[-1]==0x17)
    check('owe-up-before-native-down',f.get('z7_tf_owe_up')==1)
    check('publish-before-signal',f.publish_observed==[(1,1)])
    check('one-original-Nikon-AF-post',len(f.af_posts)==1)
    for i in range(120):f.clock+=33;f.focus(i%2*2)
    check('30Hz-flicker-one-down',f.down_entries==1)
    f.edge(3);check('full-up-before-half-up',f.events[-2:]==[0x19,0x18] and not f.get('z7_tf_owe_up'))
    f.edge(0);f.focus();check('release-and-new-half-one-more',f.down_entries==2)
    f=armed();f.focus();f.invoke('z7_td_set',0,context='ui');f.invoke('z7_tf_input')
    check('Off-still-sends-up',f.up_entries==1 and f.record()[8]==6)
    f=armed();f.focus();f.edge(1);check('physical-takeover-no-second-down',f.down_entries==1 and not f.get('z7_tf_owe_up') and f.get('z7_tf_physical')==1)
    f.edge(2);check('physical-up-forwarded-once',f.up_entries==1 and f.events.count(0x17)==1 and f.events.count(0x19)==1)
    f=armed();f.focus();f.clock+=200;f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    check('timer-up',f.up_entries==1 and f.record()[8]==2)
    f=armed();f.focus();f.clock+=10;f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    check('stale-alarm-does-not-shorten-new-hold',f.up_entries==0 and f.alarm_starts[-1][1]==190)
    f.put('z7_tf_watchdog',1);f.invoke('z7_tf_input')
    check('stale-worker-wake-does-not-shorten-new-hold',f.up_entries==0)
    f=armed();f.focus();f.clock+=1500;f.invoke('z7_td_worker',context='worker');f.invoke('z7_tf_input')
    check('worker-watchdog-up',f.up_entries==1 and f.record()[8]==4)
    f=armed();f.focus();f.write(0xa238c238,1);f.clock+=200;f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    check('inhibit-keeps-up-debt',f.up_entries==1 and f.get('z7_tf_owe_up')==1 and f.events.count(0x19)==0)
    f.write(0xa238c238,0);f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    check('inhibit-clear-up',f.up_entries==2 and not f.get('z7_tf_owe_up'))
    f=armed();f.focus(service=False);f.clock+=67;f.invoke('z7_tf_input')
    check('67ms-stale-refusal-spends-epoch',f.down_entries==0 and f.record()[5]==1)
    f.focus();check('no-stale-retry',f.down_entries==0)
    f=fresh();f.write(0xa18b89e0,1);f.invoke('z7_td_set',1,context='ui');f.focus()
    check('On-with-held-half-does-not-arm',f.down_entries==0)
    gates=[('MF',0xa24e33f4,1),('half',0xa18b89e0,0),('full',0xa18b89e4,1),
      ('inhibit',0xa238c238,1),('movie-byte',0xa201d510,1),('menu-state',0xa182ed2c,1),
      ('playback-state',0xa183de04,1),('SDK-capture',0xa18b83c0,1),('SDK-slot',0xa238bb28,1),
      ('release-continuous',0xa24e2e20,1),('self-timer',0xa24e1b80,1),('BODY-source',0xa238c22c,3),
      ('AF-source',0xa238c284,5),('native-capture-A',0xa238b7c0,1),('native-capture-B',0xa238b878,1)]
    for n,a,v in gates:
        f=armed();f.write(a,v);f.focus();check('gate-'+n,f.down_entries==0 and f.record()[5]==3)
    for n in ('z7_pn_mode','z7_pm_running','z7_pm_requested','z7_pn_job_active','z7_pn_full_pending','z7_pn_full_owned','z7_pn_exposure_owned','z7_tf_properties'):
        f=armed();f.put(n,0 if n=='z7_tf_properties' else 1);f.focus();check('gate-'+n,f.down_entries==0 and f.record()[5]==3)
    # 0x209 keeps the last continuous speed while single frame is selected, and
    # 0x008 copies exposure compensation (it read 6 on the camera): neither refuses.
    for n,a,v in (('continuous-speed-0x209-2',0xa24e2e24,2),('EV-copy-0x008-plus-1',0xa24e1b84,6),
                  ('EV-copy-0x008-minus-1',0xa24e1b84,0xfffffffa)):
        f=armed();f.write(a,v);f.focus();check(n+'-does-not-refuse',f.down_entries==1 and f.record()[5]==0)
    # Camera state at every 4fb6f5b0 refusal: MF, half held, single frame
    # (0x208 0, 0x007 0, 0x209 0), 0x008 = 6, BODY 1, AF mask 4, shutter field 42.
    f=fresh();f.put('z7_tf_properties',0);f.write(0xa24e1b84,6)
    f.invoke('z7_td_worker',context='worker');ready=f.get('z7_tf_properties')==1
    f.invoke('z7_td_set',1,context='ui');f.edge(0);f.write(0xa201d4ec,42);f.focus();r=f.record()
    check('camera-4fb6f5b0-refused-state-now-fires',ready and f.down_entries==1 and r[5]==0 and
          r[13:34]==(0,1,0,0,0,0,4,4,0,0,0,0,0,0,1,4,0,0,0,1,42))
    # Nikon's release list writes continuous as 0x208 1 plus a 0x209 speed and
    # the self-timer as 0x007 1; each refuses.
    for n,writes in (('CL',((0xa24e2e20,1),(0xa24e2e24,0))),('CH',((0xa24e2e20,1),(0xa24e2e24,1))),
                     ('CH-extended',((0xa24e2e20,1),(0xa24e2e24,2))),('self-timer-key-7',((0xa24e1b80,1),))):
        f=armed()
        for a,v in writes:f.write(a,v)
        f.focus();check('release-'+n+'-refuses',f.down_entries==0 and f.record()[5]==3)
    # The readiness binding compares Nikon's getter for 0x208 and 0x007 with these words.
    f=fresh();f.put('z7_tf_properties',0);f.properties[0x208]=1;f.invoke('z7_td_worker',context='worker')
    check('release-binding-mismatch-not-ready',f.get('z7_tf_properties')==0 and 0x208 in f.property_reads and 7 in f.property_reads)
    f=armed();f.focus();r=f.record()
    check('plain-MF-single-frame-fires-without-injection',f.down_entries==1 and r[5]==0 and r[31]==0 and r[33]==40)
    for bit in (8,9,10,0x11):
        f=armed();f.write(COND,1<<bit);f.focus()
        check('gate-release-busy-condition-%x'%bit,f.down_entries==0 and f.record()[5]==3 and f.record()[31]==1<<bit)
    for bit in (0,1,7,11,16,18,31):
        f=armed();f.write(COND,1<<bit);f.focus()
        check('other-condition-%d-does-not-refuse'%bit,f.down_entries==1)
    for n,v in (('Time',0),('Bulb',1)):
        f=armed();f.write(0xa201d4ec,v);f.focus()
        check('gate-shutter-'+n,f.down_entries==0 and f.record()[5]==3 and f.record()[33]==v)
    f=armed();f.write(0xa201d4ec,2);f.focus();check('shutter-value-2-fires',f.down_entries==1)
    for n,v in (('null',0),('ROM',0x10000000),('unaligned',COND+2)):
        f=armed();f.write(0xa18b899c,v);f.focus()
        check('condition-pointer-'+n+'-refuses',f.down_entries==0 and f.record()[31]==0xffffffff)
    f=fresh();f.write(0xa18b899c,0);f.put('z7_tf_conditions_bound',0);f.invoke('z7_td_worker',context='worker')
    check('unbound-conditions-not-ready',f.get('z7_tf_ready')==0)
    # The original predicate reads the same bitmap. The admission fixture
    # supplies it as a boundary; remove that so Nikon's code runs on each bit.
    f=fresh();f.boundaries.pop(0x100600c4);assert 0x1005fc66 not in f.boundaries
    for bit in (8,9,10,0x11,3):
        for v in (0,1<<bit):
            f.write(COND,v);f.context='input'
            check('original-predicate-%x-%s'%(bit,'set' if v else 'clear'),f.call(0x100600c4,bit)==int(bool(v)))
    FOREIGN=0x10099991
    for a,v in ((0xa238c1b4,0),(0xa238c140,FOREIGN),(0xa238c144,FOREIGN),(0xa238c148,FOREIGN),(0xa238c14c,FOREIGN),
                (0xa238c178,0),(0xa1882a78,0)):
        f=armed();f.write(a,v);f.focus();check('binding-change-'+hex(a),not f.get('z7_td_enabled') and f.down_entries==0)
    # Camera log 3271b623: after power-on the input slots stay 0 until each
    # button edge first happens. a14 must turn ON and fire from cold slots.
    f=fresh()
    for s in range(4):f.write(0xa238c140+4*s,0)
    f.invoke('z7_tl_worker',context='worker');f.invoke('z7_td_set',1,context='ui');f.invoke('z7_tf_input')
    check('cold-slots-a14-stays-ON',f.get('z7_td_enabled')==1 and f.get('z7_tf_ready')==1)
    check('cold-slots-full-slots-still-empty-before-fire',f.word(0xa238c144)==0 and f.word(0xa238c148)==0)
    f.edge(0);f.focus()
    check('cold-slots-fire-stores-Nikon-full-down',f.down_entries==1 and f.word(0xa238c144)==0x10062a37 and f.events[-1]==0x17)
    f.clock+=200;f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    check('cold-slots-up-stores-Nikon-full-up',f.up_entries==1 and f.word(0xa238c148)==0x10060a0d and not f.get('z7_tf_owe_up'))
    f=armed();f.focus();f.write(0xa238c148,FOREIGN);f.clock+=200;f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    check('foreign-up-slot-keeps-debt',f.up_entries==0 and f.get('z7_tf_owe_up')==1 and f.word(0xa238c148)==FOREIGN)
    f.write(0xa238c148,0);f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    check('foreign-up-slot-cleared-then-up',f.up_entries==1 and not f.get('z7_tf_owe_up'))
    f=fresh();f.write(0xa238c178,0);n=len(f.wakes);f.invoke('z7_td_set',1,context='ui')
    check('no-wake-without-slot14-drain',len(f.wakes)==n)
    f=armed();f.focus();f.invoke('z7_td_pack',f.addr('z7_tl_log'),STACK+0x100,context='worker')
    check('fire-trailer-magic',f.word(f.addr('z7_tf_file')+41432)==0x4654375a)
    f=armed();f.focus();f.clock+=200;f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    f.edge(0);f.focus();check('duplicate-half-down-without-real-up-cannot-rearm',f.down_entries==1)
    f=armed();f.focus();f.edge(1);f.write(0xa238c238,1);f.edge(2)
    check('inhibited-physical-up-restores-debt',f.get('z7_tf_owe_up')==1)
    f.write(0xa238c238,0);f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    check('physical-up-debt-cleans-after-inhibit',f.events.count(0x19)==1 and not f.get('z7_tf_owe_up'))
    f=armed();f.invoke('z7_tf_input');check('early-Nikon-wake-before-mailbox-does-not-fire',f.down_entries==0)
    f.focus(service=False);check('new-wake-retains-mailbox',f.get('z7_tf_pending')==1)
    f.invoke('z7_tf_input');check('later-input-wake-fires-once',f.down_entries==1)
    f=armed();f.focus(service=False);f.edge(3)
    check('half-release-invalidates-pending-report',f.down_entries==0 and f.record()[5]==3)
    f=armed();f.focus();f.clock+=200;f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    f.clock+=100;f.invoke('z7_tf_still',123,context='still');f.invoke('z7_tf_input')
    check('late-still-observation-recorded-after-up',f.record()[9]==400 and f.record()[12]==123 and f.up_entries==1)
    check('hold-duration-200ms',f.record()[7]-f.record()[6]==200)
    f=armed();f.focus();f.invoke('z7_td_set',0,context='ui');f.invoke('z7_tf_input');f.invoke('z7_pn_set_mode',1)
    check('pixel-path-free-after-disabled-cleanup',not f.get('z7_tf_owe_up'))
    f=armed();f.focus();f.invoke('z7_td_set',0,context='ui');f.invoke('z7_pn_set_mode',1)
    check('pixel-arm-refused-while-cleanup-owed',f.get('z7_pn_mode')==0)
    f=armed();f.focus();f.write(0xa201d510,0x100)
    check('movie-gate-is-byte-not-word',f.invoke('z7_tf_gates',STACK+0x200,context='input')==0)
    f=fresh();f.edge(0);f.edge(1);f.edge(2);f.edge(3)
    check('Off-physical-edges-unchanged',f.events==[0x16,0x17,0x19,0x18])
    f=armed();f.write(0xa24e33f4,1);f.focus();f.edge(1);f.edge(2)
    check('AF-S-normal-physical-shot-remains',f.down_entries==1 and f.events[-2:]==[0x17,0x19])
    f=armed();f.focus();f.write(0xa238c238,1);f.edge(3)
    check('inhibited-half-up-still-attempts-up-first',f.calls_seen[-2:]==[('input',4,'input'),('input',8,'input')] and f.get('z7_tf_owe_up'))
    f=armed();f.write(0xa181f91c,0xa2901000);f.write(0xa2901000,4);f.write(0xa2901004,1)
    f.write(0xa2901008,1);f.write(0xa290100c,0xa2901100);f.write(0xa2901100,0xa1833548)
    f.focus();check('owned-menu-refuses',f.down_entries==0 and f.record()[5]==3)
    # Exact legacy prefix and the new trailer go through the real logger worker.
    from decode_z7_trap_log import decode
    f=armed();f.focus()
    for t in (5000,9000):f.clock=t;f.invoke('z7_tl_worker',context='worker')
    data=f.files['A:\\Z7TRAP.DAT'];decoded=decode(data)
    check('worker-serializes-59032-bytes',len(data)==59032 and decoded['fire']['count']==1 and decoded['fire']['version']==5)
    check('ready-parts-all-set',all(decoded['fire']['ready_parts'].values()) and decoded['fire']['alarm_id']==123)
    check('legacy-header-layout-preserved',struct.unpack_from('<4I',data)==(0x4c54375a,1,88,68))
    # A fire-only change must be saved even if all three logger counts are unchanged.
    f.invoke('z7_tf_input');f.clock=13000;f.invoke('z7_tl_worker',context='worker')
    f.clock=20000;f.invoke('z7_tl_worker',context='worker')
    check('cleanup-change-saved',f.get('z7_tl_saves')>=2)
    f.put('z7_tl_saves',40);f.clock+=20000;f.invoke('z7_tl_worker',context='worker')
    check('40-save-cap',f.file_writes==2)
    for fault in ('open','short','close'):
        f=armed();f.focus();f.file_fault=fault
        for t in (5000,9000):f.clock=t;f.invoke('z7_tl_worker',context='worker')
        check('file-'+fault+'-error',f.get('z7_tl_errors')==1 and f.get('z7_tl_saves')==0)
        f.file_fault=None;f.clock=19000;f.invoke('z7_tl_worker',context='worker')
        check('file-'+fault+'-bounded-retry',f.get('z7_tl_saves')==1)
    # v4 diagnostics. Camera build 6eb9b12b never saved again after 16 s while a
    # half-press was held; a call that never returned inside the record bracket
    # would do that. Nikon's edges now run with the bracket closed.
    def D(f,i):return f.word(f.addr('z7_tf_log')+17472+4*i)
    f=armed();f.focus()
    check('v4-full-down-entered-outside-record-bracket',f.down_versions==[0])
    check('v4-stage-hold-timer-after-down',D(f,0)==5 and D(f,16)==1 and D(f,17)==1 and D(f,10)==1)
    check('v4-arm-report-publish-counted',D(f,11)==1 and D(f,12)==0 and D(f,6)==1 and D(f,7)==0 and D(f,8)==1)
    f.clock+=200;f.invoke('z7_tf_alarm_callback',0,context='alarm');f.invoke('z7_tf_input')
    check('v4-full-up-entered-outside-record-bracket',f.up_versions==[0] and D(f,0)==7 and D(f,18)==1 and D(f,19)==1 and D(f,9)==1)
    f.focus();check('v4-second-report-skip-reasons',D(f,7)==17 and D(f,8)==1 and D(f,6)==2)
    f=fresh();f.edge(0);f.focus()
    check('v4-why-not-armed-and-report-unused',D(f,12)==3 and D(f,11)==0 and D(f,7)==3 and D(f,8)==0)
    f=armed();f.stuck=0x10062a36;f.focus();f.stuck=None
    check('v4-stuck-full-down-leaves-stage-3',D(f,0)==3 and D(f,16)==1 and D(f,17)==0 and f.get('z7_tf_version')%2==0)
    for t in (5000,9000):f.clock=t;f.invoke('z7_tl_worker',context='worker')
    g=decode(f.files['A:\\Z7TRAP.DAT'])['fire']
    check('v4-stuck-full-down-still-saved',g['diag']['stage']==3 and g['diag']['down_returns']==0 and g['owe_up']
          and g['attempts'][0]['result']==0 and g['diag']['slot1']=='0x10062a37')
    f=armed();f.focus();f.put('z7_tf_version',f.get('z7_tf_version')+1)
    for t in (5000,9000):f.clock=t;f.invoke('z7_tl_worker',context='worker')
    check('v4-open-bracket-refuses-pack',f.file_writes==0 and D(f,14)==1)
    f.put('z7_tf_version',f.get('z7_tf_version')+1);f.clock=9100;f.invoke('z7_tl_worker',context='worker')
    g=decode(f.files['A:\\Z7TRAP.DAT'])['fire']['diag']
    check('v4-refused-pack-retried-without-new-events',f.file_writes==1 and g['pack_refused']==1 and 'pack refused' in g['save_why_reasons'])
    f=fresh()
    for t in range(1000,26000,1000):f.clock=t;f.focus(0);f.invoke('z7_tl_worker',context='worker')
    check('v4-never-quiet-AF-stream-forced-save-at-20s',f.file_writes==1 and D(f,15)==1)
    check('v4-worker-and-input-heartbeat',D(f,4)==26 and D(f,5)==25000 and D(f,2)==25 and D(f,3)==25000)
    # Execute the actual original property getter and descriptor tables.
    from audit_splash_image import NativePNG
    native=NativePNG(raw);native.u.mem_map(0xa2400000,0x200000)
    for key,addr in ((7,0xa24e1b80),(8,0xa24e1b84),(0x208,0xa24e2e20),(0x209,0xa24e2e24)):
        for v in (0,1,2,0x12345678):
            native.u.mem_write(addr,struct.pack('<I',v))
            check('native-property-%x-%x'%(key,v),native.call(0x104065a4,key)==v)
    result=dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],stock_sha256=hashlib.sha256(raw).hexdigest(),
      release_busy_conditions='0x100600C4 set bits 8, 9, 10, 0x11 refuse; names not proved',
      shutter_display='0xA201D4EC 0 Time, 1 Bulb refuse',scope=__doc__)
    out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(passed=True,count=len(checks))))
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();audit(a.module,require_private_output(a.output))
if __name__=='__main__':main()
