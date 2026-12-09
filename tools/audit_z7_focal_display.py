"""Focal length display, Custom Setting d13: offline emulator audit (MIT).

Loads the --focal-display module in the same fixture as audit_z7_starlight
(NikonUnit: original-Z7 host loader, compiled module, focal overlay fixture)
and checks:
- the d13 row in Nikon's Custom Settings list (page 0x127): 54 rows, Nikon's
  51 in order around a14 (13), d9 (29) and d13 (33); the row's record, label
  slots and event list; OK steps OFF -> Always display -> Detailed view only;
- the rear-LCD readout through the module's display hooks: which of Nikon's
  photo DISP pages show it for each d13 value, the h Display settings preset
  path, and every hidden case: no lens, lens types other than 1/3, missing or
  out-of-range values, a page change in flight, menus, EVF, rotation, movie
  mode, a busy shooting state, a foreign GUI key hook, an unpublished row
  (the pixel-shift key pass-through is accepted); the native painter never
  calls a property service;
- the saved value A:\\Z7FLD.DAT: load (good, missing, damaged), save after two
  quiet worker ticks, no write when the value returns to the saved one.
Lens properties (0x1C14 type at 0xA24E2600, 0x1C01 tenths of mm at 0xA24E25A8),
GUI state, labels, object lists, paint and render submit are supplied, as in
audit_z7_focal_overlay. No pixels, no camera, no card.
"""
import argparse,hashlib,json,struct,sys,time,traceback
from pathlib import Path
from audit_z7_pixel_nikon import NikonUnit,snapshot
from audit_z7_lcd_shutter_sound import WAV,wav
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from audit_z7_vr_move import SLOT,BUSY
from build_z7_module_host import STATE
from audit_z7_lv_boost import LVB_SLOT,LVB_NATIVE,LVB_PATH,u32s

FDM_PATH='A:'+chr(92)+'Z7FLD.DAT'
SLV_PATH='A:'+chr(92)+'Z7SLV.DAT'
CS_OBJECT,CS_META,CS_CONTROLS,CS_MAPS=0xa18367fc,0xa18719e8,0x112d6ae8,0x11307af4
SNAP=0xa201d4d0
TYPE,VALUE=0xa24e2600,0xa24e25a8
LABELS=0xa2019e78
A14,D9,D13=13,29,33
VIEW_ALL,E1=0x19cd,0x1904


class FocalUnit(NikonUnit):
    """NikonUnit with Nikon's display-pending query (0x103FA771) answered here.
    In the composite fixture the VR-move fixture's request slot (self.pending,
    None when idle) shadows the histogram fixture's answer for that query
    (also self.pending). Same rule as the histogram fixture otherwise: never
    from inside the painter."""
    display_pending=0
    def hook(self,u,address,size,context):
        if address==0x103fa770 and self.active_histogram:
            if self.inside_painter or self.focal_paint_active:raise AssertionError('Painter re-entered property or display-wait service')
            self.ret(self.display_pending);return
        super().hook(u,address,size,context)


