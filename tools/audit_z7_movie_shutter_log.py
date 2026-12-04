"""Scoped compiled original-Z7 read-only movie shutter logger checks (MIT).

Loads the exact --movie-shutter-log candidate through the installed API44 host
loader in the audit_z7_pixel_nikon fixture (NikonUnit) and runs only its
worker. RAM windows, the clock and the file services are supplied; the ROM
guard words are the real C 3.80 image bytes. Checks: guard binding, sampling of
every window, idle change detection, per-poll recording samples, no save while
the encoder or movie mux is busy, bounded saves, ring, decoder, refusal paths,
no firmware RAM stores and no firmware code beyond the clock, cache-clean and
file services. Not checked: real sensor or recorder behavior. No camera, no card.
"""
import argparse,hashlib,json,pickle,struct
from pathlib import Path
from unicorn import UC_HOOK_MEM_WRITE,UC_HOOK_MEM_READ,UC_HOOK_BLOCK
from audit_z7_pixel_nikon import NikonUnit,snapshot
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output

LOG='A:\\Z7MSS.DAT'
SIZE=96+788*96
ENC,SBASE,SENSOR,EVENTS,REQUEST=0xa18152d0,0xa18fa598,0xa18fa624,0xa2383048,0xa23830d0
REC,REC_B,FPS,PROPS,RANGES=0xa1f71118,0xa1f71260,0xa1f71ba0,0xa24e2e00,0xa18bd69c
MUX_CONTROL,MUX_STATE,MUX=0xa1815030,0xa181503c,0xa1f53338
VALUES=0xa1f40000
WINDOWS=((ENC,16),(SBASE,8),(SENSOR,48),(EVENTS,13),(REQUEST,16),(REC,24),(REC_B,16),(FPS,8),(PROPS,20))
GUARDS=((0x1017b630,0xa18fa598),(0x102671c8,0xa18152dc),(0x102671cc,0x10266ea9),(0x102671d0,0xa1f71118),
        (0x100f5230,0x100f482b),(0x114d05ac,243))
ALLOWED={0x101f50cc,0x101e9f38,0x1027c0da,0x1027c048,0x1027bfcc}
ROW=57
# Nikon's clock, cache-clean and file wrappers with their internal helpers (memset, cache line op).
SERVICE_SPANS=((0x101f50cc,0x101f5100),(0x101e9f38,0x101e9f70),(0x101e3e2a,0x101e3e60),(0x10170a80,0x10170ab0),(0x1027bea0,0x1027c110))
STOCK_VALUES=[112,120,128,136,144,152,160,168]

