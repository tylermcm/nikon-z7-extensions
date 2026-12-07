"""Z7 subject detector: exact model of upstream's fixed-point head detector
(JKWTCN z7ii-extensions 4219f34, plugins/bird_af/bird_fixed_infer.h, MIT),
plus a trainable PyTorch twin with the same arithmetic and a header exporter.

Integer semantics (from the C source):
  input   192x128 tile of the 384x256 8-bit face frame -> 48x32 cells x 5:
          four 2x2 sums minus 512, and 4*(max-min) over the 4x4 cell
  conv    sum = bias + sum(x*w) (int32), y = (sum+2048)>>12, clamp [0,8191] (ReLU)
          or [-8192,8191]; depthwise 3x3 weights [tap*out+c]; dense weights
          interleaved for SMLAD: per 4 outputs, per input pair, 4 lanes x 2
  output  48x32 x 4: score logit Q9, x/y offset logits Q9 (sigmoid*4, rounded),
          log size phase (table SIZES, 128 per step)
"""
import re
import numpy as np

SIZES = [4, 5, 7, 8, 11, 14, 18, 23, 30, 38, 49, 63, 80, 103]
TILE_W, TILE_H, GW, GH = 192, 128, 48, 32
FRAME_W, FRAME_H = 384, 256
SPECS = [(5, 12, 3, 1, 0), (12, 12, 3, 1, 1), (12, 16, 1, 1, 0), (16, 16, 3, 2, 1), (16, 24, 1, 1, 0),
         (24, 24, 3, 1, 1), (24, 32, 1, 1, 0), (32, 32, 3, 1, 1), (32, 32, 1, 1, 0), (32, 32, 3, 1, 1),
         (32, 24, 1, 1, 0), (24, 16, 1, 1, 0), (16, 16, 3, 1, 1), (16, 16, 1, 1, 0), (16, 4, 1, 1, 0)]


def columns(k, inp):
    return (k * k * inp + 3) & ~3


# ---------------------------------------------------------------- header I/O
def parse_header(path, prefix='bird_direct'):
    t = open(path).read()
    arrs = {}
    for m in re.finditer(r'static const (int16_t|int32_t) (\w+)\[\]=\{(.*?)\};', t, re.S):
        vals = [int(x) for x in m.group(3).replace('\n', ' ').split(',') if x.strip()]
        arrs[m.group(2)] = np.array(vals, dtype=np.int64)
    tab = re.search(r'bird_fixed_layer \w+\[\]=\{(.*?)\n\};', t, re.S).group(1)
    layers = []
    for m in re.finditer(r'\{(\w+),(\w+),(\d+),(\d+),(\d+),(\d+),(\d+)\}', tab):
        w, b, i, o, k, s, d = m.groups()
        layers.append(dict(w=arrs[w], b=arrs[b], inp=int(i), out=int(o), k=int(k), stride=int(s), dw=int(d)))
    gate = int(re.search(r'GATE=(-?\d+)', t).group(1))
    assert [(L['inp'], L['out'], L['k'], L['stride'], L['dw']) for L in layers] == SPECS
    return layers, gate


