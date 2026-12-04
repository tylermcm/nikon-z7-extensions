"""Starlight view (photo Lv), Custom Setting d9: offline emulator audit (MIT).

Loads the --starlight module in the same fixture as audit_z7_lv_boost
(NikonUnit, original-Z7 host loader) and checks:
- the d9 row Nikon's Custom Settings list (page 0x127) gets at load: 52 rows,
  Nikon's 51 in order around row 28, the new row's record and event list,
  and the renumbered d10..d12 page headers (0x153 grid page, 0x154, 0x157);
- the boost policy through the installed worker A hook: OFF never boosts;
  ON boosts every live upload in photo mode (no alternation), both uploads of
  a shot included; movie mode and an unpublished row never boost;
- the saved value A:\\Z7SLV.DAT: load (good, missing, damaged), save after
  two quiet worker ticks, no save when the value returns to the saved one.
No camera, no card.
"""
import argparse,hashlib,json,struct,sys,time,traceback
from pathlib import Path
import audit_z7_pixel_nikon as nikon
from audit_z7_pixel_nikon import NikonUnit,snapshot
from audit_z7_lcd_shutter_sound import WAV,wav
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from audit_z7_vr_move import SLOT,BUSY
from build_z7_module_host import STATE
from audit_z7_lv_boost import (Live,LVB_SLOT,LVB_NATIVE,UPLOADER,NATIVES,H1_AT,H1,H2,D8,A11,LVB_PATH,
                               CODE0,CODE1,CODE3,HEAD_FMT,HEAD_BYTES,REC_FMT,REC_BYTES,u32s)

SLV_PATH='A:'+chr(92)+'Z7SLV.DAT'
PHOTO_BYTE=0xa201d4d0+0x40          # 0 in photo mode
CS_OBJECT,CS_META,CS_CONTROLS,CS_MAPS=0xa18367fc,0xa18719e8,0x112d6ae8,0x11307af4
OBJECTS=0xa1833548
SUBS=((0x154,0xa1871e20,0x75e,0xecc),(0x157,0xa1871e68,0xecc,0xecd))
GRID_OBJECT,GRID_META,GRID_FROM,GRID_TO=0xa1836f8c,0xa1871e08,0x75d,0x75e
ROW,SLOT48,GROUP_ID=28,48,0x1a67


