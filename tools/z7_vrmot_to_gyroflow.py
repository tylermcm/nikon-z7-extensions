r"""Gyroflow IBIS sidecar (.jsonl) for one movie recording in a Z7VRMOT.DAT log (MIT).

UNCALIBRATED. The numbers are Nikon's measured IBIS sensor position from the
original Z7's body-VR history (tools/decode_z7_vrmot.py), with inferred
scales: X 54.4 nm per count, Y 60.4 nm per count (80 / 72 counts per 4.35 um
pixel). Signs against Gyroflow's convention are unconfirmed (--sign-x,
--sign-y; default +1), the roll angle scale is unknown (roll is left out
unless --roll-deg-per-count is given), and the delay from Nikon's request
time to the newest sample is unknown (--latency-us, default 0). Calibrate on
camera before trusting a stabilized result.

Format, followed exactly: the Gyroflow protobuf in its JSONL representation.
  Source: AdrianEddy/telemetry-parser, commit
  0c14d5e45c7514f08167375989d0814d0e7a2bd2 (master, 2026-12-02):
  - src/gyroflow/gyroflow.proto (Main, Header.CameraMetadata/ClipMetadata,
    FrameMetadata, IBISData; file last changed in dcf8bfb6, 2026-05-16),
  - src/gyroflow/proto_json.rs (the JSONL reader: one Main per line, proto3
    canonical JSON, lowerCamelCase names, numbers as JSON numbers),
  - src/gyroflow/binary.rs (parse_messages, process_frame: the reader keeps a
    frame's IBIS samples only when 0 <= t - frame start < 1e6 /
    recordFrameRate, rounds shifts to nm and roll to millidegrees),
  and the format page docs.gyroflow.xyz/app/technical-details/gyroflow-protobuf
  ("8. JSONL"). Consumer checked: gyroflow/gyroflow commit
  f2809fe2f011bcfe95fe8263a6978c61d19693b8 (after v1.7.1),
  src/core/gyro_source/mod.rs and sony.rs (stab_collect).

What is written: line 1 = Main{magicString "GyroflowProtobuf",
protocolVersion 1, header{camera, clip}, frame 1}; then one Main{frame} per
video frame, frameNumber 1..N, startTimestampUs = (N-1) * 1e6 / fps on a
clock whose zero is the recording start, endTimestampUs = start +
--readout-ms, the crop, and the frame's IBISData samples
{sampleTimestampUs, shiftXNm, shiftYNm[, rollAngleDegrees]}. IBISData is
image-content displacement (the negative of the sensor's movement), sensor
axes +X right, +Y down, roll positive counterclockwise seen from the lens.
The log's axis 0 is the chip's -X and axis 1 its -(Y1+Y2)/2, so with the
default signs shiftXNm = axis0 * 54.4 and shiftYNm = axis1 * 60.4.

Time zero: the recording start = the first STATE event of the session with
the recording bit set (bit 5 in version 1 logs, bit 6, the recorder phase
byte, from version 2), or the session start when the session began with
recording already on (then the real start can be up to about 1 s earlier:
the decoder prints the bound), plus --offset-ms (positive: the video starts
later). The frame count is the recording length times --fps unless --frames.

Left out by default: samples with -32768 (invalid), batches flagged
CONTRADICT (--include-contradict) and the first-poll batches of a session,
flagged FIRST (--include-first).

Note: at the commits above, Gyroflow applies IBIS data only through
stab_collect, which returns early unless the same frames carry gyroscope
samples (Header.clip.imuSampleRate and FrameMetadata.imu). This file has no
IMU data (the Z7's gyro is not reachable), so Gyroflow reads it but does not
use the IBIS shifts until gyro data from another source is merged in.

Defaults assume a 3840x2160 movie read from the full 8256-pixel sensor width
(--frame-size, --crop X,Y,W,H in sensor pixels; set them for DX or 1080p).
"""
import argparse
import json
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from decode_z7_vrmot import (B_CONTRADICT, B_FIRST, F_INVALID, X_NM, Y_NM, PIXEL_NM, VrmotError,  # noqa: E402
                             decode)

FORMAT_SOURCE = ('AdrianEddy/telemetry-parser 0c14d5e45c7514f08167375989d0814d0e7a2bd2 src/gyroflow/gyroflow.proto, '
                 'proto_json.rs, binary.rs')
MAGIC_STRING, PROTOCOL_VERSION = 'GyroflowProtobuf', 1
SENSOR_W, SENSOR_H = 8256, 5504
DEFAULT_FRAME = (3840, 2160)
DEFAULT_CROP = (0.0, 430.0, 8256.0, 4644.0)        # full width, 16:9, centered
GYRO_NOTE = ('Gyroflow (telemetry-parser 0c14d5e, gyroflow f2809fe) uses IBIS only together with gyro samples '
             'in the same frames; this file has none.')


def f32(x):
    """x as the reader holds a proto float field."""
    return struct.unpack('<f', struct.pack('<f', x))[0]


def _num(x):
    return round(x, 3)


