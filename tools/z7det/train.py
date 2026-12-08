"""Quantization-aware training of the Z7 head detector (upstream bird_direct
architecture, bit-exact export), plus exact-integer evaluation.

usage:
  train.py train --data DIR[,DIR] --val DIR --out RUN [--init weights.h] [--epochs N]
  train.py eval  --weights H --val DIR [--gate G | --fp RATE]
"""
import argparse, json, math, os, sys, time
import numpy as np
import torch
import torch.nn.functional as F

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zdet
from calibration import gate_for_scores

S = zdet.S
DEV = os.environ.get('Z7DET_DEVICE', 'cuda' if torch.cuda.is_available() else 'cpu')
GY, GX = torch.meshgrid(torch.arange(32), torch.arange(48), indexing='ij')
SIZES_T = torch.tensor(zdet.SIZES, dtype=torch.float32)
TOPK, TOPW = 0, 0.0


def load(dirs):
    T, H, I = [], [], []
    for d in dirs.split(','):
        T.append(np.load(os.path.join(d, 'tiles.npy'), mmap_mode='r'))
        H.append(np.load(os.path.join(d, 'heads.npy')))
        I.append(np.load(os.path.join(d, 'ign.npy')))
    T = torch.from_numpy(np.concatenate([np.asarray(t) for t in T]))
    # Different source collections can require different annotation capacities.
    def padded(rows):
        capacity = max(a.shape[1] for a in rows)
        return np.concatenate([np.pad(a, ((0, 0), (0, capacity-a.shape[1]), (0, 0)),
                                      constant_values=np.nan) for a in rows])
    return T, torch.from_numpy(padded(H)), torch.from_numpy(padded(I))


def phase_t(side):
    s = side.clamp(4, 103)
    i = (torch.searchsorted(SIZES_T.to(s.device), s.contiguous(), right=False) - 1).clamp(0, 12)
    lo, hi = SIZES_T.to(s.device)[i], SIZES_T.to(s.device)[i + 1]
    return 128.0 * (i.float() + (s - lo) / (hi - lo))


def augment(t, h, ig, rng):
    """t uint8 [B,128,192] cuda; returns float tiles (integer-valued) and labels."""
    B = t.shape[0]
    x = t.float()
    flip = torch.rand(B, device=DEV) < 0.5
    x = torch.where(flip[:, None, None], x.flip(-1), x)
    h, ig = h.clone(), ig.clone()
    h[..., 0] = torch.where(flip[:, None], 191 - h[..., 0], h[..., 0])
    x0, x1 = ig[..., 0].clone(), ig[..., 2].clone()
    ig[..., 0] = torch.where(flip[:, None], 191 - x1, x0)
    ig[..., 2] = torch.where(flip[:, None], 191 - x0, x1)
    # photometric: gamma, contrast, brightness, blur, noise
    u = x / 255.0
    gam = torch.exp(torch.empty(B, 1, 1, device=DEV).uniform_(math.log(0.6), math.log(1.6)))
    u = u.clamp(1e-4, 1) ** gam
    m = u.mean((1, 2), keepdim=True)
    con = torch.exp(torch.empty(B, 1, 1, device=DEV).uniform_(math.log(0.5), math.log(1.5)))
    bri = torch.empty(B, 1, 1, device=DEV).uniform_(-0.2, 0.2)
    u = (u - m) * con + m + bri
    blur = torch.rand(B, device=DEV) < 0.3
    if blur.any():
        k = torch.tensor([1., 2., 1.], device=DEV)
        k2 = (k[:, None] * k[None, :] / 16).view(1, 1, 3, 3)
        ub = F.conv2d(F.pad(u[blur][:, None], (1, 1, 1, 1), mode='replicate'), k2)[:, 0]
        u[blur] = ub
    sig = torch.empty(B, 1, 1, device=DEV).uniform_(0, 4.0) * (torch.rand(B, 1, 1, device=DEV) < 0.7)
    x = (u * 255 + torch.randn_like(u) * sig).round().clamp(0, 255)
    return x, h, ig


