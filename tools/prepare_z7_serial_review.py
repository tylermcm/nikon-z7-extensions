"""MIT. Seal an existing private double build for independent review, never flash.

No card enumeration or device access. This is deliberately not an install approval.
"""
import argparse
import binascii
import hashlib
import json
from pathlib import Path

from build_z7_module_host import ROOT
from prepare_flash_review import inspect_container, storage_descriptor, probe_header, probe_filename

STATUS = 'REVIEW PENDING - DO NOT FLASH'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--audits', type=Path, required=True)
    args = parser.parse_args()
    private = (ROOT / '.private').resolve()
    bundle = args.bundle.resolve()
    assert bundle.is_relative_to(private / 'install-candidates')
    assert args.audits.resolve().is_relative_to(private)
    assert not (bundle / 'manifest.json').exists(), 'Use a new review bundle'
    h = read(bundle / 'host/module-host.emulator.json')
    m = read(bundle / 'module/module.json')
    for kind, names in [('host', ['module-host.emulator.eg.bin', 'module-host.emulator.main.bin', 'module-host.emulator.json']),
                        ('module', ['Z7APP.BIN', 'module.json'])]:
        for name in names:
            assert (bundle / kind / name).read_bytes() == (bundle / ('repeat-' + kind) / name).read_bytes(), (kind, name)
    eg = (bundle / 'host/module-host.emulator.eg.bin').read_bytes()
    module = (bundle / 'module/Z7APP.BIN').read_bytes()
    assert sha(eg) == h['sha256'] and sha(module) == m['module_sha256']
    assert h['api_bytes'] == 72 and h['state_bytes'] == h['workspace_reserved_bytes'] == 256
    assert h['exclusive_free'] and not h['installation_cleared']
    assert m['configuration']['photo_serial'] and m['configuration']['histogram_clear']
    old = read(private / 'builds/issue15-install-rollback-host/module-host.emulator.json')
    edits = {e['offset']: e for e in h['edits']}
    assert all(edits[e['offset']]['expected_hex'] == e['expected_hex'] for e in old['edits'])
    assert set(old['display_bridges']) <= set(h['display_bridges'])
    current = read(private / 'install-reference/current-combined/module.json')
    missing = [k for k, v in current['configuration'].items() if v is True and m['configuration'].get(k) is not True]
    assert not missing, missing
    gates = {}
    for name in ['static-complete.json', 'feature-final.json', 'loader-frozen.json', 'display-frozen.json',
                 'worker-frozen.json', 'unit-frozen.json', 'assembly-component-tests.json', 'compatibility-frozen.json', 'legacy-exclusives.json', 'full-qemu-complete/result.json',
                 'host-qemu-frozen/result.json', 'menu-qemu-frozen/qemu/result.json', 'mf-qemu-frozen/result.json']:
        result = read(args.audits / name)
        assert result['passed'], name
        digest = result.get('main_sha256', result.get('host_main_sha256'))
        if digest:
            assert digest == h['main_payload_sha256'], name
        if name in ('static-complete.json', 'feature-final.json', 'menu-qemu-frozen/qemu/result.json'):
            assert result['module_sha256'] == m['module_sha256']
        gates[name] = dict(sha256=sha((args.audits / name).read_bytes()), checks=len(result.get('checks', [])))
    source = (private / 'stock/Z_7_0380.bin').read_bytes()
    stock, _ = inspect_container(source)
    capacity = storage_descriptor(stock)
    assert len(eg) <= capacity and binascii.crc_hqx(eg, 0) == 0
    admission = []
    for version in (0, 1):
        result = probe_header(stock, eg, capacity, extended_version=version)
        assert result['result'] == 1
        admission.append(dict(extended_version=version, result=1))
    assert probe_filename(stock, 'EG161080.BIN')
    assert not probe_filename(stock, 'EG16100380.BIN')
    with (bundle / 'host/EG161080.BIN').open('xb') as out:
        out.write(eg)
    plan = (ROOT / 'notes/ISSUE15_EXCLUSIVE_FREE_REVIEW.md').read_bytes()
    assert plan.startswith(b'STATUS: REVIEW PENDING - DO NOT FLASH')
    (bundle / 'INSTALL.md').write_bytes(plan)
    for name in gates:
        out = bundle / 'evidence' / name
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open('xb') as stream:
            stream.write((args.audits / name).read_bytes())
    files = {str(p.relative_to(bundle)).replace('\\', '/'): dict(bytes=p.stat().st_size, sha256=sha(p.read_bytes()))
             for p in sorted(bundle.rglob('*')) if p.is_file()}
    manifest = dict(status=STATUS, installation_candidate=False, installation_cleared=False,
                    card_access=False, flashed=False, host_eg_sha256=sha(eg), module_sha256=sha(module),
                    main_sha256=h['main_payload_sha256'], reproduced_host=True, reproduced_module=True,
                    previous_api44_patch_sites=len(old['edits']), current_features_missing=missing,
                    software_native_header_admission=admission, gates=gates, files=files,
                    physical_update_acceptance_verified=False, recovery_verified=False)
    (bundle / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8', newline='\n')
    files['manifest.json'] = dict(sha256=sha((bundle / 'manifest.json').read_bytes()))
    (bundle / 'SHA256SUMS.txt').write_text(''.join(v['sha256'] + '  ' + n + '\n' for n, v in sorted(files.items())), encoding='utf-8', newline='\n')
    print(json.dumps(dict(status=STATUS, eg_sha256=sha(eg), module_sha256=sha(module), header_checks=admission)))


if __name__ == '__main__':
    main()
