#!/usr/bin/env python3
"""Scoped offline gates for a Z7 module candidate (MIT).

The standard since 2026-11-30: gate the code that changed, not the whole
module. The candidate's source is fingerprinted per function
(z7_function_fingerprint.py) and compared with the fingerprint saved by the
last gated build. Each changed, added or removed function is mapped to the
gates that exercise it (RULES below); a name no rule knows runs every gate.
Always run, because they are cheap: the repository unit tests and
byte-for-byte rebuilds of the frozen builds in tools/z7_frozen_builds.json,
which prove that edits to shared source did not change them.

usage: run_z7_scoped_gates.py --flag precap --baseline OLD_FP.json --output DIR
       [--module BUILT_DIR] [--dry-run]
       run_z7_scoped_gates.py --flag precap --baseline-ref REF --baseline-flag precap-copy --output DIR
The new fingerprint is written to DIR/fingerprint.json; keep it with the
candidate's review as the next baseline. DIR/report.json lists every gate
that ran or was skipped, and why.
"""
import argparse, json, re, subprocess, sys, time, hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from z7_function_fingerprint import fingerprint, compare

PY = str(ROOT / '.venv/Scripts/python.exe')
if not Path(PY).is_file():   # Linux/cloud: the interpreter running this script (the lab venv)
    PY = sys.executable
HOST = '.private/builds/20261124-host-display-current-01'
CLIP = '.private/builds/20261125-shutter-click-02/SHUTTER1.WAV'
NEFS = ['.private/photos/20261128-uncompressed-run/DSC_%d.NEF' % n for n in range(8678, 8682)]
MERGE = '.private/research/20261128-align2/aligned-a'
SOURCES = {'precap': 'lcd_precap_checkpoint.c', 'precap-af': 'lcd_precap_af_checkpoint.c', 'precap-af-wide': 'lcd_precap_af_wide_checkpoint.c',
           'precap-admission': 'lcd_precap_admission_checkpoint.c', 'precap-owned': 'lcd_precap_owned_checkpoint.c', 'precap-copy': 'lcd_precap_copy_checkpoint.c',
           'precap-log': 'lcd_precap_log_checkpoint.c', 'wide-af': 'lcd_wide_af_checkpoint.c', 'reacquire': 'lcd_reacquire_checkpoint.c', 'pixel-nikon-menu': 'lcd_pixel_nikon_checkpoint.c',
           'color-log': 'lcd_color_log_checkpoint.c', 'color-tint': 'lcd_color_tint_checkpoint.c',
           'color-style': 'lcd_color_style_checkpoint.c', 'color-probe': 'lcd_color_probe_checkpoint.c'}
# Function name -> gates. First match wins; no match means every gate.
RULES = [
    (r'^z7_(pcp|pre)_', ['capture:precap'], 'JPEG pre-capture and its writer log'),
    (r'^z7_prc_', ['capture:precap-copy'], 'pre-capture shadow copy'),
    (r'^z7_about_', ['capture:about'], 'firmware version page'),
    (r'^z7_waf_', ['capture:wide-af'], 'Wide-area L size'),
    (r'^z7_trk_', ['capture:reacquire'], 'Reacquire after occlusion'),
    (r'^z7_(clr|tint|style|probe|cpxs)', ['capture:color'], 'color tables'),
    (r'^(z7_(pn|pm|vm|vs|vr|vp|pmg)_|pmg_)', ['capture:full'], 'pixel shift, merge and their input/menus'),
    (r'^(sm_|z7_settings_view|\.Lswitch\.table\.(sm_|z7_lcd_release)|z7_lcd_release)', ['display', 'qemu'], 'settings menus'),
    (r'^(persistence_|z7_persistence|z7_storage|z7_settings_files)', ['display'], 'settings persistence and the worker hub'),
]
ALL = ['capture:full', 'display', 'qemu']


def gates_for(names):
    chosen, why = {}, {}
    for n in names:
        for pattern, gates, label in RULES:
            if re.match(pattern, n):
                break
        else:
            gates, label = ALL, 'unknown function: every gate'
        for g in gates:
            chosen.setdefault(g, []).append(n)
            why[g] = why.get(g) or label
    if 'capture:full' in chosen:   # the full capture audit runs every section the module has
        for g in [g for g in chosen if g.startswith('capture:') and g != 'capture:full']:
            chosen['capture:full'] += chosen.pop(g)
    return chosen, why


