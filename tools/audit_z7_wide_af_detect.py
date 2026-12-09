"""Wide-area AF detection, Custom Setting a15: offline emulator audit (MIT).

Port of WonderLantern/wonder-lantern-z7 (MIT) commit 2f61604,
src/z7_extensions/features/wide_area_af_z7.S/.py (their a14). Checks the
--wide-af-detect module without a camera or card:

- static: the committed span table matches the stock MAIN image (generator
  --check); the six adapters in wide_af_detect_adapters.S are WonderLantern's
  source line for line; in a reference copy built from the table, every
  instruction the copies can reach is Nikon's byte for byte, or a call or
  branch that reaches the same ROM target through its stub, or one of the
  seven site overlays; each overlay reaches its adapter and each adapter's
  `resume` lands on the copy of exactly the ROM address it names;
- load (Unicorn fixture of audit_z7_subselector_nav: original-Z7 host loader,
  compiled module): the module checks and copies at load and its buffer
  equals the reference copy; no slot is touched at load;
- install: OFF moves nothing; ON is all-or-none (a task slot still 0, any
  foreign value or an unpublished row installs nothing); ON puts every copy
  and both wrappers in place, in order; OFF puts Nikon's values back exactly;
- fall-back: a changed byte in any span, in a fingerprint or in a property
  record refuses at once, copies nothing and installs nothing when ON;
- AF target: the result filter (through the copy's own stub) against
  Nikon's writer replaced by a recorder: first subject kept only when its
  center is inside the frame's L box, else "no subject"; Nikon's block is
  never written; every other case passes Nikon's block through;
- display: the notify wrapper marks the packet Auto-area only when
  WonderLantern's subject test passes, and always calls Nikon's handler;
- outline: the drawer wrapper, called as from 0x1043691C, appends the L
  outline red (palette 1) until focus is confirmed and green (2) after, with
  WonderLantern's geometry steps, only for that caller and only when the
  packet was marked; Nikon's drawer always runs first with the same five
  arguments and its non-zero result is returned untouched;
- a15's row in Nikon's Custom Settings list and its saved value A:\\Z7WAD.DAT.
No camera, no card.
"""
import argparse,hashlib,json,struct,sys,time,traceback,re
from pathlib import Path
import capstone
from capstone import arm
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R4,UC_ARM_REG_R5,
                               UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11,
                               UC_ARM_REG_PC,UC_ARM_REG_LR,UC_ARM_REG_SP)
sys.path.insert(0,str(Path(__file__).resolve().parent))
import gen_z7_wide_af_detect as gen

ROOT=Path(__file__).resolve().parents[1]
UPSTREAM=ROOT/'.private/upstream-wl-z7/repo/src/z7_extensions/features/wide_area_af_z7.S'
WAD_PATH='A:'+chr(92)+'Z7WAD.DAT'
SLV_PATH='A:'+chr(92)+'Z7SLV.DAT'
AREA,A4=0xa24f3d60,0xa24f1784
NOTIFY,NOTIFY_STOCK,EVENT,PACKET=0xa18b6108,0x1042b19b,0x4370001,0xa2367974
DRAW,DRAW_STOCK,DRAW_RETURN,DISPLAY=0xa181b998,0x10523c9d,0x10436a31,0xa181b7d8
WRITER=0x1016e18e
CS_OBJECT,CS_META,CS_CONTROLS,CS_MAPS,LABELS=0xa18367fc,0xa18719e8,0x112d6ae8,0x11307af4,0xa2019e78
A14,A15,D9,SLOT51,SLOT57=13,14,30,51,57
A13_ID,B1_ID=0x19c1,0x18b7
FIX=0xa3e00000           # frame, block, packet stand-ins (outside the camera map)
FRAME,BLOCK,OBJECT,RECORD=FIX,FIX+0x4000,FIX+0x8000,FIX+0xc000
ADAPTERS=('cv_submit_wide_roi','cv_wide_animal_stage','cv_wide_detection_window','cv_wide_video_window',
          'cv_keep_wide_subject','cv_route_wide_subject','af_validate_roi')


def record(s,magic=0x4457375a,version=1,check=None):
    c=(0x4457375a^(1<<8)^(s*0x9e3779b1))&0xffffffff if check is None else check
    return struct.pack('<4I',magic,version,s,c)


def parse_header():
    """The tables of wide_af_detect_spans.h, as the module compiles them."""
    text=(ROOT/'z7-native-modules/plugins/wide_af_detect_spans.h').read_text()
    defs={k:int(v,16 if v.startswith('0x') else 10) for k,v in re.findall(r'#define (WAD_\w+) (0x[0-9a-f]+|\d+)u',text)}
    def table(name):
        body=text[text.index(name):];body=body[body.index('{')+1:body.index('};')]
        return [int(x,0) for x in re.findall(r'0x[0-9a-f]+|\b\d+(?=u?\b)',re.sub(r'/\*.*?\*/','',body))]
    def rows(name,width):
        t=table(name);return [t[i:i+width] for i in range(0,len(t),width)]
    return dict(defs=defs,spans=rows('wad_spans[',4),escapes=rows('wad_escapes[',3),overlays=rows('wad_overlays[',2),
                slots=rows('wad_slots[',3),checks=rows('wad_checks[',3),adapters=bytes(table('wad_adapters[')))


