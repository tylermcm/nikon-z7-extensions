"""Contact sheet of generated tiles: green = head label (side), red = ignore,
yellow = detector pick (if --weights given; score shown)."""
import argparse, os, sys
import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('data')
    ap.add_argument('png')
    ap.add_argument('--n', type=int, default=48)
    ap.add_argument('--cols', type=int, default=6)
    ap.add_argument('--start', type=int, default=0)
    ap.add_argument('--count', type=int, default=0, help='sample from [start, start+count)')
    ap.add_argument('--weights')
    ap.add_argument('--seed', type=int, default=0)
    a = ap.parse_args()
    T = np.load(os.path.join(a.data, 'tiles.npy'), mmap_mode='r')
    Hd = np.load(os.path.join(a.data, 'heads.npy'), mmap_mode='r')
    Ig = np.load(os.path.join(a.data, 'ign.npy'), mmap_mode='r')
    cnt = a.count or (len(T) - a.start)
    idx = np.sort(np.random.default_rng(a.seed).choice(cnt, min(a.n, cnt), replace=False) + a.start)
    picks = None
    if a.weights:
        import torch, zdet
        layers, gate = zdet.parse_header(a.weights)
        net = zdet.ExactNet(layers, 'cuda')
        x = zdet.prep_torch(torch.tensor(np.asarray(T[idx])).cuda())
        out = net(x).permute(0, 2, 3, 1).cpu().numpy().astype(np.int64)
        picks = [zdet.select(o, (0, 0, 192, 128)) for o in out] , gate
    sc = 2
    rows = (len(idx) + a.cols - 1) // a.cols
    sheet = np.zeros((rows * (128 * sc + 4), a.cols * (192 * sc + 4), 3), np.uint8)
    for j, i in enumerate(idx):
        t = cv2.cvtColor(cv2.resize(np.asarray(T[i]), (192 * sc, 128 * sc), interpolation=cv2.INTER_NEAREST), cv2.COLOR_GRAY2BGR)
        for b in Ig[i]:
            if np.isfinite(b[0]):
                cv2.rectangle(t, (int(b[0] * sc), int(b[1] * sc)), (int(b[2] * sc), int(b[3] * sc)), (0, 0, 255), 1)
        for h in Hd[i]:
            if np.isfinite(h[0]):
                r = h[2] / 2 * sc
                cv2.rectangle(t, (int(h[0] * sc - r), int(h[1] * sc - r)), (int(h[0] * sc + r), int(h[1] * sc + r)), (0, 255, 0), 1)
                cv2.circle(t, (int(h[0] * sc), int(h[1] * sc)), 2, (0, 255, 0), -1)
        if picks:
            (px, py, side, score), gate = picks[0][j], picks[1]
            col = (0, 255, 255) if score > gate else (0, 128, 128)
            r = side / 2 * sc
            cv2.rectangle(t, (int(px * sc - r), int(py * sc - r)), (int(px * sc + r), int(py * sc + r)), col, 1)
            cv2.putText(t, '%d' % score, (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1)
        cv2.putText(t, '#%d' % i, (4, 128 * sc - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 0), 1)
        r0, c0 = (j // a.cols) * (128 * sc + 4), (j % a.cols) * (192 * sc + 4)
        sheet[r0:r0 + 128 * sc, c0:c0 + 192 * sc] = t
    cv2.imwrite(a.png, sheet)
    print('wrote', a.png, sheet.shape)


if __name__ == '__main__':
    main()
