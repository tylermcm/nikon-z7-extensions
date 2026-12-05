"""Synthetic tests of the 16-shot automatic placement (MIT).

Renders printed-page windows (tools/z7_print_synth.py) for sixteen frames at
known positions: the series' commanded ones plus up to 0.15 px landing error
and a 0.3 px drift. Runs the module's own measurement and decision
(pixel_merge_lk.h) through tools/z7_pixel_merge16_lk_host.c. Cases: print in
all twelve windows; brightness steps; half the windows blank; blank paper;
one frame of a different page; too few matching frames; 14-bit packing round
trip. --agree sets the window agreement (1/4096 px, default 256 = 1/16 px;
512 for the --merge16-lk2 build). Writes result.json to a new .private folder.
"""
import argparse, json, subprocess
from pathlib import Path
import numpy as np
import z7_print_synth as ps
from prepare_flash_review import require_private_output

TILES, TOP, LEFT, STEP, W = 12, 2696, 16 + 64, 728, 120
BLACK = (1008, 1008, 1008)
TOL = 64                                  # 1/64 px, Q12


def rows_file(path, scenes, truth, seed, level=None, swap=None):
    """Sixteen frames: black, then the window rows with the scenes at truth d."""
    rng = np.random.default_rng(seed)
    with open(path, 'wb') as o:
        for k in range(16):
            rows = np.full((W, ps.RAW_W), 1500, np.uint16)
            for t in range(TILES):
                sc = (swap or {}).get((k, t), scenes[t])
                rows[:, LEFT + t * STEP:LEFT + t * STEP + W] = sc.raw(truth[k], rng, level=(level or {}).get(k, 2600.0))
            o.write(np.array(BLACK, '<u4').tobytes()); o.write(rows.astype('<u2').tobytes())


def run(exe, path):
    return json.loads(subprocess.run([str(exe), str(path)], capture_output=True, text=True, check=True).stdout)


