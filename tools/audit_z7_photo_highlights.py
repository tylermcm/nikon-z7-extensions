"""Photo highlights port: scoped compiled/native Z7 C 3.80 audit (MIT).

GUI, files, palette/surfaces and MMIO are supplied. Unrelated daily workers
are suppressed; real converter, consumer, gate and warning driver execute.
No hardware raster or camera timing proof.
"""
import sys,json,struct,argparse,hashlib
from pathlib import Path
sys.path.insert(0,'tools')
from audit_z7_native_warning_transaction import TransactionFixture
from audit_z7_parameters import NATIVE
from build_z7_module_host import STATE
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0
from audit_z7_lcd_shutter_sound import SoundAware
class F(TransactionFixture):
 call=SoundAware.call
 def hook(self,u,a,n,c):
  if a==0x1016fe38:
   length=u.reg_read(UC_ARM_REG_R0)
   if length>0x100000:
    assert length<0x400000
    self.u.mem_map(0xb4000000,0x400000);self.live[0xb4000000]=length;self.ret(0xb4000000);return
  if a==0x1027beae:
   p=u.reg_read(UC_ARM_REG_R0);op=u.mem_read(p+0x9c,1)[0]
   words=struct.unpack('<42I',u.mem_read(p,168))
   handle=self.handles.get(words[7])
   if op in (8,9) and handle and handle[0]=='A:\\Z7ZBR.DAT':
    address,capacity,actual=words[10:13]
    assert capacity==(64 if op==8 else 16) and address%64==0
    if op==9:
     assert handle[2] and handle[1]==0
     chunk=bytes(u.mem_read(address,16));self.files[handle[0]]=chunk
    else:
     assert not handle[2]
     chunk=self.files[handle[0]][handle[1]:handle[1]+capacity]
     if chunk:u.mem_write(address,chunk)
    handle[1]+=len(chunk);self.write(actual,len(chunk));self.ret(0);return
   if op==5:
    path=self.cstring(int.from_bytes(u.mem_read(p+16,4),'little'))
    if path not in ('A:\\Z7APP.BIN',) and path not in self.files:
     self.ret(0x80000010);return
  super().hook(u,a,n,c)


