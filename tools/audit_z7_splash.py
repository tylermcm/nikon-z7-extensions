"""Rear-monitor start-up splash: offline emulator audit (MIT).

Runs the --splash module (notes/SPLASH.md) in the installed host loader
(Unicorn, stock C 3.80). Nikon's display registry points at a synthetic
720x480 RGBA layer stored bottom-up, with opaque, transparent and
half-transparent pixels. The fixture carries out Nikon's three drawing calls
on that layer the way the GPU does: the transparent clear (0x1042F5F6, all
zeros), the image producer (0x10430256: nearest-neighbour scale, straight
alpha source-over) and vgFinish (recorded). Between the paint hooks it applies
"Nikon paints": soft-edged marks blended over whatever the layer holds.

Checked:
- no Z7SPLASH.RFG: status MISSING and nothing allocated; the paint hooks draw
  nothing;
- a wrong size, header or CRC, or a changed Nikon function: refused with its
  status, and any buffer freed;
- a good file: shown at the first suitable paint, the layer is then exactly
  the splash 2x, and Nikon's screen is kept;
- while it is up, before each Nikon paint the layer is Nikon's own screen
  exactly, and after the splash ends (button, time) the layer is byte for byte
  what the same Nikon paints give with no splash, half-transparent edges
  included;
- the worker ends it, restoring Nikon's screen exactly, if no paint comes;
- another target ends it without drawing; a menu or never-suitable screen
  means it is never shown and the buffers are freed;
- after the end nothing more is drawn and both buffers are freed.
No camera, no card.
"""
import argparse,hashlib,json,struct,sys,time,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np

SW0=0xa1f90aa4
REGISTRY,TABLE,LAYER=0xa180ad84,0xa3f70000,0xa3d00000
OUTPUT_WORD,MENU_BYTE=0xa1821370+0x24,0xa18237c6
TCLEAR,PRODUCER,FINISH,TARGET,LOCK,UNLOCK=0x1042f5f6,0x10430256,0x1042eb0e,0x10414756,0x10413ff4,0x10413ffa
SPLASH='A:'+chr(92)+'Z7SPLASH.RFG'
STATES=dict(NOT_TRIED=0,READY=1,SHOWING=2,DONE=3,MISSING=4,READ_ERROR=5,SIZE=6,HEADER_BAD=7,CRC=8,NO_MEMORY=9,
            FIRMWARE=10,NO_SCREEN=11)
REASON=dict(TIME=1,KEY=2,WORKER=3,SCREEN=4)


def blend(dst,src):
    """Straight-alpha source-over, as the GPU model does, on uint8 HxWx4 arrays."""
    sa=src[...,3:4].astype(np.float64)/255;da=dst[...,3:4].astype(np.float64)/255
    keep=1-sa;alpha=sa+da*keep
    with np.errstate(invalid='ignore',divide='ignore'):
        rgb=np.where(alpha>0,(src[...,:3]*sa+dst[...,:3]*da*keep)/np.where(alpha>0,alpha,1),0)
    out=np.empty_like(dst);out[...,:3]=np.clip(np.rint(rgb),0,255);out[...,3:]=np.clip(np.rint(alpha*255),0,255)
    return out


