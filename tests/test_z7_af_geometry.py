"""Custom wide-area geometry model (tools/z7_af_geometry.py). Synthetic rows only:
no Nikon table bytes are embedded; the module audit checks the real ones."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import z7_af_geometry as G


def row(x0, y0, box_w, box_h, step_x, step_y, n_x, n_y, slack=(0, 0)):
    x1 = x0 + (n_x - 1) * step_x + box_w + slack[0]
    y1 = y0 + (n_y - 1) * step_y + box_h + slack[1]
    return (x0, y0, x1, y1, box_w, box_h, 16, 16, step_x, step_y, n_x, 0, n_y, 0)


SAMPLES = [row(800, 520, 2240, 1500, 740, 490, 7, 7), row(1350, 890, 3340, 2250, 1100, 740, 3, 3, (1, 2)),
           row(2260, 530, 2240, 1500, 740, 490, 3, 7), row(800, 1020, 2240, 1500, 740, 490, 7, 5, (2, 1))]


class Geometry(unittest.TestCase):
    def test_nikon_preset_is_identity(self):
        for r in SAMPLES:
            self.assertEqual(G.custom_row(r, 100, 100), r)

    def test_empty_row_stays_empty(self):
        self.assertEqual(G.custom_row((0,) * 14, 150, 50), (0,) * 14)

    def test_presets_follow_row_rule_and_stay_in_range(self):
        for r in SAMPLES:
            for w, h in G.PRESETS[1:]:
                c = G.custom_row(r, w, h)
                self.assertEqual(G.slack(c), (0, 0))
                self.assertTrue(G.nikon_accepts(c))
                self.assertTrue(r[0] <= c[0] and c[2] <= r[2] and r[1] <= c[1] and c[3] <= r[3])
                self.assertGreaterEqual(c[10], 1)
                self.assertGreaterEqual(c[12], 1)
                self.assertEqual(c[4] % 2, 0)
                self.assertEqual(c[5] % 2, 0)
                self.assertEqual((c[6], c[7], c[11], c[13]), (16, 16, 0, 0))

    def test_box_scales_with_preset(self):
        r = SAMPLES[0]
        small, large = G.custom_row(r, 67, 67), G.custom_row(r, 150, 150)
        self.assertLess(small[4], r[4])
        self.assertGreater(large[4], r[4])
        wide, tall = G.custom_row(r, 150, 50), G.custom_row(r, 50, 150)
        self.assertGreater(wide[4], wide[5] * 3)
        self.assertGreater(tall[5], tall[4])

    def test_step_keeps_ratio(self):
        r = SAMPLES[0]
        c = G.custom_row(r, 150, 150)
        self.assertAlmostEqual(c[8] / c[4], r[8] / r[4], places=2)

    def test_box_clamped_to_range(self):
        r = SAMPLES[1]
        c = G.custom_row(r, 300, 300)
        self.assertEqual((c[10], c[12]), (1, 1))
        self.assertTrue(G.nikon_accepts(c))  # a single position still needs a nonzero step
        self.assertLessEqual(c[4], r[2] - r[0])

    def test_custom_rows_touches_only_wide_l(self):
        rows = [row(100 + i, 100, 300, 300, 100, 100, 5, 5) for i in range(G.ROWS)]
        out = G.custom_rows(rows, 2)
        for i in range(G.ROWS):
            if G.WIDE_L * G.GROUP <= i < (G.WIDE_L + 1) * G.GROUP:
                self.assertNotEqual(out[i], rows[i])
            else:
                self.assertEqual(out[i], rows[i])

    def test_rom_rows_decoding(self):
        rows = [row(10 * i, 20, 64, 64, 32, 32, 2, 2) for i in range(G.ROWS)]
        raw = b'\0' * (G.ROWS_A - G.BASE) + G.pack(rows)
        self.assertEqual(G.rom_rows(raw), rows)
        self.assertEqual(len(G.pack(rows)), G.ROWS * G.ROW)
        self.assertEqual(struct.calcsize('<14H'), G.ROW)


if __name__ == '__main__':
    unittest.main()
