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
    from audit_z7_module_host import HostFixture
    from build_z7_module_host import STATE,CURSOR
    from unicorn import UC_HOOK_MEM_WRITE
    fixture=HostFixture(eg[:-2],report,b'',case='missing');writes=[]
    fixture.u.hook_add(UC_HOOK_MEM_WRITE,lambda u,k,a,n,v,c:writes.append(a+n),begin=STATE,end=STATE+4095)
    fixture.call(0x101e3d94)
    reserved=int.from_bytes(fixture.u.mem_read(CURSOR,4),'little')-STATE
    measured_state=max(writes)-STATE
    good=bool(ranges) and not found and not even and all(windows.values()) and measured_state==report['state_bytes']==256 and reserved==report.get('workspace_reserved_bytes',report['state_bytes'])==256
    return dict(passed=good,eg_sha256=report['sha256'],main_sha256=report['main_payload_sha256'],
        scanned_address=hex(address),scanned_bytes=length,alignment=2,
        compiled_functions=len(ranges),non_thumb_functions=even,
        forbidden_instructions=found,stock_windows=windows,state_bytes=measured_state,reserved_bytes=reserved,
        reservation_measurement='Executed patched cold initializer; cursor delta and maximum host-state write extent',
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
    print(('PASS' if r['passed'] else 'FAIL')+': host/loader appended region '+str(r['scanned_bytes'])+' bytes; '+str(len(r['forbidden_instructions']))+' exclusive/SWP instructions; '+str(r['compiled_functions'])+' Thumb functions')
    print('Stock warning gate / permission stores / completion: '+('PASS' if all(r['stock_windows'].values()) else 'FAIL'))
    print('Startup reservation: '+str(r['reserved_bytes'])+' B; host state: '+str(r['state_bytes'])+' B')
    report=json.loads((a.build/'module-host.emulator.json').read_text())
    from z30_extensions.assembly import decoded_target
    eg=(a.build/'module-host.emulator.eg.bin').read_bytes()
    r['decoded_transfer_targets']=[]
    print('Patched transfer targets (decoded from final EG):')
    for item in report['patched_transfer_targets']:
        address=item['address'];mnemonic,target,_,_=decoded_target(eg[address-0x10020000:],address)
        assert target==item['intended_target']
        r['decoded_transfer_targets'].append(dict(address=hex(address),mnemonic=mnemonic,target=hex(target),patched=True))
        print(hex(address)+' '+mnemonic+' -> '+hex(target)+' PASS')
    if report.get('serial_zebra_hooks'):
        for address in (0x1023a0c4,0x1023a120):
            mnemonic,target,_,_=decoded_target(eg[address-0x10020000:],address)
            assert target==0x1034866e
            r['decoded_transfer_targets'].append(dict(address=hex(address),mnemonic=mnemonic,target=hex(target),patched=False))
            print(hex(address)+' '+mnemonic+' -> '+hex(target)+' PASS (unchanged native call)')
    if a.module:print('Module zebra code: '+str(r['module_zebra_functions'])+' functions; '+str(len(r['module_zebra_forbidden']))+' exclusive/SWP instructions')
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2)+'\n',encoding='utf-8',newline='\n')
    raise SystemExit(0 if r['passed'] else 1)


if __name__=='__main__':main()
