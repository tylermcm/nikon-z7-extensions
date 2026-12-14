"""MIT. Regression for silent Keystone displacement wrapping; synthetic code."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'z7-firmware-extensions/src'))
from z30_extensions.assembly import assemble,jump,TARGET_AUDIT


class AssembledTargets(unittest.TestCase):
    def test_original_out_of_range_bl_fails(self):
        for site in (0x1023a0c4,0x1023a120):
            with self.assertRaisesRegex(ValueError,'target mismatch'):
                assemble('bl #0x11fa73fc',site,4)

    def test_numeric_and_forward_internal_targets(self):
        assemble('b next; movs r0,#0; next: cbz r0,done; bl #0x1034866e; done: bx lr',0x1023a0c4,32)
        for r in TARGET_AUDIT:
            self.assertEqual(r['decoded_target'],r['intended_target'])

    def test_far_absolute_at_both_alignments(self):
        for site in (0x1034866c,0x1034866e):
            jump(site,0x11fa73fc,12)
            self.assertEqual(TARGET_AUDIT[-1]['decoded_target'],0x11fa73fc)

    def test_wrapped_cbz_and_b_are_rejected(self):
        for source in ['cbz r0,#0x2000','b #0x5000000','b.w #0x5000000']:
            with self.assertRaises(ValueError):assemble(source,0x1000,4)
