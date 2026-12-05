"""Scoped compiled original-Z7 movie slow range checks (MIT). EXPERIMENTAL.

Loads the exact --movie-slow-range candidate through the installed API44 host
loader in the audit_z7_pixel_nikon fixture (NikonUnit). The module's poll,
save and worker run against the real C 3.80 image. The real range publish
(0x10207425) runs with only the OS mutex, copy and event calls supplied, and
the real dial enable (0x1012d208) and stepper (0x10129e16) read the published
list. The real movie controller task (0x1025e41e) and start routine
(0x1025df2c) run in a second Unicorn instance, the private refusal harness
(--refusal-harness): after every poll the two share the service state byte,
the recorder word and reason word 2, and the module's event posts go to the
task. Checks: guards, widen, re-assert and restore paths, lever set and clear
only while idle, recovery from state 1 and state 2 with no recorder call, the
repeat and stuck paths, nothing touched while recording, a normal start after
a clear, the 20 ms loop, the event log, and no stray RAM stores or firmware
calls. Firmware RAM is compared around each poll rather than hooked: a Python
memory hook on a store inside a Thumb IT block upsets Unicorn's IT state. Not
checked: the UI, the REC lamp, the real recorder or timing on the camera. No
camera, no card.
"""
import argparse,hashlib,json,pickle,struct,sys
from functools import reduce
from pathlib import Path
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_HOOK_MEM_INVALID,UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_PC,
                               UC_ARM_REG_SP,UC_ARM_REG_LR)
import audit_z7_pixel_nikon
from audit_z7_pixel_nikon import NikonUnit,snapshot
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from build_z7_module_host import STATE as HOST_STATE
from prepare_flash_review import require_private_output
from decode_z7_movie_slow_range_log import decode

LOG='A:'+chr(92)+'Z7MSR.DAT'
TV,RANGES,ROWS,ID=0xa24e2e2c,0xa18bd69c,243,0x20b
SVC,STATE,REC,LEVER,PHASE=0xa18e2a0c,0xa18e2a0d,0xa18e2a5c,0xa285f30c,0xa18152dc
MUX_CONTROL,MUX_STATE,MUX=0xa1815030,0xa181503c,0xa1f53338
GROUP,CHANGED=0xa285f298,0xa2390144
PUBLISH,STOP,RESET,GETTER,DELAY,CLOCK=0x10207424,0x1037b5c8,0x1037b5d0,0x104065a4,0x1017081e,0x101f50cc
POLL_CALLS={CLOCK,GETTER,PUBLISH,STOP,RESET}
VALUES,ROW,CAP=0xa1f40000,57,109
STOCK13=list(range(112,313,8));STOCK12=list(range(108,313,12));STOCK30=list(range(120,313,8));STOCK60=list(range(144,313,8))
ADDED=[48,72,96]
REQUEST=0xa8310000                       # the harness's saved start request
DIAL_ROM,DIAL_RAM,DIAL_ROWS=0x11eb2b34,0xa1816920,112
GUARDS=((0x114d0c3c,7),(0x114d0c40,4),(0x114d0c44,TV),(0x114d05ac,ROWS),(0x10207584,RANGES),
        (0x10207424,0x2101b508),(0x10207428,0x46689000),(0x1020742c,0xffd7f7ff),(0x1020732c,0xdc0d2880),(0x10207588,0x1020730f),
        (0x1037b5c8,0xbdbbf6e3),(0x1037b5d0,0xbdc9f6e3),(0x1025f142,0x212048cb),(0x1025f146,0xf711386c),
        (0x1025f166,0x218048c2),(0x1025f16a,0xf711386c),(0x1025f470,0xa285f304),(0x1025f46c,SVC),(0x102761c4,REC),
        (0x102671c8,PHASE),(0x1025d6d4,0xf0022002),(0x1025d6d8,0x2801f8af),(0x1025f838,0x316c491e),(0x1025f83c,0x0020f851),
        (0x1025f8b4,GROUP),(0x1017081e,0xbc37f6c5),(0x101f50cc,0x4604b51c),(0x104065a4,0xbf03f5ce))
HEADER=('magic','version','header_bytes','capacity','events','saves','errors','polls','fault','guard','sets','clears',
        'refusals','posts','repeats','recoveries','stuck','widens','restores','natives','slow_busy','set_races',
        'publish_errors','readbacks','lost','loops','max_gap_ms','reserved')
KINDS=(None,'start','set','clear','refused','post','recovered','stuck','widen','restore','native','slow_busy','set_race',
       'publish_error','readback','foreign','fight','lost','mode')
LOG_BYTES=112+12*64


