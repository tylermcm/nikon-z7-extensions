"""Reference-calibration record guard (pixel_merge_job.h, z7_pmg_record).

Compiles the real z7_pmg_record() text with the host C compiler against stubs
for the card write and key checks, once as the reference-calibration profile
and once as an ordinary 4/8-shot merge build (control). Checks that in the
calibration profile no group is recorded or saved, so the card's ordinary
Z7PSM.DAT is left alone, while the ordinary build still records 4/8-shot
groups. Host code only: no camera, no module build.
"""
import ctypes
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'z7-native-modules/plugins/pixel_merge_job.h'

HARNESS = r'''
#include <stdint.h>
enum { PMG_IDLE=0, PMG_RUNNING=1, PMG_SAVED=2, PMG_FAILED=3 };
#define Z7_PIXEL_MERGE8 1
#define Z7_PIXEL_MERGE16 0
volatile uint32_t z7_pmg_state, z7_pmg_ready, z7_pmg_loaded, z7_pmg_error, z7_pmg_percent, z7_pmg_count;
uint32_t z7_pmg_keys[32];
struct { uint32_t keys[64]; } z7_vm_log;
int saves, saved_valid;
static uint32_t z7_pmg_key_valid(uint32_t key) { return key != 0; }
static void z7_pmg_save(uint32_t valid) { ++saves; saved_valid = (int)valid; }
%s
void reset(uint32_t state, uint32_t ready) {
    z7_pmg_state = state; z7_pmg_ready = ready; z7_pmg_loaded = 0; z7_pmg_error = 7; z7_pmg_percent = 50;
    saves = 0; saved_valid = -1;
    for (int i = 0; i < 64; ++i) z7_vm_log.keys[i] = 0x1000u + (uint32_t)i;
}
void record(uint32_t shots, uint32_t groups, uint32_t photos) { z7_pmg_record(shots, groups, photos); }
uint32_t ready(void) { return z7_pmg_ready; }
uint32_t loaded(void) { return z7_pmg_loaded; }
uint32_t state(void) { return z7_pmg_state; }
int save_count(void) { return saves; }
'''


def function_text():
    text = SOURCE.read_text(encoding='utf-8')
    start = text.index('static void z7_pmg_record(uint32_t shots,uint32_t groups,uint32_t photos)')
    depth, i = 0, text.index('{', start)
    while True:
        depth += {'{': 1, '}': -1}.get(text[i], 0)
        i += 1
        if depth == 0:
            return text[start:i]


@unittest.skipUnless(shutil.which('cc'), 'needs a host C compiler')
class ReferenceRecordGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.libs = {}
        for name, define in (('reference', '#define Z7_PIXEL_REFERENCE_CALIBRATION 1\n'), ('ordinary', '')):
            c = Path(cls.tmp.name) / f'{name}.c'
            so = Path(cls.tmp.name) / f'{name}.so'
            c.write_text(define + HARNESS % function_text(), encoding='utf-8')
            subprocess.run(['cc', '-std=c11', '-O1', '-shared', '-fPIC', '-o', str(so), str(c)], check=True)
            cls.libs[name] = ctypes.CDLL(str(so))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_guard_is_in_the_source(self):
        body = function_text()
        self.assertIn('#ifdef Z7_PIXEL_REFERENCE_CALIBRATION', body)
        self.assertLess(body.index('Z7_PIXEL_REFERENCE_CALIBRATION'), body.index('z7_pmg_save'))

    def test_ordinary_build_still_records_four_and_eight(self):
        lib = self.libs['ordinary']
        for shots in (4, 8):
            lib.reset(0, 0)
            lib.record(shots, 1, shots)
            self.assertEqual((lib.save_count(), lib.ready()), (1, 1), shots)

    def test_reference_profile_never_records_or_saves(self):
        lib = self.libs['reference']
        for shots in (4, 8, 16, 32):
            for stale_ready in (0, 1):
                lib.reset(2, stale_ready)          # an earlier group loaded and merged
                lib.record(shots, 1, shots)
                self.assertEqual(lib.save_count(), 0, shots)   # Z7PSM.DAT untouched
                self.assertEqual(lib.ready(), 0, shots)        # hidden for this power-on only
                self.assertEqual(lib.loaded(), 1, shots)       # no later reload over it
                self.assertEqual(lib.state(), 2, shots)        # status left to the measurement

    def test_running_merge_is_left_alone(self):
        lib = self.libs['reference']
        lib.reset(1, 1)
        lib.record(4, 1, 4)
        self.assertEqual((lib.save_count(), lib.ready(), lib.state()), (0, 1, 1))


if __name__ == '__main__':
    unittest.main()
