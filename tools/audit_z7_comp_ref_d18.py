"""Composition reference with Custom Setting d18: offline emulator audit (MIT).

Checks the --comp-ref-d18 module (notes/COMPOSITION_REFERENCE_D18.md) without
a camera or card, in the installed host loader (Unicorn, stock C 3.80), with
the display fixture of audit_z7_comp_ref (registry, outputs, menu/playback
apps, Nikon's lock/target/producer/finish answered by recorders) and the boot
of audit_z7_subject_track (the native-placement line):

- hooks: the final display registration is wrapped, so the host's after-paint
  hook is the reference's chained hook;
- row: d18 sits right after d17 in Starlight's copy of Nikon's list, with
  View all in continuous mode's record and group d's id, label slot 212, and
  d9's events with OK calling d18's step; OK steps OFF, 25%, 50%, 75%, OFF;
- OFF: with d18 OFF the worker opens no file and allocates nothing, and the
  paint hook draws nothing;
- levels: at 25%, 50% and 75% the stipple of a synthetic reference equals
  the formula of tools/z7_composition_reference.py exactly (50% equals the
  first build's fixed stipple), RGB is untouched, a level change only
  re-runs the stipple from the kept alpha (no second file read), and OFF
  stops drawing without re-stippling;
- draw: at a level, in photo live view on the rear screen, the hook hands
  Nikon's producer the reference pixels (lock, target, producer, finish,
  unlock); in the menu, in movie mode or with d18 OFF it draws nothing;
- unpublished row: with the d18 row not published, nothing is read or drawn
  whatever the level;
- file: A:\\Z7CRM.DAT loads each level, damaged files mean OFF, a change is
  saved after two quiet worker ticks as one 16-byte record.
No camera, no card.
"""
import argparse,hashlib,json,struct,sys,time,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))

RFG='A:'+chr(92)+'Z7REF1.RFG'
CRM_PATH='A:'+chr(92)+'Z7CRM.DAT'
CS_OBJECT=0xa18367fc
FDM_TEMPLATE,FDM_GROUP_ID=30,0x19cd
CRM_SLOT=212
NRS_FONT_TABLE=0xa1f13400   # nikon_row_style.h
BAYER=(0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5)
LEVEL_ALPHA=(0,64,128,192)
OWN_FILES=tuple('A:'+chr(92)+n for n in ('Z7DSTY.DAT','Z7ISO.DAT','Z7AFO.DAT','Z7SSN.DAT','Z7WAD.DAT','Z7STK.DAT','Z7SLV.DAT',
    'Z7LVB.DAT','Z7TRAP.DAT','Z7TRIG.DAT','Z7RAW.ON','Z7RVB.RUN','Z7VRMOV.DAT','Z7MSS.DAT','Z7MSR.DAT','Z7PBS.DAT','Z7PBK.DAT',
    'Z7N2001.DAT','Z7CRM.DAT','Z7REF1.RFG'))


def record(s,magic=0x4d43375a,version=1,check=None):
    c=(magic^(version<<8)^((s*0x9e3779b1)&0xffffffff))&0xffffffff if check is None else check
    return struct.pack('<4I',magic,version,s,c)


