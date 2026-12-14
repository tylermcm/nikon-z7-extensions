"""Prepare a private original-Z7 installation candidate; no card access (MIT).

This packages reviewed inputs even when an explicit installation safety gate
blocks approval. The manifest must retain that blocker. It never stages files,
invokes the updater, changes firmware versions or claims emergency recovery.
"""
import argparse
import binascii
import hashlib
import json
from pathlib import Path

from build_z7_module_host import ROOT, build_image
from prepare_flash_review import inspect_container, storage_descriptor, probe_header, probe_filename

FLAGS=dict(display_hooks=True,highlight_hooks=True,parameter_hooks=True,
           frame_permission_hooks=True,cached_frame_permission_hooks=True,
           owned_frame_coordination_hooks=True,native_warning_transaction_hooks=True)


def sha(data): return hashlib.sha256(data).hexdigest()
def record(path): return json.loads(path.read_text(encoding='utf-8-sig'))


def main():
    raise SystemExit("NO-GO: retired atomic package. Use prepare_z7_serial_review.py; review pending, do not flash.")
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('host','host_repeat','module','module_repeat','previous_host','current_module','audits','output'):
        p.add_argument('--'+n.replace('_','-'),type=Path,required=True)
    a=p.parse_args();private=(ROOT/'.private').resolve()
    for n,v in vars(a).items():
        if not v.resolve().is_relative_to(private):p.error(n+' must be inside this worktree .private')
    if a.output.exists():p.error('Choose a new private output directory')
    source=(private/'stock/Z_7_0380.bin').read_bytes()
    stock,container=inspect_container(source)
    h=record(a.host/'module-host.emulator.json')
    candidate=(a.host/'module-host.emulator.eg.bin').read_bytes()
    assert candidate==(a.host_repeat/'module-host.emulator.eg.bin').read_bytes()
    assert h==record(a.host_repeat/'module-host.emulator.json')
    rebuilt,independent=build_image(source,**FLAGS)
    assert candidate==rebuilt and h==independent
    assert h['api_bytes']==72 and h['state_bytes']==336
    previous=(a.previous_host/'module-host.emulator.eg.bin').read_bytes()
    old=record(a.previous_host/'module-host.emulator.json')
    assert sha(previous)=='f479950ea8188f1de337719bda34dc3765f397c97d79759349ec21566d58f140'
    old_rebuilt,old_report=build_image(source,display_hooks=True)
    assert previous==old_rebuilt and old_report['main_payload_sha256']==old['main_payload_sha256']
    # Baseline API44 reports predate the explicit api_bytes field. The exact
    # preserved EG hash above, prefix audits and identical rebuild bind it.
    assert old_report.get('api_bytes',44)==44 and old_report['display_bridges']==old['display_bridges']
    # All installed host patch sites and displaced-stock guards must survive.
    edits={e['offset']:e for e in h['edits']}
    legacy_sites=[]
    for e in old['edits']:
        assert e['offset'] in edits and edits[e['offset']]['expected_hex']==e['expected_hex']
        legacy_sites.append(dict(offset=e['offset'],name=e['name']))
    assert set(old['display_bridges'])<=set(h['display_bridges'])
    packet=(a.module/'Z7APP.BIN').read_bytes();m=record(a.module/'module.json')
    assert packet==(a.module_repeat/'Z7APP.BIN').read_bytes() and sha(packet)==m['module_sha256']
    assert m['api_minimum_bytes']==72
    current=(a.current_module/'Z7APP.BIN').read_bytes();cm=record(a.current_module/'module.json')
    assert sha(current)==cm['module_sha256']=='8676d00b9b48ded5509702edfc624d4d7c542b07603cc112dd8b8eaff350e357'
    missing=[k for k,v in cm['configuration'].items() if v is True and m['configuration'].get(k) is not True]
    assert not missing,missing
    for flag in ('photo_zebras','histogram_clear','splash','screenshot','comp_ref','subject_track','af_area_roles'):
        assert m['configuration'].get(flag) is True,flag
    capacity=storage_descriptor(stock);admission=[]
    for label,data in (('candidate',candidate),('previous-host',previous),('stock-eg',stock)):
        assert len(data)<=capacity and binascii.crc_hqx(data,0)==0
        for extended in (0,1):
            result=probe_header(stock,data,capacity,extended_version=extended)
            assert result['result']==1
            admission.append(dict(artifact=label,extended_version=extended,result=result['result']))
    for name,want in (('EG161080.BIN',True),('eg161080.bin',True),('EG16100380.BIN',False),('EG161080.BIN.extra',False)):
        assert probe_filename(stock,name)==want
    gates={}
    for name in ('loader.json','display.json','worker.json','native-warning/result.json',
                 'native-transaction.json','photo.json'):
        r=record(a.audits/name);assert r['passed']
        digest=r.get('main_sha256',r.get('host_sha256'))
        if digest:assert digest==h['main_payload_sha256']
        gates[name]=dict(checks=len(r['checks']),sha256=sha((a.audits/name).read_bytes()))
    risk=record(a.audits/'atomics.json')
    assert risk['host_main_sha256']==h['main_payload_sha256']
    assert risk['passed'] and not risk['installation_blocker'] and risk['module_sha256']==m['module_sha256']
    menu=record(a.audits/'menu-qemu/qemu/result.json')
    compatibility=record(a.audits/'compatibility.json')
    assert menu['passed'] and menu['module_sha256']==m['module_sha256']
    assert menu['main_sha256']==h['main_payload_sha256'] and compatibility['passed']
    assert any(c['module_sha256']==cm['module_sha256'] and c['host_main_sha256']==h['main_payload_sha256'] and c['status']==8 for c in compatibility['cases'])
    assert record(a.audits/'unit-tests.json')['passed']
    boot=record(a.audits/'host-only-qemu/result.json')
    assert boot['passed']
    files={
        '01-host-only/EG161080.BIN':candidate,
        '02-runtime/Z7APP.BIN':packet,
        'rollback-host/EG161080.BIN':previous,
        'rollback-module/Z7APP.BIN':current,
        'stock-eg/EG161080.BIN':stock,
        'stock-official/Z_7_0380.bin':source,
        'metadata/host.json':(a.host/'module-host.emulator.json').read_bytes(),
        'metadata/module.json':(a.module/'module.json').read_bytes(),
        'metadata/current-module.json':(a.current_module/'module.json').read_bytes(),
        'metadata/atomic-risk.json':(a.audits/'atomics.json').read_bytes(),
    }
    for n in ('loader.json','display.json','worker.json','native-warning/result.json',
              'native-transaction.json','photo.json','atomics.json',
              'menu-qemu/qemu/result.json','host-only-qemu/result.json',
              'compatibility.json','unit-tests.json','old-host-regression.json'):
        files['evidence/'+n]=(a.audits/n).read_bytes()
    plan=ROOT/'notes/ISSUE15_HOST_INSTALL_RECOVERY.md'
    if plan.exists():files['INSTALL_RECOVERY.md']=plan.read_bytes()
    manifest=dict(schema=1,model='Original Nikon Z7',firmware='C 3.80',independent_modified_release=True,
        purpose='Offline installation candidate; no staging or installation performed',
        installation_candidate=True,retry_blocker_resolved=True,installation_cleared=False,
        atomic_fault_gate=risk,installation_blocker=False,
        install_verdict='Conditional controlled-test candidate. Physical exclusive-load/cache behavior, update acceptance and recovery unverified. No installation authorization.',
        card_access=False,flashed=False,
        candidate_host_eg_sha256=sha(candidate),candidate_main_sha256=h['main_payload_sha256'],
        module_sha256=sha(packet),previous_host_eg_sha256=sha(previous),current_combined_module_sha256=sha(current),
        api=dict(previous=44,candidate=72,prefix_preserved=True,state_bytes=336,reserved_bytes=384),
        reproduced_host=True,reproduced_module=True,independent_third_host_rebuild=True,
        legacy_patch_sites=legacy_sites,display_bridge_keys_preserved=sorted(old['display_bridges']),
        feature_flags={k:v for k,v in m['configuration'].items() if isinstance(v,bool)},
        current_features_missing=missing,software_gates=gates,native_admission=admission,
        qemu=dict(new_module_loads=True,current_module_software_initialization_passed=True,
                  scope='Assisted kernel/loader/GUI; modeled files; no physical update or zebra raster proof'),
        recovery_verified=False,update_acceptance_verified=False,
        files={n:dict(bytes=len(b),sha256=sha(b)) for n,b in files.items()})
    a.output.mkdir(parents=True)
    for name,data in files.items():
        dest=a.output/name;dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open('xb') as f:f.write(data)
        assert dest.read_bytes()==data
    (a.output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8',newline='\n')
    (a.output/'SHA256SUMS.txt').write_text(''.join(sha(b)+'  '+n+'\n' for n,b in sorted(files.items())),encoding='utf-8',newline='\n')
    print(json.dumps(dict(output=str(a.output),host=sha(candidate),module=sha(packet),
                         installation_candidate=True,retry_blocker_resolved=True,installation_cleared=False)))


if __name__=='__main__':main()
