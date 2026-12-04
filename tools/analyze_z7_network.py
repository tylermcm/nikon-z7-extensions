"""Static original-Z7 C3.80 network map; independent MIT research.

Address anchors only. Firmware bytes, strings and disassembly stay in a new
private output directory. ARM926 architecture ideas credit JKWTCN's MIT
z7ii-extensions; no Z7 II callable addresses are used here.
"""
import argparse,hashlib,json,re,struct
from pathlib import Path
from capstone import Cs,CS_ARCH_ARM,CS_MODE_ARM,CS_MODE_THUMB
from prepare_flash_review import require_private_output
ROOT=Path(__file__).resolve().parents[1]
IMAGE=ROOT/'.private/builds/20261020-laptop-01/stock-main.bin'
BASE=0x10020000
SHA='e6df1764323fb1c287159dd3ce1c84ac93c72b96ba6eb09c070295c093fecbff'
AUX_ROM,AUX_RAM,AUX_BYTES=0x11bad6a0,0xa1000000,0x204a00
ANCHORS={'phone_event':0x102b2234,'phone_source':0x102b2684,'pc_source':0x102b42b0,
 'socket_source':0x11bc7b68,'stack_init':0x11c33584,'dhcp_socket':0x11c485a8,
 'dhcp_bind':0x11c48614,'dhcp_daemon':0x11c4a568,'driver_init':0x11c7206c,
 'driver_infrastructure':0x11c78ffc,'ftp_profile':0x11ba4284,'http_profile':0x11ba4290}
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
 out=require_private_output(a.output);out.mkdir(parents=True)
 raw=IMAGE.read_bytes();assert hashlib.sha256(raw).hexdigest()==SHA
 def word(rom):return struct.unpack_from('<I',raw,rom-BASE)[0]
 def text(rom):return raw[rom-BASE:raw.index(b'\0',rom-BASE)].decode('ascii',errors='replace')
 assert word(0x11db20a0)==AUX_BYTES and AUX_ROM+AUX_BYTES==0x11db20a0
 assert word(AUX_ROM)==0xe59ff018 and word(AUX_ROM+32)==AUX_RAM+0x60
 anchors={k:dict(rom=hex(v),runtime=hex(AUX_RAM+v-AUX_ROM) if AUX_ROM<=v<AUX_ROM+AUX_BYTES else hex(v),text=text(v)) for k,v in ANCHORS.items()}
 strings=[dict(rom=hex(BASE+m.start()),text=m.group().decode('ascii')) for m in re.finditer(rb'[ -~]{5,}',raw)
          if re.search(rb'(?i)wifi|wlan|snapbridge|socket|http|ftp|dhcp|kstack',m.group())]
 (out/'strings.json').write_text(json.dumps(strings,indent=2)+'\n')
 # Conservative Thumb literal/ADR candidates. Raw scans also see data words;
 # a hit becomes a function binding only after control-flow review.
 xrefs=[]
 for lo,hi,runtime in [(0x102b0000,0x102b5460,0x102b0000),(0x10440000,0x10450000,0x10440000),(AUX_ROM,AUX_ROM+AUX_BYTES,AUX_RAM)]:
  targets={int(v['runtime'],16):k for k,v in anchors.items()}
  for rom in range(lo,hi-4,2):
   address=runtime+rom-lo;h=struct.unpack_from('<H',raw,rom-BASE)[0];kind=None;value=None;pool=None
   if h&0xf800==0x4800:
    pool=(address+4)&~3;pool+=(h&255)*4;src=lo+pool-runtime
    if lo<=src<hi-3:value=word(src);kind='ldr-literal'
   elif h&0xf800==0xa000:value=((address+4)&~3)+(h&255)*4;kind='adr'
   if value in targets:xrefs.append(dict(anchor=targets[value],rom=hex(rom),runtime=hex(address),kind=kind,pool=hex(pool) if pool else None))
 (out/'xref-candidates.json').write_text(json.dumps(xrefs,indent=2)+'\n')
 # Private decoded neighborhoods, with both ROM and runtime provenance.
 listings=[]
 windows=[('main-phone',0x102b2000,0x102b2700,0x102b2000,CS_MODE_THUMB),
          ('main-pc',0x102b3f00,0x102b4300,0x102b3f00,CS_MODE_THUMB),
          ('aux-loader',0x102e90b0,0x102e914c,0x102e90b0,CS_MODE_THUMB),
          ('aux-reset',AUX_ROM,AUX_ROM+0x1c4,AUX_RAM,CS_MODE_ARM),
          ('native-dhcp-ping',AUX_ROM+0x9ac10,AUX_ROM+0x9ad8c,0xa109ac10,CS_MODE_THUMB),
          ('native-socket-factory',AUX_ROM+0x92fe6,AUX_ROM+0x93160,0xa1092fe6,CS_MODE_THUMB)]
 for ref in xrefs:
  if ref['anchor'] not in ('socket_source','stack_init','dhcp_socket','dhcp_bind','driver_init','driver_infrastructure'):continue
  rom=int(ref['rom'],16);addr=int(ref['runtime'],16)
  windows.append((ref['anchor'],rom-80,rom+40,addr-80,CS_MODE_THUMB))
 for name,lo,hi,address,mode in windows:
  cs=Cs(CS_ARCH_ARM,mode);cs.skipdata=True
  listings.append(f'\n{name} ROM {lo:08x} runtime {address:08x}')
  listings.extend(f'{i.address:08x} {i.mnemonic} {i.op_str}' for i in cs.disasm(raw[lo-BASE:hi-BASE],address))
 (out/'disassembly-private.txt').write_text('\n'.join(listings)+'\n')
 # ARM scatter table uses signed offsets relative to the ADR at reset+0x15c.
 origin=AUX_RAM+0x190
 start=origin+struct.unpack_from('<i',raw,AUX_ROM-BASE+0x190)[0]
 end=origin+struct.unpack_from('<i',raw,AUX_ROM-BASE+0x194)[0]
 scatter=[]
 if AUX_RAM<=start<=end<=AUX_RAM+AUX_BYTES and (end-start)%16==0:
  for address in range(start,end,16):
   w=struct.unpack_from('<4I',raw,AUX_ROM-BASE+address-AUX_RAM)
   scatter.append(dict(table=hex(address),source=hex(w[0]),destination=hex(w[1]),bytes=w[2],handler=hex(w[3])))
 protocol_markers={}
 for token in (b'HTTP/1.0',b'HTTP/1.1',b'PASV',b'STOR ',b'USER '):
  protocol_markers[token.decode()]=[hex(BASE+m.start()) for m in re.finditer(re.escape(token),raw)]
 cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
 expected_calls={0xa109ac34:0xa1092fe6,0xa109ac54:0xa1093c4c,0xa109ac76:0xa10930de,0xa109ace8:0xa10936f0}
 calls=[]
 for site,target in expected_calls.items():
  off=AUX_ROM-BASE+site-AUX_RAM;instruction=next(cs.disasm(raw[off:off+4],site))
  assert instruction.mnemonic=='bl' and int(instruction.op_str.lstrip('#'),0)==target
  calls.append(dict(site=hex(site),target=hex(target),thumb_pointer=hex(target|1)))
 assert len(scatter)==2 and all(x['handler']=='0xa1000198' for x in scatter)
 assert len(xrefs)==10
 summary=dict(protocol_marker_occurrences=protocol_markers,verified_native_calls=calls,
  checks=dict(stock_hash=True,aux_vectors=True,copy_bounds=True,scatter_entries=2,native_calls=4,anchor_references=10),image_sha256=SHA,auxiliary=dict(rom=hex(AUX_ROM),runtime=hex(AUX_RAM),bytes=AUX_BYTES,
  reset=hex(AUX_RAM+0x60),loader=hex(0x102e90b0),scatter_start=hex(start),scatter_end=hex(end),scatter=scatter),
  anchors=anchors,xref_candidates=len(xrefs),strings=len(strings),
  limits=['Static candidates; no callable socket ABI certified','No camera or network execution','No Z7 II addresses substituted'])
 (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps({k:summary[k] for k in ('strings','xref_candidates')}))
if __name__=='__main__':main()
