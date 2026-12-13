"""On-camera screenshots v2: offline emulator audit (MIT).

Checks the --screenshot module (notes/SCREENSHOTS.md, notes/Z7_SCREENSHOTS_V2.md)
in the installed host loader (Unicorn, stock C 3.80), with Nikon's display
registry pointing at a synthetic 720x480 RGBA layer stored bottom-up as
Nikon stores it:

- without A:\\Z7SHOT.ON nothing is armed and Fn1 + AF-ON writes nothing;
- worker poll (no input hook): one press of the pair writes A:\\Z7SH0001.BMP,
  a top-down 32-bit BMP that a PC library opens as 720x480 with the top row
  on top, every pixel the layer composited onto opaque black; holding writes
  nothing more; an existing name is skipped; Fn1 or AF-ON alone writes
  nothing; one buffer is allocated once and never freed;
- input hook (z7_shot_input, as z7_ssn_input calls it): the Fn1 edge freezes
  the layer; changing the layer afterwards (a menu closing) does not change
  the saved picture once AF-ON confirms; Fn1 released first discards; AF-ON
  already held confirms at once; a visible popup refuses the press;
- live view on the shooting screen: synthetic LCD controller registers and
  a Y/UV 4:2:0 bank give the expected BT.601 background under transparent
  GUI pixels; without the page-table entry the background stays black;
- every attempt adds one line to A:\\Z7SL0001.LOG;
- a layer with format other than 0, no pixels or out-of-range size is
  refused (status 3) and nothing is written.
With --fast, directly relocates the same packet and supplies the still hook;
it skips loader/display initialization and three unchanged live-view checks.
JPEG encoding is covered by the host codec tests, storage by supplied services.
No camera, no card.
"""
import argparse,hashlib,io,json,struct,sys,time,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
SW0,FN1,AF_ON=0xa1f90aa4,0x4000,0x200000
REGISTRY,TABLE,LAYER=0xa180ad84,0xa3f70000,0xa3d00000
ARM='A:'+chr(92)+'Z7SHOT.ON'
LOG='A:'+chr(92)+'Z7SL0001.LOG'
SW0_PRESSED=0xa1f90ab0
LCDC,L1=0x20144000,0xa2a04000
YBUF,UVBUF=0xa4000000,0xa4100000
PAGES,OUTPUT,MOVIE=0xa181f91c,0xa1821394,0xa201d4d0+0x40
def shot(n):return 'A:'+chr(92)+'Z7SH%04d.BMP'%n


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--fast',action='store_true',help='Relocate the packet directly; skip unchanged loader/display initialization and two full-screen live-view cases')
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    from PIL import Image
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
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and m['configuration'].get('screenshot')
    results=[]
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+'[%4ds] '%(time.time()-t0)+name+('' if ok or detail is None else '  '+json.dumps(detail,default=str)),flush=True)
    RefUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    from audit_z7_screenshot_jpeg import shot_fixture,jpeg_checks
    ShotUnit=shot_fixture(RefUnit,symbols)
    f=ShotUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.extra_prefixes=tuple(f.extra_prefixes)+OWN_FILES+(ARM,'A:'+chr(92)+'Z7SH','A:'+chr(92)+'Z7SL')
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757));f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    if a.fast:
        # Same packet relocation as the loader, with zero-filled BSS from Unicorn.
        # Avoid clearing unrelated display/audio state under a Python hook per instruction.
        base=0xa6000000;image=bytearray(packet[64:64+m['image_bytes']])
        for off in m['relocations']:
            struct.pack_into('<I',image,off,struct.unpack_from('<I',image,off)[0]+base)
        f.u.mem_map(base,(m['image_bytes']+m['bss_bytes']+4095)&~4095);f.u.mem_write(base,bytes(image))
        f.setword(48,base)
        f.u.mem_write(0xa18d2750,struct.pack('<I',(base+symbols['z7_ip_still'])|1))
    else:
        assert f.call(h['symbols']['z7_module_load_once'],HOST_STATE)==8
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols)
    for page in (TABLE,LAYER,LAYER+0x10000*21,YBUF,UVBUF,LCDC,L1):
        for q in range(page&~0xffff,(page&~0xffff)+0x10000*(23 if page==LAYER else 16 if page in (YBUF,UVBUF) else 1),0x10000):
            try:f.u.mem_read(q,4)
            except Exception:f.u.mem_map(q,0x10000)
    # Layer: a gradient with a marker in the top-left corner, stored bottom-up.
    # Small (LW x LH) for speed: every emulated instruction is hooked. The
    # live-view check uses the full 720x480 rear layer.
    LW,LH=96,64
    top=Image.new('RGBA',(LW,LH))
    px=top.load()
    for y in range(LH):
        for x in range(0,LW,8):
            for k in range(8):px[x+k,y]=((x*255)//LW,(y*255)//LH,(x+y)&255,255 if (x//8+y)%3 else 128)
    for y in range(20):
        for x in range(40):px[x,y]=(255,0,0,255)
    def onto(img,bg=None):
        out=bytearray();src=img.tobytes()
        for i in range(0,len(src),4):
            r,g,b,al=src[i:i+4];q=i//4;x=q%img.size[0];y=q//img.size[0]
            br,bgc,bb=bg(x,y) if bg else (0,0,0)
            c=lambda v,w:((v*al+w*(255-al))+128+(((v*al+w*(255-al))+128)>>8))>>8
            out+=bytes((c(r,br),c(g,bgc),c(b,bb),255))
        return bytes(out)
    expected=onto(top)
    stored=top.transpose(Image.FLIP_TOP_BOTTOM).tobytes()
    f.u.mem_write(LAYER,stored)
    table=bytearray(33*20);struct.pack_into('<IBBHHII',table,40,LAYER,2,0,LW,LH,0,0)
    f.u.mem_write(TABLE,bytes(table));f.u.mem_write(REGISTRY,struct.pack('<BBBBI',2,0,0,0,TABLE))
    B=f.base;S=lambda n:B+symbols[n]
    f.jpeg_base=B;f.jpeg_bypass=True
    from unicorn import UC_HOOK_CODE
    frees=[]
    f.u.hook_add(UC_HOOK_CODE,lambda u,ad,sz,c:frees.append(ad),begin=0x1016fe4a,end=0x1016fe4a)
    restore=snapshot(f)
    def tick(sw):
        f.u.mem_write(SW0,struct.pack('<I',sw));f.call(S('z7_shot_worker'))
    def word(n):return f.read(S(n))
    def files():return sorted(k for k in f.sound_files if k.startswith('A:'+chr(92)+'Z7SH') and k.endswith('.BMP'))
    def setw(n,v):f.u.mem_write(S(n),struct.pack('<I',v))
    def put(addr,v,size=4):f.u.mem_write(addr,v.to_bytes(size,'little'))
    def shooting():put(PAGES,0);put(OUTPUT,(f.read(OUTPUT)&~7)|1);put(MOVIE,0,1)
    def hook(cur,pressed):
        f.u.mem_write(SW0,struct.pack('<I',cur));f.u.mem_write(SW0_PRESSED,struct.pack('<I',pressed));f.call(S('z7_shot_input'))
    def log():return f.sound_files.get(LOG,b'').decode('latin-1')
    def pixels(data):
        im=Image.open(io.BytesIO(data));im.load();return im.convert('RGBA').tobytes()
    try:
        restore();f.sound_files.pop(ARM,None)
        tick(0);tick(FN1|AF_ON);tick(FN1|AF_ON)
        check('not-armed-without-Z7SHOT.ON',word('z7_shot_status')==0 and files()==[] and word('z7_shot_buffer_bytes')==0)
        restore();f.sound_files[ARM]=b'1'
        tick(0);check('armed-with-Z7SHOT.ON-one-buffer',word('z7_shot_status')==1 and word('z7_shot_buffer_bytes') in (1280*1024*4,720*480*4),
                       dict(status=word('z7_shot_status'),buffer=word('z7_shot_buffer_bytes')))
        check('poll-fallback-without-input-hook',word('z7_shot_hooked')==0)
        tick(FN1);tick(0);tick(AF_ON);tick(0)
        check('one-button-alone-writes-nothing',files()==[])
        tick(FN1|AF_ON)
        data=f.sound_files.get(shot(1))
        ok=data is not None and word('z7_shot_status')==2
        check('pair-press-writes-Z7SH0001.BMP',ok,dict(files=files(),status=word('z7_shot_status'),detail=hex(word('z7_shot_detail'))))
        if data:
            im=Image.open(io.BytesIO(data));im.load()
            check('bmp-opens-layer-size-top-down',im.size==(LW,LH) and struct.unpack_from('<i',data,22)[0]==-LH,dict(size=im.size,mode=im.mode))
            got=pixels(data)
            check('bmp-pixels-equal-the-screen-on-opaque-black-top-row-on-top',got==expected and got[0:4]==bytes((255,0,0,255)),
                  dict(first=[i for i in range(0,len(got),4) if got[i:i+4]!=expected[i:i+4]][:3]))
            check('bmp-size-122-plus-pixels',len(data)==122+LW*LH*4)
        check('jpeg-failure-keeps-bmp-and-logs-result','jpeg=4' in log() and shot(1) in f.sound_files)
        tick(FN1|AF_ON);tick(FN1|AF_ON)
        check('holding-the-pair-writes-nothing-more',files()==[shot(1)])
        check('buffer-never-freed',len(frees)==0,dict(frees=len(frees)))
        text=log()
        check('log-line-per-attempt',text.count('\r\n')==1 and 'src=poll result=saved' in text and 'kind=' in text and 'number=1 ' in text,dict(log=text[-400:]))
        card=dict(f.sound_files);restore();f.sound_files.clear();f.sound_files.update(card)
        f.sound_files[shot(2)]=b'existing';f.sound_files.pop(LOG,None)
        tick(0);tick(FN1|AF_ON)
        check('second-press-skips-an-existing-name',files()==[shot(1),shot(2),shot(3)] and f.sound_files[shot(2)]==b'existing',
              dict(files=files(),status=word('z7_shot_status'),detail=hex(word('z7_shot_detail'))))
        check('second-shot-saved',word('z7_shot_status')==2 and word('z7_shot_count')==1)
        # Input hook path.
        restore();f.sound_files[ARM]=b'1';tick(0);setw('z7_shot_hooked',1)
        hook(0,0);hook(FN1,FN1)
        check('hook-fn1-edge-freezes-and-waits',word('z7_shot_job')==2 and files()==[],dict(job=word('z7_shot_job'),status=word('z7_shot_status')))
        f.u.mem_write(LAYER,bytes(LW*LH*4))             # the menu closes: the layer changes
        hook(FN1|AF_ON,AF_ON)
        check('hook-af-on-confirms',word('z7_shot_job')==3,dict(job=word('z7_shot_job')))
        tick(FN1|AF_ON)
        data=f.sound_files.get(shot(1))
        check('hook-saves-the-frozen-screen-not-the-closed-one',data is not None and pixels(data)==expected,dict(files=files()))
        hook(0,0);hook(FN1,FN1);hook(0,0)
        check('hook-fn1-released-first-discards',word('z7_shot_job')==0 and files()==[shot(1)])
        hook(AF_ON,AF_ON);hook(FN1|AF_ON,FN1)
        check('hook-af-on-already-held-confirms-at-once',word('z7_shot_job')==3,dict(job=word('z7_shot_job')))
        tick(FN1|AF_ON);check('hook-second-shot-saved',files()==[shot(1),shot(2)])
        hook(0,0);setw('z7_shot_popup_visible',1);hook(FN1|AF_ON,FN1)
        check('hook-refused-while-popup-visible',word('z7_shot_job')==0 and files()==[shot(1),shot(2)])
        setw('z7_shot_popup_visible',0);hook(0,0);tick(0)
        text=log()
        check('log-records-hook-results',all(k in text for k in ('src=hook result=saved','result=fn_released','result=popup_busy')) and text.count('\r\n')==4,dict(log=text))
        if not a.fast:
            # Live view under transparent GUI on the shooting screen.
            restore();f.sound_files[ARM]=b'1';tick(0);setw('z7_shot_hooked',1);shooting()
            f.u.mem_write(TABLE+40,struct.pack('<IBBHH2xII',LAYER,2,0,720,480,0,0))
            clear=Image.new('RGBA',(720,480),(0,0,0,0))
            for y in range(20):
                for x in range(40):clear.putpixel((x,y),(255,0,0,255))
            f.u.mem_write(LAYER,clear.transpose(Image.FLIP_TOP_BOTTOM).tobytes())
            W,H=1024,682
            ybuf=bytes(16+(x*219)//(W-1) for x in range(W))*H
            uv=bytes([128,128])*(W//2)*(H//2)
            f.u.mem_write(YBUF,ybuf);f.u.mem_write(UVBUF,uv)
            regs={0x200:0x300004,0x204:W|(H<<16),0x240:W,0x250:W,0x260:1<<8,0x214:YBUF,0x224:UVBUF}
            for k,v in regs.items():put(LCDC+k,v)
            for sec in range(YBUF>>20,(UVBUF+W*H//2-1>>20)+1):put(L1+4*sec,(sec<<20)|0x14422)
            before_l1=f.read(L1+4*0x201)
            put(L1+4*0x201,(0x201<<20)|2)
            cols=[];acc=0;lx=0
            for x in range(720):
                cols.append(lx);acc+=W
                while acc>=720:acc-=720;lx+=1
            def gray(x,y):
                v=max(0,min(255,(298*(ybuf[cols[x]]-16)+128)>>8));return (v,v,v)
            want=onto(clear,gray)
            hook(0,0);hook(FN1|AF_ON,FN1);tick(FN1|AF_ON)
            data=f.sound_files.get(shot(1))
            check('live-view-under-transparent-gui',data is not None and pixels(data)==want,
                  dict(files=files(),log=log()[-600:]))
            check('live-view-logged-ok','lv=ok' in log() and 'lv_fmt=0x300004' in log(),dict(log=log()[-600:]))
            put(L1+4*0x201,before_l1);hook(0,0);hook(FN1|AF_ON,FN1);tick(FN1|AF_ON)
            data=f.sound_files.get(shot(2))
            check('no-page-table-entry-gives-black',data is not None and pixels(data)==onto(clear) and 'lv=mmio' in log(),dict(log=log()[-300:]))
        for name,rec in (('format-1',struct.pack('<IBBHH2xII',LAYER,2,0,720,480,1,0)),('no-pixels',struct.pack('<IBBHH2xII',0,2,0,720,480,0,0)),
                         ('too-wide',struct.pack('<IBBHH2xII',LAYER,2,0,4096,480,0,0))):
            restore();f.sound_files[ARM]=b'1';f.u.mem_write(TABLE+40,rec);tick(0);tick(FN1|AF_ON)
            check('refuses-%s-writes-nothing'%name,word('z7_shot_status')==3 and files()==[])
        jpeg_checks(f,restore,check)
    except Exception as e:
        traceback.print_exc();check('audit-completed',False,dict(error=repr(e)))
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,module_sha256=m['module_sha256'],
                seconds=round(time.time()-t0),camera_access=False,fast=a.fast,
                jpeg_scope='Compiled storage and own-ID notice deferral, supplied native services; exact codec tested by tests/test_screenshot_jpeg.py',scope=__doc__)
    out.write_text(json.dumps(report,indent=2)+'\n')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
