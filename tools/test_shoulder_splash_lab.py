"""Firmware-free checks for shoulder_splash_lab helpers."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shoulder_splash_lab as lab


class ShoulderSplashLabTest(unittest.TestCase):
    def test_crc16_xmodem_check_value(self):
        self.assertEqual(lab.crc16_xmodem(b'123456789'), 0x31C3)

    def test_wire_frame_round_trip(self):
        payload = bytes([4]) + bytes(range(1, 112))
        frame = lab.wire_frame(payload)
        self.assertEqual(sum(frame) & 255, 255)
        self.assertEqual(lab.parse_wire(frame), payload)

    def test_wire_frame_rejects_bad_checksum(self):
        frame = bytearray(lab.wire_frame(bytes([4]) + bytes(111)))
        frame[255] ^= 1
        with self.assertRaises(ValueError):
            lab.parse_wire(bytes(frame))

    def test_trigger_byte_is_not_a_validated_field(self):
        self.assertNotIn(lab.TRIGGER_OFFSET, lab.FIELDS)
        self.assertEqual(len(lab.FIELDS), 62)  # 65 checks less the tag and two always-true slots (0x08, 0x5E)

    def test_default_bitmap_geometry(self):
        bitmap = lab.splash_bitmap()
        self.assertEqual(len(bitmap), 1536)
        self.assertTrue(any(bitmap))


if __name__ == '__main__':
    unittest.main()
