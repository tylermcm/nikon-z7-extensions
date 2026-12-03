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

    def test_version_5_admission_record(self):
        head = struct.pack('<15I', 0x5043375A, 5, 32, 96, 8, 16 << 20, 1, 1, 0, 0, 1, 0, 0, 0, 0)
        generations = bytearray(16 * 96)
        struct.pack_into('<24I', generations, 96, 1, 100, 0x1c, *([0] * 13), 0, 1, 2, 0, 1, 1, 0, 0)
        data = head + generations + bytes(64 * 32 + 64)
        d = decode(data)
        g = d['generations'][0]
        self.assertEqual(g['admission'], dict(capture_state=0, body_input=1, af_mask=2, input_flag=0, release_ready=1))
        self.assertEqual(g['bypass_target'], 'body_input')
        self.assertEqual((g['af_raw'], g['af_allowed'], g['prepare'], g['result']), (1, 0, 0, 0x1c))
        with self.assertRaises(ValueError):
            decode(data[:-4])

    def test_version_6_owned_input_record(self):
        head = struct.pack('<15I', 0x5043375A, 6, 32, 96, 8, 16 << 20, 1, 1, 0, 0, 0, 0, 0, 0, 0)
        generations = bytearray(16 * 96)
        struct.pack_into('<24I', generations, 96, 1, 100, *([0] * 14), 0, 0, 0, 0, 1, 1, 1, 1)
        data = head + generations + bytes(64 * 32 + 64) + struct.pack('<4I', 1, 1, 0, 0)
        d = decode(data)
        self.assertEqual(d['header']['input'], dict(half_downs=1, half_ups=1, release_pending=0, early_fulls=0))
        self.assertEqual(d['generations'][0]['half_owned'], 1)
        self.assertNotIn('af_allowed', d['generations'][0])
        with self.assertRaises(ValueError):
            decode(data[:-4])

    def test_version_7_half_press_diagnostics(self):
        head = struct.pack('<15I', 0x5043375A, 7, 32, 96, 8, 16 << 20, 1, 0, 0, 0, 0, 0, 0, 0, 0)
        tail = bytes(48) + struct.pack('<4I', 28, 5, 3, 0xB5F00000) + struct.pack('<4I', 0, 0, 0, 0)
        tail += struct.pack('<4I', 1, 40, 2, 1)
        halves = struct.pack('<8I', 1, 1000, (1 << 28) | (1 << 15) | (1 << 16), 0x20000000, 1, 4, 1 | (2 << 8), 1)
        halves += struct.pack('<8I', 2, 1500, 2 << 28 | 1, 0, 1, 4, 1 | (2 << 8), 1)
        tail += halves + bytes(14 * 32)
        d = decode(head + bytes(16 * 96) + bytes(64 * 32) + tail)
        h = d['header']
        self.assertEqual(h['hook'], dict(input_ready=1, dispatches=40, half_seen=2, idle_entries=1))
        self.assertEqual([e['kind'] for e in h['halves']], ['half-down', 'half-up'])
        self.assertEqual(h['halves'][0]['why_text'], ['body input a238c22c set', 'input busy a238c284 set'])
        self.assertEqual((h['halves'][0]['state'], h['halves'][0]['window']), (1, 2))
        with self.assertRaises(ValueError):
            decode(head + bytes(16 * 96) + bytes(64 * 32) + tail[:80])

    def test_version_8_burst_record(self):
        head = struct.pack('<15I', 0x5043375A, 8, 32, 96, 8, 16 << 20, 1, 1, 0, 3, 0, 0, 0, 0, 0)
        gen = struct.pack('<24I', 1, 100, 0, *([0] * 21))
        tail = bytes(48) + struct.pack('<4I', 28, 5, 3, 0xB5F00000) + bytes(16) + struct.pack('<4I', 1, 9, 0, 1)
        tail += bytes(16 * 32)
        burst = [bytes(32)] * 16
        burst[1] = struct.pack('<8I', 5, 3, 5, 1, 3, 1 << 23, 23, 1 | 12 << 24)
        d = decode(head + gen + bytes(15 * 96) + bytes(64 * 32) + tail + b''.join(burst))
        b = d['header']['burst'][1]
        self.assertEqual((b['big_start'], b['big_leased'], b['big_end'], b['attempts'], b['first_why']), (5, 3, 5, 3, 23))
        with self.assertRaises(ValueError):
            decode(head + gen + bytes(15 * 96) + bytes(64 * 32) + tail)

    def test_version_9_burst_record(self):
        head = struct.pack('<15I', 0x5043375A, 9, 32, 96, 5, 16 << 20, 1, 1, 0, 3, 0, 0, 0, 0, 0)
        gen = struct.pack('<24I', 1, 100, 0, *([0] * 21))
        tail = bytes(48) + struct.pack('<4I', 28, 5, 3, 0xB5F00000) + bytes(16) + struct.pack('<4I', 1, 9, 0, 1)
        tail += bytes(16 * 32)
        burst = [bytes(64)] * 16
        burst[1] = struct.pack('<16I', 3, 3, 0, 4, 0, 0, 0, 0, 1, 0xa1f1e000, 0, 0, 0, 0xa1f1e000, 2, 0)
        d = decode(head + gen + bytes(15 * 96) + bytes(64 * 32) + tail + b''.join(burst))
        b = d['header']['burst'][1]
        self.assertEqual((b['big_start'], b['big_end'], b['attempts'], b['pool_start'][0], b['pool_end'][2]), (3, 3, 4, 1, 2))
        with self.assertRaises(ValueError):
            decode(head + gen + bytes(15 * 96) + bytes(64 * 32) + tail + b''.join(burst)[:-64])

    def test_rejects_other_files(self):
        with self.assertRaises(ValueError):
            decode(b'\0' * 60)


if __name__ == '__main__':
    unittest.main()
