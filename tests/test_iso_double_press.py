"""Exact compiled f8 regression tests. Set Z7_ISO_MODULE and Z7_ISO_STOCK.

Z7_ISO_MODULE is an --iso-double-press or --wonderlantern build directory
(Z7APP.BIN, module.json); Z7_ISO_STOCK is exact stock C 3.80 MAIN.
Gesture cases adapted from WonderLantern/wonder-lantern-z7 (MIT), 2f61604,
tests/test_iso_double_click.py. Module artifacts and Nikon firmware stay private.
"""
import json
import os
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from audit_z7_iso_double_press import IsoFixture, AUTO_ISO, ISO_PATH, record, layout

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
        self.assertEqual(self.f.publish(),0)
        self.f.enable();self.f.sample(0,0)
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
    def test_row_after_f7_slot_52(self):
        rows,count=layout(self.meta['configuration'])
        self.assertEqual(self.f.index,rows['f8'])
        controls=self.f.address('slv_controls')
        self.assertEqual(self.f.read(controls+self.f.index*28),52)
        self.assertEqual(self.f.read(controls+self.f.index*28+24),0x1979)   # f7's control id
    def test_menu_value_leaves_display_settings(self):
        before=bytes(self.f.u.mem_read(self.f.address('z7_menu_settings'),44))
        self.f.op('iso_toggle')
        self.assertEqual(self.f.named('z7_iso_on'),0)
        self.assertEqual(before,bytes(self.f.u.mem_read(self.f.address('z7_menu_settings'),44)))
    def test_own_file_restores_on(self):
        self.f.enable(False);self.f.records[ISO_PATH]=record(1);self.f.tick()
        self.assertEqual(self.f.named('z7_iso_on'),1)
    def test_corrupt_file_stays_off(self):
        self.f.enable(False);self.f.records[ISO_PATH]=b'bad';self.f.tick()
        self.assertEqual(self.f.named('z7_iso_on'),0)
    def test_menu_change_saved_after_quiet_ticks(self):
        self.f.enable(False);self.f.tick();self.f.op('iso_toggle');self.f.tick(3)
        self.assertNotIn(ISO_PATH,self.f.records)
        self.f.tick();self.assertEqual(self.f.records.get(ISO_PATH),record(1))
    def test_unpublished_row_stays_inactive(self):
        g=IsoFixture(self.raw,self.packet,self.meta);g.enable();g.sample(0,0)
        g.sample(50,1);g.sample(100,0);g.sample(150,1);g.sample(200,0);g.tick(6)
        self.assertEqual(g.sets,[]);self.assertEqual(g.file_events,[])
if __name__=='__main__':unittest.main()
