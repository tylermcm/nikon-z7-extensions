"""Scoped compiled original-Z7 dry trap checks (MIT).

Loads exact linked code with explicit relocations and zero BSS, not a camera
boot. Native AF handler executes; clock, input post, files and gate RAM are
supplied. Both shutter entries fail immediately in every scenario.
"""
import argparse,hashlib,json,struct
from pathlib import Path
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_PC
from audit_z7_trap_log import TrapUnit,LOG,REPORT,SLOT,NATIVE
from audit_z7_pixel_nikon import snapshot
from prepare_flash_review import require_private_output

BASE=0xb5000000
EVENT=0x04260011
FORBIDDEN=(0x101ecfb0,0x1005f756)
LEGACY_BYTES=41432

class DryUnit(TrapUnit):
    def hook(self,u,address,size,context):
        if address==0x100a2d78:
            self.audio_posts.append((u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)))
            self.ret(1);return
        super().hook(u,address,size,context)

def fixture(host,module):
    h=json.loads((host/'module-host.emulator.json').read_text());raw=(host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((module/'module.json').read_text());packet=(module/'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256']
    f=DryUnit(raw,h,packet,{},no_press=True);f.sound_files={};f.audio_posts=[]
    image=bytearray(packet[64:64+m['image_bytes']])
    for o in m['relocations']:struct.pack_into('<I',image,o,BASE+struct.unpack_from('<I',image,o)[0])
    f.u.mem_map(BASE,(m['image_bytes']+m['bss_bytes']+4095)&~4095);f.u.mem_write(BASE,bytes(image))
    f.base=BASE;f.symbols=m['symbols'];f.setup(BASE,f.symbols)
    def fail(u,pc,size,ctx):raise AssertionError('Forbidden shutter entry '+hex(pc))
    for pc in FORBIDDEN:f.u.hook_add(UC_HOOK_CODE,fail,begin=pc,end=pc)
    return f,m

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('host','module','baseline','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);f,m=fixture(a.host,a.module);symbols=m['symbols'];checks=[]
    def check(name,ok=True):
        assert ok,name
        checks.append(name);print(name,flush=True)
    def call(name,*args):return f.call(BASE+symbols[name],*args)
    def word(name):return f.read(BASE+symbols[name])
    def put(name,value):f.write(BASE+symbols[name],value)
    def count():return f.read(BASE+symbols['z7_td_log']+16)
    def gates():
        for addr in (0xa201d510,0xa238bb28,0xa24e33f4,0xa238c22c,0xa238c284,0xa238c238):f.write(addr,0)
        for addr in (0xa18237c6,0xa18b83c0):f.u.mem_write(addr,b'\0')
        f.write(0xa181f91c,0)
        for name in ('z7_pn_mode','z7_pm_running','z7_pm_requested','z7_pn_job_active','z7_pn_full_pending'):put(name,0)
    def report(code,ms,now=None):
        f.clock_offset=ms-sum(f.delays)-f.processing_ms
        b=bytearray(0xbc);b[0]=code;b[1]=3;b[0xb9]=7
        struct.pack_into('<I',b,0xb4,0x12345678);struct.pack_into('<H',b,0xe,0x3456)
        f.u.mem_write(REPORT,bytes(b));call('z7_tl_record',0,EVENT,REPORT)
        if now is not None:f.clock_offset+=now-ms
        call('z7_td_worker')
    gates();f.write(SLOT,NATIVE);call('z7_tl_install')
    restore=snapshot(f)
    check('power-on-Off',not word('z7_td_enabled'))
    report(2,100);check('Off-does-nothing',count()==0)
    f=restore();gates();call('z7_td_set',1)
    for ms in (100,110,120,500):report(2,ms)
    check('repeated-code2-one-marker-even-after-silence',count()==1)
    report(1,510);report(2,659);check('149ms-loss-does-not-rearm',count()==1)
    report(0,700);report(2,850);check('150ms-loss-rearms',count()==2)
    report(1,900);report(1,1000);report(2,1100);check('longer-loss-rearms',count()==3)
    f=restore();gates();call('z7_td_set',1);report(2,100,251);check('151ms-stale-rejected',count()==0)
    report(2,300,450);check('150ms-fresh-boundary',count()==1)
    f=restore();gates();report(2,100);call('z7_td_set',1);call('z7_td_worker');check('pre-arm-report-ignored',count()==0)
    # Each current RAM gate independently blocks a fresh report.
    for addr,size,name in ((0xa201d510,4,'movie'),(0xa18237c6,1,'menu-playback'),
        (0xa18b83c0,1,'capture'),(0xa238bb28,4,'release-slot'),(0xa24e33f4,4,'AF-S')):
        f=restore();gates();call('z7_td_set',1);f.u.mem_write(addr,(1).to_bytes(size,'little'));report(2,100)
        check('gate-'+name,count()==0)
    for name in ('z7_pn_mode','z7_pm_running','z7_pm_requested','z7_pn_job_active','z7_pn_full_pending'):
        f=restore();gates();put(name,1);call('z7_td_set',1);check('arm-refused-'+name,not word('z7_td_enabled'))
        put(name,0);call('z7_td_set',1);put(name,1);report(2,100);check('gate-'+name,count()==0)
    f=restore();gates();call('z7_td_set',1)
    f.write(0xa181f91c,0xa2901000);f.u.mem_write(0xa2901000,struct.pack('<4I',4,1,1,0xa2901100))
    f.write(0xa2901100,0xa1833548);report(2,100);check('gate-owned-menu',count()==0)
    # The original call helper initializes r0..r3 and SP. Supply the fifth
    # argument at that same ABI stack address before it starts the function.
    from audit_splash_image import STACK
    scratch=0xa2908000
    for gate in range(12):
        f.u.mem_write(scratch,bytes(128));f.write(scratch+32+4*gate,1);f.write(STACK,scratch+32)
        check('core-gate-'+str(gate),call('z7_td_rule',scratch,2,100,100)==0)
    # Worker snapshots use the current gate values, not the report's old copy.
    f=restore();gates();call('z7_td_set',1)
    f.write(0xa18b89e0,1);f.write(0xa18b89e8,1);report(2,100)
    check('half-and-AF-ON-recorded-without-trigger-ownership',count()==1)
    marker=struct.unpack('<25I',f.u.mem_read(BASE+symbols['z7_td_log']+32,100))
    check('marker-report-and-every-gate',marker[:6]==(0,100,100,0x07000302,0x12345678,0x3456) and marker[21:24]==(1,0,1))
    f=restore();gates();call('z7_td_set',1)
    b=bytearray(0xbc);b[0]=2;f.u.mem_write(REPORT,bytes(b));f.clock_offset=100
    f.af_active=True;r=call('z7_tl_af',EVENT,REPORT);f.af_active=False;call('z7_td_worker')
    check('real-native-AF-then-record-and-dry-marker',r==0x13579 and count()==1 and len(f.posts)==1 and len(f.af_entries)==1)
    check('AF-callback-no-new-service',not f.forbidden)
    f=restore();gates()
    def press(view,row):
        obj=0xa1833548;f.write(obj,2);f.write(obj+16,BASE+symbols['sm_callbacks']);f.write(obj+40,BASE+symbols['sm_meta'])
        f.u.mem_write(BASE+symbols['z7_menu_settings'],struct.pack('<11I',0,15,0,0,0,0,0,0,0,0,2))
        put('z7_settings_view',view);f.u.mem_write(obj+22,struct.pack('<2H',row,0))
        hooks=[]
        for name in ('sm_render','sm_focus'):
            pc=(BASE+symbols[name])&~1
            hooks.append(f.u.hook_add(UC_HOOK_CODE,lambda u,a,s,c:f.ret(0),begin=pc,end=pc))
        call('sm_activate')
        for hook in hooks:f.u.hook_del(hook)
    # --trap-a14: the row is Custom Setting a14 (trap_focus_menu.h); OK runs tfa_toggle.
    a14=m['configuration'].get('trap_a14')
    def trap_row():
        if a14: call('tfa_toggle')
        else: press(18,1)
    trap_row()
    check('actual-row-arms-without-release',word('z7_td_enabled')==1 and (a14 or word('z7_settings_view')==18))
    press(8,0)
    check('pixel-series-cannot-arm-while-trap-On',not word('z7_pn_mode'))
    trap_row();report(2,100)
    check('actual-row-disarms-without-release',not word('z7_td_enabled') and count()==0)
    for address in (SLOT,0x10061672,0x1006194c,0x1006219c):
        f=restore();gates();put('z7_tl_attempted',0);put('z7_tl_guard',0);f.write(SLOT,NATIVE)
        f.write(address,f.read(address)^2);wanted=f.read(SLOT);call('z7_tl_install');call('z7_td_set',1);report(2,100)
        check('guard-blocks-dry-'+hex(address),not word('z7_tl_guard') and f.read(SLOT)==wanted and count()==0)
    f=restore();gates();call('z7_td_set',1);f.write(SLOT,0x10061675);report(2,100)
    check('rewritten-AF-slot-blocks-dry',count()==0)
    f=restore();gates();call('z7_td_set',1);f.write(BASE+symbols['z7_tl_stream'],1)
    call('z7_td_worker');check('odd-producer-skips',count()==0)
    f=restore();gates();call('z7_td_set',1);f.clock_offset=100
    b=bytearray(0xbc);b[0]=2;f.u.mem_write(REPORT,bytes(b));call('z7_tl_record',0,EVENT,REPORT)
    injected=[]
    def during_copy(u,access,address,size,value,ctx):
        if begin<=address<begin+68 and not injected:injected.append(address);f.write(BASE+symbols['z7_tl_stream'],4)
    begin=BASE+symbols['z7_tl_log']+88;hook=f.u.hook_add(UC_HOOK_MEM_READ,during_copy)
    f.u.ctl_flush_tb()
    call('z7_td_worker');f.u.hook_del(hook)
    if not (injected and count()==0):print(dict(injected=injected,count=count(),stream=struct.unpack('<3I',f.u.mem_read(BASE+symbols['z7_tl_stream'],12))),flush=True)
    check('producer-changes-during-copy-skips-marker',bool(injected) and count()==0)
    f=restore();gates();call('z7_td_set',1);f.clock_offset=100
    for i in range(320):call('z7_tl_record',0,EVENT,REPORT)
    call('z7_td_worker');check('overwritten-stream-requires-new-loss',count()==0 and f.read(BASE+symbols['z7_td_log']+24)==64)
    report(0,110);report(2,260);check('overrun-recovers-after-loss',count()==1)
    # The click uses the existing one-shot sound mailbox, with no retry/wait.
    f=restore();gates();call('z7_td_set',1);put('z7_sound_installed',1);put('z7_sound_clip_bytes',4)
    f.write(0xa18852ac,1);f.u.mem_write(0xa188d190,b'\0');put('z7_sound_playback',0)
    report(2,100);report(2,110)
    check('one-existing-sound-post-per-marker',len(f.audio_posts)==1 and f.audio_posts[0][0]==0x0418001e and count()==1)
    f=restore();gates();f.clock_offset=0xffffffe0;call('z7_td_set',1);report(2,0xfffffff0);report(0,0xfffffff5);report(2,0x8b)
    check('millisecond-wrap-rearms',count()==2)
    f=restore();gates();call('z7_td_set',1)
    for i in range(150):report(0,i*200);report(2,i*200+150)
    check('bounded-first-latest-marker-ring',count()==150 and f.read(BASE+symbols['z7_td_log']+32)==0)
    call('z7_tl_worker');f.clock_offset+=3000;call('z7_tl_worker');data=f.sound_files[LOG]
    from decode_z7_trap_log import decode
    decoded=decode(data);markers=decoded['dry']['markers']
    check('serialized-first16-latest112', [r['seq'] for r in markers]==list(range(16))+list(range(38,150)))
    check('dry-trailer-size-and-gates',len(data)==54264 and decoded['dry']['count']==150 and all('af_on' in r['gates'] for r in markers))
    out.with_suffix('.dat').write_bytes(data)
    for fault in ('open','short','close'):
        f=restore();gates();call('z7_td_set',1);report(2,100);call('z7_tl_worker');f.clock_offset+=3000;f.trap_fault=fault;call('z7_tl_worker')
        check('file-'+fault,word('z7_tl_errors')==1 and count()==1)
        f.trap_fault=None;f.clock_offset+=10000;call('z7_tl_worker');check('retry-'+fault,word('z7_tl_saves')==1)
    # Two exact linked loggers receive identical reports/RAM/clock. Only the
    # relocated wrapper pointer differs in the legacy header.
    logs=[]
    for module in (a.module,a.baseline):
        x,xm=fixture(a.host,module);sx=xm['symbols']
        def xc(n,*args):return x.call(BASE+sx[n],*args)
        x.write(SLOT,NATIVE)
        for i,code in enumerate((0,2,2,1,0,2)):
            x.clock_offset=100*i; b=bytearray(0xbc);b[0]=code;x.u.mem_write(REPORT,bytes(b));xc('z7_tl_record',0,EVENT,REPORT)
        xc('z7_tl_worker');x.clock_offset+=3000;xc('z7_tl_worker')
        data=bytearray(x.sound_files[LOG][:LEGACY_BYTES]);struct.pack_into('<I',data,24,0);logs.append(bytes(data))
    check('legacy-prefix-identical-except-relocated-wrapper',logs[0]==logs[1])
    result=dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],
        forbidden_entries=[hex(x) for x in FORBIDDEN],forbidden_executions=0,scope=__doc__,camera_access=False)
    out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(passed=True,count=len(checks))))

if __name__=='__main__':main()
