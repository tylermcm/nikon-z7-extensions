"""Original-Z7 input/admission ROM probe, with explicit supplied services (MIT).

Executes the actual state getters, bitmask helpers, shutter callbacks and SDK
entry. Optional module mapping executes the failed RAM-copy candidate too.
RAM starts zero except named inputs; AF hardware, OS and sensor services are
supplied. No camera/card access or proof of physical capture/recovery.
"""
import argparse,hashlib,json,re,struct
from pathlib import Path
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_HOOK_CODE,UC_HOOK_MEM_READ_UNMAPPED,UC_HOOK_MEM_WRITE_UNMAPPED
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
from prepare_flash_review import ROOT,require_private_output

BASE,STOP,STACK,MOD=0x10020000,0x0ff00000,0xa8000000,0xa4000000
BODY,AF=0xa238c22c,0xa238c284

class Admission:
    def __init__(self,raw,module=None):
        self.u=Uc(UC_ARCH_ARM,UC_MODE_THUMB);u=self.u
        u.mem_map(BASE,(len(raw)+4095)&~4095);u.mem_write(BASE,raw)
        u.mem_map(STOP,4096);u.mem_map(STACK,0x10000)
        self.calls=[];self.events=[];self.readiness=1;self.af_record=False
        self.clock=1000;self.requests=[];self.input_calls=[];self.files={};self.path=None;self.silent=1
        self.properties={0x1804:0};self.property_writes=[];self.pool=None
        text=(ROOT/'z7-native-modules/plugins/precap_af_metadata.h').read_text()
        self.boundaries={int(t,16)&~1:0 for off,t in re.findall(r'\{(0x[0-9a-f]+)u,(0x[0-9a-f]+)u\}',text) if int(off,16)<0x42e}
        # These must execute real ROM, never be substituted by a guessed role.
        for a in (0x101edef6,0x10061202,0x10060e10,0x10062484):self.boundaries.pop(a)
        self.boundaries[0x101edfbc]=1
        self.boundaries.update({0x10165346:0,0x10062994:0,0x1016fef2:0,0x1005e820:0,0x10170944:0,0x1017093e:0,
            0x101ed3de:0,0x101e9f38:0,0x1027bfcc:0})
        self.symbols={}
        if module:
            m=json.loads((module/'module.json').read_text());packet=(module/'Z7APP.BIN').read_bytes()
            assert hashlib.sha256(packet).hexdigest()==m['module_sha256']
            image=bytearray(packet[64:64+m['image_bytes']])
            for off in m['relocations']:struct.pack_into('<I',image,off,struct.unpack_from('<I',image,off)[0]+MOD)
            u.mem_map(MOD,(m['image_bytes']+m['bss_bytes']+4095)&~4095);u.mem_write(MOD,bytes(image))
            self.symbols=m['symbols'];self.meta=m
        u.hook_add(UC_HOOK_MEM_READ_UNMAPPED|UC_HOOK_MEM_WRITE_UNMAPPED,self.map_ram)
        u.hook_add(UC_HOOK_CODE,self.hook)
    def map_ram(self,u,access,address,size,value,context):
        if not 0xa0000000<=address<0xe0000000:return False
        u.mem_map(address&~0xfff,4096);return True
    def write(self,address,value):
        try:self.u.mem_read(address,4)
        except Exception:self.u.mem_map(address&~0xfff,4096)
        self.u.mem_write(address,struct.pack('<I',value))
    def word(self,address):return struct.unpack('<I',bytes(self.u.mem_read(address,4)))[0]
    def put(self,name,value):self.write(MOD+self.symbols[name],value)
    def ret(self,value):self.u.reg_write(UC_ARM_REG_R0,value);self.u.reg_write(UC_ARM_REG_PC,self.u.reg_read(UC_ARM_REG_LR))
    def setup_pool(self,mb=300,big=None):
        # Image pool 0x10 model (as audit_z7_pixel_nikon.py): count = free // size,
        # lease -> record {owner, node}, node {address, capacity}; free gives it back.
        base,total=0xb5f00000,mb<<20
        self.write(0xa1f1d98c+0x10*0x68+4,base);self.write(0xa1f1d98c+0x10*0x68+8,total)
        self.pool=dict(base=base,next=base,total=total,free=total,rec=0xa3f00000,live={},big=big,leases=0,frees=0)
    def pool_call(self,u,address):
        P=self.pool;r0,r1,r2=(u.reg_read(x) for x in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2))
        if address==0x100d8654:
            if r1==0x56ac000 and P['big'] is not None:self.ret(P['big']);return
            self.ret(P['free']//r1 if r0==0x10 and r1 else 0);return
        if address==0x100d85a8:
            if r1!=0x10 or not r2 or r2>P['free']:self.ret(0);return
            a=P['next'];P['next']+=r2;P['free']-=r2;rec=P['rec'];P['rec']+=16;P['leases']+=1
            for k,v in enumerate((r0,rec+8,a,r2)):self.write(rec+4*k,v)
            P['live'][rec]=r2;self.ret(rec);return
        if r1==0x10 and r0 in P['live']:
            P['free']+=P['live'].pop(r0);P['frees']+=1
            if not P['live']:P['next']=P['base'];P['free']=P['total']
        self.ret(1)
    def hook(self,u,address,size,context):
        self.trace=(getattr(self,'trace',[])+[hex(address)])[-16:]
        if self.pool is not None and address in (0x100d85a8,0x100d85f2,0x100d8654):self.pool_call(u,address);return
        if address==0x1005f756:self.input_calls.append(u.reg_read(UC_ARM_REG_R0))
        if address==0x101ecfb0:self.requests.append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0),20)))
        if address==0x1016468a and u.reg_read(UC_ARM_REG_R0) in self.properties:
            self.ret(self.properties[u.reg_read(UC_ARM_REG_R0)]);return
        if address==0x101645ec:
            k,v=u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)
            self.properties[k]=v;self.property_writes.append((k,v));self.ret(0);return
        if address==0x101f50cc:
            u.mem_write(u.reg_read(UC_ARM_REG_R0),struct.pack('<2I',0,self.clock));self.ret(0);return
        if address==0x1027c0da:
            p=u.reg_read(UC_ARM_REG_R0);s=bytes(u.mem_read(p,128)).split(b'\0')[0].decode();self.path=s;self.files[s]=b'';self.ret(1);return
        if address==0x1027c048:
            data=bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1),u.reg_read(UC_ARM_REG_R2)))
            self.files[self.path]+=data;u.mem_write(u.reg_read(UC_ARM_REG_R3),struct.pack('<I',len(data)));self.ret(0);return
        if self.af_record and address in (0x10061810,0x1006211c,0x10060e18,0x1016533c):self.ret(0);return
        if self.af_record and address==0x100621fe:
            # Publication boundary after the native AF mask helper has run.
            u.reg_write(UC_ARM_REG_R0,u.reg_read(UC_ARM_REG_R0));u.emu_stop();return
        if address==0x10060356:self.ret(self.readiness);return
        if address in self.boundaries:
            args=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
            self.calls.append((address,args))
            if address==0x10062994:self.events.append(args[0])
            self.ret(self.silent if address==0x1016fef2 and args[0]==0x576 else self.boundaries[address])
    def call(self,address,*args):
        for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),args):self.u.reg_write(reg,value)
        self.u.reg_write(UC_ARM_REG_SP,STACK+0xff00);self.u.reg_write(UC_ARM_REG_LR,STOP|1)
        try:self.u.emu_start(address|1,STOP,count=1000000)
        except Exception:
            print('probe-failed',hex(address),hex(self.u.reg_read(UC_ARM_REG_PC)),self.calls[-4:],self.trace);raise
        pc=self.u.reg_read(UC_ARM_REG_PC)
        assert pc==STOP or (self.af_record and pc==0x100621fe),hex(pc)
        return self.u.reg_read(UC_ARM_REG_R0)

