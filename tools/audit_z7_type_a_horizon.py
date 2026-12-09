"""Display styles (WonderLantern Type A horizon, compact histogram): offline audit (MIT).

Loads a --type-a-horizon / --compact-histogram module in the same fixture as
audit_z7_focal_display (NikonUnit: original-Z7 host loader, compiled module)
and checks, with Nikon's display services answered by stand-ins (attitude
0x104070DE/E2, SYNC, PUBLISH, DIRTY, SIZE, CPU_BUFFER, fill 0x102F14C2, hide
0x102F14F8, scale 0x103EA09E, Nikon's two painters):

- the firmware fingerprints match stock MAIN C 3.80 and a changed byte turns
  each style off (no slot, rectangle or painter is ever touched then);
- Type A horizon, LCD and EVF: the module's canvas is pixel-identical to
  WonderLantern's own renderer (display_type_a_z7.c at 2f61604, compiled
  here, linked at a scratch address) after every step of an attitude walk
  over a canvas with HUD pixels; the HUD is never overwritten or erased;
  the level hides pointing straight up/down (with the 55/60 degree latch);
  an unchanged attitude publishes nothing; a repaint that removed strokes is
  redrawn; off page 3, external output, movie EVF and a foreign widget fall
  back as designed; switching to Nikon's style restores 0x104663A3 and
  erases the level;
- compact histogram: the exact fill list of WonderLantern's
  install_monitor_layout (liveview_dual.py) for random bins, scale 0 and
  hidden; the RAM rectangle switch and Nikon's hide before it; EVF stays
  Nikon's; switching back restores rectangle and painter;
- Display settings rows: labels, Z7/Z8 values, OK toggles, and the saved
  record A:\\Z7DSTY.DAT (load good/missing/damaged, save after quiet ticks);
- cost per paint: instructions executed in the painter and canvas words read,
  for this module, WonderLantern v2.1 (2f61604, body firmware) and v2.0
  (10e2142, the card version that lagged), on the same attitude walk.

Writes result JSON and PNG renders of the unicorn canvases. No camera, no card.
"""
import argparse,hashlib,json,random,struct,subprocess,sys,time,zlib,os,tempfile
import numpy as np
from pathlib import Path
from audit_z7_pixel_nikon import NikonUnit,snapshot
from audit_z7_lcd_shutter_sound import WAV,wav
from audit_z7_lcd_grid_persistence import NEW,OBJECT,v3record
from audit_z7_settings_files import PATHS
from audit_z7_vr_move import SLOT,BUSY
from build_z7_module_host import STATE,ZIG
from unicorn import UC_HOOK_MEM_READ,UC_HOOK_MEM_UNMAPPED,UC_HOOK_CODE,UC_HOOK_BLOCK
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
THUMB=Cs(CS_ARCH_ARM,CS_MODE_THUMB)  # module level: fixture snapshots copy instance attributes
LIVE_HOOK={}  # current per-instruction hook handle by unicorn instance (snapshots would restore a stale one)
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_PC

ROOT=Path(__file__).resolve().parents[1]
DS_PATH='A:'+chr(92)+'Z7DSTY.DAT'
MODE,OUTPUT,DISP,CONTROLLER,MOVIE,LCD_BUFFER=0xa18293e4,0xa18237c6,0xa201d65a,0xa18293e8,0xa24e1e00,0xa1821374
CH_CONTROL,CH_RECT,CH_PARENT,CH_BINS=0xa18273d4,0xa18273de,0xa201e3b4,0xa201df88
STOCK_H,STOCK_G,DEFAULT_G=0x104663a3,0x102f1545,0x10433913
NAT=dict(pose=0x104070de,direction=0x104070e2,sync=0x103fa746,publish=0x103fcb46,dirty=0x103fb302,size=0x103fa36a,
         cpu=0x101e3dde,stock_h=0x104663a2,stock_g=0x102f1544,fill=0x102f14c2,hide=0x102f14f8,scale=0x103ea09e,
         nikon_clear=0x10465c34)
SCRATCH=0xa3e00000; CTRL,HW,SIZE_PTR=SCRATCH,SCRATCH+0x400,SCRATCH+0xf000
CANVAS=dict(lcd_ours=0x70000000,lcd_wl=0x70200000,lcd_v20=0x70400000,evf_ours=0x70800000,evf_wl=0x70e00000)
HANDLE={k:0xb0000000+0x100000*i for i,k in enumerate(CANVAS)}
WL=dict(v21=(0x58000000,['Z7_HORIZON_ONLY','Z7_EVF_HISTORY=0x58f00000']),v20=(0x58100000,['Z7_HORIZON_ONLY']))
UPSTREAM=ROOT/'.private/upstream-wl-z7/repo'
COMPACT=(466,254,628,336);STOCK_BOUNDS=(475,269,675,370)


