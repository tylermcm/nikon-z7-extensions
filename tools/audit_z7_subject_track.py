"""Subject tracking, Custom Setting a16: offline emulator audit (MIT).

Checks the --subject-track module (notes/SUBJECT_TRACKING.md) without a
camera or card, in the Unicorn fixture of audit_z7_wide_af_detect (original-Z7
host loader, compiled module, stock C 3.80 image):

- checks: with the stock image, every stock word a16 relies on matches and,
  once Starlight's list is published, a16 is ready; one changed word in
  Nikon's tracking-state function, enter function, GUI-byte setter or its
  literal leaves a16 not ready, and an unpublished row does too;
- row: Nikon's Custom Settings list holds a14, a15 and a16 above d9 with
  Nikon's 51 rows kept in order around the module rows; a16 is row 15 with
  label slot 58 and a13's group; its events are d9's with OK calling a16's
  toggle; OK flips the value;
- GUI (z7_stk_gui, Nikon's functions answered by recorders): with a16 ON in
  photo AF-C, no page, nothing held, not busy and Nikon's GUI byte 0, it calls
  Nikon's enter once with a zero byte in states 0 and 1, then Nikon's GUI
  setter with 2 only after a success; it never calls enter in states 2-5, with
  a16 OFF, a page open, in movie, in AF-S or MF, with half-press or AF-ON
  held, during a pixel-shift job, while Nikon's GUI byte is set, or when not
  ready; attempts are at least 500 ms apart, and 3 s apart after three
  failures in a row;
- file (a16's worker step, z7_stk_worker): A:\\Z7STK.DAT loads ON/OFF, damaged files mean OFF, a change is saved
  after two quiet worker ticks as one 16-byte record, and nothing else is
  written.
No camera, no card. Whether Nikon's tracker behaves on the camera as its own
OK press makes it behave is for the camera test.
"""
import argparse,hashlib,json,struct,sys,time,traceback
from pathlib import Path
from unicorn import UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_PC,UC_ARM_REG_LR)
sys.path.insert(0,str(Path(__file__).resolve().parent))

STK_PATH='A:'+chr(92)+'Z7STK.DAT'
SLV_PATH='A:'+chr(92)+'Z7SLV.DAT'
CS_OBJECT,CS_META,CS_CONTROLS,CS_MAPS,LABELS=0xa18367fc,0xa18719e8,0x112d6ae8,0x11307af4,0xa2019e78
A14,A15,A16,SLOT58,SLOT59=13,14,15,58,59
A13_ID,B1_ID=0x19c1,0x18b7
STATE,ENTER,GUI_SET,PAGES,MODE,GET,CLOCK=0x103e9fc6,0x10296fc0,0x10366f5a,0x10406238,0x1015ba56,0x104065a4,0x101f50cc
GUI_BYTE,HALF,AF_ON=0xa1828e76,0xa18b89e0,0xa18b89e8
OWN_FILES=tuple('A:'+chr(92)+n for n in ('Z7DSTY.DAT','Z7ISO.DAT','Z7AFO.DAT','Z7SSN.DAT','Z7WAD.DAT','Z7STK.DAT','Z7SLV.DAT',
    'Z7LVB.DAT','Z7TRAP.DAT','Z7TRIG.DAT','Z7RAW.ON','Z7RVB.RUN','Z7VRMOV.DAT','Z7MSS.DAT','Z7MSR.DAT','Z7PBS.DAT','Z7PBK.DAT','Z7N2001.DAT'))
GUARDS=((0x103e9fd0,'state'),(0x10296fd8,'enter'),(0x10366f5c,'gui-setter'),(0x103670b4,'gui-literal'))