def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--host',type=Path,required=True);p.add_argument('--module',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
 a=p.parse_args();hp=a.host;mp=a.module
 from build_z7_module_host import ROOT
 if a.output.exists() or not a.output.resolve().is_relative_to(ROOT/'.private'):p.error('Choose a new private output')
 h=json.loads((hp/'module-host.emulator.json').read_text());m=json.loads((mp/'module.json').read_text())
 raw=(hp/'module-host.emulator.main.bin').read_bytes();packet=(mp/'Z7APP.BIN').read_bytes()
 assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256'] and hashlib.sha256(packet).hexdigest()==m['module_sha256']
 f=F(raw,h,packet,m)
 f.file_paths=f.file_paths+('A:\\Z7ZBR.DAT',)
 from unicorn import UC_HOOK_MEM_UNMAPPED
 def zero(u,access,address,size,value,context):
  if 0xa0000000<=address<0xb0000000:u.mem_map(address&~0xfff,4096);return True
  return False
 f.u.hook_add(UC_HOOK_MEM_UNMAPPED,zero)
 f.u.hook_del(f.native_code_hook);lo=int(h['host_address'],16)
 f.u.hook_add(UC_HOOK_CODE,f.hook,begin=0x10020000,end=lo-1)
 f.u.hook_add(UC_HOOK_CODE,f.hook,begin=lo+h['host_bytes'],end=0x11ffffff)
 f.call_timeout_us=30000000
 f.load()
 for name in ('z7_tl_worker','z7_td_worker','z7_rvp_worker','persistence_worker'):
  addr=f.address(name)&~1;f.u.hook_add(UC_HOOK_CODE,lambda u,a,n,c:f.ret(0),begin=addr,end=addr)
 checks=[]
 def check(name,ok):
  checks.append(dict(name=name,passed=bool(ok)));print(('PASS ' if ok else 'FAIL ')+name,flush=True)
  if not ok:raise AssertionError(name)
 check('defaults-off-threshold248',f.value('z7_ph_value')==4)
 f.write(f.address('z7_ndm_menu'),0)
 from audit_z7_highlight_frame_gate import SOURCE_APPLY
 from audit_z7_frame_permission import FRAME
 from audit_z7_highlight_plane import MMIO
 from audit_z7_cached_frame import CACHED
 def setvalue(value):f.write(f.address('z7_ph_value'),value);f.gui()
 def settle():f.worker();f.dispatch();f.worker()
 for pattern in (1,2):
  for index,threshold in enumerate((255,248,235,224,213,202,191,180)):
   setvalue(pattern|(index<<2));settle()
   check('native-conversion-pattern%d-threshold%d'%(pattern,threshold),f.parameters()==f.convert(pattern,threshold) and f.lease()==1)
   f.write(FRAME+0x34,0);f.call(SOURCE_APPLY,0,FRAME)
   check('native-plane-enables-pattern%d-threshold%d'%(pattern,threshold),f.read(MMIO+0x430)&1)
 # Both permission consumers must honor the same active lease.
 f.call(CACHED,FRAME+4,1);check('cached-frame-enables-plane',f.read(MMIO+0x430)&1)
 for address,name in ((0xa182ed2c,'menu-task'),(0xa183de04,'playback-task')):
  for state in (1,2,3):
   f.u.mem_write(address,bytes([state]));f.call(SOURCE_APPLY,0,FRAME)
   check('%s-state%d-inhibits-plane'%(name,state),not f.read(MMIO+0x430)&1)
   f.u.mem_write(address,b'\0');f.call(SOURCE_APPLY,0,FRAME)
   check('%s-return-readmits-plane'%name,f.read(MMIO+0x430)&1)
 f.u.mem_write(0xa1829af4,b'\1');f.call(SOURCE_APPLY,0,FRAME)
 check('information-application-inhibits-plane',not f.read(MMIO+0x430)&1)
 f.u.mem_write(0xa1829af4,b'\0')
 setvalue(4);settle()
 check('off-restores-parameters',f.lease()==0 and f.parameters()[0:4]==bytes(4))
 check('off-cleans-plane-without-new-frame',not f.read(MMIO+0x430)&1)
 # Claim/revalidate at dispatch after a GUI setting change.
 setvalue(5);f.worker();cancelled=f.owned('cancelled');setvalue(4);f.dispatch();f.worker()
 check('queued-enable-cancelled-after-off',f.owned('cancelled')>cancelled and not f.read(MMIO+0x430)&1)
 setvalue(5);settle();f.write(FRAME+0x34,0);f.call(SOURCE_APPLY,0,FRAME)
 pages=f.read(0xa181f91c);f.write(pages+8,1);f.gui();settle()
 check('menu-exit-from-live-restores-native-parameters',f.lease()==0)
 f.write(pages+8,0);setvalue(5);settle()
 f.write(0xa24e1e00,1);f.u.mem_write(0xa201d510,b'\1');f.gui();settle()
 check('movie-disables-owned-plane',f.lease(28)==1 and not f.read(MMIO+0x430)&1)
 f.write(0xa24e1e00,0);f.u.mem_write(0xa201d510,b'\0');setvalue(4);settle()
 check('photo-return-restores-baseline',f.lease()==0 and f.parameters()[0:4]==bytes(4))
 # Independent saved records exercise the actual compiled preference reader.
 # The complete QEMU menu walk covers quiet-worker writing of the same file.
 path='A:\\Z7ZBR.DAT'
 def record(v):return struct.pack('<4I',0x425a375a,1,v,(0x425a375a^0x100^(v*0x9e3779b1))&0xffffffff)
 for pattern in range(3):
  for threshold in range(8):
   value=pattern|(threshold<<2);f.files[path]=record(value)
   f.write(f.address('z7_ph_value'),4);f.call(f.address('ph_prepare'))
   check('saved-choice-%d-%d'%(pattern,threshold),f.value('z7_ph_value')==value)
 for name,data in (('short',record(5)[:8]),('checksum',record(5)[:-1]+b'\0'),('invalid-pattern',record(7)),('invalid-threshold',record(33))):
  f.files[path]=data;f.write(f.address('z7_ph_value'),4);f.call(f.address('ph_prepare'))
  check('rejected-record-'+name,f.value('z7_ph_value')==4)
 a.output.parent.mkdir(parents=True,exist_ok=True)
 a.output.write_text(json.dumps(dict(passed=True,checks=checks,module_sha256=m['module_sha256'],host_sha256=h['main_payload_sha256'],scope=__doc__),indent=2)+'\n',encoding='utf-8',newline='\n')
if __name__=='__main__':main()
