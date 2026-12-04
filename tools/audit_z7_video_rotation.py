"""Scoped API44 NEFX movie rotation audit (MIT).

Exact compiled module and native track constructor execute. Kernel/cache,
open/split results, contexts, pose and filesystem are supplied. No camera.
"""
import argparse,hashlib,json,pickle,struct
from pathlib import Path
from unicorn.arm_const import UC_ARM_REG_R0
from audit_z7_pixel_nikon import NikonUnit,snapshot
from audit_z7_movie_shadows import MovieFixture,CONTROL,SLOT,IDENTITY
from audit_z7_movie_lifecycle import MATRICES
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from movie_track_fixture import initialize_track_context,track_image
from audit_splash_image import MEM
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output

LOG='A:\\Z7VROT.DAT'
MOVIE_SERVICES={0x101e9f38,0x1027db80,0x1027dcae,0x1027e50a,0x1027de96,0x101b331a}
class VideoFixture(NikonUnit):
    def __init__(self,*a,**kw):
        self.cache_cleans=[];self.busy_after_clean=False;self.record_code_cache=True
        self.file=1;self.pose=1;self.reply=0;self.context=MEM+0x50000;self.track_result=0
        self.opens=self.splits=self.tracks=self.pose_reads=0
        self.close_running=False;self.file_services=[];self.execute_native_track=True
        self.capture_stream=False;self.stream=[];self.fail_write_at=None;self.flush_result=1
        super().__init__(*a,**kw)
        self.u.mem_map(0xa1f50000,0x10000)
        self.write(0xa1815030,CONTROL);self.write(SLOT,0x1027e797);self.write(0xa181503c,0)
        self.extra_prefixes+=(LOG,)
    def hook(self,u,address,size,context):
        if address in MOVIE_SERVICES or (address==0x102a9c2c and not self.execute_native_track):
            return MovieFixture.hook(self,u,address,size,context)
        super().hook(u,address,size,context)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('host','module','output'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();s=m['symbols']
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and m['api_minimum_bytes']==44
    VideoFixture.sound_files={}
    f=VideoFixture(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True)
    f.file_paths=PATHS+NEW
    cache=a.module/'video-fixture-cache.pickle';key=(m['module_sha256'],h['main_payload_sha256'])
    if cache.exists():
        saved=pickle.loads(cache.read_bytes());assert saved['key']==key
        for lo,data in saved['memory']:
            try:f.u.mem_read(lo,len(data))
            except Exception:f.u.mem_map(lo,len(data))
            f.u.mem_write(lo,data)
        vars(f).update(saved['attrs']);print('Reused exact-hash initialized fixture',flush=True)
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
    restore=snapshot(f);checks=[]
    def check(n,ok):
        assert ok,n
        checks.append(n);print(n,flush=True)
    def word(n):return f.read(f.base+s[n])
    def put(n,v):f.write(f.base+s[n],v)
    def op(n,arg=0):return f.call(f.base+s['z7_movie_rotation_operation'],n,arg)
    def worker():return f.call(f.base+s['z7_vrot_worker'])
    def last():
        n=word('z7_vrot_events');data=bytes(f.u.mem_read(f.base+s['z7_vrot_log']+48+68*((n-1)%128),68))
        return struct.unpack_from('<8I',data),data[32:]
    def uninstalled():
        f.write(SLOT,0x1027e797)
        for n in ('z7_movie_installed','z7_vrot_attempted','z7_vrot_installed'):put(n,0)
        for address in (0xa181503c,CONTROL,CONTROL+0x50,CONTROL+0x64):f.write(address,0)
    check('installed-API44-host-is-control-hash',h['main_payload_sha256']=='24b2074559ca6089432011d98a72193f81e112c2621aee2aa0ed1359febfa7ce')
    check('native-init-installs-without-API72',word('z7_movie_installed')==1 and word('z7_vrot_installed')==1 and not word('z7_vrot_reason'))
    check('callback-is-owned-task',f.read(SLOT)==op(4)|1)
    check('all-three-code-buffers-cleaned',all(any(p==f.base+s[name] for p,n in f.cache_cleans) for name in ('movie_task_copy','movie_close_copy','movie_header_copy')))
    check('no-highlights-or-API72-symbols',not any(n.startswith(('highlight_','native_warning_')) for n in s))
    for address,value,reason in [(SLOT,0x1027e799,1),(0xa1815030,CONTROL+4,2),(0xa181503c,3,4),
                                 (CONTROL,1,8),(CONTROL+0x50,1,16),(CONTROL+0x64,1,32)]:
        f=restore();uninstalled();old=f.read(address);f.write(address,value);slot=f.read(SLOT)
        check('refuse-'+hex(address),op(7)==0 and f.read(SLOT)==slot and word('z7_vrot_reason')&reason)
        f.write(address,old);check('no-retry-'+hex(address),op(7)==0 and not word('z7_movie_installed'))
    for address in (0x1027e796,0x1027dcfe,0x102aa66c,0x102a9c2c):
        f=restore();uninstalled();old=f.read(address);f.write(address,old^1)
        check('native-hash-refusal-'+hex(address),op(7)==0 and word('z7_vrot_reason')&64 and f.read(SLOT)==0x1027e797)
    f=restore();uninstalled();f.busy_after_clean=True
    check('idle-changes-during-clean-refuse',op(7)==0 and f.read(SLOT)==0x1027e797 and word('z7_vrot_reason')&128)
    f=restore()
    for kind in (0,1):
        for width,height in ((1920,1080),(3840,2160)):
            f.context=MEM+0x50000;initialize_track_context(f.u,f.context,kind,width,height)
            check(f'native-constructor-{kind}-{width}',f.call(0x102a9c2c,f.context)==0)
            reference=track_image(f.u,f.context)
            check(f'native-tags-{kind}-{width}',reference[0xd5:0xd9]==b'trak' and reference[0xdd:0xe1]==b'tkhd')
            for pose in range(4):
                initialize_track_context(f.u,f.context,kind,width,height);f.pose=pose;f.reply=0;f.file=1
                check(f'open-native-result-{kind}-{width}-{pose}',op(1)==1)
                f.pose=(pose+1)%4
                check(f'track-native-result-{kind}-{width}-{pose}',op(3,f.context)==0)
                actual=track_image(f.u,f.context)
                check(f'exact-36-matrix-{kind}-{width}-{pose}',actual[0x109:0x12d]==MATRICES[pose])
                check(f'only-matrix-differs-{kind}-{width}-{pose}',actual[:0x109]==reference[:0x109] and actual[0x12d:]==reference[0x12d:])
                event,matrix=last();check(f'per-file-log-{kind}-{width}-{pose}',event[2:6]==(3,1,f.context,pose) and not event[7] and matrix==MATRICES[pose])
    f=restore();f.context=MEM+0x50000;initialize_track_context(f.u,f.context);f.pose=1
    before=f.opens;f.call(f.read(SLOT),1)
    check('published-native-open-path',f.opens==before+1)
    f.pose=3;op(3,f.context);check('open-retains-pose-after-turn',last()[1]==MATRICES[1])
    old_context=f.context;f.context=MEM+0x60000;initialize_track_context(f.u,f.context);f.pose=2
    f.write(0xa181503c,1);before=f.splits;f.call(f.read(SLOT),16)
    check('published-native-split-path',f.splits==before+1)
    f.pose=3;op(3,f.context);check('split-retains-new-file-pose',last()[1]==MATRICES[2] and last()[0][5]==2)
    initialize_track_context(f.u,old_context);op(3,old_context)
    check('split-old-context-has-no-override',last()[1]==IDENTITY and last()[0][7]==256)
    for unknown in (4,9,0xffffffff):
        f=restore();f.pose=unknown;f.context=MEM+0x50000;initialize_track_context(f.u,f.context);op(1)
        check('unknown-pose-logged-'+str(unknown),last()[0][5]==0xffffffff and last()[0][7]==4096)
        op(3,f.context);check('unknown-pose-native-matrix-'+str(unknown),last()[1]==IDENTITY and last()[0][7]==256)
    f=restore();f.context=MEM+0x50000;initialize_track_context(f.u,f.context);op(1);f.reply=0x22;op(1)
    check('failed-open-logged',last()[0][6:8]==(0x22,2048))
    op(3,f.context);check('failed-open-clears-old-pose',last()[1]==IDENTITY and last()[0][7]==256)
    f=restore();f.context=MEM+0x50000;initialize_track_context(f.u,f.context);op(1)
    f.write(CONTROL+0x3f0+2*0x88+0x2c,f.context);op(3,f.context)
    check('ambiguous-current-context-stays-native',last()[0][7]==512 and last()[1]==IDENTITY)
    f=restore();f.execute_native_track=False;f.track_result=0x55;f.context=MEM+0x50000
    f.u.mem_write(f.context+0x109,b'X'*36)
    check('native-track-failure-preserved',op(3,f.context)==0x55 and bytes(f.u.mem_read(f.context+0x109,36))==b'X'*36 and last()[0][7]==8192)
    f=restore();f.file=0;op(1);check('bad-file-logged',last()[0][7]==1024)
    # Idle-only file serialization, including install refusal without events.
    f=restore();f.clock_offset=5000;worker();data=f.sound_files[LOG]
    head=struct.unpack_from('<12I',data)
    check('install-only-log-serialized',len(data)==8752 and head[:3]==(0x5256375a,1,68) and head[5:9]==(1,1,0,0x1027e797))
    for address in (0xa181503c,CONTROL,CONTROL+0x50,CONTROL+0x64):
        f=restore();f.clock_offset=5000;f.write(address,1);worker()
        check('no-log-while-recording-or-pending-'+hex(address),LOG not in f.sound_files)
    f=restore();f.context=MEM+0x50000;initialize_track_context(f.u,f.context);op(1);op(3,f.context)
    worker();check('log-waits-for-quiet',LOG not in f.sound_files)
    f.clock_offset=3000;worker();data=f.sound_files[LOG];head=struct.unpack_from('<12I',data)
    check('per-file-log-serialization',head[3:5]==(2,2) and data[48+68+32:48+136]==MATRICES[1])
    out.with_suffix('.dat').write_bytes(data)
    f=restore();uninstalled();f.write(SLOT,0x1027e799);op(7);f.clock_offset=5000;worker()
    check('refusal-reason-written',struct.unpack_from('<I',f.sound_files[LOG],28)[0]&1)
    result=dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],host_main_sha256=h['main_payload_sha256'],
        api_bytes=44,native_track_cases=16,native_track_constructor=True,native_task_open_split_paths=True,
        supplied=['idle startup state','open/split results','context and format inputs','pose','clock','kernel/cache','files'],
        camera_access=False,physical_quiescence_proven=False,scope=__doc__)
    out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(dict(passed=True,count=len(checks))))

if __name__=='__main__':main()
