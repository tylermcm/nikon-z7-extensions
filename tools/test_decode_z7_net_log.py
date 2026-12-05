"""MIT. Synthetic decoder tests; no firmware, camera files or card access."""
import struct
import unittest
import zlib
from decode_z7_net_log import decode
from decode_z7_net_observe import ADDRESSES, WIDTHS, TAG


def seal(data):
    struct.pack_into('<I', data, 88, zlib.crc32(data[192:]))
    struct.pack_into('<I', data, 92, 0)
    struct.pack_into('<I', data, 92, zlib.crc32(data[:192]))
    return bytes(data)


def sample(session=1, events=1, changes=None):
    changes = events if changes is None else changes
    data = bytearray(19648)
    h = [0x544e375a, 2, 192, 76, 12, 32, 224, session, events, changes, events,
         min(changes, 32), min(events, 224), 0, 0, 0, 0, 100, 0, 0, 0, TAG, 0, 0]
    struct.pack_into('<48I', data, 0, *(h+list(ADDRESSES)+list(WIDTHS)))
    for seq in range(events):
        row = [seq, session, seq*100, seq*100+2, 100 if seq else 0,
               (1 if seq == 0 else 0) | (2 if seq < changes else 4), 0xfff]
        row += [0, 0, 0, 0, 0, 0x0301a8c0, 0, 0, 6, 1, 2, 1]
        if seq < min(changes, 32):
            struct.pack_into('<19I', data, 192+76*seq, *row)
        struct.pack_into('<19I', data, 192+76*(32+seq % 224), *row)
    return seal(data)


class DecoderTests(unittest.TestCase):
    def mutate(self, offset, value, data=None):
        b = bytearray(data or sample())
        struct.pack_into('<I', b, offset, value)
        return seal(b)

    def test_v1_unchanged(self):
        from decode_z7_net_log import ADDRESSES as old
        h = [0x544e375a, 1, 32, 256, 32]+[0]*9+[6, 0]+list(old)+[1, 1, 1, 1, 1, 4]
        self.assertEqual(decode(struct.pack('<28I', *h)+bytes(8192))['events'], 0)

    def test_metadata_and_latch_limit(self):
        d = decode(sample())
        self.assertEqual(len(d['metadata']), 12)
        self.assertEqual(d['entries'][0]['decoded']['pc_ipv4'], '192.168.1.3')
        self.assertIn('not an auxiliary epoch', d['metadata'][-1]['interpretation'])

    def test_slots(self):
        for slot in range(1, 5):
            self.assertEqual(decode(sample(slot))['slot_filename'], f'Z7N200{slot}.DAT')

    def test_deduplication(self):
        self.assertEqual(decode(sample(events=8))['stored_unique'], 8)

    def test_lost_middle(self):
        d = decode(sample(events=600))
        self.assertEqual(d['dropped'], 344)
        self.assertFalse(d['entries'][32]['adjacent_to_previous'])
        self.assertEqual(d['entries'][-1]['seq'], 599)

    def test_heartbeat_not_a_change(self):
        d = decode(sample(events=3, changes=1))
        self.assertEqual(d['first_stored'], 1)
        self.assertEqual(d['entries'][-1]['flags'], 4)

    def test_wrap_and_gap(self):
        b = bytearray(sample())
        row = [0, 1, 0xfffffff0, 4, 500, 11, 0xfff]+[0]*12
        for i in (0, 32):
            struct.pack_into('<19I', b, 192+76*i, *row)
        r = decode(seal(b))['entries'][0]
        self.assertEqual((r['gap_ms'], r['read_span_ms']), (500, 20))

    def test_truncation(self):
        for n in (0, 4, 8, 191, 19647):
            with self.assertRaises(ValueError):
                decode(sample()[:n])

    def test_crc(self):
        for p in (20, 200, 19647):
            b = bytearray(sample());b[p] ^= 1
            with self.assertRaises(ValueError):
                decode(b)

    def test_invalid_header(self):
        for off, value in ((28, 0), (28, 5), (84, 0), (96, 0), (144, 4), (44, 0), (48, 0), (36, 2)):
            with self.assertRaises(ValueError):
                decode(self.mutate(off, value))

    def test_duplicate_conflict(self):
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            decode(self.mutate(192+76*32+28, 1))

    def test_wrong_session(self):
        with self.assertRaises(ValueError):
            decode(self.mutate(192+4, 2))

    def test_sequence_hole(self):
        with self.assertRaises(ValueError):
            decode(self.mutate(192+76*32, 9))

    def test_invalid_flags(self):
        for flags in (0, 1, 7, 19):
            with self.assertRaises(ValueError):
                decode(self.mutate(192+20, flags))

    def test_invalid_field_width(self):
        with self.assertRaises(ValueError):
            decode(self.mutate(192+28, 256))

    def test_initial_change_must_be_counted(self):
        with self.assertRaises(ValueError):
            decode(sample(events=1, changes=0))

    def test_layout_refusal_without_field_records(self):
        self.assertEqual(decode(self.mutate(80, 1, sample(events=0)))['reason'], 1)

    def test_pinned_changes_can_have_heartbeat_gaps(self):
        b = bytearray(sample(events=3, changes=1))
        struct.pack_into('<I', b, 36, 2)
        struct.pack_into('<I', b, 44, 2)
        struct.pack_into('<I', b, 192+76*34+20, 2)
        b[192+76:192+152] = b[192+76*34:192+76*35]
        self.assertEqual(decode(seal(b))['stored_unique'], 3)


if __name__ == '__main__':
    unittest.main()
