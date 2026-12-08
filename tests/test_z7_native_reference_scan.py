"""Synthetic Thumb reference decoding; actual stock contract runs are separate."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from audit_z7_manual_lens_metadata import thumb_calls
from audit_splash_image import BASE

class ReferenceScanTests(unittest.TestCase):
    def test_bl_and_unconditional_branch_targets(self):
        # BL +0 and B.W +0: instruction address + 4 is the branch destination.
        for instruction in (bytes.fromhex('00f000f8'),bytes.fromhex('00f000b8')):
            self.assertEqual(thumb_calls(instruction,BASE+4),[hex(BASE)])
            self.assertEqual(thumb_calls(instruction,BASE+8),[])
        self.assertEqual(thumb_calls(bytes(16),BASE+4),[])

if __name__=='__main__':unittest.main()
