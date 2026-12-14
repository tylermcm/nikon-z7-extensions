"""MIT. Fail closed on exclusive/SWP instructions anywhere in appended host code.

Scan every Thumb halfword, including literal/padding bytes conservatively. All
compiled function symbols must be Thumb. Native ROM/kernel bodies are outside
the appended host/loader; their original bytes are not exported by this tool.
"""
import argparse
import binascii
import hashlib
import json
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from audit_splash_image import STOCK_SHA


def forbidden(data, address=0, thumb=True):
    decoder=Cs(CS_ARCH_ARM,CS_MODE_THUMB if thumb else CS_MODE_ARM)
    found=[]
    for offset in range(0,len(data),2 if thumb else 4):
        instruction=next(decoder.disasm(data[offset:offset+4],address+offset,count=1),None)
        if instruction and (instruction.mnemonic.startswith(('ldrex','strex','swp')) or instruction.mnemonic=='clrex'):
            found.append(dict(address=hex(instruction.address),instruction=instruction.mnemonic))
    return found


def audit(eg,report,stock):
    assert hashlib.sha256(eg).hexdigest()==report['sha256']
    assert hashlib.sha256(stock).hexdigest()==STOCK_SHA
    assert binascii.crc_hqx(eg,0)==0
    address=int(report['append_address'],16)
    length=report['append_length']
    if isinstance(length,str):length=int(length,0)
    offset=address-0x10020000
    found=forbidden(eg[offset:offset+length],address)
    ranges=report.get('host_function_ranges',{})
    even=[n for n,v in ranges.items() if not v['address']&1]
    windows={}
    for name,start,size in [('warning_gate',0x1023b76e,0x88),('primary_permission',0x1023bab0,8),
                            ('cached_permission',0x1023d82a,10),('cached_null',0x1023d88a,10),
                            ('native_completion',0x102396c0,8)]:
        at=start-0x10020000;windows[name]=eg[at:at+size]==stock[at:at+size]
    good=bool(ranges) and not found and not even and all(windows.values()) and report['state_bytes']==256 and report.get('workspace_reserved_bytes',256)==256
    return dict(passed=good,eg_sha256=report['sha256'],main_sha256=report['main_payload_sha256'],
        scanned_address=hex(address),scanned_bytes=length,alignment=2,
        compiled_functions=len(ranges),non_thumb_functions=even,
        forbidden_instructions=found,stock_windows=windows,state_bytes=256,reserved_bytes=256,
        scope=__doc__,camera_access=False,card_access=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,required=True);p.add_argument('--stock-main',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--module',type=Path,help='Also scan the new module zebra functions, not unrelated combined features')
    a=p.parse_args()
    from build_z7_module_host import ROOT
    if a.output.exists() or not a.output.resolve().is_relative_to(ROOT/'.private'):p.error('New private output required')
    r=audit((a.build/'module-host.emulator.eg.bin').read_bytes(),json.loads((a.build/'module-host.emulator.json').read_text()),a.stock_main.read_bytes())
    if a.module:
        metadata=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes()
        assert hashlib.sha256(packet).hexdigest()==metadata['module_sha256']
        selected={n:v for n,v in metadata['function_details'].items() if n.startswith(('sz_','serial_worker','serial_gui_publish'))}
        hits=[]
        for name,info in selected.items():
            start=info['address']&~1
            hits.extend(dict(function=name,**hit) for hit in forbidden(packet[64+start:64+start+info['bytes']],start))
        r.update(module_sha256=metadata['module_sha256'],module_zebra_functions=len(selected),module_zebra_forbidden=hits)
        r['passed']=r['passed'] and bool(selected) and not hits
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(('PASS' if r['passed'] else 'FAIL')+': host/loader appended region '+str(r['scanned_bytes'])+' bytes; '+str(len(r['forbidden_instructions']))+' exclusive/SWP instructions; '+str(r['compiled_functions'])+' Thumb functions')
    print('Stock warning gate / permission stores / completion: '+('PASS' if all(r['stock_windows'].values()) else 'FAIL'))
    print('Startup reservation: 256 B (API44 unchanged)')
    if a.module:print('Module zebra code: '+str(r['module_zebra_functions'])+' functions; '+str(len(r['module_zebra_forbidden']))+' exclusive/SWP instructions')
    raise SystemExit(0 if r['passed'] else 1)


if __name__=='__main__':main()