# Inputs that exist only on the owner's PC. Without them a gate is reported
# as unavailable (never as passed); sections that do not read them still run.
SECTION_SYMBOLS = {'capture:color': 'z7_clr_hook_a', 'capture:precap': 'z7_pre_hook_file',
                   'capture:precap-copy': 'z7_prc_card', 'capture:about': 'z7_about_hash'}


def private_inputs_missing(gate):
    if gate == 'capture:full':
        need = NEFS + [MERGE + '/merge.tif', MERGE + '/result.json']
    elif gate == 'display':
        need = ['.private/tmp/run-pixel-native-display-suite.py']
    else:
        return []
    return [n for n in need if not (ROOT / n).is_file()]


def clip_path(out):
    if (ROOT / CLIP).is_file():
        return CLIP
    # Scoped sections only load the clip; a synthetic one keeps them runnable.
    path = out / 'synthetic-shutter.wav'
    if not path.is_file():
        sys.path.insert(0, str(ROOT / 'tools'))
        import audit_z7_lcd_shutter_sound as shutter
        path.write_bytes(shutter.wav([((i * 37) % 20000) - 10000 for i in range(4800)]))
    return str(path)


def command(gate, module, out):
    if gate == 'capture:admission':
        return [PY, 'tools/audit_z7_capture_admission.py', '--main', HOST+'/module-host.emulator.main.bin',
                '--module', str(module), '--output', str(out/'capture-admission.json')]
    capture = [PY, 'tools/audit_z7_pixel_nikon.py', '--host', HOST, '--module', str(module), '--clip', clip_path(out),
               '--merge-nefs', *NEFS, '--merge-tif', MERGE + '/merge.tif', '--merge-result', MERGE + '/result.json']
    if gate == 'capture:full':
        return capture + ['--output', str(out / 'capture.json')]
    if gate.startswith('capture:'):
        section = gate.split(':', 1)[1]
        return capture + ['--only', section, '--output', str(out / ('capture-%s.json' % section))]
    if gate == 'display':
        return [PY, '.private/tmp/run-pixel-native-display-suite.py', '--host', HOST, '--module', str(module), '--output', str(out / 'display.json')]
    if gate == 'qemu':
        return [PY, 'tools/probe_z7_display_module.py', '--build', HOST, '--module', str(module), '--view', 'settings-root', '--output', str(out / 'qemu')]
    if gate == 'unit':
        return [PY, '-m', 'unittest', 'discover', '-s', 'tests']
    if gate.startswith('rebuild:'):
        flag = gate.split(':', 1)[1]
        return [PY, 'tools/build_z7_lcd_volatile.py', '--' + flag, '--output', str(out / ('rebuild-' + flag))]
    raise ValueError(gate)


def run(gate, module, out, frozen):
    t = time.time()
    log = out / (gate.replace(':', '-') + '.log')
    r = subprocess.run(command(gate, module, out), cwd=ROOT, stdout=log.open('w'), stderr=subprocess.STDOUT)
    ok, detail = r.returncode == 0, None
    if ok and gate.startswith('rebuild:'):
        flag = gate.split(':', 1)[1]
        got = hashlib.sha256((out / ('rebuild-' + flag) / 'Z7APP.BIN').read_bytes()).hexdigest()
        ok, detail = got == frozen[flag], got[:8]
    elif ok and gate == 'qemu':
        res = json.loads((out / 'qemu' / 'result.json').read_text())
        ok = all(c['passed'] for c in res['checks']); detail = len(res['checks'])
    elif ok and gate != 'unit':
        name = {'capture:full': 'capture.json', 'display': 'display.json'}.get(gate, 'capture-%s.json' % gate.split(':', 1)[-1])
        res = json.loads((out / name).read_text())
        ok = res.get('passed', False); detail = res.get('count', res.get('checks'))
    elif gate == 'unit':
        tail = log.read_text(errors='replace').splitlines()
        detail = next((l for l in tail if l.startswith('Ran ')), None)
    return dict(gate=gate, passed=bool(ok), detail=detail, seconds=round(time.time() - t), log=log.name)


