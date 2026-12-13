"""Installation safety gate: inject continuously failing STREX in API72 (MIT).

Exit 2 means the bounded model reproduces nontermination, not a camera test.
No firmware instruction is modified; only the emulated exclusive-store result
is supplied. Private inputs and output only. This does not establish whether
physical exclusives succeed on the camera's memory mapping.
"""
import sys,json,argparse,hashlib
from pathlib import Path
sys.path.insert(0,'tools')
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from unicorn import UC_HOOK_CODE
import unicorn.arm_const as arm
from audit_z7_native_warning_host import NativeHostFixture
from build_z7_module import build
from build_z7_module_host import ZIG,STATE
from audit_splash_image import ARGUMENTS,STACK,STOP
args_parser=argparse.ArgumentParser(description=__doc__)
args_parser.add_argument('--host',type=Path,required=True)
args_parser.add_argument('--output',type=Path,required=True)
a=args_parser.parse_args()
from build_z7_module_host import ROOT
if a.output.exists() or not a.output.resolve().is_relative_to(ROOT/'.private'):args_parser.error('Choose a new private output')
hp=a.host;h=json.loads((hp/'module-host.emulator.json').read_text());raw=(hp/'module-host.emulator.main.bin').read_bytes()
assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
b,m=build(Path('z7-native-modules/examples/native_warning_host_probe.c').resolve(),zig=ZIG.resolve())
f=NativeHostFixture(raw,h,b,m);assert f.load()==8
enter=h['symbols']['z7_native_gate_enter'];leave=h['symbols']['z7_native_gate_leave'];owner=0x12345678
ok=f.call(enter,owner,0x1023babd);assert ok not in (0,0xffffffff);f.call(leave,owner,ok)
d=Cs(CS_ARCH_ARM,CS_MODE_THUMB);ops={a:(size,op.split(',')[0].strip()) for a,size,mnem,op in d.disasm_lite(raw[(enter&~1)-0x10020000:(leave&~1)-0x10020000],enter&~1) if mnem=='strex'}
assert ops
hits=[]
def fail(u,address,size,ctx):
 if address in ops:
  n,reg=ops[address];reg={'sb':'r9','sl':'r10','fp':'r11','ip':'r12'}.get(reg,reg)
  u.reg_write(getattr(arm,'UC_ARM_REG_'+reg.upper()),1);u.reg_write(arm.UC_ARM_REG_PC,(address+n)|1);hits.append(address)
f.u.hook_add(UC_HOOK_CODE,fail,begin=enter&~1,end=(leave&~1)-1)
for reg in ARGUMENTS:f.u.reg_write(reg,0)
f.u.reg_write(arm.UC_ARM_REG_R0,owner);f.u.reg_write(arm.UC_ARM_REG_R1,0x1023babd);f.u.reg_write(arm.UC_ARM_REG_SP,STACK);f.u.reg_write(arm.UC_ARM_REG_LR,STOP|1)
f.u.emu_start(enter|1,STOP,timeout=1000000,count=4096)
r=dict(reproduced=len(hits)>1 and f.u.reg_read(arm.UC_ARM_REG_PC)!=STOP,exclusive_store_failures=len(hits),instruction_budget=4096,pc=hex(f.u.reg_read(arm.UC_ARM_REG_PC)),state_address=hex(STATE+308),host_main_sha256=h['main_payload_sha256'],scope='Fault injection only: STREX always fails at the API72 native gate; physical exclusives/cache behavior not measured',installation_blocker=True)
a.output.parent.mkdir(parents=True,exist_ok=True)
a.output.write_text(json.dumps(r,indent=2)+'\n',encoding='utf-8',newline='\n')
print(json.dumps(r));raise SystemExit(2 if r['reproduced'] else 0)
