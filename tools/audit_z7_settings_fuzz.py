"""Damaged settings files and stray writes: offline audit of the AF modules (MIT).

Fixture: the Wide-L audit's (AfAware on the installed host, Nikon's AF
tables filled from the host's own ROM). For each of A:\\Z7AFB.DAT and
A:\\Z7WAF.DAT the module is loaded with a damaged or hostile file:
missing, empty, every truncation of a valid record, a valid record with
trailing bytes, every single-bit flip of a valid record, valid framing with
out-of-range values (with a matching check word), and seeded random files.
For every case:
 - the loader reads once into its own 64-byte buffer, accepts only a file
   of exactly 16 bytes, and never writes the file back on its own;
 - the result is either the exact valid record or the default (all OFF /
   Nikon), never a partly-applied value;
 - after the worker runs, bank A and the live block hold Nikon's rows or the
   exact model rows of the loaded preset, and AF-area writes are only legal
   values;
 - no store made by the module's own code lands in Nikon RAM
   (0xA0000000-0xA3FFFFFF) outside the nine Wide-L rows of bank A and the
   live block, or (from readouts_before only) the readout-descriptor words
   the display presets rewrite by design. Its own memory and stack are elsewhere (fixture arena).
   Anything else is reported by address and fails the audit. (A hook over
   all of memory upsets the fixture's code hooks, so the guard covers Nikon
   RAM only.)
A final pass walks the AF page through every value with the same write
guard. No camera, no card.
"""
import argparse,hashlib,json,random,struct,sys
from multiprocessing import Pool
from pathlib import Path
from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC
import audit_z7_lcd_af_buttons as afb
from audit_z7_lcd_af_buttons import AfAware
from audit_z7_lcd_shutter_sound import WAV
import audit_z7_lcd_shutter_sound as shutter
from audit_z7_lcd_grid_persistence import NEW,OBJECT,v3record
from audit_z7_settings_files import PATHS
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output
import z7_af_geometry as G

AFB='A:'+chr(92)+'Z7AFB.DAT'
WAF='A:'+chr(92)+'Z7WAF.DAT'
PAGE=0xa2360000
MAGIC={AFB:(0x42464137,0x5a5a5a5a),WAF:(0x46415737,0x3c3c3c3c)}
LEGAL_AREAS={0,1,2,3,4,6}
ROOT=Path(__file__).resolve().parents[1]


def readout_slots():
    """Nikon readout-descriptor words the display-preset feature rewrites by
    design (display_readouts_policy.h: descriptor + 4 + 12*bank, banks 0-1),
    from every readout_descriptors table in the module sources."""
    import re
    slots=set()
    for name in ('display_readouts_policy.h','display_other_bindings.h'):
        text=(ROOT/'z7-native-modules/examples'/name).read_text()
        for table in re.findall(r'readout_descriptors\[READOUT_COUNT\]\s*=\s*\{([^}]*)\}',text):
            for d in re.findall(r'0x([0-9a-fA-F]{8})u',table):
                slots|={int(d,16)+4,int(d,16)+16}
    assert slots
    return slots


def checkword(path,value):
    magic,salt=MAGIC[path]
    return (magic^(1<<8)^((value*0x9e3779b1)&0xffffffff)^salt)&0xffffffff


def record(path,value,magic=None,version=1,check=None):
    m=MAGIC[path][0] if magic is None else magic
    return struct.pack('<4I',m,version,value,checkword(path,value) if check is None else check)


def afb_valid(state):
    return state>>15==0 and all((state>>(3*r))&7<7 for r in range(5))


def cases(seed,randoms,flips_per_byte):
    rng=random.Random(seed);out=[]
    for path,good,valid,bad_values in ((AFB,0o54321,afb_valid,(7,0o7,0o70000,1<<15,0xffffffff)),
                                       (WAF,2,lambda v:v<5,(5,6,7,0x80000000,0xffffffff))):
        name=path[3:]
        ok=record(path,good)
        out.append((f'{name}-valid',path,ok,good))
        out.append((f'{name}-missing',path,None,None))
        out.append((f'{name}-empty',path,b'',None))
        for n in range(1,16):out.append((f'{name}-truncated-{n}',path,ok[:n],None))
        out.append((f'{name}-trailing-bytes',path,ok+bytes(range(48)),None))   # exactly 16 bytes, or defaults
        for byte in range(16):
            for bit in (rng.sample(range(8),flips_per_byte) if flips_per_byte<8 else range(8)):
                b=bytearray(ok);b[byte]^=1<<bit
                out.append((f'{name}-flip-{byte*8+bit}',path,bytes(b),None))
        for v in bad_values:out.append((f'{name}-value-{v:#x}-matching-check',path,record(path,v),None))
        out.append((f'{name}-version-2',path,record(path,good,version=2,check=(checkword(path,good)^(3<<8))),None))
        out.append((f'{name}-other-magic',path,record(path,good,magic=MAGIC[AFB if path==WAF else WAF][0]),None))
        for i in range(randoms):
            data=bytes(rng.getrandbits(8) for _ in range(rng.choice((4,15,16,16,16,17,64))))
            v=struct.unpack_from('<I',data,8)[0] if len(data)>=16 else None
            expect=v if len(data)==16 and data==record(path,v) and valid(v) else None
            out.append((f'{name}-random-{i}',path,data,expect))
    return out


