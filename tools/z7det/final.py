"""Pick each subject's final model on selection frames, set its gate for a target
frame-level false-lock rate, export headers, and report on separate test frames.

final.py OUT kind:SEL_FRAMES:TEST_FRAMES:cand1.h,cand2.h,... [...] [--target 0.10]
"""
import argparse, json, os, sys
import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zdet
from replay import run
from train import DEV
from calibration import gate_for_scores
from provenance import check_disjoint

UPSTREAM = os.path.expanduser('~/z7det/upstream/bird_direct_weights.h')


def load(d):
    return [torch.from_numpy(np.load(os.path.join(d, n))) for n in ('tiles.npy', 'heads.npy', 'ign.npy')]


def gate_for(layers, F, H, I, rate):
    _, P, negf = run(layers, F, H, I, [0])
    return gate_for_scores(P[negf][..., 3].amax(1).numpy(), rate)


def main():
    if DEV.startswith('cuda'):
        torch.cuda.set_per_process_memory_fraction(float(os.environ.get('Z7DET_GPU_FRACTION', '0.11')))
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('specs', nargs='+')
    ap.add_argument('--target', type=float, default=0.10)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    report = {}
    for spec in a.specs:
        kind, sel, test, cands = spec.split(':')
        check_disjoint(sel, test)
        cands = cands.split(',')
        SF, SH, SI = load(sel)
        TF, TH, TI = load(test)
        sel_res = {}
        for c in cands + [UPSTREAM]:
            layers, _ = zdet.parse_header(c)
            g = gate_for(layers, SF, SH, SI, a.target)
            r, _, _ = run(layers, SF, SH, SI, [g])
            sel_res[c] = dict(r[0])
            print('%s select %-40s gate %6d lock_ok %.3f false_lock %.3f' % (kind, c, g, r[0]['lock_ok'], r[0]['false_lock']), flush=True)
        best = max(cands, key=lambda c: sel_res[c]['lock_ok'])
        # report on the test frames: the chosen model and upstream, each at its selection-set gate
        # for the target rate, plus the gates for 2/5/10/20% false lock measured on the test frames
        test_res = {}
        for c in (best, UPSTREAM):
            layers, hdr_gate = zdet.parse_header(c)
            gates = [sel_res[c]['gate']] + [gate_for(layers, TF, TH, TI, f) for f in (0.02, 0.05, 0.10, 0.20)]
            if c == UPSTREAM:
                gates.append(-513)
            r, _, _ = run(layers, TF, TH, TI, gates)
            labels = ['sel_gate', 'fl2', 'fl5', 'fl10', 'fl20'] + (['upstream_gate'] if c == UPSTREAM else [])
            test_res[c] = dict(zip(labels, r))
            for lab, x in zip(labels, r):
                print('%s test %-40s %-13s gate %6d lock_ok %.3f track_ok %.3f wrong %.3f false_lock %.3f | 4-12 %.2f 12-24 %.2f 24-48 %.2f 48+ %.2f' % (
                    kind, c, lab, x['gate'], x['lock_ok'], x['track_ok'], x['lock_wrong'], x['false_lock'],
                    x['lock_ok_4_12'], x['lock_ok_12_24'], x['lock_ok_24_48'], x['lock_ok_48_104']), flush=True)
        layers, _ = zdet.parse_header(best)
        g = sel_res[best]['gate']
        note = 'Z7 %s head detector in upstream bird_direct layout (JKWTCN z7ii-extensions 4219f34, MIT); from %s; gate = %.0f%% frame false-lock on replay selection frames' % (
            kind, best, 100 * a.target)
        zdet.write_header(os.path.join(a.out, '%s_dropin.h' % kind), layers, g, prefix='bird_direct', note=note)
        zdet.write_header(os.path.join(a.out, '%s_direct.h' % kind), layers, g, prefix='%s_direct' % kind, note=note)
        report[kind] = dict(chosen=best, gate=g, selection=sel_res, test=test_res)
        print('%s -> %s gate %d' % (kind, best, g), flush=True)
    json.dump(report, open(os.path.join(a.out, 'final.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
