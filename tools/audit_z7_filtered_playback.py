"""No-filter Z7 copy parity and scoped read-only playback logger checks (MIT).

Original query/normalizer/rating code runs. Catalogue services and file results
are supplied. Copies and RAM redirection exist only inside this offline fixture.
"""
import argparse,hashlib,json,pickle,struct
from pathlib import Path
from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_PC
from audit_splash_image import NativePNG,MEM
from audit_z7_pixel_nikon import NikonUnit,snapshot
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output

LOG='A:\\Z7PBK.DAT'
def translate(info,value,reverse=False):
    for a,b,v in info['spans']+[(info['table_C'][0],sum(info['table_C'][:2]),info['table_C'][2])]:
        if reverse:
            if v<=value&~1<v+b-a:return a+value-v
        elif a<=value&~1<b:return v+value-a
    return value

class QueryFixture(NativePNG):
    def __init__(self,raw,info,copy,use_copy):
        self.info=info;self.calls=[];self.use_copy=use_copy;self.seek=0;self.count=0
        super().__init__(raw)
        self.u.mem_map(info['base'],(len(copy)+4095)&~4095);self.u.mem_write(info['base'],copy)
        self.u.mem_map(0xa2880000,0x20000)
        for address,native,target in info['ram_redirects']:
            self.u.mem_write(address,struct.pack('<I',target if use_copy else native))
        spec=bytearray(0x2c);struct.pack_into('<I',spec,0,0x101)
        struct.pack_into('<H',spec,0x14,0x77);spec[0x1a]=1;struct.pack_into('<H',spec,0x2a,0x7f)
        self.u.mem_write(MEM+0x1000,bytes(spec));self.u.mem_write(MEM+0x2000,bytes(16))
    def hook(self,u,a,size,context):
        services={0x1031fa20:0,0x103098b6:0x12345678,0x1031fa36:0,0x1031f878:0}
        if a in services or a in (0x104db474,0x104db4b6):
            args=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
            event=dict(address=hex(a),args=[translate(self.info,v,True) for v in args])
            if a in (0x104db474,0x104db4b6):
                event['descriptor']=bytes(u.mem_read(args[0],20)).hex()
                if args[1]:event['filter']=bytes(u.mem_read(args[1],2)).hex()
                if a==0x104db474:
                    self.seek+=1;u.mem_write(args[3],struct.pack('<I',0x123));result=0x042a0080
                else:self.count+=1;result=7
            else:result=services[a]
            self.calls.append(event);self.ret(result);return
        super().hook(u,a,size,context)

