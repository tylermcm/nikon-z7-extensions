"""Function-to-gate mapping of the scoped gate runner (MIT)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from run_z7_scoped_gates import gates_for


class ScopedGates(unittest.TestCase):
    def test_feature_only_change_runs_its_section(self):
        chosen, _ = gates_for(['z7_pcp_hold', 'z7_pcp_save', 'z7_pre_hook_card'])
        self.assertEqual(set(chosen), {'capture:precap'})

    def test_menu_change_runs_display_and_qemu(self):
        chosen, _ = gates_for(['sm_render', '.Lswitch.table.z7_lcd_release_rows'])
        self.assertEqual(set(chosen), {'display', 'qemu'})

    def test_full_capture_absorbs_sections(self):
        chosen, _ = gates_for(['z7_pn_input_dispatch', 'z7_pcp_hold'])
        self.assertEqual(set(chosen), {'capture:full'})
        self.assertIn('z7_pcp_hold', chosen['capture:full'])

    def test_unknown_function_runs_everything(self):
        chosen, why = gates_for(['brand_new_helper'])
        self.assertEqual(set(chosen), {'capture:full', 'display', 'qemu'})
        self.assertIn('unknown', why['display'])

    def test_no_change_runs_no_feature_gate(self):
        self.assertEqual(gates_for([])[0], {})


if __name__ == '__main__':
    unittest.main()