def select(r, session=None, clip=None):
    """(session dict, clip dict or None, warnings) for --session N or --clip K."""
    warn = []
    if clip is not None:
        if not 1 <= clip <= len(r['clips']):
            raise ValueError('clip %d not in the log (clips: %s)' % (clip, ', '.join(
                '%d (session %d, %.2f s)' % (c['clip'], c['session'], c['duration_s']) for c in r['clips']) or 'none'))
        c = r['clips'][clip - 1]
        return next(s for s in r['sessions'] if s['index'] == c['session']), c, warn
    s = next((s for s in r['sessions'] if s['index'] == session), None)
    if s is None:
        raise ValueError('session %s not in the log (sessions: %s)' % (session, ', '.join(
            str(x['index']) for x in r['sessions']) or 'none'))
    cs = [c for c in r['clips'] if c['session'] == session]
    if not cs:
        warn.append('session %d has no recording: time zero = the session start' % session)
        return s, None, warn
    if len(cs) > 1:
        warn.append('session %d holds %d recordings; using clip %d (use --clip for the others)'
                    % (session, len(cs), cs[0]['clip']))
    return s, cs[0], warn


def convert(r, fps, session=None, clip=None, offset_ms=0.0, sign_x=1, sign_y=1, roll_deg_per_count=None,
            include_first=False, include_contradict=False, frames=None, frame_size=DEFAULT_FRAME, crop=DEFAULT_CROP,
            readout_ms=0.0, source=''):
    """(list of Main messages as dicts, info dict) for one recording of a decoded log."""
    if fps <= 0:
        raise ValueError('--fps must be positive')
    s, c, warn = select(r, session, clip)
    start_us = c['start_us'] if c else s['start_us']
    end_us = c['end_us'] if c else (s['end_us'] if s['end_us'] is not None else start_us)
    zero_us = start_us + offset_ms * 1000.0
    rate = f32(fps)
    interval = 1e6 / rate
    n_frames = frames if frames else max(1, int((end_us - start_us) * rate / 1e6))
    readout_us = readout_ms * 1000.0
    per_frame = [[] for _ in range(n_frames)]
    dropped = dict(invalid=0, contradict=0, first_poll=0, outside=0)
    for x in r['samples']:
        if x['session'] != s['index']:
            continue
        if x['flags'] & F_INVALID:
            dropped['invalid'] += 1
            continue
        if x['flags'] & B_CONTRADICT and not include_contradict:
            dropped['contradict'] += 1
            continue
        if x['flags'] & B_FIRST and not include_first:
            dropped['first_poll'] += 1
            continue
        rel = _num(x['time_us'] - zero_us)
        k = math.floor(rel / interval)
        if rel < k * interval:
            k -= 1
        elif rel >= (k + 1) * interval:
            k += 1
        if not 0 <= k < n_frames:
            dropped['outside'] += 1
            continue
        item = dict(sampleTimestampUs=float(rel), shiftXNm=_num(sign_x * x['a0'] * X_NM),
                    shiftYNm=_num(sign_y * x['a1'] * Y_NM))
        if roll_deg_per_count is not None:
            item['rollAngleDegrees'] = _num(x['a2'] * roll_deg_per_count)
        per_frame[k].append(item)
    note = dict(tool='z7_vrmot_to_gyroflow.py', source_file=source, session=s['index'], clip=c['clip'] if c else None,
                time_zero=c['zero_source'] if c else 'session start', offset_ms=offset_ms,
                latency_us=r['latency_us'], sign_x=sign_x, sign_y=sign_y, roll_deg_per_count=roll_deg_per_count,
                uncalibrated='x %.1f nm/count and y %.1f nm/count inferred; signs unconfirmed; roll scale unknown'
                             % (X_NM, Y_NM), format=FORMAT_SOURCE)
    camera = dict(cameraBrand='Nikon', cameraModel='Z 7', pixelPitchXNm=PIXEL_NM, pixelPitchYNm=PIXEL_NM,
                  sensorPixelWidth=SENSOR_W, sensorPixelHeight=SENSOR_H,
                  additionalData=json.dumps(dict(z7_vrmot=note), separators=(',', ':')))
    clip_md = dict(frameWidth=int(frame_size[0]), frameHeight=int(frame_size[1]), durationUs=n_frames * interval,
                   recordFrameRate=fps, sensorFrameRate=fps, fileFrameRate=fps, pixelAspectRatio=1.0,
                   frameReadoutDirection='TopToBottom')
    if readout_us:
        clip_md['frameReadoutTimeUs'] = readout_us
    lines = []
    for k in range(n_frames):
        start = k * interval
        frame = dict(startTimestampUs=start, endTimestampUs=start + readout_us, frameNumber=k + 1,
                     cropX=float(crop[0]), cropY=float(crop[1]), cropWidth=float(crop[2]), cropHeight=float(crop[3]))
        if per_frame[k]:
            frame['ibis'] = per_frame[k]
        main = dict(magicString=MAGIC_STRING, protocolVersion=PROTOCOL_VERSION)
        if k == 0:
            main['header'] = dict(camera=camera, clip=clip_md)
        main['frame'] = frame
        lines.append(main)
    written = sum(len(f) for f in per_frame)
    info = dict(session=s['index'], clip=c['clip'] if c else None, zero_source=note['time_zero'],
                zero_us=zero_us, duration_s=round((end_us - start_us) / 1e6, 6), frames=n_frames, fps=fps,
                samples=written, frames_without_samples=sum(1 for f in per_frame if not f), dropped=dropped,
                warnings=warn + ([] if c is None or 'zero_uncertainty_ms' not in c else
                                 ['the session began with recording already on: the real start can be up to %.0f ms '
                                  'before time zero (use --offset-ms)' % c['zero_uncertainty_ms']]))
    return lines, info


