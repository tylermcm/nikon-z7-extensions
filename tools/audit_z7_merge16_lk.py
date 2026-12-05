"""Scoped audit of the 16-shot merge's automatic placement (MIT).

The exact packaged --merge16-lk module runs in Unicorn next to the original
Z7 C 3.80 MAIN image, with the firmware calls of tools/audit_z7_merge16.py
supplied and recorded. Input is sixteen real camera NEFs read from disk; in
two cases the placement windows (raw rows 2696-2815) are overwritten in the
packed data with synthetic printed-page or blank-paper windows at known
positions (tools/z7_print_synth.py). The PC harness
(tools/z7_pixel_merge16_lk_host.c, same pixel_merge_lk.h) gives the expected
measurement, built with the module's agreement tolerance (configuration
merge16_lk_agree, 256 = 1/16 px unless set). No camera or card.

Checks:
- print: the module's measurement equals the PC harness's exactly (every
  window of every frame), every frame lands within 1/64 px of the truth, all
  fifteen count, the plans place every frame at its measured position, and
  PSL_8970.CSV records it;
- blank paper: every window flat, nothing counted, the plans are the earlier
  table + median plan;
- no memory for the measurement: the merge still plans as before and the CSV
  says so;
- the unmodified camera NEFs: module equals PC harness (no truth there);
- every case closes every file and frees every byte.
"""
import argparse, hashlib, json, struct, subprocess, time
from pathlib import Path
import numpy as np
from unicorn.arm_const import UC_ARM_REG_R0
import audit_z7_merge16 as m16
import z7_print_synth as ps
from prepare_flash_review import require_private_output

TILES, TOP, LEFT, STEP, W = 12, 2696, 16 + 64, 728, 120
PROBE_TOP, PROBE_ROWS = 2640, 3 * (64 + 12 + 2)
JOB_BYTES = 827400                     # sizeof(struct zlk_job) on the camera
CSV = 'A:' + m16.BS + 'PSL_%04d.CSV' % m16.FIRST
FRAME = struct.Struct('<5i12i12i12B4B')
TOL = 64                               # 1/64 px, Q12


class Overlay(m16.Disk):
    """A camera NEF with bytes [at, at+len(data)) replaced."""
    def __init__(self, path, limit, at, data):
        super().__init__(path, limit); self.at = at; self.data = data

    def read(self, at, n):
        b = bytearray(super().read(at, n)); lo, hi = max(at, self.at), min(at + len(b), self.at + len(self.data))
        if lo < hi: b[lo - at:hi - at] = self.data[lo - self.at:hi - self.at]
        return bytes(b)


class Refuse(m16.Fixture):
    """Heap that refuses the measurement's job buffer."""
    def hook(self, u, a, size, ctx):
        if a == m16.ALLOC and u.reg_read(UC_ARM_REG_R0) == JOB_BYTES + 192:
            self.events.append(('refused', JOB_BYTES)); self.ret(0); return
        super().hook(u, a, size, ctx)


def window_rows(nef, strip):
    with open(nef, 'rb') as f:
        f.seek(strip + TOP * m16.STRIDE); return np.frombuffer(f.read(W * m16.STRIDE), np.uint8).reshape(W, m16.STRIDE).copy()


