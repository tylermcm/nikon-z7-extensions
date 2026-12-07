r"""Check a Z7 RAW recorder file (A:\Z7RF<log digit><n>.RAW) and turn its frames into 16-bit CFA DNGs (MIT).

File (z7-native-modules/plugins/raw_probe.h, struct z7_rvp_rf_head, little-endian u32 words):
  0x000   header, 4096 bytes: magic "Z7RF" (0x4652375A), version 1, header_bytes 4096, record_bytes 3,641,344,
          w 2070, h 1166, stride 3120, format 2 (packed RAW12), frame_bytes (stride*h = 3,637,920), clip,
          log_index, file_number, sensor_mode, type_word, us (64-bit), ms, geometry control, period_us (the
          arming lower bound of the frame period), the eight PREVIEW bank registers (0x50).
  0x1000 + k*record_bytes: record k, the k-th frame written: h rows of stride bytes exactly as the sensor DMA
          stored them in the bank, then the rest of the record (record_bytes - frame_bytes = 3,424 bytes of the
          bank after the frame: not image data).
The records are frames in the order written, not every frame the camera made: the probe log's FRAME records
(ordinal k) say which records are untrusted (TORN: the bank may have been rewritten during the write; LATE: the
write ended too long after the change to be sure; ENDED: recording had stopped) and where frames are missing.
With --log the matching clip is found in the log (decode_z7_rawprobe.py) by file name, and each BYTES sample the
module read from a bank just before writing it is compared with the same 64 bytes in the file: a match proves the
card got what the sensor wrote.

A last record cut short (recording ended, card pulled) is reported; it is used only if it holds a whole frame.

  python z7_raw_rec_to_dng.py Z7RF01.RAW [--log Z7RVP.DAT] [--out DIR] [--dng] [--png] [--frames 0-9,20]
      [--every N] [--frame-cfa RGGB] [--black 252] [--white 4095] [--identity-matrix] [--no-numpy]

Pixels, CFA, levels and color as z7_raw12_to_dng.py (upstream's unpack order; RGGB at the bank origin, checked
against the camera's MP4 on run 1; black 252; Adobe's Z 7 still matrix, not calibrated for video). Pure Python and
the standard library; numpy speeds up the unpack when importable. For an editable movie (a CinemaDNG sequence on the
MP4's timeline, with its sound) use z7_raw_video_export.py.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import decode_z7_rawprobe as rp  # noqa: E402
import z7_raw12_to_dng as rd  # noqa: E402

RF_MAGIC = rp.ENUMS['RVP_REC_MAGIC']
RF_VERSION = rp.ENUMS['RVP_REC_VERSION']
RF_HEAD_BYTES = rp.ENUMS['RVP_REC_HEAD']
EXPECT = {'w': rp.ENUMS['RVP_REC_W'], 'h': rp.ENUMS['RVP_REC_H'], 'stride': rp.ENUMS['RVP_REC_STRIDE'],
          'record_bytes': rp.ENUMS['RVP_REC_BYTES'], 'format': 2}
PATCH_W, PATCH_H = 256, 128           # center patch for the per-frame levels (pixels)


def parse_head(buf):
    if len(buf) < rp.RF_HEAD.size:
        return None
    return rp.RF_HEAD.unpack(buf)


def check_head(h, file_bytes):
    """(errors, warnings) for a parsed header."""
    err, warn = [], []
    if h['magic'] != RF_MAGIC:
        err.append('magic 0x%08x is not "Z7RF" (0x%08x)' % (h['magic'], RF_MAGIC))
        return err, warn
    if h['version'] != RF_VERSION:
        warn.append('version %d (this tool knows %d)' % (h['version'], RF_VERSION))
    w, hh, st, rb, hb = h['w'], h['h'], h['stride'], h['record_bytes'], h['header_bytes']
    if hb < rp.RF_HEAD.size or hb > file_bytes:
        err.append('header_bytes %d out of range' % hb)
    if w < 2 or w % 2 or hh < 2 or st < w * 3 // 2:
        err.append('geometry %d x %d stride %d cannot be unpacked' % (w, hh, st))
    if h['frame_bytes'] != st * hh:
        warn.append('frame_bytes %d != stride*h %d' % (h['frame_bytes'], st * hh))
    if rb < st * hh:
        err.append('record_bytes %d smaller than a frame (%d)' % (rb, st * hh))
    if h['format'] != 2:
        warn.append('format %d (2 = packed RAW12 expected)' % h['format'])
    for k, v in EXPECT.items():
        if h[k] != v:
            warn.append('%s %d (the recorder writes %d)' % (k, h[k], v))
    if hb != RF_HEAD_BYTES:
        warn.append('header_bytes %d (the recorder writes %d)' % (hb, RF_HEAD_BYTES))
    return err, warn


def records(h, file_bytes):
    """(whole records, bytes of a partial last record)."""
    body = max(0, file_bytes - h['header_bytes'])
    return body // h['record_bytes'], body % h['record_bytes']


def parse_frames(spec, n):
    """'0-9,20' -> sorted ordinals < n."""
    out = set()
    for part in filter(None, (x.strip() for x in spec.split(','))):
        if '-' in part:
            a, b = part.split('-', 1)
            a, b = int(a), int(b)
            if b < a:
                raise ValueError('range %s' % part)
            out.update(range(a, min(b, n - 1) + 1))
        else:
            k = int(part)
            if k < n:
                out.add(k)
    return sorted(out)


def frame_bytes_at(data, h, k):
    off = h['header_bytes'] + k * h['record_bytes']
    return data[off:off + h['stride'] * h['h']]


def patch_stats(frame, h, pattern, white, use_numpy):
    """Levels of a centered PATCH_W x PATCH_H patch (even origin, so the CFA phase is the frame's)."""
    w, hh, st = h['w'], h['h'], h['stride']
    pw, ph = min(PATCH_W, w) & ~1, min(PATCH_H, hh) & ~1
    x0, y0 = ((w - pw) // 2) & ~7, ((hh - ph) // 2) & ~1
    rows = b''.join(frame[(y0 + y) * st + x0 * 3 // 2:(y0 + y) * st + (x0 + pw) * 3 // 2] for y in range(ph))
    px = rd.unpack_raw12(rows, pw, ph, pw * 3 // 2, use_numpy=use_numpy)
    chans, total = rd.channel_stats(px, pw, ph, pattern, white)
    return chans, total


def log_clip(log_path, name):
    """(decoded log, clip summary whose RAW file is name, problems)."""
    r = rp.decode(Path(log_path).read_bytes())
    hits = [c for c in r['clips'] if c.get('raw') and c['raw'].get('file') == name]
    return r, (hits[-1] if hits else None), ([] if len(hits) < 2 else ['%d clips name %s' % (len(hits), name)])


def byte_checks(data, h, checks, n):
    """Compare each BYTES sample with the file: list of (check, 'match'|'MISMATCH'|'beyond the file')."""
    out = []
    for x in checks:
        k = x['ordinal']
        if k >= n or x['offset'] + 64 > h['stride'] * h['h']:
            out.append((x, 'beyond the file'))
            continue
        off = h['header_bytes'] + k * h['record_bytes'] + x['offset']
        out.append((x, 'match' if data[off:off + 64] == bytes(x['data']) else 'MISMATCH'))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('raw', type=Path, help='Z7RFnn.RAW from the RAW recorder')
    ap.add_argument('--log', type=Path, help='the probe log of the same power-on (Z7RVP.DAT or Z7RVPn.DAT)')
    ap.add_argument('--out', type=Path, help='output folder (default: next to the RAW file, named after it)')
    ap.add_argument('--dng', action='store_true', help='write a DNG per selected frame')
    ap.add_argument('--png', action='store_true', help='write a quick-look PNG per selected frame (half size)')
    ap.add_argument('--frames', help='records to write, e.g. 0-9,20 (default: all)')
    ap.add_argument('--every', type=int, default=1, help='of those, every Nth (default 1)')
    ap.add_argument('--frame-cfa', type=str.upper, choices=rd.PATTERNS, default='RGGB',
                    help='CFA pattern at the bank origin (default RGGB)')
    ap.add_argument('--black', type=int, default=rd.DEFAULT_BLACK, help='black level (default 252)')
    ap.add_argument('--white', type=int, default=rd.DEFAULT_WHITE, help='white level (default 4095)')
    ap.add_argument('--identity-matrix', action='store_true', help='write an identity ColorMatrix1')
    ap.add_argument('--json', type=Path, help='write the per-frame results here')
    ap.add_argument('--no-numpy', action='store_true', help='use the pure-Python unpack')
    a = ap.parse_args(argv)
    if not (0 <= a.black < a.white <= 65535):
        ap.error('need 0 <= black < white <= 65535')
    if a.every < 1:
        ap.error('--every must be 1 or more')
    use_numpy = False if a.no_numpy else None
    try:
        data = a.raw.read_bytes()
    except OSError as e:
        print('cannot read %s: %s' % (a.raw, e), file=sys.stderr)
        return 2
    print('Z7 RAW recorder file %s: %d bytes' % (a.raw.name, len(data)))
    h = parse_head(data)
    if h is None:
        print('error: shorter than the header (0x%x bytes)' % rp.RF_HEAD.size, file=sys.stderr)
        return 2
    err, warn = check_head(h, len(data))
    for x in err:
        print('error: ' + x, file=sys.stderr)
    if err:
        return 2
    name = rp.rf_name(h['log_index'], h['file_number'])
    n, part = records(h, len(data))
    fb = h['stride'] * h['h']
    print('  %s on the card; clip %d of log Z7RVP%s.DAT; %d x %d, stride %d, format %d, control %d; sensor mode %d, '
          'type word 0x%08x' % (name, h['clip'], h['log_index'] or '', h['w'], h['h'], h['stride'], h['format'],
                                h['control'], h['sensor_mode'], h['type_word']))
    print('  opened at %d ms (us %d); frame period at least %d us at arming%s' % (
        h['ms'], rp.u64(h['us_lo'], h['us_hi']), h['period_us'],
        ' (%.2f fps or less)' % (1e6 / h['period_us']) if h['period_us'] else ''))
    print('  banks %s' % ' '.join('0x%08x' % b for b in h['banks']))
    print('  %d whole records of %d bytes%s' % (n, h['record_bytes'], '' if not part else
                                                 ', plus %d bytes of a cut record' % part))
    if part >= fb:
        warn.append('the cut last record holds a whole frame: used as record %d' % n)
        n += 1
    elif part:
        warn.append('the cut last record (%d bytes) is skipped' % part)
    if h['reserved0']:
        warn.append('reserved word 0x4c is 0x%08x' % h['reserved0'])
    if any(data[rp.RF_HEAD.size:h['header_bytes']]):
        warn.append('header bytes after 0x%x are not zero' % rp.RF_HEAD.size)
    for x in warn:
        print('  warning: ' + x)

    flags, clip, results = {}, None, {'file': name, 'records': n, 'frames': []}
    if a.log:
        try:
            r, clip, probs = log_clip(a.log, name)
        except OSError as e:
            print('cannot read %s: %s' % (a.log, e), file=sys.stderr)
            return 2
        lf = r['header'].get('file_index')
        print('log %s: file_index %s' % (a.log.name, lf))
        if lf is not None and lf != h['log_index']:
            print('  warning: this RAW file belongs to log index %d, the log is index %d' % (h['log_index'], lf))
        for x in probs:
            print('  warning: ' + x)
        if clip is None:
            print('  no clip in the log opened %s' % name)
        else:
            x = clip['raw']
            print('  clip %d: %d FRAME records, %d trusted, missing %s, flags %s' % (
                clip['clip'], x['frames'], x.get('trusted', 0), x.get('missing', '?'), x.get('flags') or 'none'))
            if x['frames'] != n:
                print('  ! the log has %d FRAME records, the file %d records' % (x['frames'], n))
            for msg in x['problems']:
                print('  ! ' + msg)
            frames = [f for f in r['frames'] if f['clip'] == clip['clip']]
            flags = {f['ordinal']: f for f in frames}
            res = byte_checks(data, h, x.get('byte_checks', []), n)
            bad_t = [c for c, v in res if v == 'MISMATCH' and c['trusted']]
            bad_u = [c for c, v in res if v == 'MISMATCH' and not c['trusted']]
            print('  BYTES checks: %d match, %d mismatch in trusted frames, %d mismatch in untrusted frames, %d beyond '
                  'the file' % (sum(1 for _, v in res if v == 'match'), len(bad_t), len(bad_u),
                                sum(1 for _, v in res if v == 'beyond the file')))
            for c in bad_t[:8]:
                print('    MISMATCH record %d offset %d (row %d, bank %d)' % (c['ordinal'], c['offset'], c['row'],
                                                                             c['bank']))
            results['log'] = {'clip': clip['clip'], 'byte_checks': [{'ordinal': c['ordinal'], 'offset': c['offset'],
                                                                     'trusted': c['trusted'], 'result': v}
                                                                    for c, v in res]}

    pattern = a.frame_cfa
    print('per record: sha1 (first 12), center %dx%d patch mean R/G1/G2/B, max, flags from the log' % (PATCH_W, PATCH_H))
    prev_hash, dup = None, 0
    for k in range(n):
        fr = frame_bytes_at(data, h, k)
        hsh = hashlib.sha1(fr).hexdigest()
        chans, total = patch_stats(fr, h, pattern, a.white, use_numpy)
        f = flags.get(k)
        fl = (','.join(f['flag_names']) or '-') if f else ('no FRAME record' if a.log and clip else '')
        same = hsh == prev_hash
        dup += same
        print('  %5d  %s  %7.1f %7.1f %7.1f %7.1f  max %4d  %s%s' % (
            k, hsh[:12], chans['R']['mean'], chans['G1']['mean'], chans['G2']['mean'], chans['B']['mean'],
            total['max'], fl, '  SAME AS THE RECORD BEFORE' if same else ''))
        results['frames'].append({'record': k, 'sha1': hsh, 'means': {c: round(chans[c]['mean'], 1) for c in chans},
                                  'max': total['max'], 'flags': f['flag_names'] if f else None, 'same_as_prev': same})
        prev_hash = hsh
    if dup:
        print('  %d record(s) identical to the one before (the same bank written twice, or a frozen frame)' % dup)

    if a.dng or a.png:
        sel = parse_frames(a.frames, n) if a.frames else list(range(n))
        sel = sel[::a.every]
        out = a.out or a.raw.with_name(a.raw.stem + '_frames')
        out.mkdir(parents=True, exist_ok=True)
        matrix = rd.IDENTITY_MATRIX if a.identity_matrix else rd.Z7_MATRIX
        for k in sel:
            fr = frame_bytes_at(data, h, k)
            px = rd.unpack_raw12(fr, h['w'], h['h'], h['stride'], use_numpy=use_numpy)
            chans, _ = patch_stats(fr, h, pattern, a.white, use_numpy)
            neutral, _ = rd.gray_world(chans, a.black)
            f = flags.get(k)
            stem = '%s_%06d' % (a.raw.stem, k)
            if a.dng:
                desc = 'Z7 RAW recorder %s record %d, clip %d, %dx%d, CFA %s%s' % (
                    name, k, h['clip'], h['w'], h['h'], pattern,
                    ', flags %s' % (','.join(f['flag_names']) or 'none') if f else '')
                (out / (stem + '.dng')).write_bytes(rd.dng_bytes(px, h['w'], h['h'], pattern, a.black, a.white,
                                                                 matrix, neutral, desc))
            if a.png:
                png, _, _, _ = rd.quicklook(px, h['w'], h['h'], pattern, a.black, a.white, neutral)
                (out / (stem + '.png')).write_bytes(png)
        print('wrote %d record(s) to %s (%s)' % (len(sel), out, ' and '.join(
            x for x, on in (('DNG', a.dng), ('PNG', a.png)) if on)))
    if a.json:
        a.json.write_text(json.dumps(results, indent=1), encoding='utf-8')
        print('JSON: %s' % a.json)
    return 0


if __name__ == '__main__':
    sys.exit(main())