def write_jsonl(lines, path):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        for m in lines:
            f.write(json.dumps(m, separators=(',', ':'), allow_nan=False) + '\n')


def info_text(info, args_text=''):
    out = ['%s: time zero = %s%s, %.2f s; %d frames at %s fps'
           % ('clip %d (session %d)' % (info['clip'], info['session']) if info['clip'] else 'session %d' % info['session'],
              info['zero_source'], args_text, info['duration_s'], info['frames'], info['fps']),
           'IBIS samples written %d (%.1f per frame), frames without samples %d'
           % (info['samples'], info['samples'] / info['frames'], info['frames_without_samples']),
           'Left out: ' + ', '.join('%s %d' % (k.replace('_', '-'), v) for k, v in info['dropped'].items())]
    out += ['Warning: ' + w for w in info['warnings']]
    out.append('UNCALIBRATED: x %.1f nm/count, y %.1f nm/count (inferred), signs unconfirmed, roll angle scale unknown.'
               % (X_NM, Y_NM))
    out.append('Note: ' + GYRO_NOTE)
    return '\n'.join(out)


def _pair(text, n, kind=float):
    parts = text.replace('x', ',').split(',')
    if len(parts) != n:
        raise argparse.ArgumentTypeError('expected %d numbers' % n)
    return tuple(kind(p) for p in parts)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('input', type=Path, help='Z7VRMOT.DAT (or Z7VRMOTk.DAT)')
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--session', type=int, help='session index as the decoder prints it (0-based)')
    g.add_argument('--clip', type=int, help='movie recording number in the log, 1-based, as the decoder prints it')
    p.add_argument('--fps', type=float, required=True, help='the video frame rate, e.g. 29.97')
    p.add_argument('--out', type=Path, help='output .jsonl (default ./<file stem>-clipK.jsonl or -sessionN.jsonl); '
                   'name it like the video (MyClip.jsonl next to MyClip.MOV) for Gyroflow to load it')
    p.add_argument('--offset-ms', type=float, default=0.0, help='shift time zero later by this much (default 0)')
    p.add_argument('--latency-us', type=int, default=0, help='request time to newest sample (default 0)')
    p.add_argument('--sign-x', type=int, choices=(1, -1), default=1)
    p.add_argument('--sign-y', type=int, choices=(1, -1), default=1)
    p.add_argument('--roll-deg-per-count', type=float, help='roll angle per raw roll count (default: roll left out)')
    p.add_argument('--include-first', action='store_true', help='keep the first-poll (FIRST) batches of the session')
    p.add_argument('--include-contradict', action='store_true', help='keep batches flagged CONTRADICT')
    p.add_argument('--frames', type=int, help='frame count of the video (default: recording length x fps)')
    p.add_argument('--frame-size', type=lambda t: _pair(t, 2, int), default=DEFAULT_FRAME, help='WxH (default 3840x2160)')
    p.add_argument('--crop', type=lambda t: _pair(t, 4), default=DEFAULT_CROP,
                   help='sensor area of the video X,Y,W,H in sensor pixels (default 0,430,8256,4644)')
    p.add_argument('--readout-ms', type=float, default=0.0, help='rolling-shutter readout time (default 0: none)')
    a = p.parse_args(argv)
    try:
        r = decode(a.input.read_bytes(), a.latency_us)
        lines, info = convert(r, a.fps, a.session, a.clip, a.offset_ms, a.sign_x, a.sign_y, a.roll_deg_per_count,
                              a.include_first, a.include_contradict, a.frames, a.frame_size, a.crop, a.readout_ms,
                              a.input.name)
    except (OSError, VrmotError, ValueError) as e:
        print('%s: %s' % (a.input, e), file=sys.stderr)
        return 1
    out = a.out or Path.cwd() / ('%s-%s.jsonl' % (a.input.stem, 'clip%d' % a.clip if a.clip else 'session%d' % a.session))
    write_jsonl(lines, out)
    if r['problems']:
        print('The log has format problems (run tools/decode_z7_vrmot.py): ' + '; '.join(r['problems']))
    print(info_text(info, ' + %g ms' % a.offset_ms if a.offset_ms else ''))
    print('Wrote %s' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