def main():
    global HOST
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--flag', required=True, choices=sorted(SOURCES))
    p.add_argument('--baseline', type=Path, help='fingerprint.json of the last gated build')
    p.add_argument('--baseline-ref', help='or: git commit whose source was gated')
    p.add_argument('--baseline-flag', help='build flag of that gated build (default: --flag)')
    p.add_argument('--module', type=Path, help='already built candidate directory (default: build it)')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--dry-run', action='store_true', help='show the plan only')
    p.add_argument('--host', help='module host build directory (default: %s)' % HOST)
    a = p.parse_args()
    if a.host:
        HOST = a.host
    out = a.output.resolve(); out.mkdir(parents=True, exist_ok=False)
    source = ROOT / 'z7-native-modules/plugins' / SOURCES[a.flag]
    new = fingerprint(source)
    (out / 'fingerprint.json').write_text(json.dumps(new, indent=1, sort_keys=True) + '\n')
    if a.baseline:
        old = json.loads(a.baseline.read_text())
    else:
        assert a.baseline_ref, 'give --baseline or --baseline-ref'
        old = fingerprint(ROOT / 'z7-native-modules/plugins' / SOURCES[a.baseline_flag or a.flag], a.baseline_ref)
    diff = compare(old, new)
    touched = diff['changed'] + diff['added'] + diff['removed']
    chosen, why = gates_for(diff['changed'] + diff['added'])   # removed code has nothing left to test
    if a.flag == 'precap-owned':
        chosen['capture:admission']=['native body/AF identity and shutter lifecycle']
        why['capture:admission']='Execute original ROM getters, SDK and matching input releases'
    frozen = json.loads((ROOT / 'tools/z7_frozen_builds.json').read_text())['builds']
    plan = list(chosen) + ['unit'] + ['rebuild:' + f for f in frozen if f != a.flag]
    skipped = [g for g in ALL + ['capture:precap', 'capture:precap-copy', 'capture:color', 'capture:about', 'capture:wide-af', 'capture:reacquire'] if g not in chosen and not ('capture:full' in chosen and g.startswith('capture:'))]
    print('changed %d, added %d, removed %d, unchanged %d' % (len(diff['changed']), len(diff['added']), len(diff['removed']), diff['unchanged']))
    for g in plan:
        print('RUN  %-20s %s' % (g, why.get(g, 'always (cheap)')))
    for g in skipped:
        print('SKIP %-20s no changed function maps to it' % g)
    report = dict(schema=1, flag=a.flag, baseline=dict(path=str(a.baseline) if a.baseline else None, ref=a.baseline_ref, flag=a.baseline_flag or a.flag),
                  diff=diff, gates={g: dict(reason=why.get(g, 'always'), functions=chosen.get(g, [])) for g in plan}, skipped=skipped)
    if a.dry_run:
        (out / 'report.json').write_text(json.dumps(report, indent=1) + '\n'); return
    module = a.module
    if module is None:
        module = out / 'candidate'
        subprocess.run([PY, 'tools/build_z7_lcd_volatile.py', '--' + a.flag, '--output', str(module)], cwd=ROOT, check=True,
                       stdout=subprocess.DEVNULL)
    meta = json.loads((module / 'module.json').read_text())
    report['module_sha256'] = meta['module_sha256']
    unavailable = {}
    for g in list(plan):
        missing = private_inputs_missing(g)
        if not missing:
            continue
        unavailable[g] = missing; plan.remove(g)
        if g == 'capture:full':   # still run every section that needs no private input
            for section, symbol in SECTION_SYMBOLS.items():
                if symbol in meta['symbols'] and section not in plan:
                    plan.insert(0, section)
    for g, missing in unavailable.items():
        print('UNAVAILABLE %-13s needs %s' % (g, ', '.join(missing[:2]) + (' ...' if len(missing) > 2 else '')))
    # The emulator gate runs on its own afterwards: its watchdog is wall-clock.
    pooled = [g for g in plan if g != 'qemu']
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda g: run(g, module.resolve(), out, frozen), pooled))
    if 'qemu' in plan:
        results.append(run('qemu', module.resolve(), out, frozen))
    report['results'] = results; report['passed'] = all(r['passed'] for r in results)
    report['unavailable'] = unavailable
    report['complete'] = not unavailable
    (out / 'report.json').write_text(json.dumps(report, indent=1) + '\n')
    for r in results:
        print('%s %-20s %s (%d s)' % ('PASS' if r['passed'] else 'FAIL', r['gate'], r['detail'], r['seconds']))
    if not report['passed']:
        print('FAILED')
    elif unavailable:
        print('ALL RUN GATES PASSED; NOT COMPLETE: %s unavailable here' % ', '.join(unavailable))
    else:
        print('ALL PASSED')
    sys.exit(0 if report['passed'] else 1)


if __name__ == '__main__':
    main()
