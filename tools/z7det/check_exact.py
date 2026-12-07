"""Check that three implementations agree exactly: upstream's C code (host
build), the numpy integer model and the float64 GPU model. Also checks that
header export/import round-trips. Usage: check_exact.py <weights.h> [frames.npy]"""
import os, shutil, subprocess, sys, tempfile
import numpy as np
import torch
import zdet
from train import DEV

UP = os.environ.get('Z7DET_UPSTREAM', os.path.expanduser('~/z7det/upstream'))   # folder with upstream's C headers


def build_host(weights_h, work):
    for f in ('bird_fixed_infer.h', 'bird_dot4.h', 'bird_result.h', 'bird_direct_select.h'):
        shutil.copy(os.path.join(UP, f), work)
    shutil.copy(weights_h, os.path.join(work, 'bird_direct_weights.h'))
    shutil.copy(os.path.join(os.path.dirname(__file__), 'detect_host.c'), work)
    exe = os.path.join(work, 'detect_host')
    subprocess.run(['gcc', '-O2', '-std=gnu11', '-Wall', '-Wno-unused-function', '-o', exe,
                    os.path.join(work, 'detect_host.c')], check=True)
    return exe


def run_host(exe, frames, origins, work):
    fp, op, outp = (os.path.join(work, n) for n in ('frames.bin', 'origins.bin', 'out.bin'))
    frames.astype(np.uint8).tofile(fp)
    origins.astype(np.int32).tofile(op)
    subprocess.run([exe, fp, op, outp], check=True)
    rec = np.fromfile(outp, dtype=np.uint8).reshape(len(frames), -1)
    out = rec[:, :48 * 32 * 4 * 2].copy().view(np.int16).reshape(-1, 32, 48, 4)
    picks = rec[:, 48 * 32 * 4 * 2:].copy().view(np.int32).reshape(-1, 4)
    return out, picks


def synthetic_frames(n, rng):
    frames = []
    yy, xx = np.mgrid[0:256, 0:384]
    for i in range(n):
        kind = i % 4
        if kind == 0:
            f = rng.integers(0, 256, (256, 384))
        elif kind == 1:
            f = 128 + 100 * np.sin(xx / rng.uniform(3, 40) + rng.uniform(0, 6)) * np.cos(yy / rng.uniform(3, 40))
        elif kind == 2:
            f = np.full((256, 384), rng.integers(0, 256))
            for _ in range(30):
                x0, y0 = rng.integers(0, 384), rng.integers(0, 256)
                f[y0:y0 + rng.integers(2, 80), x0:x0 + rng.integers(2, 80)] = rng.integers(0, 256)
        else:
            f = np.full((256, 384), 255 if i % 8 == 3 else 0)
        frames.append(np.clip(f, 0, 255).astype(np.uint8))
    return np.stack(frames)


def main():
    weights_h = sys.argv[1]
    rng = np.random.default_rng(7)
    frames = synthetic_frames(64, rng)
    if len(sys.argv) > 2:
        real = np.load(sys.argv[2], mmap_mode='r')
        if real.shape[1:] == (128, 192):      # training tiles: 2x2 of them make a 384x256 frame
            idx = rng.choice(len(real), 4 * min(192, len(real) // 4), replace=False)
            t = np.asarray(real[np.sort(idx)]).reshape(-1, 2, 2, 128, 192)
            real = t.transpose(0, 1, 3, 2, 4).reshape(-1, 256, 384)
            frames = np.concatenate([frames, real])
        else:
            idx = rng.choice(len(real), min(192, len(real)), replace=False)
            frames = np.concatenate([frames, np.asarray(real[np.sort(idx)])])
    origins = np.stack([rng.integers(0, 25, len(frames)) * 8, rng.integers(0, 17, len(frames)) * 8], 1)
    layers, gate = zdet.parse_header(weights_h)
    # 1. export round trip
    net = zdet.Net()
    net.load_layers(layers)
    back = net.export_layers()
    rt = all(np.array_equal(a['w'], b['w']) and np.array_equal(a['b'], b['b']) for a, b in zip(layers, back))
    print('header round trip exact:', rt)
    # 2. C host
    work = tempfile.mkdtemp(prefix='z7det-host-')
    exe = build_host(weights_h, work)
    c_out, c_picks = run_host(exe, frames, origins, work)
    # 3. numpy
    stats = []
    np_out = np.stack([zdet.forward_np(layers, zdet.prep(f, int(o[0]), int(o[1])), stats) for f, o in zip(frames, origins)])
    np_picks = np.array([zdet.select(o, ox=int(org[0]), oy=int(org[1])) for o, org in zip(np_out, origins)])
    # 4. float64 GPU
    ex = zdet.ExactNet(layers, DEV)
    tiles = torch.stack([torch.from_numpy(np.ascontiguousarray(f[o[1]:o[1] + 128, o[0]:o[0] + 192])) for f, o in zip(frames, origins)]).to(DEV)
    g_out = ex(zdet.prep_torch(tiles)).permute(0, 2, 3, 1).cpu().numpy().astype(np.int64)
    # 5. QAT float32 twin (not required to be exact)
    with torch.no_grad():
        q_out = (net.to(DEV)(zdet.prep_torch(tiles) / zdet.S) * zdet.S).round().permute(0, 2, 3, 1).cpu().numpy().astype(np.int64)
    print('frames', len(frames), 'max |sum|', max(stats), '(int32 limit 2147483647)')
    print('C == numpy outputs:', np.array_equal(c_out.astype(np.int64), np_out))
    print('C == numpy picks:  ', np.array_equal(c_picks.astype(np.int64), np_picks))
    print('C == torch float64 (%s):' % DEV, np.array_equal(c_out.astype(np.int64), g_out))
    print('QAT twin max |diff| %d, cells differing %.4f%%' % (np.abs(q_out - np_out).max(),
          100 * (q_out != np_out).any(-1).mean()))
    ok = rt and np.array_equal(c_out.astype(np.int64), np_out) and np.array_equal(c_out.astype(np.int64), g_out) \
        and np.array_equal(c_picks.astype(np.int64), np_picks)
    print('EXACT' if ok else 'MISMATCH')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
