"""Scoped compiled original-Z7 read-only trap logger checks (MIT).

Nikon's real AF handler executes. Only its input-post service and clock/files
are supplied. This is an offline fixture, not AF or task timing on hardware.
"""
import argparse, hashlib, json, struct, pickle
from pathlib import Path
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_INVALID
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from audit_z7_pixel_nikon import NikonUnit, snapshot
from audit_z7_lcd_grid_persistence import NEW, v3record
from audit_z7_settings_files import PATHS
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output

SLOT,NATIVE,REPORT=0xa1882a78,0x10061673,0xa3e08000
LOG='A:\\Z7TRAP.DAT'

class TrapUnit(NikonUnit):
    def __init__(self,*a,**kw):
        self.posts=[];self.af_entries=[];self.af_active=False;self.forbidden=[]
        super().__init__(*a,**kw)
        for page in (0xa24e0000,0xa3e00000):
            try:self.u.mem_read(page,4)
            except Exception:self.u.mem_map(page,0x10000)
        self.extra_prefixes+=(LOG,)
    def hook(self,u,address,size,context):
        fault=getattr(self,'trap_fault',None)
        if address==0x1027c0da and fault=='open' and self.cstring(u.reg_read(UC_ARM_REG_R0))==LOG:
            self.ret(0x80000001);return
        if address==0x1027c048 and fault=='short' and self.sound_handles.get(u.reg_read(UC_ARM_REG_R0),[None])[0]==LOG:
            n=u.reg_read(UC_ARM_REG_R2)-1
            self.sound_files[LOG]=bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1),n))
            u.mem_write(u.reg_read(UC_ARM_REG_R3),struct.pack('<I',n));self.ret(0);return
        if address==0x1027bfcc and fault=='close' and self.sound_handles.get(u.reg_read(UC_ARM_REG_R0),[None])[0]==LOG:
            self.sound_handles.pop(u.reg_read(UC_ARM_REG_R0));self.ret(1);return
        if address==NATIVE-1:
            assert self.read(self.base+self.symbols['z7_tl_stream']+4)==0, 'Nikon must run before recording'
            self.af_entries.append((u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)))
        if address==0x1005f7fc:
            p=u.reg_read(UC_ARM_REG_R1);n=u.reg_read(UC_ARM_REG_R2)
            self.posts.append((u.reg_read(UC_ARM_REG_R0),bytes(u.mem_read(p,n))))
            self.ret(0x13579);return
        if self.af_active and address in (0x104065a4,0x104065b0,0x1027beae,0x101bfd8c,0x1005f81a):
            self.forbidden.append(address);raise AssertionError(('AF forbidden service',hex(address)))
        super().hook(u,address,size,context)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('host','module','output'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256']
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    TrapUnit.sound_files={}
    f=TrapUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True)
    f.file_paths=PATHS+NEW
    cache=a.module/'trap-fixture-cache.pickle'
    cache_key=(m['module_sha256'],h['main_payload_sha256'])
    if cache.exists():
        saved=pickle.loads(cache.read_bytes());assert saved['key']==cache_key
        for lo,data in saved['memory']:
            try:f.u.mem_read(lo,len(data))
            except Exception:f.u.mem_map(lo,len(data))
            f.u.mem_write(lo,data)
        vars(f).update(saved['attrs']);print('Reused exact-hash private initialized fixture',flush=True)
    else:
        print('Loading exact module through native host',flush=True)
        assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
        f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
        f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
        f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
        attrs={}
        for name,value in vars(f).items():
            if name=='u':continue
            try:pickle.dumps(value)
            except Exception:continue
            attrs[name]=value
        memory=[(lo,bytes(f.u.mem_read(lo,hi-lo+1))) for lo,hi,_ in f.u.mem_regions()]
        cache.write_bytes(pickle.dumps(dict(key=cache_key,attrs=attrs,memory=memory)))
        print('Native host load/init passed; cached private state',flush=True)
    restore=snapshot(f);checks=[]
    def invalid(u,access,address,size,value,context):
        from unicorn.arm_const import UC_ARM_REG_PC
        print(json.dumps(dict(unmapped=hex(address),pc=hex(u.reg_read(UC_ARM_REG_PC)),size=size)),flush=True)
        return False
    f.u.hook_add(UC_HOOK_MEM_INVALID,invalid)
    def check(n,ok):
        assert ok,n
        checks.append(n);print(n,flush=True)
    def call(n,*args):return f.call(f.base+symbols[n],*args)
    def word(n):return f.read(f.base+symbols[n])
    def put(n,v):f.write(f.base+symbols[n],v)
    def stream(k):return struct.unpack('<3I',f.u.mem_read(f.base+symbols['z7_tl_stream']+12*k,12))
    def prepare():
        f.write(SLOT,NATIVE)
        for addr,value in ((0xa18b89e0,1),(0xa18b89e4,0),(0xa18b89e8,1),(0xa1f90aa4,0x1234),
                           (0xa238c284,5),(0xa238c22c,1),(0xa238c238,0),(0xa24e33f4,2),(0xa24e33f8,1)):
            f.write(addr,value)
        f.u.mem_write(0xa1882a62,b'\x02');f.u.mem_write(0xa1882b94,b'\x03');f.u.mem_write(0xa1882b96,b'\x01')
        f.u.mem_write(0xa238c28a,b'\x05\x02');f.u.mem_write(0xa238c23f,b'\x04');f.u.mem_write(0xa18b83c0,b'\x02')
        f.u.mem_write(0xa18b89cc,b'\x02');f.write(0xa18b89fc,0x1020008f);f.write(0xa18b8a00,0x1005f757)
        # Type 0 exercises the native report-post path without its separate
        # type-1/2 RTOS notification service. The report itself is supplied.
        report=bytearray(0xbc);report[0]=2;report[1]=0;report[0xb8]=0;report[0xb9]=7
        struct.pack_into('<I',report,0xb4,0x12345678);struct.pack_into('<H',report,0xe,0x3456)
        f.u.mem_write(REPORT,bytes(report));return bytes(report)
    report=prepare()
    check('three-real-ROM-guard-words',all(f.read(addr)==v for addr,v in ((0x10061672,0x4ab5b51c),(0x1006194c,0xfbd9ffef),(0x1006219c,NATIVE))))
    call('z7_tl_install');check('stock-slot-installed',f.read(SLOT)==(f.base+symbols['z7_tl_af'])|1 and word('z7_tl_guard')==1)
    f.af_active=True;r=call('z7_tl_af',0x04260011,REPORT);f.af_active=False
    check('real-Nikon-handler-original-arguments',f.af_entries==[(0x04260011,REPORT)])
    check('real-Nikon-post-payload',len(f.posts)==1 and f.posts[0][0]==0x1006157f and len(f.posts[0][1])==8 and f.posts[0][1][0]==2 and struct.unpack_from('<I',f.posts[0][1],4)[0]==0x12345678)
    check('Nikon-return-preserved',r==0x13579)
    e=struct.unpack('<17I',f.u.mem_read(f.base+symbols['z7_tl_log']+88,68))
    check('AF-record-after-native-post',e[0]==0 and e[2:6]==(0x04260011,0x07000002,0x12345678,0x3456))
    check('all-direct-state-fields',e[6:]==(1,0,1,0x1234,5,1,0,2,1,0x02030202,0x050401))
    check('report-unmodified',bytes(f.u.mem_read(REPORT,0xbc))==report)
    check('no-added-post-or-forbidden-AF-service',len(f.posts)==1 and not f.forbidden)
    for i in range(1,321):call('z7_tl_record',0,0x10000000+i,0)
    af=f.base+symbols['z7_tl_log']+88
    check('first-32-preserved',[f.read(af+68*i) for i in range(32)]==list(range(32)))
    check('latest-256-ring',sorted(f.read(af+68*i) for i in range(32,288))==list(range(65,321)))
    check('AF-counter-and-even-publication',stream(0)[:2]==(642,321))
    # All slot combinations, including mixed flags and high bits, in default Off.
    f.input_forwarded=[]
    for flags in [1<<i for i in range(32)]+[0x3f,0x3fff,0xffffffff,0]:
        before=len(f.input_forwarded);call('z7_pn_input_dispatch',flags)
        expected=[1<<i for i in range(14) if flags&(1<<i)]
        if flags&0xffffc000:expected.append(flags&0xffffc000)
        check('dispatcher-unchanged-%08x'%flags,f.input_forwarded[before:]==expected)
    check('no-shot-request-created',not f.fires and not word('z7_pn_full_pending') and not word('z7_pn_full_owned'))
    for i in range(100):call('z7_tl_record',1,i%6,0)
    inp=af+288*68;n=stream(1)[1]
    check('input-ring-latest-64',sorted(f.read(inp+68*i) for i in range(64))==list(range(n-64,n)))
    call('z7_tl_worker');initial=stream(2)[1];call('z7_tl_worker')
    check('poll-unchanged-suppressed',stream(2)[1]==initial)
    # Every documented polled byte/word independently changes a sample.
    for address,size in [(0xa1882a62,1),(0xa1882b96,1),(0xa238c28b,1),(0xa18b89e0,4),(0xa18b89e4,4),
                         (0xa18b89e8,4),(0xa238c284,4),(0xa18b83c0,1),(0xa238c23f,1),(0xa238c28a,1)]:
        before=stream(2)[1];old=bytes(f.u.mem_read(address,size));f.u.mem_write(address,bytes([old[0]^1])+old[1:]);call('z7_tl_worker')
        check('poll-change-%x'%address,stream(2)[1]==before+1)
    for i in range(270):call('z7_tl_record',2,0,0)
    pol=inp+64*68;n=stream(2)[1]
    check('poll-ring-latest-256',sorted(f.read(pol+68*i) for i in range(256))==list(range(n-256,n)))
    check('no-file-before-quiet',LOG not in f.sound_files)
    f.clock_offset+=2999;call('z7_tl_worker');check('2999ms-no-save',LOG not in f.sound_files)
    f.clock_offset+=1;call('z7_tl_worker');data=f.sound_files[LOG];hh=struct.unpack_from('<22I',data)
    check('serialized-size-magic-layout',len(data)==41432 and hh[:4]==(0x4c54375a,1,88,68))
    check('serialized-guards-slots',hh[4:7]==(1,NATIVE,(f.base+symbols['z7_tl_af'])|1))
    check('serialized-counts-and-capacities',hh[7:13]==(321,stream(1)[1],stream(2)[1],288,64,256))
    check('serialized-subscribers-and-guards',hh[15:21]==(2,0x1020008f,0x1005f757,0x4ab5b51c,0xfbd9ffef,NATIVE))
    check('serialized-records-byte-identical',data[88:]==bytes(f.u.mem_read(af,len(data)-88)))
    out.with_suffix('.dat').write_bytes(data)
    call('z7_tl_record',1,4,0);f.clock_offset+=3000;call('z7_tl_worker')
    check('ten-second-rate-limit',word('z7_tl_saves')==1)
    f.clock_offset+=7000;f.write(SLOT,0x10061675);call('z7_tl_worker')
    check('slot-rewrite-recorded-without-reinstall',f.read(SLOT)==0x10061675 and struct.unpack_from('<I',f.sound_files[LOG],24)[0]==0x10061675)
    put('z7_tl_errors',40);call('z7_tl_record',1,4,0);f.clock_offset+=20000;call('z7_tl_worker')
    check('forty-attempt-cap',word('z7_tl_saves')==2)
    # Refusal on each individual guard, including unexpected slot. No retry.
    for address in (SLOT,0x10061672,0x1006194c,0x1006219c):
        f=restore();prepare();old=f.read(address);f.write(address,old^2);wanted=f.read(SLOT)
        call('z7_tl_worker');check('guard-refusal-%x'%address,f.read(SLOT)==wanted and not word('z7_tl_guard'))
        f.clock_offset+=3000;call('z7_tl_worker');hh=struct.unpack_from('<22I',f.sound_files[LOG])
        check('refusal-serialized-%x'%address,hh[4:7]==(0,wanted,wanted))
        f.write(address,old);call('z7_tl_install');check('refusal-no-later-install-%x'%address,not word('z7_tl_guard'))
    # A busy producer must not block worker or publish a torn snapshot.
    f=restore();prepare();call('z7_tl_worker');f.clock_offset+=3000
    f.write(f.base+symbols['z7_tl_stream'],1);call('z7_tl_worker')
    check('odd-producer-version-skips-save',LOG not in f.sound_files)
    f=restore();prepare();call('z7_tl_worker');f.clock_offset+=3000
    injected=[]
    def during_copy(u,access,address,size,value,context):
        if not injected:
            injected.append(address);f.write(f.base+symbols['z7_tl_stream'],2)
    start=f.base+symbols['z7_tl_log']
    hook=f.u.hook_add(UC_HOOK_MEM_READ,during_copy,begin=start,end=start+41431)
    call('z7_tl_worker');f.u.hook_del(hook)
    if not (injected and LOG not in f.sound_files):print(dict(injected=injected,saves=word('z7_tl_saves'),stream=[stream(i) for i in range(3)]),flush=True)
    check('producer-change-during-snapshot-discards-copy',bool(injected) and LOG not in f.sound_files)
    for fault in ('open','short','close'):
        f=restore();prepare();call('z7_tl_worker');f.clock_offset+=3000;f.trap_fault=fault;call('z7_tl_worker')
        check('file-'+fault+'-error-counted',word('z7_tl_errors')==1 and not word('z7_tl_saves'))
        f.trap_fault=None;f.clock_offset+=10000;call('z7_tl_worker')
        check('file-'+fault+'-retries-after-ten-seconds',word('z7_tl_saves')==1 and len(f.sound_files[LOG])==41432)
    from decode_z7_trap_log import decode
    decoded=decode(data)
    check('decoder-chronological-rings',len(decoded['af'])==288 and [x['seq'] for x in decoded['af']]==list(range(32))+list(range(65,321)) and decoded['af'][0]['unconfirmed']==0x12345678)
    # Inspect only this logger's compiled code for exclusive accesses.
    from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
    md=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    ins=[]
    for name,detail in m['function_details'].items():
        if name.startswith('z7_tl_'):
            start=detail['address']&~1
            ins.extend(x.mnemonic for x in md.disasm(packet[64+start:64+start+detail['bytes']],start))
    check('logger-no-exclusive-instructions',not any(x.startswith(('ldrex','strex','clrex')) for x in ins))
    result=dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],host_main_sha256=h['main_payload_sha256'],
                real_AF_handler=True,report_type=0,report_code=2,native_type_notification_branch_tested=False,
                supplied=['input-post service','clock','files','RAM state'],camera_access=False,scope=__doc__)
    out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(dict(passed=True,count=len(checks))))

if __name__=='__main__':main()