def targets(h, ig):
    """h [B,K,3], ig [B,K,4] (NaN padded) -> heat [B,32,48], negw [B,32,48], pos list."""
    B, K, _ = h.shape
    gy, gx = GY.to(DEV).float(), GX.to(DEV).float()
    valid = torch.isfinite(h[..., 0])
    hc = torch.nan_to_num(h, nan=-1000.0)
    cgx = (hc[..., 0] / 4).floor().clamp(0, 47)
    cgy = (hc[..., 1] / 4).floor().clamp(0, 31)
    sig = (hc[..., 2] / 24).clamp(min=0.6)
    d2 = (gx[None, None] - cgx[..., None, None]) ** 2 + (gy[None, None] - cgy[..., None, None]) ** 2
    g = torch.exp(-d2 / (2 * sig[..., None, None] ** 2)) * valid[..., None, None]
    heat = g.amax(1)
    cx, cy = gx * 4 + 1.5, gy * 4 + 1.5
    igc = torch.nan_to_num(ig, nan=-1000.0)
    inside = ((cx[None, None] >= igc[..., 0, None, None]) & (cx[None, None] <= igc[..., 2, None, None]) &
              (cy[None, None] >= igc[..., 1, None, None]) & (cy[None, None] <= igc[..., 3, None, None]))
    negw = 1.0 - inside.any(1).float()
    b, k = valid.nonzero(as_tuple=True)
    pos = dict(b=b, gx=cgx[b, k].long(), gy=cgy[b, k].long(),
               fx=((hc[b, k, 0] - 4 * cgx[b, k]) / 4).clamp(0, 1), fy=((hc[b, k, 1] - 4 * cgy[b, k]) / 4).clamp(0, 1),
               ph=phase_t(hc[b, k, 2]) / 128.0, sig=sig[b, k])
    return heat, negw, pos


def loss_fn(out, heat, negw, pos):
    z = out[:, 0] * (S / 512)
    p = torch.sigmoid(z)
    posm = torch.zeros_like(heat)
    posm[pos['b'], pos['gy'], pos['gx']] = 1
    lp = -F.logsigmoid(z) * (1 - p) ** 2 * posm
    ln = -F.logsigmoid(-z) * p ** 2 * (1 - heat) ** 4 * (1 - posm) * negw
    npos = max(1, int(posm.sum()))
    l_score = (lp.sum() + ln.sum()) / npos
    b, gx, gy = pos['b'], pos['gx'], pos['gy']
    if TOPK:
        # tile level: the best background cell of every tile should score low,
        # and below the head cell of a positive tile (the camera keeps one pick)
        bg = (heat < 0.1) & (negw > 0)
        top = z.masked_fill(~bg, -30.0).flatten(1).topk(TOPK, 1).values
        l_score = l_score + TOPW * F.softplus(top).mean()
        if len(b):
            l_score = l_score + TOPW * F.softplus(top[b, 0] - z[b, gy, gx] + 1.0).mean()
    if len(b):
        ox = out[b, 1, gy, gx] * (S / 512)
        oy = out[b, 2, gy, gx] * (S / 512)
        l_off = F.binary_cross_entropy_with_logits(ox, pos['fx']) + F.binary_cross_entropy_with_logits(oy, pos['fy'])
        # size: at the center cell and its 8 neighbours
        lph = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                yy, xx = (gy + dy).clamp(0, 31), (gx + dx).clamp(0, 47)
                w = 1.0 if (dx == 0 and dy == 0) else 0.3
                lph.append(w * F.smooth_l1_loss(out[b, 3, yy, xx] * (S / 128), pos['ph'], reduction='none', beta=0.5))
        l_size = torch.stack(lph).sum(0).mean() / 3.4
    else:
        l_off = l_size = out.sum() * 0
    return l_score, l_off, l_size


# ------------------------------------------------------------ exact eval
def offset_t(l):
    return (l >= 996).long() + (l >= 262).long() + (l >= -262).long() + (l >= -996).long()


def size_t(p):
    ph = p.clamp(0, 1663)
    i, r = ph >> 7, ph & 127
    st = SIZES_T.long().to(p.device)
    return (st[i] * (128 - r) + st[(i + 1).clamp(max=13)] * r + 64) >> 7


@torch.no_grad()
def picks(layers, tiles, bs=256, lim=(192, 128)):
    """Exact integer outputs and select() picks. lim: picks need px < lim[0] and
    py < lim[1] in tile coordinates (whole-tile ROI by default; a frame ROI of
    384x256 with the tile at (left, top) is lim = (384-left, 256-top))."""
    exact = isinstance(layers, list)        # exported layers -> bit-exact; a Net -> its QAT twin
    net = zdet.ExactNet(layers, DEV) if exact else layers
    res = []
    for i in range(0, len(tiles), bs):
        x = zdet.prep_torch(tiles[i:i + bs].to(DEV))
        o = net(x).long() if exact else (net(x / S) * S).round().long()   # [B,4,32,48]
        px = GX.to(DEV)[None] * 4 + offset_t(o[:, 1])
        py = GY.to(DEV)[None] * 4 + offset_t(o[:, 2])
        sc = o[:, 0].clone()
        sc[(px >= lim[0]) | (py >= lim[1])] = -32768
        flat = sc.flatten(1)
        j = flat.argmax(1)
        bi = torch.arange(len(j), device=DEV)
        best = flat[bi, j]
        yy, xx = j // 48, j % 48
        res.append(torch.stack([px[bi, yy, xx], py[bi, yy, xx], size_t(o[bi, 3, yy, xx]), best], 1).cpu())
    return torch.cat(res)