class Ctx:
    """Everything one worker process needs; built once per process."""
    def __init__(self,host,module):
        self.h=json.loads((host/'module-host.emulator.json').read_text());self.raw=(host/'module-host.emulator.main.bin').read_bytes()
        self.m=json.loads((module/'module.json').read_text());self.packet=(module/'Z7APP.BIN').read_bytes()
        assert hashlib.sha256(self.raw).hexdigest()==self.h['main_payload_sha256']
        assert hashlib.sha256(self.packet).hexdigest()==self.m['module_sha256']
        assert all(self.m['configuration'].get(k) for k in ('wide_area','precap','af_buttons'))
        self.symbols=self.m['symbols']
        self.rows=G.rom_rows(self.raw);self.header_a=self.raw[G.SOURCE+4-G.BASE:G.SOURCE+4-G.BASE+G.HEADER]
        self.bank_a=self.header_a+G.pack(self.rows)
        AfAware.refuse_large=True;AfAware.extra_prefixes=('A:'+chr(92)+'Z7P',WAF)
        self.journal={NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)}
        self.clip=shutter.wav([((i*37)%20000)-10000 for i in range(480)])
        self.readout_slots=readout_slots()
        self.wl_rows=[(blk+G.HEADER+G.WIDE_L*G.GROUP*G.ROW,blk+G.HEADER+(G.WIDE_L+1)*G.GROUP*G.ROW) for blk in (G.BANK_A,G.LIVE)]

    def load(self,files):
        AfAware.sound_files={WAV:self.clip,**files}
        f=AfAware(self.raw,self.h,self.packet,dict(self.journal));f.file_paths=PATHS+NEW
        try:f.u.mem_map(PAGE,0x10000)
        except Exception:pass
        f.u.mem_write(G.BANK_A,self.bank_a);f.u.mem_write(G.LIVE,self.bank_a)
        f.stray=[];f.guarded=[0];f.mod=None;size=len(self.packet);wl=self.wl_rows;slots=self.readout_slots
        ro=self.function('readouts_before')
        def on_write(u,access,address,size_,value,user):
            if f.mod is None:return
            pc=u.reg_read(UC_ARM_REG_PC)
            if not f.mod<=pc<f.mod+size:return             # Nikon/host code: not the module's own store
            if any(lo<=address and address+size_<=hi for lo,hi in wl):f.guarded[0]+=1;return
            if size_==4 and address in slots and ro[0]<=pc-f.mod<ro[1]:return   # display presets, by design
            f.stray.append((pc,address,size_))
        # A hook over all memory upsets the fixture's code hooks: guard Nikon RAM only.
        f.u.hook_add(UC_HOOK_MEM_WRITE,on_write,begin=0xa0000000,end=0xa3ffffff)
        assert f.call(self.h['symbols']['z7_module_load_once'],STATE)==8
        f.base=f.words()[12];f.mod=f.base
        f.setword(40,8);f.write(f.base+self.symbols['sm_lcd_rows_ready'],1);return f
    def function(self,name):
        d=self.m['function_details'][name];start=d['address']&~1;return start,start+d['bytes']
    def block(self,f,addr):return bytes(f.u.mem_read(addr,G.HEADER+G.ROWS*G.ROW))
    def word(self,f,n):return f.read(f.base+self.symbols[n])
    def ticks(self,f,n=1):
        for _ in range(n):f.call(self.h['symbols']['z7_module_worker_tick'])
    def press(self,f,row):
        f.u.mem_write(OBJECT+22,struct.pack('<2H',row,0));f.call(f.base+self.symbols['sm_activate'])
    def back(self,f):f.call(f.base+self.symbols['sm_back_event'])
    def tap(self,f,row):
        w,mask=afb.SW[row]
        for down in (1,0):
            v=struct.unpack('<I',bytes(f.u.mem_read(w,4)))[0]
            f.u.mem_write(w,struct.pack('<I',(v|mask) if down else (v&~mask)));f.call(f.base+self.symbols['readouts_before'])
    def expect_bank(self,preset):return self.header_a+G.pack(G.custom_rows(self.rows,preset))

    def run_case(self,case):
        name,path,data,expect=case
        f=self.load({} if data is None else {path:data});self.ticks(f,3)
        reads=[e for e in f.sound_events if e[0]=='read' and e[1]==path]
        creates=[e for e in f.sound_events if e[0]=='create']
        loaded=self.word(f,'z7_ab_loaded' if path==AFB else 'z7_wa_loaded')
        value=self.word(f,'z7_ab_state' if path==AFB else 'z7_wa_preset')
        want_loaded=0 if data is None else (1 if expect is not None else 2)
        preset=self.word(f,'z7_wa_preset')
        tables=self.block(f,G.BANK_A)==self.expect_bank(preset) and self.block(f,G.LIVE)==self.expect_bank(preset)
        areas={w[1] for w in f.sets}
        ok=(loaded==want_loaded and value==(expect if expect is not None else 0)
            and all(e[2]==64 for e in reads) and len(reads)==(0 if data is None else 1) and not creates
            and tables and areas<=LEGAL_AREAS and not f.stray
            and self.word(f,'z7_ab_ready')==1 and self.word(f,'z7_wa_ready')==1)
        return name,ok,loaded,f'loaded={loaded} value={value:#x} reads={reads} creates={creates} tables={tables} areas={areas} stray={f.stray[:4]}'

    def menu_walk(self):
        """Every AF-button value and every Wide-L preset, under the write guard."""
        f=self.load({});self.press(f,6);self.press(f,5)           # root > Extras > AF-area buttons
        out=[('menu-walk-reaches-af-page',self.word(f,'z7_settings_view')==6,'')]
        for value in range(1,7):                                # every AF-area choice on every button,
            for row in range(5):                                # then a press of each on the shooting screen
                for _ in range(value):self.press(f,row)
            self.ticks(f);self.back(f);self.back(f)
            for row in range(5):self.tap(f,row)
            self.press(f,6);self.press(f,5)
            for row in range(5):
                for _ in range(7-value):self.press(f,row)
            self.ticks(f)
        for _ in range(5):self.press(f,5);self.ticks(f,3)
        out.append(('menu-walk-wraps-to-defaults',self.word(f,'z7_ab_state')==0 and self.word(f,'z7_wa_preset')==0
                    and self.block(f,G.BANK_A)==self.bank_a,''))
        out.append(('menu-walk-button-presses-set-af-areas',len(f.sets)>0,str(len(f.sets))))
        out.append(('menu-walk-legal-areas',{w[1] for w in f.sets}<=LEGAL_AREAS,str(f.sets[:4])))
        # Positive control: the guard must see the module's own Wide-L row stores.
        out.append(('menu-walk-guard-sees-module-stores',f.guarded[0]>0,str(f.guarded[0])))
        out.append(('menu-walk-no-stray-writes',not f.stray,str(f.stray[:4])))
        return out