def record(mode,magic=0x4c46375a,version=1,check=None):
    c=(0x4c46375a^(1<<8)^(mode*0x9e3779b1))&0xffffffff if check is None else check
    return struct.pack('<4I',magic,version,mode,c)


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True,help='module host build directory (module-host.emulator.*)')
    p.add_argument('--module',type=Path,required=True,help='built --focal-display module directory (Z7APP.BIN, module.json)')
    p.add_argument('--output',type=Path,required=True,help='result JSON (a new file under .private/)')
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert m['configuration'].get('focal_display') and m['configuration'].get('trap_a14'),'not a --focal-display build'
    results=[]
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=hex)),flush=True)

    NikonUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    f=FocalUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
    f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    native_cs=tuple(u32s(f,CS_OBJECT,11))
    assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
    f.extra_prefixes=tuple(f.extra_prefixes)+(LVB_PATH,SLV_PATH,FDM_PATH)
    B=f.base
    f.focal_object_global,f.focal_renderer=B+symbols['z7_focal_object'],B+symbols['focal_painter']
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,B),flush=True)
    restore=snapshot(f)
    def S(n):return B+symbols[n]
    def word(n):return f.read(S(n))
    def put(n,v):f.write(S(n),v)
    def tick(n=1):
        # The module's worker is z7_tl_combined_worker: the trap logger,
        # persistence_worker (z7_fdm_worker is inlined there, inside the
        # z7_pm_lock section) and the RAW worker. This fixture models only
        # the persistence part, so call it directly.
        for _ in range(n):f.call(S('persistence_worker'))

    # 1. The d13 row, as published at load, and OK on it.
    def menu_checks():
        restore()
        check('menu-published-status-0',word('z7_fdm_menu')==0 and word('z7_slv_menu')==0,dict(fdm=word('z7_fdm_menu'),slv=word('z7_slv_menu')))
        check('native-list-was-stock-before-load',native_cs[10]==CS_META and native_cs[4]==0x1066cb0c,dict(cs=native_cs))
        meta_p=f.read(CS_OBJECT+40)
        check('list-object-points-at-module-meta',meta_p==S('slv_meta'))
        meta=u32s(f,meta_p,7);native=u32s(f,CS_META,7)
        check('meta-54-rows-copies-other-words',meta[5]==0x00080036 and [meta[i] for i in (0,1,2,6)]==[native[i] for i in (0,1,2,6)],dict(meta=meta))
        ctl=[u32s(f,meta[3]+28*i,7) for i in range(54)];nat=[u32s(f,CS_CONTROLS+28*i,7) for i in range(51)]
        maps=u32s(f,meta[4],54);nmaps=u32s(f,CS_MAPS,51)
        kept=[i for i in range(54) if i not in (A14,D9,D13)]
        check('nikon-51-rows-kept-in-order-around-a14-d9-d13',[ctl[i] for i in kept]==nat and [maps[i] for i in kept]==list(nmaps))
        check('row-33-record-label-slot-55-no-help-flags-0x1a01-view-all-id',ctl[D13]==[55,0xffff,0xffff,nat[30][3],0x1a01,0,VIEW_ALL],dict(row=ctl[D13]))
        ids=[c[6] for c in ctl[27:35]]
        check('d-group-ids-d7-d8-d9-d10-d11-d12-d13-e1',ids==[0x18fc,0x1a67,0x1a67,0x1900,0x1b08,VIEW_ALL,VIEW_ALL,E1],dict(ids=ids))
        check('a14-and-d9-rows-unchanged-by-d13',ctl[A14][0]==49 and ctl[D9][0]==48 and maps[D9]==S('slv_events') and maps[A14]==S('tfa_events'))
        ev=[u32s(f,maps[D13]+16*i,4) for i in range(40)];d9=[u32s(f,maps[D9]+16*i,4) for i in range(40)]
        end=next((i for i,e in enumerate(ev) if e[0]==0x2f2),None)
        acts=[e for e in ev[:end or 0] if e[0] in (0x239,0x252,0x25f)]
        same=end is not None and all(e==q for e,q in zip(ev[:end+1],d9) if e[0] not in (0x239,0x252,0x25f))
        check('row-33-events-d9-copy-3-activations-call-cycle-0x3a0',maps[D13]==S('fdm_events') and end is not None and len(acts)==3 and
              all(e[1]==S('fdm_cycle')|1 and e[3]==0x3a0 for e in acts) and same,dict(end=end,acts=acts))
        check('label-slots-55-56-untouched-until-the-list-paints',not f.read(LABELS+55*12) and not f.read(LABELS+56*12))
        check('value-off-at-load-no-file',word('z7_fdm_mode')==0)
        act=acts[0][1] if acts else S('fdm_cycle')|1
        seen=[]
        for _ in range(4):f.call(act);seen.append(word('z7_fdm_mode'))
        check('ok-steps-off-always-detailed-off-always',seen==[1,2,0,1] and word('z7_fdm_cycles')==4,dict(seen=seen))

    # 2. The readout through the display hooks.
    def before():f.call(h['symbols']['z7_display_before_update'])
    def after():
        f.u.mem_write(0xa201d80c,bytes(f.u.mem_read(SNAP,0x33c)))
        f.call(h['symbols']['z7_display_after_gui_update'])
    def frame():
        f.now+=100;before();after()
    def page(n,settled=True):
        f.u.mem_write(SNAP+0x18a,bytes([n]))
        if settled:f.properties[0x2f15]=n
    def lens(kind,value):f.write(TYPE,kind);f.write(VALUE,value)
    def custom(on):f.call(S('z7_settings_flag'),S('z7_menu_settings'),0,on)
    def obj():return word('z7_focal_object')
    def shown():o=obj();return bool(o) and f.read(o+40)==1
    def text():
        n,ptr=f.read(LABELS+298*12),f.read(LABELS+298*12+4)
        return bytes(f.u.mem_read(ptr,n)).decode() if n and ptr else ''
    def paint():
        f.paint_calls.clear();f.focal_paint_active=True
        try:f.call(S('focal_painter'),obj(),0,0,0)
        finally:f.focal_paint_active=False
        return [c[0] for c in f.paint_calls]
    TEXT,CLEAR=[0x10433912,0x10384968],[0x10433912]
    def fresh(mode,pg=0,kind=1,value=245,preset_custom=0):
        restore();custom(preset_custom);put('z7_fdm_mode',mode);lens(kind,value);page(pg)
        f.labels.clear();f.focal_gets.clear();f.list_calls.clear()
        before();frame()
    def readout_checks():
        fresh(0)
        check('off-no-object-no-label-no-lens-read',not obj() and not f.labels and not f.focal_gets,dict(gets=f.focal_gets))
        for mode,name,pages in ((1,'always',(0,1,2,3)),(2,'detailed',(0,))):
            for pg in range(6):
                fresh(mode,pg);want=pg in pages
                ok=shown()==want and (not want or (text()=='24.5mm' and paint()==TEXT))
                check('%s-page-%d-%s'%(name,pg,'shows-24.5mm' if want else 'hidden'),ok,dict(shown=shown(),text=text(),labels=f.labels))
        # One object for the whole session: page changes hide and reshow it.
        fresh(2,0);o=obj();page(1);frame()
        check('detailed-page-0-to-1-hides-same-object',obj()==o and not shown() and paint()==CLEAR)
        page(0);frame()
        check('detailed-back-to-page-0-reshows-same-object',obj()==o and shown() and paint()==TEXT and len(f.list_calls)==1)
        put('z7_fdm_mode',0);frame()
        check('switching-d13-off-hides-at-the-next-update',not shown() and paint()==CLEAR)
        put('z7_fdm_mode',1);frame()
        check('switching-d13-on-again-reshows',shown() and text()=='24.5mm')
        fresh(1,0);gets=len(f.focal_gets);page(2,settled=False);frame()
        check('page-change-in-flight-does-not-resample',len(f.focal_gets)==gets,dict(gets=len(f.focal_gets)-gets))
        page(4,settled=False);frame()
        check('page-change-in-flight-to-unwanted-page-hides',not shown() and paint()==CLEAR)
        page(1);frame();check('settled-page-1-shows',shown() and text()=='24.5mm')
        # Values and formatting.
        for value,want in ((240,'24mm'),(10,'1mm'),(15,'1.5mm'),(40000,'4000mm'),(1999,'199.9mm')):
            fresh(1,0,1,value)
            check('format-%d-tenths-%s'%(value,want),shown() and text()==want,dict(text=text()))
        fresh(1,0,3,500);check('type-3-lens-shows',shown() and text()=='50mm')
        for kind,value,name in ((0,245,'no-lens-type-0-stale-value'),(2,245,'type-2'),(4,245,'type-4'),(255,245,'type-255'),
                                (1,0,'value-0'),(1,0xffffffff,'value-ffffffff'),(1,9,'value-below-1mm'),(1,40001,'value-above-4000mm'),
                                (3,0x80000000,'value-huge')):
            fresh(1,0,kind,value)
            check('%s-hidden-no-text'%name,not shown() and not f.labels,dict(labels=f.labels,shown=shown()))
        # Lens removed or data turning invalid while shown.
        for kind,value,name in ((0,245,'lens-detached'),(1,0,'value-zeroed'),(1,50000,'value-out-of-range'),(2,245,'type-changed')):
            fresh(1,0);check('valid-before-'+name,shown())
            lens(kind,value);frame()
            check(name+'-while-shown-hides-and-painter-clears',not shown() and paint()==CLEAR)
            lens(1,350);frame()
            check(name+'-then-valid-again-shows-new-value',shown() and text()=='35mm')
        # The painter checks the live property itself, before any update runs.
        fresh(1,0);lens(1,246)
        check('painter-rejects-value-changed-since-sampling',paint()==CLEAR)
        fresh(1,0);lens(0,245)
        check('painter-rejects-lens-gone-since-sampling',paint()==CLEAR)
        # Nikon's GUI key callback slot holds the pixel-shift pass-through in
        # this module line (pixel_nikon_input.h); the readout accepts it.
        restore()
        check('key-callback-slot-holds-pixel-shift-pass-through',f.read(0xa1829b0c)==S('z7_pn_gui_key'),dict(slot=f.read(0xa1829b0c)))
        # Contexts that never show it.
        for name,mutate in (('menu-open',lambda:f.write(0xa2c41008,1)),('evf',lambda:f.u.mem_write(0xa18237c6,b'\2')),
                            ('rotated',lambda:f.u.mem_write(SNAP+0x338,b'\1\0')),('movie',lambda:f.u.mem_write(SNAP+0x40,b'\1')),
                            ('shooting-state-busy',lambda:f.u.mem_write(SNAP,b'\2')),
                            ('foreign-key-hook',lambda:f.write(0xa1829b0c,0x10000001)),
                            ('row-unpublished',lambda:put('z7_fdm_menu',19)),('mode-out-of-range',lambda:put('z7_fdm_mode',3))):
            fresh(1,0);check('valid-before-'+name,shown())
            mutate();frame()
            check(name+'-hides',not shown())
            restore();custom(0);put('z7_fdm_mode',1);lens(1,245);page(0);mutate();f.labels.clear();f.focal_gets.clear();before();frame()
            check(name+'-from-start-no-object-no-read',not obj() and not f.labels and not f.focal_gets)
        # h Display settings presets ON: the preset's Focal switch picks, d13 OFF still wins.
        model=S('z7_menu_settings')
        def preset_case(mode,focal):
            restore();custom(1);put('z7_readout_preset',0)
            for k in (1,2):f.call(S('z7_settings_component'),model,0,k,0)
            f.call(S('z7_settings_information'),model,0,7,focal)
            put('z7_fdm_mode',mode);lens(1,245);page(0);f.labels.clear();before();frame();frame()
            return shown()
        check('presets-on-focal-switch-on-d13-always-shows',preset_case(1,1))
        check('presets-on-focal-switch-on-d13-detailed-shows',preset_case(2,1))
        check('presets-on-focal-switch-off-hidden',not preset_case(1,0))
        check('presets-on-d13-off-hidden-even-with-focal-switch-on',not preset_case(0,1))
        # Every paint() above ran with the fixture's guard armed: a property or
        # GUI wait service called from the painter raises instead of passing.

    # 3. The saved value.
    def file_checks():
        def boot(data):
            restore()
            f.sound_files.pop(FDM_PATH,None)
            if data is not None:f.sound_files[FDM_PATH]=data
            f.u.mem_write(LVB_SLOT,struct.pack('<I',LVB_NATIVE));tick()
        for mode in (1,2,0):
            boot(record(mode))
            check('file-%d-loads-%d'%(mode,mode),word('z7_fdm_mode')==mode and word('z7_fdm_loaded')==1)
        tick(6);check('loaded-value-not-rewritten',word('z7_fdm_saves')==0 and f.sound_files[FDM_PATH]==record(0))
        boot(None);tick(6)
        check('no-file-off-and-nothing-written',word('z7_fdm_mode')==0 and word('z7_fdm_loaded')==2 and FDM_PATH not in f.sound_files)
        for name,data in (('bad-check',record(1,check=0)),('bad-magic',record(1,magic=0x4c46375b)),('version-2',record(1,version=2)),
                          ('value-3',record(3)),('short',record(1)[:12]),('long',record(1)+bytes(4)),('starlight-record',
                          struct.pack('<4I',0x4c53375a,1,1,(0x4c53375a^(1<<8)^0x9e3779b1)&0xffffffff))):
            boot(data)
            check('damaged-file-%s-stays-off'%name,word('z7_fdm_mode')==0 and word('z7_fdm_loaded')==2,dict(mode=word('z7_fdm_mode'),loaded=word('z7_fdm_loaded')))
        boot(None);put('z7_fdm_mode',2);tick(3)
        check('change-not-saved-before-two-quiet-ticks',FDM_PATH not in f.sound_files and word('z7_fdm_saves')==0)
        tick();check('change-saved-on-fourth-tick-16-byte-record',f.sound_files.get(FDM_PATH)==record(2) and word('z7_fdm_saves')==1,
                     dict(file=f.sound_files.get(FDM_PATH,b'').hex()))
        put('z7_fdm_mode',1);tick(1);put('z7_fdm_mode',2);tick(6)
        check('back-to-saved-value-no-write',word('z7_fdm_saves')==1 and f.sound_files[FDM_PATH]==record(2))
        put('z7_fdm_mode',0);tick(4)
        check('off-saved-too',word('z7_fdm_saves')==2 and f.sound_files[FDM_PATH]==record(0))
        boot(record(2));put('z7_fdm_mode',0)
        check('starlight-file-untouched-by-d13',SLV_PATH not in f.sound_files)
        check('no-save-errors',word('z7_fdm_errors')==0)

    for name,fn in (('menu',menu_checks),('readout',readout_checks),('file',file_checks)):
        try:fn()
        except Exception as e:
            traceback.print_exc();check('%s-group-completed'%name,False,repr(e))
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,module=str(a.module),module_sha256=m['module_sha256'],
                host_main_sha256=h['main_payload_sha256'],seconds=round(time.time()-t0),camera_access=False,card_written=False,
                actual_pixels=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2,default=lambda x:hex(x) if isinstance(x,int) else str(x))+'\n',encoding='utf-8')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
