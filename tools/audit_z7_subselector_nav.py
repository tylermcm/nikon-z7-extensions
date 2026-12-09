"""Sub-selector navigation, Custom Setting f10: offline emulator audit (MIT).

Port of WonderLantern/wonder-lantern-z7 (MIT) commit 2f61604,
src/z7_extensions/features/menu_joystick_z7.py. Loads the --subselector-nav
module in the same fixture as audit_z7_starlight (NikonUnit: original-Z7 host
loader and compiled module) and checks:
- install: every stock binding the module lists matches the C 3.80 ROM; the
  loader leaves the input service word alone until Nikon registers its
  callback, then the worker hooks it once (callback word only); a foreign
  callback or argument, any changed binding or the playback task's runtime
  entry word leaves the word Nikon's and input stock;
- input, through Nikon's own input event handler 0x101B483E (report words at
  0xA1F90BF0, previous copy 0xA1F90C20, Nikon's edge routine and steady reset)
  with Nikon's GUI callback 0x10058AF8 replaced by a recorder of the switch
  groups it is handed: MENU and photo playback (WonderLantern's page and phase
  rule) map the sub-selector's four directions onto the multi-selector and its
  center onto OK, with clean press/release edges, also across a mode change
  while held; diagonals are dropped; every other bit and SW3 are kept; OFF,
  shooting, playback in another phase, an unpublished row and every malformed
  page list leave Nikon's groups exactly as Nikon computed them; a reference
  model of the rule agrees over a long random event sequence;
- the f10 row in Nikon's Custom Settings list (page 0x127): 54 rows, Nikon's
  51 in order around a14 (13), d9 (29) and f10 (47), its record, label slot
  and event list; OK toggles OFF/ON;
- the saved value A:\\Z7SSN.DAT: load (good, missing, damaged), save after two
  quiet worker ticks, no write when the value returns to the saved one.
Module worker ticks run Nikon's worker entry and persistence_worker (where f10's
worker is) but skip the other two parts of this build's combined worker, the
trap log worker (z7_tl_worker, with the trap dry/fire worker it calls) and the
RAW probe worker (z7_rvp_worker): they need kernel alarms and RAM this fixture
does not supply, and audit_z7_trap_log/_trap_dry/_trap_fire and
audit_z7_raw_probe cover them.
No camera, no card.
"""
import argparse,hashlib,json,random,struct,sys,time,traceback
from pathlib import Path
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_PC,UC_ARM_REG_LR
from audit_z7_pixel_nikon import NikonUnit,snapshot
from audit_z7_lcd_shutter_sound import WAV,wav
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from audit_z7_vr_move import SLOT,BUSY
from build_z7_module_host import STATE
from audit_z7_lv_boost import LVB_PATH,u32s

SSN_PATH='A:'+chr(92)+'Z7SSN.DAT'
SLV_PATH='A:'+chr(92)+'Z7SLV.DAT'
SERVICE,NATIVE,APP=0xa1815a74,0x10058af9,0xa1819748
SWITCH,REPORT,COPY=0xa1f90aa0,0xa1f90bf0,0xa1f90c20
HANDLER=0x101b483e
PAGES,PHASE=0xa181f91c,0xa183de04
ROM_DATA=lambda a:0x11e9c214+(a-0xa1800000)
BINDINGS=75
FIX=0xa3e00000                                  # page-list fixture (outside the camera map)
LIST,DATA,PAGE0,PAGE1=FIX,FIX+0x100,FIX+0x200,FIX+0x300
MENU_ROOT,MENU_SUB,PLAYBACK_PAGE,SHOOTING_PAGE=0x00010002,0x00130002,0x002b0003,0x00050001
CS_OBJECT,CS_META,CS_CONTROLS,CS_MAPS=0xa18367fc,0xa18719e8,0x112d6ae8,0x11307af4
LABELS=0xa2019e78
A14,D9,F10,F7_NATIVE,SLOT54=13,29,47,44,54
F7_ID,G1_ID=0x1979,0x1a69
RIGHT,LEFT,UP,DOWN,DIAGONALS,CENTER,OK=0x80,0x40,0x20,0x10,0x0f,0x8000,0x1


def record(s,magic=0x4e53375a,version=1,check=None):
    c=(0x4e53375a^(1<<8)^(s*0x9e3779b1))&0xffffffff if check is None else check
    return struct.pack('<4I',magic,version,s,c)


