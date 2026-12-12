"""MIT. Execute the actual combined module's f2 hold code in ARM/Unicorn.

Property, file, page-count and mode services are supplied by the existing f9
fixture. Switch words are synthetic. This does not establish physical timing.
Set Z7_F2_MODULE and Z7_F2_STOCK to run against a particular private build.
"""
import json
import os
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from audit_z7_af_on_function import Fixture, SW0, SW1, SW2, AREA, FOCUS
from audit_splash_image import STOCK_SHA
import hashlib

DEFAULTS = 0x00421084
PROPS = (0x1048, 0x104c, 0x1050, 0x1054, 0x1057)
WORDS = (SW0, SW2, SW0, SW2, SW1)
MASKS = (0x4000, 0x4000, 0x200000, 0x8000, 0x2000)


def state(button=0, area=4, kind=1):
    shift = 5 * button
    return (DEFAULTS & ~(31 << shift)) | ((kind | area << 2) << shift)


class AfAreaRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = os.environ.get('Z7_F2_MODULE')
        if not directory:
            raise unittest.SkipTest('Set Z7_F2_MODULE to the --wonderlantern build')
        cls.meta = json.loads((Path(directory) / 'module.json').read_text())
        cls.packet = (Path(directory) / 'Z7APP.BIN').read_bytes()
        cls.raw = Path(os.environ.get('Z7_F2_STOCK', ROOT / '.private/stock-main.bin')).read_bytes()
        assert hashlib.sha256(cls.raw).hexdigest() == STOCK_SHA
        assert hashlib.sha256(cls.packet).hexdigest() == cls.meta['module_sha256']

    def setUp(self):
        self.f = Fixture(self.raw, self.packet, self.meta['symbols'])
        self.f.props.update(dict.fromkeys(PROPS, 0))
        self.f.s('z7_afr_ready', 1)
        self.f.s('z7_afr_state', state())

    def tick(self):
        self.f.run('z7_afr_tick')

    def press(self, button=0):
        self.f.setw(WORDS[button], MASKS[button])
        self.tick()

    def release(self):
        for word in set(WORDS):
            self.f.setw(word, 0)
        self.tick()

    def test_stock_bindings_and_fail_closed(self):
        self.assertEqual(self.f.run('z7_afr_matches'), 0)
        self.f.setw(0x10406238, 0)
        self.assertNotEqual(self.f.run('z7_afr_matches'), 0)

    def test_all_five_buttons_apply_hold_restore(self):
        for button in range(5):
            with self.subTest(button=button):
                self.f.s('z7_afr_state', state(button))
                self.press(button)
                self.assertEqual(self.f.props[AREA], 4)
                sets = len(self.f.sets())
                self.tick()
                self.assertEqual(len(self.f.sets()), sets)
                self.release()
                self.assertEqual(self.f.props[AREA], 3)
                self.assertEqual(self.f.g('z7_afr_held'), 0)

    def test_focus_availability(self):
        for focus, values in ((1, (0, 1, 3, 4, 6)), (2, (1, 2, 3, 4, 6)), (0, ())):
            for row, value in enumerate((0, 1, 2, 3, 4, 6)):
                with self.subTest(focus=focus, area=value):
                    self.f.props.update({FOCUS: focus, AREA: 3})
                    self.f.s('z7_afr_state', state(area=row))
                    self.press()
                    self.assertEqual(self.f.props[AREA], value if value in values else 3)
                    self.release()
                    self.assertEqual(self.f.props[AREA], 3)

    def test_context_and_native_assignment(self):
        for key, value in (('pages', 1), ('movie', 1), ('role', 8), ('not-ready', 0)):
            with self.subTest(context=key):
                self.f.pages = value if key == 'pages' else 0
                self.f.movie = value if key == 'movie' else 0
                self.f.props[PROPS[0]] = value if key == 'role' else 0
                self.f.s('z7_afr_ready', 0 if key == 'not-ready' else 1)
                self.press()
                self.assertEqual(self.f.props[AREA], 3)
                self.release()

    def test_external_area_change_preserved(self):
        self.press()
        self.f.props[AREA] = 6
        self.release()
        self.assertEqual(self.f.props[AREA], 6)

    def test_pixel_shift_activity_blocks_activation(self):
        for name, value in (('z7_pm_running', 1), ('z7_pm_requested', 1),
                            ('z7_pn_full_pending', 1), ('z7_pn_job_active', 1), ('z7_vm_stage', 2)):
            with self.subTest(busy=name):
                self.f.s(name, value)
                self.press()
                self.assertEqual(self.f.props[AREA], 3)
                self.release()
                self.f.s(name, 0)

    def test_f9_stands_aside_for_af_on_area_role(self):
        self.f.s('z7_afr_state', state(button=2))
        self.f.s('z7_afo_mode', 1)
        self.f.s('z7_afo_ready', 1)
        self.f.s('z7_afo_menu', 0)
        self.f.run('z7_afo_down')
        self.assertEqual(self.f.g('z7_afo_why'), 12)
        self.assertEqual(self.f.props[FOCUS], 1)
        self.assertEqual(self.f.sets(), [])

    def test_native_role_change_while_held_restores(self):
        self.press()
        self.f.props[PROPS[0]] = 9
        self.tick()
        self.assertEqual(self.f.props[AREA], 3)
        self.assertEqual(self.f.g('z7_afr_held'), 0)

    def test_second_button_needs_fresh_press(self):
        both = state(button=0)
        both = (both & ~(31 << 5)) | ((1 | 5 << 2) << 5)
        self.f.s('z7_afr_state', both)
        self.press(0)
        self.press(1)
        self.assertEqual(self.f.props[AREA], 4)
        self.f.setw(SW0, 0)
        self.tick()
        self.tick()
        self.assertEqual(self.f.props[AREA], 3)
        self.release()
        self.press(1)
        self.assertEqual(self.f.props[AREA], 6)

    def test_failed_apply_is_not_owned(self):
        self.f.refuse.add(AREA)
        self.press()
        self.assertEqual(self.f.props[AREA], 3)
        self.assertEqual(self.f.g('z7_afr_held'), 0)
        self.f.refuse.clear()
        self.tick()
        self.assertEqual(self.f.props[AREA], 3)
        self.release()
        self.press()
        self.assertEqual(self.f.props[AREA], 4)

    def test_lost_context_restores_and_requires_new_press(self):
        self.press()
        self.f.pages = 1
        self.tick()
        self.assertEqual(self.f.props[AREA], 3)
        self.f.pages = 0
        self.tick()
        self.assertEqual(self.f.props[AREA], 3)
        self.release()
        self.press()
        self.assertEqual(self.f.props[AREA], 4)

    def test_restore_failure_retried_before_next_hold(self):
        self.press()
        self.f.refuse.add(AREA)
        self.release()
        self.assertNotEqual(self.f.g('z7_afr_held'), 0)
        self.f.refuse.clear()
        self.tick()
        self.assertEqual(self.f.props[AREA], 3)
        self.assertEqual(self.f.g('z7_afr_held'), 0)

    def test_unavailable_restore_retains_debt(self):
        self.f.props.update({FOCUS: 2, AREA: 2})
        self.press()
        self.f.props[FOCUS] = 1
        self.release()
        self.assertNotEqual(self.f.g('z7_afr_held'), 0)
        self.f.props[FOCUS] = 2
        self.tick()
        self.assertEqual(self.f.props[AREA], 2)

    def test_plus_af_on_is_not_activated(self):
        self.f.s('z7_afr_state', state(kind=2))
        self.f.props[PROPS[0]] = 8
        self.press()
        self.assertEqual(self.f.props[AREA], 3)

    def test_screenshot_confirmation_preserves_f2_switches_and_release(self):
        if 'z7_shot_input' not in self.meta['symbols']:
            self.skipTest('Screenshot feature absent from this profile')
        for button in (0, 2):
            with self.subTest(button=button):
                self.setUp()
                self.f.s('z7_afr_state', state(button=button))
                self.f.s('z7_ssn_native', 0x1005f756)
                self.f.s('z7_shot_status', 1)
                self.f.s('z7_shot_checked', 1)
                self.f.s('z7_shot_file', 0xa4000000)
                self.f.s('z7_shot_held', 1)
                self.f.s('z7_shot_job', 2)  # Already frozen, waiting for AF-ON.
                self.f.setw(SW0, 0x204000)
                self.f.setw(0xa1f90ab0, 0x200000)
                self.f.run('z7_ssn_input', 0xa1f90aa0, 2, 3, 4)
                self.assertEqual(self.f.g('z7_shot_job'), 3)
                self.assertEqual(self.f.word(SW0), 0x204000)
                self.assertEqual(self.f.word(0xa1f90ab0), 0x200000)
                self.assertEqual(self.f.kinds('native'), [(0xa1f90aa0,)])
                self.tick()
                self.assertEqual(self.f.props[AREA], 4)
                self.release()
                self.assertEqual(self.f.props[AREA], 3)

    def test_unarmed_screenshot_wrapper_preserves_f2_press(self):
        if 'z7_shot_input' not in self.meta['symbols']:
            self.skipTest('Screenshot feature absent from this profile')
        self.f.s('z7_ssn_native', 0x1005f756)
        self.f.setw(SW0, 0x4000)
        self.f.setw(0xa1f90ab0, 0x4000)
        self.f.run('z7_ssn_input', 0xa1f90aa0, 2, 3, 4)
        self.assertEqual(self.f.g('z7_shot_hook_events'), 0)
        self.assertEqual(self.f.word(SW0), 0x4000)
        self.assertEqual(self.f.kinds('native'), [(0xa1f90aa0,)])
        self.tick()
        self.assertEqual(self.f.props[AREA], 4)
        self.release()
        self.assertEqual(self.f.props[AREA], 3)

    def test_reset_during_hold_restores(self):
        self.press()
        self.f.run('z7_afr_reset')
        self.tick()
        self.assertEqual(self.f.props[AREA], 3)
        self.assertEqual(self.f.g('z7_afr_state'), DEFAULTS)

    def test_persistence_missing_good_bad_and_save_retry(self):
        def record(s):
            check = (0x5241375a ^ 0x100 ^ s * 0x9e3779b1 ^ 0x5a5a5a5a) & 0xffffffff
            return struct.pack('<4I', 0x5241375a, 1, s, check)
        for data, expected in ((None, DEFAULTS), (record(state()), state()),
                               (record(state(kind=2)), DEFAULTS), (bytes(16), DEFAULTS)):
            with self.subTest(file=data):
                self.f.s('z7_afr_state', DEFAULTS)
                self.f.file = data
                self.f.run('z7_afr_prepare')
                self.assertEqual(self.f.g('z7_afr_state'), expected)
        self.f.s('z7_afr_state', state())
        self.f.write_fails = 1
        for _ in range(4):
            self.f.run('z7_afr_worker')
        self.assertEqual(self.f.g('z7_afr_errors'), 1)
        for _ in range(6):
            self.f.run('z7_afr_worker')
        self.assertEqual(self.f.written, [record(state())])


if __name__ == '__main__':
    unittest.main()