def adapter_bodies(text):
    """Function bodies by label, comments and blank lines dropped."""
    text=re.sub(r'/\*.*?\*/','',text,flags=re.S)
    out,cur={},None
    for line in text.splitlines():
        line=line.split('@')[0].strip()
        if not line or line.startswith(('.global','.p2align','.thumb_func','.ltorg','.equ','.macro','.endm','.syntax','.thumb','.text')):continue
        m=re.match(r'^([A-Za-z_]\w*):$',line)
        if m:cur=m.group(1);out[cur]=[];continue
        if cur:out[cur].append(re.sub(r'\s+',' ',line))
    return out


def reference(h,base,ring_target):
    """The buffer the module must build, made here from the stock image."""
    d=h['defs'];buf=bytearray(d['WAD_BYTES'])
    for lo,n,_,dest in h['spans']:buf[dest:dest+n]=gen.rd(lo,n)
    for i,(at,target,kind) in enumerate(h['escapes']):
        stub=d['WAD_STUBS_AT']+8*i
        buf[stub:stub+8]=struct.pack('<HHI',0xf8df,0xf000,target)
        buf[at:at+4]=gen.thumb_branch(base+at,base+stub,kind==0,None if kind<2 else kind-2)
    for at,word in h['overlays']:buf[at:at+4]=struct.pack('<I',word)
    r=d['WAD_RING_STUB'];buf[r:r+8]=struct.pack('<HHI',0xf8df,0xf000,ring_target)
    a=d['WAD_ADAPTERS_AT'];buf[a:a+len(h['adapters'])]=h['adapters']
    return bytes(buf)


def tgt(ins):
    return gen.imm_target(ins)&0xffffffff


