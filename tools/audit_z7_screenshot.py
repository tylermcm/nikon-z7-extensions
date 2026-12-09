"""On-camera screenshots: offline emulator audit (MIT).

Checks the --screenshot module (notes/SCREENSHOTS.md) in the installed host
loader (Unicorn, stock C 3.80), with Nikon's display registry pointing at a
synthetic 720x480 RGBA layer stored bottom-up as Nikon stores it:

- without A:\\Z7SHOT.ON nothing is armed and Fn1 + AF-ON writes nothing;
- with it, one press of the pair writes A:\\Z7SH0001.BMP, a BMP that a PC
  library opens as 720x480 RGBA with the top row on top and every pixel equal
  to the layer; holding the pair writes nothing more; a second press writes
  Z7SH0002.BMP, and an existing name is skipped;
- Fn1 or AF-ON alone writes nothing; the buffer from Nikon's allocator is
  freed after each shot;
- a layer with format other than 0, no pixels or out-of-range size is
  refused (status 3) and nothing is written.
No camera, no card.
"""
import argparse,hashlib,io,json,struct,sys,time,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
SW0,FN1,AF_ON=0xa1f90aa4,0x4000,0x200000
REGISTRY,TABLE,LAYER=0xa180ad84,0xa3f70000,0xa3d00000
ARM='A:'+chr(92)+'Z7SHOT.ON'
def shot(n):return 'A:'+chr(92)+'Z7SH%04d.BMP'%n


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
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
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=str)),flush=True)
    RefUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    f=RefUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.extra_prefixes=tuple(f.extra_prefixes)+OWN_FILES+(ARM,'A:'+chr(92)+'Z7SH')
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757));f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    assert f.call(h['symbols']['z7_module_load_once'],HOST_STATE)==8
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols)
    for page in (TABLE,LAYER,LAYER+0x10000*21):
        for q in range(page&~0xffff,(page&~0xffff)+0x10000*(23 if page==LAYER else 1),0x10000):
            try:f.u.mem_read(q,4)
            except Exception:f.u.mem_map(q,0x10000)
    # Layer: a top-to-bottom gradient with a marker in the top-left corner, stored bottom-up.
    top=Image.new('RGBA',(720,480))
    px=top.load()
    for y in range(480):
        for x in range(0,720,8):
            for k in range(8):px[x+k,y]=((x*255)//720,(y*255)//480,(x+y)&255,255 if (x//8+y)%3 else 128)
    for y in range(20):
        for x in range(40):px[x,y]=(255,0,0,255)
    stored=top.transpose(Image.FLIP_TOP_BOTTOM).tobytes()
    f.u.mem_write(LAYER,stored)
    table=bytearray(33*20);struct.pack_into('<IBBHHII',table,40,LAYER,2,0,720,480,0,0)
    f.u.mem_write(TABLE,bytes(table));f.u.mem_write(REGISTRY,struct.pack('<BBBBI',2,0,0,0,TABLE))
    B=f.base;S=lambda n:B+symbols[n]
    from unicorn import UC_HOOK_CODE
    frees=[]
    f.u.hook_add(UC_HOOK_CODE,lambda u,ad,sz,c:frees.append(ad),begin=0x1016fe4a,end=0x1016fe4a)
    restore=snapshot(f)
    def tick(sw):
        f.u.mem_write(SW0,struct.pack('<I',sw));f.call(S('z7_shot_worker'))
    def word(n):return f.read(S(n))
    def files():return sorted(k for k in f.sound_files if k.startswith('A:'+chr(92)+'Z7SH') and k.endswith('.BMP'))
    try:
        restore();f.sound_files.pop(ARM,None)
        tick(0);tick(FN1|AF_ON);tick(FN1|AF_ON)
        check('not-armed-without-Z7SHOT.ON',word('z7_shot_status')==0 and files()==[])
        restore();f.sound_files[ARM]=b'1'
        tick(0);check('armed-with-Z7SHOT.ON',word('z7_shot_status')==1)
        tick(FN1);tick(0);tick(AF_ON);tick(0)
        check('one-button-alone-writes-nothing',files()==[])
        tick(FN1|AF_ON)
        data=f.sound_files.get(shot(1))
        ok=data is not None and word('z7_shot_status')==2
        check('pair-press-writes-Z7SH0001.BMP',ok,dict(files=files(),status=word('z7_shot_status'),detail=hex(word('z7_shot_detail'))))
        if data:
            im=Image.open(io.BytesIO(data));im.load()
            check('bmp-opens-720x480-rgba',im.size==(720,480) and im.mode=='RGBA',dict(size=im.size,mode=im.mode))
            check('bmp-pixels-equal-the-screen-top-row-on-top',im.convert('RGBA').tobytes()==top.tobytes() and im.getpixel((5,5))==(255,0,0,255))
            check('bmp-size-122-plus-pixels',len(data)==122+720*480*4)
        tick(FN1|AF_ON);tick(FN1|AF_ON)
        check('holding-the-pair-writes-nothing-more',files()==[shot(1)])
        check('buffer-freed-after-the-shot',len(frees)>=1,dict(frees=len(frees)))
        # The fixture's allocator does not reuse memory (the camera's does): restore it, keep the card.
        card=dict(f.sound_files);restore();f.sound_files.clear();f.sound_files.update(card)
        f.sound_files[shot(2)]=b'existing'
        tick(0);tick(FN1|AF_ON)
        check('second-press-skips-an-existing-name',files()==[shot(1),shot(2),shot(3)] and f.sound_files[shot(2)]==b'existing',
              dict(files=files(),status=word('z7_shot_status'),detail=hex(word('z7_shot_detail')),events=[e for e in f.sound_events if 'Z7SH' in str(e)][-6:]))
        check('second-shot-saved',word('z7_shot_status')==2 and word('z7_shot_count')==1)
        for name,rec in (('format-1',struct.pack('<IBBHH2xII',LAYER,2,0,720,480,1,0)),('no-pixels',struct.pack('<IBBHH2xII',0,2,0,720,480,0,0)),
                         ('too-wide',struct.pack('<IBBHH2xII',LAYER,2,0,4096,480,0,0))):
            restore();f.sound_files[ARM]=b'1';f.u.mem_write(TABLE+40,rec);tick(0);tick(FN1|AF_ON)
            check('refuses-%s-writes-nothing'%name,word('z7_shot_status')==3 and files()==[])
    except Exception as e:
        traceback.print_exc();check('audit-completed',False,dict(error=repr(e)))
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,module_sha256=m['module_sha256'],
                seconds=round(time.time()-t0),camera_access=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2)+'\n')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
