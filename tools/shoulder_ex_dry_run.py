"""QEMU dry run of MAIN's EX install stage. Emulator only; nothing real is touched."""
import sys, time, struct, json
from pathlib import Path
ROOT=Path('/home/user/nikon-z7-extensions')
sys.path.insert(0, str(ROOT/'z7-qemu/tools'))
import interactive as ui, probe
ui.FIRMWARE=(ROOT/'.private/builds/20261202-cloud/stock-main.bin').resolve(); ui.FIRMWARE_REPORT=ui.STOCK_CONTAINER=None
EXFILE=Path(sys.argv[1]).read_bytes(); assert len(EXFILE)==0x80002
OUT=Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
CHECKPOINT=0x100531BC; RET=0x100202b4
cam=ui.Camera(0, profile='shooting', exmcu_test_device=True)
log=[]
def note(*a):
    s=' '.join(str(x) for x in a); print(s, flush=True); log.append(s)

def call(packet, fn, args, intercept=None, limit=200):
    r=cam.remote
    thread=packet.split('thread:')[1].split(';')[0]
    r.command('Hg'+thread); saved=r.command('g'); regs=bytearray.fromhex(saved)
    sp=(struct.unpack_from('<I',regs,52)[0]-64)&~7
    for i,v in enumerate(args): struct.pack_into('<I',regs,4*i,v)
    for reg,v in ((13,sp),(14,RET),(15,fn&~1)): struct.pack_into('<I',regs,4*reg,v)
    struct.pack_into('<I',regs,64,struct.unpack_from('<I',regs,64)[0]|0x20)
    assert r.command(f'Z1,{RET:x},4')=='OK'
    for pc in (intercept or {}): assert r.command(f'Z1,{pc:x},2')=='OK'
    assert r.command('G'+regs.hex())=='OK'
    result=None
    for _ in range(limit):
        r.send('c'); got=r.receive()
        th=got.split('thread:')[1].split(';')[0]; r.command('Hg'+th)
        a=r.registers(); pc=int(a['r15'],16)
        if pc==RET:
            result=int(a['r0'],16); break
        if intercept and pc in intercept:
            g=bytearray.fromhex(r.command('g'))
            intercept[pc](a, g)
            assert r.command('G'+g.hex())=='OK'
            continue
        note('unexpected stop', hex(pc)); break
    for pc in (intercept or {}): r.command(f'z1,{pc:x},2')
    r.command(f'z1,{RET:x},4')
    r.command('Hg'+thread); assert r.command('G'+saved)=='OK'
    return result

try:
    cam.boot_shooting()
    if cam.running: cam.pause()
    packet=cam.run_to(CHECKPOINT)
    # allocate a staging buffer with Nikon's allocator, 64 KiB slack for alignment
    packet,res=None,probe.call_fixture(cam.remote, packet, 0x1016FE38, bytes(8), [0x90000, 0])
    buf=(int(res['return_r0'],16)+0xFFFF)&~0xFFFF
    note('buffer', hex(buf))
    packet='T05thread:'+res['return_cpu']+';'
    for off in range(0,len(EXFILE),0x800):
        chunk=EXFILE[off:off+0x800]; assert cam.remote.command(f'M{buf+off:x},{len(chunk):x}:'+chunk.hex())=='OK'
    assert cam.remote.memory(buf,16)==EXFILE[:16]
    # state the accept step (0x101B5ECC) would have left: one EX file, internal type 2
    DESC=0xa2556bf8; CTX=0xa18d1a80
    before=dict(desc=cam.remote.memory(DESC,0x40).hex(), ctx=cam.remote.memory(CTX,0x40).hex())
    note('desc before', before['desc']); note('ctx before', before['ctx'])
    cam.remote.command(f'M{DESC+8:x},4:'+struct.pack('<I',1).hex())
    cam.remote.command(f'M{DESC+0xc:x},1:02')
    cam.remote.command(f'M{CTX+0x2c:x},4:'+struct.pack('<I',0x80002).hex())
    cam.remote.command(f'M{CTX:x},1:01')
    def load_ok(a, g):  # card loader 0x101B6CCE: data already staged, report success
        struct.pack_into('<I',g,0,1); struct.pack_into('<I',g,60,int(a['r14'],16)&~1)
        cpsr=struct.unpack_from('<I',g,64)[0]; struct.pack_into('<I',g,64,cpsr|0x20 if int(a['r14'],16)&1 else cpsr)
        note('loader intercepted, dest', a['r0'], 'len', a['r1'])
    rc=call(packet, 0x101B6E4E, [buf], {0x101B6CCE: load_ok})
    note('commit 0x101B6E4E returned', rc, 'staged ptr', cam.remote.memory(0xa2556c30,4).hex())
    log_mark=Path(cam.live_log).stat().st_size
    rc2=call(packet, 0x101B7294, [0x101f368d, 0])
    note('EX stage 0x101B7294 returned', rc2)
    # Instrument MAIN's EX driver: breakpoints on request stubs, packer, DMA framer,
    # response handler; read watchpoints on the staged image (sector 0 vs app start).
    r=cam.remote
    BPS={0x10058874:'req-boot-0x20000',0x100588C0:'req-0x40000',0x10058904:'req-0x80000',
         0x100586F0:'response-handler',0x10068D36:'cmd-packer',0x100580DA:'dma-framer',0x1005B268:'dma-driver'}
    hits={k:0 for k in BPS}; events=[]
    for a in BPS: assert r.command(f'Z1,{a:x},2')=='OK'
    watches=[(buf,4,'img+0 (sector 0)'),(buf+0x20000,4,'img+0x20000 (app start)')]
    for a,n,_ in watches: note('watch', hex(a), r.command(f'Z3,{a:x},{n:x}'))
    deadline=time.time()+float(sys.argv[3])
    r.sock.settimeout(5)
    while time.time()<deadline and len(events)<120:
        r.send('c')
        try:
            got=r.receive()
        except Exception:
            r.sock.sendall(b'\x03'); got=r.receive(); 
        if 'thread:' not in got: continue
        th=got.split('thread:')[1].split(';')[0]; r.command('Hg'+th)
        a=r.registers(); pc=int(a['r15'],16)
        ev=dict(pc=hex(pc), lr=a['r14'], r0=a['r0'], r1=a['r1'], r2=a['r2'], r3=a['r3'], stop=got[:60])
        if pc in BPS:
            ev['what']=BPS[pc]; hits[pc]+=1
            if hits[pc]>=6: r.command(f'z1,{pc:x},2')
        elif 'rwatch:' in got or 'awatch:' in got or 'watch:' in got:
            wa=int(got.split('watch:')[1].split(';')[0],16)
            ev['what']='read '+next((d for x,n,d in watches if x<=wa<x+n),hex(wa))
            r.command(f'z3,{wa:x},4'); watches=[w for w in watches if w[0]!=wa]
            stk=r.memory(int(a['r13'],16),0x40); ev['stack']=[hex(x) for x in struct.unpack('<16I',stk) if 0x10020000<=x<0x12000000]
        else:
            continue
        events.append(ev); note(json.dumps(ev))
    (OUT/'events.json').write_text(json.dumps(events,indent=1))
    note('hit counts', {BPS[k]:v for k,v in hits.items()})
    note('unfired watches', [d for _,_,d in watches])
finally:
    (OUT/'dry-run.txt').write_text('\n'.join(log))
    if cam.proc and cam.proc.poll() is None: cam.proc.terminate()