def record(s,magic=0x4c53375a,version=1,check=None):
    c=(0x4c53375a^(1<<8)^(s*0x9e3779b1))&0xffffffff if check is None else check
    return struct.pack('<4I',magic,version,s,c)


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True,help='module host build directory (module-host.emulator.*)')
    p.add_argument('--module',type=Path,required=True,help='built --starlight module directory (Z7APP.BIN, module.json)')
    p.add_argument('--output',type=Path,required=True,help='result JSON (a new file under .private/)')
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert m['configuration'].get('starlight') and m['configuration'].get('lv_boost'),'not a --starlight build'
    results=[]
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=hex)),flush=True)

    NikonUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    f=NikonUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
    f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    # Native tables as the camera has them before the module loads.
    natives={'cs':tuple(u32s(f,CS_OBJECT,11)),'grid':f.read(GRID_OBJECT+40),
             'subs':[f.read(OBJECTS+s*44+40) for s,_,_,_ in SUBS]}
    assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
    f.extra_prefixes=tuple(f.extra_prefixes)+(LVB_PATH,SLV_PATH)
    for addr in (D8,PHOTO_BYTE):
        try:f.u.mem_read(addr,4)
        except Exception:f.u.mem_map(addr&~0xffff,0x10000)
    f.u.mem_write(H1_AT,struct.pack('<2I',H1,H2));f.u.mem_write(D8,struct.pack('<I',1));f.u.mem_write(A11,struct.pack('<I',0))
    f.u.mem_write(PHOTO_BYTE,b'\0')
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,f.base),flush=True)
    restore=snapshot(f)
    B=f.base
    def S(n):return B+symbols[n]
    def word(n):return f.read(S(n))
    def put(n,v):f.write(S(n),v)
    def tick(n=1):
        for _ in range(n):f.call(h['symbols']['z7_module_worker_tick'])
    hook=S('z7_lvb_hook')|1

    # 1. The d9 row, as published at load.
    def menu_checks():
        restore()
        check('menu-published-status-0',word('z7_slv_menu')==0,dict(status=word('z7_slv_menu')))
        check('native-list-was-stock-before-load',natives['cs'][10]==CS_META and natives['cs'][4]==0x1066cb0c,dict(cs=natives['cs']))
        meta_p,cb_p=f.read(CS_OBJECT+40),f.read(CS_OBJECT+16)
        check('list-object-points-at-module-meta-and-callbacks',meta_p==S('slv_meta') and cb_p==S('slv_callbacks'),dict(meta=meta_p,cb=cb_p))
        meta=u32s(f,meta_p,7);native=u32s(f,CS_META,7)
        check('meta-52-rows-copies-other-words',meta[5]==0x00080034 and meta[3]==S('slv_controls') and meta[4]==S('slv_maps') and
              [meta[i] for i in (0,1,2,6)]==[native[i] for i in (0,1,2,6)],dict(meta=meta,native=native))
        ctl=[u32s(f,meta[3]+28*i,7) for i in range(52)];nat=[u32s(f,CS_CONTROLS+28*i,7) for i in range(51)]
        maps=u32s(f,meta[4],52);nmaps=u32s(f,CS_MAPS,51)
        check('nikon-51-rows-kept-in-order-around-row-28',ctl[:ROW]+ctl[ROW+1:]==nat and maps[:ROW]+maps[ROW+1:]==nmaps)
        check('row-28-record-label-slot-48-no-help-flags-0x1a01-d8-id',ctl[ROW]==[SLOT48,0xffff,0xffff,nat[28][3],0x1a01,0,GROUP_ID],dict(row=ctl[ROW]))
        ids=[c[6] for c in ctl[26:33]]
        check('d-group-ids-d7-d8-d9new-d10-d11-d12-e1',ids==[0x18fc,0x1a67,GROUP_ID,0x1900,0x1b08,0x19cd,0x1904],dict(ids=ids))
        ev=[u32s(f,maps[ROW]+16*i,4) for i in range(40)]
        end=next((i for i,e in enumerate(ev) if e[0]==0x2f2),None)
        acts=[e for e in ev[:end or 0] if e[0] in (0x239,0x252,0x25f)]
        peak=[u32s(f,nmaps[29]+16*i,4) for i in range((end or 0)+1)]
        same=all(e==q for e,q in zip(ev[:end+1],peak) if e[0] not in (0x239,0x252,0x25f)) if end else False
        check('row-28-events-peaking-copy-3-activations-call-toggle-0x3a0',end is not None and len(acts)==3 and
              all(e[1]==S('slv_toggle')|1 and e[3]==0x3a0 for e in acts) and same and not any(e[0]==0x261 for e in ev[:end]),
              dict(end=end,acts=acts))
        cb=u32s(f,cb_p,10);ncb=u32s(f,0x1066cb0c,10)
        check('callbacks-enter-and-paint-wrapped-rest-nikon',cb[0]==S('slv_enter')|1 and cb[4]==S('slv_paint')|1 and
              [cb[i] for i in (1,2,3,5,6,7,8,9)]==[ncb[i] for i in (1,2,3,5,6,7,8,9)],dict(cb=cb))
        for (page,nmeta,old,new),before in zip(SUBS,natives['subs']):
            pm=f.read(OBJECTS+page*44+40);sm=u32s(f,pm,7);nm=u32s(f,nmeta,7)
            lay=u32s(f,sm[2],32);nlay=u32s(f,nm[2],32)
            check('page-0x%x-header-code-0x%x-to-0x%x'%(page,old,new),before==nmeta and pm!=nmeta and
                  [sm[i] for i in (0,1,3,4,5,6)]==[nm[i] for i in (0,1,3,4,5,6)] and nlay[8]==old and lay[8]==new and
                  lay[:8]+lay[9:]==nlay[:8]+nlay[9:],dict(meta=sm,layout8=lay[8]))
        gm=u32s(f,S('metadata'),7);glay=u32s(f,gm[2],32);nglay=u32s(f,f.read(GRID_META+8),32)
        check('grid-page-0x153-header-code-d9-to-d10',natives['grid']==GRID_META and nglay[8]==GRID_FROM and glay[8]==GRID_TO and
              glay[:8]+glay[9:]==nglay[:8]+nglay[9:],dict(layout8=glay[8]))
        check('value-off-at-load-no-file',word('z7_slv_on')==0)
        # OK on the row: Nikon's dispatcher calls the event's function; nothing is painted while the list is closed.
        act=acts[0][1] if acts else S('slv_toggle')|1
        f.call(act);a1=word('z7_slv_on');f.call(act);a2=word('z7_slv_on')
        check('ok-toggles-value-on-then-off',(a1,a2)==(1,0) and word('z7_slv_toggles')==2,dict(after=(a1,a2)))

    # 2. Boost policy through the installed hook.
    def install(on=0,movie=0,menu=None):
        assert restore() is f
        f.u.mem_write(LVB_SLOT,struct.pack('<I',LVB_NATIVE));tick()
        put('z7_slv_on',on);f.u.mem_write(PHOTO_BYTE,bytes([movie]))
        if menu is not None:put('z7_slv_menu',menu)
        f.tint_stubs=set(NATIVES);f.tint_calls=[]
    def live_roots(L,codes):
        roots=[]
        for c in codes:
            f.tint_calls=[];f.call(hook,L.message(c))
            roots+=[x[2] for x in f.tint_calls if x[0]==UPLOADER and x[1]==H1]
        return roots
    def policy_checks():
        install(on=0);L=Live(f);r=live_roots(L,[CODE1]*4)
        check('off-four-live-uploads-all-nikon-root',r==[L.root]*4 and word('z7_lvb_boosted')==0,dict(roots=r))
        install(on=1);L=Live(f);before=L.nikon();r=live_roots(L,[CODE1]*4)
        bufs=[S('lvb_root')+4*56*b for b in (0,1)]
        check('on-photo-every-live-upload-boosted-buffers-alternate',r==[bufs[0],bufs[1],bufs[0],bufs[1]] and word('z7_lvb_boosted')==4 and
              L.nikon()==before,dict(roots=r,bufs=bufs))
        install(on=1);L=Live(f);r=live_roots(L,[CODE0,CODE1,CODE3,CODE0,CODE1])
        check('on-shot-pairs-code0-then-code1-both-boosted',len(r)==4 and L.root not in r,dict(roots=r))
        install(on=1,movie=1);L=Live(f);r=live_roots(L,[CODE1]*3)
        check('on-movie-mode-never-boosted',r==[L.root]*3 and word('z7_lvb_boosted')==0,dict(roots=r))
        install(on=1,menu=4);L=Live(f);r=live_roots(L,[CODE1]*3)
        check('on-but-row-unpublished-never-boosted',r==[L.root]*3 and word('z7_lvb_boosted')==0,dict(roots=r))
        install(on=1);L=Live(f);r1=live_roots(L,[CODE1]);put('z7_slv_on',0);r2=live_roots(L,[CODE1])
        check('switching-off-takes-effect-at-the-next-upload',r1!=[L.root] and r2==[L.root],dict(r1=r1,r2=r2))
        # Log flags: bit 17 = d9 ON, bit 16 = movie.
        install(on=1);L=Live(f);live_roots(L,[CODE1]);f.u.mem_write(PHOTO_BYTE,b'\1');live_roots(L,[CODE1])
        recs=[struct.unpack_from(REC_FMT,bytes(f.u.mem_read(S('z7_lvb_log')+HEAD_BYTES+REC_BYTES*k,REC_BYTES))) for k in range(word('z7_lvb_calls'))]
        flags=[r[7] for r in recs]
        check('log-flags-record-d9-on-and-movie',flags==[1|2|4|(1<<17),1|4|(1<<16)|(1<<17)],dict(flags=[hex(x) for x in flags]))

    # 3. The saved value.
    def file_checks():
        def boot(data):
            assert restore() is f
            if data is not None:f.sound_files[SLV_PATH]=data
            f.u.mem_write(LVB_SLOT,struct.pack('<I',LVB_NATIVE));tick()
        boot(record(1))
        check('file-on-loads-on',word('z7_slv_on')==1 and word('z7_slv_loaded')==1)
        tick(6);check('file-on-not-rewritten',word('z7_slv_saves')==0 and f.sound_files[SLV_PATH]==record(1))
        boot(record(0));check('file-off-loads-off',word('z7_slv_on')==0 and word('z7_slv_loaded')==1)
        boot(None);tick(6)
        check('no-file-off-and-nothing-written',word('z7_slv_on')==0 and word('z7_slv_loaded')==2 and SLV_PATH not in f.sound_files)
        for name,data in (('bad-check',record(1,check=0)),('bad-magic',record(1,magic=0x4c53375b)),('version-2',record(1,version=2)),
                          ('value-2',record(2)),('short',record(1)[:12]),('long',record(1)+bytes(4))):
            boot(data)
            check('damaged-file-%s-stays-off'%name,word('z7_slv_on')==0 and word('z7_slv_loaded')==2,dict(on=word('z7_slv_on'),loaded=word('z7_slv_loaded')))
        boot(None);put('z7_slv_on',1);tick(3)
        check('toggle-not-saved-before-two-quiet-ticks',SLV_PATH not in f.sound_files and word('z7_slv_saves')==0)
        tick();check('toggle-saved-on-fourth-tick-16-byte-record',f.sound_files.get(SLV_PATH)==record(1) and word('z7_slv_saves')==1,
                     dict(file=f.sound_files.get(SLV_PATH,b'').hex()))
        put('z7_slv_on',0);tick(1);put('z7_slv_on',1);tick(6)
        check('back-to-saved-value-no-write',word('z7_slv_saves')==1 and f.sound_files[SLV_PATH]==record(1))
        put('z7_slv_on',0);tick(1);put('z7_slv_on',1);tick(1);put('z7_slv_on',0);tick(4)
        check('changing-value-restarts-quiet-count-then-saves-off',word('z7_slv_saves')==2 and f.sound_files[SLV_PATH]==record(0))
        check('no-save-errors',word('z7_slv_errors')==0)

    for name,fn in (('menu',menu_checks),('policy',policy_checks),('file',file_checks)):
        try:fn()
        except Exception as e:
            traceback.print_exc();check('%s-group-completed'%name,False,repr(e))
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,module=str(a.module),module_sha256=m['module_sha256'],
                host_main_sha256=h['main_payload_sha256'],seconds=round(time.time()-t0),camera_access=False,card_written=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2,default=lambda x:hex(x) if isinstance(x,int) else str(x))+'\n',encoding='utf-8')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
