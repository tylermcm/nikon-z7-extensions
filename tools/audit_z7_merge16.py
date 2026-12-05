"""Scoped audit of the 16-shot in-camera merge (MIT).

The exact packaged --merge16 module runs in Unicorn next to the original Z7
C 3.80 MAIN image. Module code runs natively; every firmware call it makes is
supplied and recorded: heap, clock, delay, cache, the keep-awake refreshes and
the card file calls (open, read, create, write, close, rename, delete). Input
is sixteen real camera NEFs read from disk. The PC harness
(tools/z7_pixel_merge16_host.c, same merge core) gives the expected plans and
2x rows. No camera or card.

Checks:
- plans: nominal table, table + common shift (one outlier ignored), E20;
- measure on sixteen camera NEFs gives the PC harness's positions and plans;
- the merge's first two bands (header, ring fill and one ring rotation) equal
  the harness's 2x TIF and DNG bytes, then a truncated input fails with E11,
  closes every file and frees every byte;
- the full request path renames or deletes only the TIF and DNG temporaries
  and saves a v4 record; 8-shot finishing is unchanged;
- record v4 (sixteen keys) round trip, v3 still written and read for 4/8,
  bad records rejected, 32-shot groups not recorded.
"""
import argparse,hashlib,json,shutil,struct,subprocess
from pathlib import Path
import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_CPSR,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
import audit_splash_image as native
from prepare_flash_review import require_private_output

BASE=0xb4000000;HEAP=0xb8000000;HEAP_SIZE=0x2000000;SCRATCH=native.MEM+0x200
MAIN_LO,MAIN_HI=0x10000000,0x11ffffff
CLOCK,DELAY,DISPLAY,STANDBY=0x101f50cc,0x1017081e,0x102e3d9a,0x101d81a2
ALLOC,FREE,INVALIDATE,CLEAN=0x1016fe38,0x1016fe4a,0x101e9f76,0x101e9f38
OPEN,READ,CREATE,WRITE,CLOSE,RENAME,DELETE=0x1027bfa2,0x1027c018,0x1027c0da,0x1027c048,0x1027bfcc,0x1027c102,0x1027c128
NOT_FOUND=0x80000901;CHUNK=0x40000
STRIDE,RAW_W,TOP,W,H=14512,8288,8,8256,5504
ROW2=2*W*6;BAND_BYTES=2*4*ROW2;TIF_HEADER,DNG_HEADER=512,2048
DX,DY=(0,1,1,0),(0,0,1,1)
FOLDER=114;FIRST=8970;BS=chr(92)
NEF_PATH='A:'+BS+'DCIM'+BS+'%dNCZ_7'%FOLDER+BS+'DSC_%04d.NEF'
T,D,TIF,DNG,J,N=('A:'+BS+'PS_%04d'%FIRST+x for x in ('T.TMP','D.TMP','.TIF','.DNG','J.TMP','N.TMP'))
RECORD='A:'+BS+'Z7PSM.DAT'

def key(n):return ((FOLDER<<14)|n)<<5
def check_words(file,words):
    c=0x4d50375a^file[1]
    for i in range(words):c=((c^file[2+i])*0x9e3779b1)&0xffffffff
    return c

class Disk:
    """A camera NEF on the PC, served up to `limit` bytes."""
    def __init__(self,path,limit):self.path=path;self.limit=limit
    def read(self,at,n):
        n=max(0,min(n,self.limit-at))
        with open(self.path,'rb') as f:f.seek(at);return f.read(n)

