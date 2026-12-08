"""Compiled sparse-guide prototype through original stock path wrappers.

Graphics context, state/paint scope, errors and GPU backends are modeled. No live
hook, QEMU boot, physical timing, actual GPU pixels, AF or camera installation.
"""
import argparse,hashlib,json,math,struct
from pathlib import Path
from PIL import Image,ImageDraw
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_CPU_ARM_CORTEX_A9
from audit_z7_path_api import Fixture,CONTEXT
from audit_splash_image import MEM,STOCK_SHA
from build_z7_module import HEADER
from composition_paths import paths

CODE,REQUEST,API=MEM+0x60000,MEM+0x41000,MEM+0x42000
GET,ENTER,STYLE,LEAVE,HEALTHY=[MEM+0x40000+i*4 for i in range(5)]

class Probe(Fixture):
    def __init__(self,raw,packet,metadata):
        super().__init__(raw,cpu_model=UC_CPU_ARM_CORTEX_A9);self.meta=metadata;self.state=[0x123,0x456,0x789];self.before=None;self.fail='';self.uploads=[];self.next_handle=0x3456;self.current=CONTEXT;self.entered=False;self.phase='';self.saved_pointer=0
        image=bytearray(packet[HEADER:HEADER+metadata['image_bytes']])
        for off in metadata['relocations']:struct.pack_into('<I',image,off,struct.unpack_from('<I',image,off)[0]+CODE)
        self.u.mem_write(CODE,bytes(image));self.u.mem_write(CODE+len(image),bytes(metadata['bss_bytes']))
        self.u.mem_write(API,struct.pack('<5I',GET|1,ENTER|1,STYLE|1,LEAVE|1,HEALTHY|1))
    def hook(self,u,address,size,context):
        def regs():return [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        if address in (GET,0x10451732):self.ret(self.current);return
        if address==ENTER:
            assert not self.entered
            if self.fail=='enter':self.ret(0);return
            self.entered=True;self.phase='enter';self.before=self.state[:];self.saved_pointer=regs()[1]
            u.mem_write(self.saved_pointer,struct.pack('<32I',*(self.before+[0x55]*29)))
            self.state=[0xaaa,0xbbb,0xccc];self.ret(1);return
        if address==STYLE:
            assert self.entered and regs()[:2]==[0xd8d8d8ff,512];self.phase='style';self.state=[1,2,3];self.ret(0);return
        if address==LEAVE:
            assert self.entered and regs()[:2]==[self.current,self.saved_pointer]
            assert bytes(u.mem_read(self.saved_pointer,128))==struct.pack('<32I',*(self.before+[0x55]*29))
            self.state=self.before[:];self.entered=False;self.ret(0);return
        if address==HEALTHY:self.ret(0 if self.fail==self.phase else 1);return
        if address==0x10455c62 and self.fail=='create':self.events.append(dict(name='create',args=[]));self.ret(0);return
        if address==0x10458340:self.phase='draw'
        if address==0x104561ae:
            self.phase='append'
            args=regs();count=args[2];pointer=struct.unpack('<I',u.mem_read(u.reg_read(UC_ARM_REG_SP),4))[0]
            commands=list(u.mem_read(args[3],count));n=sum({2:2,4:2,12:6}[x] for x in commands)
            coords=list(struct.unpack('<'+'i'*n,u.mem_read(pointer,n*4)))
            self.uploads.append(dict(commands=commands,coordinates=coords))
        super().hook(u,address,size,context)
    def function(self,name,*args):return self.invoke(CODE+(self.meta['symbols'][name]&~1),*args)
    def draw(self,request):self.u.mem_write(REQUEST,struct.pack('<15I',*request));return self.function('guide_draw',REQUEST,API)


def preview(upload,w,h):
    im=Image.new('RGB',(w,h),'#15212d');d=ImageDraw.Draw(im);coords=iter(upload['coordinates']);cursor=None
    def point():return (next(coords)/256,h-1-next(coords)/256)
    for command in upload['commands']:
        if command==2:cursor=point()
        elif command==4:
            p=point();d.line((cursor,p),fill='#d8d8d8',width=2);cursor=p
        else:
            a,b,p=point(),point(),point();line=[]
            for j in range(25):
                t=j/24;s=1-t;line.append((s**3*cursor[0]+3*s*s*t*a[0]+3*s*t*t*b[0]+t**3*p[0],s**3*cursor[1]+3*s*s*t*a[1]+3*s*t*t*b[1]+t**3*p[1]))
            d.line(line,fill='#d8d8d8',width=2);cursor=p
    return im


def audit(raw,packet,metadata,out):
    if hashlib.sha256(raw).hexdigest()!=STOCK_SHA:raise ValueError('stock mismatch')
    f=Probe(raw,packet,metadata);checks=[];previews=[];geometry=[]
    def check(name,ok):checks.append(dict(name=name,passed=bool(ok)));assert ok,name
    def request(kind=1,rotation=0,mirror=0,w=720,h=480,output=1):return [kind,rotation,mirror,0,0,w,h,w,h,12,output,1,0,0,1]
    for w,h,output in [(720,480,1),(1280,960,2),(480,720,1)]:
        for kind in (1,2,3):
            for rotation in range(4):
                for mirror in range(4):
                    req=request(kind,rotation,mirror,w,h,output);before=f.state[:];events=len(f.events);uploads=len(f.uploads)
                    check(f'draw-{w}-{h}-{kind}-{rotation}-{mirror}',f.draw(req)==1)
                    check(f'restored-{w}-{h}-{kind}-{rotation}-{mirror}',f.state==before and not f.entered)
                    check(f'new-geometry-{w}-{h}-{kind}-{rotation}-{mirror}',len(f.uploads)==uploads+1)
                    upload=f.uploads[-1];coordinates=upload['coordinates']
                    # Check bounds and Q8 approximation against an independent transform.
                    _,sw,sh,commands,points=paths()[kind-1];reference=[]
                    rw,rh=(sh,sw) if rotation%2 else (sw,sh)
                    scale=min((w-25)/rw,(h-25)/rh);ox=(w-1-rw*scale)/2;oy=(h-1-rh*scale)/2
                    for j in range(0,len(points),2):
                        x,y=points[j:j+2];x,y=[(x,y),(sh-y,x),(sw-x,sh-y),(y,sw-x)][rotation]
                        if mirror&1:x=rw-x
                        if mirror&2:y=rh-y
                        reference += [ox+x*scale,h-1-(oy+y*scale)]
                    error=max(abs(a/256-b) for a,b in zip(coordinates,reference))
                    check(f'geometry-reference-{w}-{h}-{kind}-{rotation}-{mirror}',upload['commands']==commands and len(coordinates)==len(reference) and error<.12)
                    geometry.append(dict(width=w,height=h,kind=kind,rotation=rotation,mirror=mirror,max_pixel_error=error))
                    if rotation==0 and mirror==0:previews.append((kind,w,h,preview(upload,w,h)))
    # Nonzero viewport origin inside a larger surface; independent pixel reference.
    for kind in (1,2,3):
        req=request(kind);req[3:10]=[120,80,640,420,960,720,20]
        check('offset-viewport-'+str(kind),f.draw(req)==1)
        upload=f.uploads[-1];xy=list(zip(upload['coordinates'][::2],upload['coordinates'][1::2]))
        check('offset-viewport-bounds-'+str(kind),all(120<=x/256<760 and 80<=719-y/256<500 for x,y in xy))
    req=request();f.draw(req);events=len(f.events);uploads=len(f.uploads)
    for _ in range(100):check('cached-redraw-'+str(_),f.draw(req)==1)
    check('100-redraws-no-create-append-destroy',len(f.uploads)==uploads and all(e['name'] not in ('create','append','destroy') for e in f.events[events:]))
    check('100-redraws-exactly-100-native-draws',sum(e['name']=='draw' for e in f.events[events:])==100)
    for index,value in [(0,0),(0,4),(1,4),(2,4),(5,0),(7,4096),(10,3),(11,0),(12,1),(13,1),(14,0),(3,0xffffffff),(9,0xffffffff)]:
        bad=req[:];bad[index]=value;count=len(f.events)
        check(f'invalid-{index}-{value}',f.draw(bad)==0 and len(f.events)==count)
    f.current=CONTEXT+0x800;count=len(f.events)
    check('foreign-context-draw-refused',f.draw(req)==0 and len(f.events)==count)
    check('foreign-context-reset-refused',f.function('guide_reset',API)==0 and len(f.events)==count)
    f.current=CONTEXT;check('owned-context-reset',f.function('guide_reset',API)==1)
    for failure in ('enter','create','append','style','draw'):
        f.fail=failure;before=f.state[:];count=len(f.events);check('failure-'+failure,f.draw(req)==0)
        check('failure-restores-'+failure,f.state==before and not f.entered)
        check('failure-draw-count-'+failure,sum(e['name']=='draw' for e in f.events[count:])==(1 if failure=='draw' else 0));f.fail=''
    check('draw-after-failures',f.draw(req)==1)
    check('entry-refuses-installation',f.function('z7_main',0)==1)
    check('no-nikon-heap-allocations-in-executed-path',f.attempts==0)
    check('reset-final',f.function('guide_reset',API)==1)
    check('new-cache-before-teardown',f.draw(req)==1)
    f.current=CONTEXT+0x800;count=len(f.events)
    check('wrong-teardown-token-refused',f.function('guide_forget_destroyed_context',CONTEXT+4)==0)
    check('owner-teardown-forgets-without-foreign-destroy',f.function('guide_forget_destroyed_context',CONTEXT)==1 and len(f.events)==count)
    f.current=CONTEXT;check('reused-context-address-rebuilds',f.draw(req)==1)
    check('reset-after-reuse',f.function('guide_reset',API)==1)
    for kind,w,h,im in previews:im.save(out/f'guide-{kind}-{w}x{h}.png')
    return dict(stock_main_sha256=STOCK_SHA,module_sha256=hashlib.sha256(packet).hexdigest(),checks=checks,passed=sum(x['passed'] for x in checks),
        emulated_cpu='Cortex-A9',geometry_cases=len(geometry),max_reference_error=max(x['max_pixel_error'] for x in geometry),image_bytes=metadata['image_bytes'],bss_bytes=metadata['bss_bytes'],
        max_uploaded_segments=max(len(u['commands']) for u in f.uploads),max_coordinate_bytes=max(len(u['coordinates'])*4 for u in f.uploads),
        scope='Compiled ARM probe and original path wrappers execute. Context/state/paint/error callbacks and GPU backends are modeled; previews are host rasterizations of captured path data, not QEMU/native GPU screenshots. No live hooks, verified hardware latency or camera staging.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('stock','module','metadata','out'):p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);r=audit(a.stock.read_bytes(),a.module.read_bytes(),json.loads(a.metadata.read_text()),a.out)
    (a.out/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps({k:r[k] for k in ('passed','geometry_cases','max_reference_error','image_bytes','bss_bytes','max_uploaded_segments','max_coordinate_bytes')},indent=2))