def dense_matrix(L):
    """Weights as [out, column] (dense) or [out, 9] (depthwise)."""
    out, w = L['out'], L['w']
    if L['dw']:
        return w.reshape(9, out).T.copy()
    cols = columns(L['k'], L['inp'])
    W = np.zeros((out, cols), np.int64)
    for c0 in range(0, out, 4):
        blk = w[c0 * cols:(c0 + 4) * cols].reshape(cols // 2, 4, 2)
        W[c0:c0 + 4] = blk.transpose(1, 0, 2).reshape(4, cols)
    return W


def pack_weights(W, inp, out, k, dw):
    if dw:
        return W.T.reshape(-1).copy()            # [tap*out + c]
    cols = columns(k, inp)
    assert W.shape == (out, cols)
    parts = []
    for c0 in range(0, out, 4):
        parts.append(W[c0:c0 + 4].reshape(4, cols // 2, 2).transpose(1, 0, 2).reshape(-1))
    return np.concatenate(parts)


def write_header(path, layers, gate, prefix='bird_direct', note=''):
    lines = ['/* SPDX-License-Identifier: MIT */']
    if note:
        lines.append('/* %s */' % note)
    lines.append('enum { %s_GATE=%d };' % (prefix.upper(), gate))
    for i, L in enumerate(layers):
        for kind, arr, ctype in (('w', L['w'], 'int16_t'), ('b', L['b'], 'int32_t')):
            lines.append('_Alignas(4) static const %s %s%d_%s[]={' % (ctype, prefix, i, kind))
            vals = [str(int(v)) for v in arr]
            for j in range(0, len(vals), 20):
                lines.append('    ' + ','.join(vals[j:j + 20]) + ',')
            lines.append('};')
    lines.append('static const struct bird_fixed_layer %s_layers[]={' % prefix)
    for i, L in enumerate(layers):
        lines.append('    {%s%d_w,%s%d_b,%d,%d,%d,%d,%d},' % (prefix, i, prefix, i, L['inp'], L['out'], L['k'], L['stride'], L['dw']))
    lines.append('};')
    open(path, 'w', newline='\n').write('\n'.join(lines) + '\n')


# ------------------------------------------------------- exact numpy forward
def prep(frame, left, top):
    f = frame[top:top + TILE_H, left:left + TILE_W].astype(np.int64).reshape(GH, 4, GW, 4)
    ch = [f[:, 0:2, :, 0:2].sum((1, 3)), f[:, 0:2, :, 2:4].sum((1, 3)),
          f[:, 2:4, :, 0:2].sum((1, 3)), f[:, 2:4, :, 2:4].sum((1, 3))]
    return np.stack([c - 512 for c in ch] + [4 * (f.max((1, 3)) - f.min((1, 3)))], axis=2)


def _act(s, relu):
    return np.clip((s + 2048) >> 12, 0 if relu else -8192, 8191)


def conv_np(x, L, relu, stats=None):
    H, Wd, C = x.shape
    st = L['stride']
    oh, ow = H >> (st - 1), Wd >> (st - 1)
    W = dense_matrix(L)
    if L['dw']:
        xp = np.pad(x, ((1, 1), (1, 1), (0, 0)))
        s = np.broadcast_to(L['b'], (oh, ow, C)).astype(np.int64).copy()
        i = 0
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                s += xp[1 + dy:1 + dy + H:st, 1 + dx:1 + dx + Wd:st][:oh, :ow] * W[:, i]
                i += 1
    else:
        if L['k'] == 3:
            xp = np.pad(x, ((1, 1), (1, 1), (0, 0)))
            win = np.concatenate([xp[1 + dy:1 + dy + H, 1 + dx:1 + dx + Wd] for dy in (-1, 0, 1) for dx in (-1, 0, 1)], 2)
        else:
            win = x
        cols = W.shape[1]
        if win.shape[2] < cols:
            win = np.concatenate([win, np.zeros(win.shape[:2] + (cols - win.shape[2],), np.int64)], 2)
        s = win @ W.T + L['b']
    if stats is not None:
        stats.append(int(np.abs(s).max()))
    return _act(s, relu)


def forward_np(layers, x, stats=None):
    l = layers
    c = lambda a, i, r=1: conv_np(a, l[i], r, stats)
    a = c(x, 0)
    fine = c(c(a, 1), 2)
    mid = c(c(fine, 3), 4)
    deep = c(c(mid, 5), 6)
    mid = c(c(deep, 7), 8)
    deep = c(c(mid, 9), 10)
    t = c(deep, 11)
    fine = np.clip(fine + t.repeat(2, 0).repeat(2, 1), 0, 8191)
    return c(c(c(fine, 12), 13), 14, 0)


def offset(logit):
    return 4 if logit >= 996 else 3 if logit >= 262 else 2 if logit >= -262 else 1 if logit >= -996 else 0


def size_from_phase(p):
    phase = min(max(int(p), 0), 1663)
    i, r = phase >> 7, phase & 127
    return (SIZES[i] * (128 - r) + SIZES[i + 1] * r + 64) >> 7


def phase_from_size(side):
    """Inverse of size_from_phase (piecewise linear in the table), float."""
    side = min(max(float(side), SIZES[0]), SIZES[-1])
    for i in range(len(SIZES) - 1):
        if side <= SIZES[i + 1]:
            return 128.0 * (i + (side - SIZES[i]) / (SIZES[i + 1] - SIZES[i]))
    return 1663.0


def select(out, roi=(0, 0, FRAME_W, FRAME_H), ox=0, oy=0):
    left, top, right, bottom = roi
    best = (0, 0, 0, -32768)
    for y in range(out.shape[0]):
        for x in range(out.shape[1]):
            p = out[y, x]
            if p[0] <= best[3]:
                continue
            px, py = ox + 4 * x + offset(p[1]), oy + 4 * y + offset(p[2])
            if px < left or px >= right or py < top or py >= bottom:
                continue
            best = (px, py, size_from_phase(p[3]), int(p[0]))
    return best   # x, y, side, score


# ------------------------------------------------------------ torch twin
try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
except ImportError:          # numpy-only use on the laptop
    torch = None

if torch is not None:
    S = 256.0   # activation scale: integer activation = S * float activation

    def _ste_round(x):
        return x + (torch.floor(x + 0.5) - x).detach()

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.convs = nn.ModuleList([nn.Conv2d(i, o, k, stride=s, padding=k // 2, groups=(i if d else 1), bias=True)
                                        for i, o, k, s, d in SPECS])

        def qconv(self, x, i, relu):
            c = self.convs[i]
            w = _ste_round(c.weight * 4096).clamp(-32768, 32767) / 4096
            b = _ste_round(c.bias * (S * 4096)) / (S * 4096)
            y = F.conv2d(x, w, b, stride=c.stride, padding=c.padding, groups=c.groups)
            y = _ste_round(y * S) / S
            return y.clamp(0, 8191 / S) if relu else y.clamp(-8192 / S, 8191 / S)

        def forward(self, x):
            """x: [N,5,32,48] integer input / S. Returns integer-unit outputs [N,4,32,48] / S."""
            c = self.qconv
            a = c(x, 0, 1)
            fine = c(c(a, 1, 1), 2, 1)
            mid = c(c(fine, 3, 1), 4, 1)
            deep = c(c(mid, 5, 1), 6, 1)
            mid = c(c(deep, 7, 1), 8, 1)
            deep = c(c(mid, 9, 1), 10, 1)
            t = c(deep, 11, 1)
            fine = (fine + F.interpolate(t, scale_factor=2, mode='nearest')).clamp(0, 8191 / S)
            return c(c(c(fine, 12, 1), 13, 1), 14, 0)

        def export_layers(self):
            layers = []
            for (i, o, k, s, d), c in zip(SPECS, self.convs):
                w = torch.floor(c.weight.detach().double() * 4096 + 0.5).clamp(-32768, 32767).long().cpu().numpy()
                b = torch.floor(c.bias.detach().double() * (S * 4096) + 0.5).long().cpu().numpy()
                if d:
                    W = w.reshape(o, 9)                               # [c, tap], tap = ky*3+kx
                else:
                    W = w.transpose(0, 2, 3, 1).reshape(o, k * k * i)   # [o, (ky,kx,c)]
                    cols = columns(k, i)
                    W = np.concatenate([W, np.zeros((o, cols - W.shape[1]), np.int64)], 1)
                layers.append(dict(w=pack_weights(W, i, o, k, d), b=b.astype(np.int64), inp=i, out=o, k=k, stride=s, dw=d))
            return layers

        def load_layers(self, layers):
            with torch.no_grad():
                for (i, o, k, s, d), c, L in zip(SPECS, self.convs, layers):
                    W = dense_matrix(L)
                    if d:
                        w = W.reshape(o, 1, 3, 3)
                    else:
                        w = W[:, :k * k * i].reshape(o, k, k, i).transpose(0, 3, 1, 2)
                    c.weight.copy_(torch.tensor(w / 4096.0))
                    c.bias.copy_(torch.tensor(L['b'] / (S * 4096)))

    class ExactNet(nn.Module):
        """Bit-exact integer forward in float64 (sums < 2^31 are exact)."""
        def __init__(self, layers, device='cuda'):
            super().__init__()
            self.ws, self.bs = [], []
            for (i, o, k, s, d), L in zip(SPECS, layers):
                W = dense_matrix(L)
                w = W.reshape(o, 1, 3, 3) if d else W[:, :k * k * i].reshape(o, k, k, i).transpose(0, 3, 1, 2)
                self.ws.append(torch.tensor(np.ascontiguousarray(w), dtype=torch.float64, device=device))
                self.bs.append(torch.tensor(L['b'], dtype=torch.float64, device=device))

        def conv(self, x, i, relu):
            ii, o, k, s, d = SPECS[i]
            y = F.conv2d(x, self.ws[i], self.bs[i], stride=s, padding=k // 2, groups=(ii if d else 1))
            y = torch.floor((y + 2048) / 4096)
            return y.clamp(0, 8191) if relu else y.clamp(-8192, 8191)

        @torch.no_grad()
        def forward(self, x):
            c = self.conv
            x = x.double()
            a = c(x, 0, 1)
            fine = c(c(a, 1, 1), 2, 1)
            mid = c(c(fine, 3, 1), 4, 1)
            deep = c(c(mid, 5, 1), 6, 1)
            mid = c(c(deep, 7, 1), 8, 1)
            deep = c(c(mid, 9, 1), 10, 1)
            t = c(deep, 11, 1)
            fine = (fine + F.interpolate(t, scale_factor=2, mode='nearest')).clamp(0, 8191)
            return c(c(c(fine, 12, 1), 13, 1), 14, 0)

    def prep_torch(tiles):
        """tiles: uint8 [N,128,192] tensor -> integer input [N,5,32,48] float."""
        f = tiles.float().reshape(-1, GH, 4, GW, 4)
        ch = [f[:, :, 0:2, :, 0:2].sum((2, 4)), f[:, :, 0:2, :, 2:4].sum((2, 4)),
              f[:, :, 2:4, :, 0:2].sum((2, 4)), f[:, :, 2:4, :, 2:4].sum((2, 4))]
        rng = f.amax((2, 4)) - f.amin((2, 4))
        return torch.stack([c - 512 for c in ch] + [4 * rng], 1)
