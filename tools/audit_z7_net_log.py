"""Scoped original-Z7 network logger audit (MIT).

Exact packaged module is relocated in Unicorn. Only its network worker runs;
this is not a whole-host boot. Clock and file boundaries are supplied. Native
field setters execute separately against stock firmware. No camera or card.
"""
import argparse,hashlib,json,struct
from pathlib import Path
from unicorn import UC_HOOK_MEM_WRITE,UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_PC,UC_ARM_REG_CPSR
import audit_splash_image as native
from decode_z7_net_log import decode,ADDRESSES
from prepare_flash_review import require_private_output
BASE=0xb4000000;STACK=BASE+0x3f0000;LOG='A:\\Z7NET.DAT'
class Fixture(native.NativePNG):
 def __init__(self,raw,m,packet):
  self.m=m;self.ms=0;self.open_error=self.write_error=self.close_error=0;self.short=False;self.files={};self.calls=[]
  self.trace=[];self.reads=[];self.watch=False;super().__init__(raw)
  self.u.mem_map(BASE,0x400000);self.u.mem_write(BASE,packet[64:64+m['image_bytes']])
  for off in m['relocations']:self.u.mem_write(BASE+off,struct.pack('<I',self.word(BASE+off)+BASE))
  self.u.mem_map(0xa2860000,0x20000)
  self.u.hook_add(UC_HOOK_MEM_WRITE,self.store);self.u.hook_add(UC_HOOK_MEM_READ,self.read)
 def word(self,a):return int.from_bytes(self.u.mem_read(a,4),'little')
 def set(self,n,v):self.u.mem_write(BASE+self.m['symbols'][n],struct.pack('<I',v))
 def get(self,n):return self.word(BASE+self.m['symbols'][n])
 def ret(self,v):
  self.u.reg_write(UC_ARM_REG_CPSR,self.u.reg_read(UC_ARM_REG_CPSR)&~0x0600fc00);super().ret(v)
 def store(self,u,access,a,n,v,ctx):
  if self.watch and not (BASE<=a and a+n<=BASE+self.m['image_bytes']+self.m['bss_bytes'] or STACK-0x10000<=a and a+n<=STACK+64):self.trace.append((hex(a),n,hex(u.reg_read(UC_ARM_REG_PC))))
 def read(self,u,access,a,n,v,ctx):
  if not self.watch:return
  own=BASE<=a and a+n<=BASE+0x400000
  field=any(p<=a and a+n<=p+(4 if i==5 else 1) for i,p in enumerate(ADDRESSES))
  guard=any(p<=a and a+n<=p+4 for p in (0x102b2674,0x102b42a0,0x102cd680,0x102ce2cc))
  if not (own or field or guard):self.reads.append((hex(a),n))
 def hook(self,u,a,size,ctx):
  if BASE<=a<BASE+self.m['image_bytes']:return
  args=[u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]
  self.calls.append(hex(a))
  if a==0x101f50cc:u.mem_write(args[0],struct.pack('<2I',0,self.ms));self.ret(0);return
  if a==0x1027c0da:
   path=bytes(u.mem_read(args[0],32)).split(b'\0')[0].decode();assert path==LOG and args[1]==0,path
   self.ret(self.open_error or 7);return
  if a==0x1027c048:
   assert args[0]==7 and args[2]==8304
   count=args[2]-int(self.short);u.mem_write(args[3],struct.pack('<I',count))
   if not self.write_error:self.files[LOG]=bytes(u.mem_read(args[1],count))
   self.ret(self.write_error);return
  if a==0x1027bfcc:assert args[0]==7;self.ret(self.close_error);return
  raise AssertionError('Unexpected firmware call '+hex(a))
 def worker(self,ms):
  self.ms=ms&0xffffffff;self.watch=True;self.u.ctl_flush_tb()
  result=self.call(BASE+self.m['symbols']['z7_net_worker']);self.watch=False;return result
 def values(self,values):
  for i,(p,v) in enumerate(zip(ADDRESSES,values)):self.u.mem_write(p,v.to_bytes(4 if i==5 else 1,'little'))