CTX=None
def _init(host,module):
    global CTX
    CTX=Ctx(host,module)
def _job(item):
    return CTX.menu_walk() if item=='walk' else [CTX.run_case(item)]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('host','module','output'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--seed',type=int,default=20261202)
    p.add_argument('--randoms',type=int,default=8)
    p.add_argument('--flips-per-byte',type=int,default=2,help='bit flips per record byte (8 = all 128)')
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--limit',type=int,default=0,help='run only the first N cases (smoke)')
    a=p.parse_args();out=require_private_output(a.output)
    ctx=Ctx(a.host,a.module)        # validates inputs before forking
    items=cases(a.seed,a.randoms,a.flips_per_byte)
    if a.limit:items=items[:a.limit]
    items=['walk']+items
    results=[]
    with Pool(a.jobs,initializer=_init,initargs=(a.host,a.module)) as pool:
        for chunk in pool.imap_unordered(_job,items):
            results.extend(chunk)
            for r in chunk:
                if not r[1]:print('FAIL',r[0],r[-1],flush=True)
    failed=[r for r in results if not r[1]]
    summary=dict(cases=len(items)-1,loaded_valid=sum(1 for r in results if len(r)==4 and r[2]==1),
                 fallback=sum(1 for r in results if len(r)==4 and r[2]==2),failed=len(failed))
    report=dict(passed=not failed,count=len(results),summary=summary,failed=[r[0]+' '+r[-1] for r in failed],
                checks=sorted(r[0] for r in results if r[1]),seed=a.seed,randoms=a.randoms,flips_per_byte=a.flips_per_byte,
                module_sha256=ctx.m['module_sha256'],host_main_sha256=ctx.h['main_payload_sha256'],camera_access=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps(dict(passed=not failed,checks=len(results),**summary)))
    sys.exit(1 if failed else 0)


if __name__=='__main__':main()