class Fixture(native.NativePNG):
    def __init__(self,raw,m,packet):
        super().__init__(raw)
        u=self.u;u.hook_del(self.native_code_hook)
        self.native_code_hook=u.hook_add(UC_HOOK_CODE,self.hook,begin=MAIN_LO,end=MAIN_HI)
        u.mem_map(BASE,0x400000);u.mem_write(BASE,packet[64:64+m['image_bytes']])
        for off in m['relocations']:u.mem_write(BASE+off,struct.pack('<I',self.word(BASE+off)+BASE))
        u.mem_map(HEAP,HEAP_SIZE)
        self.m=m;self.ms=1000;self.events=[];self.files={};self.handles={};self.fd=3;self.deleted={}
        self.heap_next=HEAP;self.heap_live={};self.heap_peak=0
    def word(self,a):return int.from_bytes(self.u.mem_read(a,4),'little')
    def addr(self,n):return BASE+self.m['symbols'][n]
    def set(self,n,v,i=0):self.u.mem_write(self.addr(n)+4*i,struct.pack('<I',v&0xffffffff))
    def get(self,n,i=0):return self.word(self.addr(n)+4*i)
    def cstr(self,a):return bytes(self.u.mem_read(a,64)).split(b'\0')[0].decode('ascii')
    def ret(self,v):
        self.u.reg_write(UC_ARM_REG_CPSR,self.u.reg_read(UC_ARM_REG_CPSR)&~0x0600fc00);super().ret(v)
    def opened(self,path):return any(h[0]==path for h in self.handles.values())
    def hook(self,u,a,size,ctx):
        r=[u.reg_read(x) for x in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        if a==ALLOC:
            n=r[0];p=(self.heap_next+63)&~63
            if p+n>HEAP+HEAP_SIZE:self.ret(0);return
            self.heap_next=p+n;self.heap_live[p]=n;self.heap_peak=max(self.heap_peak,sum(self.heap_live.values()));self.ret(p);return
        if a==FREE:
            assert r[0] in self.heap_live,'free of unknown block';del self.heap_live[r[0]]
            if not self.heap_live:self.heap_next=HEAP
            self.ret(0);return
        if a==CLOCK:u.mem_write(r[0],struct.pack('<2I',0,self.ms));self.ms=(self.ms+7)&0xffffffff;self.ret(0);return
        if a==DELAY:self.ret(0);return
        if a in (DISPLAY,STANDBY):self.events.append(('awake',a));self.ret(0);return
        if a in (INVALIDATE,CLEAN):self.ret(0);return
        if a==OPEN:
            path=self.cstr(r[0])
            if path not in self.files:self.ret(NOT_FOUND);return
            fd=self.fd;self.fd+=1;self.handles[fd]=[path,0];self.events.append(('open',path));self.ret(fd);return
        if a==CREATE:
            path=self.cstr(r[0]);fd=self.fd;self.fd+=1
            self.files[path]=bytearray();self.handles[fd]=[path,0];self.events.append(('create',path));self.ret(fd);return
        if a==READ:
            fd,buf,n,pa=r;assert 0<n<=CHUNK and fd in self.handles,('read',r)
            h=self.handles[fd];f=self.files[h[0]]
            data=f.read(h[1],n) if isinstance(f,Disk) else bytes(f[h[1]:h[1]+n])
            u.mem_write(buf,data);h[1]+=len(data);u.mem_write(pa,struct.pack('<I',len(data)));self.ret(0);return
        if a==WRITE:
            fd,buf,n,pa=r;assert 0<n<=CHUNK and fd in self.handles,('write',r)
            self.files[self.handles[fd][0]]+=bytes(u.mem_read(buf,n));u.mem_write(pa,struct.pack('<I',n));self.ret(0);return
        if a==CLOSE:
            if r[0] not in self.handles:self.ret(1);return
            del self.handles[r[0]];self.ret(0);return
        if a==RENAME:
            old,new=self.cstr(r[0]),self.cstr(r[1]);self.events.append(('rename',old,new))
            if old not in self.files or new in self.files or self.opened(old):self.ret(1);return
            self.files[new]=self.files.pop(old);self.ret(0);return
        if a==DELETE:
            path=self.cstr(r[0]);self.events.append(('delete',path))
            if path not in self.files or self.opened(path):self.ret(1);return
            self.deleted[path]=self.files.pop(path);self.ret(0);return
        raise AssertionError('Unexpected firmware call '+hex(a))
    def call(self,address,*args):
        u=self.u
        for reg,v in zip(native.ARGUMENTS,list(args)+[0]*4):u.reg_write(reg,v)
        guards={reg:0x51510000+i for i,reg in enumerate(native.SAVED)}
        for reg,v in guards.items():u.reg_write(reg,v)
        u.reg_write(UC_ARM_REG_SP,native.STACK);u.reg_write(UC_ARM_REG_LR,native.STOP|1);u.ctl_flush_tb()
        u.emu_start(address|1,native.STOP,timeout=0,count=0)
        assert u.reg_read(UC_ARM_REG_PC)==native.STOP and u.reg_read(UC_ARM_REG_SP)==native.STACK,'call did not return cleanly'
        assert all(u.reg_read(reg)==v for reg,v in guards.items()),'callee-saved register changed'
        return u.reg_read(UC_ARM_REG_R0)
    def run(self,name,*args):return self.call(self.addr(name),*args)
    def stub(self,name,fn):
        a=self.addr(name)&~1   # symbols carry the Thumb bit
        def cb(u,address,size,ctx):fn(self);self.ret(0)
        self.u.hook_add(UC_HOOK_CODE,cb,begin=a,end=a)

def nef_strip(path):
    with open(path,'rb') as f:data=f.read(1<<20)
    u16=lambda o:struct.unpack_from('<H',data,o)[0];u32=lambda o:struct.unpack_from('<I',data,o)[0]
    def entry(ifd,tag):return next(ifd+2+12*j for j in range(u16(ifd)) if u16(ifd+2+12*j)==tag)
    raw_ifd=u32(u32(entry(u32(4),0x14a)+8)+4);return u32(entry(raw_ifd,0x111)+8)

def unpack_rows(path,strip,r0,rows):
    with open(path,'rb') as f:f.seek(strip+r0*STRIDE);b=np.frombuffer(f.read(rows*STRIDE),np.uint8)
    b=b.reshape(rows,STRIDE)[:,:RAW_W//4*7].reshape(rows,RAW_W//4,7).astype(np.uint32)
    out=np.empty((rows,RAW_W//4,4),np.uint16)
    out[...,0]=(b[...,0]|b[...,1]<<8)&0x3fff
    out[...,1]=((b[...,1]>>6)|b[...,2]<<2|b[...,3]<<10)&0x3fff
    out[...,2]=((b[...,3]>>4)|b[...,4]<<4|b[...,5]<<12)&0x3fff
    out[...,3]=(b[...,5]>>2)|b[...,6]<<6
    return out.reshape(rows,RAW_W)

def table():
    return [(-16*DX[k&3]-8*DX[(k>>2)&3],16*DY[k&3]+8*DY[(k>>2)&3]) for k in range(16)]
def plan16(k,ox,oy,gain):
    ex,ey=ox+8*DX[(k>>2)&3],oy+8*DY[(k>>2)&3];ix,iy=(ex+8)>>4,(ey+8)>>4
    return (ix,iy,ex-16*ix,ey-16*iy,gain)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,default=Path('.private/builds/20261204-merge16-01'))
    p.add_argument('--nefs',type=Path,default=Path('.private/photos/20261203-cal02-32set'))
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output)
    root=Path(__file__).resolve().parents[1]
    raw=(root/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    packet=(a.build/'Z7APP.BIN').read_bytes();m=json.loads((a.build/'module.json').read_text())
    out.mkdir(parents=True,exist_ok=False);work=out/'work';work.mkdir()
    checks=[];info={}
    def check(n,ok):
        assert ok,n;checks.append(n);print('PASS',n,flush=True)
    check('packet-matches-module-json',hashlib.sha256(packet).hexdigest()==m['module_sha256'])
    c=m['configuration']
    check('configuration-merge16-on-merge-awake-line',c.get('merge16') and c.get('merge_awake') and c.get('starlight'))
    need=('z7_pmg_merge16','z7_pmg_plans16','z7_pmg_measure','z7_pmg_run_request','z7_pmg_finish','z7_pmg_record','z7_pmg_save','z7_pmg_load_once',
          'z7_pmg_label_text','z7_pmg_frames','z7_pmg_plans','z7_pmg_pos16','z7_pmg_keys','z7_pmg_count','z7_vm_log')
    check('merge16-symbols-present',all(n in m['symbols'] for n in need))
    nefs=[a.nefs/('DSC_%04d.NEF'%(FIRST+k)) for k in range(16)]
    strips=[nef_strip(x) for x in nefs]
    fresh=lambda:Fixture(raw,m,packet)
    def setup(f,count=16):
        for k in range(16):f.set('z7_pmg_keys',key(FIRST+k) if k<count else 0,k)
        f.set('z7_pmg_count',count)
    def put_frames(f):
        for k in range(16):f.u.mem_write(f.addr('z7_pmg_frames')+28*k,struct.pack('<7I',strips[k],1008,1008,1008,1024,1024,1024))
    def put_plans(f,plans):
        for k,pl in enumerate(plans):f.u.mem_write(f.addr('z7_pmg_plans')+20*k,struct.pack('<4iI',*pl))
    def get_plans(f):
        return [struct.unpack('<4iI',bytes(f.u.mem_read(f.addr('z7_pmg_plans')+20*k,20))) for k in range(16)]
    def set_pos(f,pos):
        for k,(x,y) in enumerate(pos):f.u.mem_write(f.addr('z7_pmg_pos16')+8*k,struct.pack('<2i',x,y))

    # ---- Plans ----
    tb=table()
    f=fresh();setup(f);f.set('z7_pmg_measured',0)
    put_plans(f,[(0,0,0,0,1024)]*16)
    check('plans-nominal-table',f.run('z7_pmg_plans16',f.addr('z7_pmg_plans'))==0 and get_plans(f)==[plan16(k,*tb[k],1024) for k in range(16)])
    f=fresh();setup(f);f.set('z7_pmg_measured',0xfffe)
    pos=[(0,0)]+[(tb[k][0]+3,tb[k][1]-2) for k in range(1,16)];pos[5]=(tb[5][0]+40,tb[5][1]+33);set_pos(f,pos)
    put_plans(f,[(0,0,0,0,1000+k) for k in range(16)])
    want=[plan16(k,tb[k][0]+3,tb[k][1]-2,1024 if k==0 else 1000+k) for k in range(16)]
    check('plans-table-plus-common-shift-ignore-one-outlier',f.run('z7_pmg_plans16',f.addr('z7_pmg_plans'))==0 and get_plans(f)==want)
    f=fresh();setup(f);f.set('z7_pmg_measured',0xfffe);set_pos(f,[(0,0)]+[(tb[k][0],tb[k][1]+112) for k in range(1,16)])
    put_plans(f,[(0,0,0,0,1024)]*16)
    check('plans-common-shift-beyond-6px-rows-is-E20',f.run('z7_pmg_plans16',f.addr('z7_pmg_plans'))==20)

    # ---- Harness ----
    exe=work/'harness.exe'
    subprocess.run(['gcc','-O2','-std=c11','-DZ7_PIXEL_MERGE16=1','-I',str(root/'z7-native-modules/plugins'),
                    str(root/'tools/z7_pixel_merge16_host.c'),'-o',str(exe)],check=True)
    def harness(r0,rows,y0,y1,*extra):
        fb=work/'frames.bin'
        with open(fb,'wb') as o:
            for k in range(16):o.write(unpack_rows(nefs[k],strips[k],r0,rows).tobytes())
        res=subprocess.run([str(exe),str(fb),str(r0),str(rows),str(y0),str(y1),str(work/'out16.bin'),*map(str,extra)],capture_output=True,text=True,check=True)
        fb.unlink();return json.loads(res.stdout)

    # ---- Measure on sixteen camera NEFs ----
    PROBE_TOP,PROBE_ROWS=2640,3*(64+12+2)
    f=fresh();setup(f)
    for k in range(16):f.files[NEF_PATH%(FIRST+k)]=Disk(nefs[k],strips[k]+(PROBE_TOP+PROBE_ROWS+2)*STRIDE)
    e=f.run('z7_pmg_measure',f.addr('z7_pmg_frames'),f.addr('z7_pmg_plans'))
    pc=harness(PROBE_TOP-10,PROBE_ROWS+20,PROBE_TOP,PROBE_TOP+2,'--align','--mode',2)
    mplans=get_plans(f);measured=f.get('z7_pmg_measured')
    mpos=[struct.unpack('<2i',bytes(f.u.mem_read(f.addr('z7_pmg_pos16')+8*k,8))) for k in range(16)]
    info['measure']=dict(error=e,measured=measured,pos=mpos,plans=mplans,pc=pc)
    print('measure',info['measure']['error'],hex(measured),mpos,flush=True)
    check('measure-matches-PC-harness-error-and-measured-frames',e==pc['error'] and measured==pc['measured'])
    check('measure-matches-PC-harness-positions',all(tuple(mpos[k])==tuple(pc['pos'][k]) for k in range(1,16) if measured>>k&1))
    if not e:check('measure-plans-match-PC-harness-table-plus-common-shift',[list(x) for x in mplans]==pc['plans'])
    check('measure-closes-every-file-and-frees-every-byte',not f.handles and not f.heap_live)

    # ---- The request path: first two bands, then a truncated input ----
    # Measure is supplied (plans as the PC harness's nominal table); the
    # request then runs the 16-shot merge as on the camera. clang drops the
    # merge's constant arguments, so it is reached only through the request.
    nominal=[plan16(k,*tb[k],1024) for k in range(16)]
    f=fresh();setup(f);f.files[TIF]=bytearray(b'earlier merge')
    for k in range(16):
        first=TOP+nominal[k][1]-2   # ring fill 8 rows, one rotation of 4, then short
        f.files[NEF_PATH%(FIRST+k)]=Disk(nefs[k],strips[k]+(first+12)*STRIDE)
    f.stub('z7_pmg_measure',lambda f:(put_frames(f),put_plans(f,nominal)))
    f.set('z7_pmg_state',1);f.run('z7_pmg_run_request')
    info['merge_heap_peak']=f.heap_peak
    pc=harness(0,32,0,8,'--tif',work/'tif.bin','--headers',work/'headers.bin')
    hdr=(work/'headers.bin').read_bytes();tif_rows=(work/'tif.bin').read_bytes();dng_rows=(work/'out16.bin').read_bytes()
    check('harness-headers-and-two-bands-built',pc['error']==0 and pc['headers']==[TIF_HEADER,DNG_HEADER] and len(tif_rows)==2*BAND_BYTES)
    creates=[x[1] for x in f.events if x[0]=='create'];deletes=[x[1] for x in f.events if x[0]=='delete']
    check('request-creates-only-the-TIF-and-DNG-temporaries-then-the-record',creates==[T,D,RECORD])
    tif=bytes(f.deleted.get(T,b''));dng=bytes(f.deleted.get(D,b''))
    check('TIF-header-and-two-bands-equal-PC-harness',tif==hdr[:TIF_HEADER]+tif_rows)
    check('DNG-header-and-two-bands-equal-PC-harness',dng==hdr[TIF_HEADER:]+dng_rows)
    check('truncated-input-shows-E11',f.get('z7_pmg_state')==3 and f.get('z7_pmg_error')==11)
    check('failed-request-deletes-only-the-two-temporaries-keeps-earlier-output',deletes==[T,D] and bytes(f.files[TIF])==b'earlier merge' and
          T not in f.files and D not in f.files)
    check('request-closes-all-18-files-and-frees-every-byte',not f.handles and not f.heap_live and
          sum(1 for x in f.events if x[0]=='open')==16)
    check('merge16-peak-heap-under-3MB',2_900_000<f.heap_peak<3_000_000)
    check('keep-awake-refreshes-during-merge16',sum(1 for x in f.events if x[0]=='awake')>=2)
    rec=struct.unpack('<23I',bytes(f.files[RECORD])) if len(f.files.get(RECORD,b''))==92 else None
    check('failed-request-saves-v4-record-with-E11',rec is not None and rec[1]==4 and rec[2]==16 and list(rec[3:19])==[key(FIRST+k) for k in range(16)]
          and rec[19]==check_words(rec,17) and rec[20]==3 and rec[21]==11)
    f=fresh();setup(f);f.files[T]=bytearray(b'new tif');f.files[D]=bytearray(b'new dng');f.files[TIF]=bytearray(b'old')
    r=f.run('z7_pmg_finish',0)
    check('finish-16-renames-TIF-and-DNG-only',r==0 and bytes(f.files[TIF])==b'new tif' and bytes(f.files[DNG])==b'new dng' and
          not any(J in x or N in x for x in f.events) and T not in f.files and D not in f.files)
    f=fresh();setup(f);f.files[T]=bytearray(b'x');f.files[D]=bytearray(b'y')
    r=f.run('z7_pmg_finish',11)
    check('finish-16-after-failure-deletes-only-TIF-and-DNG-temporaries',r==11 and [x[1] for x in f.events if x[0]=='delete']==[T,D] and not f.files)
    f=fresh();setup(f,8);f.files[T]=bytearray(b'x');f.files[D]=bytearray(b'y')
    r=f.run('z7_pmg_finish',0)
    check('finish-8-unchanged-still-needs-JPEG-and-NEFX',r==16 and [x[1] for x in f.events if x[0]=='rename'][:3]==[T,D,J])

    # ---- Record v4 ----
    # Fill the series log (up to the next symbol) with valid keys; the record
    # takes the last group's keys from wherever its key list starts.
    f=fresh();log=f.addr('z7_vm_log');lo=m['symbols']['z7_vm_log']
    nxt=min([v for v in m['symbols'].values() if v>lo]+[lo+4*320])
    for i in range((nxt-lo)//4):f.u.mem_write(log+4*i,struct.pack('<I',key(1000+i)))
    f.set('z7_pmg_state',0);f.run('z7_pmg_record',16,1,16)
    first=(f.get('z7_pmg_keys',0)>>5&0x3fff)-1000
    check('record-accepts-a-16-shot-group',f.get('z7_pmg_ready')==1 and f.get('z7_pmg_count')==16 and
          [f.get('z7_pmg_keys',k) for k in range(16)]==[key(1000+first+k) for k in range(16)])
    rec=bytes(f.files[RECORD])
    w=struct.unpack('<23I',rec) if len(rec)==92 else None
    check('record-saves-v4-92-bytes',w is not None and w[0]==0x4d50375a and w[1]==4 and w[2]==16 and w[19]==check_words(w,17) and w[20]==0)
    label=f.cstr(f.run('z7_pmg_label_text'))
    check('label-names-the-16-files',label=='DSC_%04d-%04d'%(1000+first,1000+first+15))
    for k in range(16):f.set('z7_pmg_keys',0,k)
    f.set('z7_pmg_count',0);f.set('z7_pmg_ready',0);f.run('z7_pmg_load_once')
    check('v4-record-loads-back',f.get('z7_pmg_ready')==1 and f.get('z7_pmg_count')==16 and
          [f.get('z7_pmg_keys',k) for k in range(16)]==[key(1000+first+k) for k in range(16)])
    for bad,desc in ((lambda w:(w[:5]+[w[5]^32]+w[6:]),'changed-key'),(lambda w:(w[:2]+[8]+w[3:19]+[check_words(w[:2]+[8]+w[3:],17)]+w[20:]),'v4-with-8-shots')):
        g=fresh();g.files[RECORD]=bytearray(struct.pack('<23I',*bad(list(w))));g.run('z7_pmg_load_once')
        check('v4-record-rejected-'+desc,g.get('z7_pmg_ready')==0)
    f.set('z7_pmg_state',0);f.run('z7_pmg_record',8,1,8);rec=bytes(f.files[RECORD])
    check('8-shot-group-still-saved-as-v3-60-bytes',len(rec)==60 and struct.unpack_from('<3I',rec)[1:]==(3,8))
    g=fresh();g.files[RECORD]=bytearray(rec);g.run('z7_pmg_load_once')
    check('v3-record-still-loads',g.get('z7_pmg_ready')==1 and g.get('z7_pmg_count')==8)
    f.set('z7_pmg_state',0);f.run('z7_pmg_record',32,1,32)
    check('32-shot-group-not-mergeable',f.get('z7_pmg_ready')==0)
    f.set('z7_pmg_ready',0);check('no-group-label',f.cstr(f.run('z7_pmg_label_text'))=='No 4/8/16 group yet')

    shutil.rmtree(work)
    result=dict(module_sha256=m['module_sha256'],nefs=str(a.nefs),checks=checks,passed=True,count=len(checks),info=info)
    (out/'merge16-audit.json').write_text(json.dumps(result,indent=1,default=str)+'\n',encoding='utf-8')
    print(f'{len(checks)} checks passed')

if __name__=='__main__':main()