def stippled(raw,level):
    data=bytearray(raw[128:])
    for y in range(240):
        for x in range(368):
            i=4*(y*368+x);t=BAYER[(y&3)*4+(x&3)]
            data[i+3]=255 if raw[128+i+3]*level*32>(2*t+1)*65025 else 0
    return bytes(data)


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True)
    p.add_argument('--module',type=Path,required=True,help='built --comp-ref-d18 module directory')
    p.add_argument('--output',type=Path,required=True,help='result JSON (a new file under .private/)')
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    from audit_z7_pixel_nikon import snapshot
    from audit_z7_comp_ref import RefUnit,synthetic_rfg,REGISTRY,REG_TABLE,OUTPUTS,MENU_APP,PLAY_APP
    from audit_z7_lcd_shutter_sound import WAV,wav
    from audit_z7_lcd_grid_persistence import NEW,v3record
    from audit_z7_settings_files import PATHS
    from audit_z7_vr_move import SLOT,BUSY
    from build_z7_module_host import STATE as HOST_STATE
    from audit_z7_lv_boost import u32s
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert m['configuration'].get('comp_ref') and m['configuration'].get('comp_ref_row'),'not a --comp-ref-d18 build'
    results=[]
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=hex)),flush=True)
    rfg=synthetic_rfg()
    RefUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)]),RFG:rfg}
    f=RefUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.extra_prefixes=tuple(f.extra_prefixes)+OWN_FILES
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
    f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    rc=f.call(h['symbols']['z7_module_load_once'],HOST_STATE);assert rc==8,('load',rc)
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
    try:f.u.mem_read(REG_TABLE,4)
    except Exception:f.u.mem_map(REG_TABLE,0x10000)
    table=bytearray(33*20)
    for i in range(33):struct.pack_into('<IBBHHHII',table,i*20,0,255,0,0,0,0,0,0)
    struct.pack_into('<IBBHHHII',table,40,0xb045f200,2,0,720,480,0,0,0)
    f.u.mem_write(REG_TABLE,bytes(table));f.u.mem_write(REGISTRY,struct.pack('<BBBBI',2,0,0,0,REG_TABLE))
    for app,vals in ((MENU_APP,(0x1048b143,0x1048b18b)),(PLAY_APP,(0x1050072f,0x10500747))):
        f.u.mem_write(app+0x38,struct.pack('<2I',*vals));f.u.mem_write(app+0x74,bytes([4]))
    f.u.mem_write(OUTPUTS,struct.pack('<I',1));f.u.mem_write(0xa18237c6,bytes(1));f.u.mem_write(0xa201d4d0+0x40,bytes(1))
    B=f.base
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,B),flush=True)
    def S(n):return B+symbols[n]
    def word(n):return f.read(S(n))
    def put(n,v):f.write(S(n),v)
    restore=snapshot(f)
    def worker():f.call(S('z7_cr_worker'))
    def crm_tick(n=1):
        for _ in range(n):f.call(S('z7_crm_worker'))
    def paint():
        f.cr_calls=[];f.cr_images=[];f.call(S('z7_cr_after_paint_chained'));return list(f.cr_calls)
    def opens():return [e for e in f.sound_events if e[0]=='open' and e[1]==RFG]
    def pixels():return bytes(f.u.mem_read(word('z7_cr_pixels_addr'),368*240*4))

    def hooks_group():
        restore()
        state=u32s(f,HOST_STATE,64)
        check('host-holds-wrapped-after-paint',(S('z7_cr_after_paint_chained')|1) in state)
        check('row-published-d18-active',word('z7_crm_menu')==0)
    def row_group():
        restore()
        meta=u32s(f,f.read(CS_OBJECT+40),7);rows=meta[5]&0xffff
        ctl=[u32s(f,meta[3]+28*i,7) for i in range(rows)];maps=u32s(f,meta[4],rows)
        d18=[i for i in range(rows) if maps[i]==S('crm_events')]
        ndm=[i for i in range(rows) if S('ndm_events')<=maps[i]<S('ndm_events')+4*40*16]
        check('d18-row-right-after-d17',len(d18)==1 and len(ndm)==4 and d18[0]==ndm[-1]+1,dict(d18=d18,ndm=ndm))
        nat=u32s(f,0x112d6ae8+28*FDM_TEMPLATE,7)
        r=ctl[d18[0]] if d18 else None
        check('d18-record-view-all-copy-slot-212-group-d',r==[CRM_SLOT,0xffff,0xffff,nat[3],0x1a01,0,FDM_GROUP_ID],dict(row=r))
        ev=[u32s(f,S('crm_events')+16*i,4) for i in range(40)]
        end=next((i for i,e in enumerate(ev) if e[0]==0x2f2),None)
        acts=[e for e in ev[:end or 0] if e[0] in (0x239,0x252,0x25f)]
        check('d18-events-3-activations-call-step',len(acts)==3 and all(e[1]==S('crm_step')|1 for e in acts))
        seq=[]
        f.write(CS_OBJECT+36,0)   # no list open in the fixture: the step skips its repaint (QEMU covers it)
        for page in (NRS_FONT_TABLE&~0xffff,):   # Nikon's font table page (RAM the fixture lacks): empty means stock font
            try:f.u.mem_read(page,4)
            except Exception:f.u.mem_map(page,0x10000)
        for _ in range(4):
            try:f.call(S('crm_step'))
            except Exception:
                from unicorn.arm_const import UC_ARM_REG_PC,UC_ARM_REG_LR
                print('STEP FAULT pc=%08x lr=%08x base=%08x'%(f.u.reg_read(UC_ARM_REG_PC),f.u.reg_read(UC_ARM_REG_LR),B),flush=True);raise
            seq.append(word('z7_cr_level'))
        check('ok-steps-25-50-75-off',seq==[1,2,3,0] and word('z7_crm_steps')==4,seq)
    def off_group():
        restore();put('z7_cr_level',0)
        worker();worker()
        check('off-opens-no-file-allocates-nothing',not opens() and word('z7_cr_loads')==0 and word('z7_cr_pixels_addr')==0)
        calls=paint()
        check('off-draws-nothing',calls==[] and word('z7_cr_gate')==128,dict(calls=calls,gate=word('z7_cr_gate')))
    def levels_group():
        restore();put('z7_cr_level',1);worker()
        check('first-level-reads-file-once',len(opens())==1 and word('z7_cr_status')==1 and word('z7_cr_applied')==1)
        for lv in (1,3,2):
            put('z7_cr_level',lv);worker()
            px=pixels();want=stippled(rfg,LEVEL_ALPHA[lv])
            rgb_ok=all(px[i:i+3]==rfg[128+i:128+i+3] for i in range(0,len(px),4*97))
            check('level-%d-stipple-exact-rgb-unchanged'%lv,px==want and rgb_ok and word('z7_cr_applied')==lv)
        check('level-changes-only-restipple-no-second-read',len(opens())==1 and word('z7_cr_restipples')==2,
              dict(opens=len(opens()),restipples=word('z7_cr_restipples')))
        put('z7_cr_level',0);worker()
        check('off-keeps-pixels-no-restipple',word('z7_cr_restipples')==2 and word('z7_cr_applied')==2 and paint()==[])
        put('z7_cr_level',2);calls=paint()
        locked=calls[calls.index('lock'):] if 'lock' in calls else calls
        check('level-draws-lock-target-producer-finish-unlock',locked==['lock','target','producer','finish','unlock'] and
              len(f.cr_images)==1 and struct.unpack_from('<I',f.cr_images[0],8)[0]==word('z7_cr_pixels_addr'),calls)
        f.u.mem_write(0xa18237c6,bytes([1]));c1=paint();f.u.mem_write(0xa18237c6,bytes(1))
        f.u.mem_write(0xa201d4d0+0x40,bytes([1]));c2=paint();f.u.mem_write(0xa201d4d0+0x40,bytes(1))
        check('menu-and-movie-draw-nothing',c1==[] and c2==[],dict(menu=c1,movie=c2))
    def unpublished_group():
        restore();put('z7_crm_menu',0x300);put('z7_cr_level',2);worker()
        check('unpublished-row-reads-nothing',not opens() and word('z7_cr_loads')==0)
        check('unpublished-row-draws-nothing',paint()==[] and word('z7_cr_gate')==128)
    def file_group():
        def boot(data):
            restore()
            f.sound_files.pop(CRM_PATH,None)
            if data is not None:f.sound_files[CRM_PATH]=data
            put('z7_crm_loaded',0);put('z7_cr_level',0);crm_tick()
        for lv in (1,2,3,0):
            boot(record(lv));check('file-level-%d-loads'%lv,word('z7_cr_level')==lv and word('z7_crm_loaded')==1)
        boot(None);crm_tick(6)
        check('no-file-off-and-nothing-written',word('z7_cr_level')==0 and word('z7_crm_loaded')==2 and CRM_PATH not in f.sound_files)
        for name,data in (('bad-check',record(1,check=0)),('bad-magic',record(1,magic=0x4b53375a)),('version-2',record(1,version=2)),
                          ('value-4',record(4)),('short',record(1)[:12]),('long',record(1)+bytes(4))):
            boot(data);check('damaged-file-%s-stays-off'%name,word('z7_cr_level')==0 and word('z7_crm_loaded')==2)
        boot(None);put('z7_cr_level',3);crm_tick(3)
        check('change-not-saved-before-two-quiet-ticks',CRM_PATH not in f.sound_files)
        crm_tick();check('change-saved-16-byte-record',f.sound_files.get(CRM_PATH)==record(3) and word('z7_crm_saves')==1)
        check('no-save-errors',word('z7_crm_errors')==0)

    for name,fn in (('hooks',hooks_group),('row',row_group),('off',off_group),('levels',levels_group),
                    ('unpublished',unpublished_group),('file',file_group)):
        try:fn()
        except Exception as e:
            traceback.print_exc();check('%s-group-completed'%name,False,dict(error=repr(e)))
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,module_sha256=m['module_sha256'],
                host_main_sha256=h['main_payload_sha256'],seconds=round(time.time()-t0),camera_access=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