def native_fields(raw,check):
 class Native(native.NativePNG):
  def __init__(self):super().__init__(raw);self.result=1;self.u.mem_map(0xa2860000,0x20000);self.u.mem_map(STACK-0x10000,0x20000)
  def ret(self,v):
   self.u.reg_write(UC_ARM_REG_CPSR,self.u.reg_read(UC_ARM_REG_CPSR)&~0x0600fc00);super().ret(v)
  def call(self,address,*args):
   self.u.ctl_flush_tb();self.u.reg_write(UC_ARM_REG_CPSR,self.u.reg_read(UC_ARM_REG_CPSR)&~0x0600fc00)
   return super().call(address,*args)
  def hook(self,u,a,size,ctx):
   if a in (0x102b2952,0x101701f0,0x101d81fa,0x101d81ae,0x102b537e,0x102cab70,0x102ca1f2,0x102ca898,0x102ca89e):self.ret(0);return
   if a==0x50300100:self.ret(self.result);return
   if a in (0x102ce0b2,0x102cdcff,0x102cddc4):self.ret(1);return
   super().hook(u,a,size,ctx)
 f=Native();out=[]
 for event,offset,start in ((0x040b000a,0xa5,True),(0x040b000b,0xa5,False),(0x040b0012,0xa6,True),(0x040b0013,0xa6,False)):
  for result in (0,1):
   p=0xa18e2038+offset;f.u.mem_write(p,b'\x01');f.u.mem_write(native.MEM,struct.pack('<I',result))
   f.call(0x102b2278,event,native.MEM);actual=bytes(f.u.mem_read(p,1))[0]
   expected=(2 if result else 0) if start else (0 if result else 2)
   check('native-phone-'+hex(event)+'-'+str(result),actual==expected);out.append(dict(site=hex(0x102b2278),event=hex(event),result=result,value=actual))
 for value in range(4):
  f.u.mem_write(0xa18e2f0b,b'\xff');f.call(0x102b4230,value)
  check('native-pc-state-'+str(value),bytes(f.u.mem_read(0xa18e2f0b,1))==bytes([value]))
 for index in (4,9):
  p=0xa18e2dbc+20*index
  for result in (0,1,2):
   f.result=result;f.u.mem_write(p,bytes(20));f.u.mem_write(p+4,struct.pack('<I',0x50300101))
   f.call(0x102cd280,index,0,0x50300101);check('native-operation-'+str(index)+'-'+str(result),bytes(f.u.mem_read(p,1))[0]==result)
  f.call(0x102cd358,index,0);check('native-operation-clear-'+str(index),bytes(f.u.mem_read(p,1))==b'\0')
 for mode in (0,1):
  f.u.mem_write(native.MEM+0x2000,bytes(128));f.u.mem_write(native.MEM+0x3000,bytes(128))
  f.call(0x102cd816,mode,native.MEM+0x2000,native.MEM+0x3000)
  check('native-ap-sta-builder-'+str(mode),bytes(f.u.mem_read(native.MEM+0x3000,1))==bytes([1-mode]))
 # Native status reader independently copies the main mirror's IPv4 bytes.
 f.u.mem_write(0xa2870330,b'\x04');f.u.mem_write(0xa286eedc,b'\x01');f.u.mem_write(0xa286ef49,b'\xc0\xa8\x01\x03')
 # memcpy is the original ARM implementation supplied by NativePNG's stock map.
 f.call(0x102ce020,native.MEM+0x1000)
 check('native-main-ipv4-copy',bytes(f.u.mem_read(native.MEM+0x1003,4))==b'\xc0\xa8\x01\x03')
 return out

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 out=require_private_output(a.output);raw=(Path(__file__).resolve().parents[1]/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
 assert hashlib.sha256(raw).hexdigest()==native.STOCK_SHA
 m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();assert hashlib.sha256(packet).hexdigest()==m['module_sha256']
 checks=[]
 def check(n,ok):assert ok,n;checks.append(n);print(n,flush=True)
 old=native.STACK;native.STACK=STACK
 try:
  fields=native_fields(raw,check)
  fixtures=[]
  def fresh():
   f=Fixture(raw,m,packet);fixtures.append(f);return f
  f=fresh();f.values((0,0,0,0,0,0));f.worker(0)
  check('first-change-record',f.get('z7_net_events')==1 and LOG not in f.files)
  for ms in range(100,3000,100):f.worker(ms)
  check('unchanged-no-new-record',f.get('z7_net_events')==1)
  f.worker(3000);log=f.files[LOG];d=decode(log)
  check('quiet-save-and-layout',len(log)==8304 and d['stored']==1 and d['entries'][0]['ms']==0)
  check('no-repeat-file-save',f.get('z7_net_saves')==1);f.worker(13000);check('unchanged-no-file-write',f.get('z7_net_saves')==1)
  vals=(2,2,2,2,1,0x0301a8c0);f.values(vals);f.worker(13100);f.worker(23100)
  d=decode(f.files[LOG]);check('all-fields-change-and-ipv4',tuple(d['entries'][-1]['raw'].values())==vals and d['entries'][-1]['decoded']['pc_ipv4']=='192.168.1.3')
  check('timestamp-and-change-only',d['events']==2 and [x['ms'] for x in d['entries']]==[0,13100])
  f=fresh()
  for i in range(600):f.values((i%3,0,0,0,0,i));f.worker(100*i)
  f.worker(70000);d=decode(f.files[LOG]);out.with_name('overflow.dat').write_bytes(f.files[LOG])
  check('first-32-pinned', [x['seq'] for x in d['entries'][:32]]==list(range(32)))
  check('last-224-retained',[x['seq'] for x in d['entries'][32:]]==list(range(376,600)))
  check('bounded-256-records',d['stored']==256 and d['dropped']==344 and d['entries'][-1]['raw']['pc_ipv4']==599)
  check('busy-periodic-save',f.get('z7_net_saves')>=5)
  f=fresh()
  for i in range(60):f.values((i%3,0,0,0,0,0));f.worker(10000*i+3000)
  check('forty-save-cap',f.get('z7_net_saves')==40 and f.get('z7_net_errors')==0)
  for failure in ('open_error','write_error','close_error','short'):
   f=fresh();setattr(f,failure,True if failure=='short' else 0xffffffff if failure=='open_error' else 1)
   f.worker(0);f.worker(3000);check(failure+'-counted',f.get('z7_net_errors')==1 and f.get('z7_net_saves')==0)
   f.worker(4000);check(failure+'-retry-delayed',f.get('z7_net_errors')==1)
   setattr(f,failure,False if failure=='short' else 0);f.worker(13000)
   check(failure+'-recovered',f.get('z7_net_saves')==1 and decode(f.files[LOG])['events']==1)
  f=fresh();f.open_error=0xffffffff
  for i in range(60):f.worker(10000*i+3000)
  check('forty-error-cap',f.get('z7_net_errors')==40)
  f=fresh();f.values((0,0,0,0,0,0));f.worker(0xfffffff0);f.values((1,0,0,0,0,0));f.worker(100)
  check('clock-wrap-polling',f.get('z7_net_events')==2)
  for address in (0x102b2674,0x102b42a0,0x102cd680,0x102ce2cc):
   f=fresh();f.u.mem_write(address,bytes(4));f.worker(0);f.worker(3000)
   check('guard-refuses-'+hex(address),decode(f.files[LOG])['reason']==1 and f.get('z7_net_events')==0)
  f=fresh();f.values(vals);f.worker(0);f.worker(3000)
  check('all-stores-module-or-owned-stack',not any(x.trace for x in fixtures))
  check('all-reads-whitelisted-main-fields',not any(x.reads for x in fixtures))
  check('only-clock-and-file-calls',set(f.calls)<={'0x101f50cc','0x1027c0da','0x1027c048','0x1027bfcc'})
  out.with_suffix('.dat').write_bytes(f.files[LOG]);out.with_name('decoded-sample.json').write_text(json.dumps(decode(f.files[LOG]),indent=2)+'\n')
  report=dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],native_field_cases=fields,worker_stores=f.trace,worker_other_reads=f.reads,scope=__doc__,camera_access=False)
  out.write_text(json.dumps(report,indent=2)+'\n');print('PASSED',len(checks))
 finally:native.STACK=old
if __name__=='__main__':main()
