"""Trap logger backward compatibility and fire-trailer validation (MIT)."""
import struct,unittest
from decode_z7_trap_log import decode
def legacy():
    b=bytearray(41432);struct.pack_into('<22I',b,0,0x4c54375a,1,88,68,*([0]*18));return b
def fire(count=1):
    b=legacy()+bytearray(16960)
    struct.pack_into('<16I',b,41432,0x4654375a,1,16960,132,count,min(count,128),1,1,0,0,1,1,0,200,1500,0)
    for i in range(min(count,128)):
        seq=i if count<=128 or i<16 else count-112+i-16
        struct.pack_into('<33I',b,41496+i*132,seq,4,100,7,120,3,0,0,0,0,0,0,0,*([0]*20))
    return b
def fire2(count=1,version=2,parts=0):
    b=legacy()+bytearray(17472)
    struct.pack_into('<16I',b,41432,0x4654375a,version,17472,136,count,min(count,128),1,1,0,0,1,1,1,200,1500,parts)
    for i in range(min(count,128)):
        seq=i if count<=128 or i<16 else count-112+i-16
        struct.pack_into('<34I',b,41496+i*136,seq,4,100,7,120,3,0,0,0,0,0,0,0,*([0]*18),1<<9,1,1)
    return b
def fire4(stage=3,version=4):
    b=legacy()+bytearray(17600)
    struct.pack_into('<16I',b,41432,0x4654375a,version,17600,136,1,1,1,1,1,0,1,1,1,200,1500,0x7ff)
    struct.pack_into('<34I',b,41496,0,4,100,7,120,0,120,0,0,0,0,0,0,*([0]*18),0,1,40)
    w=[0]*32;w[0]=stage;w[7]=0b10001;w[13]=1<<6|1<<3;w[16]=1;w[29]=0x10062a37
    struct.pack_into('<32I',b,41432+17472,*w)
    return b
class DecoderTests(unittest.TestCase):
    def test_fire_v5_release_gate_names(self):
        g5=decode(fire4(version=5))['fire'];g4=decode(fire4())['fire']
        self.assertEqual(g5['version'],5);self.assertIn('diag',g5)
        self.assertIn('release_continuous',g5['attempts'][0]['gates']);self.assertIn('self_timer',g5['attempts'][0]['gates'])
        self.assertIn('release_0x209',g4['attempts'][0]['gates']);self.assertIn('prop_0x008',g4['attempts'][0]['gates'])
    def test_fire_v4_diag(self):
        d=decode(fire4())['fire'];g=d['diag']
        self.assertEqual(d['version'],4);self.assertEqual(g['stage_name'],'calling Nikon full-down')
        self.assertEqual((g['down_calls'],g['down_returns']),(1,0));self.assertEqual(g['slot1'],'0x10062a37')
        self.assertEqual(g['af_skip_reasons'],['not armed','half-press already used'])
        self.assertEqual(g['save_why_reasons'],['AF busy','pack refused'])
        self.assertEqual(d['attempts'][0]['result_name'],'down attempted')
        self.assertNotIn('diag',decode(fire2(version=3))['fire'])
    def test_v4_needs_diag_block(self):
        with self.assertRaises(ValueError):decode(fire2(version=4))
    def test_fire_v2(self):
        d=decode(fire2())['fire'];a=d['attempts'][0]
        self.assertEqual(d['version'],2);self.assertTrue(d['conditions_bound'])
        self.assertEqual(a['gates']['native_conditions'],1<<9);self.assertEqual(a['gates']['shutter_display'],1)
    def test_ring_v2(self):
        s=[r['seq'] for r in decode(fire2(200))['fire']['attempts']]
        self.assertEqual(s,list(range(16))+list(range(88,200)))
    def test_fire_v3_ready_parts(self):
        d=decode(fire2(version=3,parts=0x7ff^(1<<7)|(5<<16)))['fire']
        self.assertEqual(d['version'],3);self.assertEqual(d['alarm_id'],5)
        self.assertFalse(d['ready_parts']['slot1_full_down']);self.assertTrue(d['ready_parts']['alarm'])
        self.assertNotIn('ready_parts',decode(fire2())['fire'])
    def test_v2_record_size(self):
        b=fire2();struct.pack_into('<I',b,41444,132)
        with self.assertRaises(ValueError):decode(b)
    def test_legacy(self):self.assertNotIn('fire',decode(legacy()))
    def test_dry(self):
        b=legacy()+bytearray(12832);struct.pack_into('<8I',b,41432,0x4454375a,1,12832,100,0,0,0,0)
        self.assertEqual(decode(b)['dry']['stored'],0)
    def test_fire(self):
        d=decode(fire())['fire'];self.assertEqual(d['attempts'][0]['report_age_ms'],20)
        self.assertEqual(d['hold_ms'],200);self.assertFalse(d['native_job_proof'])
    def test_ring(self):
        s=[r['seq'] for r in decode(fire(200))['fire']['attempts']]
        self.assertEqual(s,list(range(16))+list(range(88,200)))
    def test_truncated(self):
        with self.assertRaises(ValueError):decode(fire()[:-1])
    def test_version(self):
        b=fire();struct.pack_into('<I',b,41436,4)
        with self.assertRaises(ValueError):decode(b)
    def test_record_size(self):
        b=fire();struct.pack_into('<I',b,41444,128)
        with self.assertRaises(ValueError):decode(b)
    def test_bad_count(self):
        b=fire();struct.pack_into('<I',b,41452,0)
        with self.assertRaises(ValueError):decode(b)
    def test_late_still_is_labeled(self):
        self.assertIn('not exposure-start',decode(fire())['fire']['acceptance_kind'])
if __name__=='__main__':unittest.main()
