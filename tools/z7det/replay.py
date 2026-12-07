"""Camera replay test on whole 384x256 face frames, with upstream's live logic
(bird_direct_live.h): search cycles the 9 tile origins, the first pick with
score >= gate locks; a locked pick re-centers the next tile on itself.

Per frame (static scene) we report:
  lock      some scan position gives a pick >= gate
  lock_ok   the first such pick is on a labeled head (within max(4, side/2))
  track_ok  after locking on a head, the re-centered tile picks the same head again
  false     subject-free frame locks on anything
usage: replay.py FRAMES_DIR WEIGHTS.h [WEIGHTS2.h ...] [--gates g1,g2] [--fps 0.05,0.1]
"""
import argparse, json, os, sys
import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zdet
from train import picks, DEV
from calibration import gate_for_scores

POS = [(96, 64), (0, 0), (192, 128), (0, 128), (192, 0), (96, 0), (0, 64), (192, 64), (96, 128)]


def tiles_at(F, orgs):
    return torch.stack([F[i, y:y + 128, x:x + 192] for i, (x, y) in enumerate(orgs)])


def _groups(lx, ly):
    keys = sorted(set(zip(lx.tolist(), ly.tolist())))
    return [(x0, y0, (lx == x0) & (ly == y0)) for x0, y0 in keys]


def _order(lx, ly):
    idx = torch.cat([m.nonzero()[:, 0] for _, _, m in _groups(lx, ly)])
    inv = torch.empty_like(idx)
    inv[idx] = torch.arange(len(idx))
    return inv


def run(layers, F, H, I, gates, records=None):
    N = len(F)
    if N == 0:
        raise ValueError('replay requires at least one frame')
    # scan picks at all 9 origins: [N,9,4] in frame coords
    P = []
    for (x, y) in POS:
        p = picks(layers, F[:, y:y + 128, x:x + 192].contiguous(), lim=(384 - x, 256 - y))
        p[:, 0] += x
        p[:, 1] += y
        P.append(p)
    P = torch.stack(P, 1).double()
    hv = torch.isfinite(H[..., 0])
    has = hv.any(1)
    hc = torch.nan_to_num(H.double(), nan=1e9)
    igc = torch.nan_to_num(I.double(), nan=-1e9)
    negf = ~has & ~torch.isfinite(I[..., 0]).any(1)

    def on_head(px, py):
        d = torch.hypot(px[:, None] - hc[..., 0], py[:, None] - hc[..., 1])
        return ((d <= torch.clamp(0.5 * hc[..., 2], min=4.0)) & hv).any(1)

    def in_ign(px, py):
        return ((px[:, None] >= igc[..., 0]) & (px[:, None] <= igc[..., 2]) & (py[:, None] >= igc[..., 1]) & (py[:, None] <= igc[..., 3])).any(1)

    out = []
    for g in gates:
        ok = P[..., 3] >= g                                    # [N,9]
        lock = ok.any(1)
        first = torch.where(ok, torch.arange(9).double()[None].expand(N, 9), torch.full((N, 9), 99.0)).argmin(1)
        fp_ = P[torch.arange(N), first]
        lock_ok = lock & on_head(fp_[:, 0], fp_[:, 1])
        lock_bad = lock & ~lock_ok & ~in_ign(fp_[:, 0], fp_[:, 1])
        # tracking: re-center on the locked pick
        lx = (fp_[:, 0].long() - 96).clamp(0, 384 - 192) & ~7
        ly = (fp_[:, 1].long() - 64).clamp(0, 256 - 128) & ~7
        T2 = tiles_at(F, list(zip(lx.tolist(), ly.tolist())))
        tp = torch.cat([picks(layers, T2[m], lim=(384 - x0, 256 - y0)) if m.any() else torch.zeros(0, 4, dtype=torch.long)
                        for x0, y0, m in _groups(lx, ly)])[_order(lx, ly)].double()
        tx, ty = tp[:, 0] + lx, tp[:, 1] + ly
        same = torch.hypot(tx - fp_[:, 0], ty - fp_[:, 1]) <= torch.clamp(0.5 * fp_[:, 2], min=4.0)
        track_ok = lock_ok & (tp[:, 3] >= g) & on_head(tx, ty) & same
        if records is not None:
            records.append(dict(gate=int(g), positive=has.tolist(), negative=negf.tolist(),
                                lock_ok=lock_ok.tolist(), lock_wrong=lock_bad.tolist(),
                                track_ok=track_ok.tolist(), lock=lock.tolist()))
        npos, nneg = int(has.sum()), int(negf.sum())
        out.append(dict(gate=int(g), n_pos=npos, n_neg=nneg,
                        lock=float((lock & has).sum() / npos), lock_ok=float((lock_ok & has).sum() / npos),
                        lock_wrong=float((lock_bad & has).sum() / npos), track_ok=float((track_ok & has).sum() / npos),
                        false_lock=float((lock & negf).sum() / max(1, nneg))))
        big = torch.where(hv, hc[..., 2], torch.zeros_like(hc[..., 2])).amax(1)
        for lo, hi in ((4, 12), (12, 24), (24, 48), (48, 104)):
            m = has & (big >= lo) & (big < hi)
            out[-1]['lock_ok_%d_%d' % (lo, hi)] = float((lock_ok & m).sum() / max(1, m.sum()))
    return out, P, negf


