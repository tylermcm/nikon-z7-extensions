"""Check the original-Z7 in-camera merge core against an independent numpy reference (MIT).

Builds tools/z7_pixel_merge_host.c with the repository's zig toolchain, runs the
exact module core (z7-native-modules/plugins/pixel_merge_core.h) on four real
uncompressed Z7 NEFs, and compares the TIF bit for bit with a numpy
re-implementation of the same maths that reads the NEFs through rawpy (LibRaw)
for the raw samples, black level and white balance. Also writes a downscaled
preview and a 1:1 crop of single frame vs merge. Reads photos only.
"""
import argparse, hashlib, json, subprocess, sys
from pathlib import Path
import numpy as np, rawpy
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ZIG = ROOT / '.private/toolchain/zig-x86_64-windows-0.15.2/zig.exe'
LEFT, TOP, W, H = 16, 8, 8256, 5504
DX, DY = (0, 1, 1, 0), (0, 0, 1, 1)
M = np.array([[5220, -354, -770], [-444, 5823, -1283], [22, -1445, 5519]], np.int64)


def load(paths):
    raws = []
    for p in paths:
        with rawpy.imread(str(p)) as r:
            raws.append(r.raw_image.copy())
            if p == paths[0]:
                black, wb = r.black_level_per_channel, r.camera_whitebalance
    return raws, black, wb


def reference_rows(raws, y0, y1):
    out_sum = np.zeros((y1 - y0, W, 3), np.int64)
    ys = np.arange(y0, y1)[:, None]; xs = np.arange(W)[None, :]
    for k in range(4):
        rx = LEFT + xs - DX[k]; ry = TOP + ys + DY[k]
        v = raws[k][ry, rx].astype(np.int64)
        ch = (ry & 1) + (rx & 1)
        for c in range(3):
            out_sum[..., c] += np.where(ch == c, v, 0)
    return out_sum


def encode(linear, table):
    v = np.clip(linear, 0, 65535)
    lo = table[v >> 8]; hi = table[np.minimum((v >> 8) + 1, 256)]
    out = lo + ((hi - lo) * (v & 255) + 128) // 256
    out[linear <= 0] = 0; out[linear >= 65535] = 65535
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('nefs', nargs=4, type=Path)
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    out = a.output.resolve()
    assert out.is_relative_to(ROOT / '.private') and not out.exists(), 'choose a new .private directory'
    out.mkdir(parents=True)
    exe = out / 'merge_host.exe'
    subprocess.run([str(ZIG), 'cc', '-O2', '-std=c11', '-Wall', '-Wextra', '-Werror', '-I',
                    str(ROOT / 'z7-native-modules/plugins'), str(ROOT / 'tools/z7_pixel_merge_host.c'), '-o', str(exe)], check=True)
    tif = out / 'merge.tif'
    run = subprocess.run([str(exe), str(tif)] + [str(p) for p in a.nefs], capture_output=True, text=True)
    if run.returncode:
        print(run.stderr); sys.exit(run.returncode)
    meta = json.loads(run.stdout)
    data = np.frombuffer(tif.read_bytes()[512:], '<u2').reshape(H, W, 3).astype(np.int64)

    # Independent reference: same maths, raw samples and colour from LibRaw.
    core = (ROOT / 'z7-native-modules/plugins/pixel_merge_core.h').read_text()
    table = np.array([int(t) for t in core.split('pmg_srgb[257]={')[1].split('}')[0].replace('\n', '').split(',') if t.strip()], np.int64)
    raws, black, wb = load(a.nefs)
    mismatch = 0
    for y0 in range(0, H, 344):
        y1 = min(H, y0 + 344)
        s = reference_rows(raws, y0, y1)
        r = s[..., 0] - meta['black'][0]; g = (s[..., 1] >> 1) - meta['black'][1]; b = s[..., 2] - meta['black'][2]
        r = np.where(r > 0, (r * meta['gain'][0]) >> 10, 0); g = np.where(g > 0, (g * meta['gain'][1]) >> 10, 0)
        b = np.where(b > 0, (b * meta['gain'][2]) >> 10, 0)
        ref = np.stack([encode((M[i, 0] * r + M[i, 1] * g + M[i, 2] * b) >> 10, table) for i in range(3)], -1)
        mismatch += int((ref != data[y0:y1]).any(-1).sum())
    lib_black = [int(black[0]), int((black[1] + black[3]) // 2), int(black[2])]
    lib_wb = [float(wb[0] / wb[1]), float(wb[2] / wb[1])]
    core_wb = [meta['gain'][0] / meta['gain'][1], meta['gain'][2] / meta['gain'][1]]
    checks = {
        'core-matches-numpy-reference-bit-for-bit': mismatch == 0,
        'black-level-matches-libraw': meta['black'] == lib_black,
        'white-balance-ratio-matches-libraw-within-0.2pct': all(abs(x / y - 1) < 0.002 for x, y in zip(core_wb, lib_wb)),
        'tif-size-exact': tif.stat().st_size == 512 + W * H * 6,
    }
    # Previews (8-bit) for a human look.
    prev = (data[::8, ::8] >> 8).astype(np.uint8); Image.fromarray(prev).save(out / 'preview.png')
    cy, cx = H // 2 - 200, W // 2 - 300
    with rawpy.imread(str(a.nefs[0])) as r0:
        single = r0.postprocess(use_camera_wb=True, output_bps=16, no_auto_bright=True, gamma=(2.4, 12.92))
    crop_m = (data[cy:cy + 400, cx:cx + 600] >> 8).astype(np.uint8)
    crop_s = (single[TOP + cy:TOP + cy + 400, LEFT + cx:LEFT + cx + 600] >> 8).astype(np.uint8)
    Image.fromarray(np.concatenate([crop_s, crop_m], 1)).save(out / 'compare-centre-single-vs-merge.png')
    result = dict(passed=all(checks.values()), checks=checks, mismatched_pixels=mismatch, core=meta,
                  libraw=dict(black=lib_black, wb=lib_wb), tif_sha256=hashlib.sha256(tif.read_bytes()).hexdigest(),
                  inputs=[p.name for p in a.nefs], core_sha256=hashlib.sha256(core.encode()).hexdigest())
    (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: result[k] for k in ('passed', 'checks', 'mismatched_pixels')}))


if __name__ == '__main__':
    main()