class LogUnit(NikonUnit):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        for page in sorted({x&~0xffff for x in (ENC,SBASE,SENSOR,EVENTS,REC,REC_B,FPS,PROPS,RANGES,RANGES+243*32,MUX_CONTROL,MUX,VALUES)}):
            try:self.u.mem_read(page,4)
            except Exception:self.u.mem_map(page,0x10000)
        self.extra_prefixes+=(LOG,)
    def hook(self,u,address,size,context):
        fault=getattr(self,'mss_fault',None)
        from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3
        if address==0x1027c0da and fault=='open' and self.cstring(u.reg_read(UC_ARM_REG_R0))==LOG:
            self.ret(0x80000001);return
        if address==0x1027c048 and fault=='short' and self.sound_handles.get(u.reg_read(UC_ARM_REG_R0),[None])[0]==LOG:
            n=u.reg_read(UC_ARM_REG_R2)-1
            self.sound_files[LOG]=bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1),n))
            u.mem_write(u.reg_read(UC_ARM_REG_R3),struct.pack('<I',n));self.ret(0);return
        super().hook(u,address,size,context)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('host','module','output'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();s=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and m['api_minimum_bytes']==44
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert m['configuration'].get('movie_shutter_log') and m['configuration'].get('pixel_merge_nefx')
    LogUnit.sound_files={}
    f=LogUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True)
    f.file_paths=PATHS+NEW
    cache=a.module/'mss-fixture-cache.pickle';key=(m['module_sha256'],h['main_payload_sha256'])
    if cache.exists():
        saved=pickle.loads(cache.read_bytes());assert saved['key']==key
        for lo,data in saved['memory']:
            try:f.u.mem_read(lo,len(data))
            except Exception:f.u.mem_map(lo,len(data))
            f.u.mem_write(lo,data)
        vars(f).update(saved['attrs']);print('Reused exact-hash API44 fixture',flush=True)
    else:
        print('Loading exact candidate through the installed API44 host',flush=True)
        assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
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
    stock=(Path(__file__).resolve().parents[1]/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    def invalid(u,access,address,size,value,context):
        from unicorn.arm_const import UC_ARM_REG_PC
        print(json.dumps(dict(unmapped=hex(address),pc=hex(u.reg_read(UC_ARM_REG_PC)),size=size)),flush=True)
        return False
    from unicorn import UC_HOOK_MEM_INVALID,UC_HOOK_CODE
    f.u.hook_add(UC_HOOK_MEM_INVALID,invalid)
    import os
    if os.environ.get('MSS_TRACE'):
        from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3
        trace=[]
        def code(u,address,size,context):
            trace.append((hex(address),[hex(u.reg_read(r)) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]));del trace[:-30]
        f.u.hook_add(UC_HOOK_CODE,code)
        def invalid2(u,access,address,size,value,context):
            for t in trace:print(t)
            return False
        f.u.hook_add(UC_HOOK_MEM_INVALID,invalid2)
    checks=[]
    def check(n,ok):
        assert ok,n
        checks.append(n);print(n,flush=True)
    def word(n):return f.read(f.base+s[n])
    def put(n,v):f.write(f.base+s[n],v)
    def worker():return f.call(f.base+s['z7_mss_worker'])
    def prepare():
        for k,(address,n) in enumerate(WINDOWS):
            f.u.mem_write(address,struct.pack('<%dI'%n,*[(0x1000*(k+1)+i)&0xffffffff for i in range(n)]))
        f.u.mem_write(ENC+0xc,b'\0\0\0\0')
        f.write(PROPS+4*0x0b,112);f.write(PROPS+4*0x04,96)
        f.write(SENSOR+0xc,192);f.write(SENSOR+0x10,112*8)
        for i in range(243):f.write(RANGES+32*i,0x100+i if i!=ROW else 0)
        f.u.mem_write(RANGES+32*ROW,struct.pack('<5I',0x20b,0,len(STOCK_VALUES),VALUES,109))
        f.u.mem_write(VALUES,struct.pack('<%dI'%len(STOCK_VALUES),*STOCK_VALUES))
        f.write(MUX_CONTROL,MUX);f.write(MUX_STATE,0)
        for off in (0,0x50,0x64):f.write(MUX+off,0)
    prepare();restore=snapshot(f)
    for address,value in GUARDS:
        check('real-C380-guard-%x'%address,f.read(address)==value and stock[address-0x10020000:address-0x10020000+4]==struct.pack('<I',value))
    writes=[];blocks=set();entries=set();last=[0]
    def on_write(u,access,address,size,value,context):
        if 0xa0000000<=address<0xb0000000:writes.append(hex(address))
    def on_block(u,address,size,context):
        if 0x10020000<=address<0x12000000:
            blocks.add(address)
            if not 0x10020000<=last[0]<0x12000000:entries.add(address)
        last[0]=address
    hw=f.u.hook_add(UC_HOOK_MEM_WRITE,on_write);hb=f.u.hook_add(UC_HOOK_BLOCK,on_block)
    worker()
    check('first-poll-recorded',word('z7_mss_events')==1 and word('z7_mss_guard')==1)
    check('movie-Tv-range-row-found',word('z7_mss_range_index')==ROW)
    base=f.base+s['z7_mss_log']
    def rec(i):return struct.unpack('<197I',f.u.mem_read(base+96+788*(i%96),788))
    r=rec(0);k=4
    for address,n in WINDOWS:
        check('window-%x-copied'%address,list(r[k:k+n])==list(struct.unpack('<%dI'%n,f.u.mem_read(address,4*n))));k+=n
    check('range-row-copied',list(r[k:k+8])==list(struct.unpack('<8I',f.u.mem_read(RANGES+32*ROW,32))))
    check('range-values-copied',list(r[k+8:k+8+len(STOCK_VALUES)])==STOCK_VALUES and r[2]&2 and not r[2]&1)
    worker();check('unchanged-idle-poll-suppressed',word('z7_mss_events')==1)
    check('no-firmware-RAM-stores',not writes)
    check('no-file-before-quiet',LOG not in f.sound_files)
    for address in (ENC+0xc,ENC+0x10,ENC+0x18,SENSOR,SENSOR+0xc,SENSOR+0x10,SENSOR+0x5c,SENSOR+0x60,REQUEST+8,REQUEST+0xc,
                    REQUEST+0x1c,PROPS+0x10,PROPS+0x2c,PROPS+0x30,PROPS+0x34,RANGES+32*ROW+4,RANGES+32*ROW+8,VALUES,VALUES+4,FPS+0x18):
        if address==ENC+0xc:continue  # the phase byte is the recording test below
        before=word('z7_mss_events');old=f.read(address);f.write(address,old^0x10);worker()
        check('idle-change-recorded-%x'%address,word('z7_mss_events')==before+1)
        f.write(address,old);worker()
    check('still-no-firmware-RAM-stores',not writes)
    f.u.hook_del(hw);f.u.hook_del(hb)
    check('only-clock-service-before-save',entries=={0x101f50cc})
    # Recording: phase byte nonzero records every poll and blocks every save.
    f.clock_offset+=4000;f.u.mem_write(ENC+0xc,b'\x01')
    before=word('z7_mss_events')
    for i in range(5):f.clock_offset+=4000;worker()
    check('recording-records-every-poll',word('z7_mss_events')==before+5 and rec(word('z7_mss_events')-1)[2]&1)
    check('no-save-while-encoder-active',LOG not in f.sound_files and word('z7_mss_saves')==0)
    f.u.mem_write(ENC+0xc,b'\0');f.write(MUX_STATE,1);worker();f.clock_offset+=4000;worker()
    check('no-save-while-mux-busy',LOG not in f.sound_files)
    f.write(MUX_STATE,0)
    for off in (0,0x50,0x64):
        f.write(MUX+off,7);f.clock_offset+=4000;worker()
        check('no-save-while-mux-word-%x'%off,LOG not in f.sound_files)
        f.write(MUX+off,0)
    check('busy-polls-counted',struct.unpack_from('<I',f.u.mem_read(base+48,4))[0]==10)
    f.clock_offset+=1000;worker();check('idle-transition-recorded-without-save',LOG not in f.sound_files)
    blocks.clear();entries.clear();last[0]=0;hb=f.u.hook_add(UC_HOOK_BLOCK,on_block)
    f.clock_offset+=4000;worker();f.u.hook_del(hb)
    data=f.sound_files.get(LOG,b'')
    check('idle-quiet-save',len(data)==SIZE and word('z7_mss_saves')==1)
    if os.environ.get('MSS_TRACE'):print(json.dumps(dict(entries=sorted(hex(x) for x in entries),outside=sorted(hex(x) for x in blocks if not any(a<=x<b for a,b in SERVICE_SPANS)))),flush=True)
    check('save-calls-only-clock-cache-and-file-services',entries<=ALLOWED and 0x1027c0da in entries and all(any(lo<=x<hi for lo,hi in SERVICE_SPANS) for x in blocks))
    hh=struct.unpack_from('<24I',data)
    check('header-layout',hh[:4]==(0x534d375a,1,788,96) and hh[9]==1 and hh[10]==243 and hh[11]==ROW)
    check('header-windows',hh[14:24]==(ENC,SBASE,SENSOR,EVENTS,REQUEST,REC,REC_B,FPS,PROPS,RANGES))
    from decode_z7_movie_shutter_log import decode
    d=decode(data);e=d['entries'][0]['named']
    check('decoder-named-fields',e['movie_tv_value']==112 and e['movie_tv']=='1/25' and e['range_slowest']==112 and e['range_count']==len(STOCK_VALUES) and e['range_id']=='0x20b')
    check('decoder-recording-flag',any(x['named']['recording'] for x in d['entries']) and d['recording_polls']==10)
    out.with_suffix('.dat').write_bytes(data)
    f.write(PROPS+0x2c,104);worker();f.clock_offset+=3000;worker()
    check('ten-second-save-limit',word('z7_mss_saves')==1)
    f.clock_offset+=10000;worker();check('next-save-after-ten-seconds',word('z7_mss_saves')==2)
    f.u.mem_write(ENC+0xc,b'\x01')
    for i in range(120):f.clock_offset+=1000;worker()
    f.u.mem_write(ENC+0xc,b'\0');n=word('z7_mss_events')
    check('latest-96-ring',sorted(rec(i)[0] for i in range(96))==list(range(n-96,n)))
    put('z7_mss_saves',40);f.write(PROPS+0x2c,100);worker();f.clock_offset+=20000;worker()
    check('forty-save-cap',word('z7_mss_saves')==40)
    # Values pointer outside RAM bounds is not dereferenced.
    f=restore();reads=[]
    f.write(RANGES+32*ROW+12,0xc0000000)
    def on_read(u,access,address,size,value,context):reads.append(address)
    hr=f.u.hook_add(UC_HOOK_MEM_READ,on_read,begin=0xc0000000,end=0xc0001000)
    worker();f.u.hook_del(hr)
    check('bad-values-pointer-not-read',not reads and not rec(0)[2]&2 and rec(0)[4+16+8+48+13+16+24+16+8+20+8]==0)
    f=restore();f.write(RANGES+32*ROW+8,0);worker()
    check('empty-range-not-read',not rec(0)[2]&2)
    # Each ROM guard refuses all RAM sampling; the header alone is saved once.
    for address,value in GUARDS:
        f=restore();f.write(address,value^1);reads=[]
        hooks=[f.u.hook_add(UC_HOOK_MEM_READ,on_read,begin=lo,end=lo+4*n) for lo,n in WINDOWS]
        worker()
        for x in hooks:f.u.hook_del(x)
        check('guard-%x-refuses-sampling'%address,word('z7_mss_guard')==0 and not reads and word('z7_mss_events')==0)
        f.clock_offset+=3000;worker();hh=struct.unpack_from('<24I',f.sound_files[LOG])
        check('guard-%x-header-saved'%address,hh[9]==0 and hh[4]==0 and word('z7_mss_saves')==1)
        f.clock_offset+=20000;worker();check('guard-%x-single-save'%address,word('z7_mss_saves')==1)
    for fault in ('open','short'):
        f=restore();worker();f.clock_offset+=3000;f.mss_fault=fault;worker()
        check('file-'+fault+'-error-counted',word('z7_mss_errors')==1 and not word('z7_mss_saves'))
        f.mss_fault=None;f.clock_offset+=10000;worker()
        check('file-'+fault+'-retries-after-ten-seconds',word('z7_mss_saves')==1 and len(f.sound_files[LOG])==SIZE)
    from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
    md=Cs(CS_ARCH_ARM,CS_MODE_THUMB);ins=[]
    for name,detail in m['function_details'].items():
        if name.startswith('z7_mss_'):
            start=detail['address']&~1
            ins.extend(x for x in md.disasm(packet[64+start:64+start+detail['bytes']],start))
    check('logger-no-exclusive-instructions',not any(x.mnemonic.startswith(('ldrex','strex','clrex')) for x in ins))
    check('logger-no-indirect-calls-except-services',all(not x.mnemonic.startswith('blx') or x.op_str.startswith('r') for x in ins))
    result=dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],host_main_sha256=h['main_payload_sha256'],
                log_bytes=SIZE,supplied=['RAM windows','clock','file services'],camera_logger_writes_firmware_RAM=False,
                camera_logger_calls_movie_code=False,camera_access=False,scope=__doc__)
    out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(dict(passed=True,count=len(checks))))

if __name__=='__main__':main()
