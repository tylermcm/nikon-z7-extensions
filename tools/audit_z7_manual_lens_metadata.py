"""Execute native Z7 focal/lens EXIF writers and focal-index conversion.

Verified stock input only; synthetic capture records, no filesystem or camera.
No patching, lens-state spoofing, persistence or VR behavior is implemented.
"""
import argparse,hashlib,json,struct
from pathlib import Path
import numpy as np
from audit_splash_image import NativePNG,MEM,BASE,STOCK_SHA

TAGS={'FNumber':(0x11533004,0x0005829d,1,0x10286ef1),
      'FocalLength':(0x11533124,0x0005920a,1,0x102873ab),
      'MaxApertureValue':(0x115330e4,0x00059205,1,0x102871c9),
      'LensSpecification':(0x115332d4,0x0005a432,4,0x10287819)}
ENTRY,META,WRITER,CAPTURE,OUTPUT=MEM+0x1000,MEM+0x1100,MEM+0x1200,MEM+0x10000,MEM+0x20000


def thumb_calls(raw,target):
    # Decode Thumb-2 BL and unconditional B.W immediate fields; verify targets.
    h=np.frombuffer(raw[:len(raw)//2*2],dtype='<u2').astype(np.int64)
    ix=np.where(((h[:-1]&0xf800)==0xf000)&np.isin(h[1:]&0xd000,[0xd000,0x9000]))[0]
    a,b=h[ix],h[ix+1];s=(a>>10)&1;j1=(b>>13)&1;j2=(b>>11)&1
    imm=(s<<24)|((1^(j1^s))<<23)|((1^(j2^s))<<22)|((a&1023)<<12)|((b&2047)<<1)
    imm=np.where(s,imm-(1<<25),imm);dest=BASE+ix*2+4+imm
    return [hex(BASE+int(i)*2) for i in ix[dest==(target&~1)]]


def audit(raw):
    if hashlib.sha256(raw).hexdigest()!=STOCK_SHA:raise ValueError('Stock hash mismatch')
    checks=[]
    def check(name,ok):checks.append(dict(name=name,passed=bool(ok)));assert ok,name
    for name,(address,tag,count,fn) in TAGS.items():
        check('descriptor-'+name,struct.unpack_from('<4I',raw,address-BASE)==(tag,count,0,fn))
    f=NativePNG(raw)
    def put(a,data):f.u.mem_write(a,data)
    def word(a):return struct.unpack('<I',f.u.mem_read(a,4))[0]
    def prepare(selector=0):
        put(ENTRY,b'\xa5'*12);put(META,bytes(64));put(META+4,struct.pack('<I',CAPTURE));put(META+0x30,bytes([selector]))
        put(WRITER,bytes(24));put(WRITER+4,struct.pack('<I',OUTPUT-0x100));put(WRITER+16,struct.pack('<I',OUTPUT));put(OUTPUT,b'\xcd'*64)
    for selector in (0,1,2,255):
        for num,den in ((40,1),(245,10),(0,1)):
            prepare(selector);put(CAPTURE+0x2370,struct.pack('<2I',num,den))
            f.call(0x102873aa,ENTRY,META,WRITER)
            check(f'focal-copy-{selector}-{num}-{den}',bytes(f.u.mem_read(OUTPUT,8))==struct.pack('<2I',num,den))
            check(f'focal-cursor-{selector}-{num}-{den}',word(WRITER+16)==OUTPUT+8 and word(ENTRY+8)==0x100)
    prepare();spec=(40,1,40,1,28,10,28,10);put(CAPTURE+0x22fc,struct.pack('<8I',*spec))
    f.call(0x10287818,ENTRY,META,WRITER)
    check('lens-spec-copies-four-rationals',bytes(f.u.mem_read(OUTPUT,32))==struct.pack('<8I',*spec) and word(WRITER+16)==OUTPUT+32)
    prepare();before=bytes(f.u.mem_read(ENTRY,12))+bytes(f.u.mem_read(OUTPUT,64));f.call(0x102871c8,ENTRY,META,WRITER)
    check('max-aperture-descriptor-target-is-return-only',before==bytes(f.u.mem_read(ENTRY,12))+bytes(f.u.mem_read(OUTPUT,64)) and word(WRITER+16)==OUTPUT)
    table=list(struct.unpack_from('<42I',raw,0x11543020-BASE));converted=[]
    for index in range(42):
        put(OUTPUT,bytes(4));value=f.call(0x10205022,index,OUTPUT)
        check(f'focal-index-{index}',value==table[index] and word(OUTPUT)==10)
        converted.append(dict(index=index,numerator=value,denominator=10))
    for index in (42,255,0xffffffff):check(f'out-of-range-index-{index}-fallback',f.call(0x10205022,index,OUTPUT)==table[0])
    for mm in (40,60,75,90):check(f'requested-{mm}mm-absent',mm*10 not in table)
    return dict(stock_main_sha256=STOCK_SHA,checks=checks,passed=sum(c['passed'] for c in checks),descriptors={k:dict(address=hex(v[0]),writer=hex(v[3])) for k,v in TAGS.items()},
       focal_capture_rational_offset='0x2370',lens_spec_capture_offset='0x22fc',focal_table_address='0x11543020',focal_table=converted,
       focal_converter='0x10205022',focal_converter_call_sites=thumb_calls(raw,0x10205022),
       scope=['Native focal/lens-spec writers copy synthetic capture rationals; no FTZ decision is present in those executed writer functions.',
              'Metadata selector byte is varied; it is not identified as FTZ state.',
              'Max-aperture descriptor target returns without writing; tag inclusion/other writers are not established.',
              'Converter admits indices 0..41, clamps larger unsigned indices to entry zero; setup-menu/persistence and VR consumers still need tracing.',
              'No real captures, NEF/JPEG validation, profile changes or firmware patches.'])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--stock',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    r=audit(a.stock.read_bytes());a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2)+'\n');print(r['passed'],'checks passed');print('Focal converter callers:',r['focal_converter_call_sites'])
