"""Offline original-Z7 auxiliary socket ABI fixture (MIT).

Loads the private C3.80 ARM image; contains addresses, not firmware bytes.
Native socket wrappers, descriptors, options, TCP receive timeout/EOF and select
conversion run. RTOS waits and the TCP factory/control/send peer are supplied.
No real TCP handshake, packets, NIC, camera, main module or card operation.
"""
import argparse,hashlib,json,struct
from pathlib import Path
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_HOOK_CODE,UC_HOOK_MEM_INVALID
from unicorn.arm_const import *
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from prepare_flash_review import require_private_output
ROOT=Path(__file__).resolve().parents[1]
SHA='e6df1764323fb1c287159dd3ce1c84ac93c72b96ba6eb09c070295c093fecbff'
IMAGE=0xa1000000;ROM=0x11bad6a0;BYTES=0x204a00
MEM=0x50000000;STACK=MEM+0xf0000;STOP=MEM+0xff000;TABLE=0xa140e730;PROTO=0xa1201604
API={'socket':0xa1092fe6,'bind':0xa10930de,'listen':0xa109315c,'accept':0xa10931a6,'connect':0xa10932e4,
 'send':0xa10933ac,'recv':0xa1093582,'close':0xa10936f0,'select':0xa1094b86,'getopt':0xa109385e,'setopt':0xa1093c4c,'errno':0xa1084a04}
CALLERS={'socket':0xa1019ff8,'bind':0xa101a002,'listen':0xa101a00c,'accept':0xa101a10a,'connect':0xa101a024,
 'send':0xa101a134,'recv':0xa101a196,'close':0xa101a066,'select':0xa101a23a,'getopt':0xa101a096,'setopt':0xa101a084,'errno':0xa101a0ee}