def nikon_paint(screen,seed):
    """Soft-edged marks (opaque core, half-transparent rim) over the screen, top-down."""
    rng=np.random.default_rng(seed);out=screen.copy()
    for _ in range(6):
        x,y=int(rng.integers(0,680)),int(rng.integers(0,440))
        mark=np.zeros((40,40,4),np.uint8);mark[...,:3]=rng.integers(0,256,3)
        yy,xx=np.mgrid[0:40,0:40];d=np.hypot(yy-19.5,xx-19.5)
        mark[...,3]=np.clip((18-d)*64,0,255).astype(np.uint8)
        out[y:y+40,x:x+40]=blend(out[y:y+40,x:x+40],mark)
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--splash-file',type=Path,required=True,help='a good Z7SPLASH.RFG (tools/z7_splash_image.py)')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    from audit_z7_pixel_nikon import snapshot
    from audit_z7_comp_ref import RefUnit
    from audit_z7_lcd_shutter_sound import WAV,wav
    from audit_z7_lcd_grid_persistence import NEW,v3record
    from audit_z7_settings_files import PATHS
    from audit_z7_vr_move import SLOT,BUSY
    from build_z7_module_host import STATE as HOST_STATE
    from audit_z7_comp_ref_d18 import OWN_FILES
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and m['configuration'].get('splash')
    good=a.splash_file.read_bytes()
    results=[]
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=str)),flush=True)

    class SplashUnit(RefUnit):
        def hook(self,u,address,size,context):
            if address==TCLEAR:
                d=struct.unpack('<4I',bytes(u.mem_read(self.arg(0),16)))
                self.ops.append(('tclear',d))
                if d==(0,0,720,480):u.mem_write(LAYER,bytes(720*480*4))
                self.ret(0);return
            if address==PRODUCER:
                n=struct.unpack('<22I',bytes(u.mem_read(self.arg(0),88)))
                w,hh=n[5]&0xffff,n[5]>>16;dw,dh=n[7]&0xffff,n[7]>>16;stride=n[18]
                self.ops.append(('producer',(w,hh,dw,dh,stride,n[2])))
                src=np.frombuffer(bytes(u.mem_read(n[2],stride*hh*4)),np.uint8).reshape(hh,stride,4)[:,:w]
                scaled=src[np.arange(dh)*hh//dh][:,np.arange(dw)*w//dw]
                layer=np.frombuffer(bytes(u.mem_read(LAYER,720*480*4)),np.uint8).reshape(480,720,4)[::-1]
                u.mem_write(LAYER,blend(layer,scaled)[::-1].tobytes())
                self.ret(0);return
            if address==FINISH:self.ops.append(('finish',));self.ret(0);return
            if address==0x1016fe38:self.allocs+=1
            super().hook(u,address,size,context)

    SplashUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    f=SplashUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.ops=[];f.allocs=0
    f.extra_prefixes=tuple(f.extra_prefixes)+OWN_FILES+('A:'+chr(92)+'Z7SPLASH.',)
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757));f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    assert f.call(h['symbols']['z7_module_load_once'],HOST_STATE)==8
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols)
    for page in (TABLE,LAYER):
        for q in range(page&~0xffff,(page&~0xffff)+0x10000*(23 if page==LAYER else 1),0x10000):
            try:f.u.mem_read(q,4)
            except Exception:f.u.mem_map(q,0x10000)
    big=0xb8000000
    try:f.u.mem_read(big,4)
    except Exception:f.u.mem_map(big,0x4000000)
    f.heap_next=f.heap_base=big;f.heap_end=big+0x3000000;f.heap_live={}
    # Nikon's screen (top-down): transparent background, opaque icons, half-transparent rims.
    rng=np.random.default_rng(7)
    screen0=np.zeros((480,720,4),np.uint8)
    for i in range(30):
        x,y=int(rng.integers(0,690)),int(rng.integers(0,450))
        screen0[y:y+30,x:x+30,:3]=rng.integers(0,256,3);screen0[y:y+30,x:x+30,3]=255
        screen0[y-1 if y else 0,x:x+30,3]=96
    def put_layer(top):f.u.mem_write(LAYER,np.ascontiguousarray(top[::-1]).tobytes())
    def get_layer():return np.frombuffer(bytes(f.u.mem_read(LAYER,720*480*4)),np.uint8).reshape(480,720,4)[::-1]
    table=bytearray(33*20);struct.pack_into('<IBBHHII',table,40,LAYER,2,0,720,480,0,0)
    f.u.mem_write(TABLE,bytes(table));f.u.mem_write(REGISTRY,struct.pack('<BBBBI',2,0,0,0,TABLE))
    B=f.base;S=lambda n:B+symbols[n]
    restore=snapshot(f)
    def word(n):return f.read(S(n))
    def fresh(card=None,menu=0,target=2):
        restore();f.ops.clear();f.allocs=0;f.clock_offset=1000   # even: the case that once wrapped
        f.sound_files.pop(SPLASH,None)
        if card is not None:f.sound_files[SPLASH]=card
        f.u.mem_write(OUTPUT_WORD,struct.pack('<I',1));f.u.mem_write(MENU_BYTE,bytes([menu]));f.cr_target=target
        f.u.mem_write(SW0,struct.pack('<I',0x1000));put_layer(screen0)
    worker=lambda:f.call(S('z7_sp_worker'))
    before=lambda:f.call(S('z7_sp_before_paint'))
    after=lambda:f.call(S('z7_sp_after_paint'))
    splash_top=None
    try:
        # --- refusals ---------------------------------------------------------
        fresh();worker();before();after()
        check('no-file-missing-nothing-allocated',word('z7_sp_status')==STATES['MISSING'] and f.allocs==0)
        check('no-file-hooks-draw-nothing',not any(o[0] in ('producer','tclear') for o in f.ops))
        for name,card,state in (('short',good[:-1],'SIZE'),('header',good[:4]+b'\2'+good[5:],'HEADER_BAD'),
                                ('crc',good[:-1]+bytes([good[-1]^1]),'CRC')):
            fresh(card);worker()
            check('refuses-%s'%name,word('z7_sp_status')==STATES[state] and word('z7_sp_src_owner')==0 and word('z7_sp_saved_owner')==0,
                  dict(status=word('z7_sp_status')))
        fresh(good);keep=bytes(f.u.mem_read(TCLEAR+2,1));f.u.mem_write(TCLEAR+2,bytes([keep[0]^1]));worker()
        check('refuses-changed-nikon-function',word('z7_sp_status')==STATES['FIRMWARE'] and f.allocs==0)
        f.u.mem_write(TCLEAR+2,keep)
        # --- show ---------------------------------------------------------------
        fresh(good);worker()
        check('good-file-ready',word('z7_sp_status')==STATES['READY'] and word('z7_sp_src_owner')!=0 and word('z7_sp_saved_owner')!=0)
        after()
        check('shown-at-first-suitable-paint',word('z7_sp_status')==STATES['SHOWING'])
        splash_top=get_layer().copy()
        src=np.frombuffer(good[128:],np.uint8).reshape(240,368,4)[:,:360].copy();src[...,3]=255
        expect=src.repeat(2,0).repeat(2,1)
        check('layer-is-exactly-the-splash-2x',np.array_equal(splash_top,expect))
        prods=[o[1] for o in f.ops if o[0]=='producer']
        check('splash-drawn-through-nikon-producer-scaled-2x',prods and prods[-1][:5]==(360,240,720,480,368),dict(prods=prods))
        saved=np.frombuffer(bytes(f.u.mem_read(word('z7_sp_saved'),720*480*4)),np.uint8).reshape(480,720,4)
        check('nikon-screen-kept-in-saved',np.array_equal(saved,screen0))
        # --- swap: button -------------------------------------------------------
        f.ops.clear();before()
        check('before-paint-gives-nikon-its-screen-back',np.array_equal(get_layer(),screen0),
              dict(ops=[o[0] for o in f.ops]))
        check('before-paint-is-clear-draw-finish',[o[0] for o in f.ops]==['tclear','producer','finish'])
        ref1=nikon_paint(screen0,1);put_layer(nikon_paint(get_layer(),1));after()
        check('splash-back-on-top-after-nikon-paint',np.array_equal(get_layer(),splash_top) and word('z7_sp_status')==STATES['SHOWING'])
        f.u.mem_write(SW0,struct.pack('<I',0x1000|0x4000))
        before();ref2=nikon_paint(ref1,2);put_layer(nikon_paint(get_layer(),2));f.ops.clear();after()
        check('button-ends-splash',word('z7_sp_status')==STATES['DONE'] and word('z7_sp_end_reason')==REASON['KEY'])
        check('after-button-layer-equals-no-splash-run-exactly',np.array_equal(get_layer(),ref2),
              dict(differing=int((get_layer()!=ref2).any(-1).sum())))
        check('end-draws-no-splash',not any(o[0]=='producer' for o in f.ops))
        check('buffers-freed-after-end',word('z7_sp_src_owner')==0 and word('z7_sp_saved_owner')==0)
        f.ops.clear();before();after();worker()
        check('nothing-drawn-after-end',not any(o[0] in ('producer','tclear') for o in f.ops))
        # --- time ----------------------------------------------------------------
        fresh(good);worker();after()
        for k in range(3):
            before();ref=nikon_paint(screen0 if k==0 else ref,10+k);put_layer(nikon_paint(get_layer(),10+k))
            if k==2:f.clock_offset+=2000
            after()
        check('time-ends-splash',word('z7_sp_status')==STATES['DONE'] and word('z7_sp_end_reason')==REASON['TIME'])
        check('after-time-layer-equals-no-splash-run-exactly',np.array_equal(get_layer(),ref),
              dict(differing=int((get_layer()!=ref).any(-1).sum())))
        # --- worker fallback ------------------------------------------------------
        fresh(good);worker();after();before();ref=nikon_paint(screen0,20);put_layer(nikon_paint(get_layer(),20));after()
        f.clock_offset+=2000;worker()
        check('worker-waits-for-a-paint-first',word('z7_sp_status')==STATES['SHOWING'])
        f.clock_offset+=401;f.ops.clear();worker()
        check('worker-ends-when-no-paint-comes',word('z7_sp_status')==STATES['DONE'] and word('z7_sp_end_reason')==REASON['WORKER'])
        check('worker-end-restores-nikon-screen-exactly',np.array_equal(get_layer(),ref) and [o[0] for o in f.ops]==['tclear','producer','finish'],
              dict(ops=[o[0] for o in f.ops],differing=int((get_layer()!=ref).any(-1).sum())))
        # --- other target -----------------------------------------------------------
        fresh(good);worker();after();f.cr_target=1;f.ops.clear();after()
        check('other-target-ends-without-drawing',word('z7_sp_status')==STATES['DONE'] and word('z7_sp_end_reason')==REASON['SCREEN']
              and not any(o[0] in ('producer','tclear') for o in f.ops))
        # --- never suitable ----------------------------------------------------------
        fresh(good,menu=1);worker();after();after()
        check('menu-screen-not-covered',word('z7_sp_status')==STATES['READY'] and not any(o[0]=='producer' for o in f.ops))
        f.clock_offset+=3001;worker()
        check('gives-up-3s-after-first-paint',word('z7_sp_status')==STATES['NO_SCREEN'] and word('z7_sp_saved_owner')==0)
        fresh(good);worker();f.clock_offset+=29000;worker()
        check('waits-for-a-first-paint',word('z7_sp_status')==STATES['READY'])
        f.clock_offset+=1001;worker()
        check('gives-up-30s-after-load-without-paints',word('z7_sp_status')==STATES['NO_SCREEN'] and word('z7_sp_src_owner')==0)
    except Exception as e:
        traceback.print_exc();check('audit-completed',False,dict(error=repr(e)))
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,module_sha256=m['module_sha256'],
                seconds=round(time.time()-t0),camera_access=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2)+'\n')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
