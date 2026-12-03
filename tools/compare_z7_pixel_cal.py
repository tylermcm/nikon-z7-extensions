r"""Compare a camera calibration CSV (A:\PSC_nnnn.CSV) with PC raw measurements (MIT).

Pixel-shift calibration step 1 (IBIS_CALIBRATION.md): the camera measures each
frame of a 16/32-shot group against the first with the merge's alignment pass
and writes PSC_nnnn.CSV. This reads that CSV, measures the same NEFs on their
raw colour planes with measure_z7_raw_shift.py, and prints per frame: command,
expected shift, camera measurement and PC measurement (pixels), plus the error
summary per axis. Reads files only.
"""
import argparse, csv, json
from pathlib import Path
import numpy as np
from measure_z7_raw_shift import measure


def read_csv(path):
    rows = []
    for r in csv.reader(line for line in path.read_text(encoding='ascii').splitlines() if line and not line.startswith('#')):
        if r[0] == 'frame':
            head = r; continue
        rows.append({k: int(v) for k, v in zip(head, r)})
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv', type=Path)
    p.add_argument('--photos', type=Path, required=True, help='Folder holding DSC_nnnn.NEF for the group')
    p.add_argument('--output', type=Path)
    p.add_argument('--band', type=int, nargs=2, metavar=('TOP', 'BOTTOM'),
                   help='measure only raw rows TOP..BOTTOM (where the calibration target is), with smaller tiles')
    a = p.parse_args(argv)
    rows = read_csv(a.csv)
    files = []
    for r in rows:
        hits = [f for f in (a.photos / f'DSC_{r["file"]:04d}.NEF', a.photos / f'_DSC{r["file"]:04d}.NEF') if f.is_file()]
        if not hits:
            raise SystemExit(f'missing NEF for file {r["file"]}')
        files.append(hits[0])
    if a.band:
        top, bottom = a.band[0] // 2, a.band[1] // 2
        pc = measure(files, tile=256, grid=(max(1, (bottom - top) // 256 * 2 - 1), 14), rows=(top, bottom))
    else:
        pc = measure(files)
    # Mean of the four colour planes per frame (frame 1 is the reference).
    pcx = [0.0] + [float(np.mean([pc[n][k]['dx'] for n in pc])) for k in range(len(files) - 1)]
    pcy = [0.0] + [float(np.mean([pc[n][k]['dy'] for n in pc])) for k in range(len(files) - 1)]
    out = []
    print('frame file   cmd(x,y)   expect(px)      camera(px)      pc(px)          cam-exp(px)     cam-pc(px)  ok')
    for i, r in enumerate(rows):
        e = (r['expect_x16'] / 16, r['expect_y16'] / 16)
        c = (r['meas_x16'] / 16, r['meas_y16'] / 16)
        q = (pcx[i], pcy[i])
        row = dict(frame=r['frame'], file=r['file'], cmd=(r['cmd_x'], r['cmd_y']), expect=e, camera=c, pc=q,
                   camera_error=(c[0] - e[0], c[1] - e[1]), camera_vs_pc=(c[0] - q[0], c[1] - q[1]),
                   measured=r['measured'], error=r['error'])
        out.append(row)
        print('%5d %4d %4d,%-4d %+6.2f,%+6.2f  %+6.2f,%+6.2f  %+6.2f,%+6.2f  %+6.2f,%+6.2f  %+5.2f,%+5.2f %s' % (
            r['frame'], r['file'], *row['cmd'], *e, *c, *q, *row['camera_error'], *row['camera_vs_pc'],
            'yes' if r['measured'] and not r['error'] else 'NO (err %d)' % r['error']))
    good = [o for o in out[1:] if o['measured'] and not o['error']]
    if good:
        for axis, n in ((0, 'x'), (1, 'y')):
            ce = np.array([o['camera_error'][axis] for o in good]); cp = np.array([o['camera_vs_pc'][axis] for o in good])
            print(f'{n}: camera vs expected max {abs(ce).max():.3f} rms {np.sqrt((ce**2).mean()):.3f} px; '
                  f'camera vs PC max {abs(cp).max():.3f} rms {np.sqrt((cp**2).mean()):.3f} px')
    if a.output:
        a.output.write_text(json.dumps(dict(csv=a.csv.name, frames=out, pc_planes=pc), indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
