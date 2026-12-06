"""Synthetic checks for the VR chip RAM survey decoder (MIT)."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from decode_z7_vr_survey import (HEADER_BYTES, HEADER_FIELDS, MAGIC, RECORD_FORMAT, RECORD_MAGIC, block_check,
                                 chip_bytes, descriptor, diff_ranges, parse, status_name, summary)

FULL = [(0x0000, 0x3000)]
SMALL = [(0x0fe0, 0xc4), (0x1800, 0x98), (0x1900, 0x410), (0x0000, 0xb00), (0x2000, 0x100)]


def chip_image(seed=0):
    b = bytearray((i * 7 + seed) & 255 for i in range(0x3000))
    b[0:4] = b'BVR1'; b[0xaf8:0xb00] = bytes.fromhex('20180725') + b'EMDM'
    b[0x2000:0x2004] = b'BVR1'; b[0x20f8:0x2100] = bytes.fromhex('20170713') + b'EMDM'
    return bytes(b)


def record(seq, reason, set_, image, valid=None, status=0, vr=1, focal=240, lens=1, d2=0x01830101):
    ranges = FULL if set_ == 1 else SMALL
    data = b''.join(image[a:a + n] for a, n in ranges)
    valid = len(data) if valid is None else valid
    data = data[:valid]
    head = struct.pack(RECORD_FORMAT, RECORD_MAGIC, reason, set_, seq, 0, 0, 1000 * seq, 1000 * seq + 400, status,
                       0, valid, valid, (valid + 127) // 128, 7, vr, focal, lens, d2)
    return head + data


def survey(recs, desc=None, **fields):
    data = b''.join(recs)
    h = dict.fromkeys(HEADER_FIELDS, 0)
    h.update(magic=MAGIC, version=1, header_bytes=HEADER_BYTES, record_bytes=64, records=len(recs),
             data_used=len(data), data_size=262144, chunk=128, file_bytes=HEADER_BYTES + len(data), flags=0x13,
             sends=133, completions=133, read_ms_total=266, reads_timed=133)
    h.update(fields)
    head = bytearray(HEADER_BYTES)
    struct.pack_into('<%dI' % len(HEADER_FIELDS), head, 0, *[h[k] for k in HEADER_FIELDS])
    for s, rs in ((1, FULL), (2, SMALL)):
        for k, (a, n) in enumerate(rs):
            struct.pack_into('<HH', head, 0xb0 + (s - 1) * 32 + 4 * k, a, n)
    desc = desc if desc is not None else bytes(range(0x104 - 0x100)) + bytes(0x100)
    head[0x100:0x204] = desc
    head[0x280:0x384] = desc
    return bytes(head) + data


class ParseTests(unittest.TestCase):
    def test_full_and_half_press_records(self):
        img = chip_image()
        p = parse(survey([record(0, 1, 1, img), record(1, 3, 2, img)]))
        self.assertEqual(len(p['records']), 2)
        full = chip_bytes(p['records'][0], p['ranges'])
        self.assertEqual(len(full), 0x3000)
        self.assertEqual(bytes(full[a] for a in range(0x3000)), img)
        small = chip_bytes(p['records'][1], p['ranges'])
        self.assertEqual(len(small), 4460)
        for a, n in SMALL:
            self.assertEqual(bytes(small[x] for x in range(a, a + n)), img[a:a + n])
        self.assertNotIn(0x1000 + 0xc4, small)

    def test_stopped_record_keeps_only_bytes_read(self):
        img = chip_image()
        p = parse(survey([record(0, 3, 2, img, valid=0xc4 + 0x80, status=0x240)]))
        m = chip_bytes(p['records'][0], p['ranges'])
        self.assertEqual(sorted(m)[:3], [0x0fe0, 0x0fe1, 0x0fe2])
        self.assertIn(0x187f, m)
        self.assertNotIn(0x1880, m)
        self.assertNotIn(0x1900, m)
        self.assertEqual(status_name(0x240), 'gated: half-press')

    def test_rejects_bad_files(self):
        img = chip_image()
        good = survey([record(0, 1, 1, img)])
        bad_magic = b'\0' + good[1:]
        self.assertRaises(ValueError, parse, bad_magic)
        self.assertRaises(ValueError, parse, good[:-4])                       # shorter than file_bytes
        self.assertRaises(ValueError, parse, survey([record(0, 1, 1, img)], records=2))
        broken = bytearray(good); struct.pack_into("<I", broken, HEADER_BYTES + 32, 8)   # bytes != valid
        self.assertRaises(ValueError, parse, bytes(broken))
        outside = bytearray(good); struct.pack_into('<HH', outside, 0xb0, 0x2f00, 0x200)
        self.assertRaises(ValueError, parse, bytes(outside))

    def test_descriptor_fields(self):
        desc = bytearray(0x104)
        desc[0xa8:0xb0] = bytes([0x41, 0xf0, 0x0e, 0x00, 1, 2, 3, 4])
        desc[0xe4:0xec] = bytes([0x40, 0xf0, 0x0f, 0x00, 5, 6, 7, 8])
        p = parse(survey([record(0, 1, 1, chip_image())], desc=bytes(desc)))
        d = descriptor(p['desc_first'])
        self.assertEqual((d['write_cmd'], d['write_sub'], d['read_cmd'], d['read_sub']), (0x0e, 0x00, 0x0f, 0x00))
        self.assertIsNone(descriptor(bytes(0x104)))

    def test_diff_and_blocks(self):
        a = chip_image()
        b = bytearray(a); b[0x10:0x13] = b'xyz'; b[0x2050] ^= 1
        p = parse(survey([record(0, 1, 1, a), record(1, 2, 1, bytes(b))]))
        m0, m1 = (chip_bytes(r, p['ranges']) for r in p['records'])
        self.assertEqual(diff_ranges(m0, m1), [(0x10, 0x13), (0x2050, 0x2051)])
        defaults = {'A': a[0:0xb00], 'B': a[0x2000:0x2100]}
        blocks = block_check(m1, defaults)
        self.assertTrue(blocks['A']['signature'] and blocks['B']['signature'])
        self.assertEqual(blocks['A']['differs_from_rom_default'], 3)
        self.assertEqual(blocks['B']['first_differences'], ['0x2050'])
        self.assertEqual(blocks['A']['date'], '20180725')

    def test_summary(self):
        img = chip_image()
        s = summary(parse(survey([record(0, 1, 1, img), record(1, 2, 1, img, vr=2), record(2, 3, 2, img)],
                                 timeouts=1, gate_last=0x48)))
        self.assertEqual([r['reason_named'] for r in s['records']], ['boot', 'vr-mode', 'half-press'])
        self.assertEqual(s['records'][1]['vr_mode_named'], 'Sport')
        self.assertEqual(s['records'][1]['changed_since_previous_same_set'], [])
        self.assertEqual(s['records'][0]['focal_mm'], 24.0)
        self.assertEqual(s['records'][0]['d2_selection'], [1, 1])
        self.assertEqual(s['records'][0]['service_state'], 1)
        self.assertEqual(s['header']['read_ms_mean'], 2.0)
        self.assertEqual(s['header']['gate_last_named'], ['trap', 'half-press'])
        self.assertEqual(s['header']['flags_named'], ['native', 'bound', 'descriptor-copied'])
        self.assertEqual(s['header']['file_name'], 'Z7VRMAP.DAT')
        s3 = summary(parse(survey([record(0, 1, 1, img)], file_index=3, flags=0x17, stop_reason=4)))
        self.assertEqual((s3['header']['file_name'], s3['header']['stop_named']), ('Z7VRMAP3.DAT', 'no free file name'))
        self.assertEqual(status_name(0x102), 'timeout')
        self.assertEqual(status_name(3), 'device status 3')


if __name__ == '__main__':
    unittest.main()
