"""Synthetic checks for the VR write test result decoder and the survey's write records (MIT)."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from decode_z7_vr_survey import RECORD_FORMAT, RECORD_MAGIC, chip_bytes, parse as parse_survey, summary as survey_summary
from decode_z7_vr_write import FORMAT, MAGIC, parse, summary
from test_decode_z7_vr_survey import chip_image, ext_block, record, survey

NIKON = bytes.fromhex('c800640078006400fc08640060f0a2fe')     # chip 0x0058..0x0067
TEST = NIKON[:6] + b'\x32\x00' + NIKON[8:]


def result(stop=1, flags=63, log=((1, 3, 0, 100),), **kw):
    f = dict(magic=MAGIC, version=1, state=4, stop=stop, flags=flags, boot_ms=1000, start_ms=21000, test_ms=21500,
             undo_ms=52500, done_ms=53600, writes=3, write_errors=0, undo_tries=1, hold_checks=15, hold_bad=0,
             a_crc=0x04fa93e9)
    f.update(kw)
    b = bytearray(0x400)
    struct.pack_into(FORMAT, b, 0, *f.values(), NIKON + NIKON + TEST + NIKON, bytes.fromhex('00f1f1001401100112000502'),
                     bytes.fromhex('00f2f200') + bytes(8), len(log), 0, 2, 0)
    for i, e in enumerate(log):
        struct.pack_into('<4I', b, 0xa8 + 16 * i, *e)
    return bytes(b)


def write_record(seq, set_, image, phase):
    ranges = {3: [(0x0000, 0xb00), (0x2000, 0x100)], 4: [(0x58, 16)], 1: [(0, 0x3000)]}[set_]
    data = b''.join(image[a:a + n] for a, n in ranges)
    head = struct.pack(RECORD_FORMAT, RECORD_MAGIC, 5, set_, seq, phase, 0, 1000 * seq, 1000 * seq + 50, 0,
                       0, len(data), len(data), (len(data) + 127) // 128, 5, 1, 240, 1, 0x01830101)
    return head + data


class ResultTests(unittest.TestCase):
    def test_completed(self):
        s = summary(parse(result()))
        self.assertEqual(s['stop_named'], 'completed')
        self.assertEqual(s['flags_named'], ['started', 'no-op checked', 'test value sent', 'test value checked',
                                            'undo checked', 'final dump'])
        self.assertEqual((s['before_0x005e'], s['after_test_0x005e'], s['after_undo_0x005e']), (100, 50, 100))
        self.assertTrue(s['write_entry_ok'] and s['read_entry_ok'])
        self.assertEqual(s['hold_ms'], 31000)
        self.assertEqual(s['log'][0]['event_named'], 'write')

    def test_undo_owed_and_bad_magic(self):
        s = summary(parse(result(stop=14, flags=1 | 2 | 4 | 8)))
        self.assertEqual(s['stop_named'], 'undo still owed')
        self.assertNotIn('undo checked', s['flags_named'])
        with self.assertRaises(ValueError):
            parse(b'\0' * 0x400)
        with self.assertRaises(ValueError):
            parse(result()[:0x3ff])


class SurveyWriteRecordTests(unittest.TestCase):
    def test_sets_3_and_4_decode(self):
        img = bytearray(chip_image()); img[0x58:0x68] = NIKON
        test = bytearray(img); test[0x5e] = 0x32
        recs = [record(0, 1, 1, bytes(img)), write_record(1, 4, bytes(img), 0), write_record(2, 3, bytes(test), 2),
                write_record(3, 1, bytes(img), 9)]
        p = parse_survey(survey(recs, ext=ext_block()))
        self.assertEqual(sorted(p['ranges']), [1, 2, 3, 4])
        self.assertEqual(chip_bytes(p['records'][1], p['ranges'])[0x5e], 100)
        ab = chip_bytes(p['records'][2], p['ranges'])
        self.assertEqual((ab[0x5e], ab[0x20ff], len(ab)), (0x32, img[0x20ff], 0xc00))
        s = survey_summary(p)
        self.assertEqual([r['reason_named'] for r in s['records']], ['boot', 'write-test', 'write-test', 'write-test'])
        self.assertEqual([r['set_named'] for r in s['records'][1:]], ['write-field', 'blocks-a-b', 'full'])

    def test_survey_only_file_has_no_write_sets(self):
        p = parse_survey(survey([record(0, 1, 1, chip_image())], ext=ext_block()))
        self.assertEqual(sorted(p['ranges']), [1, 2])


if __name__ == '__main__':
    unittest.main()
