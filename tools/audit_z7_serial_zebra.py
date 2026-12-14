"""MIT. Execute the exclusive-free review host and module with supplied services.

Native frame/parameter/converter/gate code executes. Kernel, GUI, files, palette,
MMIO and the task schedules are fixtures. No physical task-affinity or pixel proof.
"""
import argparse,copy,gc,hashlib,json,struct
from pathlib import Path
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_UNMAPPED,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
from audit_z7_photo_highlights import F
from audit_z7_module_host import HostFixture
from audit_z7_highlight_submission import enter,returned
from audit_z7_parameters import NATIVE,PACKET,PAYLOAD,CALLER_STACK
from audit_z7_frame_permission import FRAME
from audit_z7_highlight_plane import MMIO
from audit_splash_image import STACK,STOP
from build_z7_module_host import ROOT,STATE
from unicorn.arm_const import UC_ARM_REG_PC,UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3


def loop_call(f,site,*args):
 # Execute the actual image BL, entry trampoline and return to site+4. Stop
 # before the next native loop instruction, never substitute its BL target.
 def returned(u,address,size,context):u.reg_write(UC_ARM_REG_PC,STOP|1)
 handle=f.u.hook_add(UC_HOOK_CODE,returned,begin=site+4,end=site+4)
 try:return f.call(site,*args)
 finally:f.u.hook_del(handle)


