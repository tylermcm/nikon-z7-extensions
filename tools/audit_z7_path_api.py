"""Execute original-Z7 path API wrappers with supplied graphics context/backends.

No GPU pixels, live hook, firmware build or camera validation. The wrappers'
argument forwarding and absent-context behavior execute from verified stock.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP
from audit_splash_image import NativePNG,MEM,STACK,STOCK_SHA

CONTEXT=MEM+0x30000
WRAPPERS={'create_path':0x10450852,'append_path':0x10450910,'draw_path':0x10450a3e,'destroy_path':0x104508a6}

class Fixture(NativePNG):
    def __init__(self,raw,present=True,cpu_model=None):
        if cpu_model is None:super().__init__(raw)
        else:super().__init__(raw,cpu_model=cpu_model)
        self.present=present;self.events=[]
        self.u.mem_write(CONTEXT+0x28,struct.pack('<I',CONTEXT+0x100))
        self.u.mem_write(CONTEXT+0x190,struct.pack('<I',CONTEXT+0x200))
        self.u.mem_write(CONTEXT+0x270,struct.pack('<I',0x12345678))
    def hook(self,u,address,size,context):
        if address==0x10451732:self.ret(CONTEXT if self.present else 0);return
        names={0x10455c62:('create',8),0x104561ae:('append',6),0x10458340:('draw',5),0x10455c1c:('destroy',2),0x1047c476:('begin',2),0x1047c5a2:('end',1),0x104507e0:('prepare',0)}
        if address in names:
            name,n=names[address];regs=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
            sp=u.reg_read(UC_ARM_REG_SP);args=(regs+list(struct.unpack('<4I',u.mem_read(sp,16))))[:n]
            self.events.append(dict(name=name,args=args));self.ret(0x3456 if name=='create' else 0);return
        super().hook(u,address,size,context)
    def invoke(self,address,*args):
        self.u.mem_write(STACK,struct.pack('<4I',*(list(args[4:])+[0]*4)[:4]))
        return self.call(address,*args[:4])

def audit(raw):
    if hashlib.sha256(raw).hexdigest()!=STOCK_SHA:raise ValueError('Stock MAIN hash mismatch')
    checks=[];traces={}
    def check(name,ok):checks.append(dict(name=name,passed=bool(ok)));assert ok,name
    f=Fixture(raw)
    result=f.invoke(WRAPPERS['create_path'],0,3,0x3f800000,0,0,0,0xfff)
    check('create-handle-return',result==0x3456)
    check('create-forwards-all-seven-arguments',f.events==[dict(name='create',args=[CONTEXT,0,3,0x3f800000,0,0,0,0xfff])])
    traces['create']=f.events[:];f.events=[]
    f.invoke(WRAPPERS['append_path'],0x3456,3,MEM+0x1000,MEM+0x1100)
    check('append-forwards-path-count-segments-coordinates-and-trailing-one',f.events==[dict(name='append',args=[CONTEXT,0x3456,3,MEM+0x1000,MEM+0x1100,1])])
    traces['append']=f.events[:];f.events=[]
    f.invoke(WRAPPERS['draw_path'],0x3456,2)
    check('draw-wrapper-order',[x['name'] for x in f.events]==['prepare','begin','draw','end'])
    check('draw-forwards-path-mode-and-native-constant',f.events[2]['args']==[CONTEXT,0x3456,2,0,0x1500])
    check('draw-supplied-state-token',f.events[1]['args']==[CONTEXT,0x12345678])
    traces['draw']=f.events[:];f.events=[]
    f.invoke(WRAPPERS['destroy_path'],0x3456)
    check('destroy-forwards-handle',f.events==[dict(name='destroy',args=[CONTEXT,0x3456])]);traces['destroy']=f.events[:]
    f=Fixture(raw,False)
    for name,address in WRAPPERS.items():
        value=f.invoke(address,0x3456,3,MEM+0x1000,MEM+0x1100,0,0,0xfff)
        check(name+'-absent-context-no-backend-calls',not f.events)
        if name=='create_path':check('absent-context-create-zero',value==0)
    return dict(stock_main_sha256=STOCK_SHA,checks=checks,passed=sum(c['passed'] for c in checks),traces=traces,
        wrappers={k:hex(v) for k,v in WRAPPERS.items()},scope='Actual stock path wrappers execute. Context retrieval, GPU/backend operations and synchronization are supplied; no actual path storage, pixels, renderer-state restoration or live hook is established.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--stock',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    r=audit(a.stock.read_bytes());a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2)+'\n');print(r['passed'],'checks passed')