def png(path,w,h,rgba):
    raw=b''.join(b'\0'+rgba[y*w*4:(y+1)*w*4] for y in range(h))
    def chunk(t,d):return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
    path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(raw,6))+chunk(b'IEND',b''))


def compile_wl(commit,address,defines,out):
    """WonderLantern's renderer at commit, linked at address (their own layout)."""
    src=subprocess.run(['git','-C',str(UPSTREAM),'show',commit+':src/z7_extensions/features/display_type_a_z7.c'],
                       check=True,capture_output=True).stdout
    env=os.environ.copy();env['ZIG_GLOBAL_CACHE_DIR']=str(ROOT/'.private/toolchain/zig-cache')
    with tempfile.TemporaryDirectory(dir=ROOT/'.private/tmp') as d:
        d=Path(d);c,o,ld,img=d/'h.c',d/'h.o',d/'h.ld',d/'h.bin';c.write_bytes(src);env['ZIG_LOCAL_CACHE_DIR']=str(d/'zc')
        ld.write_text('ENTRY(paint_horizon)\nSECTIONS {\n . = %#x;\n .entries : { LONG(paint_horizon & ~1); LONG(clear_horizon & ~1); }\n'
                      ' .text : { *(.text.paint) . = ALIGN(4); *(.text.clear) . = ALIGN(4); *(.text*) }\n .rodata : { *(.rodata*) }\n'
                      ' .data : { *(.data*) *(.bss*) }\n /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.ARM.attributes*) }\n}\n'%address)
        subprocess.run([str(ZIG.resolve()),'cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a15','-mfloat-abi=soft','-Os',
                        '-ffreestanding','-fno-builtin',*['-D'+x for x in defines],'-c',str(c),'-o',str(o)],check=True,env=env)
        subprocess.run([str(ZIG.resolve()),'ld.lld','-T',str(ld),'--oformat=binary',str(o),'-o',str(img)],check=True,env=env)
        data=img.read_bytes()
    out.write_bytes(data);return data


class StyleUnit(NikonUnit):
    def __init__(self,*a,**k):
        super().__init__(*a,**k)
        self.stubs_on=False;self.ranges={};self.counting=None;self.count=0;self.reads=0
        self.pose=(0,0,0);self.direction_value=0;self.scale_value=0
        self.publishes=[];self.dirties=[];self.syncs=0;self.stock_h=[];self.stock_g=[];self.fills=[];self.hides=[]
        self.nikon_clears=0
        self.canvas_of={}
        for page in (SCRATCH,0x58000000,0x58100000,0x58f00000):self.ensure(page,0x10000)
        for name,addr in CANVAS.items():
            self.u.mem_map(addr,0x600000 if name.startswith('evf') else 0x200000)
            self.canvas_of[HANDLE[name]]=addr
        for addr in (MODE,OUTPUT,DISP,MOVIE,LCD_BUFFER,CH_CONTROL,CH_BINS,CH_PARENT):self.ensure(addr&~0xffff,0x10000)
        self.u.hook_add(UC_HOOK_MEM_READ,self.on_read,begin=0x70000000,end=0x713fffff)
        self.fast_hooks=[];self.block_cache={}
        self.stub={NAT['pose']:self.s_pose,NAT['direction']:lambda u:self.ret(self.direction_value),
                   NAT['sync']:self.s_sync,NAT['publish']:self.s_publish,NAT['dirty']:self.s_dirty,
                   NAT['size']:lambda u:self.ret(SIZE_PTR),NAT['cpu']:lambda u:self.ret(self.canvas_of.get(u.reg_read(UC_ARM_REG_R0),0)),
                   NAT['stock_h']:self.s_stock_h,NAT['stock_g']:self.s_stock_g,NAT['fill']:self.s_fill,NAT['hide']:self.s_hide,
                   NAT['scale']:lambda u:self.ret(self.scale_value if u.reg_read(UC_ARM_REG_R0)==3 else 0),
                   NAT['nikon_clear']:self.s_nikon_clear}
    def fast_begin(self):
        """Painter calls only: hook the stand-in addresses alone and count executed
        instructions per basic block (capstone-decoded once), instead of the base
        fixture's per-instruction hook. Same instructions, about 50x faster."""
        self.u.hook_del(LIVE_HOOK.setdefault(id(self.u),self.native_code_hook))
        self.fast_hooks=[self.u.hook_add(UC_HOOK_CODE,self.hook,begin=a,end=a) for a in sorted(set(NAT.values()))]
        if self.counting:
            lo,hi=self.ranges[self.counting]
            self.fast_hooks.append(self.u.hook_add(UC_HOOK_BLOCK,self.on_block,begin=lo,end=hi-1))
    def fast_end(self):
        for handle in self.fast_hooks:self.u.hook_del(handle)
        self.fast_hooks=[];self.native_code_hook=LIVE_HOOK[id(self.u)]=self.u.hook_add(UC_HOOK_CODE,self.hook)
    def on_block(self,u,address,size,data):
        n=self.block_cache.get((address,size))
        if n is None:
            n=self.block_cache[(address,size)]=sum(1 for _ in THUMB.disasm_lite(bytes(u.mem_read(address,size)),address))
        self.count+=n
    def ensure(self,page,size):
        try:self.u.mem_read(page,4)
        except Exception:self.u.mem_map(page,size)
    def on_read(self,u,access,address,size,value,data):
        if self.counting:self.reads+=1
    def hook(self,u,address,size,context):
        if self.stubs_on:
            fn=self.stub.get(address)
            if fn:fn(u);return
        super().hook(u,address,size,context)
    def s_pose(self,u):u.mem_write(u.reg_read(UC_ARM_REG_R0),struct.pack('<3i',*self.pose));self.ret(0)
    def s_sync(self,u):self.syncs+=1;self.ret(0)
    def s_nikon_clear(self,u):self.nikon_clears+=1;self.ret(0)
    def s_publish(self,u):self.publishes.append(u.reg_read(UC_ARM_REG_R0));self.ret(0)
    def s_dirty(self,u):self.dirties.append((u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)));self.ret(0)
    def s_stock_h(self,u):self.stock_h.append(u.reg_read(UC_ARM_REG_R0));self.ret(1)
    def s_stock_g(self,u):self.stock_g.append(u.reg_read(UC_ARM_REG_R0));self.ret(1)
    def s_fill(self,u):
        self.fills.append((struct.unpack('<4h',bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0),8))),u.reg_read(UC_ARM_REG_R1)));self.ret(0)
    def s_hide(self,u):self.hides.append(tuple(u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2)));self.ret(0)
    def clear_log(self):
        self.publishes.clear();self.dirties.clear();self.syncs=0;self.stock_h.clear();self.stock_g.clear();self.fills.clear();self.hides.clear()
        self.nikon_clears=0