def evaluate(layers, T, H, I, gate=None, fp=None, tol=0.5):
    P = picks(layers, T).double()
    hv = torch.isfinite(H[..., 0])
    has = hv.any(1)
    hc = torch.nan_to_num(H.double(), nan=1e9)
    d = torch.hypot(P[:, None, 0] - hc[..., 0], P[:, None, 1] - hc[..., 1])
    tolr = torch.clamp(tol * hc[..., 2], min=4.0)
    near = ((d <= tolr) & hv)
    hit = near.any(1)
    j = torch.where(hv, d, torch.full_like(d, 1e18)).argmin(1)
    side_ratio = (P[:, 2] / hc[torch.arange(len(j)), j, 2])
    igc = torch.nan_to_num(I.double(), nan=-1e9)
    in_ign = ((P[:, None, 0] >= igc[..., 0]) & (P[:, None, 0] <= igc[..., 2]) & (P[:, None, 1] >= igc[..., 1]) & (P[:, None, 1] <= igc[..., 3])).any(1)
    negt = ~has & ~torch.isfinite(I[..., 0]).any(1)
    sc = P[:, 3]
    if gate is None:
        gate = gate_for_scores(sc[negt].numpy(), fp)
    on = sc >= gate
    r = dict(gate=int(gate), n_pos=int(has.sum()), n_neg=int(negt.sum()),
             recall=float((hit & on & has).sum() / has.sum()),
             top1=float((hit & has).sum() / has.sum()),
             neg_fp=float((on & negt).sum() / max(1, negt.sum())),
             pos_wrong=float((on & has & ~hit & ~in_ign).sum() / has.sum()),
             side_ratio_med=float(side_ratio[hit & has].median()) if (hit & has).any() else float('nan'))
    # recall at a few FP rates
    for f in (0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.35):
        g = gate_for_scores(sc[negt].numpy(), f)
        r['recall@fp%g' % f] = float((hit & (sc >= g) & has).sum() / has.sum())
    # by label size bucket (largest head per tile)
    big = torch.where(hv, hc[..., 2], torch.zeros_like(hc[..., 2])).amax(1)
    for lo, hi in ((4, 12), (12, 24), (24, 48), (48, 104)):
        m = has & (big >= lo) & (big < hi)
        r['recall_%d_%d' % (lo, hi)] = float((hit & on & m).sum() / max(1, m.sum()))
    return r


