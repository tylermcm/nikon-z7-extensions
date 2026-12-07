"""Exercise occupied native text slots on the actual compiled custom menu (MIT).

Filesystem, widget painting and timing are supplied by NikonUnit. This checks
the menu callbacks and shared text registry, not camera pixels or hardware.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from audit_z7_pixel_nikon import NikonUnit, snapshot
from audit_z7_lcd_shutter_sound import WAV, wav
from audit_z7_lcd_grid_persistence import NEW, OBJECT, v3record
from audit_z7_settings_files import PATHS
from audit_z7_vr_move import SLOT, BUSY
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output

REGISTRY = 0xa2019e78


class LabelFixture(NikonUnit):
    def hook(self, u, address, size, context):
        if getattr(self, 'paint_boundary', False):
            if address == ((self.base + self.symbols['before']) & ~1):
                self.ret(0)
                return
            if address == 0x103faebe:
                self.ret(self.test_header)
                return
        super().hook(u, address, size, context)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('host', 'module', 'output'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--expect-bug', action='store_true', help='Verify the release reproduces the reported failure')
    a = p.parse_args()
    out = require_private_output(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    h = json.loads((a.host / 'module-host.emulator.json').read_text())
    m = json.loads((a.module / 'module.json').read_text())
    raw = (a.host / 'module-host.emulator.main.bin').read_bytes()
    packet = (a.module / 'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == h['main_payload_sha256']
    assert hashlib.sha256(packet).hexdigest() == m['module_sha256']
    LabelFixture.sound_files = {WAV: wav([0] * 4800)}
    f = LabelFixture(raw, h, packet, {NEW[0]: v3record((3, 15, 1, 0, 5, 0, 127, 7, 0, 127, 4), 0)},
                  no_press=True, post_capture_loss=True)
    f.u.mem_write(0xa238c1b4, struct.pack('<I', 0x1005f757))
    f.u.mem_write(0xa238c140, struct.pack('<4I', *f.shutter_callbacks()))
    f.file_paths = PATHS + NEW
    f.u.mem_write(SLOT, bytes(4)); f.u.mem_write(BUSY, bytes(4))

    def native_labels():
        for slot, text in [(230, 'or your creative intent.\nEach Picture Control'), (239, '0.0')]:
            record = REGISTRY + slot * 12
            buffer = f.read(record + 4)
            f.u.mem_write(buffer, text.encode() + b'\0')
            f.write(record, len(text)); f.write(record + 8, 0)
    native_labels()
    assert f.call(h['symbols']['z7_module_load_once'], STATE) == 8
    f.base = f.words()[12]; f.symbols = m['symbols']; f.setword(40, 8)
    f.reply_addr = f.base + f.symbols['z7_vm_reply']
    f.called_addr = f.base + f.symbols['z7_vm_d2_called']
    f.setup(f.base, f.symbols)
    restore = snapshot(f)
    checks = []

    def check(name, ok):
        assert ok, name
        checks.append(name)
        print(name, flush=True)
    def call(name, *args):
        return f.call(f.base + f.symbols[name], *args)
    def put(name, value):
        f.write(f.base + f.symbols[name], value)
    def model():
        return bytes(f.u.mem_read(f.base + f.symbols['z7_menu_settings'], 44))
    def render(view):
        put('z7_settings_view', view); f.menu_labels.clear()
        before = list(f.file_events)
        call('sm_render', OBJECT)
        check(f'view-{view}-render-does-not-write-card', f.file_events == before)
        return dict(f.menu_labels)

    check('loader-does-not-register-menu-labels', not f.menu_labels)
    if a.expect_bug:
        for view in (0, 7):
            restore()
            labels = render(view)
            check(f'release-view-{view}-reproduces-no-custom-labels', not labels)
            check(f'release-view-{view}-retains-native-title-and-0-point-0',
                  f.read(REGISTRY + 230 * 12) == len('or your creative intent.\nEach Picture Control') and f.read(REGISTRY + 239 * 12) == 3)
    else:
        for view in (0, 7):
            restore(); before = model()
            labels = render(view)
            check(f'view-{view}-registers-all-fifteen-labels', len(labels) == 15)
            check(f'view-{view}-replaces-native-title', labels[230].startswith('Display' if view == 0 else 'Pixel shift'))
            check(f'view-{view}-has-readable-row-names', bool(labels[231]) and bool(labels[232]))
            check(f'view-{view}-reclaims-label-ownership', call('sm_label_ownership') == 1)
            check(f'view-{view}-render-preserves-settings', model() == before)
            native_labels(); labels = render(view)
            check(f'view-{view}-recovers-after-native-label-reuse', len(labels) == 15 and call('sm_label_ownership') == 1)
        restore(); render(0); native_labels(); before = model()
        f.u.mem_write(OBJECT + 22, bytes(4)); f.menu_labels.clear()
        call('sm_activate')
        check('stale-label-key-repairs-without-changing-hidden-setting', model() == before and bool(f.menu_labels))
        call('sm_activate')
        check('next-readable-key-can-toggle-master', model() != before)
        restore(); render(0); put('z7_settings_view', 11); native_labels()
        before = f.read(f.base + f.symbols['z7_pn_interval_draft'])
        call('sm_pn_interval_up')
        check('stale-numeric-editor-key-repairs-without-changing-value',
              f.read(f.base + f.symbols['z7_pn_interval_draft']) == before and call('sm_label_ownership') == 1)
        restore(); render(0); native_labels(); f.menu_labels.clear()
        f.paint_boundary = True; f.test_header = 0xa2931000
        f.u.mem_write(f.test_header, bytes(100))
        f.u.mem_write(f.test_header + 8, struct.pack('<2I', 230, 2))
        f.write(OBJECT + 12, 0xa2930000)
        put('sm_lcd_rows_ready', 1)
        stack, entries = 0xa292f000, 0xa292f040
        f.write(0xa181f91c, stack)
        f.u.mem_write(stack, struct.pack('<4I', 4, 2, 2, entries))
        f.u.mem_write(entries, struct.pack('<2I', OBJECT, 0xa18367a4))
        before = list(f.file_events)
        call('sm_before')
        check('paint-does-not-reclaim-labels-under-native-child-page', not f.menu_labels)
        f.u.mem_write(entries, struct.pack('<2I', 0xa18367a4, OBJECT))
        call('sm_before')
        check('foreground-paint-repairs-labels-even-with-correct-header-id', len(f.menu_labels) == 15 and call('sm_label_ownership') == 1)
        check('paint-repair-does-not-write-card', f.file_events == before)
        restore(); before = model(); f.u.mem_write(OBJECT + 40, bytes(4)); f.menu_labels.clear()
        call('sm_render', OBJECT); call('sm_activate')
        check('detached-page-neither-renders-nor-changes-settings', not f.menu_labels and model() == before)
        restore(); f.write(REGISTRY + 230 * 12 + 4, 0); f.menu_labels.clear()
        call('sm_render', OBJECT)
        check('invalid-registry-storage-is-refused', not f.menu_labels)
    report = dict(passed=True, count=len(checks), checks=checks, reproduces_release_bug=a.expect_bug,
                  module_sha256=m['module_sha256'], host_main_sha256=h['main_payload_sha256'],
                  camera_access=False, card_written=False, scope=__doc__)
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(passed=True, count=len(checks), reproduces_release_bug=a.expect_bug)))


if __name__ == '__main__':
    main()
