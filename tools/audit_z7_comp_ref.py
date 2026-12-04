"""Composition reference (--comp-ref, comp_ref.h): scoped emulator audit (MIT).

Loads the exact candidate through the installed API44 host loader in the
audit_z7_pixel_nikon fixture (NikonUnit). The module worker reads a supplied
A:\\Z7REF1.RFG through Nikon's own file wrappers. The after_paint path runs
with supplied graphics natives (lock, current target, image producer, finish)
and supplied menu/playback app objects. Checks: registration and chaining,
load/CRC/stipple, every refusal, one load per boot, the draw gate, the exact
normalized image handed to Nikon's producer, and no file or property writes.
Not checked here: GPU pixels and real task timing (see the QEMU lifecycle).
No camera, no card.
"""
import argparse,hashlib,json,struct,sys,time,traceback,zlib
from pathlib import Path
from PIL import Image
import audit_z7_pixel_nikon as nikon
from audit_z7_pixel_nikon import NikonUnit,snapshot
from audit_z7_lcd_shutter_sound import WAV,wav
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from audit_z7_vr_move import SLOT,BUSY
from build_z7_module_host import STATE
import z7_composition_reference as ref

ROOT=Path(nikon.__file__).resolve().parents[1]
STOCK=ROOT/'.private/builds/20261020-laptop-01/stock-main.bin'
FW=0x10020000
NEFX_MEMORY=69568+861244   # f733cefa image + BSS
CONTROL_HOST='24b2074559ca6089432011d98a72193f81e112c2621aee2aa0ed1359febfa7ce'
RFG='A:'+chr(92)+'Z7REF1.RFG'
LOCK,UNLOCK,TARGET,PRODUCER,FINISH=0x10413ff4,0x10413ffa,0x10414756,0x10430256,0x1042eb0e
MENU_GET,PLAY_GET,APP_STATE=0x1048b0e4,0x105006e4,0x10465020
MENU_APP,PLAY_APP=0xa182ecb8,0xa183dd90
REGISTRY,REG_TABLE,OUTPUTS=0xa180ad84,0xa3f70000,0xa1821394
SPANS=((0x10413ff4,12),(0x10414756,32),(0x10430256,0xd8),(0x1042eb0e,0x40),(0x101e9f38,8),(0x1016fe38,4),(0x1016fe4a,4),(0x101f50cc,4))
READY,MISSING,READ_ERROR,SIZE,HEADER_BAD,CRC,NO_MEMORY,FIRMWARE=1,2,3,4,5,6,7,8
BAYER=(0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5)


def fnv(chunks):
    h=2166136261
    for data in chunks:
        for x in data:h=((h^x)*16777619)&0xffffffff
    return h


def synthetic_rfg():
    """Gradient photo with a transparent border and a half-alpha band (no camera image)."""
    img=Image.new('RGBA',(360,240),(0,0,0,0))
    px=img.load()
    for y in range(20,220):
        for x in range(30,330):
            px[x,y]=((x*7)%256,(y*5)%256,(x+y)%256,128 if 100<=y<120 else 255)
    return ref.encode(img)


def stippled(raw):
    data=bytearray(raw[128:])
    for y in range(240):
        for x in range(368):
            i=4*(y*368+x);t=BAYER[(y&3)*4+(x&3)]
            data[i+3]=255 if data[i+3]*128*32>(2*t+1)*65025 else 0
    return bytes(data)