def record(s,magic=0x4b53375a,version=1,check=None):
    c=(magic^(version<<8)^((s*0x9e3779b1)&0xffffffff))&0xffffffff if check is None else check
    return struct.pack('<4I',magic,version,s,c)


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True,help='module host build directory (module-host.emulator.*)')
    p.add_argument('--module',type=Path,required=True,help='built --subject-track module directory (Z7APP.BIN, module.json)')
    p.add_argument('--output',type=Path,required=True,help='result JSON (a new file under .private/)')
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    from audit_z7_pixel_nikon import NikonUnit,snapshot
    from audit_z7_lcd_shutter_sound import WAV,wav
    from audit_z7_lcd_grid_persistence import NEW,v3record
    from audit_z7_settings_files import PATHS
    from audit_z7_vr_move import SLOT,BUSY
    from build_z7_module_host import STATE as HOST_STATE
    from audit_z7_lv_boost import LVB_PATH,u32s
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert m['configuration'].get('subject_track'),'not a --subject-track build'
    results=[]
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=hex)),flush=True)

    class StkUnit(NikonUnit):
        """Nikon's tracking state, enter, GUI setter, pages, mode, focus and clock answered by recorders."""
        def __init__(self,*x,**k):
            super().__init__(*x,**k);self.stk=None
        def hook(self,u,address,size,context):
            s=self.stk
            if s is not None:
                r0=u.reg_read(UC_ARM_REG_R0)
                if address==STATE:s['calls'].append(('state',));self.ret(s['state']);return
                if address==ENTER:
                    s['calls'].append(('enter',bytes(u.mem_read(r0,1))[0]));self.ret(s['enter']);return
                if address==GUI_SET:s['calls'].append(('gui',r0));self.ret(0);return
                if address==PAGES:self.ret(s['pages']);return
                if address==MODE:self.ret(s['movie'] if r0==0x138d else 0);return
                if address==GET and r0==0x567:self.ret(s['focus']);return
                if address==CLOCK:u.mem_write(r0,struct.pack('<2I',0,s['ms']));self.ret(0);return
            super().hook(u,address,size,context)

    StkUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    def boot_unit(patch=None):
        f=StkUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
        f.extra_prefixes=tuple(f.extra_prefixes)+OWN_FILES   # the module's own settings files (never Z7APP.BIN)
        f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
        f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
        f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
        if patch is not None:f.u.mem_write(patch,struct.pack('<I',struct.unpack('<I',bytes(f.u.mem_read(patch,4)))[0]^0x00010000))
        native=tuple(u32s(f,CS_OBJECT,11))
        rc=f.call(h['symbols']['z7_module_load_once'],HOST_STATE);assert rc==8,('load',rc,f.words()[:16])
        f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
        f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
        f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
        return f,native
    f,native_cs=boot_unit()
    faults=[]
    def unmapped(u,access,address,size,value,context):
        faults.append(dict(address=hex(address),pc=hex(u.reg_read(UC_ARM_REG_PC)),lr=hex(u.reg_read(UC_ARM_REG_LR))));return False
    f.u.hook_add(UC_HOOK_MEM_UNMAPPED,unmapped)
    B=f.base
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,B),flush=True)
    def S(n):return B+symbols[n]
    def word(n,g=None):return (g or f).read(S(n))
    def put(n,v,g=None):(g or f).write(S(n),v)
    def tick(n=1,g=None):
        # a16's own worker step (the combined build's other workers read camera RAM this fixture lacks)
        for _ in range(n):(g or f).call(S('z7_stk_worker'))
    restore=snapshot(f)

    # 1. Stock checks and readiness.
    def checks_group():
        restore()
        check('stock-words-match-and-row-published-ready',word('z7_stk_status')==0 and word('z7_stk_menu')==0 and word('z7_stk_ready')==1,
              dict(status=word('z7_stk_status'),menu=word('z7_stk_menu')))
        check('default-off',word('z7_stk_on')==0)
        for addr,name in GUARDS:
            g,_=boot_unit(patch=addr)
            check('changed-%s-word-not-ready'%name,word('z7_stk_ready',g)==0 and word('z7_stk_status',g)!=0,
                  dict(status=word('z7_stk_status',g)))
        restore();put('z7_stk_menu',0x300);f.call(S('z7_stk_publish'))
        check('unpublished-row-not-ready',word('z7_stk_ready')==0 and word('z7_stk_status')==0x300)

    # 2. The row.
    def menu_group():
        restore()
        check('native-list-was-stock-before-load',native_cs[10]==CS_META and native_cs[4]==0x1066cb0c)
        meta_p=f.read(CS_OBJECT+40);meta=u32s(f,meta_p,7)
        rows=meta[5]&0xffff
        ctl=[u32s(f,meta[3]+28*i,7) for i in range(rows)];nat=[u32s(f,CS_CONTROLS+28*i,7) for i in range(51)]
        maps=u32s(f,meta[4],rows)
        module_rows=[i for i in range(rows) if maps[i]>=B]
        kept=[i for i in range(rows) if i not in module_rows]
        check('list-published-by-the-module',meta_p==S('slv_meta'))
        check('nikon-51-rows-kept-in-order',len(kept)==51 and [ctl[i] for i in kept]==nat,dict(rows=rows,module=module_rows))
        check('a14-a15-a16-rows-13-14-15',[13,14,15]==[i for i in module_rows if i<20] and maps[A14]==S('tfa_events') and
              maps[A15]==S('wad_events') and maps[A16]==S('stk_events'))
        check('row-15-record-label-slot-58-a13-group',ctl[A16]==[SLOT58,0xffff,0xffff,nat[12][3],0x1a01,0,A13_ID],dict(row=ctl[A16]))
        check('a-group-ids-a13-a14-a15-a16-b1',[c[6] for c in ctl[12:17]]==[A13_ID,A13_ID,A13_ID,A13_ID,B1_ID])
        d9=next(i for i in range(rows) if maps[i]==S('slv_events'))
        check('d9-moves-down-one-to-row-31',d9==31,dict(d9=d9))
        ev=[u32s(f,maps[A16]+16*i,4) for i in range(40)];d9e=[u32s(f,maps[d9]+16*i,4) for i in range(40)]
        end=next((i for i,e in enumerate(ev) if e[0]==0x2f2),None)
        acts=[e for e in ev[:end or 0] if e[0] in (0x239,0x252,0x25f)]
        same=end is not None and all(e==q for e,q in zip(ev[:end+1],d9e) if e[0] not in (0x239,0x252,0x25f))
        check('row-15-events-d9-copy-3-activations-call-toggle',len(acts)==3 and all(e[1]==S('stk_toggle')|1 and e[3]==0x3a0 for e in acts) and same)
        check('label-slots-58-and-59-untouched-until-the-list-paints',not f.read(LABELS+SLOT58*12) and not f.read(LABELS+SLOT59*12))
        act=acts[0][1] if acts else S('stk_toggle')|1
        f.call(act);on1=word('z7_stk_on');f.call(act);on2=word('z7_stk_on')
        check('ok-toggles-on-then-off',(on1,on2)==(1,0) and word('z7_stk_toggles')==2)

    # 3. The GUI step.
    def gui(on=1,state=0,enter=1,pages=0,movie=0,focus=2,half=0,afon=0,gui_byte=0,busy=0,ms=10000,fresh=True,ready=None):
        if fresh:restore()
        put('z7_stk_on',on)
        if ready is not None:put('z7_stk_ready',ready)
        put('z7_pm_running',busy)
        f.u.mem_write(GUI_BYTE,bytes([gui_byte]))
        f.u.mem_write(HALF,struct.pack('<I',half));f.u.mem_write(AF_ON,struct.pack('<I',afon))
        f.stk=dict(calls=[],state=state,enter=enter,pages=pages,movie=movie,focus=focus,ms=ms)
        f.call(S('z7_stk_gui'))
        calls=f.stk['calls'];f.stk=None
        return [c for c in calls if c[0]!='state'],word('z7_stk_why')
    def gui_group():
        for st in (0,1):
            calls,why=gui(state=st)
            check('state-%d-enter-once-zero-byte-then-gui-2'%st,calls==[('enter',0),('gui',2)] and why==0 and word('z7_stk_raised')==1,dict(calls=calls,why=why))
        for st in (2,3,4,5):
            calls,why=gui(state=st)
            check('state-%d-no-enter'%st,calls==[] and why==9,dict(calls=calls,why=why))
        for name,kw,want in (('off',dict(on=0),1),('not-ready',dict(ready=0),2),('page-open',dict(pages=1),3),('movie',dict(movie=1),4),
                             ('af-s',dict(focus=1),5),('manual-focus',dict(focus=0),5),('half-press-held',dict(half=1),6),
                             ('af-on-held',dict(afon=1),6),('pixel-shift-busy',dict(busy=1),7),('nikon-gui-byte-set',dict(gui_byte=2),8)):
            calls,why=gui(**kw)
            check('%s-no-enter'%name,calls==[] and why==want,dict(calls=calls,why=why))
        calls,why=gui(enter=0)
        check('failed-enter-no-gui-byte',calls==[('enter',0)] and why==11 and word('z7_stk_failed')==1 and word('z7_stk_raised')==0,dict(calls=calls,why=why))
        # Rate limits.
        gui(ms=10000);c2,w2=gui(ms=10499,fresh=False);c3,w3=gui(ms=10500,fresh=False)
        check('attempts-at-least-500-ms-apart',c2==[] and w2==10 and c3==[('enter',0),('gui',2)],dict(c2=c2,c3=c3))
        restore();seq=[]
        for i,ms in enumerate((1000,1500,2000)):seq.append(gui(enter=0,ms=ms,fresh=False)[0])
        c4,w4=gui(enter=0,ms=2500,fresh=False);c5,_=gui(enter=1,ms=4999,fresh=False);c6,_=gui(enter=1,ms=5000,fresh=False)
        check('three-failures-then-3-s-backoff',all(s==[('enter',0)] for s in seq) and c4==[] and w4==10 and c5==[] and
              c6==[('enter',0),('gui',2)],dict(seq=seq,c4=c4,c5=c5,c6=c6))
        c7,_=gui(enter=1,ms=5500,fresh=False)
        check('success-resets-backoff',c7==[('enter',0),('gui',2)],dict(c7=c7))
        c8,_=gui(ms=0xfffffff0);c9,w9=gui(ms=0x100,fresh=False);c10,_=gui(ms=0x204,fresh=False)
        check('clock-wraps',c8==[('enter',0),('gui',2)] and c9==[] and w9==10 and c10==[('enter',0),('gui',2)],dict(c8=c8,c9=c9,c10=c10))

    # 4. The saved value.
    def file_group():
        def boot(data):
            restore()
            f.sound_files.pop(STK_PATH,None)
            if data is not None:f.sound_files[STK_PATH]=data
            put('z7_stk_loaded',0);put('z7_stk_on',0)
            tick()
        boot(record(1));check('file-on-loads-on',word('z7_stk_on')==1 and word('z7_stk_loaded')==1)
        tick(6);check('file-on-not-rewritten',word('z7_stk_saves')==0 and f.sound_files[STK_PATH]==record(1))
        boot(record(0));check('file-off-loads-off',word('z7_stk_on')==0 and word('z7_stk_loaded')==1)
        boot(None);tick(6)
        check('no-file-off-and-nothing-written',word('z7_stk_on')==0 and word('z7_stk_loaded')==2 and STK_PATH not in f.sound_files)
        for name,data in (('bad-check',record(1,check=0)),('bad-magic',record(1,magic=0x4457375a)),('version-2',record(1,version=2)),
                          ('value-2',record(2)),('short',record(1)[:12]),('long',record(1)+bytes(4))):
            boot(data)
            check('damaged-file-%s-stays-off'%name,word('z7_stk_on')==0 and word('z7_stk_loaded')==2)
        boot(None);put('z7_stk_on',1);tick(3)
        check('toggle-not-saved-before-two-quiet-ticks',STK_PATH not in f.sound_files and word('z7_stk_saves')==0)
        tick();check('toggle-saved-on-fourth-tick-16-byte-record',f.sound_files.get(STK_PATH)==record(1) and word('z7_stk_saves')==1)
        put('z7_stk_on',0);tick(1);put('z7_stk_on',1);tick(6)
        check('back-to-saved-value-no-write',word('z7_stk_saves')==1 and f.sound_files[STK_PATH]==record(1))
        check('no-save-errors',word('z7_stk_errors')==0)
        check('starlight-file-not-written-by-a16',SLV_PATH not in f.sound_files)

    for name,fn in (('checks',checks_group),('menu',menu_group),('gui',gui_group),('file',file_group)):
        try:fn()
        except Exception as e:
            traceback.print_exc();check('%s-group-completed'%name,False,dict(error=repr(e),fault=faults[-1:]))
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,module=str(a.module),
                module_sha256=m['module_sha256'],host_main_sha256=h['main_payload_sha256'],seconds=round(time.time()-t0),
                camera_access=False,card_written=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2,default=lambda x:hex(x) if isinstance(x,int) else str(x))+'\n',encoding='utf-8')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
