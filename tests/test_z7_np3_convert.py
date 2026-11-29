"""Synthetic checks for the Flexible Color to Z7 picture-control converter (MIT)."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from z7_np3_convert import BASES, CURVE_BYTES, Np3Error, convert, parse


def rec(tag, v):
    return struct.pack('>II', tag, len(v)) + v


def flexible(sharp=0x84, clarity=0x7E, mid=0x80, sat=0x87, mixer=None, grading=None, tone=b'\x01\x01', curve=True):
    """A Flexible Color (0310) file laid out like Nikon's."""
    body = [rec(0x100, b'0310'), rec(0x200, b'TestLook'.ljust(20, b'\0')), rec(0x300, b'\x00\x20'),
            rec(0x400, b'\0\0'), rec(0x500, b'\xff\x01'), rec(0x600, bytes([sharp, 4])),
            rec(0x700, bytes([clarity, 4]))]
    body += [rec(t, b'\xff\x04') for t in (0x800, 0x900, 0xA00, 0xB00)]
    body += [rec(0xC00, b'\xff\x00'), rec(0xD00, b'\xff\x00'), rec(0xE00, b'\xff\x04')]
    body += [rec(t, b'\xff\x01') for t in range(0xF00, 0x1500, 0x100)]
    body += [rec(0x1500, b'\xff\x0a'), rec(0x1600, bytes([mid, 4])), rec(0x1700, b'\xff\x04'), rec(0x1800, b'\xff\x04')]
    body += [rec(t, tone) for t in range(0x1900, 0x1E00, 0x100)]
    body += [rec(0x1E00, bytes([sat, 1])),
             rec(0x1F00, mixer if mixer is not None else b'\x80' * 24 + b'\x01\x01\x01\x00'),
             rec(0x2000, grading if grading is not None else b'\x80\x00\x80\x80' * 3 + b'\x01\x01\x01\x00\xb2\x01\x80\x01')]
    if curve:
        samples = struct.pack('>257H', *[min(32767, i * 128) for i in range(257)])
        body.append(rec(0x0002, b'I0\x00\xff\x00\xff\x01\x00\x02\x00\x00\xff\xff'.ljust(64, b'\0') + samples))
    return b'NCP\0' + b''.join(body) + b'\0' * 4


class ConvertTests(unittest.TestCase):
    def test_layout_matches_camera_save_order_with_curve_last(self):
        src = flexible()
        out, rep = convert(src, base='neutral')
        recs, version = parse(out)
        tags = [t for t, _ in recs]
        self.assertEqual(version, '0300')
        self.assertEqual(tags, [0x100, 0x200, 0x300, 0x400, 0x500, 0x600, 0x700, 0x800, 0x900, 0xA00, 0xB00,
                                0xC00, 0xD00, 0xE00, 0xF00, 0x1000, 0x1100, 0x1200, 0x1300, 0x1400, 0x1500, 0x1600, 0x0002])
        # The camera's own writer puts the curve record at offset 244 (0xF4).
        self.assertEqual(struct.unpack_from('>I', out, 244)[0], 0x0002)
        self.assertEqual(len(out), 244 + 8 + CURVE_BYTES + 4)
        self.assertEqual(dict(recs)[0x0002], dict(parse(src)[0])[0x0002])
        self.assertTrue(rep['curve'])

    def test_adjustments_and_base(self):
        out, rep = convert(flexible(sharp=0x83, clarity=0x7D, mid=0x81), base='flat')
        r = dict(parse(out)[0])
        self.assertEqual(r[0x300], struct.pack('>H', BASES['flat']))
        self.assertEqual((r[0x600], r[0x700], r[0x1600]), (b'\x83\x04', b'\x7d\x04', b'\x81\x04'))
        # Contrast 0x01 switches the custom curve on; brightness stays 0.
        self.assertEqual((r[0x800], r[0x900]), (b'\x01\x04', b'\x80\x04'))
        self.assertEqual(rep['sharpening'], 0.75)

    def test_out_of_range_values_are_clamped_and_reported(self):
        out, rep = convert(flexible(sharp=0xC0, clarity=0x40), base='neutral')
        r = dict(parse(out)[0])
        self.assertEqual(r[0x600], bytes([0x80 + 36, 4]))   # +9
        self.assertEqual(r[0x700], bytes([0x80 - 20, 4]))   # -5
        self.assertTrue(any(n.startswith('sharpening +16.00') for n in rep['notes']))
        self.assertTrue(any(n.startswith('clarity -16.00') for n in rep['notes']))

    def test_saturation_scales_to_whole_z7_steps(self):
        self.assertEqual(dict(parse(convert(flexible(sat=0x80 + 50))[0])[0])[0xA00], bytes([0x80 + 8, 4]))   # +1.5 -> +2
        self.assertEqual(dict(parse(convert(flexible(sat=0x80 + 10))[0])[0])[0xA00], b'\x80\x04')

    def test_colour_tools_reported_as_dropped(self):
        _, rep = convert(flexible())
        self.assertEqual(rep['dropped'], [])
        _, rep = convert(flexible(mixer=b'\x90' + b'\x80' * 23 + b'\x01\x01\x01\x00',
                                  grading=b'\x80\x37\x82\x30' + b'\x80\x00\x80\x80' * 2 + b'\x01\x01\x01\x00\x8a\x01\x80\x01'))
        self.assertEqual(len(rep['dropped']), 2)
        _, rep = convert(flexible(tone=b'\x90\x01', curve=False))
        self.assertEqual(len(rep['dropped']), 5)
        self.assertFalse(rep['curve'])

    def test_without_curve_contrast_is_neutral(self):
        r = dict(parse(convert(flexible(curve=False))[0])[0])
        self.assertNotIn(0x0002, r)
        self.assertEqual(r[0x800], b'\x80\x04')

    def test_malformed_inputs_refused(self):
        good = flexible()
        for bad in (b'XCP\0' + good[4:], good[:-4], good[:300], good.replace(b'0310', b'0200', 1)):
            with self.assertRaises(Np3Error):
                convert(bad)
        with self.assertRaises(Np3Error):
            convert(good, name='café')
        with self.assertRaises(Np3Error):
            convert(good, base='auto')

    def test_name_limited_to_19_characters(self):
        _, rep = convert(flexible(), name='A' * 30)
        self.assertEqual(rep['name'], 'A' * 19)


if __name__ == '__main__':
    unittest.main()