class MsrUnit(NikonUnit):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        for page in sorted({x&~0xffff for x in (TV,RANGES,RANGES+ROWS*32,SVC,LEVER,PHASE,MUX_CONTROL,MUX,VALUES,CHANGED)}):
            try:self.u.mem_read(page,4)
            except Exception:self.u.mem_map(page,0x10000)
        self.extra_prefixes+=(LOG,)
        self.reset_records()
    def reset_records(self):
        self.posts=[];self.changed=[];self.mutex=[];self.sleeps=[];self.publish_mode=None;self.script=None;self.other_calls=[]
        self.entries=set();self.prev=0;self.track=True;self.lever_log=[];self.last_lever=0
    def hook(self,u,address,size,context):
        # Firmware functions entered straight from module code (the module image sits at 0xb4...).
        if self.track and 0x10020000<=address<0x12000000 and 0xb4000000<=self.prev<0xb4200000:self.entries.add(address)
        self.prev=address
        if address==getattr(self,'other_entry',None):self.other_calls.append(self.clock_offset)
        # OS primitives the real publish uses: mutex take/give, copy, event set.
        if address==0x10170944:self.mutex.append('take');self.ret(1);return
        if address==0x1017093e:self.mutex.append('give');self.ret(0);return
        if address==0x10170a1c:
            d,s,n=(u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2))
            u.mem_write(d,bytes(u.mem_read(s,n)));self.ret(d);return
        if address==0x10170be8:self.changed.append((u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)));self.ret(0);return
        # Movie service event post: recorded with the recorder word and state at that moment.
        if address==0x1017088c:
            self.posts.append((u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1),self.read(REC),bytes(u.mem_read(STATE,1))[0]))
            self.ret(0);return
        if address==PUBLISH and self.publish_mode=='fail':self.ret(0);return
        if address==PUBLISH and self.publish_mode=='noop':self.ret(1);return
        if address==DELAY and self.script is not None:
            ms=u.reg_read(UC_ARM_REG_R0);self.sleeps.append(ms);self.clock_offset+=ms
            v=self.read(LEVER)
            if v!=self.last_lever:self.lever_log.append(dict(value=v,sleeps=len(self.sleeps)));self.last_lever=v
            self.script(self);self.ret(0);return
        super().hook(u,address,size,context)


class Firmware:
    """The real controller task and start routine (private harness), fed by the module's posts."""
    def __init__(self,make):
        self.t=make();self.recorder=0;self.history=[]
    def state(self):return self.t.state()
    def deliver(self,bits):
        r=self.t.task(bits);assert not r['err'],r['err']
        self.recorder+=r['recorder_calls'];self.history.append(r)
        if r['recorder_calls']:self.t.w32(REC,1)   # what 0x102760ba does after a real recorder start
        return r
    def settle(self):
        while self.t.pending:
            b,self.t.pending=self.t.pending,0;self.deliver(b)
    def press(self,settle=True):
        """Record button: store the request and post 0x10 (0x1025f12c), then the task's pass."""
        self.t.call(0x1025f12c,0,REQUEST)
        b,self.t.pending=self.t.pending,0
        r=self.deliver(b)
        if settle:self.settle()
        return r


