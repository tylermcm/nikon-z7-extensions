"""Synthetic checks for the Z7PCAP.DAT decoder (JPEG pre-capture v1) (MIT)."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from decode_z7_precap_run import decode


def dcf(n, folder=114, kind=0):
    return (((folder << 14) | n) << 5) | kind


def log(frames, gens):
    head = struct.pack('<15I', 0x5043375A, 1, 32, 56, 8, 16 << 20, 1, len(gens), len(frames), 1, 0, 3, 0x04100038, 0, len(frames))
    g = bytearray(16 * 56)
    for x in gens:
        struct.pack_into('<14I', g, (x[0] % 16) * 56, *x)
    f = bytearray(64 * 32)
    for seq, x in enumerate(frames):
        struct.pack_into('<8I', f, (seq % 64) * 32, *x)
    return head + bytes(g) + bytes(f)


class PrecapRunLog(unittest.TestCase):
    def test_generation_and_frames(self):
        frames = [(1, 100, dcf(201), 9000, 0, 40, 4, 0), (1, 500, dcf(202), 9100, 1, 41, 2, 1), (1, 900, dcf(203), 9200, 2, 42, 2, 0x12)]
        gens = [(1, 50, 0, 950, 1200, 2400, 3, 1, 2, 0, dcf(201), dcf(203), 500, 0)]
        d = decode(log(frames, gens))
        self.assertEqual(d['header']['slots'], 8)
        self.assertEqual(d['generations'][0]['press_after_start_ms'], 900)
        self.assertEqual([f['number'] for f in d['frames']], [201, 202, 203])
        self.assertEqual([f['state_text'] for f in d['frames']], ['dropped', 'saved', 'saved'])
        self.assertEqual(d['frames'][1]['path'], 'Nikon path')
        self.assertEqual(d['frames'][2]['path'], 'A:\PC_nnnn.JPG')
        self.assertEqual(d['frames'][2]['write_error'], 1)

    def test_ring_keeps_latest_64(self):
        frames = [(1, i, dcf(i + 1), 1, i % 8, 1, 4, 0) for i in range(70)]
        d = decode(log(frames, [(1, 0, 0, 0, 0, 0, 70, 0, 0, 0, dcf(1), dcf(70), 300, 0)]))
        self.assertEqual([f['seq'] for f in d['frames']], list(range(6, 70)))
        self.assertEqual(d['frames'][0]['number'], 7)

    def test_version_2_bookkeeping(self):
        head = struct.pack('<15I', 0x5043375A, 2, 32, 64, 8, 16 << 20, 1, 1, 3, 0, 0, 0, 0, 0, 3)
        g = bytearray(16 * 64)
        struct.pack_into('<16I', g, 64, 1, 0, 0, 950, 1200, 2400, 3, 0, 1, 0, dcf(201), dcf(203), 300, 0, 2, 1)
        f = bytearray(64 * 32)
        for k, (n, state, save) in enumerate(((201, 4, 0x1000), (202, 4, 0x1000), (203, 2, 0x101))):
            struct.pack_into('<8I', f, k * 32, 1, k, dcf(n), 1, k, 1, state, save)
        d = decode(head + bytes(g) + bytes(f))
        self.assertEqual((d['generations'][0]['rolled_back'], d['generations'][0]['refreshed']), (2, 1))
        self.assertEqual([x['rolled_back'] for x in d['frames']], [True, True, False])
        self.assertEqual(d['frames'][2]['metadata'], 'refreshed')
        self.assertEqual(d['frames'][2]['path'], 'Nikon path')

    def test_version_4_pool_record(self):
        head = struct.pack('<15I', 0x5043375A, 4, 32, 64, 8, 16 << 20, 1, 0, 0, 0, 0, 0, 0, 0, 0)
        tail = struct.pack('<12I', 16, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0) + struct.pack('<4I', 28, 5, 3, 0xB5F00000)
        d = decode(head + bytes(16 * 64) + bytes(64 * 32) + tail)
        self.assertEqual(d['header']['pool'], dict(free_16mb=28, free_87mb_before=5, free_87mb_after=3, base=0xB5F00000))
        self.assertEqual(d['header']['heap_probe'], [dict(slot_mb=16, blocks=8)])
        with self.assertRaises(ValueError):
            decode(head + bytes(16 * 64) + bytes(64 * 32) + tail[:48])

    def test_rejects_other_files(self):
        with self.assertRaises(ValueError):
            decode(b'\0' * 60)


if __name__ == '__main__':
    unittest.main()