def edges(cur,prev):
    ch=cur^prev
    return (cur,prev,ch,cur&ch,prev&ch)


class NavUnit(NikonUnit):
    """Nikon's GUI callback replaced by a recorder of what it is handed."""
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.seen=[];self.native_result=0x5a
    def hook(self,u,address,size,context):
        if address==NATIVE&~1:
            regs=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
            groups=[struct.unpack('<5I',bytes(u.mem_read(SWITCH+4+0x14*i,20))) for i in range(4)]
            self.seen.append(dict(regs=regs,groups=groups,arg=struct.unpack('<I',bytes(u.mem_read(SWITCH,4)))[0]))
            self.ret(self.native_result);return
        super().hook(u,address,size,context)


class Model:
    """The rule as WonderLantern states it, on what was delivered last."""
    def __init__(self,delivered):self.sent=list(delivered);self.mapped=False
    def step(self,raw,prev_raw,mode):
        cur=list(raw)
        if mode:
            sub=cur[2];cur[0]|=sub&0xf0
            if sub&CENTER:cur[1]|=OK
            cur[2]&=~(0xff|CENTER)
        if mode or self.mapped:out=[edges(cur[i],self.sent[i]) for i in range(3)]
        else:out=[edges(raw[i],prev_raw[i]) for i in range(3)]
        self.sent=cur;self.mapped=bool(mode)
        return out


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True,help='module host build directory (module-host.emulator.*)')
    p.add_argument('--module',type=Path,required=True,help='built --subselector-nav module directory (Z7APP.BIN, module.json)')
    p.add_argument('--output',type=Path,required=True,help='result JSON (a new file under .private/)')
    p.add_argument('--random-events',type=int,default=600)
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert m['configuration'].get('subselector_nav') and m['configuration'].get('trap_a14'),'not a --subselector-nav build'
    results=[];observed={}
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=hex)),flush=True)

    NavUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    f=NavUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
    f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    try:f.u.mem_read(FIX,4)
    except Exception:f.u.mem_map(FIX,0x10000)
    native_cs=tuple(u32s(f,CS_OBJECT,11))
    service_at_boot=tuple(u32s(f,SERVICE,2))
    assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
    f.extra_prefixes=tuple(f.extra_prefixes)+(LVB_PATH,SLV_PATH,SSN_PATH)
    B=f.base
    def skip_worker(u,address,size,context):f.ret(0)
    for name in ('z7_tl_worker','z7_rvp_worker'):
        f.u.hook_add(UC_HOOK_CODE,skip_worker,begin=B+(symbols[name]&~1),end=B+(symbols[name]&~1))
    faults=[]
    def where(x):
        off=x-B;best=max((v&~1 for v in symbols.values() if v&~1<=off),default=None) if 0<=off<0x200000 else None
        name=next((k for k,v in symbols.items() if v&~1==best),None) if best is not None else None
        return '%s+0x%x'%(name,off-best) if name else hex(x)
    def unmapped(u,access,address,size,value,context):
        faults.append(dict(address=hex(address),pc=where(u.reg_read(UC_ARM_REG_PC)),lr=where(u.reg_read(UC_ARM_REG_LR))));return False
    f.u.hook_add(UC_HOOK_MEM_UNMAPPED,unmapped)
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,B),flush=True)
    restore=snapshot(f)
    def S(n):return B+symbols[n]
    def word(n):return f.read(S(n))
    def put(n,v):f.write(S(n),v)
    def tick(n=1):
        for _ in range(n):f.call(h['symbols']['z7_module_worker_tick'])
    def rom(addr):return struct.unpack('<I',bytes(f.u.mem_read(addr,4)))[0]

    # 1. Install.
    def install_checks():
        restore()
        table=[tuple(u32s(f,S('z7_ssn_bindings')+8*i,2)) for i in range(BINDINGS)]
        bad=[(hex(x),hex(v),hex(rom(x))) for x,v in table if rom(x)!=v]
        check('bindings-75-all-match-stock-rom',not bad and len(set(x for x,_ in table))==BINDINGS,dict(bad=bad))
        need=(0x101b48d8,0x101b49e8,0x101b49ec,0x101b483c,0x101ae620,0x101b4670,0x101b4730,0x101b490c,0x10058af8,
              0x10634370,0x10634400,0x10634480,0x106345f0,ROM_DATA(0xa1816264),0x10406240,0x10500ae0,ROM_DATA(0xa183de04))
        have=set(x for x,_ in table)
        check('bindings-cover-call-site-handler-edges-autooperation-pages-playback',all(x in have for x in need),
              dict(missing=[hex(x) for x in need if x not in have]))
        check('service-word-empty-before-registration',service_at_boot==(0,0) and tuple(u32s(f,SERVICE,2))==(0,0) and word('z7_ssn_installed')==0)
        tick(2)
        check('worker-waits-for-nikon-registration',tuple(u32s(f,SERVICE,2))==(0,0) and word('z7_ssn_installed')==0)
        f.u.mem_write(SERVICE,struct.pack('<2I',NATIVE,APP));tick()
        svc=tuple(u32s(f,SERVICE,2))
        check('hooks-callback-word-only-after-registration',svc==(S('z7_ssn_input')|1,APP) and word('z7_ssn_installed')==1 and
              word('z7_ssn_native')==NATIVE and word('z7_ssn_refused')==0,dict(service=svc))
        tick(3)
        check('installs-once',tuple(u32s(f,SERVICE,2))==svc and word('z7_ssn_installed')==1)
        def refused(setup,expect,name):
            restore();setup();tick()
            svc=tuple(u32s(f,SERVICE,2))
            ok=word('z7_ssn_installed')==2 and word('z7_ssn_refused')==expect and svc[0]!=S('z7_ssn_input')|1
            check('refused-'+name,ok,dict(installed=word('z7_ssn_installed'),refused=word('z7_ssn_refused'),service=svc))
            return svc
        svc=refused(lambda:f.u.mem_write(SERVICE,struct.pack('<2I',0x10123457,APP)),BINDINGS+2,'foreign-callback')
        check('foreign-callback-kept',svc==(0x10123457,APP))
        svc=refused(lambda:f.u.mem_write(SERVICE,struct.pack('<2I',NATIVE,0xa1819000)),BINDINGS+2,'foreign-argument')
        check('foreign-argument-kept',svc==(NATIVE,0xa1819000))
        def patch(addr):
            def go():
                f.u.mem_write(addr,struct.pack('<I',rom(addr)^0x00010000));f.u.mem_write(SERVICE,struct.pack('<2I',NATIVE,APP))
            return go
        for addr in need:
            idx=[x for x,_ in table].index(addr)+1
            svc=refused(patch(addr),idx,'binding-%x'%addr)
            check('binding-%x-leaves-service-nikon'%addr,svc==(NATIVE,APP))
        def runtime():
            f.u.mem_write(PHASE+4,struct.pack('<I',0x105017cb));f.u.mem_write(SERVICE,struct.pack('<2I',NATIVE,APP))
        svc=refused(runtime,BINDINGS+1,'playback-task-runtime-entry')
        check('runtime-entry-mismatch-leaves-service-nikon',svc==(NATIVE,APP))

    # 2. Input through Nikon's event handler.
    raw_state={'copy':[0]*4}
    def pages(first,count=2,stride=4,capacity=40,data=DATA,page=PAGE0,second=MENU_SUB,pointer=LIST):
        f.u.mem_write(LIST,struct.pack('<4I',stride,capacity,count,data))
        f.u.mem_write(DATA,struct.pack('<2I',page,PAGE1))
        f.u.mem_write(PAGE0,struct.pack('<I',first));f.u.mem_write(PAGE1,struct.pack('<I',second))
        f.u.mem_write(PAGES,struct.pack('<I',pointer))
    def phase(v):f.u.mem_write(PHASE,bytes([v]))
    MODES={'menu':lambda:(pages(MENU_ROOT),phase(4)),'shooting':lambda:(pages(SHOOTING_PAGE,1),phase(4)),
           'no-pages':lambda:(pages(SHOOTING_PAGE,0),phase(4)),'playback':lambda:(pages(PLAYBACK_PAGE,1),phase(1)),
           'playback-phase-4':lambda:(pages(PLAYBACK_PAGE,1),phase(4)),'menu-in-playback-phase':lambda:(pages(MENU_ROOT),phase(1)),
           'submenu-first':lambda:(pages(MENU_SUB),phase(1))}
    EXPECT={'menu':1,'shooting':0,'no-pages':0,'playback':2,'playback-phase-4':0,'menu-in-playback-phase':1,'submenu-first':0}
    def start(on=1,mode='menu',menu=0):
        restore()
        f.u.mem_write(SERVICE,struct.pack('<2I',NATIVE,APP));tick()
        assert word('z7_ssn_installed')==1
        put('z7_ssn_on',on);put('z7_ssn_menu',menu);MODES[mode]()
        f.u.mem_write(REPORT,bytes(0x30));f.u.mem_write(COPY,bytes(0x30))
        f.u.mem_write(SWITCH+4,bytes(0x14*4));raw_state['copy']=[0]*4;f.seen=[]
    def event(sw0=0,sw1=0,sw2=0,sw3=0,report=True):
        """One input event; returns (groups the consumer got, groups Nikon computed)."""
        prev=list(raw_state['copy'])
        cur=[sw0,sw1,sw2,sw3] if report else prev
        if report:f.u.mem_write(REPORT,struct.pack('<4I',*cur))
        f.seen=[];f.call(HANDLER,1 if report else 0)
        assert len(f.seen)==1,'consumer not reached once'
        if report:raw_state['copy']=cur
        nikon=[edges(cur[i],prev[i]) for i in range(4)]
        return f.seen[0]['groups'],nikon
    def input_checks():
        start()
        g,n=event(sw2=RIGHT);s=f.seen[0]
        check('consumer-gets-switch-object-and-nikon-argument',s['regs'][0]==SWITCH and s['arg']==APP)
        check('menu-sub-right-press-is-multi-right',g[0]==(RIGHT,0,RIGHT,RIGHT,0) and g[2]==(0,0,0,0,0) and g[1]==n[1] and g[3]==n[3],dict(g=g))
        g,n=event(sw2=RIGHT,report=False)
        check('menu-held-steady-event-no-edges',g[0]==(RIGHT,RIGHT,0,0,0) and g[2]==(0,0,0,0,0),dict(g=g))
        g,n=event()
        check('menu-sub-right-release-edge',g[0]==(0,RIGHT,RIGHT,0,RIGHT) and g[2]==(0,0,0,0,0),dict(g=g))
        for name,bit in (('left',LEFT),('up',UP),('down',DOWN)):
            g,_=event(sw2=bit);g2,_=event()
            check('menu-sub-%s-press-release'%name,g[0]==(bit,0,bit,bit,0) and g2[0]==(0,bit,bit,0,bit) and g[2]==g2[2]==(0,0,0,0,0),dict(g=g,g2=g2))
        g,_=event(sw2=CENTER);g2,_=event()
        check('menu-sub-center-is-ok-press-release',g[1]==(OK,0,OK,OK,0) and g2[1]==(0,OK,OK,0,OK) and g[2]==g2[2]==(0,0,0,0,0) and
              g[0]==g2[0]==(0,0,0,0,0),dict(g=g,g2=g2))
        g,_=event(sw2=DIAGONALS|UP)
        check('menu-diagonals-dropped',g[0][0]==UP and g[2][0]==0,dict(g=g))
        event()
        g,n=event(sw0=0x100,sw1=0x8000,sw2=CENTER|0x10000,sw3=0x55)
        check('menu-other-bits-and-sw3-kept',g[0][0]==0x100 and g[1][0]==0x8001 and g[2][0]==0x10000 and g[3]==n[3] and
              g[1][3]==0x8001 and g[2][3]==0x10000,dict(g=g))
        event()
        g1,_=event(sw0=RIGHT);g2,_=event(sw0=RIGHT,sw2=RIGHT);g3,_=event(sw0=RIGHT);g4,_=event()
        check('menu-multi-and-sub-same-direction-merge',g1[0][3]==RIGHT and g2[0][2]==0 and g3[0][2]==0 and g3[0][0]==RIGHT and
              g4[0][4]==RIGHT,dict(g=(g1[0],g2[0],g3[0],g4[0])))
        check('menu-counter',word('z7_ssn_menu_maps')>=9 and word('z7_ssn_playback_maps')==0,
              dict(menu=word('z7_ssn_menu_maps'),playback=word('z7_ssn_playback_maps')))
        observed['menu_maps']=word('z7_ssn_menu_maps')
        # Playback (WonderLantern: page type 3 and phase 1): center follows Nikon's OK.
        start(mode='playback')
        g,_=event(sw2=LEFT);g2,_=event(sw2=CENTER);g3,_=event()
        check('playback-sub-left-and-center',g[0]==(LEFT,0,LEFT,LEFT,0) and g2[0][4]==LEFT and g2[1]==(OK,0,OK,OK,0) and
              g3[1]==(0,OK,OK,0,OK) and all(x[2][0]==0 for x in (g,g2,g3)),dict(g=(g,g2,g3)))
        check('playback-counter',word('z7_ssn_playback_maps')==2 and word('z7_ssn_menu_maps')==0)
        # Untouched cases: the consumer gets exactly what Nikon computed.
        def untouched(name,**kw):
            mode=kw.pop('mode','menu');start(mode=mode,**kw)
            seq=[dict(sw2=RIGHT),dict(sw2=RIGHT,report=False),dict(sw2=CENTER|UP),dict(sw0=LEFT,sw2=DIAGONALS),dict()]
            got=[event(**e) for e in seq]
            check('untouched-'+name,all(g==n for g,n in got) and word('z7_ssn_menu_maps')==0 and word('z7_ssn_playback_maps')==0,
                  dict(diff=[(g,n) for g,n in got if g!=n][:2]))
        untouched('off',on=0)
        untouched('shooting',mode='shooting')
        untouched('no-pages',mode='no-pages')
        untouched('playback-phase-4',mode='playback-phase-4')
        untouched('submenu-first-page',mode='submenu-first')
        untouched('row-unpublished',menu=4)
        untouched('row-status-unset',menu=0xffffffff)
        untouched('on-value-2',on=2)
        for name,kw in (('null-list',dict(pointer=0)),('rom-list',dict(pointer=0x10020000)),('unaligned-list',dict(pointer=LIST+2)),
                        ('stride-8',dict(stride=8)),('capacity-39',dict(capacity=39)),('count-0',dict(count=0)),('count-41',dict(count=41)),
                        ('null-data',dict(data=0)),('rom-data',dict(data=0x10020000)),('null-page',dict(page=0)),('unaligned-page',dict(page=PAGE0+1))):
            start();pages(MENU_ROOT,**({'count':2}|kw))
            got=[event(sw2=RIGHT),event(sw2=CENTER),event()]
            check('untouched-bad-page-list-'+name,all(g==n for g,n in got) and word('z7_ssn_menu_maps')==0,dict(diff=[(g,n) for g,n in got if g!=n][:1]))
        check('menu-in-playback-phase-still-menu',EXPECT['menu-in-playback-phase']==1)
        start(mode='menu-in-playback-phase');g,_=event(sw2=DOWN)
        check('menu-root-first-page-maps-whatever-the-phase',g[0][3]==DOWN and word('z7_ssn_menu_maps')==1)
        # Held across a mode change: the consumer gets a release and a press, as WonderLantern's report copy gives.
        start();event(sw2=RIGHT);MODES['shooting']()
        g,n=event(sw2=RIGHT,report=False)
        check('held-menu-to-shooting-release-multi-press-sub',g[0]==(0,RIGHT,RIGHT,0,RIGHT) and g[2]==(RIGHT,0,RIGHT,RIGHT,0),dict(g=g))
        g,n=event(sw2=RIGHT,report=False)
        check('then-shooting-steady-is-nikon',g==n,dict(g=g,n=n))
        start(mode='shooting');event(sw2=CENTER);MODES['menu']()
        g,n=event(sw2=CENTER,report=False)
        check('held-shooting-to-menu-release-sub-press-ok',g[2]==(0,CENTER,CENTER,0,CENTER) and g[1]==(OK,0,OK,OK,0),dict(g=g))
        g,n=event()
        check('then-release-in-menu-is-ok-release',g[1]==(0,OK,OK,0,OK) and g[2]==(0,0,0,0,0),dict(g=g))
        start();event(sw2=UP);put('z7_ssn_on',0)
        g,n=event(sw2=UP,report=False)
        check('switched-off-while-held-releases-cleanly',g[0]==(0,UP,UP,0,UP) and g[2]==(UP,0,UP,UP,0),dict(g=g))
        # Direct calls: arguments and result pass through; other objects are not touched.
        start();f.seen=[];f.native_result=0x12345678
        before=bytes(f.u.mem_read(SWITCH,0x60))
        r=f.call(S('z7_ssn_input')|1,0x1234,0x11,0x22,0x33)
        check('other-object-passes-through',r==0x12345678 and f.seen[0]['regs']==[0x1234,0x11,0x22,0x33] and bytes(f.u.mem_read(SWITCH,0x60))==before)
        r=f.call(S('z7_ssn_input')|1,SWITCH,0x44,0x55,0x66)
        check('switch-object-arguments-and-result-pass-through',r==0x12345678 and f.seen[1]['regs']==[SWITCH,0x44,0x55,0x66])
        f.native_result=0x5a
        # Reference model over a random sequence of events, modes and settings.
        rng=random.Random(2026120810);start()
        model=Model([0,0,0]);bad=[];names=list(MODES)
        for k in range(a.random_events):
            if rng.random()<0.08:
                mode=rng.choice(names);MODES[mode]()
            if rng.random()<0.03:put('z7_ssn_on',rng.choice((0,1,1)))
            if rng.random()<0.02:put('z7_ssn_menu',rng.choice((0,0,0,4)))
            report=rng.random()<0.8
            sw=[rng.choice((0,RIGHT,0x100)) ,rng.choice((0,0,OK,0x8000)),
                rng.choice((0,0,RIGHT,LEFT,UP,DOWN,CENTER,UP|DIAGONALS,0x10000|LEFT,CENTER|DOWN)),rng.choice((0,7))]
            prev=list(raw_state['copy'])
            g,n=event(*sw,report=report)
            cur=sw if report else prev
            want_mode=0
            if word('z7_ssn_on')==1 and word('z7_ssn_menu')==0:
                first=struct.unpack('<I',bytes(f.u.mem_read(PAGE0,4)))[0];ph=bytes(f.u.mem_read(PHASE,1))[0]
                count=struct.unpack('<I',bytes(f.u.mem_read(LIST+8,4)))[0]
                if count:want_mode=1 if first==MENU_ROOT else 2 if (first&0xffff)==3 and ph==1 else 0
            want=model.step(cur[:3],prev[:3],want_mode)
            if [tuple(x) for x in g[:3]]!=want or g[3]!=n[3]:bad.append(dict(k=k,got=g,want=want,mode=want_mode))
        check('random-%d-events-match-reference-model'%a.random_events,not bad,dict(first=bad[:2],count=len(bad)))
        observed['random_events']=a.random_events

    # 3. The f10 row, as published at load, and OK on it.
    def menu_checks():
        restore()
        check('menu-published-status-0',word('z7_ssn_menu')==0 and word('z7_slv_menu')==0,dict(ssn=word('z7_ssn_menu'),slv=word('z7_slv_menu')))
        check('native-list-was-stock-before-load',native_cs[10]==CS_META and native_cs[4]==0x1066cb0c,dict(cs=native_cs))
        meta_p=f.read(CS_OBJECT+40)
        check('list-object-points-at-module-meta',meta_p==S('slv_meta'))
        meta=u32s(f,meta_p,7);native=u32s(f,CS_META,7)
        check('meta-54-rows-copies-other-words',meta[5]==0x00080036 and [meta[i] for i in (0,1,2,6)]==[native[i] for i in (0,1,2,6)],dict(meta=meta))
        ctl=[u32s(f,meta[3]+28*i,7) for i in range(54)];nat=[u32s(f,CS_CONTROLS+28*i,7) for i in range(51)]
        maps=u32s(f,meta[4],54);nmaps=u32s(f,CS_MAPS,51)
        kept=[i for i in range(54) if i not in (A14,D9,F10)]
        check('nikon-51-rows-kept-in-order-around-a14-d9-f10',[ctl[i] for i in kept]==nat and [maps[i] for i in kept]==list(nmaps))
        check('row-47-record-label-slot-54-no-help-flags-0x1a01-f7-id',ctl[F10]==[SLOT54,0xffff,0xffff,nat[F7_NATIVE][3],0x1a01,0,F7_ID],dict(row=ctl[F10]))
        ids=[c[6] for c in ctl[F10-1:F10+2]]
        check('f-group-ids-f7-f10-g1',ids==[F7_ID,F7_ID,G1_ID] and nat[F7_NATIVE][6]==F7_ID and nat[F7_NATIVE+1][6]==G1_ID,dict(ids=ids))
        check('a14-and-d9-rows-unchanged-by-f10',maps[D9]==S('slv_events') and ctl[D9][0]==48 and ctl[A14][0]==49 and maps[A14]==S('tfa_events'),
              dict(d9=ctl[D9][0],a14=ctl[A14][0]))
        ev=[u32s(f,maps[F10]+16*i,4) for i in range(40)];d9=[u32s(f,maps[D9]+16*i,4) for i in range(40)]
        end=next((i for i,e in enumerate(ev) if e[0]==0x2f2),None)
        acts=[e for e in ev[:end or 0] if e[0] in (0x239,0x252,0x25f)]
        same=end is not None and all(e==q for e,q in zip(ev[:end+1],d9) if e[0] not in (0x239,0x252,0x25f))
        check('row-47-events-d9-copy-3-activations-call-toggle-0x3a0',maps[F10]==S('ssn_events') and end is not None and len(acts)==3 and
              all(e[1]==S('ssn_toggle')|1 and e[3]==0x3a0 for e in acts) and same,dict(end=end,acts=acts))
        check('label-slot-54-untouched-until-the-list-paints',not f.read(LABELS+SLOT54*12))
        check('value-off-at-load-no-file',word('z7_ssn_on')==0)
        act=acts[0][1] if acts else S('ssn_toggle')|1
        f.call(act);a1=word('z7_ssn_on');f.call(act);a2=word('z7_ssn_on')
        check('ok-toggles-value-on-then-off',(a1,a2)==(1,0) and word('z7_ssn_toggles')==2 and word('z7_slv_on')==0,dict(after=(a1,a2)))

    # 4. The saved value.
    def file_checks():
        def boot(data):
            assert restore() is f
            f.sound_files.pop(SSN_PATH,None)
            if data is not None:f.sound_files[SSN_PATH]=data
            tick()
        boot(record(1))
        check('file-on-loads-on',word('z7_ssn_on')==1 and word('z7_ssn_loaded')==1)
        tick(6);check('file-on-not-rewritten',word('z7_ssn_saves')==0 and f.sound_files[SSN_PATH]==record(1))
        boot(record(0));check('file-off-loads-off',word('z7_ssn_on')==0 and word('z7_ssn_loaded')==1)
        boot(None);tick(6)
        check('no-file-off-and-nothing-written',word('z7_ssn_on')==0 and word('z7_ssn_loaded')==2 and SSN_PATH not in f.sound_files)
        for name,data in (('bad-check',record(1,check=0)),('bad-magic',record(1,magic=0x4c53375a)),('version-2',record(1,version=2)),
                          ('value-2',record(2)),('short',record(1)[:12]),('long',record(1)+bytes(4))):
            boot(data)
            check('damaged-file-%s-stays-off'%name,word('z7_ssn_on')==0 and word('z7_ssn_loaded')==2,dict(on=word('z7_ssn_on'),loaded=word('z7_ssn_loaded')))
        boot(None);put('z7_ssn_on',1);tick(3)
        check('toggle-not-saved-before-two-quiet-ticks',SSN_PATH not in f.sound_files and word('z7_ssn_saves')==0)
        tick();check('toggle-saved-on-fourth-tick-16-byte-record',f.sound_files.get(SSN_PATH)==record(1) and word('z7_ssn_saves')==1,
                     dict(file=f.sound_files.get(SSN_PATH,b'').hex()))
        put('z7_ssn_on',0);tick(1);put('z7_ssn_on',1);tick(6)
        check('back-to-saved-value-no-write',word('z7_ssn_saves')==1 and f.sound_files[SSN_PATH]==record(1))
        put('z7_ssn_on',0);tick(1);put('z7_ssn_on',1);tick(1);put('z7_ssn_on',0);tick(4)
        check('changing-value-restarts-quiet-count-then-saves-off',word('z7_ssn_saves')==2 and f.sound_files[SSN_PATH]==record(0))
        check('no-save-errors',word('z7_ssn_errors')==0)
        check('starlight-file-not-written-by-f10',SLV_PATH not in f.sound_files)

    for name,fn in (('install',install_checks),('input',input_checks),('menu',menu_checks),('file',file_checks)):
        try:fn()
        except Exception as e:
            traceback.print_exc();check('%s-group-completed'%name,False,dict(error=repr(e),fault=faults[-1:]))
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,observed=observed,module=str(a.module),
                module_sha256=m['module_sha256'],host_main_sha256=h['main_payload_sha256'],seconds=round(time.time()-t0),
                camera_access=False,card_written=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2,default=lambda x:hex(x) if isinstance(x,int) else str(x))+'\n',encoding='utf-8')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