def main():
    if DEV.startswith('cuda'):
        torch.cuda.set_per_process_memory_fraction(float(os.environ.get('Z7DET_GPU_FRACTION', '0.11')))
    ap = argparse.ArgumentParser()
    ap.add_argument('frames')
    ap.add_argument('weights', nargs='+')
    ap.add_argument('--gates', default='')
    ap.add_argument('--fps', default='0.02,0.05,0.1,0.2')
    ap.add_argument('--json')
    a = ap.parse_args()
    F = torch.from_numpy(np.load(os.path.join(a.frames, 'tiles.npy')))
    H = torch.from_numpy(np.load(os.path.join(a.frames, 'heads.npy')))
    I = torch.from_numpy(np.load(os.path.join(a.frames, 'ign.npy')))
    allr = {}
    for w in a.weights:
        if w.endswith('.h'):
            layers, gate = zdet.parse_header(w)
        else:                                   # capacity study: RUN/best.pt:WIDTH, QAT twin
            from train import WideNet
            path, width = w.rsplit(':', 1)
            layers = WideNet(float(width)).to(DEV)
            layers.load_state_dict(torch.load(path, map_location=DEV))
            layers.eval()
            gate = 0
        gates = [gate] + [int(g) for g in a.gates.split(',') if g]
        res, P, negf = run(layers, F, H, I, gates)
        # gates that give a frame-level false-lock rate
        best = P[negf][..., 3].amax(1).numpy()
        fg = [gate_for_scores(best, f) for f in map(float, a.fps.split(','))]
        res2, _, _ = run(layers, F, H, I, fg)
        for r, f in zip(res2, a.fps.split(',')):
            r['target_false_lock'] = float(f)
        res[0]['header_gate'] = True
        allr[w] = res + res2
        print('==', w)
        for r in res + res2:
            print('  gate %6d  lock_ok %.3f  track_ok %.3f  lock_wrong %.3f  false_lock %.3f  by size 4-12 %.2f 12-24 %.2f 24-48 %.2f 48+ %.2f%s' % (
                r['gate'], r['lock_ok'], r['track_ok'], r['lock_wrong'], r['false_lock'], r['lock_ok_4_12'], r['lock_ok_12_24'],
                r['lock_ok_24_48'], r['lock_ok_48_104'], '  (header gate)' if r.get('header_gate') else ''))
    if a.json:
        json.dump(allr, open(a.json, 'w'), indent=1)


if __name__ == '__main__':
    main()