class WideNet(zdet.Net):
    """Same layout with every inner width scaled by m (needs C buffer changes; capacity study only)."""
    def __init__(self, m):
        torch.nn.Module.__init__(self)
        sp = []
        for i, (ci, co, k, st, d) in enumerate(zdet.SPECS):
            ci2 = ci if i == 0 else int(round(ci * m))
            co2 = co if i == 14 else int(round(co * m))
            sp.append((ci2, co2, k, st, d))
        self.specs = sp
        self.convs = torch.nn.ModuleList([torch.nn.Conv2d(ci, co, k, stride=st, padding=k // 2, groups=(ci if d else 1), bias=True)
                                          for ci, co, k, st, d in sp])


def run_train(a):
    global TOPK, TOPW
    TOPK, TOPW = a.topk, a.topw
    torch.manual_seed(a.seed)
    T, H, I = load(a.data)
    VT, VH, VI = load(a.val)
    print('train %d tiles, val %d' % (len(T), len(VT)), flush=True)
    net = (zdet.Net() if a.width == 1 else WideNet(a.width)).to(DEV)
    if a.width != 1:
        print('width x%g: %d weights' % (a.width, sum(p.numel() for n, p in net.named_parameters() if n.endswith('weight'))), flush=True)
    if a.init:
        layers, _ = zdet.parse_header(a.init)
        net.load_layers(layers)
    else:
        with torch.no_grad():
            net.convs[14].bias[0] = -8.0
    if getattr(a, 'score_only', False):
        if a.width != 1 or not a.init:
            raise ValueError('score-only tuning requires width 1 and --init')
        for parameter in net.parameters():parameter.requires_grad_(False)
        final = net.convs[14]
        for parameter in (final.weight, final.bias):
            parameter.requires_grad_(True)
            mask = torch.zeros_like(parameter); mask[0] = 1
            parameter.register_hook(lambda grad, mask=mask: grad * mask)
    # Disable decay for score-only tuning so frozen coordinate rows cannot drift.
    opt = torch.optim.AdamW((p for p in net.parameters() if p.requires_grad), lr=a.lr,
                           weight_decay=0 if getattr(a, 'score_only', False) else 1e-4)
    steps_ep = len(T) // a.bs
    total = steps_ep * a.epochs
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=total, pct_start=0.05, final_div_factor=50)
    os.makedirs(a.out, exist_ok=True)
    log = open(os.path.join(a.out, 'log.jsonl'), 'a')
    Hc, Ic = H.to(DEV), I.to(DEV)
    best = None
    t0 = time.time()
    step = 0
    for ep in range(a.epochs):
        net.train()
        perm = torch.randperm(len(T))
        agg = np.zeros(3)
        for s in range(steps_ep):
            idx = perm[s * a.bs:(s + 1) * a.bs]
            t = T[idx].to(DEV, non_blocking=True)
            ic = idx.to(DEV)
            x, h, ig = augment(t, Hc[ic], Ic[ic], None)
            heat, negw, pos = targets(h, ig)
            out = net(zdet.prep_torch(x) / S)
            ls, lo, lz = loss_fn(out, heat, negw, pos)
            loss = ls + lo + lz
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step()
            sched.step()
            step += 1
            agg += [ls.item(), lo.item(), lz.item()] if s % 20 == 0 else 0
        net.eval()
        layers = net.export_layers() if a.width == 1 else net
        r = evaluate(layers, VT, VH, VI, fp=a.fp)
        torch.cuda.empty_cache()
        r.update(ep=ep, t=round(time.time() - t0), loss=list(np.round(agg / max(1, steps_ep // 20), 4)))
        print(json.dumps(r), flush=True)
        log.write(json.dumps(r) + '\n'); log.flush()
        if a.width == 1:
            zdet.write_header(os.path.join(a.out, 'last.h'), layers, r['gate'], note='%s ep%d' % (a.tag, ep))
        if best is None or r['recall'] > best['recall']:
            best = r
            if a.width == 1:
                zdet.write_header(os.path.join(a.out, 'best.h'), layers, r['gate'],
                                  note='%s ep%d recall %.4f at neg FP %.4f' % (a.tag, ep, r['recall'], r['neg_fp']))
            torch.save(net.state_dict(), os.path.join(a.out, 'best.pt'))
    json.dump(best, open(os.path.join(a.out, 'best.json'), 'w'))
    print('BEST', json.dumps(best), flush=True)


def run_eval(a):
    VT, VH, VI = load(a.val)
    layers, gate = zdet.parse_header(a.weights)
    r = evaluate(layers, VT, VH, VI, gate=(gate if a.fp is None and a.gate is None else a.gate), fp=a.fp)
    print(json.dumps(r))


def main():
    # the GPU is shared with other services: hard cap this process at about 1.8 GB
    if DEV.startswith('cuda'):
        torch.cuda.set_per_process_memory_fraction(float(os.environ.get('Z7DET_GPU_FRACTION', '0.11')))
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['train', 'eval'])
    ap.add_argument('--data')
    ap.add_argument('--val')
    ap.add_argument('--out')
    ap.add_argument('--init')
    ap.add_argument('--weights')
    ap.add_argument('--gate', type=int)
    ap.add_argument('--fp', type=float)
    ap.add_argument('--epochs', type=int, default=30)
    ap.add_argument('--bs', type=int, default=256)
    ap.add_argument('--lr', type=float, default=4e-3)
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--tag', default='z7det')
    ap.add_argument('--score-only', action='store_true', help='Tune final confidence row only; keep backbone/coordinate parameters fixed')
    ap.add_argument('--topk', type=int, default=0)
    ap.add_argument('--width', type=float, default=1.0)
    ap.add_argument('--topw', type=float, default=0.5)
    a = ap.parse_args()
    if a.cmd == 'train':
        if a.fp is None:
            a.fp = 0.02
        run_train(a)
    else:
        run_eval(a)


if __name__ == '__main__':
    main()
