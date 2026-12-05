"""Original-Z7 network buffer and cancellation fixtures (MIT).

Addresses only; private original C3.80 image required. Native main socket/RPC
matchers, cache loops, auxiliary worker and teardown run with explicit queue,
RTOS and TCP boundaries supplied. A separate cache model illustrates refill;
Unicorn does not model physical cache coherence or a running radio.
"""
import argparse,hashlib,json,struct
from pathlib import Path
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R8,UC_ARM_REG_R14,UC_ARM_REG_CPSR,UC_ARM_REG_PC
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB,CS_MODE_ARM
from audit_splash_image import NativePNG
from audit_z7_aux_socket import Fixture,IMAGE,ROM,BYTES,SHA,MEM,TABLE
from prepare_flash_review import require_private_output

ROOT=Path(__file__).resolve().parents[1]
REGS=(UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
CTX=0xa131df50

class StopAtBoundary(Exception):pass

class Main(NativePNG):
    def __init__(self,raw):
        self.events=[];self.nodes=[];self.removed=[];self.waits=0;self.limit=5
        self.rpc=[];self.mode='socket'
        super().__init__(raw)
        for a,n in ((0xa1d40000,0x60000),(0xa2900000,0x100000)):self.u.mem_map(a,n)
        self.u.mem_write(0xa29dbf18,struct.pack('<4I',0,0,0,0xffffffff))
    def w(self,a,v):self.u.mem_write(a,struct.pack('<I',v&0xffffffff))
    def r(self,a):return int.from_bytes(self.u.mem_read(a,4),'little')
    def queue(self,entries):
        self.nodes=[]
        for i,(op,fd,value) in enumerate(entries):
            p=0xa2904000+i*64;self.u.mem_write(p,struct.pack('<6I',0,0,0,op,fd,value&0xffffffff));self.nodes.append(p)
    def hook(self,u,a,size,ctx):
        args=[u.reg_read(r) for r in REGS]
        if a in (0x101e9f5c,0x101e9f9a,0x101e9fd0):
            kind={0x101e9f5c:'clean',0x101e9f9a:'invalidate',0x101e9fd0:'clean-invalidate'}[a]
            self.events.append(dict(kind=kind,line=args[2]));u.reg_write(UC_ARM_REG_PC,(a+size)|1);return
        if a in (0x101e9f66,0x101e9fa4,0x101e9fda):self.events.append(dict(kind='DSB'))
        if a in (0x10170bf6,0x10170c14):
            self.waits+=1;self.events.append(dict(kind='wait',event=args[0],mask=args[1]))
            if self.waits>=self.limit:raise StopAtBoundary('main wait has no local deadline')
            self.w(args[2],args[1]);self.ret(0);return
        if a in (0x10170bee,0x10170be8,0x101ea080,0x101ea06c,0x101ae1c8,0x101ae1d8):self.ret(0);return
        if a==0x101c8826:self.ret(self.nodes[0] if self.nodes else 0);return
        if a==0x101c8846:
            p=args[1];i=self.nodes.index(p);self.ret(self.nodes[i+1] if i+1<len(self.nodes) else 0);return
        if a==0x101c87cc:self.nodes.remove(args[1]);self.removed.append(args[1]);self.ret(0);return
        if a==0x101c874c:
            payload=bytes(u.mem_read(args[1],24));p=0xa2904000+len(self.nodes)*64
            u.mem_write(p,payload);self.nodes.append(p);self.ret(1);return
        if a==0x10309d20:
            request=list(struct.unpack('<8I',u.mem_read(args[0],32)));self.rpc.append(request)
            self.ret(0);return
        if a==0x10309d96 and self.mode=='socket':
            payload=list(struct.unpack('<4I',u.mem_read(args[2],16)))
            self.events.append(dict(kind='RPC',group=args[0],op=args[1],words=payload,wait_reply=args[3]))
            self.ret(getattr(self,'rpc_reply',0));return
        super().hook(u,a,size,ctx)

class Auxiliary(Fixture):
    def __init__(self,aux):
        self.completions=[];self.work_queue=[];self.sleeps=[];self.clear_after=None;self.sleep_limit=5;self.closed=[]
        super().__init__(aux)
    def hook(self,u,a,size,ctx):
        args=[u.reg_read(r) for r in REGS]
        if a in (0xa10a3114,0xa10a3890,0xa10a4e5c,0xa10a5848,0xa10a4878):self.ret(0);return
        if a==0xa1018132:
            self.work_queue.append(bytes(u.mem_read(args[1],32)));self.ret(1);return
        if a==0xa1018876:
            self.completions.append(dict(group=args[0],op=args[1],words=list(struct.unpack('<4I',u.mem_read(args[2],16))),reply=args[3]))
            self.ret(0);return
        if a==0xa10a5e80:
            self.sleeps.append(args[0])
            if self.clear_after and len(self.sleeps)==self.clear_after:self.w(CTX+4,0)
            if len(self.sleeps)>=self.sleep_limit:raise StopAtBoundary('aux busy wait has no local deadline')
            self.ret(0);return
        if a==0xa10936f0:self.closed.append(args[0])
        if a==0xa10a0a1c:self.ret(0);return
        super().hook(u,a,size,ctx)

class Phone(Main):
    """Native phone stop request; only the main-local queue is supplied."""
    def __init__(self,raw):
        self.local_messages=[]
        super().__init__(raw)
    def hook(self,u,a,size,ctx):
        if a==0x102de912:
            code=u.reg_read(UC_ARM_REG_R0);p=u.reg_read(UC_ARM_REG_R1);n=u.reg_read(UC_ARM_REG_R2)
            self.local_messages.append(dict(code=code,payload=bytes(u.mem_read(p,n)).hex()))
            self.ret(1);return
        super().hook(u,a,size,ctx)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
    out=require_private_output(a.output);out.mkdir(parents=True)
    raw=(ROOT/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes();assert hashlib.sha256(raw).hexdigest()==SHA
    aux=raw[ROM-0x10020000:ROM-0x10020000+BYTES];checks=[];trace={}
    def check(n,ok):assert ok,n;checks.append(n);print(n,flush=True)
    # Generic socket completion has no request generation in its predicate.
    f=Main(raw);f.queue([(1,7,111),(1,8,222),(3,7,333)]);r=f.call(0x102ea4c8,3,7)
    check('socket-skips-wrong-operation-and-descriptor',r==333 and len(f.nodes)==2)
    f=Main(raw);f.queue([(3,7,111),(3,7,222)]);r=f.call(0x102ea4c8,3,7)
    check('socket-accepts-old-result-with-reused-descriptor',r==111 and len(f.nodes)==1)
    trace['stale_socket']=dict(returned=r,remaining=[f.r(p+20) for p in f.nodes],events=f.events)
    f=Main(raw);f.u.mem_write(0xa2901000,struct.pack('<4I',7,111,0,0))
    f.call(0x102ea24c,3,0xa2901000);r=f.call(0x102ea4c8,3,7)
    check('native-callback-queues-and-consumes-old-matching-result',r==111 and not f.nodes)
    f=Main(raw)
    try:f.call(0x102ea4c8,3,7);bounded=False
    except StopAtBoundary:bounded=True
    check('empty-socket-result-repeats-wait-without-local-deadline',bounded and f.waits==5)
    # Initial RPC reply does match the sequence. Different protection from the
    # later op/descriptor socket completion. Sequence is one wrapping word.
    f=Main(raw);f.mode='rpc';f.w(0xa1808b98,77);f.queue([(76,0,111),(77,0,222)])
    for p,value in zip(f.nodes,(111,222)):f.w(p+24,value)
    f.w(0xa2901000,7);r=f.call(0x10309d96,6,0,0xa2901000,1)
    check('RPC-rejects-different-sequence',r==222 and len(f.nodes)==1 and f.rpc[0][0]==77)
    check('RPC-increments-sequence-under-supplied-lock',f.r(0xa1808b98)==78)
    trace['RPC']=dict(request=f.rpc,result=r,remaining_sequences=[f.r(p+12) for p in f.nodes])
    # Execute cache range publication and completion order. Cache opcodes are
    # recorded and skipped; the cache hardware is not emulated by Unicorn.
    for direction,entry,op,result in [('send',0x102ea586,1,5),('receive',0x102ea63c,3,4)]:
        f=Main(raw);f.queue([(op,7,result)]);ptr=0xa2901003;f.u.mem_write(ptr,b'hello')
        r=f.call(entry,7,ptr,5,0);rpc=next(i for i,e in enumerate(f.events) if e['kind']=='RPC')
        clean='clean' if direction=='send' else 'clean-invalidate'
        check(direction+'-cache-lines-before-publication',all(e['kind']==clean for e in f.events[:rpc-1]) and f.events[rpc-1]['kind']=='DSB')
        check(direction+'-pointer-copied-not-buffer',f.events[rpc]['words']==[7,ptr,5,0] and f.events[rpc]['wait_reply']==0)
        check(direction+'-terminal-result-required',r==result and f.waits==1)
        check(direction+'-no-post-completion-cache-operation',not any(e['kind'] in ('clean','invalidate','clean-invalidate') for e in f.events[rpc+1:]))
        trace[direction]=dict(result=r,events=f.events)
    # The native helpers cover an extra line. The caller must own padding too.
    f=Main(raw);f.call(0x102ea9c0,0xa2901000,64)
    check('aligned64-byte-clean-touches-two-lines',[e['line'] for e in f.events if e['kind']=='clean']==[0xa2901000,0xa2901040])
    f=Main(raw);f.call(0x102ea930,0xa2901003,64)
    check('unaligned64-byte-clean-invalidate-touches-three-lines',[e['line'] for e in f.events if e['kind']=='clean-invalidate']==[0xa2901000,0xa2901040,0xa2901080])
    # Auxiliary MMU table at boot: identity section descriptors. This checks
    # static attributes only, not an unchanged runtime table or bus coherence.
    w=lambda a:struct.unpack_from('<I',aux,a-IMAGE)[0]
    ttbr=w(0xa100014c);check('aux-reset-TTBR-constant',ttbr==0xa11f8000)
    for p in (0xa2000000,0xa2900000,0xa3e00000,0xb4000000):
        d=w(ttbr+(p>>20)*4)
        check('aux-shared-section-identity-noncache-'+hex(p),(d&3)==2 and (d&0xfff00000)==(p&0xfff00000) and (d&12)==0)
    f=Main(raw);f.call(0x101e3bb8)
    policies={}
    for p,cache in ((0xa2901000,1),(0xa3e00000,1),(0xa9700000,0),(0xb4000000,0)):
        value=f.call(0x101e3e2a,p);policies[hex(p)]=value
        check('real-main-region-cache-policy-'+hex(p),value==cache)
    check('main-uncached-module-region-has-cached-alias',f.call(0x101e3dde,0xa9701000)==0x14501000)
    check('main-cached-alias-converts-back',f.call(0x101e3dfa,0x14501000)==0xa9701000)
    check('aux-main-cached-alias-not-a-section',(w(ttbr+(0x14500000>>20)*4)&3)==0)
    trace['boot_memory_policy']=dict(aux_TTBR=hex(ttbr),main_cache_required=policies,
        cached_alias='0x14501000',uncached_alias='0xa9701000',runtime_tables_observed=False)
    # Boot descriptors on both CPUs resolve the same physical section. The
    # low cached alias is main-only. Cache attributes are reported as bits;
    # no hardware coherence is inferred from Unicorn memory reads.
    mw=lambda a:struct.unpack_from('<I',raw,a-0x10020000)[0]
    main_ttbr=mw(0x1002bf4c);check('main-reset-TTBR-constant',main_ttbr==0x10030000)
    mappings={}
    for p,cb in ((0xa2900000,1),(0xa9700000,0),(0xb4000000,0)):
        main_desc=mw(main_ttbr+(p>>20)*4);aux_desc=w(ttbr+(p>>20)*4)
        check('both-CPUs-map-same-physical-section-'+hex(p),
            (main_desc&3)==(aux_desc&3)==2 and (main_desc&0xfff00000)==(aux_desc&0xfff00000)==p)
        check('main-boot-cache-attribute-bits-'+hex(p),((main_desc>>2)&3)==cb and ((main_desc>>12)&7)==4)
        mappings[hex(p)]=dict(main=hex(main_desc),aux=hex(aux_desc),physical_section=hex(p),main_CB=cb,main_TEX=4,aux_CB=(aux_desc>>2)&3)
    check('main-low-alias-maps-module-physical-section',mw(main_ttbr+(0x14500000>>20)*4)&0xfff00000==0xa9700000)
    trace['boot_memory_policy'].update(main_TTBR=hex(main_ttbr),boot_mappings=mappings)
    # ARM926 has no Thumb-2 CP15 operations. Search all aligned ARM words in
    # this complete image, then decode candidates; table corruption or newly
    # loaded code remains outside a static image proof.
    arm=Cs(CS_ARCH_ARM,CS_MODE_ARM);aux_ttbr_writes=[]
    for offset,(insn,) in enumerate(struct.iter_unpack('<I',aux[:len(aux)//4*4])):
        if insn&0x0f1f0f10!=0x0e020f10:continue
        pc=IMAGE+offset*4;i=next(arm.disasm(aux[offset*4:offset*4+4],pc),None)
        if i and i.mnemonic=='mcr' and i.op_str.endswith('c2, c0, #0'):aux_ttbr_writes.append(pc)
    check('aux-image-TTBR-write-only-in-reset',aux_ttbr_writes==[0xa10000f0])
    # The main scheduler explicitly accepts a per-task TTBR. Run that small
    # real ARM path up to the indirect continuation; CP15 writes are observed,
    # not installed as Unicorn MMU state.
    f=Main(raw);task=0xa2907000;observed=[]
    def cp15(u,pc,size,ctx):
        if pc in (0x10038ba4,0x10038bac):
            observed.append((pc,u.reg_read(UC_ARM_REG_R1)));u.reg_write(UC_ARM_REG_PC,pc+size)
    hook=f.u.hook_add(UC_HOOK_CODE,cp15)
    for root in (main_ttbr,0xa290c000):
        f.w(task+0xc0,root);f.w(task+0xc4,42);f.u.reg_write(UC_ARM_REG_R8,task);f.u.reg_write(UC_ARM_REG_CPSR,0x13)
        f.u.emu_start(0x10038b90,0x10038bb0,count=32)
    f.u.hook_del(hook)
    check('main-scheduler-installs-task-TTBR-without-mapping-validation',observed==[(0x10038ba4,main_ttbr),(0x10038bac,42),(0x10038ba4,0xa290c000),(0x10038bac,42)])
    trace['boot_memory_policy'].update(aux_TTBR_write_sites=[hex(x) for x in aux_ttbr_writes],
        main_task_TTBR_observations=[dict(instruction=hex(pc),value=hex(v)) for pc,v in observed],
        invariants=['active main task root must retain physical sections and cache attributes',
                    'auxiliary root and shared section descriptors must match the current boot',
                    'main-only cached aliases must never be sent as auxiliary pointers',
                    'buffer and padding must remain owned until terminal completion or confirmed quiescence'])
    # Native queue copies control words, leaving the payload pointer live.
    q=Auxiliary(aux);fd=q.call('socket',2,1,6);p=MEM+0x2000;buf=MEM+0x3000;q.u.mem_write(buf,b'hello');q.u.mem_write(p,struct.pack('<4I',fd,buf,5,0))
    q.call(0xa101a02a,p);copied=q.work_queue[0];q.w(p,99);q.u.mem_write(buf,b'world')
    words=list(struct.unpack_from('<5I',copied,12))
    check('aux-send-queue-copies-five-control-words',words==[1,fd,buf,5,0])
    check('aux-send-queue-does-not-deep-copy-data',bytes(q.u.mem_read(words[2],5))==b'world')
    trace['queued_pointer']=dict(control_words=words,late_payload=bytes(q.u.mem_read(words[2],5)).decode())
    q.u.mem_write(MEM+0x4000,copied[16:32]);q.call(0xa101a12a,MEM+0x4000)
    sent=[e for e in q.events if e['kind']=='supplied TCP send']
    check('native-send-worker-dereferences-late-buffer',len(sent)==1 and sent[0]['bytes']==b'world'.hex())
    check('native-send-worker-publishes-terminal-group6-completion',q.completions==[dict(group=6,op=1,words=[fd,5,0,0],reply=0)])
    trace['queued_pointer'].update(terminal=q.completions,TCP_send=sent)
    # A new generic socket has a descriptor but no Nikon listener context.
    q=Auxiliary(aux);fd=q.call('socket',2,1,6);q.w(0xa11fff84,0xffffffff)
    before=q.descriptor(fd);q.call(0xa1019c38)
    check('close-all-does-not-close-generic-socket-without-context',q.descriptor(fd)==before and q.closed==[])
    q.call(0xa1019dd4)
    check('listener-stop-does-not-close-generic-socket-without-context',q.descriptor(fd)==before and q.closed==[])
    trace['generic_socket_survives_context_teardown']=dict(fd=fd,descriptor=q.descriptor(fd),closed=q.closed)
    q.w(0xa1200ba4,0xa1018deb);q.call(0xa1078b78)
    check('native-driver-stop-event-still-leaves-unmanaged-socket',q.descriptor(fd)==before and q.closed==[])
    check('native-driver-stop-event-reported-upstream',q.completions[-1]==dict(group=2,op=0,words=[0x9005,0,0,0],reply=0))
    trace['generic_socket_survives_context_teardown']['driver_stop_completions']=q.completions
    # The phone service stops its listener before requesting radio stop. The
    # same handler receives an explicit stop bit and a native idle-timer bit;
    # neither numeric bit is relabeled as a physical sleep/off event here.
    phone_traces=[]
    for request in (0x200,0x8000):
        f=Phone(raw);ctx=0xa18e2038;f.u.mem_write(ctx+0xa5,b'\x02\x02')
        f.call(0x102b2508,ctx,request)
        check('phone-stop-queues-listener-before-radio-'+hex(request),[m['code'] for m in f.local_messages]==[12,8])
        check('phone-stop-marks-both-requests-pending-'+hex(request),bytes(f.u.mem_read(ctx+0xa5,2))==b'\x01\x01')
        phone_traces.append(dict(request=hex(request),main_local_messages=f.local_messages,waits=f.events))
    # The native local radio-stop handler sends different operation IDs for
    # AP and STA. An RPC acknowledgment is not the later driver-stop event.
    for mode,op in ((1,0x5e),(2,0x68)):
        f=Phone(raw);f.rpc_reply=2;f.u.mem_write(0xa2937bc4+0x270,bytes([mode]))
        f.w(0xa2937bc4+0x268,0xa2908000);f.call(0x102df894,0xa2901000)
        requests=[e for e in f.events if e['kind']=='RPC']
        check('radio-stop-publishes-native-group2-request-'+str(mode),len(requests)==1 and requests[0]['group']==2 and requests[0]['op']==op and requests[0]['wait_reply']==1)
        phone_traces.append(dict(radio_mode=mode,RPC=requests,main_local_messages=f.local_messages))
    trace['phone_stop']=phone_traces
    # Callback removal is real code in the global wireless teardown path.
    # A late stop event then cannot act as a completion barrier for a caller.
    q=Auxiliary(aux);q.w(0xa1200ba4,0xa1018deb);q.call(0xa1079192);q.call(0xa1078b78)
    check('late-stop-event-after-callback-removal-is-discarded',q.r(0xa1200ba4)==0 and q.completions==[])
    # The auxiliary reset's real scatter-clear routine covers descriptors and
    # worker contexts. Run it on the descriptor subrange only. This does not
    # simulate a physical sleep or claim that every sleep resets the CPU.
    scatter=list(struct.unpack_from('<4I',aux,0xa11fc000-IMAGE));dest,bytes_=scatter[1:3]
    check('aux-reset-BSS-range-contains-socket-and-worker-state',
        dest<=TABLE<dest+bytes_ and dest<=CTX<dest+bytes_ and scatter[3]==0xa1000198)
    q=Auxiliary(aux);fd=q.call('socket',2,1,6)
    q.u.reg_write(UC_ARM_REG_R1,TABLE);q.u.reg_write(UC_ARM_REG_R2,32*12)
    q.u.reg_write(UC_ARM_REG_CPSR,0x13);q.u.reg_write(UC_ARM_REG_R14,MEM+0xff000)
    q.u.emu_start(0xa1000198,MEM+0xff000,count=1000)
    check('native-reset-clear-erases-descriptor-state',q.descriptor(fd)==['0x0']*3)
    reused=q.call('socket',2,1,6);check('descriptor-number-reused-after-state-reset',reused==fd)
    f=Main(raw);f.queue([(3,fd,1234)]);old=f.call(0x102ea4c8,3,reused)
    check('socket-result-has-no-aux-reset-generation',old==1234)
    trace['reset_lifetime']=dict(scope='Native BSS clear on descriptor subrange; no physical sleep/reset performed',
        BSS_destination=hex(dest),BSS_bytes=bytes_,descriptor_reused=reused,old_main_result_accepted=old,
        late_driver_event_after_unregister='discarded')
    # A managed context first becomes inactive, then waits for busy to clear.
    def managed():
        q=Auxiliary(aux);fd=q.call('socket',2,1,6);assert fd==1
        q.w(CTX,1);q.w(CTX+4,1);q.w(CTX+12,77);q.w(0xa11fff84,0xffffffff)
        q.u.mem_write(0xa11fff81,b'\x01');return q,fd
    q,fd=managed();q.clear_after=3;q.call(0xa10195a0,fd)
    check('managed-cancel-clears-active-before-close',q.r(CTX)==0 and q.r(CTX+4)==0)
    check('managed-cancel-waits-for-busy-clear',q.sleeps==[100]*3 and q.closed==[fd])
    check('managed-cancel-clears-descriptor-after-worker-quiesces',q.descriptor(fd)==['0x0']*3)
    check('managed-cancel-completion-is-group4-not-group6',q.completions==[dict(group=4,op=1,words=[0,77,0,0],reply=0)])
    trace['managed_cancel']=dict(sleeps=q.sleeps,completions=q.completions,descriptor=q.descriptor(fd))
    q,fd=managed()
    try:q.call(0xa10195a0,fd);stopped=False
    except StopAtBoundary:stopped=True
    check('busy-worker-cancel-has-no-local-deadline',stopped and q.sleeps==[100]*5 and q.closed==[] and q.r(CTX)==0 and q.r(CTX+4)==1)
    trace['unbounded_cancel']=dict(stopped_at_supplied_sleep=5,requested_delays=q.sleeps,active=q.r(CTX),busy=q.r(CTX+4),closed=q.closed)
    # Static caller/table links for stock off/driver-stop. Event delivery and
    # actual shutdown scheduling are not inferred from these links.
    cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    def callsite(site,target,is_aux=False):
        b=aux if is_aux else raw;base=IMAGE if is_aux else 0x10020000
        i=next(cs.disasm(b[site-base:site-base+4],site));return i.mnemonic in ('bl','blx','b.w') and int(i.op_str.lstrip('#'),0)==target
    for site,target,is_aux in [(0x102b24ec,0x102dd910,False),(0x102dd934,0x102def06,False),
        (0x102df8aa,0x102e9f80,False),(0x102df8b2,0x102ea0ac,False),
        (0xa1018e34,0xa10763ce,True),(0xa1018dfa,0xa1019c38,True),(0xa1019de2,0xa10195a0,True)]:
        check('native-stop-call-'+hex(site),callsite(site,target,is_aux))
    check('aux-driver-stop-event-9005',w(0xa1078c5c)==0x9005 and w(0xa1019124)==0x9005)
    for site,target,is_aux in [(0x1029df16,0x102b1fb8,False),(0x1029ec22,0x102b1fb8,False),
        (0x1029f0d6,0x102b1fb8,False),(0x1028cba2,0x1029db40,False),
        (0x1030b826,0x1030ba8c,False),(0x1030b960,0x1030ba8c,False),
        (0x1030ba9c,0x10309d96,False),(0xa10763e4,0xa1079192,True),
        (0xa1018bb6,0xa1018e32,True),(0xa1018e34,0xa10763ce,True)]:
        check('native-lifecycle-link-'+hex(site),callsite(site,target,is_aux))
    # Explicit two-copy cache model, driven by proved pre-invalidate/no-after
    # ordering. It is a counterexample to a software-only visibility claim,
    # not an observation that this CPU actually speculates on this buffer.
    memory=bytearray(b'old!');cached=None
    cached=bytes(memory)  # permitted refill while the auxiliary owns the buffer
    memory[:]=b'new!'
    check('model-refill-can-hide-remote-write-without-final-invalidate',cached!=bytes(memory))
    trace['cache_model']=dict(scope='Synthetic noncoherent two-copy model; no physical cache claim',refill_before_remote_write=cached.decode(),RAM_after_write=bytes(memory).decode(),post_completion_invalidate=False)
    (out/'trace.json').write_text(json.dumps(trace,indent=2)+'\n')
    result=dict(passed=True,count=len(checks),checks=checks,image_sha256=SHA,camera_access=False,network_exchange=False,
        safety_proved=False,scope=__doc__,findings=['Socket completion accepts a delayed matching op/descriptor result; initial RPC separately matches sequence.',
        'Generic group-6 sockets are outside context-only close-all teardown.',
        'Managed close waits without a local deadline; group-4 completion cannot satisfy a group-6 receive wait.',
        'Boot physical-section correspondence proved; main scheduler can replace per-task TTBR. Only auxiliary reset writes TTBR in this image.',
        'Phone stop software chain and AP/STA RPC requests execute; driver completion is a separate event and is discarded after callback removal.',
        'Physical sleep/power-off event origins, wake/reset timing and cache/bus visibility are not certified by this fixture.'])
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(passed=True,count=len(checks),safety_proved=False)))

if __name__=='__main__':main()
