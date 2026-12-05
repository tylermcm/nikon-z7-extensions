"""Scoped audit of the merge keep-awake (MIT).

The exact packaged --merge-awake module is relocated in Unicorn next to the
original Z7 C 3.80 MAIN image. Only z7_pmg_awake, z7_pmg_read and
z7_pmg_write run. The clock, cache and file calls and the two refresh entries
(display/menu activity 0x102E3D9A, standby restart 0x101D81A2) are supplied
and recorded. The stock power-task path behind 0x101D81A2 is covered by the
private research scripts, not here. No camera or card.
"""
import argparse,hashlib,json,struct
from pathlib import Path
from unicorn import UC_HOOK_MEM_WRITE,UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_CPSR
import audit_splash_image as native
from prepare_flash_review import require_private_output
BASE=0xb4000000
CLOCK,DISPLAY,STANDBY=0x101f50cc,0x102e3d9a,0x101d81a2
INVALIDATE,CLEAN,READ,WRITE=0x101e9f76,0x101e9f38,0x1027c018,0x1027c048
GUARDS=(0x102e3d9a,0x102e3d9c,0x101d81a2,0x101d81a4)
CHUNK=0x40000

class Fixture(native.NativePNG):
    def __init__(self,raw,m,packet,step=0):
        self.m=m;self.ms=1000;self.step=step;self.events=[];self.foreign_reads=[];self.foreign_writes=[];self.watch=False
        super().__init__(raw)
        self.u.mem_map(BASE,0x400000);self.u.mem_write(BASE,packet[64:64+m['image_bytes']])
        for off in m['relocations']:self.u.mem_write(BASE+off,struct.pack('<I',self.word(BASE+off)+BASE))
        self.u.hook_add(UC_HOOK_MEM_READ,self.read);self.u.hook_add(UC_HOOK_MEM_WRITE,self.store)
    def word(self,a):return int.from_bytes(self.u.mem_read(a,4),'little')
    def set(self,n,v):self.u.mem_write(BASE+self.m['symbols'][n],struct.pack('<I',v&0xffffffff))
    def get(self,n):return self.word(BASE+self.m['symbols'][n])
    def ret(self,v):
        self.u.reg_write(UC_ARM_REG_CPSR,self.u.reg_read(UC_ARM_REG_CPSR)&~0x0600fc00);super().ret(v)
    def own(self,a,n):
        return BASE<=a and a+n<=BASE+0x400000 or native.STACK-0x10000<=a and a+n<=native.STACK+64 or native.MEM<=a and a+n<=native.MEM+0x400000
    def read(self,u,access,a,n,v,ctx):
        if self.watch and not self.own(a,n):self.foreign_reads.append(a)
    def store(self,u,access,a,n,v,ctx):
        if self.watch and not self.own(a,n):self.foreign_writes.append(a)
    def hook(self,u,a,size,ctx):
        if BASE<=a<BASE+0x400000:return
        r=[u.reg_read(x) for x in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
        if a==CLOCK:
            u.mem_write(r[0],struct.pack('<2I',0,self.ms));self.events.append(('clock',self.ms));self.ms=(self.ms+self.step)&0xffffffff;self.ret(0);return
        if a==DISPLAY:self.events.append(('display',r[0]));self.ret(0);return
        if a==STANDBY:self.events.append(('standby',));self.ret(0);return
        if a in (INVALIDATE,CLEAN):self.events.append(('cache',));self.ret(0);return
        if a in (READ,WRITE):
            assert r[0]==7 and 0<r[2]<=CHUNK,(hex(a),r)
            u.mem_write(r[3],struct.pack('<I',r[2]));self.events.append(('read' if a==READ else 'write',r[2]));self.ret(0);return
        raise AssertionError('Unexpected firmware call '+hex(a))
    def run(self,name,*args):
        self.events=[];self.foreign_reads=[];self.foreign_writes=[];self.watch=True;self.u.ctl_flush_tb()
        try:return self.call(BASE+self.m['symbols'][name],*args)
        finally:self.watch=False
    def refreshes(self):return [e for e in self.events if e[0] in ('display','standby')]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,default=Path('.private/builds/20261204-merge-awake-01'))
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output)
    root=Path(__file__).resolve().parents[1]
    raw=(root/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    packet=(a.build/'Z7APP.BIN').read_bytes();m=json.loads((a.build/'module.json').read_text())
    checks=[]
    def check(n,ok):
        assert ok,n;checks.append(n);print('PASS',n,flush=True)
    check('packet-matches-module-json',hashlib.sha256(packet).hexdigest()==m['module_sha256'])
    check('configuration-merge-awake-on-starlight-line',m['configuration'].get('merge_awake') and m['configuration'].get('starlight'))
    check('awake-symbols-present',all(n in m['symbols'] for n in ('z7_pmg_awake','z7_pmg_read','z7_pmg_write','z7_pmg_state','z7_pmg_awake_calls','z7_pmg_awake_refused','z7_pmg_awake_at','z7_pmg_awake_checked')))
    def fresh(step=0,patch=None):
        f=Fixture(raw,m,packet,step)
        if patch is not None:f.u.mem_write(patch,b'\0\0')
        return f
    stock=fresh()
    check('stock-entry-halfwords',[int.from_bytes(stock.u.mem_read(g,2),'little') for g in GUARDS]==[0xb510,0x4604,0x4832,0x2200])
    # Idle, saved and failed: nothing happens, not even the clock or the guard read.
    for state in (0,2,3,4):
        f=fresh();f.set('z7_pmg_state',state);f.run('z7_pmg_awake')
        check(f'state-{state}-no-calls',f.events==[] and f.get('z7_pmg_awake_calls')==0 and f.get('z7_pmg_awake_checked')==0 and not f.foreign_reads)
    # Running: guard read once, then clock, display(3), standby, in that order.
    f=fresh();f.set('z7_pmg_state',1);f.ms=1000;f.run('z7_pmg_awake')
    check('first-call-refreshes-in-order',f.events==[('clock',1000),('display',3),('standby',)])
    check('first-call-reads-only-guard-halfwords',sorted(set(f.foreign_reads))==sorted(GUARDS))
    check('first-call-counters',f.get('z7_pmg_awake_calls')==1 and f.get('z7_pmg_awake_refused')==0 and f.get('z7_pmg_awake_checked')==1 and f.get('z7_pmg_awake_at')==1000)
    check('no-foreign-writes',not f.foreign_writes)
    f.ms=1499;f.run('z7_pmg_awake')
    check('rate-limited-under-500ms',f.events==[('clock',1499)] and f.get('z7_pmg_awake_calls')==1 and not f.foreign_reads)
    f.ms=1500;f.run('z7_pmg_awake')
    check('refresh-again-at-500ms',f.refreshes()==[('display',3),('standby',)] and f.get('z7_pmg_awake_calls')==2)
    f.set('z7_pmg_awake_at',0xffffff00);f.ms=0xf3;f.run('z7_pmg_awake')
    check('clock-wrap-under-500ms-waits',f.refreshes()==[])
    f.ms=0xf4;f.run('z7_pmg_awake')
    check('clock-wrap-at-500ms-refreshes',len(f.refreshes())==2)
    f.set('z7_pmg_state',2);f.ms+=5000;f.run('z7_pmg_awake')
    check('after-merge-no-refresh',f.events==[])
    # A changed entry refuses for the whole boot.
    for g in (GUARDS[0],GUARDS[1],GUARDS[2],GUARDS[3]):
        f=fresh(patch=g);f.set('z7_pmg_state',1);f.run('z7_pmg_awake');f.ms+=5000;f.run('z7_pmg_awake')
        check(f'guard-{g:#x}-changed-refuses',f.events==[] and f.get('z7_pmg_awake_refused')==1 and f.get('z7_pmg_awake_calls')==0)
    # Reads and writes: one awake step per chunk, before Nikon's cache call.
    buf=native.HEAP;size=3*CHUNK+5
    f=fresh(step=600);f.set('z7_pmg_state',1)
    check('read-returns-ok',f.run('z7_pmg_read',7,buf,size)==1)
    kinds=[e[0] for e in f.events]
    check('read-refreshes-each-chunk-when-600ms-apart',kinds==['clock','display','standby','cache','read','cache']*4)
    f=fresh(step=0);f.set('z7_pmg_state',1);f.run('z7_pmg_read',7,buf,size)
    check('read-refreshes-once-when-fast',[e[0] for e in f.events].count('standby')==1 and [e[0] for e in f.events].count('read')==4)
    f=fresh(step=600);f.set('z7_pmg_state',1)
    check('write-returns-ok',f.run('z7_pmg_write',7,buf,size)==1)
    check('write-refreshes-each-chunk-when-600ms-apart',[e[0] for e in f.events]==['clock','display','standby','cache','write']*4)
    f=fresh(step=600);f.set('z7_pmg_state',0);f.run('z7_pmg_read',7,buf,size);f.run('z7_pmg_write',7,buf,size)
    check('idle-read-write-unchanged',[e[0] for e in f.events]==['cache','write']*4 and not f.foreign_reads)
    result=dict(module_sha256=m['module_sha256'],checks=checks,passed=True,count=len(checks))
    out.mkdir(parents=True,exist_ok=False)
    (out/'merge-awake-audit.json').write_text(json.dumps(result,indent=1)+'\n',encoding='utf-8')
    print(f'{len(checks)} checks passed')

if __name__=='__main__':main()