def overlay_bytes(packed, raws):
    """Packed rows with the windows replaced by raws[t] (W x W raw samples)."""
    rows = ps.unpack(packed[:, :ps.PACKED_W])
    for t, r in enumerate(raws):
        if r is not None: rows[:, LEFT + t * STEP:LEFT + t * STEP + W] = r
    out = packed.copy(); out[:, :ps.PACKED_W] = ps.pack(rows); return out, rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build', type=Path, default=Path('.private/builds/20261204-merge16-lk-01'))
    p.add_argument('--nefs', type=Path, default=Path('.private/photos/20261203-cal02-32set'))
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args(); out = require_private_output(a.output)
    root = Path(__file__).resolve().parents[1]
    raw = (root / '.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    packet = (a.build / 'Z7APP.BIN').read_bytes(); m = json.loads((a.build / 'module.json').read_text())
    out.mkdir(parents=True, exist_ok=False); work = out / 'work'; work.mkdir()
    checks, info = [], {}
    def check(n, ok):
        assert ok, n; checks.append(n); print('PASS', n, flush=True)
    check('packet-matches-module-json', hashlib.sha256(packet).hexdigest() == m['module_sha256'])
    c = m['configuration']
    agree = c.get('merge16_lk_agree', 256); info['agree'] = agree
    tag = '# z7 16-shot automatic placement ' + ('v1' if agree == 256 else 'v2 (agree %d)' % agree) + ':'
    check('configuration-merge16-lk-on-merge16-line', all(c.get(k) for k in ('merge16_lk', 'merge16', 'merge_awake', 'starlight')))
    need = ('z7_pmg_measure', 'z7_pmg_plans16', 'z7_pmg_frames', 'z7_pmg_plans', 'z7_pmg_pos16', 'z7_pmg_keys', 'z7_pmg_count',
            'z7_pmg_measured', 'z7_zlk', 'z7_zlk_used', 'z7_zlk_frames', 'z7_zlk_state', 'z7_zlk_common.0', 'z7_zlk_common.1',
            'z7_zlk_writes', 'z7_zlk_write_errors')
    check('placement-symbols-present', all(n in m['symbols'] for n in need))

    exe = work / 'lk_host.exe'
    subprocess.run(['gcc', '-O2', '-std=c11', '-DZ7_PIXEL_MERGE16=1', '-DZ7_ZLK_AGREE=%d' % agree, '-I', str(root / 'z7-native-modules/plugins'),
                    str(root / 'tools/z7_pixel_merge16_lk_host.c'), '-o', str(exe)], check=True)
    nefs = [a.nefs / ('DSC_%04d.NEF' % (m16.FIRST + k)) for k in range(16)]
    strips = [m16.nef_strip(x) for x in nefs]
    limit = [strips[k] + (PROBE_TOP + PROBE_ROWS + 2) * m16.STRIDE for k in range(16)]
    packed = [window_rows(nefs[k], strips[k]) for k in range(16)]
    tb = ps.table()

    def measure(f, files):
        for k in range(16): f.set('z7_pmg_keys', m16.key(m16.FIRST + k), k)
        f.set('z7_pmg_count', 16); f.files.update(files)
        t0 = time.time(); e = f.call(f.addr('z7_pmg_measure'), f.addr('z7_pmg_frames'), f.addr('z7_pmg_plans')); dt = time.time() - t0
        zl = []
        for k in range(16):
            v = FRAME.unpack(bytes(f.u.mem_read(f.addr('z7_zlk') + FRAME.size * k, FRAME.size)))
            zl.append(dict(dx=v[0], dy=v[1], init=[v[2], v[3]], spread=v[4], tx=list(v[5:17]), ty=list(v[17:29]), ts=list(v[29:41]),
                           valid=v[41], agree=v[42], ok=v[43], ran=v[44]))
        sgn = lambda n: struct.unpack('<i', struct.pack('<I', f.get(n)))[0]
        r = dict(error=e, seconds=round(dt, 1), frames=zl, used=f.get('z7_zlk_used'), counted=f.get('z7_zlk_frames'),
                 state=f.get('z7_zlk_state'), common=[sgn('z7_zlk_common.0'), sgn('z7_zlk_common.1')],
                 measured=f.get('z7_pmg_measured'), writes=f.get('z7_zlk_writes'), write_errors=f.get('z7_zlk_write_errors'),
                 pos=[list(struct.unpack('<2i', bytes(f.u.mem_read(f.addr('z7_pmg_pos16') + 8 * k, 8)))) for k in range(16)],
                 plans=[list(struct.unpack('<4iI', bytes(f.u.mem_read(f.addr('z7_pmg_plans') + 20 * k, 20)))) for k in range(16)],
                 black=[list(struct.unpack('<3I', bytes(f.u.mem_read(f.addr('z7_pmg_frames') + 28 * k + 4, 12)))) for k in range(16)],
                 closed=not f.handles, freed=not f.heap_live, peak=f.heap_peak)
        r['csv'] = bytes(f.files[CSV]).decode('ascii') if CSV in f.files else None
        return r

    def host(rows, black):
        fb = work / 'rows.bin'
        with open(fb, 'wb') as o:
            for k in range(16): o.write(np.array(black[k], '<u4').tobytes()); o.write(rows[k].astype('<u2').tobytes())
        res = json.loads(subprocess.run([str(exe), str(fb)], capture_output=True, text=True, check=True).stdout); fb.unlink(); return res

    def same(r, h):
        keys = ('dx', 'dy', 'init', 'spread', 'valid', 'agree', 'ok', 'ran', 'tx', 'ty', 'ts')
        return all(r['frames'][k][x] == h['frames'][k][x] for k in range(16) for x in keys) and \
            (r['used'], r['counted'], r['common']) == (h['used'], h['counted'], h['common'])

    def common_plans(r):
        """pmg16_plans PMG16_COMMON from the module's single measurements."""
        cm = []
        for i in (0, 1):
            d = sorted([0] + [r['pos'][k][i] - tb[k][i] for k in range(1, 16) if r['measured'] >> k & 1]); cm.append(d[len(d) >> 1])
        return [list(m16.plan16(k, tb[k][0] + cm[0], tb[k][1] + cm[1], 0)[:4]) for k in range(16)]

    def csv_rows(r):
        lines = r['csv'].split('\r\n'); assert lines[-1] == ''
        head = lines[0].split(','); body = [dict(zip(head, l.split(','))) for l in lines[1:17]]
        return head, body, lines[17], lines[18:-1]

    def csv_matches(r):
        head, body, summary, rest = csv_rows(r)
        ok = len(head) == 18 + 2 * TILES and not rest and len(body) == 16
        for k, row in enumerate(body):
            z, pl, h = r['frames'][k], r['plans'][k], (k >> 2) & 3
            ok &= row['frame'] == str(k + 1) and row['file'] == str(m16.FIRST + k)
            ok &= (row['commanded_x'], row['commanded_y']) == (str(256 * tb[k][0]), str(256 * tb[k][1]))
            ok &= (row['start_x'], row['start_y']) == (str(-z['init'][0]), str(-z['init'][1]))
            has = k == 0 or z['valid'] >= 4
            ok &= (row['measured_x'], row['measured_y']) == ((str(-z['dx']), str(-z['dy'])) if has else ('', ''))
            ok &= (row['windows'], row['counted']) == (str(z['valid']), str(z['ok']))
            ok &= (row['diff_x'], row['diff_y']) == ((str(-z['dx'] - 256 * tb[k][0]), str(-z['dy'] - 256 * tb[k][1])) if has else ('', ''))
            ok &= (row['used_x16'], row['used_y16']) == (str(16 * pl[0] + pl[2] - 8 * m16.DX[h]), str(16 * pl[1] + pl[3] - 8 * m16.DY[h]))
            ok &= row['gain'] == str(pl[4])
            ok &= row['status'] == (''.join('OFRMD?'[min(s, 5)] for s in z['ts']) if z['ran'] else '-' * TILES)
            for t in range(TILES):
                v = k and z['ran'] and not z['ts'][t]
                ok &= (row['w%d_x' % (t + 1)], row['w%d_y' % (t + 1)]) == ((str(-z['tx'][t]), str(-z['ty'][t])) if v else ('', ''))
        want = 'counted %d of 15, measurement used %d, common %d %d, state %d, plan error %d' % (
            r['counted'], r['used'], r['common'][0], r['common'][1], r['state'], r['error'])
        return ok and summary.startswith(tag) and summary.endswith(want)

    # ---- Synthetic print at known positions ----
    pages = [ps.Scene(100 + t) for t in range(TILES)]; truth = ps.truths(7); rng = np.random.default_rng(21)
    files, rows = {}, []
    for k in range(16):
        data, rk = overlay_bytes(packed[k], [s.raw(truth[k], rng) for s in pages]); rows.append(rk)
        files[m16.NEF_PATH % (m16.FIRST + k)] = Overlay(nefs[k], limit[k], strips[k] + TOP * m16.STRIDE, data.tobytes())
    f = m16.Fixture(raw, m, packet); r = measure(f, files); h = host(rows, r['black'])
    err = [max(abs(r['frames'][k]['dx'] - round(truth[k][0] * 4096)), abs(r['frames'][k]['dy'] - round(truth[k][1] * 4096))) for k in range(1, 16)]
    info['print'] = dict(r, csv=None, err_q12=err); (out / 'PSL_print.CSV').write_text(r['csv'] or '', newline='')
    print('print', r['error'], r['seconds'], 's, error 1/4096 px', err, flush=True)
    check('print-measure-succeeds-and-black-is-1008', r['error'] == 0 and all(b == [1008, 1008, 1008] for b in r['black']))
    check('print-module-measurement-equals-PC-harness', same(r, h))
    check('print-all-15-frames-counted-and-used', r['used'] == 1 and r['counted'] == 15 and r['state'] == 1)
    check('print-every-frame-within-1/64-px-of-truth', max(err) <= TOL)
    check('print-positions-equal-PC-harness', r['pos'] == h['pos'])
    check('print-plans-place-every-frame-at-its-measured-position',
          [pl[:4] for pl in r['plans']] == [list(m16.plan16(k, *r['pos'][k], 0)[:4]) for k in range(16)])
    check('print-CSV-written-once-and-matches', r['writes'] == 1 and r['write_errors'] == 0 and csv_matches(r))
    check('print-closes-every-file-and-frees-every-byte', r['closed'] and r['freed'])

    # ---- Blank paper: nothing to measure ----
    blank = ps.Scene(None); files, rows = {}, []
    for k in range(16):
        data, rk = overlay_bytes(packed[k], [blank.raw(truth[k], rng) for _ in range(TILES)]); rows.append(rk)
        files[m16.NEF_PATH % (m16.FIRST + k)] = Overlay(nefs[k], limit[k], strips[k] + TOP * m16.STRIDE, data.tobytes())
    f = m16.Fixture(raw, m, packet); r = measure(f, files); h = host(rows, r['black'])
    info['blank'] = dict(r, csv=None)
    check('blank-module-equals-PC-harness-all-windows-flat', same(r, h) and all(s == 1 for z in r['frames'] for s in z['ts']))
    check('blank-nothing-counted-earlier-plan', r['error'] == 0 and r['counted'] == 0 and r['used'] == 0
          and [pl[:4] for pl in r['plans']] == common_plans(r))
    check('blank-CSV-matches', csv_matches(r) and r['writes'] == 1)
    check('blank-closes-every-file-and-frees-every-byte', r['closed'] and r['freed'])

    # ---- No memory for the measurement (camera NEFs as shot) ----
    files = {m16.NEF_PATH % (m16.FIRST + k): m16.Disk(nefs[k], limit[k]) for k in range(16)}
    f = Refuse(raw, m, packet); r = measure(f, files)
    info['no_memory'] = dict(r, csv=None)
    check('no-memory-refused-once-merge-still-plans-as-before', ('refused', JOB_BYTES) in f.events and r['error'] == 0
          and r['state'] == 2 and r['used'] == 0 and not any(z['ran'] for z in r['frames'])
          and [pl[:4] for pl in r['plans']] == common_plans(r))
    check('no-memory-CSV-says-state-2', csv_matches(r) and 'state 2' in r['csv'])
    check('no-memory-closes-every-file-and-frees-every-byte', r['closed'] and r['freed'])

    # ---- Camera NEFs as shot ----
    f = m16.Fixture(raw, m, packet); r = measure(f, files)
    h = host([ps.unpack(packed[k][:, :ps.PACKED_W]) for k in range(16)], r['black'])
    info['camera'] = dict(r, csv=None); (out / 'PSL_camera.CSV').write_text(r['csv'] or '', newline='')
    print('camera NEFs: counted', r['counted'], 'used', r['used'], 'valid', [z['valid'] for z in r['frames']], flush=True)
    check('camera-NEFs-module-equals-PC-harness', r['error'] == 0 and same(r, h) and (not r['used'] or r['pos'] == h['pos']))
    check('camera-NEFs-plans-follow-decision', [pl[:4] for pl in r['plans']] ==
          ([list(m16.plan16(k, *r['pos'][k], 0)[:4]) for k in range(16)] if r['used'] else common_plans(r)))
    check('camera-NEFs-CSV-matches', csv_matches(r))
    check('camera-closes-every-file-and-frees-every-byte', r['closed'] and r['freed'])

    exe.unlink(); work.rmdir()
    (out / 'audit.json').write_text(json.dumps(dict(module_sha256=m['module_sha256'], checks=checks, info=info), indent=1))
    print('ALL PASS', len(checks), flush=True)


if __name__ == '__main__':
    main()