def dial(stock,values,flag=0):
    """Real dial enable 0x1012d208 and stepper 0x10129e16 on a published 0x20b list."""
    mu=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
    mu.mem_map(0x10020000,(len(stock)+0xfff)&~0xfff);mu.mem_write(0x10020000,stock)
    mu.mem_map(0xa1800000,0x100000);stack=0xa1a00000;mu.mem_map(stack-0x10000,0x20000)
    mu.mem_write(0x10020100,b'\xfe\xe7')
    mu.mem_write(DIAL_RAM,stock[DIAL_ROM-0x10020000:DIAL_ROM-0x10020000+16*DIAL_ROWS])
    lists,buf,one,keys=0xa1850000,0xa1851000,0xa1852000,0xa1853000
    mu.mem_write(lists,bytes(0x30));mu.mem_write(one,bytes(4))
    mu.mem_write(lists,struct.pack('<4I',0,0,1,one))
    mu.mem_write(lists+0x10,struct.pack('<4I',0,flag,len(values),buf))
    mu.mem_write(buf,struct.pack('<%di'%len(values),*values))
    mu.mem_write(keys,struct.pack('<iii',0,112,0x7fffffff));mu.mem_write(keys+0x10,struct.pack('<iii',0,112,0x7fffffff))
    sp=stack-0x100;mu.mem_write(sp,struct.pack('<I',keys+0x10))
    for reg,v in zip((UC_ARM_REG_SP,UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_LR),
                     (sp,DIAL_RAM,DIAL_ROWS,lists,keys,0x10020101)):mu.reg_write(reg,v)
    mu.emu_start(0x1012d208|1,0x10020100,count=2000000)
    def row(i):return struct.unpack('<iiii',bytes(mu.mem_read(DIAL_RAM+16*i,16)))
    enabled=[row(i)[1] for i in range(DIAL_ROWS) if row(i)[3]]
    def step(i,n):
        sp=stack-0x200;mu.mem_write(sp,bytes(8))
        for reg,v in zip((UC_ARM_REG_SP,UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_LR),
                         (sp,DIAL_RAM,DIAL_ROWS,i,n&0xffffffff,0x10020101)):mu.reg_write(reg,v)
        mu.emu_start(0x10129e16|1,0x10020100,count=100000);return mu.reg_read(UC_ARM_REG_R0)
    def walk(start,n,direction):
        out,i=[],start
        for _ in range(n):i=step(i,direction);out.append(row(i)[1])
        return out
    return enabled,walk


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('host','module','output','refusal_harness'):p.add_argument('--'+n.replace('_','-'),type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output)
    root=Path(audit_z7_pixel_nikon.__file__).resolve().parents[1]
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();s=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and m['api_minimum_bytes']==44
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert m['configuration'].get('movie_slow_range') and m['configuration'].get('pixel_merge_nefx')
    stock=(root/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    sys.path.insert(0,str(a.refusal_harness.resolve()))
    import task_run
    harness_sha=hashlib.sha256(b''.join((a.refusal_harness/n).read_bytes() for n in ('harness_eval.py','task_run.py'))).hexdigest()
    MsrUnit.sound_files={}
    f=MsrUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True)
    f.file_paths=PATHS+NEW
    cache=a.module/'msr-fixture-cache.pickle';key=(m['module_sha256'],h['main_payload_sha256'])
    if cache.exists():
        saved=pickle.loads(cache.read_bytes());assert saved['key']==key
        for lo,data in saved['memory']:
            try:f.u.mem_read(lo,len(data))
            except Exception:f.u.mem_map(lo,len(data))
            f.u.mem_write(lo,data)
        vars(f).update(saved['attrs']);print('Reused exact-hash API44 fixture',flush=True)
    else:
        print('Loading exact candidate through the installed API44 host',flush=True)
        assert f.call(h['symbols']['z7_module_load_once'],HOST_STATE)==8
        f.base=f.words()[12];f.symbols=s;f.setword(40,8)
        f.reply_addr=f.base+s['z7_vm_reply'];f.called_addr=f.base+s['z7_vm_d2_called']
        f.setup(f.base,s);f.write(f.base+s['sm_lcd_rows_ready'],1)
        attrs={}
        for name,value in vars(f).items():
            if name=='u':continue
            try:pickle.dumps(value)
            except Exception:continue
            attrs[name]=value
        memory=[(lo,bytes(f.u.mem_read(lo,hi-lo+1))) for lo,hi,_ in f.u.mem_regions()]
        cache.write_bytes(pickle.dumps(dict(key=key,attrs=attrs,memory=memory)))
        print('Native API44 module load/init completed',flush=True)
    def invalid(u,access,address,size,value,context):
        print(json.dumps(dict(unmapped=hex(address),pc=hex(u.reg_read(UC_ARM_REG_PC)),size=size)),flush=True)
        return False
    f.u.hook_add(UC_HOOK_MEM_INVALID,invalid)
    checks=[]
    def check(n,ok):
        assert ok,n
        checks.append(n);print(n,flush=True)
    def word(n):return f.read(f.base+s[n])
    def header():return dict(zip(HEADER,struct.unpack('<28I',f.u.mem_read(f.base+s['z7_msr_log'],112))))
    def events():
        n=header()['events'];ring=f.base+s['z7_msr_log']+112;out=[]
        for i in range(max(0,n-64),n):
            ms,kind,state,aux,flags,tv,floor=struct.unpack('<I4B2h',f.u.mem_read(ring+12*(i%64),12))
            out.append(dict(ms=ms,kind=KINDS[kind],state=state,aux=aux,flags=flags,tv=tv,floor=floor))
        return out
    def kinds():return [e['kind'] for e in events()]
    def row():return struct.unpack('<8I',f.u.mem_read(RANGES+32*ROW,32))
    def values():
        r=row();return list(struct.unpack('<%di'%r[2],f.u.mem_read(r[3],4*r[2])))
    def native(vals,flag=0,cap=CAP):
        """What the stock producer leaves in the row: header and values, as its own publish would."""
        f.u.mem_write(RANGES+32*ROW,struct.pack('<5I',ID,flag,len(vals),VALUES,cap))
        f.u.mem_write(VALUES,struct.pack('<%di'%len(vals),*vals))
    def state_byte():return bytes(f.u.mem_read(STATE,1))[0]
    def set_state(v):f.u.mem_write(STATE,bytes([v]))
    def set_phase(v):f.u.mem_write(PHASE,bytes([v]))
    # Firmware RAM the module would see, before any poll.
    for i in range(ROWS):f.write(RANGES+32*i,0x100+i if i!=ROW else 0)
    f.u.mem_write(RANGES+32*ROW,struct.pack('<8I',ID,0,len(STOCK13),VALUES,CAP,0,0xb,1))
    f.u.mem_write(VALUES,struct.pack('<%di'%len(STOCK13),*STOCK13))
    f.write(TV,112);f.write(SVC,0);f.write(REC,0);f.write(LEVER,0);f.write(PHASE,0)
    f.write(MUX_CONTROL,MUX);f.write(MUX_STATE,0)
    for off in (0,0x50,0x64):f.write(MUX+off,0)
    f.properties[0x138d]=1;f.properties[0x136f]=3
    f.reset_records();f.sound_files.pop(LOG,None)
    f.clock_offset+=100000   # a camera that has been on for a while
    pristine=snapshot(f)
    # Guards: the module's own table equals the audit's list and the real C 3.80 image bytes.
    table=struct.unpack('<%dI'%(2*len(GUARDS)),f.u.mem_read(f.base+s['z7_msr_guards'],8*len(GUARDS)))
    check('module-guard-table-matches-audit',[tuple(table[i:i+2]) for i in range(0,len(table),2)]==list(GUARDS))
    for address,value in GUARDS:
        check('real-C380-guard-%x'%address,f.read(address)==value and stock[address-0x10020000:address-0x10020000+4]==struct.pack('<I',value))
    # Monitors. Firmware RAM (all mapped 0xa... memory) is compared around every poll:
    # memory hooks are not used, since a Python callback on a store inside a Thumb IT
    # block upsets Unicorn's IT state (the module clears its word with such a store).
    regions=[(lo,hi-lo+1) for lo,hi,_ in f.u.mem_regions() if 0xa0000000<=lo<0xb0000000]
    row_lo,values_lo=RANGES+32*ROW,VALUES
    allowed=lambda ad:ad==LEVER or row_lo<=ad<row_lo+32 or values_lo<=ad<values_lo+4*CAP
    ram=[];stray=[];lever=[]
    def ram_read():return [bytes(f.u.mem_read(lo,n)) for lo,n in regions]
    def ram_diff(before):
        out=[]
        for (lo,n),old in zip(regions,before):
            new=bytes(f.u.mem_read(lo,n))
            if new==old:continue
            for c in range(0,n,4096):
                if new[c:c+4096]!=old[c:c+4096]:
                    out.extend(lo+c+w for w in range(0,min(4096,n-c),4) if new[c+w:c+w+4]!=old[c+w:c+w+4])
        return out
    f.other_entry=(f.base+s['persistence_worker'])&~1
    from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
    md=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    def code(name):
        d=m['function_details'][name];start=d['address']&~1
        return list(md.disasm(packet[64+start:64+start+d['bytes']],start))
    # The two stores to reason word 2 in the poll: set (plain str) and clear (streq in an IT block).
    sites=[]
    poll_code=code('z7_msr_poll')
    for k,x in enumerate(poll_code):
        reg=x.op_str.split(',')[0]
        if x.mnemonic=='movt' and x.op_str.endswith('#0xa285') and any(y.mnemonic=='movw' and y.op_str==reg+', #0xf30c' for y in poll_code[max(0,k-3):k]):
            sites.extend(y for y in poll_code[k+1:k+6] if y.mnemonic.startswith('str') and y.op_str.endswith('[%s]'%reg))
    def poll_once():
        """One direct poll with the RAM diff; lever changes carry the state seen before the poll."""
        pre=dict(state=state_byte(),rec=f.read(REC),phase=bytes(f.u.mem_read(PHASE,1))[0])
        before=ram_read();r=f.call(f.base+s['z7_msr_poll'])
        for ad in ram_diff(before):
            ram.append(ad)
            if not allowed(ad):stray.append(ad)
            if ad==LEVER:lever.append(dict(value=f.read(LEVER),**pre))
        return r
    fw=None
    def fresh():
        nonlocal f,fw
        f=pristine();f.reset_records();f.sound_files.pop(LOG,None)
        ram.clear();lever.clear()
        fw=Firmware(task_run.make)
    def tick(n=1,ms=20,mode='separate',settle=True):
        """n polls, ms apart. Before each the module sees the firmware state; after it
        the firmware sees the module's word, and the task gets the module's posts."""
        r=None
        for _ in range(n):
            set_state(fw.state());f.write(REC,fw.t.r32(REC))
            k=len(f.posts);f.clock_offset+=ms;r=poll_once()
            fw.t.w32(LEVER,f.read(LEVER))
            new=f.posts[k:];assert all(g==GROUP for g,_,_,_ in new),new
            bits=[b for _,b,_,_ in new]
            if mode=='separate':
                for b in bits:fw.deliver(b)
            elif mode=='combined' and bits:fw.deliver(reduce(int.__or__,bits))
            elif mode=='reverse':
                for b in reversed(bits):fw.deliver(b)
            if settle:fw.settle()
        return r
    def until(cond,limit=200,**kw):
        for i in range(limit):
            if cond():return i
            tick(**kw)
        raise AssertionError('condition not reached')
    def widen():
        w=header()['widens'];return until(lambda:header()['widens']>w)

    check('two-lever-store-sites',len(sites)==2 and [y.mnemonic for y in sites]==['str','streq'])
    set_store=f.base+sites[0].address
    # 1. First poll: guard, row, nothing written; list widened only after the row has settled.
    fresh();tick()
    check('first-poll-guard-and-row',word('z7_msr_guard')==1 and word('z7_msr_index')==ROW and kinds()==['start','mode'])
    check('first-poll-no-firmware-stores',not ram and f.read(LEVER)==0 and values()==STOCK13)
    n=widen()
    check('widen-waits-for-settle',n*20>=300-20 and n*20<=400)
    check('widened-movie-M-list',values()==ADDED+STOCK13 and row()[:3]==(ID,0,29) and row()[3]==VALUES and row()[4]==CAP)
    check('widen-through-real-publish',f.changed==[(CHANGED,0x20)] and f.mutex==['take','give'] and header()['readbacks']==0)
    check('widen-stores-only-row-and-values',ram and all(row_lo<=ad<row_lo+32 or values_lo<=ad<values_lo+4*CAP for ad in ram))
    check('poll-calls-only-clock-getter-publish',f.entries<=POLL_CALLS and PUBLISH in f.entries)
    published=values()
    enabled,walk=dial(stock,published)
    check('dial-rows-1-4-1-8-1-15-enabled',{48,72,96}<=set(enabled) and not {56,64,80,88,104}&set(enabled))
    check('dial-steps-slower-to-1-4-and-stops',walk(61,4,-1)==[96,72,48,48])
    check('dial-steps-faster-back-to-1-25',walk(45,3,1)==[72,96,112])
    enabled,walk=dial(stock,STOCK13)
    check('stock-dial-has-no-slow-rows',not {48,72,96}&set(enabled) and walk(61,2,-1)==[112,112])
    enabled,walk=dial(stock,published,flag=1)
    check('dial-flag-disables-all-rows',not enabled)
    tick(30);check('widened-list-stable',header()['widens']==1 and header()['publish_errors']==0)

    # 2. Lever: set only at an added speed, cleared at a normal speed, both only while idle.
    for tv in (96,72,48):
        f.write(TV,tv);tick()
        check('lever-set-at-%d'%tv,f.read(LEVER)==1 and word('z7_msr_owned')==1)
    check('lever-written-once-for-three-slow-speeds',len(lever)==1 and lever[0]['value']==1)
    f.write(TV,112);tick()
    check('lever-cleared-at-1-25',f.read(LEVER)==0 and word('z7_msr_owned')==0 and kinds()[-2:]==['set','clear'])
    f.write(TV,104);tick(3)
    check('no-lever-at-native-1-20',f.read(LEVER)==0 and len(lever)==2)
    f.write(TV,112);tick()
    check('lever-writes-only-while-idle',all(x['state']==0 and x['rec']==0 and x['phase']==0 for x in lever))
    check('no-stray-stores-so-far',not stray)

    # 3. Refusal from state 2 (the task's own 0x4000 arrives first), posts delivered one by one.
    def refuse(mode='separate',settle_press=True,tv=96):
        f.write(TV,tv);tick()
        assert f.read(LEVER)==1 and fw.t.r32(LEVER)==1
        r=fw.press(settle=settle_press)
        return r
    fresh();widen();r=refuse()
    check('press-at-1-15-refused-by-real-task',r['state_after']==1 and fw.state()==2 and fw.recorder==0)
    seen=f.clock_offset;tick()
    check('refusal-seen-next-poll',kinds()[-1]=='refused' and events()[-1]['state']==2 and word('z7_msr_episode')==1)
    posted=None
    for i in range(30):
        k=len(f.posts);tick()
        if f.posts[k:]:posted=f.clock_offset-seen;break
    check('recovery-posted-after-300-ms',posted is not None and 300<=posted<=320)
    check('recovery-posts-0x20-then-0x80',[(g,b) for g,b,_,_ in f.posts]==[(GROUP,0x20),(GROUP,0x80)])
    check('recovered-from-state-2-to-0',fw.state()==0 and fw.recorder==0)
    tick()
    check('recovery-logged',kinds()[-3:]==['refused','post','recovered'] and events()[-1]['aux']==1 and header()['recoveries']==1)
    check('lever-kept-while-slow',f.read(LEVER)==1 and len(lever)==1)
    check('task-recovery-notes',[n for x in fw.history[-2:] for n,_ in x['notes']]==['0x4170001','0x4170003'])
    # A second press while the lever is set: watched and recovered again.
    fw.press();tick(25)
    check('second-press-refused-and-recovered',fw.state()==0 and header()['refusals']==2 and header()['recoveries']==2 and fw.recorder==0)
    # Clear only after recovery, then a normal start records.
    f.write(TV,112);tick()
    check('clear-after-recovery',f.read(LEVER)==0 and fw.t.r32(LEVER)==0 and lever[-1]['value']==0 and lever[-1]['state']==0)
    r=fw.press()
    check('start-after-clear-calls-recorder',fw.recorder==1 and '0x4170102' in [n for n,_ in r['notes']])
    f.write(PHASE,1);tick(6)
    check('recording-restores-stock-list',values()==STOCK13 and header()['restores']==1)
    check('no-posts-while-recording',all(rec==0 for _,_,rec,_ in f.posts))
    # 3b. The same sequence again, ending with the real start routine's result byte.
    fresh();widen();refuse();tick(25);f.write(TV,112);tick()
    assert fw.state()==0 and f.read(LEVER)==0
    fw.t.call(0x1025f12c,0,REQUEST);fw.t.pending=0
    res,status,reasons,_=fw.t.start()
    check('start-routine-returns-1-after-clear',res==1 and len(fw.t.rec_calls)==1)

    # 4. Refusal from state 1 (0x4000 not yet delivered); the posts arrive as one 0xa0.
    fresh();widen();refuse(settle_press=False)
    check('state-1-before-recovery',fw.state()==1 and fw.t.pending==0x4000)
    held,fw.t.pending=fw.t.pending,0
    until(lambda:f.posts,limit=30,settle=False,mode='combined')
    check('recovered-from-state-1-with-0xa0',fw.state()==0 and fw.recorder==0 and fw.history[-1]['bits']=='0xa0')
    fw.deliver(held)
    check('late-0x4000-leaves-idle',fw.state()==0 and fw.recorder==0)
    tick();check('state-1-recovery-logged',kinds()[-1]=='recovered' and header()['repeats']==0)

    # 5. Posts out of order (0x80 first, ignored in state 1): the single repeat recovers.
    fresh();widen();refuse(settle_press=False);fw.t.pending=0
    until(lambda:f.posts,limit=30,mode='reverse')
    check('reverse-order-leaves-state-2',fw.state()==2)
    until(lambda:len(f.posts)==4,limit=20)
    check('repeat-after-200-ms-recovers',fw.state()==0 and header()['repeats']==1 and fw.recorder==0)
    tick();check('repeat-logged',kinds()[-1]=='recovered' and events()[-1]['aux']==2)

    # 6. Stuck: the task never runs the posts. Two posts, then a fault and no more posts.
    fresh();widen();refuse()
    for i in range(60):tick(mode='drop')
    check('stuck-after-post-and-repeat',header()['stuck']==1 and word('z7_msr_fault')==3 and len(f.posts)==4)
    check('stuck-restores-stock-list',values()==STOCK13)
    check('stuck-keeps-lever-while-service-busy',f.read(LEVER)==1 and lever[-1]['value']==1)
    tick(50,mode='drop');check('stuck-no-more-posts',len(f.posts)==4)
    fw.deliver(0x80);f.write(TV,112);tick(2)
    check('stuck-ends-when-service-idle',f.read(LEVER)==0 and 'recovered' in kinds()[-3:] and fw.recorder==0)

    # 7. Recording: never touch the lever or post while the recorder word is 1.
    fresh();widen();fw.press();set_phase(1)
    check('normal-start-records',fw.recorder==1 and fw.t.r32(REC)==1)
    f.write(TV,96);tick(100)
    check('no-lever-while-recording',not lever and f.read(LEVER)==0 and not f.posts)
    check('slow-busy-logged-once',header()['slow_busy']==1 and kinds().count('slow_busy')==1)
    check('stock-list-while-recording',values()==STOCK13)
    # The lever already set when a real start races it: left alone until the service is idle.
    fresh();widen();f.write(TV,96);tick()
    fw.t.w32(LEVER,0);fw.press();set_phase(1)
    check('race-start-records',fw.recorder==1)
    tick(60);f.write(TV,112);tick(60)
    check('owned-lever-untouched-while-recording',len(lever)==1 and f.read(LEVER)==1 and not f.posts and header()['refusals']==0)
    fw.t.w32(REC,0);set_phase(0);fw.t.wb(STATE,0);tick(2)   # the recording's own stop ends at idle
    check('lever-cleared-after-recording-ends',f.read(LEVER)==0 and lever[-1]['state']==0 and lever[-1]['rec']==0)
    # A start lands exactly as the lever is stored: logged, never posted.
    fresh();widen()
    def race(u,address,size,context):
        u.mem_write(STATE,bytes([1]));u.mem_write(REC,struct.pack('<I',1))
    hr=f.u.hook_add(UC_HOOK_CODE,race,begin=set_store,end=set_store)
    f.write(TV,96);set_state(0);f.clock_offset+=20;k=len(stray);poll_once();f.u.hook_del(hr)
    check('race-stores-are-the-injected-start',set(stray[k:])=={SVC,REC});del stray[k:]   # the test's own writes
    check('set-race-logged',header()['set_races']==1 and 'set_race' in kinds() and f.read(LEVER)==1)
    for i in range(30):f.clock_offset+=20;poll_once()
    check('set-race-no-episode-no-posts',header()['refusals']==0 and not f.posts and f.read(LEVER)==1)

    # 8. List paths: re-assert after a native rewrite, restore on mode change, refusals.
    fresh();widen();native(STOCK13);tick(5)
    check('native-rewrite-seen',kinds()[-1]=='native' and values()==STOCK13)
    n=widen();check('reassert-after-settle',values()==ADDED+STOCK13 and header()['widens']==2 and n*20>=280)
    for prop,value,name in ((0x136f,1,'leaving-M'),(0x138d,0,'photo-mode')):
        fresh();widen();f.properties[prop]=value;tick(6)
        check('restore-on-'+name,values()==STOCK13 and header()['restores']==1)
        tick(100);check('no-widen-after-'+name,header()['widens']==1)
    fresh();widen();set_phase(1);tick(6);check('restore-on-recorder-phase',values()==STOCK13)
    set_phase(0);tick(60);check('widen-again-after-phase-idle',values()==ADDED+STOCK13)
    for vals,name in ((STOCK12,'half-step'),(STOCK30,'30p')):
        fresh();native(vals);widen()
        check('widen-'+name,values()==ADDED+vals)
    for vals,flag,cap,name in ((STOCK60,0,CAP,'60p'),(STOCK13,1,CAP,'flag'),(STOCK13,0,len(STOCK13)+2,'capacity'),
                               (list(reversed(STOCK13)),0,CAP,'unsorted')):
        fresh();native(vals,flag,cap);tick(60)
        check('no-widen-'+name,header()['widens']==0 and values()==vals and not f.changed)
    fresh();f.properties[0x136f]=2;tick(60);check('no-widen-outside-M',header()['widens']==0)
    fresh();f.properties[0x138d]=0;tick(60);check('no-widen-in-photo-mode',header()['widens']==0)
    # Publish errors: no widen; a failed restore is a fault and is retried until it works.
    fresh();f.publish_mode='fail';tick(30)
    check('publish-error-faults',word('z7_msr_fault')==4 and header()['widens']==0 and values()==STOCK13)
    tick(60);check('no-widen-after-publish-fault',header()['widens']==0)
    fresh();widen();f.publish_mode='fail';f.properties[0x136f]=1;tick(6)
    check('failed-restore-faults',word('z7_msr_fault')==4 and header()['publish_errors']>=1)
    f.publish_mode=None;tick(6)
    check('restore-retried-after-error',values()==STOCK13 and header()['restores']==1)
    fresh();f.publish_mode='noop';tick(30)
    check('readback-mismatch-logged',header()['readbacks']>=1 and 'readback' in kinds())
    # Fight: the producer keeps rewriting; at most 20 widens a minute, then stock stays.
    fresh();widen()
    for i in range(25):native(STOCK13);tick(60)
    check('fight-fault-after-20-widens',word('z7_msr_fault')==5 and header()['widens']==20 and values()==STOCK13)

    # 9. Foreign word: never written by us.
    fresh();f.write(LEVER,1);tick(30);f.write(TV,96);tick(10)
    check('foreign-word-at-start',word('z7_msr_fault')==2 and word('z7_msr_guard')==0 and not lever and header()['widens']==0)
    fresh();widen();f.write(LEVER,5);f.write(TV,96);tick(10)
    check('foreign-word-later',word('z7_msr_fault')==2 and not lever and f.read(LEVER)==5)
    check('foreign-restores-list',values()==STOCK13)
    # Guards: one changed ROM word disables everything.
    for address,value in GUARDS[:6]:
        fresh();f.write(address,value^1);f.write(TV,96);tick(40)
        check('guard-%x-disables'%address,word('z7_msr_guard')==0 and not lever and header()['widens']==0 and f.read(LEVER)==0)
        f.write(address,value)

    # 10. The resident worker through the host: 20 ms polls while in movie mode.
    check('no-stray-firmware-RAM-stores',not stray)
    fresh()
    marks={}
    def script(g):
        n=len(g.sleeps)
        if n==40:g.write(TV,96);marks['tv']=n
        if n==120:g.write(TV,112)
        if n==260:g.properties[0x138d]=0
        assert n<2000,'loop did not end'
    f.script=script;f.call(h['symbols']['z7_module_worker_tick']);f.script=None
    check('worker-registered-through-host',len(f.other_calls)>=1)
    check('fast-loop-20-ms',f.sleeps and set(f.sleeps)=={20} and 260<=len(f.sleeps)<=270)
    check('lever-set-within-one-poll',f.lever_log and f.lever_log[0]['value']==1 and f.lever_log[0]['sleeps']==marks['tv']+1)
    check('lever-cleared-in-loop',len(f.lever_log)==2 and f.lever_log[1]['value']==0)
    check('other-workers-about-once-a-second',5<=len(f.other_calls)<=7)
    check('loop-ends-after-photo-mode',values()==STOCK13 and word('z7_msr_looping')==0)
    check('loop-gap-logged',header()['max_gap_ms']==20 and header()['loops']>=5)
    check('no-save-while-widened-or-recent',LOG not in f.sound_files)
    f.sleeps.clear();f.other_calls.clear()
    for i in range(5):f.clock_offset+=1000;f.call(h['symbols']['z7_module_worker_tick'])
    check('photo-mode-no-loop',not f.sleeps and len(f.other_calls)==5)
    data=f.sound_files.get(LOG,b'')
    check('idle-save',len(data)==LOG_BYTES and header()['saves']==1)
    d=decode(data)
    check('decoder-header',d['header']['magic']==0x524d375a and d['header']['widens']==1 and d['header']['sets']==1 and d['fault']=='none')
    check('decoder-events',[e['kind'] for e in d['entries'] if e['kind'] in ('widen','set','clear','restore')]==['widen','set','clear','restore']
          and any(e['tv_label']=='1/15' for e in d['entries']))
    out.with_suffix('.dat').write_bytes(data)
    for i in range(5):f.clock_offset+=1000;f.call(h['symbols']['z7_module_worker_tick'])
    check('no-save-without-new-events',header()['saves']==1)
    # No save while the list is up, a recovery runs or the movie mux is busy.
    fresh()
    def stay(g):
        if len(g.sleeps)>=400:g.properties[0x138d]=0
    f.script=stay;f.call(h['symbols']['z7_module_worker_tick']);f.script=None
    check('no-save-in-movie-loop',LOG not in f.sound_files)
    f.write(MUX_STATE,1)
    for i in range(5):f.clock_offset+=1000;f.call(h['symbols']['z7_module_worker_tick'])
    check('no-save-while-mux-busy',LOG not in f.sound_files)
    f.write(MUX_STATE,0);f.clock_offset+=1000;f.call(h['symbols']['z7_module_worker_tick'])
    check('save-after-mux-idle',len(f.sound_files.get(LOG,b''))==LOG_BYTES)

    # 11. Code shape: no exclusive access, firmware calls only through registers.
    ins=[x for name in m['function_details'] if name.startswith('z7_msr_') for x in code(name)]
    check('no-exclusive-instructions',ins and not any(x.mnemonic.startswith(('ldrex','strex','clrex')) for x in ins))
    check('firmware-calls-through-registers',all(not x.mnemonic.startswith('blx') or not x.op_str.startswith('#') for x in ins))
    check('direct-calls-stay-in-module',all(0<=int(x.op_str[1:],16)<m['image_bytes'] for x in ins if x.mnemonic=='bl'))
    result=dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],host_main_sha256=h['main_payload_sha256'],
                refusal_harness_sha256=harness_sha,log_bytes=LOG_BYTES,
                supplied=['OS mutex, copy, event set and event post','clock and delay','property getter','file services','firmware RAM words (0x20b row, service state, recorder, reason word 2)'],
                real_code=['range publish 0x10207425','dial enable 0x1012d208','dial stepper 0x10129e16',
                           'controller task 0x1025e41e','start routine 0x1025df2c','stop/reset veneers 0x1037b5c9/0x1037b5d1'],
                module_writes_firmware_RAM=['reason word 2 (0xa285f30c)','0x20b row through the native publish'],
                camera_access=False,scope=__doc__)
    out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(dict(passed=True,count=len(checks))))

if __name__=='__main__':main()
