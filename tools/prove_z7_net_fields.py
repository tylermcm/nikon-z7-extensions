"""Verify address-only original-Z7 network logger field bindings (MIT).

Instruction text and firmware-derived evidence are emitted only under .private.
Value paths execute separately in audit_z7_net_log.py. No camera or network.
"""
import argparse,hashlib,json,struct
from pathlib import Path
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from decode_z7_net_log import ADDRESSES,NAMES
from prepare_flash_review import require_private_output
ROOT=Path(__file__).resolve().parents[1]
SHA='e6df1764323fb1c287159dd3ce1c84ac93c72b96ba6eb09c070295c093fecbff'
SITES=((0x102b2410,0x102b22b8,0x102b22be,0x102b229c,0x102b22ce),
       (0x102b25a6,0x102b22e2,0x102b22e8,0x102b22fc,0x102b2302),
       (0x102b427a,), (0x102cd2c4,0x102cd368),(0x102cd2c4,0x102cd368),(0x102df180,))
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();out=require_private_output(a.output);out.mkdir(parents=True)
 raw=(ROOT/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes();assert hashlib.sha256(raw).hexdigest()==SHA
 cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB);fields=[]
 for i,(address,name,sites) in enumerate(zip(ADDRESSES,NAMES,SITES)):
  instructions=[]
  for site in sites:
   instruction=next(cs.disasm(raw[site-0x10020000:site-0x10020000+4],site))
   assert instruction.mnemonic.startswith('strb') if i!=5 else instruction.mnemonic=='blx'
   instructions.append(dict(address=hex(site),instruction=instruction.mnemonic+' '+instruction.op_str))
  fields.append(dict(name=name,address=hex(address),bytes=4 if i==5 else 1,writer_sites=instructions))
 # Main service and operation tables must point to the reviewed native paths.
 def boot(ram):return struct.unpack_from('<I',raw,ram-0xa1800000+0x11e9c214-0x10020000)[0]
 assert boot(0xa18e2e10)==0x102cd527 and boot(0xa18e2e74)==0x102cd621
 assert boot(0xa18e2e14)==0x102cd8f7 and boot(0xa18e2e78)==0x102cdad7
 for site,want in ((0x102b2674,0xa18e2038),(0x102b42a0,0xa18e2f30),(0x102cd680,0xa18e2dbc),(0x102ce2cc,0xa286eedc)):
  assert struct.unpack_from('<I',raw,site-0x10020000)[0]==want
 result=dict(passed=True,image_sha256=SHA,fields=fields,writer_sites=sum(map(len,SITES)),operation_table_checks=4,guard_literal_checks=4,
  excluded=['unproved persistent AP/STA selector','physical peer-link bit','unproved transfer-busy flag','airplane property','Bluetooth pairing state'],
  limits='Native state codes and last published IPv4; no atomic snapshot, hardware state or auxiliary-memory polling')
 (out/'proof.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(passed=True,fields=6,writer_sites=result['writer_sites'])))
if __name__=='__main__':main()