class LogFixture(NikonUnit):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.u.mem_map(0xa2880000,0x10000)
        self.extra_prefixes+=(LOG,);self.write(0xa288f2f0,0x102b5461)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('copy','host','module','output'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output)
    info=json.loads((a.copy/'copy.json').read_text());copy=(a.copy/'copy.bin').read_bytes()
    raw=(a.host/'module-host.emulator.main.bin').read_bytes();h=json.loads((a.host/'module-host.emulator.json').read_text())
    assert hashlib.sha256(copy).hexdigest()==info['sha256']
    checks=[]
    def check(n,ok):assert ok,n;checks.append(n);print(n,flush=True)
    # The host changes no bytes in the eight playback spans or their ROM table.
    stock=(Path(__file__).resolve().parents[1]/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    for lo,hi,v in info['spans']:check('stock-span-'+hex(lo),raw[lo-0x10020000:hi-0x10020000]==stock[lo-0x10020000:hi-0x10020000])
    parity=[]
    for name,entry in [('full-frame-seek',0x1033a704),('thumbnail-count',0x1033aa1c)]:
        results=[]
        for copied in (False,True):
            f=QueryFixture(raw,info,copy,copied)
            target=translate(info,entry) if copied else entry
            # The full-frame query is selected through table C, including its
            # corrected prefix. Count is the native thumbnail query entry.
            if name=='full-frame-seek':target=int.from_bytes(f.u.mem_read(translate(info,0x11545e6c) if copied else 0x11545e6c,4),'little')
            result=f.call(target,MEM+0x1000,MEM+0x2000)
            # Exclude only the intentional offline RAM handler-pointer stores.
            for address,native,target in info['ram_redirects']:f.u.mem_write(address,struct.pack('<I',native))
            state=bytes(f.u.mem_read(0xa1800000,0x110000))+bytes(f.u.mem_read(MEM+0x1000,0x1010))
            results.append(dict(result=result,calls=f.calls,state=state,seek=f.seek,count=f.count))
        check(name+'-result-identical',results[0]['result']==results[1]['result'])
        check(name+'-calls-identical',results[0]['calls']==results[1]['calls'])
        check(name+'-state-identical',results[0]['state']==results[1]['state'])
        check(name+'-service-reached',results[1]['seek']==1 if name=='full-frame-seek' else results[1]['count']==1)
        parity.append(dict(name=name,result=results[1]['result'],calls=results[1]['calls'],state_sha256=hashlib.sha256(results[1]['state']).hexdigest()))
    check('133-RAM-handler-redirects',len(info['ram_redirects'])==133 and all(translate(info,native)==target and target!=native for _,native,target in info['ram_redirects']))
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();s=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256']
    LogFixture.sound_files={};f=LogFixture(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True)
    f.file_paths=PATHS+NEW;cache=a.module/'playback-fixture-cache.pickle';key=(m['module_sha256'],h['main_payload_sha256'])
    if cache.exists():
        saved=pickle.loads(cache.read_bytes());assert saved['key']==key
        for lo,data in saved['memory']:
            try:f.u.mem_read(lo,len(data))
            except Exception:f.u.mem_map(lo,len(data))
            f.u.mem_write(lo,data)
        vars(f).update(saved['attrs']);print('Reused exact-hash API44 fixture',flush=True)
    else:
        print('Loading playback logger through native API44 host',flush=True)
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
    restore=snapshot(f)
    def worker():return f.call(f.base+s['z7_pb_worker'])
    def word(n):return f.read(f.base+s[n])
    writes=[];playback_calls=[]
    def record_write(u,access,address,size,value,context):
        if 0xa0000000<=address<0xb0000000:writes.append(hex(address))
    hook=f.u.hook_add(UC_HOOK_MEM_WRITE,record_write)
    worker();check('first-poll-recorded',word('z7_pb_events')==1)
    worker();check('unchanged-poll-suppressed',word('z7_pb_events')==1)
    check('no-firmware-RAM-stores',not writes);f.u.hook_del(hook)
    # No playback entry may run during the logger worker.
    from unicorn import UC_HOOK_CODE
    def no_playback(u,address,size,context):
        if any(lo<=address<hi for lo,hi,v in info['spans']):playback_calls.append(address)
    hook=f.u.hook_add(UC_HOOK_CODE,no_playback)
    f.clock_offset=3000;worker();f.u.hook_del(hook)
    check('no-playback-code-calls',not playback_calls)
    data=f.sound_files[LOG];hh=struct.unpack_from('<15I',data)
    check('log-header-and-layout',hh[:3]==(0x4250375a,1,592) and len(data)==39028)
    check('all-handler-words-polled',hh[8:10]==(135,133))
    check('initial-slot-and-tables-match-ROM',not any(hh[10:15]))
    for address in (0xa288f2f0,0xa18e4228,0xa18e4680,0xa18e4c18,0xa18e4c1c,0xa18e4c20,0xa18e4c24,0xa18e4c28):
        before=word('z7_pb_events');old=f.read(address);f.write(address,old^1);worker()
        check('change-recorded-'+hex(address),word('z7_pb_events')==before+1)
        f.write(address,old);worker()
    check('mismatches-retained-in-header',any(struct.unpack('<5I',f.u.mem_read(f.base+s['z7_pb_log']+40,20))))
    before=word('z7_pb_saves');f.clock_offset+=3000;worker();check('ten-second-save-limit',word('z7_pb_saves')==before)
    for i in range(80):f.write(0xa18e4c20,i);worker()
    n=word('z7_pb_events');base=f.base+s['z7_pb_log']+1140
    check('latest-64-ring',sorted(f.read(base+592*i) for i in range(64))==list(range(n-64,n)))
    f.clock_offset+=10000;worker();data=f.sound_files[LOG];out.with_suffix('.dat').write_bytes(data)
    check('serialized-event-count',struct.unpack_from('<2I',data,12)==(n,64))
    from decode_z7_playback_log import decode
    decoded=decode(data)
    check('decoder-retains-sequence-and-ever-mismatch',not decoded['all_observed_slots_and_handlers_match_ROM'] and
        [e['seq'] for e in decoded['entries']]==list(range(n-64,n)))
    f.write(f.base+s['z7_pb_saves'],40);f.write(0xa18e4c20,99);worker();f.clock_offset+=20000;worker()
    check('forty-save-cap',word('z7_pb_saves')==40)
    result=dict(passed=True,count=len(checks),checks=checks,query_parity=parity,module_sha256=m['module_sha256'],
                copy_sha256=info['sha256'],supplied=['catalogue services','query state','clock','file services'],
                RAM_redirects_emulator_only=True,camera_logger_writes_firmware_RAM=False,camera_access=False,scope=__doc__)
    out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(dict(passed=True,count=len(checks))))

if __name__=='__main__':main()
