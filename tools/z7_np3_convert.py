#!/usr/bin/env python3
"""Convert a Nikon Flexible Color picture control (.NP3, version 0310) into a
file the original Z7 can load (version 0300) through
Manage Picture Control > Load/save.

What carries over:
  - the tone curve, byte for byte (custom-curve record, tag 0x0002);
  - sharpening, mid-range sharpening and clarity;
  - overall saturation, rounded to the Z7's whole steps.
What the Z7 cannot do, and is reported as dropped:
  - the eight-colour mixer and the three-way colour grading;
  - tone sliders that are set without a curve (not converted yet).

Layout, from Z7 C 3.80 (see docs in LCD_PIXEL_SHIFT_CAMERA_TEST.md):
"NCP\\0" then records of a big-endian u32 tag, u32 length and the value, ended
by tag 0. Adjustment values are [raw, unit] with value = (raw - 0x80) / unit;
raw 0xff means not used. Records written here follow the order the camera
itself saves them in, and the curve goes last, as the camera's writer puts it.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

MAGIC = b'NCP\0'
BASES = {  # Z7 C 3.80 base Picture Control IDs (table at 0x1154355C)
    'standard': 0x0001, 'neutral': 0x03C2, 'vivid': 0x00C3, 'monochrome': 0x064D,
    'portrait': 0x0486, 'landscape': 0x04C7, 'flat': 0x028E,
}
FLEXIBLE_BASE = 0x0020
CURVE_TAG, CURVE_BYTES = 0x0002, 0x242
# Z7 adjustment ranges, in the file's raw units (value * unit + 0x80).
RANGES = {0x600: (-3, 9, 4), 0x700: (-5, 5, 4), 0x1600: (-5, 5, 4), 0xA00: (-3, 3, 4)}
NAMES = {0x600: 'sharpening', 0x700: 'clarity', 0x1600: 'mid-range sharpening', 0xA00: 'saturation'}


class Np3Error(ValueError):
    pass


def parse(data):
    """Return ([(tag, value)], version) for an NP3 file; strict about framing."""
    if data[:4] != MAGIC:
        raise Np3Error('not an NP3 file (no NCP header)')
    out, o = [], 4
    while True:
        if o + 4 > len(data):
            raise Np3Error('file ends without a terminator')
        (tag,) = struct.unpack_from('>I', data, o)
        if tag == 0:
            break
        if o + 8 > len(data):
            raise Np3Error('record %#x is cut short' % tag)
        (n,) = struct.unpack_from('>I', data, o + 4)
        if o + 8 + n > len(data):
            raise Np3Error('record %#x runs past the end' % tag)
        out.append((tag, data[o + 8:o + 8 + n]))
        o += 8 + n
    recs = dict(out)
    if len(recs) != len(out):
        raise Np3Error('repeated record')
    version = recs.get(0x100, b'')
    if version not in (b'0300', b'0310'):
        raise Np3Error('unsupported version %r' % version)
    return out, version.decode()


def value(raw):
    """Signed adjustment from a [raw, unit] pair, or None when unused (0xff)."""
    if len(raw) != 2:
        raise Np3Error('adjustment of %d bytes' % len(raw))
    if raw[0] == 0xFF:
        return None
    if raw[1] == 0:
        raise Np3Error('adjustment with unit 0')
    return (raw[0] - 0x80) / raw[1]


def neutral_mixer(v):
    return len(v) >= 24 and all(b == 0x80 for b in v[:24])


def neutral_grading(v):
    # Three zones of [hue, hue, chroma, brightness]: chroma and brightness 0x80.
    return len(v) >= 12 and all(v[4 * z + 2] == 0x80 and v[4 * z + 3] == 0x80 for z in range(3))


def encode(tag, v, notes):
    lo, hi, unit = RANGES[tag]
    if v is None:
        v = 0.0
    q = round(v * unit) / unit if tag != 0xA00 else float(round(v))
    c = min(max(q, lo), hi)
    if c != v:
        notes.append('%s %+.2f becomes %+.2f on the Z7' % (NAMES[tag], v, c))
    return bytes([0x80 + int(round(c * unit)), unit])


def convert(data, base='neutral', name=None):
    recs, version = parse(data)
    r = dict(recs)
    notes, dropped = [], []
    src_name = r.get(0x200, b'').split(b'\0')[0].decode('ascii', 'replace')
    name = (name or src_name or 'CONVERTED')[:19]
    if any(not 0x20 <= ord(c) < 0x7F for c in name):
        raise Np3Error('name must be plain printable ASCII')
    curve = r.get(CURVE_TAG)
    if curve is not None and len(curve) != CURVE_BYTES:
        raise Np3Error('curve record is %d bytes, expected %d' % (len(curve), CURVE_BYTES))
    src_base = struct.unpack('>H', r[0x300])[0] if len(r.get(0x300, b'')) == 2 else None
    if version == '0310':
        tone = {t: r.get(t) for t in range(0x1900, 0x1E00, 0x100)}
        for t, v in tone.items():
            if v is None or v == b'\x01\x01' or v[0] == 0x80:
                continue
            dropped.append('tone slider %#x = %+d without a curve (not converted)' % (t, v[0] - 0x80))
        sat_flex = value(r[0x1E00]) if 0x1E00 in r else None
        # Flexible saturation runs -100..+100; the Z7's runs -3..+3.
        saturation = None if sat_flex is None else sat_flex * 3 / 100
        if sat_flex:
            notes.append('saturation %+d (Flexible) is %+.2f on the Z7 scale' % (sat_flex, saturation))
        if 0x1F00 in r and not neutral_mixer(r[0x1F00]):
            dropped.append('colour mixer (the Z7 has no per-colour controls)')
        if 0x2000 in r and not neutral_grading(r[0x2000]):
            dropped.append('colour grading (the Z7 has no per-zone colour controls)')
    else:
        saturation = value(r[0xA00]) if 0xA00 in r else None
    if base not in BASES:
        raise Np3Error('base must be one of: %s' % ', '.join(BASES))
    sharp = value(r[0x600]) if 0x600 in r else None
    clarity = value(r[0x700]) if 0x700 in r else None
    mid = value(r[0x1600]) if 0x1600 in r else None
    unused4 = b'\xff\x04'
    out = [
        (0x100, b'0300'),
        (0x200, name.encode('ascii').ljust(20, b'\0')),
        (0x300, struct.pack('>H', BASES[base])),
        (0x400, b'\0\0'),
        (0x500, b'\xff\x01'),
        (0x600, encode(0x600, sharp, notes)),
        (0x700, encode(0x700, clarity, notes)),
        # Contrast raw 0x01 means "custom curve": the Z7's writer (0x101F19A4)
        # emits the curve record only when contrast holds 1, and the camera
        # ignored a curve without it (seen on the camera, 2026-11-28).
        (0x800, b'\x01\x04' if curve is not None else b'\x80\x04'),
        (0x900, b'\x80\x04'),
        (0xA00, encode(0xA00, saturation, notes)),
        (0xB00, b'\x80\x04'),
        (0xC00, b'\xff\x00'), (0xD00, b'\xff\x00'), (0xE00, unused4),
        (0xF00, b'\xff\x01'), (0x1000, b'\xff\x01'), (0x1100, b'\xff\x01'),
        (0x1200, b'\xff\x01'), (0x1300, b'\xff\x01'),
        (0x1400, b'\xff\x01'),   # quick sharp not used: sharpening is explicit
        (0x1500, b'\xff\x0a'),
        (0x1600, encode(0x1600, mid, notes)),
    ]
    if curve is not None:
        out.append((CURVE_TAG, curve))
    blob = MAGIC + b''.join(struct.pack('>II', t, len(v)) + v for t, v in out) + b'\0' * 4
    report = {'name': name, 'source_version': version, 'source_base': src_base, 'base': base,
              'curve': curve is not None, 'sharpening': sharp, 'clarity': clarity,
              'mid_range_sharpening': mid, 'notes': notes, 'dropped': dropped, 'bytes': len(blob)}
    return blob, report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('inputs', nargs='+', type=Path)
    p.add_argument('--output', type=Path, required=True, help='folder for PICCONnn.NP3 files')
    p.add_argument('--base', default='neutral', choices=sorted(BASES))
    p.add_argument('--first', type=int, default=1, help='first PICCON number (1-99)')
    p.add_argument('--name', help='name shown on the camera (one input only, up to 19 characters)')
    a = p.parse_args(argv)
    if a.name and len(a.inputs) != 1:
        p.error('--name takes a single input')
    if not 1 <= a.first <= 100 - len(a.inputs):
        p.error('PICCON numbers must stay within 01-99')
    a.output.mkdir(parents=True, exist_ok=True)
    reports = []
    for i, src in enumerate(a.inputs):
        blob, rep = convert(src.read_bytes(), base=a.base, name=a.name)
        dst = a.output / ('PICCON%02d.NP3' % (a.first + i))
        if dst.exists():
            p.error('%s exists; pick another --first or folder' % dst)
        dst.write_bytes(blob)
        rep.update(source=src.name, output=dst.name)
        reports.append(rep)
    json.dump(reports, sys.stdout, indent=2)
    print()


if __name__ == '__main__':
    main()