def audit(raw,module):
    checks=[]
    def check(name,ok):assert ok,name;checks.append(name)
    def unit():
        f=Admission(raw,module);f.write(BODY,0);f.write(AF,0);return f
    for body,af in ((1,4),(1,5),(0,0),(0,1),(0,4),(2,0)):
        f=unit();f.write(BODY,body);f.write(AF,af)
        check('native-body-getter-%d-%d'%(body,af),f.call(0x10061202)==body)
        check('native-AF-getter-%d-%d'%(body,af),f.call(0x10060e10)==af)
        request=STACK+0x100;f.u.mem_write(request,bytes([0,0,0,0])+struct.pack('<4I',0,1,0,8))
        check('native-admission-%d-%d'%(body,af),f.call(0x101ecfb0,request,STOP|1)==(0 if not body and not af else 0x1c))
    f=unit();f.call(0x10062080,1)
    check('native-body-setter-sets-body-bit-one-only',f.word(BODY)==1 and f.word(AF)==0)
    f.call(0x100609d8)
    check('native-half-up-clears-body-bit-one-and-notifies-18',f.word(BODY)==0 and f.events==[0x18])
    f=unit();f.call(0x10062a52)
    check('native-half-down-notifies-16',f.events==[0x16])
    for initial in (0,1):
        f=unit();f.properties[0x1804]=initial
        f.boundaries.pop(0x101ebfee);request=STACK+0x100
        f.u.mem_write(request,bytes([0,0,2,0])+struct.pack('<4I',0,1,0,8))
        result=f.call(0x101ecfb0,request,STOP|1)
        check('native-AF-selector-two-setup-%d'%initial,result==0 and f.properties[0x1804]==2 and f.property_writes==[(0x1804,2)])
        f.boundaries.pop(0x101edf7e);f.call(0x101edf7e)
        check('native-AF-selector-two-restores-owned-value-%d'%initial,f.properties[0x1804]==initial)
    f=unit();f.boundaries.pop(0x101ebfee);f.call(0x101ebfee,2);f.properties[0x1804]=1
    f.boundaries.pop(0x101edf7e);f.call(0x101edf7e)
    check('native-AF-selector-restore-preserves-external-change',f.properties[0x1804]==1)
    for mask,initial,expected in ((4,0,4),(1,4,5),(4,1,5)):
        f=unit();f.write(AF,initial);record=STACK+0x200;f.write(record,mask);f.af_record=True
        f.call(0x100621c0,record)
        check('native-AF-provider-sets-mask-%d-on-%d'%(mask,initial),f.word(AF)==expected and f.word(BODY)==0)
    if module and 'z7_pcp_af_capture' in unit().symbols:
        for mask in (4,5):
            f=unit();f.write(BODY,1);f.write(AF,mask);f.write(0xa1f90aa4,0x80000000)
            for n,v in [('z7_pcp_state',2),('z7_pcp_window_index',1),('z7_pcp_slots',8),('z7_pre_installed',2)]:f.put(n,v)
            f.write(0xa23435e4,MOD|1)
            result=f.call(MOD+f.symbols['z7_pcp_af_capture'])
            check('failed-copy-reproduces-camera-body1-AF%d'%mask,result==0x1c)
            # Generation zero, base record offset 60; fields 21/22 were mislabeled AF.
            g=MOD+f.symbols['z7_pcp_log']+60
            check('failed-copy-bypassed-body-not-AF%d'%mask,f.word(g+21*4)==1 and f.word(g+22*4)==1 and f.word(AF)==mask)
    if module and 'z7_pcp_half_owned' in unit().symbols:
        owned_checks(raw,module,check)
    return checks

