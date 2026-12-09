"""Exact compiled f8 regression tests. Set Z7_ISO_MODULE and Z7_ISO_STOCK.

Gesture cases adapted from WonderLantern/wonder-lantern-z7 (MIT), 2f61604,
tests/test_iso_double_click.py. Module artifacts and Nikon firmware stay private.
"""
import json
import os
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from audit_z7_iso_double_press import IsoFixture, AUTO_ISO

@unittest.skipUnless(os.environ.get('Z7_ISO_MODULE') and os.environ.get('Z7_ISO_STOCK'), 'requires private compiled module and stock inputs')
class IsoDoublePressTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder=Path(os.environ['Z7_ISO_MODULE'])
        cls.packet=(folder/'Z7APP.BIN').read_bytes()
        cls.meta=json.loads((folder/'module.json').read_text())
        cls.raw=Path(os.environ['Z7_ISO_STOCK']).read_bytes()
    def setUp(self):
        self.f=IsoFixture(self.raw,self.packet,self.meta)
        self.f.op('z7_iso_menu_publish');self.f.enable();self.f.sample(0,0)
    def tap(self,at,hold=50):
        self.f.sample(at,1);self.f.sample(at+hold,0)
    def test_default_off(self):
        self.f.enable(False);self.tap(50);self.tap(150);self.assertEqual(self.f.sets,[])
    def test_single_press(self):
        self.tap(50);self.assertEqual(self.f.sets,[])
    def test_double_press_on_and_off(self):
        self.tap(50);self.tap(150);self.tap(250);self.tap(350)
        self.assertEqual(self.f.sets,[(0x508,1),(0x508,0)])
    def test_hold_never_repeats(self):
        for t in range(50,1000,50):self.f.sample(t,1)
        self.f.sample(1000,0);self.assertEqual(self.f.sets,[])
    def test_photo_only(self):
        self.f.movie=1;self.tap(50);self.tap(150);self.assertEqual(self.f.sets,[])
    def test_menu_excluded(self):
        self.f.menu=1;self.tap(50);self.tap(150);self.assertEqual(self.f.sets,[])
    def test_dial_cancels(self):
        self.tap(50);self.f.sample(125,0,dial=1);self.tap(150);self.assertEqual(self.f.sets,[])
    def test_other_button_cancels(self):
        self.tap(50);self.f.sample(125,0,other=1);self.tap(150);self.assertEqual(self.f.sets,[])
    def test_disabled_between_taps(self):
        self.tap(50);self.f.enable(False);self.f.sample(125,0);self.f.enable();self.tap(150)
        self.assertEqual(self.f.sets,[])
    def test_unknown_native_value(self):
        self.f.write(AUTO_ISO,2);self.tap(50);self.tap(150);self.assertEqual(self.f.sets,[])
    def test_sampling_gap_cancels(self):
        self.tap(50);self.tap(250);self.assertEqual(self.f.sets,[])
    def test_pair_time_boundary(self):
        self.tap(50)
        for t in (200,300,400):self.f.sample(t,0)
        self.f.sample(450,1);self.f.sample(451,0)
        self.assertEqual(self.f.sets,[]) # second release must be within 350 ms too
if __name__=='__main__':unittest.main()