REGS=(UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
SAVED=(UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11)
class Fixture:
 def __init__(self,aux):
  self.u=u=Uc(UC_ARCH_ARM,UC_MODE_THUMB);u.ctl_set_cpu_model(UC_CPU_ARM_926)
  u.mem_map(IMAGE,0x620000);u.mem_write(IMAGE,aux);u.mem_map(MEM,0x100000)
  self.err=0;self.next_handle=MEM+0x10000;self.events=[];self.waits=[];self.peer='idle';self.partial=False;self.real_receive=True
  u.hook_add(UC_HOOK_CODE,self.hook);u.hook_add(UC_HOOK_MEM_INVALID,self.invalid)
 def invalid(self,u,access,address,size,value,ctx):raise AssertionError(f'Unmapped {address:08x} at {u.reg_read(UC_ARM_REG_PC):08x}')
 def w(self,p,v):self.u.mem_write(p,struct.pack('<I',v&0xffffffff))
 def r(self,p):return int.from_bytes(self.u.mem_read(p,4),'little')
 def ret(self,v):self.u.reg_write(UC_ARM_REG_R0,v&0xffffffff);self.u.reg_write(UC_ARM_REG_PC,self.u.reg_read(UC_ARM_REG_LR))
 def alloc(self):
  p=self.next_handle;self.next_handle+=0x400;self.u.mem_write(p,bytes(0x400));self.w(p+0x1c,11);self.w(p+0x2c,12);self.u.mem_write(p+0xe4,b'\x05');return p
 def hook(self,u,a,size,ctx):
  args=[u.reg_read(r) for r in REGS]
  if a==0xa1079bcc:self.err=args[0];self.ret(0);return
  if a==0xa1079e34:self.ret(self.err);return
  if a in (0xa1079fb6,0xa1079f64):self.ret(33);return
  if a==0xa107a042:
   self.waits.append(dict(handle=args[0],timeout=args[1],mode=args[2]))
   if args[0]==12 or args[2]==1:self.err=0xffffffce;self.ret(0xffffffff)
   else:self.ret(0)
   return
  if a in (0xa107a128,0xa107a008):self.ret(0);return
  if a==0xa10a7558:self.u.mem_write(args[1],bytes(4));self.ret(0);return
  if a==0xa10a6f04:self.ret(0);return
  if a==0xa109827c:self.ret(self.alloc());return
  if a==0xa1098294:self.events.append(dict(kind='supplied close backend',handle=hex(args[0])));self.ret(0);return
  if a==0xa10969ac:
   handle,op,x,y=args
   if op not in (1,2,3,4):return  # Real TCP option code executes.
   event=dict(kind='supplied TCP control',op=op,handle=hex(handle),arg=x,port=y)
   if op==4:
    event['ipv4']=bytes(u.mem_read(x+24,4)).hex() if x else None;self.peer='connected'
   if op==3:
    child=self.alloc();self.w(x,child);self.w(child+0x88,0x030200c0);u.mem_write(child+0x152,struct.pack('<H',2121))
   self.events.append(event);self.ret(0);return
  if a==0xa109843a:
   handle,vector,data,n=args;sent=min(n,2) if self.partial else n
   self.events.append(dict(kind='supplied TCP send',bytes=bytes(u.mem_read(data,sent)).hex(),requested=n,sent=sent))
   if self.peer=='disconnected':self.err=24;self.ret(0xffffffff)
   else:self.ret(sent)
   return
  if a==0xa10943a2:self.ret(0);return  # No synthetic scatter/gather receive vector.
  if a==0xa10797c8:self.ret(0);return  # Empty receive queue.
  if a in (0xa10947ec,0xa1094696):self.events.append(dict(kind='supplied select scheduler',entry=hex(a),args=args));self.ret(0);return
  # Original arithmetic runtime and address helpers execute without substitution.
 def call(self,name,*args):
  u=self.u
  for reg in REGS:u.reg_write(reg,0)
  for reg,v in zip(REGS,args):u.reg_write(reg,v&0xffffffff)
  for i,v in enumerate(args[4:]):self.w(STACK+4*i,v)
  guards={r:0x51510000+i for i,r in enumerate(SAVED)}
  for r,v in guards.items():u.reg_write(r,v)
  u.reg_write(UC_ARM_REG_SP,STACK);u.reg_write(UC_ARM_REG_LR,STOP|1)
  u.ctl_flush_tb();u.emu_start((API[name] if isinstance(name,str) else name)|1,STOP,timeout=3000000,count=300000)
  assert u.reg_read(UC_ARM_REG_PC)==STOP and u.reg_read(UC_ARM_REG_SP)==STACK,'Incomplete call'
  assert all(u.reg_read(r)==v for r,v in guards.items()),'Callee register changed'
  v=u.reg_read(UC_ARM_REG_R0);return v if v<0x80000000 else v-0x100000000
 def descriptor(self,fd):return [hex(self.r(TABLE+fd*12+i)) for i in (0,4,8)]
 def state(self,fd):
  p=self.r(TABLE+fd*12+8)
  return dict(descriptor=self.descriptor(fd),errno=self.err,peer=self.peer,tcp_state=bytes(self.u.mem_read(p+0xe4,1))[0] if p else None)

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);a=p.parse_args();out=require_private_output(a.output);out.mkdir(parents=True)
 raw=(ROOT/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes();assert hashlib.sha256(raw).hexdigest()==SHA
 aux=raw[ROM-0x10020000:ROM-0x10020000+BYTES];checks=[];trace=[];cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
 def check(n,ok):assert ok,n;checks.append(n);print(n,flush=True)
 for name,site in CALLERS.items():
  i=next(cs.disasm(aux[site-IMAGE:site-IMAGE+4],site));check('caller-'+name,i.mnemonic=='bl' and int(i.op_str[1:],0)==API[name])
 # Verify main-CPU publication paths without executing cache operations.
 for label,site,target in [('bind clean',0x102ea494,0x102ea9c0),('send clean',0x102ea596,0x102ea9c0),('recv clean-invalidate',0x102ea64c,0x102ea930)]:
  i=next(cs.disasm(raw[site-0x10020000:site-0x10020000+4],site))
  check('main-'+label,i.mnemonic=='bl' and int(i.op_str[1:],0)==target)
 for label,site,operation in [('clean',0x101e9f5c,'c10'),('invalidate',0x101e9f9a,'c6'),('clean-invalidate',0x101e9fd0,'c14')]:
  i=next(cs.disasm(raw[site-0x10020000:site-0x10020000+4],site))
  check('main-cache-'+label,i.mnemonic=='mcr' and operation in i.op_str)
 check('RPC-group6-socket-table',struct.unpack_from('<5I',aux,0x1fffd4)==(0xa1019ff5,0xa1019fff,0xa101a009,0xa101a013,0xa101a021))
 f=Fixture(aux);check('native-socket-init',f.call(0xa1092f84)==0)
 check('stock-TCP-registration',[f.r(PROTO+4*i) for i in range(3)]==[2,1,6])
 fd=f.call('socket',2,1,0);check('outbound-stream-descriptor',fd==1);trace.append(dict(call='socket',result=fd,state=f.state(fd)))
 peer=MEM+0x100;f.u.mem_write(peer,bytes([16,2,0,21,192,0,2,3])+bytes(8))
 result=f.call('connect',fd,peer,16);check('connect-native-argument-conversion',result==0 and f.events[-1]['port']==21 and f.events[-1]['ipv4']=='c0000203');trace.append(dict(call='connect',result=result,state=f.state(fd)))
 for option in (0x1005,0x1006):
  f.u.mem_write(MEM+0x200,struct.pack('<4I',2,0,500000000,0));v=f.call('setopt',fd,0xffff,option,MEM+0x200,16)
  check('timeout-option-'+hex(option),v==0);trace.append(dict(call='setsockopt',option=hex(option),result=v,state=f.state(fd)))
 f.w(MEM+0x280,16);v=f.call('getopt',fd,0xffff,0x1006,MEM+0x240,MEM+0x280)
 check('timeout-option-roundtrip',v==0 and bytes(f.u.mem_read(MEM+0x240,12))==struct.pack('<3I',2,0,500000000))
 f.u.mem_write(MEM+0x300,b'hello');f.partial=True;n=f.call('send',fd,MEM+0x300,5,0);check('partial-send-forwarded',n==2);trace.append(dict(call='send',result=n,state=f.state(fd)))
 v=f.call('recv',fd,MEM+0x400,16,0);err=f.call('errno');check('native-receive-timeout',v==-1 and err==9);check('native-receive-timeout-nanoseconds',any(w['timeout']==2500 and w['handle']==12 for w in f.waits));trace.append(dict(call='recv timeout',result=v,errno=err,state=f.state(fd),waits=f.waits[-3:]))
 handle=f.r(TABLE+fd*12+8);f.peer='disconnected';f.u.mem_write(handle+0xe4,b'\x08')
 v=f.call('recv',fd,MEM+0x400,16,0);check('native-receive-EOF-after-partial-transfer',v==0);trace.append(dict(call='recv disconnect',result=v,state=f.state(fd)))
 v=f.call('close',fd);check('close-clears-native-descriptor',v==0 and f.descriptor(fd)==['0x0']*3);trace.append(dict(call='close',result=v,state=f.state(fd)))
 check('use-after-close-rejected',f.call('recv',fd,MEM+0x400,16,0)==-1 and f.call('errno')==2)
 check('unsupported-family',f.call('socket',9,1,0)==-1 and f.call('errno')==17)
 check('unsupported-socket-type',f.call('socket',2,99,0)==-1 and f.call('errno')==15)
 # Native fd bounds and exhaustion, with protocol allocation supplied.
 for bad in (0,32,0xffffffff):check('invalid-fd-'+str(bad),f.call('bind',bad,peer,16)==-1 and f.call('errno')==2)
 f=Fixture(aux);f.call(0xa1092f84);fds=[f.call('socket',2,1,6) for i in range(32)]
 check('31-socket-limit',fds==list(range(1,32))+[-1] and f.call('errno')==6)
 # Native bind/listen/accept wrappers and sockaddr output, synthetic peer.
 f=Fixture(aux);f.call(0xa1092f84);fd=f.call('socket',2,1,6);f.u.mem_write(peer,bytes([16,2,8,73,192,0,2,3])+bytes(8))
 check('bind-wrapper',f.call('bind',fd,peer,16)==0)
 check('sockaddr-size-refusal',f.call('bind',fd,peer,15)==-1 and f.call('errno')==5)
 f.u.mem_write(peer+1,b'\x09');check('sockaddr-family-refusal',f.call('bind',fd,peer,16)==-1 and f.call('errno')==17);f.u.mem_write(peer+1,b'\x02')
 check('listen-wrapper',f.call('listen',fd,6)==0)
 f.w(MEM+0x500,16);new=f.call('accept',fd,MEM+0x600,MEM+0x500)
 check('accept-allocates-second-descriptor',new==2)
 check('accept-sockaddr-layout',bytes(f.u.mem_read(MEM+0x600,8))==bytes([16,2,8,73,192,0,2,3]))
 # Original fd-set helper uses bit fd-1, including the highest descriptor.
 f.w(MEM+0x900,0);f.call(0xa1094c36,1,MEM+0x900);f.call(0xa1094c36,31,MEM+0x900)
 check('native-fdset-bit-layout',f.r(MEM+0x900)==0x40000001)
 # Native select time-value conversion and zero return; wait queue is supplied.
 f.w(MEM+0x700,1);f.u.mem_write(MEM+0x800,struct.pack('<4I',2,0,500000000,0))
 v=f.call('select',1,MEM+0x700,0,0,MEM+0x800);trace.append(dict(call='select timeout',result=v,waits=f.waits[-2:]))
 check('select-timeout-return',v==0);check('select-nanoseconds-to-milliseconds',f.waits[-1]['timeout']==2500)
 for bad in (0,33):check('select-count-refusal-'+str(bad),f.call('select',bad,MEM+0x700,0,0,0)==-1 and f.call('errno')==5)
 (out/'trace.json').write_text(json.dumps(trace,indent=2)+'\n')
 (out/'result.json').write_text(json.dumps(dict(passed=True,count=len(checks),checks=checks,image_sha256=SHA,api={k:hex(v|1) for k,v in API.items()},callers={k:hex(v) for k,v in CALLERS.items()},supplied=['RTOS mutex/semaphore/task context and errno storage','TCP factory/control/send peer','empty receive queue and select registration'],native=['socket wrappers and descriptor table','TCP timeout options','TCP receive timeout and EOF','select time-value conversion'],limits=__doc__,camera_access=False,network_access=False),indent=2)+'\n')
 print('PASSED',len(checks))
if __name__=='__main__':main()
