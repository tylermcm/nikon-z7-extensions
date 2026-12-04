"""Live-view boost probe (lv_boost.h): offline emulator audit (MIT).

Loads the compiled module on the original-Z7 host loader in the same fixture as
audit_z7_pixel_nikon (NikonUnit), ticks the module worker so it relocates upload
worker A (0x100D6131, slot 0xA1D87FFC), then drives Nikon-format messages
through the installed slot hook. The relocated worker A runs end to end; its
natives (uploader 0x100D59C6, tail targets 0x100D56EC / 0x100D5F22, B-busy
0x100D6876, pause-B 0x100D60EE and the message callback) are answered by the
fixture and recorded. Checks: install, the relocated copy against the stock
span (every patched site decoded by kind, capstone sweep of worker A), refusals,
the +2 EV live path with the double buffer, pass-through cases and the
A:\\Z7LVB.DAT log. No camera, no card.
"""
import argparse,hashlib,json,re,struct,sys,time,traceback
from pathlib import Path
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from unicorn import UC_HOOK_CODE
import audit_z7_pixel_nikon as nikon
from audit_z7_pixel_nikon import NikonUnit,snapshot,REPLY
from audit_z7_lcd_shutter_sound import WAV,wav
from audit_z7_lcd_grid_persistence import NEW,v3record
from audit_z7_settings_files import PATHS
from audit_z7_vr_move import SLOT,BUSY
from build_z7_module_host import STATE

ROOT=Path(nikon.__file__).resolve().parents[1]
STOCK=ROOT/'.private/builds/20261020-laptop-01/stock-main.bin'
HEADER=ROOT/'z7-native-modules/plugins/lv_boost.h'
FW=0x10020000
LVB_SLOT,LVB_NATIVE=0xa1d87ffc,0x100d6131
SPAN,SPAN_BYTES,SPAN_HASH,ENTRY,A_END=0x100d6024,0x310,0xd20be832,0x10c,0x208
UPLOADER,TAIL_OTHER,TAIL_DONE,B_BUSY,PAUSE_B=0x100d59c6,0x100d56ec,0x100d5f22,0x100d6876,0x100d60ee
NATIVES={UPLOADER,TAIL_OTHER,TAIL_DONE,B_BUSY,PAUSE_B,REPLY}
ST,H1_AT,H2_AT=0xa180b694,0xa180b698,0xa180b69c
H1,H2=0xa3c81000,0xa3c82000          # fixture handle values (h1 live, h2 photo)
D8,A11=0xa24f1828,0xa24f17b8
LVB_PATH='A:'+chr(92)+'Z7LVB.DAT'
CODE0,CODE1,CODE3=0x42170801,0x42170802,0x42170803   # worker A: code 0, code 1 (live), follow-up
DONE=0x42170802                                       # callback code after a good upload
ARG=0x5150                                            # msg+0x18, the callback's argument
BL,BW,B16=0,1,2
KIND={BL:'BL',BW:'B.W',B16:'B16'}
# Expected sites from WORKER_A_MAP.md 4.2 (offsets from SPAN); target 0 = uploader.
SITES=((0x13a,0x100d56ed,BW),(0x144,0x100d6877,BL),(0x152,0x100d60ef,BL),(0x15e,0,BL),(0x174,0,BL),(0x186,0,BL),
       (0x198,0x100d5f23,B16),(0x1ba,0x100d6877,BL),(0x1c2,0x100d60ef,BL),(0x1ce,0,BL),(0x1de,0,BL))
ROOT_WORDS,TABLE,NODES,RECORDS=53,66,65,64
AT=(0,1,2,16,32,64)
REC_FMT='<13I18H';REC_BYTES=struct.calcsize(REC_FMT);HEAD_FMT='<12I';HEAD_BYTES=struct.calcsize(HEAD_FMT)


def fnv(data):
    h=2166136261
    for b in data:h=((h^b)*16777619)&0xffffffff
    return h