def expected_compact(bins,scale):
    """WonderLantern install_monitor_layout (liveview_dual.py, 2f61604), as fills."""
    left,top,right,bottom=COMPACT;w,h=right-left,bottom-top;inner=h-2;cols=(w-2)//2;step=(w-2)//4
    out=[((left,top,w,h),0x2ed)]+[((left+1+step*i,top,1,h),0x2d3) for i in (1,2,3)]
    if scale:
        p=0
        for c in range(cols):
            end=((c+1)<<8)//cols;peak=0
            while p<end:peak=max(peak,bins[p]);p+=1
            if not peak:continue
            v=peak*inner//scale;v=max(v,1);v=min(v,inner)
            out.append(((left+1+2*c,bottom-1-v,2,v),1))
    return out+[((left,top,w,1),0x2d3),((left,bottom-1,w,1),0x2d3),((left,top+1,1,inner),0x2d3),((right-1,top+1,1,inner),0x2d3)]


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True,help='module host build directory (module-host.emulator.*)')
    p.add_argument('--module',type=Path,required=True,help='built display-styles module directory (Z7APP.BIN, module.json)')
    p.add_argument('--output',type=Path,required=True,help='new result directory under .private/')
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.mkdir(parents=True)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    cfg=m['configuration'];horizon,histogram=bool(cfg.get('type_a_horizon')),bool(cfg.get('compact_histogram'))
    assert horizon or histogram,'not a display-styles build'
    results=[];costs={}
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=str)[:600]),flush=True)

    wl={k:compile_wl({'v21':'2f61604','v20':'10e2142'}[k],addr,defs,out/('wl-%s.bin'%k)) for k,(addr,defs) in WL.items()}
    StyleUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    f=StyleUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
    f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    f.extra_prefixes=tuple(f.extra_prefixes)+(DS_PATH,)
    assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
    f.base=B=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=B+symbols['z7_vm_reply'];f.called_addr=B+symbols['z7_vm_d2_called']
    f.setup(B,symbols);f.write(B+symbols['sm_lcd_rows_ready'],1)
    for k,(addr,_) in WL.items():f.u.mem_write(addr,wl[k])
    f.ranges=dict(ours=(B,B+m['image_bytes']),v21=(WL['v21'][0],WL['v21'][0]+len(wl['v21'])),v20=(WL['v20'][0],WL['v20'][0]+len(wl['v20'])))
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,B),flush=True)
    S=lambda n:B+symbols[n]
    word=lambda n:f.read(S(n))
    def w32(a,v):f.u.mem_write(a,struct.pack('<I',v&0xffffffff))
    def w8(a,v):f.u.mem_write(a,bytes([v]))
    def r32(a):return struct.unpack('<I',bytes(f.u.mem_read(a,4)))[0]

    # 0. Load: fingerprints, no file -> Nikon's styles.
    built=(1 if horizon else 0)|(2 if histogram else 0)
    check('fingerprints-match-stock-main',word('z7_ds_available')==built,dict(available=word('z7_ds_available'),built=built))
    check('no-file-loads-nikon-styles',word('z7_ds_style')==0 and word('z7_ds_loaded')==2)
    restore=snapshot(f)

    def scene(output=0,page=3,movie=0,canvas='lcd_ours',style=None):
        w8(MODE,{0:1,1:2,2:3}[output]);w8(OUTPUT,output);w8(DISP,page);w32(MOVIE,movie)
        f.u.mem_write(SIZE_PTR,struct.pack('<2H',*{0:(720,480),1:(960,540),2:(1280,960)}[output]))
        w32(LCD_BUFFER,HANDLE[canvas])
        if style is not None:f.write(S('z7_ds_style'),style)
    def widgets(slot_h=STOCK_H,slot_g=STOCK_G,visible=1):
        f.u.mem_write(CTRL,bytes(0x120));w32(CONTROLLER,CTRL);w32(CTRL+0x4c,slot_h)
        f.u.mem_write(HW,bytes(0x120));w32(CH_CONTROL+0x24,HW);w32(HW+0x48,CH_PARENT);w32(HW+0x4c,slot_g);w32(HW+0x28,visible)
    def before_paint():
        f.stubs_on=True
        try:f.call(h['symbols']['z7_display_before_paint'])
        finally:f.stubs_on=False
    def run(entry,*args,count=None):
        f.stubs_on=True;f.counting=count;f.count=0;f.reads=0;f.fast_begin()
        try:r=f.call(entry,*args)
        finally:f.fast_end();f.stubs_on=False;f.counting=None
        return r
    def canvas(name,w=720,h_=480):return bytes(f.u.mem_read(CANVAS[name],w*h_*4))
    TAGS={0x1a000001,0x66000001,0x992b2b2a,0xfe00ff00,0xfeffffff}
    def tagged(data):
        return int(np.isin(np.frombuffer(data,'<u4'),list(TAGS)).sum())
    def hud(name,w,hgt):
        """Opaque and translucent HUD pieces across the level's strokes."""
        buf=bytearray(w*hgt*4);ox,oy=(w-720)//2,(hgt-480)//2
        for (x0,y0,x1,y1,c) in ((100,100,200,140,0xff303030),(352,60,368,150,0xff2020c0),(500,232,560,246,0xc0ffffff),
                                (290,200,330,280,0x40000000),(0,236,40,244,0xff00a0ff),(200,300,230,330,0x01000000)):
            for y in range(y0+oy,y1+oy):buf[(y*w+x0+ox)*4:(y*w+x1+ox)*4]=struct.pack('<I',c)*(x1-x0)
        return bytes(buf)
    def deg(d):return int(round(d*65536))%(360*65536)

    if horizon:
      try:
        # 1. Install / restore of the controller paint slot.
        restore();widgets();scene(style=0);before_paint()
        check('h-nikon-style-leaves-stock-slot',r32(CTRL+0x4c)==STOCK_H and word('z7_tah_installs')==0)
        scene(style=1);before_paint()
        ours=S('tah_paint')|1
        check('h-type-a-installs-module-painter',r32(CTRL+0x4c)==ours and word('z7_tah_installs')==1)
        w32(CTRL+0x4c,0x10433913);before_paint()
        check('h-foreign-slot-never-replaced',r32(CTRL+0x4c)==0x10433913);w32(CTRL+0x4c,ours)

        # 2. Attitude walk: module vs WonderLantern v2.1 on identical HUD canvases (LCD, EVF).
        walk=[('level',0,0,0),('roll10-pitch5',10,5,0),('same',10,5,0),('roll45-pitch20',45,20,0),('roll330-pitch-10',330,350,0),
              ('roll90',90,0,0),('rounding-359.6',359.6,0.4,0),('portrait-dir1',12,8,1),('pitch57-latched',5,57,0),
              ('pitch65-straight-up',5,65,0),('pitch58-stays-hidden',5,58,0),('pitch-down-300',5,300,0),('pitch50-back',5,50,0),
              ('roll180-pitch180',180,180,0),('roll-1.4',358.6,1,0)]
        for out_name,output,w,hgt in (('lcd',0,720,480),('evf',2,1280,960)):
            restore();widgets(slot_h=S('tah_paint')|1)
            base=hud(out_name,w,hgt)
            for k in ('ours','wl'):f.u.mem_write(CANVAS[out_name+'_'+k],base)
            if out_name=='lcd':f.u.mem_write(CANVAS['lcd_v20'],base)
            f.u.mem_write(0x58f00000,bytes(64))
            # The first image word is paint_horizon's absolute address (linked at WL[k][0]).
            steps=[];wl_entry=struct.unpack('<I',wl['v21'][:4])[0]
            v20_entry=struct.unpack('<I',wl['v20'][:4])[0]
            hud_px=np.flatnonzero(np.frombuffer(base,'<u4'))
            for name,roll,pitch,direction in walk:
                f.pose=(deg(roll),deg(pitch),deg(pitch));f.direction_value=direction
                if direction:f.pose=(deg(roll),deg(999 % 360),deg(pitch))
                scene(output,canvas=out_name+'_ours',style=1);f.clear_log()
                run(S('tah_paint'),CTRL,0,0,0,count='ours');c_ours,r_ours,pub_ours=f.count,f.reads,list(f.publishes)
                nikon_clears=f.nikon_clears
                skips=word('z7_tah_skips')
                scene(output,canvas=out_name+'_wl',style=1);f.clear_log()
                run(wl_entry,CTRL,count='v21');c_wl,r_wl=f.count,f.reads
                row=dict(step=name,ours_instructions=c_ours,ours_canvas_reads=r_ours,ours_publishes=len(pub_ours),ours_nikon_clears=nikon_clears,
                         v21_instructions=c_wl,v21_canvas_reads=r_wl)
                if out_name=='lcd':
                    scene(output,canvas='lcd_v20',style=1);f.clear_log()
                    run(v20_entry,CTRL,count='v20');row.update(v20_instructions=f.count,v20_canvas_reads=f.reads)
                a_=canvas(out_name+'_ours',w,hgt);b_=canvas(out_name+'_wl',w,hgt)
                diff=int((np.frombuffer(a_,'<u4')!=np.frombuffer(b_,'<u4')).sum())
                row.update(pixels_differ_from_wl=diff,level_pixels=tagged(a_),skips=skips)
                steps.append(row)
                if name in ('level','roll10-pitch5','roll45-pitch20','pitch65-straight-up','roll-1.4'):
                    px=np.frombuffer(a_,np.uint8).reshape(-1,4);rgba=np.empty_like(px);rgba[:,0]=px[:,2];rgba[:,1]=px[:,1];rgba[:,2]=px[:,0];rgba[:,3]=255
                    rgba[px[:,3]==0]=(64,72,64,255)
                    png(out/('h-%s-%s.png'%(out_name,name)),w,hgt,rgba.tobytes())
            costs['horizon_'+out_name]=steps
            check('h-%s-pixel-identical-to-wonderlantern-every-step'%out_name,all(s['pixels_differ_from_wl']==0 for s in steps),
                  [(s['step'],s['pixels_differ_from_wl']) for s in steps if s['pixels_differ_from_wl']])
            final=canvas(out_name+'_ours',w,hgt)
            check('h-%s-hud-pixels-untouched'%out_name,bool((np.frombuffer(final,'<u4')[hud_px]==np.frombuffer(base,'<u4')[hud_px]).all()))
            by={s['step']:s for s in steps}
            check('h-%s-drawn-when-level'%out_name,by['level']['level_pixels']>1000 and by['level']['ours_publishes']==1)
            check('h-%s-unchanged-attitude-publishes-nothing'%out_name,by['same']['ours_publishes']==0 and by['same']['skips']==1)
            # Nikon's dial clear runs once before every redraw (it publishes itself) and never on a skip.
            check('h-%s-nikon-dial-cleared-before-each-redraw-only'%out_name,all(s['ours_nikon_clears']==s['ours_publishes'] for s in steps) and
                  by['same']['ours_nikon_clears']==0,[(s['step'],s['ours_nikon_clears'],s['ours_publishes']) for s in steps])
            check('h-%s-hidden-straight-up-and-latch'%out_name,by['pitch57-latched']['level_pixels']>0 and
                  by['pitch65-straight-up']['level_pixels']==0 and by['pitch58-stays-hidden']['level_pixels']==0 and
                  by['pitch50-back']['level_pixels']>0)
            check('h-%s-no-full-canvas-scan'%out_name,word('z7_tah_full_scans')==0 and
                  max(s['ours_canvas_reads'] for s in steps)<20000,dict(reads=[s['ours_canvas_reads'] for s in steps]))
            # A repaint that wiped strokes (same attitude) is redrawn.
            f.pose=(deg(10),deg(5),deg(5));f.direction_value=0
            scene(output,canvas=out_name+'_ours',style=1);run(S('tah_paint'),CTRL,0,0,0)
            whole=canvas(out_name+'_ours',w,hgt);px=bytearray(whole);ox,oy=(w-720)//2,(hgt-480)//2;wiped=0
            for x in range(560,700):
                for y in range(140,340):
                    i=((y+oy)*w+x+ox)*4
                    if struct.unpack('<I',px[i:i+4])[0] in TAGS:px[i:i+4]=bytes(4);wiped+=1
            f.u.mem_write(CANVAS[out_name+'_ours'],bytes(px));f.clear_log();s0=word('z7_tah_skips')
            run(S('tah_paint'),CTRL,0,0,0)
            check('h-%s-wiped-strokes-redrawn'%out_name,wiped>100 and word('z7_tah_skips')==s0 and f.publishes==[0] and
                  canvas(out_name+'_ours',w,hgt)==whole,dict(wiped=wiped,skips=word('z7_tah_skips')-s0,pub=f.publishes))
            # Off page 3: Nikon is not called, nothing is drawn; before-paint erases the level.
            scene(output,page=0,canvas=out_name+'_ours',style=1);f.clear_log()
            r=run(S('tah_paint'),CTRL,0,0,0)
            check('h-%s-off-page-returns-without-drawing'%out_name,r==1 and not f.stock_h and not f.publishes and f.dirties==[(CTRL,0)])
            before_paint()
            after=canvas(out_name+'_ours',w,hgt)
            check('h-%s-before-paint-erases-off-page'%out_name,tagged(after)==0 and f.publishes==[0] and
                  bool((np.frombuffer(after,'<u4')[hud_px]==np.frombuffer(base,'<u4')[hud_px]).all()),dict(tagged=tagged(after),pub=f.publishes))
        # 3. Fallbacks to Nikon's painter.
        restore();widgets(slot_h=S('tah_paint')|1)
        f.u.mem_write(CANVAS['lcd_ours'],bytes(720*480*4));f.pose=(deg(10),deg(5),deg(5))
        for name,kw,widget in (('external-output',dict(output=1),CTRL),('movie-evf',dict(output=2,movie=1),CTRL),
                               ('foreign-widget-on-lcd',dict(output=0),CTRL+0x200),('nikon-style',dict(output=0,style=0),CTRL)):
            kw.setdefault('style',1);scene(canvas='lcd_ours' if kw['output']!=2 else 'evf_ours',**kw);f.clear_log()
            r=run(S('tah_paint'),widget,0,0,0)
            check('h-falls-back-to-nikon-'+name,r==1 and f.stock_h==[widget] and not f.publishes)
        # 4. Switching to Nikon's style restores the slot and erases the level.
        restore();widgets(slot_h=S('tah_paint')|1);f.u.mem_write(CANVAS['lcd_ours'],bytes(720*480*4))
        scene(style=1);f.pose=(deg(20),deg(10),deg(10));run(S('tah_paint'),CTRL,0,0,0)
        drawn=tagged(canvas('lcd_ours'));scene(style=0);f.clear_log();before_paint()
        check('h-nikon-style-restores-0x104663a3-and-erases',drawn>1000 and r32(CTRL+0x4c)==STOCK_H and
              tagged(canvas('lcd_ours'))==0 and f.publishes==[0] and word('z7_tah_restores')==1)
        # 5. Fingerprint mismatch: nothing installed, painter defers to Nikon.
        restore();widgets();original=bytes(f.u.mem_read(0x104663b0,1));f.u.mem_write(0x104663b0,bytes([original[0]^1]))
        f.write(S('z7_tah_status'),0);scene(style=1);before_paint()
        check('h-fingerprint-mismatch-no-install',r32(CTRL+0x4c)==STOCK_H and word('z7_tah_status')==2)
        f.clear_log();run(S('tah_paint'),CTRL,0,0,0)
        check('h-fingerprint-mismatch-painter-defers',f.stock_h==[CTRL] and not f.publishes)
        f.u.mem_write(0x104663b0,original)

      except Exception as error:
          import traceback
          check('horizon-section-ran',False,traceback.format_exc()[-1500:])
    if histogram:
      try:
        rng=random.Random(7);bins=[rng.choice((0,0,rng.randrange(1,4000),rng.randrange(1,40000))) for _ in range(256)]
        def hist(visible=1,output=0,scale=30000,style=2,slot=STOCK_G):
            widgets(slot_g=slot,visible=visible);scene(output=output,style=style);f.scale_value=scale
            f.u.mem_write(CH_BINS,struct.pack('<256I',*bins))
        def bounds():return struct.unpack('<4h',bytes(f.u.mem_read(CH_RECT,8)))
        restore();check('g-ram-rectangle-is-stock-at-load',bounds()==STOCK_BOUNDS,bounds())
        hist(style=0);before_paint()
        check('g-nikon-style-leaves-stock',bounds()==STOCK_BOUNDS and r32(HW+0x4c)==STOCK_G)
        hist();f.clear_log();before_paint()
        check('g-compact-switches-rectangle-after-nikon-hide',bounds()==COMPACT and f.hides==[(0x1f,0,0x2eb)] and
              r32(HW+0x4c)==S('ch_paint')|1 and r32(HW+0x44)==1 and r32(CH_PARENT+0x44)==1,dict(hides=f.hides,bounds=bounds()))
        f.clear_log();r=run(S('ch_paint'),HW,0,0,0,count='ours')
        exp=expected_compact(bins,30000);paint_cost=dict(instructions=f.count,fills=len(f.fills))
        check('g-fills-equal-wonderlantern-layout',r==1 and f.fills==exp and f.publishes==[0],
              dict(n=len(f.fills),want=len(exp),first=[x for x,y in zip(f.fills,exp) if x!=y][:3]))
        img=bytearray(b'\x30\x38\x30\xff'*(720*480))
        pal={0x2ed:(0,0,0,204),0x2d3:(90,90,90,255),1:(255,255,255,255)}
        for (x,y,w_,h_),c in f.fills:
            rgba=pal.get(c,(255,0,255,255))
            for yy in range(y,y+h_):
                for xx in range(x,x+w_):
                    o=(yy*720+xx)*4;al=rgba[3]/255
                    img[o:o+3]=bytes(int(rgba[i]*al+img[o+i]*(1-al)) for i in range(3))
        png(out/'g-compact-lcd.png',720,480,bytes(img))
        f.clear_log();f.scale_value=0;run(S('ch_paint'),HW,0,0,0)
        check('g-scale-zero-frame-and-guides-only',f.fills==expected_compact(bins,0))
        w32(HW+0x28,0);f.clear_log();run(S('ch_paint'),HW,0,0,0)
        check('g-hidden-uses-nikon-hide',f.hides==[(0x1f,0,0x2eb)] and not f.fills and not f.stock_g)
        w32(HW+0x28,1);scene(output=2,style=2);f.clear_log();run(S('ch_paint'),HW,0,0,0)
        check('g-evf-keeps-nikon-chart',f.stock_g==[HW] and not f.fills)
        hist(slot=DEFAULT_G);before_paint()
        check('g-default-painter-never-replaced',r32(HW+0x4c)==DEFAULT_G)
        hist(slot=S('ch_paint')|1,style=0);f.clear_log();before_paint()
        check('g-nikon-style-restores-rectangle-and-painter',bounds()==STOCK_BOUNDS and r32(HW+0x4c)==STOCK_G and
              f.hides==[(0x1f,0,0x2eb)] and word('z7_ch_restores')==1)
        restore();original=bytes(f.u.mem_read(0x102f1600,1));f.u.mem_write(0x102f1600,bytes([original[0]^1]))
        f.write(S('z7_ch_status'),0);hist();before_paint()
        check('g-fingerprint-mismatch-no-rectangle-no-install',bounds()==STOCK_BOUNDS and r32(HW+0x4c)==STOCK_G and word('z7_ch_status')==2)
        f.u.mem_write(0x102f1600,original)
        costs['histogram_paint']=paint_cost

      except Exception as error:
          import traceback
          check('histogram-section-ran',False,traceback.format_exc()[-1500:])
    try:
        # 6. Display settings rows and the saved record. The in-memory card owns all of A:\ here;
        # any file other than Z7DSTY.DAT that the worker writes is listed in the result.
        restore();f.extra_prefixes=('A:'+chr(92),);before_files=dict(f.sound_files)
        def labels():
            # The row-style path (sm_text_put_row) skips registering unchanged text, so also read
            # every page slot's label record (0xa2019e78 + slot*12: length, buffer) after the render.
            f.menu_labels.clear();f.call(S('sm_render'),OBJECT);out=dict(f.menu_labels)
            if cfg.get('settings_row_style'):
                for slot in range(230,245):
                    length,buffer=struct.unpack('<2I',bytes(f.u.mem_read(0xa2019e78+slot*12,8)))
                    if buffer and length<=50:out[slot]=bytes(f.u.mem_read(buffer,length)).decode('utf-8','replace')
            return out
        def press(row):
            f.u.mem_write(OBJECT+22,struct.pack('<2H',row,0));f.call(S('sm_activate'))
        zero_pages=[]
        def zero_page(u,access,address,size,value,data):
            # The combined build's other workers read camera RAM the fixture never maps
            # (a15's z7_wad_apply reads its AF slots, 0xA261C75C). A zero page fails their
            # stock fingerprints, so they install nothing; record each page mapped.
            if not 0xa0000000<=address<0xb0000000:return False
            u.mem_map(address&~0xfff,0x1000);zero_pages.append(dict(pc=hex(u.reg_read(UC_ARM_REG_PC)),address=hex(address)));return True
        def tick(n=1):
            hook=f.u.hook_add(UC_HOOK_MEM_UNMAPPED,zero_page)
            try:
                for _ in range(n):f.call(S('persistence_worker'))
            finally:f.u.hook_del(hook);costs['menu_worker_zero_pages']=zero_pages[:8]
        f.write(S('z7_settings_view'),1);f.write(S('z7_settings_preset'),0)
        unmapped=[]
        def on_unmapped(u,access,address,size,value,data):
            unmapped.append(dict(pc=hex(u.reg_read(UC_ARM_REG_PC)),address=hex(address)));return False
        unmapped_hook=f.u.hook_add(UC_HOOK_MEM_UNMAPPED,on_unmapped)
        if cfg.get('settings_row_style'):
            # The GUI's active font-descriptor copies exist only after GUI start-up, which the
            # fixture does not run (its page is not even mapped). Supply the pointer and entry 94
            # as stock (face 20, 36 px, 100%), as Nikon's GUI start-up leaves them.
            mapped=[]
            for page in (0xa1f13000,(0xa201ac88+94*16)&~0xfff):
                try:f.u.mem_read(page,4)
                except Exception:f.u.mem_map(page,0x1000);mapped.append(hex(page))
            costs['menu_supplied_font_table']=dict(pointer_was=hex(r32(0xa1f13400)),pages_mapped=mapped)
            w32(0xa1f13400,0xa201ac88);f.u.mem_write(0xa201ac88+94*16,bytes([0x14,0x24,0x64])+bytes(13))
        try:lab=labels()
        finally:costs['menu_unmapped_reads']=unmapped[:8];f.u.hook_del(unmapped_hook)
        rows=[('Horizon (all pages)',1)] if horizon else []
        rows+=[('Histogram (all pages)',2)] if histogram else []
        native=cfg.get('native_placement')
        if native:
            # --native-placement: the styles are d14/d15 in Custom Settings (native_display_menu.h);
            # the module's page is Display N with its check items, no style rows.
            want=['Framing grid','Virtual horizon','Histogram','Shooting information','','','']
            check('menu-display-page-rows',[lab.get(231+i) for i in range(7)]==want,dict(got=[lab.get(231+i) for i in range(7)]))
            check('menu-values-z7-at-load',word('z7_ds_style')==0)
        else:
            want=['Page enabled','Shooting information','Framing grid','Virtual horizon']+[r[0] for r in rows]+['Reset preset']
            check('menu-preset-page-rows',[lab.get(231+i) for i in range(len(want))]==want,dict(got=[lab.get(231+i) for i in range(7)]))
            check('menu-values-z7-at-load',all(lab.get(238+4+i)=='Z7' for i in range(len(rows))))
        # --settings-row-style: every page slot in the module's row-look font; otherwise font 0 as before.
        fonts=[struct.unpack('<I',bytes(f.u.mem_read(0xa2019e78+slot*12+8,4)))[0] for slot in range(230,245)]
        if cfg.get('settings_row_style'):
            check('menu-page-in-nikon-row-font',len(set(fonts))==1 and fonts[0]!=0,dict(fonts=fonts))
        else:
            check('menu-page-in-module-label-font',set(fonts)=={0},dict(fonts=fonts))
        def step(i,bit):
            if native:f.call(S('ndm_horizon' if bit==1 else 'ndm_histogram'))
            else:press(4+i)
        for i,(name,bit) in enumerate(rows):
            step(i,bit);lab=labels()
            check('menu-ok-%d-toggles-z8'%bit,word('z7_ds_style')&bit and (native or lab.get(238+4+i)=='Z8') and word('z7_settings_view')==1)
        style=word('z7_ds_style')
        tick(1);check('save-waits-for-quiet-ticks',DS_PATH not in f.sound_files)
        tick(3);rec=f.sound_files.get(DS_PATH,b'')
        good=struct.pack('<4I',0x5344375a,1,style,(0x5344375a^(1<<8)^(style*0x9e3779b1))&0xffffffff)
        check('saved-record-z7dsty',rec==good and word('z7_ds_saves')==1,dict(rec=rec.hex()))
        step(0,1);step(0,1);tick(4);check('no-write-when-value-returns',word('z7_ds_saves')==1)
        costs['menu_other_files_written']=sorted(k for k,v in f.sound_files.items() if k!=DS_PATH and before_files.get(k)!=v)
        for name,data,expect in (('good',good,style),('damaged',good[:12]+b'\0\0\0\0',0),('missing',None,0),('short',good[:8],0)):
            restore()
            if data is None:f.sound_files.pop(DS_PATH,None)
            else:f.sound_files[DS_PATH]=data
            f.write(S('z7_ds_style'),0);f.call(S('z7_ds_prepare'))
            check('load-%s-record'%name,word('z7_ds_style')==expect,dict(style=word('z7_ds_style')))

    except Exception as error:
        import traceback
        check('menu-section-ran',False,traceback.format_exc()[-1500:])
    passed=all(r['passed'] for r in results)
    report=dict(schema=1,module_sha256=m['module_sha256'],host=str(a.host),passed=passed,checks=len(results),
                failed=[r for r in results if not r['passed']],results=results,costs=costs,
                wonderlantern=dict(v21='2f61604 display_type_a_z7.c, -DZ7_HORIZON_ONLY -DZ7_EVF_HISTORY (EVF history only)',
                                   v20='10e2142 display_type_a_z7.c, LCD only, card version',
                                   sha256={k:hashlib.sha256(v).hexdigest() for k,v in wl.items()}),
                seconds=round(time.time()-t0))
    (out/'result.json').write_text(json.dumps(report,indent=1)+'\n')
    print('%s: %d checks, %d failed, %.0f s'%('PASSED' if passed else 'FAILED',len(results),len(report['failed']),time.time()-t0))
    sys.exit(0 if passed else 1)


if __name__=='__main__':
    main()