def owned_checks(raw,module,check):
    def fresh():
        f=Admission(raw,module);f.write(BODY,0);f.write(AF,0)
        for n,v in [('z7_pcp_state',1),('z7_pcp_window_index',1),('z7_pcp_slots',8),('z7_pcp_slot_bytes',16<<20),('z7_pre_installed',2)]:f.put(n,v)
        for n,cb in enumerate((0x10062a53,0x10062a37,0x10060a0d,0x100609d9)):f.write(0xa238c140+n*4,cb)
        f.write(0xa23435e4,MOD|1);return f
    def sym(f,n):return MOD+f.symbols[n]
    def word(f,n):return f.word(sym(f,n))
    def edge(f,flags,physical):f.write(0xa1f90aa4,physical);f.call(sym(f,'z7_pn_input_dispatch'),flags)
    def tick(f):f.call(sym(f,'z7_pcp_worker'));f.clock+=100
    def half(f):edge(f,1,0x80000000)
    def finish(f):
        for _ in range(4):tick(f)
    f=fresh();f.write(0xa1f90aa4,0x80000000);tick(f)
    check('owned-requires-a-fresh-input-edge',not f.requests)
    f=fresh();half(f)
    check('owned-half-down-suppresses-competing-native-event',word(f,'z7_pcp_half_owned')==1 and not f.input_calls and not f.events and f.word(BODY)==0 and f.word(AF)==0)
    tick(f)
    check('owned-start-executes-stock-SDK-successfully',word(f,'z7_pcp_state')==2 and len(f.requests)==1 and f.requests[0]==bytes([0,0,2,0])+struct.pack('<4I',0,1,0,8))
    check('owned-profile-has-no-relocated-SDK-buffer','z7_pcp_af_code' not in f.symbols)
    edge(f,2,0xc0000000);tick(f)
    check('owned-full-press-freezes-and-is-not-forwarded',word(f,'z7_pcp_state')==3 and not f.input_calls)
    edge(f,4,0x80000000);edge(f,8,0)
    check('owned-up-edges-defer-until-drained',word(f,'z7_pcp_release_pending')==12 and not f.input_calls)
    f.call(0x10062080,1);f.write(0xa18b83c0,2);tick(f);tick(f)
    check('owned-native-busy-state-defers-release',not f.input_calls and word(f,'z7_pcp_release_pending')==12)
    f.write(0xa18b83c0,0);finish(f)
    check('owned-drain-forwards-full-up-then-half-up-once',f.input_calls==[12] and f.events[-2:]==[0x19,0x18] and f.word(BODY)==0 and word(f,'z7_pcp_release_pending')==0)
    finish(f);check('owned-releases-are-not-replayed',f.input_calls==[12])
    from decode_z7_precap_run import decode
    log=decode(f.files['A:\\Z7PCAP.DAT'])
    check('owned-v7-records-real-admission-and-balanced-input',log['header']['version']==8 and log['header']['input']==dict(half_downs=1,half_ups=1,release_pending=0,early_fulls=0) and list(log['generations'][0]['admission'].values())==[0,0,0,0,1])
    hv=log['header']['halves']
    check('owned-v7-logs-each-half-callback-with-raw-words',log['header']['hook']['half_seen']==2 and log['header']['hook']['dispatches']>=4 and
          [(e['kind'],e['why']) for e in hv]==[('half-down',0),('half-up',0)] and hv[0]['sw0']==0x80000000 and hv[0]['window']>0)
    f=fresh();half(f);edge(f,2,0xc0000000);edge(f,4,0x80000000);edge(f,8,0);finish(f)
    check('owned-too-quick-full-press-does-not-start-foreign-capture',not f.requests and word(f,'z7_pcp_early_fulls')==1 and word(f,'z7_pcp_half_owned')==0 and f.input_calls==[12])
    f=fresh();half(f);tick(f);edge(f,8,0);half(f);tick(f)
    check('owned-rapid-repress-cannot-overtake-deferred-up',not f.input_calls and word(f,'z7_pcp_half_owned')==1 and word(f,'z7_pcp_rearm_block')==1 and len(f.requests)==1)
    edge(f,8,0);finish(f)
    check('owned-rapid-repress-is-balanced-after-final-release',f.input_calls==[8] and word(f,'z7_pcp_release_pending')==0 and word(f,'z7_pcp_half_owned')==0)
    # All failed starts retain Nikon's predicates; no broad busy bypass.
    for body,af,ready in ((1,0,1),(0,4,1),(0,5,1),(0,0,0)):
        f=fresh();half(f);f.write(BODY,body);f.write(AF,af);f.readiness=ready;tick(f)
        check('owned-preserves-native-refusal-%d-%d-%d'%(body,af,ready),word(f,'z7_pcp_state')==1 and word(f,'z7_pcp_rearm_block')==1)
        edge(f,8,0);finish(f)
        check('owned-refusal-does-not-strand-half-press-%d-%d-%d'%(body,af,ready),word(f,'z7_pcp_half_owned')==0 and f.input_calls==[8])
    # A half-press refused before ownership (Dec 2 camera run) is logged with its reasons.
    f=fresh();f.write(BODY,1);f.write(AF,4);half(f)
    check('owned-refused-half-down-is-forwarded',word(f,'z7_pcp_half_owned')==0 and f.input_calls==[1])
    for _ in range(25):tick(f)
    log=decode(f.files['A:\\Z7PCAP.DAT']);e=log['header']['halves'][-1]
    check('owned-refused-half-down-logs-why-and-raw-words',e['kind']=='half-down' and e['why']==(1<<15|1<<16) and e['body']==1 and e['busy']==4)
    # Camera run Dec 2 (28f200dc): the switch word lags the callbacks. It reads
    # released (0x200) at the half-down callback and pressed at the half-up one.
    f=fresh();edge(f,1,0x200)
    check('owned-lagging-switch-word-still-owns-the-half-down',word(f,'z7_pcp_half_owned')==1 and not f.input_calls)
    tick(f)
    check('owned-lagging-switch-word-starts-the-burst',word(f,'z7_pcp_state')==2 and len(f.requests)==1)
    f.write(0xa1f90aa4,0x80000200);edge(f,8,0x80000200);finish(f)
    check('owned-half-up-ends-the-burst-though-the-switch-word-still-reads-pressed',word(f,'z7_pcp_state')==1 and
          word(f,'z7_pcp_half_owned')==0 and f.input_calls==[8] and word(f,'z7_pcp_release_pending')==0)
    f.write(0xa1f90aa4,0x200);finish(f);edge(f,1,0x200);tick(f)
    # Version 8: the ring is leased at the owned press and returned after each burst.
    f=fresh();f.setup_pool();f.put('z7_pcp_slots',0);edge(f,1,0x200);tick(f)
    check('owned-ring-is-leased-at-the-press',word(f,'z7_pcp_state')==2 and word(f,'z7_pcp_slots')==8 and len(f.pool['live'])==8 and len(f.requests)==1)
    f.write(0xa1f90aa4,0x80000200);edge(f,8,0x80000200);finish(f)
    check('owned-ring-goes-back-to-Nikons-pool-after-the-burst',word(f,'z7_pcp_state')==1 and word(f,'z7_pcp_slots')==0 and
          not f.pool['live'] and f.pool['frees']==8 and f.input_calls==[8])
    f.write(0xa1f90aa4,0x200);finish(f);edge(f,1,0x200);tick(f)
    check('owned-next-press-rearms-leases-and-starts-again',len(f.requests)==2 and len(f.pool['live'])==8)
    f.write(0xa1f90aa4,0x80000200);edge(f,8,0x80000200);finish(f);finish(f)
    log=decode(f.files['A:\\Z7PCAP.DAT']);b=log['header']['burst']
    check('owned-v8-logs-pool-before-leased-and-after-each-burst',
          [(b[k]['big_start'],b[k]['big_leased'],b[k]['big_end']) for k in (1,2)]==[(3,1,3),(3,1,3)])
    f=fresh();f.setup_pool(mb=20,big=0);f.put('z7_pcp_slots',0);edge(f,1,0x200);tick(f)
    check('owned-too-little-pool-at-the-press-shows-Mem!-and-starts-nothing',not f.requests and word(f,'z7_pcp_error')==1 and
          not f.pool['live'] and word(f,'z7_pcp_half_owned')==1)
    edge(f,8,0x80000200);finish(f)
    check('owned-Mem!-press-still-forwards-its-half-up',f.input_calls==[8] and word(f,'z7_pcp_half_owned')==0)
    for name,change in (
        ('Off',lambda f:f.put('z7_pcp_window_index',0)),
        ('unallocated',lambda f:f.put('z7_pcp_state',0)),
        ('body-busy',lambda f:f.write(BODY,1)),
        ('foreign-AF',lambda f:f.write(AF,1)),
        ('silent-Off',lambda f:setattr(f,'silent',0)),
        ('movie',lambda f:f.write(0xa201d510,1)),
        ('playback',lambda f:f.write(0xa18237c6,1)),
        ('capture-busy',lambda f:f.write(0xa18b83c0,2)),
        ('release-slot',lambda f:f.write(0xa238bb28,1))):
        f=fresh();change(f);half(f);edge(f,8,0)
        check('owned-ineligible-input-passes-native-pair-'+name,f.input_calls==[1,8] and word(f,'z7_pcp_half_owned')==0)
    f=fresh();half(f);f.put('z7_pcp_window_index',0);edge(f,8,0);finish(f)
    check('owned-disabling-before-start-still-finishes-owned-up',not f.requests and f.input_calls==[8] and word(f,'z7_pcp_half_owned')==0)
    f=fresh();half(f);tick(f);f.put('z7_pcp_window_index',0);tick(f)
    check('owned-disabling-running-burst-requests-stop',word(f,'z7_pcp_state')==4)
    edge(f,8,0);finish(f)
    check('owned-disabling-running-burst-finishes-input',f.input_calls==[8] and word(f,'z7_pcp_half_owned')==0 and word(f,'z7_pcp_release_pending')==0)
    f=fresh();half(f);tick(f);edge(f,8,0);f.write(0xa238bb28,1);finish(f)
    check('owned-native-release-slot-defers-input-retirement',not f.input_calls and word(f,'z7_pcp_release_pending')==8)
    f.write(0xa238bb28,0);finish(f)
    check('owned-native-release-slot-clearing-finishes-input',f.input_calls==[8])
    f=fresh();f.put('z7_pcp_window_index',0);half(f);f.put('z7_pcp_window_index',1);tick(f);edge(f,8,0)
    check('owned-enabling-during-forwarded-half-keeps-native-pair',not f.requests and f.input_calls==[1,8])
    for address in (None,0x10060cbc,0x10060cc0,0x10062a52,0x100609d8):
        f=fresh();f.write(0xa238c1b4,0x1005f757);f.write(0xa1829b0c,0x1030da57)
        if address is not None:f.u.mem_write(address,b'\0\0\0\0')
        f.call(sym(f,'z7_pn_input_publish'))
        check('owned-input-publication-guards-half-binding-'+('stock' if address is None else hex(address)),f.word(0xa238c1b4)==((sym(f,'z7_pn_input_dispatch')|1) if address is None else 0x1005f757))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--main',type=Path,required=True);p.add_argument('--module',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    raw=a.main.read_bytes();checks=audit(raw,a.module)
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    result=dict(passed=True,count=len(checks),checks=checks,main_sha256=hashlib.sha256(raw).hexdigest(),camera_access=False,scope=__doc__)
    if a.module:result['module_sha256']=json.loads((a.module/'module.json').read_text())['module_sha256']
    out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(passed=True,checks=len(checks))))
if __name__=='__main__':main()