def static_checks(check,h,base,buf,observed):
    md=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_THUMB);md.detail=True
    d=h['defs']
    header=(ROOT/'z7-native-modules/plugins/wide_af_detect_spans.h').read_text()
    g=gen.generate()
    check('span-table-matches-stock-image',gen.emit(g)==header)
    check('span-hashes-match-stock-image',all(gen.fnv(gen.rd(lo,n))==h_ for lo,n,h_,_ in h['spans']))
    check('fingerprints-match-stock-image',all(gen.fnv(gen.rd(a,n))==v for a,n,v in h['checks']) and len(h['checks'])==26)
    ours=adapter_bodies((ROOT/'z7-native-modules/plugins/wide_af_detect_adapters.S').read_text())
    theirs=adapter_bodies(UPSTREAM.read_text(encoding='utf-8'))
    diff=[n for n in ADAPTERS if ours.get(n)!=theirs.get(n)]
    check('adapters-are-wonderlantern-source-line-for-line',not diff and all(ours.get(n) for n in ADAPTERS),dict(differ=diff))
    resumes={int(x,16)&~1 for n in ADAPTERS for l in ours[n] for x in re.findall(r'^resume 0x([0-9a-f]+)$',l)}
    observed['resumes']=sorted(hex(x) for x in resumes)
    # Every reachable instruction of every span: Nikon's, or same target via a stub, or an overlay.
    sites={s[1]:s[0] for s in gen.SITES};sites[gen.RING_SITE]='result filter'
    def copy_of(rom):
        for lo,n,_,dest in h['spans']:
            if lo<=rom<lo+n:return dest+rom-lo
    def rom_of(off):
        for lo,n,_,dest in h['spans']:
            if dest<=off<dest+n:return lo+off-dest
    bad,kinds=[],{'same':0,'stub':0,'overlay':0}
    for name,functions in gen.SPANS:
        code,data_at=gen.decode(functions)
        for a,ins in sorted(code.items()):
            o=copy_of(a)
            if a in sites:
                kinds['overlay']+=1;continue
            if a-2 in sites and code.get(a-2) is not None and code[a-2].size==2:continue   # second half of a 4-byte site
            if buf[o:o+ins.size]==gen.rd(a,ins.size):kinds['same']+=1;continue
            c=next(md.disasm(buf[o:o+4],base+o),None)
            if c is None or c.id not in (arm.ARM_INS_BL,arm.ARM_INS_B) or c.size!=4:bad.append(hex(a));continue
            stub=tgt(c)-base
            if not d['WAD_STUBS_AT']<=stub<d['WAD_RING_STUB'] or buf[stub:stub+4]!=struct.pack('<HH',0xf8df,0xf000):bad.append(hex(a));continue
            final=struct.unpack_from('<I',buf,stub+4)[0];orig=gen.imm_target(ins)
            want=orig if ins.id==arm.ARM_INS_BLX else orig|1
            same_kind=(ins.id in (arm.ARM_INS_BL,arm.ARM_INS_BLX))==(c.id==arm.ARM_INS_BL) and (ins.cc==c.cc or ins.id!=arm.ARM_INS_B)
            if final!=want or not same_kind:bad.append(hex(a));continue
            kinds['stub']+=1
        for a,n in data_at.items():
            o=copy_of(a)
            if buf[o:o+n]!=gen.rd(a,n):bad.append('data '+hex(a))
    observed['copy_instructions']=kinds
    check('copies-reach-only-nikon-code-or-same-targets-or-overlays',not bad and kinds['overlay']==7,dict(bad=bad[:10],kinds=kinds))
    unreached=[]
    for lo,n,_,dest in h['spans']:
        for k in range(n):
            if buf[dest+k]!=gen.rd(lo+k,1)[0]:
                o=dest+k
                if not any(at<=o<at+4 for at,*_ in h['escapes']) and not any(at<=o<at+4 for at,_ in h['overlays']):unreached.append(hex(lo+k))
    check('copies-differ-from-rom-only-at-rewritten-instructions',not unreached,dict(at=unreached[:8]))
    # Overlays reach their adapters; adapters resume exactly where WonderLantern resumes.
    lo_a,hi_a=d['WAD_ADAPTERS_AT'],d['WAD_ADAPTERS_AT']+d['WAD_ADAPTER_BYTES']
    reached={}
    for (at,_),(name,site,_) in zip(h['overlays'],gen.SITES):
        c=next(md.disasm(buf[at:at+4],base+at));t=tgt(c)-base
        reached[name]=(c.mnemonic,t)
    ring_at=h['overlays'][-1][0];c=next(md.disasm(buf[ring_at:ring_at+4],base+ring_at))
    check('six-site-overlays-branch-to-their-adapters',all(m=='b.w' and t==g['syms'][n]&~1 for n,(m,t) in reached.items()),
          dict(reached={n:(m,hex(t)) for n,(m,t) in reached.items()}))
    check('result-writer-call-goes-to-ring-stub',c.id==arm.ARM_INS_BL and tgt(c)-base==d['WAD_RING_STUB'] and
          copy_of(gen.RING_SITE)==ring_at)
    exits=set();inside=0
    for ins in md.disasm(buf[lo_a:hi_a],base+lo_a):
        if ins.id==arm.ARM_INS_B and ins.size==4:
            t=tgt(ins)-base
            if lo_a<=t<hi_a:inside+=1
            else:exits.add(rom_of(t))
    check('adapter-resumes-land-on-copies-of-wonderlantern-resume-addresses',exits==resumes and None not in exits,
          dict(exits=sorted(hex(x) for x in exits if x),resumes=sorted(hex(x) for x in resumes)))
    lits=set()
    for ins in md.disasm(buf[lo_a:hi_a],base+lo_a):
        lit=gen.pc_literal(ins)
        if lit is not None and lo_a<=lit-base<hi_a:lits.add(struct.unpack_from('<I',buf,lit-base)[0])
    want={0x10163abd,0x100731c1,0x101e9219,0x100b8dc7,0xa255b0c4}
    check('adapters-call-only-wonderlantern-helpers',want<=lits and all(x in want for x in lits),dict(lits=sorted(hex(x) for x in lits)))


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True,help='module host build directory (module-host.emulator.*)')
    p.add_argument('--module',type=Path,required=True,help='built --wide-af-detect module directory (Z7APP.BIN, module.json)')
    p.add_argument('--output',type=Path,required=True,help='result JSON (a new file under .private/)')
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    from audit_z7_pixel_nikon import NikonUnit,snapshot
    from audit_z7_lcd_shutter_sound import WAV,wav
    from audit_z7_lcd_grid_persistence import NEW,v3record
    from audit_z7_settings_files import PATHS
    from audit_z7_vr_move import SLOT,BUSY
    from build_z7_module_host import STATE
    from audit_z7_lv_boost import LVB_PATH,u32s
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert m['configuration'].get('wide_af_detect') and m['configuration'].get('trap_a14'),'not a --wide-af-detect build'
    results=[];observed={}
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=hex)),flush=True)
    hd=parse_header();D=hd['defs']

    class WadUnit(NikonUnit):
        """Nikon's result writer, notify handler, drawer and outline helpers recorded."""
        def __init__(self,*x,**k):
            super().__init__(*x,**k);self.rec=[];self.drawer_result=0;self.clip_result=0x77;self.geometry=(40,30)
        def regs(self,u):return [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        def hook(self,u,address,size,context):
            if address==WRITER:
                r=self.regs(u);self.rec.append(('writer',r,bytes(u.mem_read(r[0],0x610))));self.ret(0);return
            if address==NOTIFY_STOCK&~1:
                r=self.regs(u);self.rec.append(('notify',r,bytes(u.mem_read(PACKET+0x44,1))[0]));self.ret(0);return
            if address==DRAW_STOCK&~1:
                r=self.regs(u);sp=u.reg_read(UC_ARM_REG_SP)
                self.rec.append(('drawer',r,struct.unpack('<I',bytes(u.mem_read(sp,4)))[0]));self.ret(self.drawer_result);return
            if address==0x10170a80:
                r=self.regs(u);u.mem_write(r[0],bytes(r[1]));self.rec.append(('memset',r));self.ret(0);return
            if address==0x10365542:
                r=self.regs(u);u.mem_write(r[0]+6,struct.pack('<2H',*self.geometry))
                self.rec.append(('geometry',r,bytes(u.mem_read(r[0],0x258))));self.ret(0);return
            if address==0x1048895a:
                r=self.regs(u);self.rec.append(('palette',r));self.ret(0x40|r[1]);return
            if address==0x104641f0:
                r=self.regs(u);self.rec.append(('clip',r,bytes(u.mem_read(r[0],0x258))));self.ret(self.clip_result);return
            if address==0x105245d4:
                r=self.regs(u);self.rec.append(('outline',r,bytes(u.mem_read(r[1],0x258))));self.ret(0);return
            super().hook(u,address,size,context)

    WadUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    f=WadUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
    f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    def ensure(addr,size):
        for page in range(addr&~0xffff,addr+size,0x10000):
            try:f.u.mem_read(page,4)
            except Exception:f.u.mem_map(page,0x10000)
    for addr,size in ((FIX,0x10000),(AREA,4),(A4,4),(PACKET,0x400),(0xa2558af4,4),(0xa261c75c,4),(0xa255b0c4,0x1000)):ensure(addr,size)
    slots_at_boot=[u32s(f,s,1)[0] for s,_,_ in hd['slots']]+[u32s(f,NOTIFY,1)[0],u32s(f,DRAW,1)[0]]
    native_cs=tuple(u32s(f,CS_OBJECT,11))
    assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
    f.extra_prefixes=tuple(f.extra_prefixes)+(LVB_PATH,SLV_PATH,WAD_PATH)
    B=f.base
    def skip_worker(u,address,size,context):f.ret(0)
    for name in ('z7_tl_worker','z7_rvp_worker'):
        f.u.hook_add(UC_HOOK_CODE,skip_worker,begin=B+(symbols[name]&~1),end=B+(symbols[name]&~1))
    faults=[]
    def unmapped(u,access,address,size,value,context):
        faults.append(dict(address=hex(address),pc=hex(u.reg_read(UC_ARM_REG_PC)),lr=hex(u.reg_read(UC_ARM_REG_LR))));return False
    f.u.hook_add(UC_HOOK_MEM_UNMAPPED,unmapped)
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,B),flush=True)
    def S(n):return B+symbols[n]
    def word(n):return f.read(S(n))
    def put(n,v):f.write(S(n),v)
    def w(addr,v):f.u.mem_write(addr,struct.pack('<I',v&0xffffffff))
    def rw(addr):return u32s(f,addr,1)[0]
    def tick(n=1):
        for _ in range(n):f.call(h['symbols']['z7_module_worker_tick'])
    code=S('wad_code')
    ref=reference(hd,code,S('z7_wad_ring')|1)
    loaded=bytes(f.u.mem_read(code,D['WAD_BYTES']))
    restore=snapshot(f)

    # 1. Static equivalence of the copies and the adapters.
    def static_group():
        static_checks(check,hd,code,ref,observed)
        check('module-buffer-equals-reference-copy',loaded==ref,
              dict(first=next((hex(i) for i in range(len(ref)) if loaded[i]!=ref[i]),None)))

    # 2. Load and install.
    stock=[s for s,_,_ in hd['slots']]
    def all_slots():return [rw(s) for s in stock]+[rw(NOTIFY),rw(DRAW)]
    STOCK=[v for _,v,_ in hd['slots']]+[NOTIFY_STOCK,DRAW_STOCK]
    OURS=[code+o+1 for _,_,o in hd['slots']]+[S('z7_wad_notify')|1,S('z7_wad_draw')|1]
    def registered():
        """Nikon's values as they are once the two tasks and the display have started."""
        for (s,v,_) in hd['slots']:w(s,v)
        w(NOTIFY,NOTIFY_STOCK);w(DRAW,DRAW_STOCK)
    def install_group():
        restore()
        check('prepared-at-load-state-1-nothing-refused',word('z7_wad_state')==1 and word('z7_wad_refused')==0,
              dict(state=word('z7_wad_state'),refused=word('z7_wad_refused')))
        check('no-slot-touched-at-load',all_slots()==slots_at_boot and S('wad_code') not in [x&~1 for x in all_slots()])
        check('menu-published-status-0',word('z7_wad_menu')==0 and word('z7_slv_menu')==0,dict(wad=word('z7_wad_menu')))
        check('value-off-at-load-no-file',word('z7_wad_on')==0)
        registered();tick(2)
        check('off-moves-nothing',all_slots()==STOCK and word('z7_wad_installed')==0)
        restore();put('z7_wad_on',1);tick(2)
        check('on-waits-while-slots-unregistered',all_slots()==slots_at_boot and word('z7_wad_installed')==0)
        registered();w(stock[-1],0);tick()
        check('on-waits-for-every-slot-all-or-none',all_slots()[:-3]==STOCK[:-3] and rw(stock[-1])==0 and word('z7_wad_installed')==0,
              dict(now=[hex(x) for x in all_slots()]))
        registered();order=[]
        def watch(u,access,address,size,value,context):order.append(address)
        from unicorn import UC_HOOK_MEM_WRITE
        hooks=[f.u.hook_add(UC_HOOK_MEM_WRITE,watch,begin=s,end=s+3) for s in stock+[NOTIFY,DRAW]]
        tick()
        for x in hooks:f.u.hook_del(x)
        now=all_slots()
        check('on-installs-every-copy-and-both-wrappers',now==OURS and word('z7_wad_installed')==len(OURS),
              dict(now=[hex(x) for x in now],want=[hex(x) for x in OURS]))
        firsts=[a for i,a in enumerate(order) if a not in order[:i]]
        check('install-order-filter-then-display-then-detection',firsts[:3]==[stock[-1],NOTIFY,DRAW] and set(firsts)==set(stock+[NOTIFY,DRAW]),
              dict(order=[hex(x) for x in firsts]))
        tick(3);check('installs-once-steady',all_slots()==OURS)
        put('z7_wad_on',0);order.clear()
        hooks=[f.u.hook_add(UC_HOOK_MEM_WRITE,watch,begin=s,end=s+3) for s in stock+[NOTIFY,DRAW]]
        tick()
        for x in hooks:f.u.hook_del(x)
        firsts=[a for i,a in enumerate(order) if a not in order[:i]]
        check('off-restores-every-nikon-value',all_slots()==STOCK and word('z7_wad_installed')==0)
        check('uninstall-order-detection-first-filter-last',firsts[-1:]==[stock[-1]] and firsts[-3:-1]==[DRAW,NOTIFY],dict(order=[hex(x) for x in firsts]))
        for k,(s,label) in enumerate(((stock[3],'video'),(stock[-1],'subject'),(NOTIFY,'notify'),(DRAW,'drawer'))):
            restore();registered();w(s,0x10123457);put('z7_wad_on',1);tick(2)
            want=list(STOCK);want[(stock+[NOTIFY,DRAW]).index(s)]=0x10123457
            check('foreign-%s-slot-installs-nothing'%label,all_slots()==want and word('z7_wad_installed')==0 and word('z7_wad_foreign')==1)
        restore();registered();put('z7_wad_on',1);tick();w(stock[5],0x10123457);tick()
        want=list(STOCK);want[5]=0x10123457
        check('foreign-value-after-install-puts-nikon-back',all_slots()==want and word('z7_wad_installed')==0)
        restore();registered();put('z7_wad_menu',21);put('z7_wad_on',1);tick(2)
        check('unpublished-row-installs-nothing',all_slots()==STOCK)

    # 3. Fall-back on a fingerprint mismatch.
    def fallback_group():
        cases=[('span-frontend-site',0x10073cfe,1),('span-video-site',0x100b734a,2),('span-window-site',0x100b8f12,3),
               ('span-subject-site',0x100bb242,4),('span-subject-writer-call',0x100bac6e,4)]
        for i,(a_,n,_) in enumerate(hd['checks']):cases.append(('fingerprint-%x'%a_,a_+n//2,None))
        def first(addr):
            for k,(lo,n,_,_) in enumerate(hd['spans']):
                if lo<=addr<lo+n:return k+1
            return next(5+i for i,(c,n,_) in enumerate(hd['checks']) if c<=addr<c+n)
        for name,addr,want in cases:
            want=first(addr) if want is None else want
            restore();f.u.mem_write(code,bytes(D['WAD_BYTES']));put('z7_wad_state',0);put('z7_wad_refused',0)
            old=bytes(f.u.mem_read(addr,1));f.u.mem_write(addr,bytes([old[0]^0x40]))
            registered();put('z7_wad_on',1);f.call(S('z7_wad_prepare'));f.call(S('z7_wad_apply'))
            ok=word('z7_wad_state')==2 and word('z7_wad_refused')==want and all_slots()==STOCK and \
               bytes(f.u.mem_read(code,D['WAD_BYTES']))==bytes(D['WAD_BYTES'])
            check('refused-%s-copies-and-installs-nothing'%name,ok,dict(state=word('z7_wad_state'),refused=word('z7_wad_refused'),want=want))
            f.u.mem_write(addr,old)
        check('fallback-covers-4-spans-and-26-fingerprints',len(cases)==5+26)

    # 4. The result filter, entered through the copy's own stub.
    def block(status=0,kind=1,count=2,rect=(140,140,160,160),second=(0,0,10,10)):
        b=bytearray(0x610)
        for i in range(0x610):b[i]=(i*7+3)&0xff
        b[0x20]=status;b[0x21]=kind;struct.pack_into('<I',b,0x2c,count)
        struct.pack_into('<4h',b,0x38,*rect);struct.pack_into('<4h',b,0x40,*second)
        return bytes(b)
    def frame(area=4,roi=(100,100,300,300)):
        f.u.mem_write(FRAME,bytes(0x2980));f.u.mem_write(FRAME+0x20,bytes([area]));f.u.mem_write(FRAME+0xe4,struct.pack('<4h',*roi))
    def ring(b,on=1,live=4,a4=1,area=4,roi=(100,100,300,300)):
        put('z7_wad_on',on);w(AREA,live);w(A4,a4);frame(area,roi);f.u.mem_write(BLOCK,b);f.rec=[]
        f.call(code+D['WAD_RING_STUB'],BLOCK,FRAME+0x2970)
        got=[r for r in f.rec if r[0]=='writer']
        assert len(got)==1,'writer not reached once'
        _,regs,data=got[0];return regs,data,bytes(f.u.mem_read(BLOCK,0x610))
    def ring_group():
        restore();registered();put('z7_wad_on',1);tick()
        b=block();regs,data,after=ring(b)
        want=bytearray(b);struct.pack_into('<I',want,0x2c,1)
        check('inside-subject-kept-as-the-only-subject',regs[0]==S('wad_result') and regs[1]==FRAME+0x2970 and data==bytes(want),dict(r0=hex(regs[0])))
        check('nikon-block-never-written',after==b)
        for name,kw in (('outside-left',dict(rect=(0,140,20,160))),('outside-below',dict(rect=(140,400,160,420))),
                        ('status-1',dict(status=1)),('status-2',dict(status=2)),('type-0',dict(kind=0)),('type-4',dict(kind=4)),
                        ('count-0',dict(count=0))):
            b=block(**kw);regs,data,after=ring(b)
            want=bytearray(b);want[0x20]=0;want[0x21]=0;struct.pack_into('<I',want,0x2c,0)
            check('no-subject-when-%s'%name,regs[0]==S('wad_result') and data==bytes(want) and after==b)
        for name,kw in (('invalid-roi',dict(roi=(300,100,100,300))),('empty-roi',dict(roi=(100,100,100,300)))):
            b=block();regs,data,after=ring(b,**kw)
            want=bytearray(b);want[0x20]=0;want[0x21]=0;struct.pack_into('<I',want,0x2c,0)
            check('no-subject-when-%s'%name,regs[0]==S('wad_result') and data==bytes(want))
        for name,rect in (('center-on-left-edge',(80,140,120,160)),('center-on-corner',(280,280,320,320)),
                          ('negative-coordinates',(-10,150,230,170))):
            b=block(rect=rect);regs,data,after=ring(b,roi=(100,100,300,300) if name!='negative-coordinates' else (-50,-50,300,300))
            check('kept-when-%s'%name,regs[0]==S('wad_result') and struct.unpack_from('<I',data,0x2c)[0]==1 and data[0x21]==1)
        b=block(kind=3);regs,data,_=ring(b,a4=3)
        check('animal-subject-kept',struct.unpack_from('<I',data,0x2c)[0]==1 and data[0x21]==3)
        for name,kw in (('off',dict(on=0)),('live-area-auto',dict(live=6)),('live-area-single',dict(live=1)),('a4-off',dict(a4=0)),
                        ('a4-4',dict(a4=4)),('frame-not-wide-l',dict(area=6))):
            b=block(rect=(0,140,20,160));regs,data,after=ring(b,**kw)
            check('passes-nikon-block-when-%s'%name,regs[0]==BLOCK and data==b)
        put('z7_wad_menu',21);b=block(rect=(0,140,20,160));regs,data,_=ring(b)
        check('passes-nikon-block-when-row-unpublished',regs[0]==BLOCK)
        observed['ring']=dict(kept=word('z7_wad_kept'),dropped=word('z7_wad_dropped'),results=word('z7_wad_results'))

    # 5. The display notify wrapper.
    def pkt(mode=4,a4=1,tracking=0,status=1,targets=1,subjects=1,space=(640,480),box=(10,10,50,50)):
        f.u.mem_write(PACKET,bytes(0x400))
        f.u.mem_write(PACKET+0x44,bytes([mode]));f.u.mem_write(PACKET+0x5c,bytes([a4]))
        f.u.mem_write(PACKET+0x55,bytes([tracking,status]))
        w(PACKET+0x328,targets);w(PACKET+0x348,subjects)
        f.u.mem_write(PACKET+0x9c,struct.pack('<2H',*space));f.u.mem_write(PACKET+0xa0,struct.pack('<4h',*box))
    def notify(event=EVENT,packet=PACKET,on=1,live=4,a4=1,packet_a4=None,**kw):
        put('z7_wad_on',on);w(AREA,live);w(A4,a4);pkt(a4=a4 if packet_a4 is None else packet_a4,**kw);f.rec=[]
        f.call(S('z7_wad_notify'),event,packet,0x1234,0x5678)
        got=[r for r in f.rec if r[0]=='notify']
        assert len(got)==1,'Nikon handler not reached once'
        return got[0][1],got[0][2],word('wad_showing')
    def notify_group():
        restore();registered();put('z7_wad_on',1);tick()
        regs,mode,showing=notify()
        check('subject-in-wide-l-marked-auto-area',mode==6 and showing==1 and regs==[EVENT,PACKET,0x1234,0x5678])
        for a4 in (2,3):
            _,mode,_=notify(a4=a4,status=a4)
            check('marked-for-a4-%d'%a4,mode==6)
        for name,kw in (('off',dict(on=0)),('packet-mode-auto',dict(mode=6)),('packet-mode-single',dict(mode=1)),
                        ('live-area-not-wide-l',dict(live=6)),('a4-off',dict(a4=0)),('a4-differs-from-packet',dict(a4=2,packet_a4=1)),
                        ('tracking',dict(tracking=1)),('status-0',dict(status=0)),('status-4',dict(status=4)),
                        ('two-targets',dict(targets=2)),('no-subject',dict(subjects=0)),('space-0-wide',dict(space=(0,480))),
                        ('space-0-high',dict(space=(640,0))),('box-flat',dict(box=(10,10,50,10))),('box-inverted',dict(box=(50,10,10,50)))):
            regs,mode,showing=notify(**kw)
            want=kw.get('mode',4)
            check('not-marked-when-%s'%name,mode==want and showing==0 and regs[:2]==[EVENT,PACKET])
        regs,mode,showing=notify(event=0x4370002)
        check('other-event-forwarded-untouched',regs[:2]==[0x4370002,PACKET] and mode==4)
        regs,mode,_=notify(packet=PACKET+0x10)
        check('other-packet-forwarded-untouched',regs[1]==PACKET+0x10 and mode==4)

    # 6. The drawer wrapper and the red/green L outline.
    def draw(lr=DRAW_RETURN,stock_result=0,showing=1,mode=6,kind=5,lines_count=3,on=1,green=None,lines_off=0x650,clip=0x77):
        put('z7_wad_on',on);w(AREA,4);w(A4,1);put('wad_showing',showing)
        pkt(mode=mode)
        if green=='both':f.u.mem_write(PACKET+0x4c,bytes([2]));w(PACKET+0x7c,1)
        elif green=='result-only':f.u.mem_write(PACKET+0x4c,bytes([2]));w(PACKET+0x7c,0)
        elif green=='valid-only':f.u.mem_write(PACKET+0x4c,bytes([1]));w(PACKET+0x7c,1)
        w(DISPLAY+0x6c,PACKET);w(DISPLAY+0x40,1)
        f.u.mem_write(OBJECT,bytes(0x800));f.u.mem_write(OBJECT+0x40c+0x1f8,struct.pack('<4I',0x11,0x22,0x33,0x44))
        f.u.mem_write(OBJECT+lines_off+0x18,struct.pack('<H',lines_count))
        f.u.mem_write(RECORD,bytes(16));f.u.mem_write(RECORD+4,bytes([kind]))
        f.drawer_result=stock_result;f.clip_result=clip;f.rec=[]
        u=f.u;sp=0x503f0000-0x40
        u.mem_write(sp,struct.pack('<I',0xa5a50001))
        guards={UC_ARM_REG_R4:0x51510004,UC_ARM_REG_R5:RECORD,UC_ARM_REG_R6:0x51510006,UC_ARM_REG_R7:OBJECT+lines_off,
                UC_ARM_REG_R8:0x51510008,UC_ARM_REG_R9:0x51510009,UC_ARM_REG_R10:0xa5a50001,UC_ARM_REG_R11:OBJECT+0x40c}
        for r,v in guards.items():u.reg_write(r,v)
        for r,v in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),(0xa181b994,OBJECT+0x40c,OBJECT+lines_off,0x21)):u.reg_write(r,v)
        u.reg_write(UC_ARM_REG_SP,sp);u.reg_write(UC_ARM_REG_LR,lr)
        stop=lr&~1
        u.emu_start(S('z7_wad_draw')|1,stop,timeout=10000000,count=1000000)
        assert u.reg_read(UC_ARM_REG_PC)==stop and u.reg_read(UC_ARM_REG_SP)==sp,'wrapper did not return cleanly'
        assert all(u.reg_read(r)==v for r,v in guards.items()),'wrapper changed a callee-saved register'
        result=u.reg_read(UC_ARM_REG_R0)
        drawer=[r for r in f.rec if r[0]=='drawer'];outline=[r for r in f.rec if r[0]=='outline']
        assert len(drawer)==1 and drawer[0][1]==[0xa181b994,OBJECT+0x40c,OBJECT+lines_off,0x21] and drawer[0][2]==0xa5a50001,'Nikon drawer arguments'
        return result,f.rec,outline
    def outline_group():
        restore();registered();put('z7_wad_on',1);tick()
        result,rec,outline=draw()
        names=[r[0] for r in rec]
        check('nikon-drawer-first-then-outline-steps',names==['drawer','memset','geometry','palette','clip','outline'],dict(names=names))
        check('returns-0-after-outline',result==0 and len(outline)==1)
        geo=next(r for r in rec if r[0]=='geometry')
        g0=geo[1][0];gb=geo[2]
        check('geometry-work-area-0x258-zeroed-type-4-flag-from-display',next(r for r in rec if r[0]=='memset')[1][:2]==[g0,0x258] and
              gb[4]==4 and gb[0x1d0]==1 and geo[1][1]==PACKET and geo[1][2]==0xa5a50001)
        pal=next(r for r in rec if r[0]=='palette')
        check('red-before-focus-palette-1-for-the-object',pal[1][:2]==[OBJECT,1])
        _,_,gl=outline[0][0],outline[0][1],outline[0][2]
        check('outline-record-size-palette-and-subject-bounds',struct.unpack_from('<2H',gl,4)==(40,30) and gl[8]==0x41 and
              struct.unpack_from('<4I',gl,0x1f8)==(0x11,0x22,0x33,0x44))
        clip=next(r for r in rec if r[0]=='clip')
        check('clip-one-rectangle-then-native-outline-into-retained-lines',clip[1][:2]==[g0,1] and
              outline[0][1]==[0x77,g0,OBJECT+0x650,OBJECT+0x650+0x18])
        for name,green,colour in (('focus-confirmed-green',"both",2),('result-2-but-not-valid-stays-red','result-only',1),
                                  ('valid-but-result-not-2-stays-red','valid-only',1)):
            _,rec,_=draw(green=green);pal=next(r for r in rec if r[0]=='palette')
            check(name,pal[1][1]==colour)
        check('outline-counters',word('z7_wad_outlines')>=4 and word('z7_wad_green')>=1)
        for name,kw in (('other-caller',dict(lr=0x10436a91)),('not-marked',dict(showing=0)),('packet-mode-wide-l',dict(mode=4)),
                        ('record-type-4',dict(kind=4)),('record-type-7',dict(kind=7)),('line-capacity-42',dict(lines_count=42)),
                        ('off',dict(on=0)),('lines-not-object-plus-0x650',dict(lines_off=0x654))):
            result,rec,outline=draw(**kw)
            check('no-outline-when-%s'%name,result==0 and not outline and [r[0] for r in rec]==['drawer'])
        result,rec,outline=draw(stock_result=2)
        check('nikon-non-zero-result-returned-untouched-no-outline',result==2 and not outline)
        f.geometry=(0,30);result,rec,outline=draw();f.geometry=(40,30)
        check('no-outline-when-geometry-empty',result==0 and not outline and 'palette' not in [r[0] for r in rec])
        result,rec,outline=draw(clip=0)
        check('no-outline-when-clip-returns-0',result==0 and not outline)

    # 7. The row and the saved value.
    def menu_group():
        restore()
        check('native-list-was-stock-before-load',native_cs[10]==CS_META and native_cs[4]==0x1066cb0c)
        meta_p=f.read(CS_OBJECT+40);meta=u32s(f,meta_p,7);native=u32s(f,CS_META,7)
        check('list-54-rows-51-nikon-plus-a14-a15-d9',meta_p==S('slv_meta') and meta[5]==0x00080036 and [meta[i] for i in (0,1,2,6)]==[native[i] for i in (0,1,2,6)],
              dict(rows=hex(meta[5])))
        rows=meta[5]&0xffff
        ctl=[u32s(f,meta[3]+28*i,7) for i in range(rows)];nat=[u32s(f,CS_CONTROLS+28*i,7) for i in range(51)]
        maps=u32s(f,meta[4],rows);nmaps=u32s(f,CS_MAPS,51)
        kept=[i for i in range(rows) if i not in (A14,A15,D9)]
        check('nikon-51-rows-kept-in-order-around-a14-a15-d9',[ctl[i] for i in kept]==nat and [maps[i] for i in kept]==list(nmaps))
        check('row-14-record-label-slot-51-a13-group',ctl[A15]==[SLOT51,0xffff,0xffff,nat[12][3],0x1a01,0,A13_ID],dict(row=ctl[A15]))
        check('a-group-ids-a13-a14-a15-b1',[c[6] for c in ctl[12:16]]==[A13_ID,A13_ID,A13_ID,B1_ID])
        check('a14-and-d9-rows-in-place',ctl[A14][0]==49 and maps[A14]==S('tfa_events') and ctl[D9][0]==48 and maps[D9]==S('slv_events'))
        ev=[u32s(f,maps[A15]+16*i,4) for i in range(40)];d9=[u32s(f,maps[D9]+16*i,4) for i in range(40)]
        end=next((i for i,e in enumerate(ev) if e[0]==0x2f2),None)
        acts=[e for e in ev[:end or 0] if e[0] in (0x239,0x252,0x25f)]
        same=end is not None and all(e==q for e,q in zip(ev[:end+1],d9) if e[0] not in (0x239,0x252,0x25f))
        check('row-14-events-d9-copy-3-activations-call-toggle',maps[A15]==S('wad_events') and len(acts)==3 and
              all(e[1]==S('wad_toggle')|1 and e[3]==0x3a0 for e in acts) and same)
        check('label-slots-51-and-57-untouched-until-the-list-paints',not f.read(LABELS+SLOT51*12) and not f.read(LABELS+SLOT57*12))
        registered()
        act=acts[0][1] if acts else S('wad_toggle')|1
        f.call(act);on1=word('z7_wad_on');s1=all_slots();f.call(act);on2=word('z7_wad_on');s2=all_slots()
        check('ok-toggles-on-and-installs-then-off-and-restores',(on1,on2)==(1,0) and s1==OURS and s2==STOCK and word('z7_wad_toggles')==2)
    def file_group():
        def boot(data):
            assert restore() is f
            f.sound_files.pop(WAD_PATH,None)
            if data is not None:f.sound_files[WAD_PATH]=data
            tick()
        boot(record(1))
        check('file-on-loads-on',word('z7_wad_on')==1 and word('z7_wad_loaded')==1)
        registered();tick();check('file-on-installs-once-slots-registered',all_slots()==OURS)
        tick(6);check('file-on-not-rewritten',word('z7_wad_saves')==0 and f.sound_files[WAD_PATH]==record(1))
        boot(record(0));check('file-off-loads-off',word('z7_wad_on')==0 and word('z7_wad_loaded')==1)
        boot(None);tick(6)
        check('no-file-off-and-nothing-written',word('z7_wad_on')==0 and word('z7_wad_loaded')==2 and WAD_PATH not in f.sound_files)
        for name,data in (('bad-check',record(1,check=0)),('bad-magic',record(1,magic=0x4e53375a)),('version-2',record(1,version=2)),
                          ('value-2',record(2)),('short',record(1)[:12]),('long',record(1)+bytes(4))):
            boot(data)
            check('damaged-file-%s-stays-off'%name,word('z7_wad_on')==0 and word('z7_wad_loaded')==2)
        boot(None);put('z7_wad_on',1);tick(3)
        check('toggle-not-saved-before-two-quiet-ticks',WAD_PATH not in f.sound_files and word('z7_wad_saves')==0)
        tick();check('toggle-saved-on-fourth-tick-16-byte-record',f.sound_files.get(WAD_PATH)==record(1) and word('z7_wad_saves')==1)
        put('z7_wad_on',0);tick(1);put('z7_wad_on',1);tick(6)
        check('back-to-saved-value-no-write',word('z7_wad_saves')==1 and f.sound_files[WAD_PATH]==record(1))
        check('no-save-errors',word('z7_wad_errors')==0)
        check('starlight-file-not-written-by-a15',SLV_PATH not in f.sound_files)

    for name,fn in (('static',static_group),('install',install_group),('fallback',fallback_group),('ring',ring_group),
                    ('notify',notify_group),('outline',outline_group),('menu',menu_group),('file',file_group)):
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