def q12(v): return int(round(v * 4096))
def r16(q): return (q + 128) >> 8 if q >= 0 else -((-q + 128) >> 8)
def tdiv2(v): return v // 2 if v >= 0 else -((-v) // 2)   # C division


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--agree', type=int, default=256)
    a = p.parse_args(); out = require_private_output(a.output); out.mkdir(parents=True, exist_ok=False)
    root = Path(__file__).resolve().parents[1]; exe = out / 'lk_host.exe'
    subprocess.run(['gcc', '-O2', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-DZ7_PIXEL_MERGE16=1', '-DZ7_ZLK_AGREE=%d' % a.agree, '-I', str(root / 'z7-native-modules/plugins'),
                    str(root / 'tools/z7_pixel_merge16_lk_host.c'), '-o', str(exe)], check=True)
    checks, info = [], {}
    def check(n, ok):
        assert ok, n; checks.append(n); print('PASS', n, flush=True)
    rows = out / 'rows.bin'
    pages = [ps.Scene(100 + t) for t in range(TILES)]; blank = ps.Scene(None)
    truth = ps.truths(7); tb = ps.table()

    b = np.random.default_rng(3).integers(0, 16384, (5, ps.RAW_W), dtype=np.uint16)
    check('pack-unpack-round-trip', np.array_equal(ps.unpack(ps.pack(b)), b))

    # Print in all windows.
    rows_file(rows, pages, truth, 11); r = run(exe, rows); fr = r['frames']
    err = [max(abs(fr[k]['dx'] - q12(truth[k][0])), abs(fr[k]['dy'] - q12(truth[k][1]))) for k in range(1, 16)]
    info['print'] = dict(err_q12=err, counted=r['counted'], spread=[f['spread'] for f in fr[1:]])
    print('print error (1/4096 px)', err, flush=True)
    check('print-reference-windows-all-textured', fr[0]['valid'] == TILES)
    check('print-all-15-frames-counted-and-used', r['counted'] == 15 and r['used'] == 1 and all(f['valid'] == TILES for f in fr[1:]))
    check('print-every-frame-within-1/64-px-of-truth', max(err) <= TOL)
    check('print-median-error-within-1/256-px', sorted(err)[7] <= 16)
    check('print-positions-are-measured-d-rounded-to-1/16', r['pos'] == [[0, 0]] + [[r16(-f['dx']), r16(-f['dy'])] for f in fr[1:]])
    check('print-positions-within-1/16-px-of-truth', all(abs(r['pos'][k][i] + 16 * truth[k][i]) <= 0.5 + 1 / 16 for k in range(16) for i in (0, 1)))
    check('print-init-is-commanded-plus-last-drift', all(fr[k]['init'] == [-256 * tb[k][0] + fr[k - 1]['dx'] + 256 * tb[k - 1][0] if k > 1 else -256 * tb[k][0],
                                                                         -256 * tb[k][1] + fr[k - 1]['dy'] + 256 * tb[k - 1][1] if k > 1 else -256 * tb[k][1]]
                                                         for k in range(1, 16)))

    # Exposure steps of up to 10 % (flicker): normalised away.
    level = {k: 2600.0 * (1 + 0.1 * ((k % 3) - 1)) for k in range(16)}
    rows_file(rows, pages, truth, 12, level=level); r = run(exe, rows); fr = r['frames']
    err = [max(abs(fr[k]['dx'] - q12(truth[k][0])), abs(fr[k]['dy'] - q12(truth[k][1]))) for k in range(1, 16)]
    info['exposure'] = dict(err_q12=err)
    check('exposure-steps-all-counted-within-1/64-px', r['used'] == 1 and r['counted'] == 15 and max(err) <= TOL)

    # Half the windows blank paper: those are FLAT, the rest still place every frame.
    rows_file(rows, [pages[t] if t % 2 else blank for t in range(TILES)], truth, 13); r = run(exe, rows); fr = r['frames']
    err = [max(abs(fr[k]['dx'] - q12(truth[k][0])), abs(fr[k]['dy'] - q12(truth[k][1]))) for k in range(1, 16)]
    info['half_blank'] = dict(err_q12=err, ref_status=fr[0]['ts'])
    check('half-blank-windows-flat', fr[0]['ts'] == [0 if t % 2 else 1 for t in range(TILES)] and all(f['valid'] == 6 for f in fr))
    check('half-blank-all-counted-within-1/64-px', r['used'] == 1 and r['counted'] == 15 and max(err) <= TOL)

    # Blank paper: nothing to measure, the merge keeps its earlier plan.
    rows_file(rows, [blank] * TILES, truth, 14); r = run(exe, rows); fr = r['frames']
    check('blank-paper-all-windows-flat-nothing-counted-not-used',
          all(s == 1 for f in fr for s in f['ts']) and r['counted'] == 0 and r['used'] == 0 and r['pos'] == [[0, 0]] * 16)

    # Frame 9 shows a different page: it does not count; it gets commanded + common.
    other = [ps.Scene(500 + t) for t in range(TILES)]
    rows_file(rows, pages, truth, 15, swap={(9, t): other[t] for t in range(TILES)}); r = run(exe, rows); fr = r['frames']
    c = r['common']; good = [k for k in range(1, 16) if k != 9]
    dev = [sorted(-fr[k][('dx', 'dy')[i]] - 256 * tb[k][i] for k in good) for i in (0, 1)]
    info['swap'] = dict(frame9=fr[9], common=c)
    check('different-page-frame-not-counted', fr[9]['ok'] == 0 and r['counted'] == 14 and r['used'] == 1)
    check('common-is-median-of-counted-deviations', c == [tdiv2(dev[i][6] + dev[i][7]) for i in (0, 1)])
    check('different-page-frame-gets-commanded-plus-common', r['pos'][9] == [r16(256 * tb[9][0] + c[0]), r16(256 * tb[9][1] + c[1])])
    check('different-page-other-frames-within-1/64-px',
          max(max(abs(fr[k]['dx'] - q12(truth[k][0])), abs(fr[k]['dy'] - q12(truth[k][1]))) for k in good) <= TOL)

    # Eight frames of a different page: only seven count, the merge keeps its earlier plan.
    rows_file(rows, pages, truth, 16, swap={(k, t): other[t] for k in range(8, 16) for t in range(TILES)}); r = run(exe, rows)
    check('seven-counted-frames-not-used', r['counted'] == 7 and r['used'] == 0 and r['pos'] == [[0, 0]] * 16)

    rows.unlink(); exe.unlink()
    (out / 'result.json').write_text(json.dumps(dict(agree=a.agree, checks=checks, info=info), indent=1))
    print('ALL PASS', len(checks), flush=True)


if __name__ == '__main__':
    main()