def main():
 p=argparse.ArgumentParser(description=__doc__)
 for key in ('host','module','api44','output'):p.add_argument('--'+key,type=Path,required=True)
 a=p.parse_args()
 if a.output.exists() or not a.output.resolve().is_relative_to(ROOT/'.private'):p.error('New private output required')
 h=json.loads((a.host/'module-host.emulator.json').read_text());m=json.loads((a.module/'module.json').read_text())
 raw=(a.host/'module-host.emulator.main.bin').read_bytes();packet=(a.module/'Z7APP.BIN').read_bytes()
 assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256'] and hashlib.sha256(packet).hexdigest()==m['module_sha256']
 checks=[]
 def check(name,ok):
  checks.append(dict(name=name,passed=bool(ok)));print(('PASS ' if ok else 'FAIL ')+name,flush=True)
  if not ok:raise AssertionError(name)
 # Legacy fixture aliases only prevent its source-entry observer from matching.
 # They do not alter firmware, SDK fields, host state or a native return value.
 fixture_report=copy.deepcopy(h);fixture_report['highlight_bridges']={'highlight_source_original':0xffffffff}
 f=F(raw,fixture_report,packet,m)
 def zero(u,access,address,size,value,context):
  if 0xa0000000<=address<0xb0000000:u.mem_map(address&~0xfff,4096);return True
  return False
 f.u.hook_add(UC_HOOK_MEM_UNMAPPED,zero)
 f.u.hook_del(f.native_code_hook);lo=int(h['host_address'],16)
 f.u.hook_add(UC_HOOK_CODE,f.hook,begin=0x10020000,end=lo-1)
 f.u.hook_add(UC_HOOK_CODE,f.hook,begin=lo+h['host_bytes'],end=0x11ffffff)
 entry_traces=[]
 def entries(label):
  for site in (0x1023a0c4,0x1023a120):
   trace=[];traffic=[]
   watched={site,0x1034866e,h['serial_bridges']['frame'],h['serial_bridges']['frame_original'],0x10348678,0x10348686,site+4}
   hook=f.u.hook_add(UC_HOOK_CODE,lambda u,addr,n,c:trace.append(addr) if addr in watched else None)
   mem=f.u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,lambda u,k,addr,n,v,c:traffic.append(addr),begin=0xa9700000,end=0xa97fffff)
   try:loop_call(f,site,0,FRAME)
   finally:f.u.hook_del(hook);f.u.hook_del(mem)
   ok=trace[:4]==[site,0x1034866e,h['serial_bridges']['frame'],h['serial_bridges']['frame_original']] and trace[-1]==site+4 and not traffic
   check(label+'-actual-callsite-'+hex(site)+'-bridge-native-return-zero-a97',ok)
   entry_traces.append(dict(case=label,site=hex(site),trace=[hex(x) for x in trace],a97_accesses=len(traffic)))
 # Before module init, the native table and host remain untouched.
 entries('no-module')
 status=f.call(h['symbols']['z7_module_load_once'],STATE);f.base=f.words()[12];f.setword(40,status)
 check('full-combined-initializes-on-api72-with-256-byte-host',status==8)
 f.focal_object_global=f.address('z7_focal_object');f.focal_renderer=f.address('focal_painter');f.cleanup_running=True
 # Publish the module grid table through the existing API44 GUI commit.
 f.call(h['symbols']['z7_display_before_paint'])
 f.call(h['symbols']['z7_display_before_update'])
 check('existing-api44-grid-commit-publishes-marker-and-resident-table',f.read(0xa1836f8c+16)==f.address('callbacks') and f.read(f.address('callbacks'))==h['symbols']['z7_serial_menu_marker'])
 for obj,target,label in [(0xa1836f8c,f.read(f.address('callbacks')+24)&~1,'module'),(0,0x104efa6a,'native')]:
  forwarded=[]
  def callback(u,address,n,c):
   forwarded.append(tuple(u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)));f.ret(1)
  handle=f.u.hook_add(UC_HOOK_CODE,callback,begin=target,end=target)
  try:f.call(h['symbols']['z7_serial_menu_marker'],obj,0x11223344,0x55667788,0x99aabbcc)
  finally:f.u.hook_del(handle)
  check('menu-marker-preserves-r1-r3-to-'+label,forwarded==[(obj,0x11223344,0x55667788,0x99aabbcc)])
 f.call(f.address('sz_frame_done'),1)
 check('null-frame-release-is-no-op',f.value('sz_input_pointer')==0)
 for name in ('z7_tl_worker','z7_td_worker','z7_rvp_worker','persistence_worker'):
  address=f.address(name)&~1;f.u.hook_add(UC_HOOK_CODE,lambda u,a,n,c:f.ret(0),begin=address,end=address)
 def setting(v):
  f.write(f.address('z7_ph_value'),v);f.gui();f.call(f.address('serial_gui_publish'))
 def tick():f.call(f.address('serial_worker'))
 def dispatch():
  if not f.queued:raise AssertionError(dict(gui=bytes(f.u.mem_read(f.address('sz_gui'),16)).hex(),ndm=f.value('z7_ndm_menu'),armed=f.value('sz_armed'),state=hex(f.read(0xa180a588)),native=f.parameters().hex()))
  return f.call(0x10239840,f.queued[-1])
 def settle():tick();dispatch();tick()
 access=[]
 handle=f.u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,lambda u,k,a,n,v,c:access.append((k,a,n)),begin=0xa9700000,end=0xa97fffff)
 # With Off since startup, every new hook is a no-work delegate, including no
 # added host-workspace traffic. The original native gate is not patched.
 setting(4);tick();entries('off');access.clear()
 check('off-frame-delegates-original-pointer',f.call(h['symbols']['z7_serial_frame'],0,FRAME)==0)
 check('off-new-source-hook-has-zero-a97-traffic',not access)
 f.u.hook_del(handle)
 for pattern in (1,2):
  for index,threshold in enumerate((255,248,235,224,213,202,191,180)):
   setting(pattern|(index<<2));settle()
   check('native-copy-pattern%d-threshold%d'%(pattern,threshold),f.parameters()==f.convert(pattern,threshold))
   before=bytes(f.u.mem_read(FRAME,0x4b8));f.write(FRAME+0x34,0);before=bytes(f.u.mem_read(FRAME,0x4b8))
   f.call(0x1034866e,0,FRAME);native_identity=f.read(0xa1d5f5d4)
   result=loop_call(f,0x1023a0c4,0,FRAME)
   check('source-native-frame-pattern%d-threshold%d'%(pattern,threshold),result==1 and f.control()&1)
   check('native-retained-input-identity-pattern%d-threshold%d'%(pattern,threshold),f.read(0xa1d5f5d4)==native_identity)
   check('source-input-immutable-pattern%d-threshold%d'%(pattern,threshold),bytes(f.u.mem_read(FRAME,0x4b8))==before)
 setting(4);settle()
 check('off-restores-native-baseline-and-cleans-plane-with-original-gate',f.parameters()==bytes(100) and not f.control()&1)
 tick();check('off-drained-worker-disarms-hooks',f.value('sz_armed')==0)
 access.clear();handle=f.u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,lambda u,k,a,n,v,c:access.append((k,a,n)),begin=0xa9700000,end=0xa97fffff)
 f.native(bytes(100))
 check('off-native-consumer-keeps-stock-copy-ack-and-zero-a97-traffic',f.parameters()==bytes(100) and f.read(PAYLOAD+100)==1 and not access)
 f.u.hook_del(handle)
 setting(5);tick();pending=f.queued[-1];applied=f.value('z7_sz_applied');setting(4)
 check('queued-enable-cancels-after-gui-off',dispatch()==0 and f.parameters()==bytes(100))
 tick();check('cancelled-request-retires-without-enabling',f.read(f.address('sz_request')+132)==0 and f.value('z7_sz_applied')==applied)
 setting(5);settle()
 f.write(FRAME+0x34,0)
 check('permission-borrow-admitted-for-restore-test',f.call(h['symbols']['z7_serial_frame'],0,FRAME)==1)
 f.write(FRAME+0x34,2)
 f.call(h['symbols']['z7_serial_frame_done'],f.address('serial_hooks'),1)
 check('permission-restored-unconditionally-and-pointer-cleared',f.read(FRAME+0x34)==0 and f.value('sz_input_pointer')==0)
 check('frame-role-admission-for-contention-test',f.call(h['symbols']['z7_serial_frame'],0,FRAME)==1)
 setting(9);tick();before=f.parameters()
 check('busy-frame-cancels-owned-parameter-without-native-write',dispatch()==0 and f.parameters()==before)
 # Return the sole source writer's flag through the compiled release callback.
 f.call(h['symbols']['z7_serial_frame_done'],f.address('serial_hooks'),1)
 settle();check('withdrawn-owned-request-retries-on-later-worker-tick',f.parameters()==f.convert(1,235))
 setting(4);settle();tick()
 # A stale, unregistered private command must never reach the parameter writer.
 f.u.mem_write(PAYLOAD,bytes(104));f.u.mem_write(PACKET,struct.pack('<7I',0,0,0,0,0x7a375a42,PAYLOAD,0))
 old=f.parameters();f.call(0x10239840,PACKET)
 check('inactive-private-command-is-rejected-without-native-parameter-write',f.parameters()==old and f.read(PAYLOAD+100)==0)
 # The actual source loop owns only role0, and the parameter task only role1.
 # A stuck peer or same-role recursion is one bounded admission, never a wait.
 for role in (0,1):
  f.write(f.address('sz_intent')+(1-role)*4,1)
  check('stuck-peer-role%d-never-waits'%role,f.call(f.address('sz_enter'),role)==0)
  f.write(f.address('sz_intent')+(1-role)*4,0)
 setting(5);tick();held=f.queued[-1];state=f.read(f.address('sz_request')+132)
 for _ in range(4):tick()
 check('missing-completion-keeps-one-immutable-resident-request-without-waiting',f.queued[-1]==held and f.read(f.address('sz_request')+132)==state and state==2)
 # API44 cold/missing-file host-workspace trace must match exactly.
 oldh=json.loads((a.api44/'module-host.emulator.json').read_text());oldraw=(a.api44/'module-host.emulator.main.bin').read_bytes()
 traces=[]
 for image,report in [(oldraw,oldh),(raw,h)]:
  g=HostFixture(image,report,b'',case='missing');events=[]
  def mem(u,k,addr,n,v,c):events.append((k,addr,n,v if k==17 else bytes(u.mem_read(addr,n)).hex()))
  g.u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,mem,begin=0xa9700000,end=0xa97fffff)
  g.call(0x101e3d94);g.call(report['symbols']['z7_module_load_once'],STATE);traces.append(events)
  del g;gc.collect()
 check('no-card-cold-loader-a97-traffic-identical-to-api44',traces[0]==traces[1])
 result=dict(passed=True,checks=checks,host_main_sha256=h['main_payload_sha256'],module_sha256=m['module_sha256'],
             entry_traces=entry_traces,api44_workspace_accesses=len(traces[0]),scope=__doc__,card_access=False,flashed=False)
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8',newline='\n')
 print(json.dumps(dict(passed=True,checks=len(checks))))

if __name__=='__main__':main()
