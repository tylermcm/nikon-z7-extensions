"""MIT. Bound compiled zebra synchronization under persistent STREX failure.

--allow-blocked retains the original 4096-instruction reproducer on old hosts.
Only emulated exclusive-store results are supplied; firmware bytes are unmodified.
Physical LDREX/cache behavior and native kernel progress remain unproven.
"""
import argparse,gc,hashlib,json,struct
from pathlib import Path
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from unicorn import UC_HOOK_CODE
import unicorn.arm_const as arm
from audit_z7_native_warning_host import NativeHostFixture
from audit_z7_parameters import NATIVE,PACKET,PAYLOAD
from audit_splash_image import ARGUMENTS,SAVED,STACK,STOP
from build_z7_module import build
from build_z7_module_host import ROOT,STATE,ZIG


def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--host',type=Path,required=True);p.add_argument('--module',type=Path)
 p.add_argument('--output',type=Path,required=True);p.add_argument('--allow-blocked',action='store_true')
 a=p.parse_args()
 if a.output.exists() or not a.output.resolve().is_relative_to(ROOT/'.private'):p.error('Choose a new private output')
 h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
 assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
 if h.get('serial_zebra_hooks'):
  from audit_z7_host_no_exclusives import audit
  result=audit((a.host/'module-host.emulator.eg.bin').read_bytes(),h,(ROOT/'.private/stock-main.bin').read_bytes())
  result.update(no_exclusive_fault_sites=True,scope='The review redesign contains no exclusive instructions; the retired STREX injector is inapplicable. '+result['scope'])
  a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8',newline='\n')
  print(json.dumps(dict(passed=result['passed'],exclusive_fault_sites=0)))
  raise SystemExit(0 if result['passed'] else 2)
 packet,metadata=build(ROOT/'z7-native-modules/examples/highlight_atomic_probe.c',zig=ZIG)
 checks=[];observations=[]
 def check(name,ok):
  checks.append(dict(name=name,passed=bool(ok)));print(('PASS ' if ok else 'FAIL ')+name,flush=True)
 def fixture():
  gc.collect()
  f=NativeHostFixture(raw,h,packet,metadata);assert f.load()==8;return f
 def fault_call(f,address,args=(),fail=True,budget=12000,fail_word=None):
  d=Cs(CS_ARCH_ARM,CS_MODE_THUMB);events=[];instructions=[0]
  def hook(u,pc,size,context):
   instructions[0]+=1
   if not fail:return
   op=next(d.disasm(bytes(u.mem_read(pc,size)),pc),None)
   if op and op.mnemonic.startswith('strex'):
    if fail_word is not None:
     ptr=op.op_str.split('[')[1].split(']')[0].split(',')[0]
     ptr={'sb':'r9','sl':'r10','fp':'r11','ip':'r12'}.get(ptr,ptr)
     if u.reg_read(getattr(arm,'UC_ARM_REG_'+ptr.upper()))!=fail_word:return
    reg=op.op_str.split(',')[0];reg={'sb':'r9','sl':'r10','fp':'r11','ip':'r12'}.get(reg,reg)
    u.reg_write(getattr(arm,'UC_ARM_REG_'+reg.upper()),1);u.reg_write(arm.UC_ARM_REG_PC,(pc+size)|1);events.append(hex(pc))
  handle=f.u.hook_add(UC_HOOK_CODE,hook)
  for reg in ARGUMENTS:f.u.reg_write(reg,0)
  for reg,value in zip(ARGUMENTS,args):f.u.reg_write(reg,value)
  guards={reg:0x51510000+n for n,reg in enumerate(SAVED)}
  for reg,value in guards.items():f.u.reg_write(reg,value)
  f.u.reg_write(arm.UC_ARM_REG_SP,STACK);f.u.reg_write(arm.UC_ARM_REG_LR,STOP|1)
  try:f.u.emu_start(address|1,STOP,timeout=3000000,count=budget)
  finally:f.u.hook_del(handle)
  returned=f.u.reg_read(arm.UC_ARM_REG_PC)==STOP
  intact=returned and f.u.reg_read(arm.UC_ARM_REG_SP)==STACK and all(f.u.reg_read(r)==v for r,v in guards.items())
  observations.append(dict(entry=hex(address),returned=returned,abi_intact=intact,instructions=instructions[0],exclusive_store_failures=len(events),sites=sorted(set(events))))
  return returned and intact,f.u.reg_read(arm.UC_ARM_REG_R0),len(events)
 sym=h['symbols'];owner=NATIVE+0x4300;slot=NATIVE+0x4400
 f=fixture();ok,result,n=fault_call(f,sym['z7_native_gate_enter'],(owner,0x1023babd),budget=4096)
 check('original-4096-instruction-reproducer-now-returns-native-fallback',ok and result==0 and 0<n<=9)
 if not ok and a.allow_blocked:
  report=dict(passed=False,reproduced=True,installation_blocker=True,host_main_sha256=h['main_payload_sha256'],checks=checks,observations=observations)
  a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8',newline='\n');raise SystemExit(2)
 check('failed-acquisition-parks-until-reboot-without-publishing-owner',f.read(STATE+324)==2 and f.read(STATE+312)==0)
 f=fixture();api=f.read(f.address('native_saved'));enable=f.read(api+64);base=f.read(STATE+48)
 f.write(STATE+48,0);f.write(STATE+92,0);f.write(STATE+76,base);f.write(STATE+324,0)
 ok,r,n=fault_call(f,enable,fail_word=STATE+324)
 check('activation-flag-monitor-failure-bounded-releases-lane-and-parks',ok and r==0 and n==3 and f.read(STATE+324)==2 and f.read(STATE+308)&3==0)
 ok,r,n=fault_call(f,enable,fail=False)
 check('initialization-cannot-reactivate-sticky-fault',ok and r==0 and f.read(STATE+324)==2)
 for terminal in (False,True):
  for role in ('gate','parameter'):
   f=fixture()
   if terminal:f.write(STATE+308,0xfffffffc)
   f.u.mem_write(PACKET,struct.pack('<7I',0,0,0,0,0x42060007,PAYLOAD,0))
   args=(owner,0x1023babd) if role=='gate' else (PACKET,slot)
   token=f.call(sym['z7_native_'+role+'_enter'],*args);assert token not in (0,0xffffffff)
   leave_args=(owner,token) if role=='gate' else (slot,)
   ok,_,n=fault_call(f,sym['z7_native_'+role+'_leave'],leave_args)
   check(f'{role}-terminal{terminal}-release-failure-bounded-and-parks',ok and n==3 and f.read(STATE+324)==2)
   before=(f.read(STATE+308),f.read(STATE+312))
   ok,r,n=fault_call(f,sym['z7_native_gate_enter'],(owner+4,0x1023babd))
   check(f'{role}-terminal{terminal}-stale-owner-never-blocks-native',ok and r==0 and n==0 and before==(f.read(STATE+308),f.read(STATE+312)))
 for stuck in (1,2,3):
  f=fixture();f.write(STATE+308,stuck);f.write(STATE+312,owner)
  f.u.mem_write(PACKET,struct.pack('<7I',0,0,0,0,0x42060007,PAYLOAD,0));before=len(f.events)
  ok,r,n=fault_call(f,sym['z7_native_parameter_enter'],(PACKET,slot),fail=False)
  check(f'never-released-role{stuck}-foreign-admission-bounded-native-fallback',ok and r==0 and f.read(slot)==0 and f.read(STATE+324)==2 and f.read(STATE+308)==stuck and f.read(STATE+312)==owner)
  check(f'never-released-role{stuck}-at-most-two-one-ms-delays',sum(e==('delay',1) for e in f.events[before:])==2)
 for name,args,want in (
  ('z7_owned_frame_enter',(owner,),0xffffffff),('z7_owned_parameter_enter',('descriptor',),0xffffffff),
  ('z7_highlight_source_enter',(0,0),0),('z7_highlight_consumer_enter',('descriptor',),3),
  ('z7_primary_frame_permission',(NATIVE,1),1),('z7_cached_frame_permission',(NATIVE,1),1),
  ('z7_highlight_consumer_enter',(PACKET,),0)):
  f=fixture();args=tuple(f.read(STATE+212) if x=='descriptor' else x for x in args)
  f.u.mem_write(PACKET,struct.pack('<7I',0,0,0,0,0x42060007,PAYLOAD,0));f.write(PAYLOAD,0)
  ok,r,n=fault_call(f,sym[name],args)
  check(name+('-foreign' if args==(PACKET,) else '')+'-persistent-strex-failure',ok and r==want and n==3)
 f=fixture();f.write(STATE+324,2)
 data=struct.pack('<25I',0,*range(1,25));f.u.mem_write(PAYLOAD,data+bytes(4))
 f.u.mem_write(PACKET,struct.pack('<7I',0,0,0,0,0x42060007,PAYLOAD,0));before=bytes(f.u.mem_read(PACKET,28))
 check('parked-host-original-native-consumer-copies-and-acks-without-module-callback',
       f.call(0x10239840,PACKET)==1 and f.read(PAYLOAD+100)==1 and f.read(f.address('z7_ph_calls'))==0 and bytes(f.u.mem_read(PACKET,28))==before)
 for name,state,want in (
  ('atomic_publish',None,0),('atomic_lease_publish',None,0),('atomic_submit',None,0),
  ('atomic_begin',2,3),('atomic_cancel',3,3),('atomic_cache_begin',None,0),('atomic_cache_end',None,1)):
  f=fixture()
  if state is not None:f.write(f.address('atomic_request')+132,state)
  ok,r,n=fault_call(f,f.address(name))
  check(name+'-persistent-strex-failure-bounded',ok and r==want and 0<n<=18)
 f=fixture();req=f.address('atomic_request');f.write(req+132,3)
 for _ in range(5):
  ok,r,_=fault_call(f,f.address('atomic_reap'),fail=False);assert ok and r==0
 check('missing-owned-completion-remains-resident-without-spinning-or-reuse',f.read(req+132)==3)
 module_hash=None
 if a.module:
  from audit_z7_photo_highlights import F
  m=json.loads((a.module/'module.json').read_text());full=(a.module/'Z7APP.BIN').read_bytes();module_hash=m['module_sha256']
  f=F(raw,h,full,m)
  from unicorn import UC_HOOK_MEM_UNMAPPED
  def zero(u,access,address,size,value,context):
   if 0xa0000000<=address<0xb0000000:u.mem_map(address&~0xfff,4096);return True
   return False
  f.u.hook_add(UC_HOOK_MEM_UNMAPPED,zero)
  f.u.hook_del(f.native_code_hook);lo=int(h['host_address'],16)
  f.u.hook_add(UC_HOOK_CODE,f.hook,begin=0x10020000,end=lo-1)
  f.u.hook_add(UC_HOOK_CODE,f.hook,begin=lo+h['host_bytes'],end=0x11ffffff)
  f.load()
  ok,r,n=fault_call(f,f.address('highlight_frame_native_publish'),(NATIVE+0x6000,))
  check('actual-full-module-frame-publication-persistent-strex-failure',ok and r==0 and n==3)
 report=dict(passed=all(x['passed'] for x in checks),reproduced=False,installation_blocker=not all(x['passed'] for x in checks),host_main_sha256=h['main_payload_sha256'],module_sha256=module_hash,checks=checks,observations=observations,scope=__doc__,card_access=False,flashed=False)
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8',newline='\n')
 raise SystemExit(0 if report['passed'] else 2)

if __name__=='__main__':main()
