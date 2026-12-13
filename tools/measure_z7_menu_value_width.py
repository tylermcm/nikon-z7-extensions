#!/usr/bin/env python3
"""Measure menu value strings in the camera's own font, against "Card" (MIT).

The value box of the module's settings pages clips anything wider than
"Card", the widest value that fits on the camera. This tool builds
measurement-only modules (never staged) whose Extras page shows "Card" and
up to four test strings, renders them in the assisted-QEMU emulator with
Nikon's font, and measures the ink of each string. A string passes only if
its ink stays inside the columns "Card" uses (on the 720x480 frame: x 615 to
689, 75 px); not a single pixel more.

usage: measure_z7_menu_value_width.py STRING [STRING ...] --output result.json
"""
import argparse, hashlib, json, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
HOST = '.private/builds/20261124-host-display-current-01'
SOURCE = ROOT / 'z7-native-modules/plugins/lcd_precap_checkpoint.c'
TEMPLATE = '.private/review/20261130-precap-02/candidate/module.json'
ROWS = [(62, 110), (114, 162), (166, 214), (218, 266), (270, 318)]


def ink(image, row):
    y0, y1 = row
    bg = image.getpixel((606, y0 + 4))
    xs = [x for x in range(600, 700) for y in range(y0 + 2, y1 - 2)
          if sum(abs(a - b) for a, b in zip(image.getpixel((x, y)), bg)) > 120]
    return (min(xs), max(xs)) if xs else None


def build_set(index, strings, work):
    from build_z7_module import build
    from build_z7_module_host import ZIG
    values = ['Card'] + strings
    d = work / ('set%d' % index); d.mkdir(parents=True)
    src = d / 'probe.c'
    src.write_text('/* measurement only, never staged */\n#define Z7_VALUE_WIDTH_PROBE 1\n'
                   'static const char *const z7_width_probe_values[5]={%s};\n#include "%s"\n'
                   % (','.join(json.dumps(v) for v in values + [''] * (5 - len(values))), SOURCE.as_posix()))
    details = {}
    packet, meta = build(src, zig=ZIG.resolve(), function_details=details)
    # The emulator probe reads the build record (kind, configuration): start from a frozen pre-capture candidate's.
    module = json.loads((ROOT / TEMPLATE).read_text())
    module.update(meta, module_sha256=hashlib.sha256(packet).hexdigest(), file_bytes=len(packet), function_details=details,
                  do_not_stage=True, measurement_only=values)
    (d / 'Z7APP.BIN').write_bytes(packet); (d / 'module.json').write_text(json.dumps(module))
    return d, values


def measure_set(d, values):
    from PIL import Image
    subprocess.run([sys.executable, 'tools/probe_z7_display_module.py', '--build', HOST, '--module', str(d), '--view', 'settings-root', '--menu-width-only',
                    '--output', str(d / 'ui')], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    image = Image.open(d / 'ui' / 'shutter-sound-page.png').convert('RGB')
    return [(v, ink(image, row)) for v, row in zip(values, ROWS)]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('strings', nargs='+')
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    assert all(len(s) <= 8 for s in a.strings)
    work = ROOT / '.private/tmp' / ('value-width-' + hashlib.sha256('|'.join(a.strings).encode()).hexdigest()[:8])
    assert not work.exists(), work
    sets = [a.strings[i:i + 4] for i in range(0, len(a.strings), 4)]
    built = [build_set(i, s, work) for i, s in enumerate(sets)]   # compile everything before any emulator run
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda x: measure_set(*x), built))
    card = {r[1] for res in results for r in res if r[0] == 'Card'}
    assert len(card) == 1 and None not in card, card   # every set must render "Card" the same
    left, right = card.pop()
    rows = []
    for res in results:
        for value, span in res:
            if value == 'Card':
                continue
            ok = span is not None and span[0] >= left and span[1] <= right
            rows.append(dict(value=value, x=list(span) if span else None, width=span[1] - span[0] + 1 if span else 0, fits=ok))
            print('%-8s %s %s' % (value, 'x %d-%d %d px' % (span[0], span[1], span[1] - span[0] + 1) if span else 'no ink', 'FITS' if ok else 'TOO WIDE'))
    report = dict(schema=1, reference=dict(value='Card', x=[left, right], width=right - left + 1), values=rows,
                  passed=all(r['fits'] for r in rows), work=str(work.relative_to(ROOT)))
    a.output.write_text(json.dumps(report, indent=1) + '\n')
    print('reference Card x %d-%d (%d px): %s' % (left, right, right - left + 1, 'ALL FIT' if report['passed'] else 'SOME TOO WIDE'))
    sys.exit(0 if report['passed'] else 1)


if __name__ == '__main__':
    main()