class RefUnit(NikonUnit):
    def __init__(self,*a,**kw):
        self.cr_cache=[];self.cr_calls=[];self.cr_target=2;self.cr_images=[];self.cr_menu_state=4;self.cr_play_state=4
        super().__init__(*a,**kw)
    def hook(self,u,address,size,context):
        if address in (0x101e9f38,0x101e9f76):
            self.cr_cache.append(('clean' if address==0x101e9f38 else 'invalidate',self.arg(0),self.arg(1)))
        if address in (LOCK,UNLOCK,FINISH):
            self.cr_calls.append({LOCK:'lock',UNLOCK:'unlock',FINISH:'finish'}[address]);self.ret(0);return
        if address==TARGET:
            self.cr_calls.append('target')
            self.ret(self.cr_target_seq.pop(0) if getattr(self,'cr_target_seq',None) else self.cr_target);return
        if address==PRODUCER:
            self.cr_calls.append('producer');self.cr_images.append(bytes(u.mem_read(self.arg(0),88)));self.ret(0);return
        if address==MENU_GET:self.ret(MENU_APP);return
        if address==PLAY_GET:self.ret(PLAY_APP);return
        if address==APP_STATE:
            self.ret(self.cr_menu_state if self.arg(0)==MENU_APP else self.cr_play_state);return
        super().hook(u,address,size,context)
    def arg(self,n):
        from unicorn.arm_const import UC_ARM_REG_R0
        return self.u.reg_read(UC_ARM_REG_R0+n)


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True,help='module host build directory (module-host.emulator.*)')
    p.add_argument('--module',type=Path,required=True,help='built --comp-ref module directory (Z7APP.BIN, module.json)')
    p.add_argument('--output',type=Path,required=True,help='result JSON (a new file under .private/)')
    p.add_argument('--stock',type=Path,default=STOCK)
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    results=[]
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=str)),flush=True)
    check('installed-API44-host-is-control-hash',h['main_payload_sha256']==CONTROL_HOST)
    c=m['configuration']
    check('build-is-NEFX-line-plus-comp-ref',c.get('comp_ref') and c.get('pixel_merge_nefx') and m['api_minimum_bytes']==44 and
          not c.get('lv_boost') and not c.get('trap_log') and not c.get('video_rotation') and not c.get('playback_log'))
    rfg=synthetic_rfg();ref.decode(rfg)
    RefUnit.sound_files={WAV:wav([((i*37)%20000)-10000 for i in range(4800)])}
    f=RefUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
    f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
    f.extra_prefixes=tuple(f.extra_prefixes)+(RFG,)
    try:f.u.mem_read(REG_TABLE,4)
    except Exception:f.u.mem_map(REG_TABLE,0x10000)
    # Registry: logical 2 is the 720x480 RGBA GUI layer and the only id-2 record.
    table=bytearray(33*20)
    for i in range(33):struct.pack_into('<IBBHHHII',table,i*20,0,255,0,0,0,0,0,0)
    struct.pack_into('<IBBHHHII',table,40,0xb045f200,2,0,720,480,0,0,0)
    f.u.mem_write(REG_TABLE,bytes(table));f.u.mem_write(REGISTRY,struct.pack('<BBBBI',2,0,0,0,REG_TABLE))
    for app,vals in ((MENU_APP,(0x1048b143,0x1048b18b)),(PLAY_APP,(0x1050072f,0x10500747))):
        f.u.mem_write(app+0x38,struct.pack('<2I',*vals));f.u.mem_write(app+0x74,bytes([4]))
    f.u.mem_write(OUTPUTS,struct.pack('<I',1));f.u.mem_write(0xa18237c6,bytes(1));f.u.mem_write(0xa201d4d0+0x40,bytes(1))
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,f.base),flush=True)
    restore=snapshot(f);B=f.base
    def S(n):return B+symbols[n]
    def word(n):return f.read(S(n))
    def put(n,v):f.write(S(n),v)
    def worker():
        try:return f.call(S('z7_cr_worker'))
        except Exception:
            from unicorn.arm_const import UC_ARM_REG_PC,UC_ARM_REG_LR
            print('worker fault pc=%08x lr=%08x'%(f.u.reg_read(UC_ARM_REG_PC),f.u.reg_read(UC_ARM_REG_LR)),f.sound_events[-3:],flush=True);raise
    def paint():
        f.cr_calls=[];f.cr_images=[];return f.call(S('z7_cr_after_paint_chained'))
    def events(kind):return [e for e in f.sound_events if e[0]==kind and e[1]==RFG]
    def writes():return [e for e in f.sound_events if e[0] in ('create','write','rename','delete')]
    def fresh(data=None):
        g=restore();g.sound_files=dict(g.sound_files);g.sound_files.pop(RFG,None)
        g.__dict__.pop('heap_end',None)   # set only by the no-memory case
        if data is not None:g.sound_files[RFG]=data
        g.sound_events=[];g.cr_cache=[];g.cr_calls=[];g.cr_images=[];g.cr_target=2;g.cr_menu_state=g.cr_play_state=4
        g.u.mem_write(OUTPUTS,struct.pack('<I',1));g.u.mem_write(0xa18237c6,bytes(1));g.u.mem_write(0xa201d4d0+0x40,bytes(1))
        return g
    expected_pixels=stippled(rfg)

    def registration():
        copy=S('z7_cr_hooks_copy')
        hooks=struct.unpack('<8I',bytes(f.u.mem_read(copy,32)))
        state=struct.unpack('<64I',bytes(f.u.mem_read(STATE,256)))
        check('final-display-registration-is-wrapped',hooks[7]==S('z7_cr_after_paint_chained')|1 and hooks[2] and hooks[6],
              dict(hooks=[hex(x) for x in hooks]))
        check('host-holds-wrapped-after-paint',(S('z7_cr_after_paint_chained')|1) in state,dict(state=[hex(x) for x in state]))
        check('chained-after-is-original-module-code',B<word('z7_cr_chained_after')<B+m['image_bytes'] and word('z7_cr_chained_after')&1)
        check('worker-registration-is-composed',(S('z7_cr_combined_worker')|1) in state or any(B<=w<B+m['image_bytes'] for w in state))
        stock=a.stock.read_bytes() if a.stock.is_file() else None
        emu=[bytes(f.u.mem_read(x,n)) for x,n in SPANS]
        check('firmware-span-hash-matches-module-constant-and-stock',fnv(emu)==0x4e6a270b and
              (stock is None or all(stock[x-FW:x-FW+n]==e for (x,n),e in zip(SPANS,emu))))

    def missing():
        g=fresh();live=dict(g.heap_live);worker()
        check('missing-file-status-and-nothing-drawn',word('z7_cr_status')==MISSING and word('z7_cr_pixels_addr')==0,
              dict(status=word('z7_cr_status'),detail=hex(word('z7_cr_detail'))))
        check('missing-file-frees-buffer',g.heap_live==live,dict(live=g.heap_live))
        paint()
        check('missing-file-no-producer-call','producer' not in g.cr_calls and word('z7_cr_gate')==1)
        worker();worker()
        check('missing-file-not-retried-in-this-boot',len(events('open'))==1)
        check('missing-file-no-file-writes',not writes())

    def good():
        g=fresh(rfg);live=dict(g.heap_live);worker()
        addr=word('z7_cr_pixels_addr');new={k:v for k,v in g.heap_live.items() if k not in live}
        check('valid-file-loads-once',word('z7_cr_status')==READY and len(events('open'))==1 and word('z7_cr_crc')==zlib.crc32(rfg[128:]),
              dict(status=word('z7_cr_status'),detail=hex(word('z7_cr_detail'))))
        check('buffer-allocated-at-run-time-not-in-image',addr and not B<=addr<B+m['image_bytes']+m['bss_bytes'] and addr%128==0 and
              len(new)==1 and list(new.values())[0]>=ref.FILE_BYTES+1 and list(new)[0]<=addr<=list(new)[0]+128,dict(addr=hex(addr),new=new))
        check('module-memory-grows-under-4KiB-over-NEFX-base',m['image_bytes']+m['bss_bytes']-NEFX_MEMORY<4096,dict(growth=m['image_bytes']+m['bss_bytes']-NEFX_MEMORY))
        got=bytes(g.u.mem_read(addr,ref.DATA_BYTES))
        check('stipple-exact-and-rgb-unchanged',got==expected_pixels)
        alphas=set(got[3::4])
        full=[i for i in range(3,len(got),4) if rfg[128+i]==255];source=len(full);opaque=sum(1 for i in full if got[i]==255)
        check('stipple-binary-alpha-and-half-coverage',alphas<={0,255} and abs(opaque/max(1,source)-0.5)<0.02,dict(alphas=sorted(alphas)[:8],ratio=opaque/max(1,source)))
        ours=[c for c in g.cr_cache if addr-128<=c[1]<addr+ref.DATA_BYTES+128]
        check('cache-calls-stay-on-per-line-path',ours and all(n<=0x45000 for _,_,n in ours) and
              sum(n for k,_,n in ours if k=='clean')==ref.DATA_BYTES and sum(n for k,_,n in ours if k=='invalidate')==2*(ref.FILE_BYTES+1),ours)
        worker();worker()
        check('loads-once-per-boot',len(events('open'))==1 and word('z7_cr_loads')==1)
        check('no-file-writes',not writes())
        return g

    def bad_files():
        cases=[('short',rfg[:-1],SIZE),('long',rfg+b'\0',SIZE),('empty',b'',SIZE)]
        def mod(i,v):
            b=bytearray(rfg);b[i]^=v;return bytes(b)
        cases+= [('magic',mod(0,1),HEADER_BAD),('version',mod(4,3),HEADER_BAD),('width',mod(8,1),HEADER_BAD),
                 ('stride',mod(16,1),HEADER_BAD),('format',mod(20,1),HEADER_BAD),('flags',mod(36,1),HEADER_BAD),
                 ('reserved',mod(100,1),HEADER_BAD),('crc-field',mod(32,1),CRC),('pixel',mod(5000,1),CRC),('last-pixel',mod(len(rfg)-1,1),CRC)]
        up=struct.pack('<4s3I112x',b'ZRF1',360,240,368)+rfg[128:]
        cases.append(('z7ii-upstream-file',up,HEADER_BAD))
        for name,data,want in cases:
            g=fresh(data);live=dict(g.heap_live);worker();paint()
            check('refuse-'+name,word('z7_cr_status')==want and g.heap_live==live and 'producer' not in g.cr_calls and word('z7_cr_pixels_addr')==0,
                  dict(status=word('z7_cr_status'),live=g.heap_live))
        g=fresh(rfg);g.heap_end=g.heap_next+1024;worker()
        check('refuse-no-memory',word('z7_cr_status')==NO_MEMORY and len(events('open'))==0)
        g=fresh(rfg);x=0x10430260;old=bytes(g.u.mem_read(x,1));g.u.mem_write(x,bytes([old[0]^1]));worker()
        check('refuse-firmware-mismatch-before-any-file-access',word('z7_cr_status')==FIRMWARE and len(events('open'))==0)
        g.u.mem_write(x,old)

    def draw():
        g=fresh(rfg);worker();addr=word('z7_cr_pixels_addr')
        paint()
        n=struct.unpack('<22I',g.cr_images[0]) if g.cr_images else ()
        want=[0]*22;want[1]=1;want[2]=addr;want[5]=360|(240<<16);want[7]=720|(480<<16);want[18]=368;want[19]=240
        check('draw-calls-producer-with-exact-normalized-image',list(n)==want,dict(got=[hex(x) for x in n]))
        check('draw-order-lock-target-producer-finish-unlock',g.cr_calls==['target','target','lock','target','producer','finish','unlock'],g.cr_calls)
        check('draw-counted',word('z7_cr_draws')==1 and word('z7_cr_paints')==1)
        paint();paint()
        check('repeat-draws-same-image',len(g.cr_images)==1 and word('z7_cr_draws')==3 and bytes(g.u.mem_read(addr,ref.DATA_BYTES))==expected_pixels)
        return g

    def gates():
        for name,setup,bit in (('evf',lambda g:g.u.mem_write(OUTPUTS,struct.pack('<I',4)),2),
                               ('lcd-and-hdmi',lambda g:g.u.mem_write(OUTPUTS,struct.pack('<I',3)),2),
                               ('menu-or-playback-flag',lambda g:g.u.mem_write(0xa18237c6,b'\1'),4),
                               ('movie-mode',lambda g:g.u.mem_write(0xa201d4d0+0x40,b'\1'),8),
                               ('menu-app-busy',lambda g:setattr(g,'cr_menu_state',2),16),
                               ('playback-app-busy',lambda g:setattr(g,'cr_play_state',1),16),
                               ('other-target',lambda g:setattr(g,'cr_target',1),32)):
            g=fresh(rfg);worker();setup(g);paint()
            check('gate-'+name,'producer' not in g.cr_calls and 'lock' not in g.cr_calls and word('z7_cr_gate')==bit and word('z7_cr_skips')==1,
                  dict(calls=g.cr_calls,gate=word('z7_cr_gate')))
        g=fresh(rfg);paint()
        check('gate-not-loaded-yet',not g.cr_calls and word('z7_cr_gate')==1)
        # Target changes between the gate and the lock: nothing drawn, lock released.
        g=fresh(rfg);worker()
        g.cr_target_seq=[2,2,1];paint();g.cr_target_seq=[]
        check('gate-target-changed-under-lock',g.cr_calls==['target','target','lock','target','unlock'] and word('z7_cr_gate')==64,g.cr_calls)

    def side_effects():
        g=fresh(rfg);before=list(g.property_writes);worker()
        for _ in range(5):paint()
        g.u.mem_write(0xa18237c6,b'\1');paint()
        check('no-property-writes',g.property_writes==before)
        check('no-file-create-write-rename-delete',not writes())

    for name,fn in (('registration',registration),('missing',missing),('good',good),('bad-files',bad_files),
                    ('draw',draw),('gates',gates),('side-effects',side_effects)):
        try:fn()
        except Exception as e:
            traceback.print_exc();check('%s-group-completed'%name,False,repr(e))
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,module_sha256=m['module_sha256'],
                host_main_sha256=h['main_payload_sha256'],seconds=round(time.time()-t0),camera_access=False,card_written=False,
                supplied=['file contents','graphics lock/target/producer/finish','menu and playback app objects','registry','outputs word'],
                scope=__doc__)
    out.write_text(json.dumps(report,indent=2,default=str)+'\n',encoding='utf-8')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