def curve_formula():
    """+2 EV shoulder y = 4095*4x/(4095+3x), x = 64*i, last node x = 4095, rounded."""
    out=[]
    for i in range(NODES):
        x=4095 if i==NODES-1 else 64*i;num,den=4095*4*x,4095+3*x
        out.append((2*num+den)//(2*den))
    return out


def header_curve():
    if not HEADER.is_file():return None
    m=re.search(r'lvb_curve\[LVB_NODES\]=\{([^}]*)\}',HEADER.read_text())
    return [int(v) for v in m.group(1).replace('\n',' ').split(',') if v.strip()] if m else None


def boost(curve,v):
    i,f=v>>6,v&63
    if i>=NODES-1:return curve[NODES-1]
    return curve[i]+(((curve[i+1]-curve[i])*f+32)>>6)


def branch_target(data,off,kind,addr):
    """Target of a Thumb BL / B.W (T1/T4) / 16-bit B (T2) at data[off], or None if not that encoding."""
    h1,=struct.unpack_from('<H',data,off)
    if kind==B16:
        if h1&0xf800!=0xe000:return None
        imm=(h1&0x7ff)<<1
        return addr+4+(imm-0x1000 if imm&0x800 else imm)
    h2,=struct.unpack_from('<H',data,off+2)
    if h1&0xf800!=0xf000 or h2&0xd000!=(0xd000 if kind==BL else 0x9000):return None
    s=(h1>>10)&1;j1=(h2>>13)&1;j2=(h2>>11)&1
    o=(s<<24)|((1^(j1^s))<<23)|((1^(j2^s))<<22)|((h1&0x3ff)<<12)|((h2&0x7ff)<<1)
    return addr+4+(o-(1<<25) if s else o)


def sweep(data,addr):
    """Capstone linear sweep of worker A: (exits, literals, decoded bytes)."""
    md=Cs(CS_ARCH_ARM,CS_MODE_THUMB);exits=[];literals=[];size=0
    for i in md.disasm(data,addr):
        size+=i.size;off=i.address-addr
        if i.mnemonic in ('b','b.w','bl','blx','cbz','cbnz') or re.fullmatch(r'b(eq|ne|cs|hs|cc|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le)(\.w|\.n)?',i.mnemonic):
            m=re.search(r'#(-?0x[0-9a-f]+)$',i.op_str)
            if m:
                t=int(m.group(1),16)
                if not addr<=t<addr+len(data):
                    kind=BL if i.mnemonic=='bl' else (BW if i.size==4 else B16) if i.mnemonic in ('b','b.w') else 'cond'
                    exits.append((off,kind,t))
        m=re.search(r'\[pc, #(-?0x[0-9a-f]+|-?\d+)\]',i.op_str)
        if m:literals.append((off,((i.address+4)&~3)+int(m.group(1),0)))
    return exits,literals,size


def u32s(f,a,n):return list(struct.unpack('<%dI'%n,bytes(f.u.mem_read(a,4*n))))
def u16s(f,a,n):return list(struct.unpack('<%dH'%n,bytes(f.u.mem_read(a,2*n))))


class Live:
    """A worker A message, Nikon's 53-word root, its matrix block and the RGB pointer array.

    Live layout (WORKER_A_MAP 5.4): pointers 1/3/5 into one 6x0x84 block, 0/2/4 null,
    66 u16 per table (65 nodes, index 65 = 0 on the camera)."""
    T1=[64*k for k in range(64)]+[4095,0]                                    # camera identity layout
    T3=[min(4095,(k*4095)//64+(k*37)%23) for k in range(NODES)]+[7]           # off-grid nodes: exercises interpolation
    T5=[(4095*k*k)//4096 for k in range(NODES)]+[0x0abc]                      # curved, distinct 66th entry
    def __init__(self,f,base=0xa3c00000,selector=1,mask=0x2a,root51=0,tables=None,root25=True):
        try:f.u.mem_write(base,bytes(16))
        except Exception:f.u.mem_map(base,0x100000)
        f.u.mem_write(base,bytes(0x4000))
        self.f=f;self.msg,self.root,self.matrix,self.rgbv,self.blk=base,base+0x100,base+0x400,base+0x500,base+0x1000
        self.words=[0x4000+i for i in range(ROOT_WORDS)];self.words[21]=self.matrix;self.words[25]=self.rgbv if root25 else 0
        self.words[26]=base+0x600;self.words[51]=root51;self.words[52]=0
        f.u.mem_write(self.root,struct.pack('<53I',*self.words))
        mat=bytearray(range(176));mat[0x3a]=selector;f.u.mem_write(self.matrix,bytes(mat))
        self.ptrs=[self.blk+0x84*i if mask>>i&1 else 0 for i in range(6)]
        f.u.mem_write(self.rgbv,struct.pack('<6I',*self.ptrs))
        self.tables=dict(tables or {1:self.T1,3:self.T3,5:self.T5})
        for i in range(6):f.u.mem_write(self.blk+0x84*i,struct.pack('<66H',*(self.tables[i] if i in self.tables else [0xffff]*TABLE)))
    def set_table(self,i,vals):self.tables[i]=vals;self.f.u.mem_write(self.blk+0x84*i,struct.pack('<66H',*vals))
    def message(self,code):
        self.f.u.mem_write(self.msg,struct.pack('<7I',0x11,0x22,0x33,REPLY|1,code,self.root,ARG));return self.msg
    def nikon(self):return bytes(self.f.u.mem_read(self.root,self.blk+6*0x84-self.root))   # root, matrix, pointers, tables
    def nodes(self):return [[self.tables[i][j] for j in AT] for i in (1,3,5)]


def main():
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host',type=Path,required=True,help='module host build directory (module-host.emulator.*)')
    p.add_argument('--module',type=Path,required=True,help='built --lv-boost module directory (Z7APP.BIN, module.json)')
    p.add_argument('--output',type=Path,required=True,help='result JSON (a new file under .private/)')
    p.add_argument('--clip',type=Path,help='shutter WAV the fixture serves (default: a synthetic clip)')
    p.add_argument('--stock',type=Path,default=STOCK,help='stock C 3.80 main image, for the span comparison (default: %(default)s)')
    a=p.parse_args();t0=time.time()
    from prepare_flash_review import require_private_output
    out=require_private_output(a.output)   # results stay under .private/, never overwritten
    out.parent.mkdir(parents=True,exist_ok=True)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert m['configuration'].get('lv_boost') and m['configuration']['pixel_nikon_menu'],'not an --lv-boost build'
    clip=a.clip.read_bytes() if a.clip else wav([((i*37)%20000)-10000 for i in range(4800)])
    results=[];notes=[]
    def check(name,ok,detail=None):
        results.append(dict(name=name,passed=bool(ok),**({'detail':detail} if detail is not None and not ok else {})))
        print(('PASS ' if ok else 'FAIL ')+name+('' if ok or detail is None else '  '+json.dumps(detail,default=hex)),flush=True)
    def note(text):notes.append(text);print('NOTE '+text,flush=True)

    # Fixture: exactly audit_z7_pixel_nikon's load(), plus the d8/a11 property page and Z7LVB.DAT capture.
    NikonUnit.sound_files={WAV:clip}
    f=NikonUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
    f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
    f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
    f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
    assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
    f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
    f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
    f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
    f.extra_prefixes=tuple(f.extra_prefixes)+(LVB_PATH,)
    try:f.u.mem_read(D8,4)
    except Exception:f.u.mem_map(D8&~0xffff,0x10000)   # d8/a11 property words (camera RAM; unmapped in the base fixture)
    f.u.mem_write(H1_AT,struct.pack('<2I',H1,H2));f.u.mem_write(D8,struct.pack('<I',1));f.u.mem_write(A11,struct.pack('<I',0))
    print('loaded in %.0f s, module base 0x%08x'%(time.time()-t0,f.base),flush=True)
    restore=snapshot(f)
    B=f.base
    def S(n):return B+symbols[n]
    def word(n):return f.read(S(n))
    def put(n,v):f.write(S(n),v)
    def tick(n=1):
        for _ in range(n):f.call(h['symbols']['z7_module_worker_tick'])
    def now():return (f.clock_offset+sum(f.delays)+f.processing_ms)&0xffffffff
    code=S('lvb_code');hook=S('z7_lvb_hook')|1;upload=S('z7_lvb_upload')|1
    visited=set()
    f.u.hook_add(UC_HOOK_CODE,lambda uc,addr,size,user:visited.add(addr),None,code,code+SPAN_BYTES+8*len(SITES))
    stock_emu=bytes(f.u.mem_read(SPAN,SPAN_BYTES))
    def install():
        assert restore() is f
        f.u.mem_write(LVB_SLOT,struct.pack('<I',LVB_NATIVE));tick()
        f.tint_stubs=set(NATIVES);f.tint_calls=[]
    def run(addr,*args):
        f.tint_calls=[];r=f.call(addr,*args);return r,list(f.tint_calls)
    def ups(calls):return [c for c in calls if c[0]==UPLOADER]

    # 1. Install.
    def install_checks():
        restore()
        f.u.mem_write(LVB_SLOT,struct.pack('<I',LVB_NATIVE));tick()
        check('install-prepared-and-installed',word('z7_lvb_prepared')==1 and word('z7_lvb_installed')==1,
              dict(prepared=word('z7_lvb_prepared'),installed=word('z7_lvb_installed')))
        check('install-slot-holds-hook',f.read(LVB_SLOT)==hook,dict(slot=f.read(LVB_SLOT),hook=hook))
        check('install-target-is-copy-plus-0x10C-thumb',word('z7_lvb_target')==(code+ENTRY)|1,dict(target=word('z7_lvb_target'),want=(code+ENTRY)|1))
        tick(3)
        check('install-runs-once-and-no-log-without-uploads',word('z7_lvb_installed')==1 and f.read(LVB_SLOT)==hook and LVB_PATH not in f.sound_files)

    # 2. Relocation.
    def relocation_checks():
        restore();f.u.mem_write(LVB_SLOT,struct.pack('<I',LVB_NATIVE));tick()
        stock_file=a.stock.read_bytes()[SPAN-FW:SPAN-FW+SPAN_BYTES] if a.stock and a.stock.is_file() else None
        check('stock-span-hash-0xD20BE832-and-equals-stock-image',fnv(stock_emu)==SPAN_HASH and (stock_file is None or stock_file==stock_emu),
              dict(hash=fnv(stock_emu),stock_image=str(a.stock) if stock_file else 'not available'))
        if stock_file is None:note('stock image not found; span compared with the host emulator image only')
        # Independent derivation of worker A's exits from the stock span.
        exits,lits,size=sweep(stock_emu[ENTRY:A_END],SPAN+ENTRY)
        derived=[(o+ENTRY,k,t) for o,k,t in exits]
        want=[(o,k,(t or UPLOADER|1)&~1) for o,t,k in SITES]
        check('stock-worker-A-has-exactly-the-mapped-11-exits',size==A_END-ENTRY and derived==want and
              all(SPAN<=l<SPAN+SPAN_BYTES for _,l in lits),dict(size=size,derived=[(hex(o),KIND.get(k,k),hex(t)) for o,k,t in derived]))
        table=[tuple(u32s(f,S('lvb_calls')+12*i,3)) for i in range(len(SITES))]
        check('module-lvb_calls-table-matches-stock-branches',table==[(o,t,k) for o,t,k in SITES],[[hex(x) for x in r] for r in table])
        image=bytes(f.u.mem_read(code,SPAN_BYTES+8*len(SITES)))
        patched=set()
        for o,_,k in SITES:patched.update(range(o,o+(2 if k==B16 else 4)))
        diff=[i for i in range(SPAN_BYTES) if image[i]!=stock_emu[i]]
        check('copy-equals-stock-except-at-the-11-sites',set(diff)<=patched and image[0x19a:0x19c]==stock_emu[0x19a:0x19c],
              dict(outside=[hex(i) for i in diff if i not in patched][:16]))
        bad=[]
        for i,(o,t,k) in enumerate(SITES):
            stub=code+SPAN_BYTES+8*i
            native=branch_target(stock_emu,o,k,SPAN+o)
            got=branch_target(image,o,k,code+o)
            hw=struct.unpack_from('<HHI',image,SPAN_BYTES+8*i)
            want_word=upload if t==0 else t
            ok=native is not None and (native|1)==((t or UPLOADER)|1) and got==stub and hw[:2]==(0xf8df,0xf000) and hw[2]==want_word
            if not ok:bad.append(dict(site=hex(o),kind=KIND[k],native=native,got=got,stub=stub,stub_words=hw,want=want_word))
        check('each-site-decodes-by-kind-to-its-ldr-pc-stub-and-target',not bad,bad)
        exits2,lits2,size2=sweep(image[ENTRY:A_END],code+ENTRY)
        stubs={code+SPAN_BYTES+8*i for i in range(len(SITES))}
        check('copy-worker-A-only-leaves-through-stubs-and-literals-stay-in-copy',size2==A_END-ENTRY and
              [(o+ENTRY,k) for o,k,_ in exits2]==[(o,k) for o,_,k in SITES] and all(t in stubs for _,_,t in exits2) and
              all(code<=l<code+SPAN_BYTES and image[l-code:l-code+4]==stock_emu[l-code:l-code+4] for _,l in lits2),
              dict(exits=[(hex(o),KIND.get(k,k),hex(t)) for o,k,t in exits2]))

    # 3. Refusals.
    def refusal_checks():
        restore();f.u.mem_write(LVB_SLOT,struct.pack('<I',0x10123457));tick(2)
        check('foreign-slot-left-alone-nothing-installed',f.read(LVB_SLOT)==0x10123457 and word('z7_lvb_installed')==0 and
              word('z7_lvb_prepared')==0 and word('z7_lvb_target')==LVB_NATIVE and LVB_PATH not in f.sound_files and
              not any(u32s(f,code,SPAN_BYTES//4)),dict(installed=word('z7_lvb_installed'),prepared=word('z7_lvb_prepared'),slot=f.read(LVB_SLOT)))
        f.u.mem_write(LVB_SLOT,struct.pack('<I',LVB_NATIVE));tick()
        check('installs-later-once-the-slot-holds-the-stock-entry',f.read(LVB_SLOT)==hook and word('z7_lvb_installed')==1)
        for where in (SPAN+0x1a0,SPAN+SPAN_BYTES-1):
            restore();b=bytes(f.u.mem_read(where,1))[0];f.u.mem_write(where,bytes([b^0x01]))
            f.u.mem_write(LVB_SLOT,struct.pack('<I',LVB_NATIVE));tick()
            data=f.sound_files.get(LVB_PATH,b'')
            head=struct.unpack_from(HEAD_FMT,data) if len(data)>=HEAD_BYTES else ()
            check('corrupt-span-byte-+0x%x-refused-slot-unchanged'%(where-SPAN),word('z7_lvb_prepared')==2 and word('z7_lvb_installed')==2 and
                  f.read(LVB_SLOT)==LVB_NATIVE and word('z7_lvb_target')==LVB_NATIVE and not any(u32s(f,code,SPAN_BYTES//4)),
                  dict(prepared=word('z7_lvb_prepared'),installed=word('z7_lvb_installed'),slot=f.read(LVB_SLOT)))
            check('corrupt-span-byte-+0x%x-refusal-reported-in-Z7LVB.DAT'%(where-SPAN),len(data)==HEAD_BYTES+RECORDS*REC_BYTES and
                  head[:3]==(0x564c375a,1,REC_BYTES) and head[8:10]==(2,2) and head[4]==0 and head[11]==0,dict(bytes=len(data),head=head))
            tick(2);check('corrupt-span-byte-+0x%x-never-retried'%(where-SPAN),word('z7_lvb_prepared')==2 and f.read(LVB_SLOT)==LVB_NATIVE and word('z7_lvb_saves')==1)

    # Every one of the 11 sites, through the installed hook (A's five message paths).
    def path_checks():
        install();visited.clear()
        L=Live(f);rec=[]
        def go(code_,root51):
            f.u.mem_write(L.root+4*51,struct.pack('<I',root51))
            r,calls=run(hook,L.message(code_));rec.append(calls);return [(c[0],)+c[1:] for c in calls]
        p1=go(CODE1,0);p2=go(CODE3,0);p3=go(CODE0,0);p4=go(CODE1,1);p5=go(CODE0,1)
        sig=lambda calls:[(c[0],c[1]) if c[0]!=UPLOADER else (c[0],c[1],c[3],c[4]) for c in calls]
        want={'code1-live':[(UPLOADER,H1,1,0),(REPLY,DONE)],'code3-follow-up':[(TAIL_OTHER,H1)],
              'code0':[(UPLOADER,H1,1,1),(TAIL_DONE,H1)],'code1-root51':[(B_BUSY,0),(PAUSE_B,0),(UPLOADER,H1,1,0),(UPLOADER,H2,0,0),(REPLY,DONE)],
              'code0-root51':[(B_BUSY,0),(PAUSE_B,0),(UPLOADER,H1,1,1),(UPLOADER,H2,0,0),(TAIL_DONE,H1)]}
        got=dict(zip(want,(sig(c) for c in (p1,p2,p3,p4,p5))))
        # Normalise the native helper calls' r0 (not an argument).
        for k in got:got[k]=[(c[0],0) if c[0] in (B_BUSY,PAUSE_B) else c for c in got[k]]
        tails_ok=p2[0][1:3]==(H1,L.msg) and p3[-1][1:4]==(H1,L.msg,0) and p5[-1][1:4]==(H1,L.msg,1) and \
                 p1[-1][1:3]==(DONE,ARG) and p4[-1][1:3]==(DONE,ARG)
        h2_nikon=all(c[2]==L.root for c in p4+p5 if c[0]==UPLOADER and c[1]==H2)
        check('relocated-worker-A-five-message-paths-make-the-disassembled-native-calls',got==want and tails_ok and h2_nikon,
              dict(got={k:[[hex(x) for x in c] for c in v] for k,v in got.items()}))
        sites={code+o for o,_,_ in SITES};stubs={code+SPAN_BYTES+8*i for i in range(len(SITES))}
        check('all-11-sites-and-stubs-executed',sites<=visited and stubs<=visited,
              dict(missing=[hex(x-code) for x in sorted((sites|stubs)-visited)]))

    # 4. Live boost path (end to end through the hook), and 6. the log.
    expected=[]
    curve_hdr=header_curve();curve_mod=u16s(f,S('lvb_curve'),NODES);curve=curve_hdr or curve_formula()
    def live_and_log_checks():
        check('boost-curve-header-equals-module-and-formula',curve_mod==curve and curve==curve_formula() and (curve_hdr is None or curve_hdr==curve_mod),
              dict(module=curve_mod[:8],formula=curve_formula()[:8],header=(curve_hdr or [])[:8]))
        if curve_hdr is None:note('lv_boost.h not found next to tools/; expected curve from the formula')
        install();f.clock_offset=1000;put('z7_lvb_save_ms',0)
        L=Live(f);nikon_before=L.nikon();seq=[0]
        def msg(code_):
            f.clock_offset+=10;seq[0]+=1;ms=now()
            r,calls=run(hook,L.message(code_));return ms,calls
        def exp(ms,live,flags,handle=H1,code_=CODE1,s=None):
            expected.append(dict(ms=ms,message=s or seq[0],msg=L.msg,code=code_,handle=handle,root=L.root,live=live,flags=flags,
                                 d8=f.read(D8),a11=f.read(A11),ptr=[L.ptrs[1],L.ptrs[3],L.ptrs[5]],node=L.nodes()))
        def boosted_tables(tables):return [[boost(curve,v) for v in tables[i][:NODES]]+[tables[i][NODES]] for i in (1,3,5)]
        def copy_ok(copy,b,tables):
            words=u32s(f,copy,ROOT_WORDS);ptrs=u32s(f,words[25],6)
            rgb=[S('lvb_rgb')+132*(3*b+k) for k in range(3)]
            got=[u16s(f,ptrs[2*k+1],TABLE) for k in range(3)]
            return (copy==S('lvb_root')+4*(ROOT_WORDS+3)*b and words[25]==S('lvb_ptrs')+32*b and
                    all(words[i]==L.words[i] for i in range(ROOT_WORDS) if i!=25) and ptrs[0::2]==[0,0,0] and ptrs[1::2]==rgb and
                    got==boosted_tables(tables)),dict(copy=copy,words_diff=[i for i in range(ROOT_WORDS) if words[i]!=L.words[i]],ptrs=ptrs,
                    table_diff=[[j for j in range(TABLE) if got[k][j]!=boosted_tables(tables)[k][j]][:6] for k in range(3)])
        # 1st live message: Nikon's root.
        ms,c=msg(CODE1);u=ups(c);exp(ms,0,1|4)
        check('live-1st-upload-gets-Nikon-root',[x[1:] for x in u]==[(H1,L.root,1,0)] and c[-1][:3]==(REPLY,DONE,ARG) and
              word('z7_lvb_live')==1 and word('z7_lvb_boosted')==0,dict(calls=c,live=word('z7_lvb_live')))
        ms,c=msg(CODE3)   # the camera's follow-up message: +0x13A tail, no upload
        check('follow-up-0x42170803-takes-the-B.W-tail-without-upload',[x[:4] for x in c]==[(TAIL_OTHER,H1,L.msg,0)],c)
        # 2nd live message: module copy.
        ms,c=msg(CODE1);u=ups(c);exp(ms,1,1|2|4)
        copy2=u[0][2] if len(u)==1 else None
        ok,why=copy_ok(copy2,0,L.tables) if copy2 and copy2!=L.root else (False,dict(calls=c))
        check('live-2nd-upload-gets-boosted-copy-root-equal-except-25-tables-1-3-5-boosted-66th-copied',
              ok and u[0][1]==H1 and u[0][3:5]==(1,0) and word('z7_lvb_live')==2 and word('z7_lvb_boosted')==1,why)
        check('live-2nd-Nikon-root-and-tables-unchanged',L.nikon()==nikon_before)
        # Repeat upload call in the same message (direct shim call: no native path uploads h1 twice).
        live,calls_before=word('z7_lvb_live'),word('z7_lvb_calls')
        r,c=run(upload,H1,L.root,1,0);u=ups(c);exp(ms,1,1|2|8,s=seq[0])
        check('repeat-call-same-message-same-copy-live-not-advanced',[x[1:] for x in u]==[(H1,copy2,1,0)] and
              word('z7_lvb_live')==live and word('z7_lvb_boosted')==1 and word('z7_lvb_calls')==calls_before+1,dict(calls=c,live=word('z7_lvb_live')))
        msg(CODE3)
        # 3rd: Nikon's root again; change d8/a11 so the records show them read per call.
        f.u.mem_write(D8,struct.pack('<I',0));f.u.mem_write(A11,struct.pack('<I',1))
        ms,c=msg(CODE1);u=ups(c);exp(ms,2,1|4)
        check('live-3rd-upload-gets-Nikon-root',[x[1:] for x in u]==[(H1,L.root,1,0)] and word('z7_lvb_live')==3 and word('z7_lvb_boosted')==1,c)
        msg(CODE3)
        # 4th: other half of the double buffer; Nikon's table 1 changed (a Dream-like curve) so the copy is recomputed.
        buf0=bytes(f.u.mem_read(S('lvb_root'),4*(ROOT_WORDS+3)))+bytes(f.u.mem_read(S('lvb_ptrs'),32))+bytes(f.u.mem_read(S('lvb_rgb'),3*132))
        L.set_table(1,[min(4095,(4095*k)//64+5) for k in range(NODES)]+[0]);nikon_before=L.nikon()
        ms,c=msg(CODE1);u=ups(c);exp(ms,3,1|2|4)
        copy4=u[0][2] if len(u)==1 else None
        ok,why=copy_ok(copy4,1,L.tables) if copy4 and copy4 not in (L.root,copy2) else (False,dict(calls=c,copy2=copy2))
        buf0_after=bytes(f.u.mem_read(S('lvb_root'),4*(ROOT_WORDS+3)))+bytes(f.u.mem_read(S('lvb_ptrs'),32))+bytes(f.u.mem_read(S('lvb_rgb'),3*132))
        check('live-4th-upload-uses-the-other-buffer-and-leaves-buffer-0',ok and word('z7_lvb_live')==4 and word('z7_lvb_boosted')==2 and buf0_after==buf0,why)
        check('live-4th-Nikon-root-and-tables-unchanged',L.nikon()==nikon_before)
        # 6. Log.
        tick()
        check('log-waits-for-three-quiet-seconds',LVB_PATH not in f.sound_files,dict(now=now(),last=word('z7_lvb_last_ms')))
        f.clock_offset+=3100;tick()
        data=f.sound_files.get(LVB_PATH,b'')
        head=struct.unpack_from(HEAD_FMT,data) if len(data)>=HEAD_BYTES else ()
        n=len(expected)
        want_head=(0x564c375a,1,REC_BYTES,seq[0],n,4,2,0,1,1,0,n)
        check('log-Z7LVB.DAT-saved-after-quiet-window',len(data)==HEAD_BYTES+RECORDS*REC_BYTES and word('z7_lvb_saves')==1 and
              word('z7_lvb_written')==n,dict(bytes=len(data),want=HEAD_BYTES+RECORDS*REC_BYTES,saves=word('z7_lvb_saves'),errors=word('z7_lvb_save_errors')))
        check('log-header-magic-version-record-size-and-counters',head==want_head,dict(got=head,want=want_head))
        recs=[]
        for k in range(min(n,RECORDS)) if len(data)>=HEAD_BYTES+RECORDS*REC_BYTES else ():
            v=struct.unpack_from(REC_FMT,data,HEAD_BYTES+REC_BYTES*k)
            recs.append(dict(ms=v[0],message=v[1],msg=v[2],code=v[3],handle=v[4],root=v[5],live=v[6],flags=v[7],d8=v[8],a11=v[9],
                             ptr=list(v[10:13]),node=[list(v[13+6*i:19+6*i]) for i in range(3)]))
        bad=[(k,{x:(r[x],e[x]) for x in e if r[x]!=e[x]}) for k,(r,e) in enumerate(zip(recs,expected)) if r!=e]
        check('log-records-match-the-uploads-handle-root-flags-nodes',len(recs)==n and not bad,dict(bad=bad[:4],records=len(recs)))
        rest=data[HEAD_BYTES+REC_BYTES*n:]
        check('log-unused-records-zero',rest==bytes(len(rest)))
        f.clock_offset+=20000;tick(2)
        check('log-not-rewritten-without-new-uploads',word('z7_lvb_saves')==1)
        # 70 more live messages: the file keeps the first 16 records and the latest 48 (ring).
        seqs=[e['message'] for e in expected]
        for _ in range(70):
            f.clock_offset+=1;seq[0]+=1;run(hook,L.message(CODE1));seqs.append(seq[0])
        f.clock_offset+=3100;tick()
        data=f.sound_files.get(LVB_PATH,b'')
        head=struct.unpack_from(HEAD_FMT,data) if len(data)>=HEAD_BYTES else ()
        got=sorted(struct.unpack_from('<I',data,HEAD_BYTES+REC_BYTES*k+4)[0] for k in range(RECORDS)) if len(data)==HEAD_BYTES+RECORDS*REC_BYTES else []
        total=len(seqs)
        check('log-keeps-first-16-and-latest-48-records',word('z7_lvb_saves')==2 and head[4]==total and head[10]==1 and head[11]==RECORDS and
              got==sorted(seqs[:16]+seqs[-48:]),dict(head=head,got=got[:20]))

    # 5. Pass-through cases: each one set up where the next live upload would be boosted.
    def pass_checks():
        install();f.clock_offset=1000
        def case(name,via_hook=True,**kw):
            put('z7_lvb_live',1);boosted=word('z7_lvb_boosted');passed=word('z7_lvb_passed')
            L=Live(f,**kw);before=L.nikon()
            if via_hook:r,c=run(hook,L.message(CODE1));u=ups(c)
            else:
                f.call(S('z7_lvb_message'),L.message(CODE1));r,c=run(upload,H2,L.root,0,0);u=ups(c)
            return L,u,boosted,passed,before
        # Photo handle h2: direct shim call in its own message, and A's root[51]!=0 path (h1 then h2 in one message).
        L,u,b,pz,before=case('h2',via_hook=False)
        check('pass-photo-handle-h2-gets-Nikon-root',[x[1:] for x in u]==[(H2,L.root,0,0)] and word('z7_lvb_boosted')==b and
              word('z7_lvb_passed')==pz+1 and word('z7_lvb_live')==1 and L.nikon()==before,u)
        L,u,b,pz,before=case('h2-path',root51=1)
        h2=[x for x in u if x[1]==H2];h1=[x for x in u if x[1]==H1]
        check('pass-photo-handle-h2-on-root51-path-gets-Nikon-root-while-h1-is-boosted',len(h2)==1 and h2[0][2]==L.root and
              len(h1)==1 and h1[0][2]!=L.root and word('z7_lvb_boosted')==b+1 and L.nikon()==before,u)
        for name,kw,live_after in (('selector-0',dict(selector=0),1),('pointer-0-non-null',dict(mask=0x2b),2),
                                   ('pointer-2-non-null',dict(mask=0x2e),2),('pointer-4-non-null',dict(mask=0x3a),2),
                                   ('matrix-only-root25-null',dict(root25=False),1)):
            L,u,b,pz,before=case(name,**kw)
            check('pass-%s-gets-Nikon-root'%name,[x[1:] for x in u]==[(H1,L.root,1,0)] and word('z7_lvb_boosted')==b and
                  word('z7_lvb_passed')==pz+1 and word('z7_lvb_live')==live_after and L.nikon()==before,
                  dict(ups=u,live=word('z7_lvb_live'),passed=word('z7_lvb_passed')-pz))
        t3=list(Live.T3);t3[40]=4096
        L,u,b,pz,before=case('node',tables={1:Live.T1,3:t3,5:Live.T5})
        check('pass-node-above-4095-gets-Nikon-root',[x[1:] for x in u]==[(H1,L.root,1,0)] and word('z7_lvb_boosted')==b and
              word('z7_lvb_passed')==pz+1 and word('z7_lvb_live')==2 and L.nikon()==before,dict(ups=u))
        # Flags recorded for the refusals: 0 for the gate before the live count, 1 (live, tables not ok) after it.
        n=word('z7_lvb_calls');recs=[struct.unpack_from('<8I',bytes(f.u.mem_read(S('z7_lvb_log')+HEAD_BYTES+REC_BYTES*k,32))) for k in range(n)]
        got=[(r[4],r[6],r[7]) for r in recs]
        want=[(H2,0xffffffff,0),(H1,1,7),(H2,0xffffffff,0),(H1,0xffffffff,0),(H1,1,1),(H1,1,1),(H1,1,1),(H1,0xffffffff,0),(H1,1,1)]
        check('pass-records-handle-live-flags',got==want,dict(got=got,want=want))

    groups=(('install',install_checks),('relocation',relocation_checks),('refusal',refusal_checks),('paths',path_checks),
            ('live-and-log',live_and_log_checks),('pass-through',pass_checks))
    for name,fn in groups:
        try:fn()
        except Exception as e:
            traceback.print_exc();check('%s-group-completed'%name,False,repr(e))
    f.tint_stubs=None
    # Observation (not a check): z7_lvb_save_ms starts at 0, so once uptime passes 10 s the BUSY clause
    # saves at the first worker tick after an upload, before the quiet window.
    try:
        install();f.clock_offset=60000;L=Live(f);run(hook,L.message(CODE1));tick()
        note('with uptime 60 s, Z7LVB.DAT %s at the first tick after one upload (quiet 0 ms)'%('was saved' if LVB_PATH in f.sound_files else 'was not saved'))
    except Exception as e:note('busy-clause observation failed: %r'%e)
    failed=[r['name'] for r in results if not r['passed']]
    report=dict(passed=not failed,count=len(results),failed=failed,checks=results,notes=notes,
                approach='end-to-end: relocated worker A driven through the installed slot hook with its natives intercepted; '
                         'the same-message repeat is a direct z7_lvb_upload call, and the h2 pass-through is checked both ways',
                module=str(a.module),module_sha256=m['module_sha256'],host_main_sha256=h['main_payload_sha256'],
                seconds=round(time.time()-t0),camera_access=False,card_written=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2,default=lambda x:hex(x) if isinstance(x,int) else str(x))+'\n',encoding='utf-8')
    print('%s: %d/%d checks passed in %d s'%('PASSED' if not failed else 'FAILED',len(results)-len(failed),len(results),report['seconds']),flush=True)
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
