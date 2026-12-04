"""Scoped original-Z7 step-2 shadow/logger audit (MIT).

Native query/normalizer/rating paths and compiled relocation/hooks execute.
Catalogue, clock, heap and files are supplied. No physical task scheduling proof.
"""
import argparse,hashlib,json,pickle,struct,copy
from pathlib import Path
from unicorn import UC_HOOK_MEM_WRITE,UC_HOOK_MEM_INVALID
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R4,UC_ARM_REG_R12,UC_ARM_REG_PC,UC_ARM_REG_CPSR
import audit_splash_image as native
from audit_z7_filtered_playback import LogFixture
from decode_z7_playback_shadow_log import decode
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output
import z7_filtered_playback_analysis as fp

SLOT=0xa288f2f0;TASK=0x102b5461;RAM=0xa3e00000;LOG='A:\\Z7PBS.DAT';STUB=0x50300001
class ShadowFixture(LogFixture):
    def ret(self,value):
        # A supplied service returns through a branch. Clear IT state just as
        # that architectural return does; keep the returned condition flags.
        self.u.reg_write(UC_ARM_REG_CPSR,self.u.reg_read(UC_ARM_REG_CPSR)&~0x0600fc00)
        return super().ret(value)
    def call(self,address,*args):
        # Each synthetic call starts a new Thumb instruction stream. A restored
        # Unicorn context must not carry a previous block's IT decode cache.
        self.u.ctl_flush_tb()
        self.u.reg_write(UC_ARM_REG_CPSR,self.u.reg_read(UC_ARM_REG_CPSR)&~0x0600fc00)
        return super().call(address,*args)
    def __init__(self,*a,**kw):
        self.catalogue=[];self.hook_calls=[];self.stub=False;self.alloc_fail=False
        super().__init__(*a,**kw);self.extra_prefixes+=(LOG,);self.u.mem_map(RAM,0x10000)
        self.spans=[];self.task_calls=[]
    def original(self,value):
        if not hasattr(self,'symbols') or 'z7_pbs_buffer' not in self.symbols:return value
        base=self.read(self.base+self.symbols['z7_pbs_buffer'])
        for lo,hi,offset in self.spans:
            p=base+offset
            if base and p<=value&~1<p+hi-lo:return lo+value-p
        return value
    def hook(self,u,address,size,context):
        fast=getattr(self,'fast_module',None)
        if fast and fast[0]<=address<fast[1]:return
        runtime=getattr(self,'runtime_base',0)
        if runtime and runtime<=address<runtime+89164:
            if address==runtime:self.task_calls.append(address)
            return
        if self.alloc_fail and address==0x1016fe38:self.ret(0);return
        if address==(STUB&~1) and self.stub:
            self.hook_calls.append([u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)])
            self.ret(RAM+0x4000)
            for reg,value in ((UC_ARM_REG_R1,0x11223344),(UC_ARM_REG_R2,0x55667788),(UC_ARM_REG_R3,0x12344321),(UC_ARM_REG_R12,0x90abcdef)):
                u.reg_write(reg,value)
            u.reg_write(UC_ARM_REG_CPSR,u.reg_read(UC_ARM_REG_CPSR)|0x20000000);return
        services={0x1031fa20:0,0x103098b6:0x12345678,0x1031fa36:0,0x1031f878:0}
        if address in services or address in (0x104db474,0x104db4b6):
            args=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
            e=dict(address=hex(address),args=[self.original(v) for v in args])
            if address in (0x104db474,0x104db4b6):
                e['descriptor']=bytes(u.mem_read(args[0],20)).hex()
                e['filter']=bytes(u.mem_read(args[1],2)).hex() if args[1] else None
                if address==0x104db474:u.mem_write(args[3],struct.pack('<I',0x123));result=0x042a0080
                else:result=7
            else:result=services[address]
            self.catalogue.append(e);self.ret(result);return
        if address==(TASK&~1):self.task_calls.append(address)
        super().hook(u,address,size,context)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('host','module','output'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--guard-address',type=lambda x:int(x,0));p.add_argument('--guard-bit',type=int)
    a=p.parse_args();out=require_private_output(a.output)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();s=m['symbols']
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256'] and hashlib.sha256(packet).hexdigest()==m['module_sha256']
    image=fp.Image(fp.Z7_IMAGE);spans,roots,w=fp.find_spans(image);place,_=fp.layout(spans,0)
    handlers=fp.ram_redirects(image,spans);sites=sorted((site,target,kind) for kind,_,xs,target in fp.SITES for site in xs)
    ShadowFixture.sound_files={};f=ShadowFixture(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True)
    f.file_paths=PATHS+NEW;cache=a.module/'shadow-fixture-cache.pickle';key=(m['module_sha256'],h['main_payload_sha256'])
    if cache.exists():
        saved=pickle.loads(cache.read_bytes());assert saved['key']==key
        for lo,data in saved['memory']:
            try:f.u.mem_read(lo,len(data))
            except Exception:f.u.mem_map(lo,len(data))
            f.u.mem_write(lo,data)
        vars(f).update(saved['attrs']);print('Reused exact-hash initialized fixture',flush=True)
    else:
        print('Loading exact step-2 module through API44 host',flush=True)
        assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
        f.base=f.words()[12];f.symbols=s;f.setword(40,8)
        f.reply_addr=f.base+s['z7_vm_reply'];f.called_addr=f.base+s['z7_vm_d2_called'];f.setup(f.base,s)
        attrs={}
        for n,v in vars(f).items():
            if n=='u':continue
            try:pickle.dumps(v)
            except Exception:continue
            attrs[n]=v
        memory=[(lo,bytes(f.u.mem_read(lo,hi-lo+1))) for lo,hi,_ in f.u.mem_regions()]
        cache.write_bytes(pickle.dumps(dict(key=key,attrs=attrs,memory=memory)))
    f.fast_module=(f.base,f.base+m['image_bytes']);f.runtime_base=0
    def invalid(u,access,address,size,value,context):
        print(json.dumps(dict(unmapped=hex(address),pc=hex(u.reg_read(UC_ARM_REG_PC)),size=size)),flush=True);return False
    f.u.hook_add(UC_HOOK_MEM_INVALID,invalid)
    def isolated_snapshot(source):
        # A fresh Unicorn CPU per case prevents cross-case Thumb IT/TB state
        # from a previously executed copy leaking into a restored context.
        memory=[(lo,bytes(source.u.mem_read(lo,hi-lo+1))) for lo,hi,_ in source.u.mem_regions()]
        attrs={}
        for name,value in vars(source).items():
            if name=='u':continue
            try:attrs[name]=copy.deepcopy(value)
            except (TypeError,ValueError):pass
        def restore():
            other=ShadowFixture(raw,h,packet,{},no_press=True)
            for lo,data in memory:
                try:other.u.mem_read(lo,len(data))
                except Exception:other.u.mem_map(lo,len(data))
                other.u.mem_write(lo,data)
            vars(other).update(copy.deepcopy(attrs))
            other.u.hook_add(UC_HOOK_MEM_INVALID,invalid)
            return other
        return restore
    f.spans=place;fresh=isolated_snapshot(f);checks=[];write_trace=[];table_stores=[];watch=False;bootstrap=False
    handler_addresses={x for x,_ in handlers}
    def check(n,ok):assert ok,n;checks.append(n);print(n,flush=True)
    def call(n,*args):return f.call(f.base+s[n],*args)
    def word(n):return f.read(f.base+s[n])
    def put(n,v):f.write(f.base+s[n],v)
    def tr(value):
        base=word('z7_pbs_buffer')
        for lo,hi,offset in place:
            if lo<=value&~1<hi:return base+offset+value-lo
        return value
    def store(u,access,address,size,value,context):
        if not watch:return
        allowed=f.base<=address and address+size<=f.base+m['image_bytes']+m['bss_bytes']
        base=word('z7_pbs_buffer')
        allowed=allowed or (base and base<=address and address+size<=base+89164)
        allowed=allowed or (native.STACK-0x10000<=address and address+size<=native.STACK+64)
        if address in handler_addresses:table_stores.append(address)
        allowed=allowed or (size==4 and address in handler_addresses)
        allowed=allowed or (bootstrap and address==SLOT and size==4)
        # Native task/query updates and explicit catalogue outputs are compared
        # separately. The store whitelist covers preparation/table transactions.
        if not allowed:write_trace.append((hex(address),size,hex(u.reg_read(UC_ARM_REG_PC))))
    def guard(address,bit):
        old=f.read(address);f.write(address,old^2)
        slot=f.read(SLOT);words=[f.read(p) for p,v in handlers]
        memory=[(lo,bytes(f.u.mem_read(lo,hi-lo+1))) for lo,hi,_ in f.u.mem_regions()]
        call('z7_pbs_prepare')
        check('refusal-'+hex(address),word('z7_pbs_reason')&bit and not word('z7_pbs_published') and f.read(SLOT)==slot and [f.read(p) for p,v in handlers]==words)
        changed=[]
        for lo,before in memory:
            after=bytes(f.u.mem_read(lo,len(before)))
            for offset in range(0,len(before),4096):
                if before[offset:offset+4096]==after[offset:offset+4096]:continue
                for j,(x,y) in enumerate(zip(before[offset:offset+4096],after[offset:offset+4096])):
                    p=lo+offset+j
                    if x!=y and not (f.base<=p<f.base+m['image_bytes']+m['bss_bytes'] or native.STACK-0x10000<=p<native.STACK+64):changed.append(hex(p))
        check('refusal-memory-whitelist-'+hex(address),not changed)
        f.write(address,old);call('z7_pbs_prepare')
        check('refusal-no-retry-'+hex(address),not word('z7_pbs_published'))
    if a.guard_address is not None:
        guard(a.guard_address,a.guard_bit)
        out.write_text(json.dumps(dict(passed=True,checks=checks))+'\n');return
    hook=f.u.hook_add(UC_HOOK_MEM_WRITE,store)
    bootstrap=True;watch=True;call('z7_pbs_prepare');watch=False;bootstrap=False
    check('runtime-allocation-and-wrapper-publication',word('z7_pbs_buffer')!=0 and word('z7_pbs_published')==1 and f.read(SLOT)==f.base+s['z7_pbs_dispatch']|1)
    check('prepare-no-handler-stores',not table_stores and all(f.read(p)==v for p,v in handlers))
    check('bootstrap-store-whitelist',not write_trace)
    f.runtime_base=word('z7_pbs_buffer')
    prepared=isolated_snapshot(f)
    # Native message kind 6 returns without a handler. It exercises the real
    # task entry without inventing a catalogue-message pointer at offset zero.
    f.u.mem_write(RAM+0x5000,bytes(64));f.write(RAM+0x5010,6);f.u.mem_write(0xa18e4c1d,b'\x01')
    watch=True;call('z7_pbs_dispatch',RAM+0x5000);watch=False
    check('inside-task-activation',word('z7_pbs_active')==1 and word('z7_pbs_installs')==1)
    check('all-133-words-redirected',all(f.read(p)==tr(v) for p,v in handlers))
    check('exact-133-table-stores',set(table_stores)==handler_addresses and len(table_stores)==133)
    check('transaction-store-whitelist',not write_trace)
    active=isolated_snapshot(f);parity=[]
    for name,entry in [('full-frame-seek',0x1033a704),('thumbnail-count',0x1033aa1c)]:
        results=[]
        for copied in (False,True):
            f=active();f.catalogue=[]
            spec=bytearray(44);struct.pack_into('<I',spec,0,0x101);struct.pack_into('<H',spec,0x14,0x77);spec[0x1a]=1
            struct.pack_into('<H',spec,0x2a,0x7f);f.u.mem_write(RAM+0x1000,bytes(spec));f.u.mem_write(RAM+0x2000,bytes(16))
            result=f.call(tr(entry) if copied else entry,RAM+0x1000,RAM+0x2000)
            for address,value in handlers:f.u.mem_write(address,struct.pack('<I',value))
            state=bytes(f.u.mem_read(0xa1800000,0x110000))+bytes(f.u.mem_read(RAM+0x1000,0x1010))
            results.append((result,f.catalogue,state))
        check(name+'-native-result',results[0][0]==results[1][0])
        check(name+'-native-calls',results[0][1]==results[1][1])
        check(name+'-native-state',results[0][2]==results[1][2])
        parity.append(dict(name=name,result=results[1][0],calls=results[1][1],state_sha256=hashlib.sha256(results[1][2]).hexdigest()))
        check(name+'-hooks-counted',sum(struct.unpack('<28I',f.u.mem_read(f.base+s['z7_pbs_log']+52,112)))>0)
    f=active();f.stub=True;old_stack=native.STACK;native.STACK=RAM+0xf000
    f.u.mem_write(native.STACK,bytes(range(44)));f.u.mem_write(RAM+0x1000,bytes(range(44)))
    f.u.mem_write(RAM+0x2000,bytes(range(44)));f.u.mem_write(RAM+0x4000,b'\x5a\x00')
    for i,(site,target,kind) in enumerate(sites):
        f.write(f.base+s['z7_pbs_targets']+4*i,STUB)
        args=(RAM+0x1000,RAM+0x2000,0x2345,0x3456)
        check('hook-'+str(i)+'-return',call('z7_pbs_hook_'+str(i),*args)==RAM+0x4000)
        check('hook-'+str(i)+'-arguments',f.hook_calls[-1]==list(args))
        check('hook-'+str(i)+'-return-registers',tuple(f.u.reg_read(r) for r in (UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R12))==(0x11223344,0x55667788,0x12344321,0x90abcdef))
        check('hook-'+str(i)+'-return-flags',bool(f.u.reg_read(UC_ARM_REG_CPSR)&0x20000000))
    native.STACK=old_stack
    check('all-28-hook-counters',struct.unpack('<28I',f.u.mem_read(f.base+s['z7_pbs_log']+52,112))==(1,)*28)
    events=word('z7_pbs_events');data=bytes(f.u.mem_read(f.base+s['z7_pbs_log']+164,124*events))
    check('before-and-after-records',events==57 and [struct.unpack_from('<2I',data,124*i+8) for i in range(1,events)]==[(j,p) for j in range(28) for p in (0,1)])
    # The ordinal initial hook reads the real caller frame, not a shifted frame.
    initial=next(i for i,x in enumerate(sites) if x[0]==0x102d1e5c)
    check('initial-ordinal-caller-spec',data[124*(1+2*initial)+56:124*(1+2*initial)+100]==bytes(range(44)))
    records=[data[i:i+124] for i in range(124,len(data),124)]
    check('logged-native-arguments',all(struct.unpack_from('<4I',e,16)==args for e in records))
    check('logged-native-return-values',all(struct.unpack_from('<4I',e,32)==(RAM+0x4000,0x11223344,0x55667788,0x12344321) for e in records[1::2]))
    check('logged-spec-by-kind',all(e[56:100]==(bytes(range(44)) if kind in ('normalise','rating_filter','directory_ordinal') or site==0x102d1e5c else bytes(44)) for i,(site,target,kind) in enumerate(sites) for e in records[2*i:2*i+2]))
    check('logged-descriptors-by-kind',all(e[100:120]==(bytes(range(20)) if kind in ('seek','count','normalise') else bytes(20)) for i,(site,target,kind) in enumerate(sites) for e in records[2*i:2*i+2]))
    check('logged-filter-values',all(struct.unpack_from('<I',e,120)[0]==(0x100 if kind in ('seek','count') else 0x5a if kind=='rating_filter' and phase==1 else 0xffffffff) for i,(site,target,kind) in enumerate(sites) for phase,e in enumerate(records[2*i:2*i+2])))
    call('z7_pbs_worker');check('quiet-period-defers-file',LOG not in f.sound_files)
    f.clock_offset+=4000;call('z7_pbs_worker');sample=f.sound_files[LOG]
    out.with_name('all-hooks.dat').write_bytes(sample);decoded=decode(sample)
    check('all-hook-file-round-trip',decoded['events']==57 and all(x['calls']==1 for x in decoded['hooks']) and decoded['entries'][1]['spec_hex']==bytes(range(44)).hex())
    put('z7_pbs_saves',40);put('z7_pbs_events',58);f.clock_offset+=20000;call('z7_pbs_worker')
    check('forty-attempt-save-cap',word('z7_pbs_saves')==40 and f.sound_files[LOG]==sample)
    f=active();f.u.hook_add(UC_HOOK_MEM_WRITE,store);f.u.mem_write(0xa18e4c1d,b'\x00');table_stores.clear();watch=True;call('z7_pbs_dispatch',RAM+0x5000);watch=False
    check('off-restores-133-stock-words',not word('z7_pbs_active') and all(f.read(p)==v for p,v in handlers))
    check('automatic-exit-exact-133-stores',set(table_stores)==handler_addresses and len(table_stores)==133)
    check('off-store-whitelist',not write_trace)
    f.u.mem_write(0xa18e4c1d,b'\x01');call('z7_pbs_dispatch',RAM+0x5000)
    check('reentry-redirects-again',word('z7_pbs_installs')==2 and all(f.read(p)==tr(v) for p,v in handlers))
    f.u.mem_write(0xa18e4c1d,b'\x00');call('z7_pbs_dispatch',RAM+0x5000)
    check('second-exit-restores-again',word('z7_pbs_restores')==2 and all(f.read(p)==v for p,v in handlers))
    f=active();f.write(word('z7_pbs_buffer')+100,f.read(word('z7_pbs_buffer')+100)^1)
    call('z7_pbs_off');f.u.mem_write(0xa18e4c1d,b'\x01');call('z7_pbs_dispatch',RAM+0x5000)
    check('copy-corruption-refuses-and-restores',word('z7_pbs_reason')&16 and all(f.read(p)==v for p,v in handlers))
    f=active();f.write(handlers[0][0],0x12345679);call('z7_pbs_dispatch',RAM+0x5000)
    check('active-table-refusal-restores-owned-set',word('z7_pbs_reason')&2 and all(f.read(p)==v for p,v in handlers))
    f=active();f.write(SLOT,0x102b5463);call('z7_pbs_dispatch',RAM+0x5000)
    check('foreign-slot-refusal-restores-owned-set',word('z7_pbs_reason')&1 and f.read(SLOT)==0x102b5463 and all(f.read(p)==v for p,v in handlers))
    for address,bit in [(SLOT,1),(handlers[0][0],2)]+[(lo,4) for lo,hi in spans]+[(0x11545dc4,4)]:
        # Unicorn 2.1.4 misexecutes Thumb IT blocks with its write hook enabled.
        # Refusals use a complete before/after memory comparison instead.
        f=fresh();guard(address,bit)
    f=fresh();f.alloc_fail=True;call('z7_pbs_prepare');check('allocation-refusal',word('z7_pbs_reason')&8 and f.read(SLOT)==TASK)
    f=active();f.u.mem_write(0xa18e4c1d,b'\x00');call('z7_pbs_off');f.clock_offset+=4000;call('z7_pbs_worker')
    log=f.sound_files[LOG];out.with_suffix('.dat').write_bytes(log)
    check('bounded-worker-file-serialization',len(log)==31908 and struct.unpack_from('<3I',log)==(0x5350375a,1,124))
    report=dict(passed=True,count=len(checks),checks=checks,query_parity=parity,module_sha256=m['module_sha256'],
        runtime_copy_bytes=89164,hooks=28,handler_words=133,bootstrap_slot_store_separate=True,
        supplied=['catalogue services','clock','heap','files','playback mode and message inputs'],camera_access=False,
        physical_task_quiescence=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps(dict(passed=True,count=len(checks))))
if __name__=='__main__':main()
