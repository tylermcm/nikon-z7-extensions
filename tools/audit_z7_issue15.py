"""Fast compiled-module histogram audit. MIT. Native drawing/file services supplied.

Executes the actual loader, menu cycle, record codec and painter in Unicorn.
No hardware raster, camera timing, update acceptance or recovery proof.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from audit_z7_type_a_horizon import (StyleUnit, CH_CONTROL, CH_PARENT, CH_RECT,
    CH_BINS, HW, STOCK_G, COMPACT, STOCK_BOUNDS, OUTPUT, expected_compact,
    DS_PATH, WAV, wav, NEW, PATHS, SLOT, BUSY, STATE)
from build_z7_module_host import ROOT
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED

DS_MAGIC = 0x5344375a
def ds_check(s): return DS_MAGIC ^ (1 << 8) ^ ((s * 0x9e3779b1) & 0xffffffff)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', type=Path, required=True)
    p.add_argument('--module', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    out = a.output.resolve()
    if not out.is_relative_to(ROOT / '.private') or out.exists():
        p.error('Choose a new private output')
    h = json.loads((a.host / 'module-host.emulator.json').read_text())
    m = json.loads((a.module / 'module.json').read_text())
    packet = (a.module / 'Z7APP.BIN').read_bytes()
    raw = (a.host / 'module-host.emulator.main.bin').read_bytes()
    assert hashlib.sha256(packet).hexdigest() == m['module_sha256']
    assert hashlib.sha256(raw).hexdigest() == h['main_payload_sha256']
    StyleUnit.sound_files = {WAV: wav([0] * 4800)}
    print('Initializing instruction fixture', flush=True)
    f = StyleUnit(raw, h, packet, {}, no_press=True, post_capture_loss=True)
    # Model services only in Nikon ROM, outside the appended host. The host
    # and module run directly in Unicorn, including CRC and BSS initialization.
    # This audit does not measure the loader's cache-maintenance instruction log.
    f.u.hook_del(f.native_code_hook)
    host_start = int(h['host_address'], 16)
    f.u.hook_add(UC_HOOK_CODE, f.hook, begin=0x10020000, end=host_start - 1)
    f.u.hook_add(UC_HOOK_CODE, f.hook, begin=host_start + h['host_bytes'], end=0x11ffffff)
    f.call_timeout_us = 30000000
    f.u.mem_write(0xa238c1b4, struct.pack('<I', 0x1005f757))
    f.u.mem_write(0xa238c140, struct.pack('<4I', *f.shutter_callbacks()))
    f.file_paths = PATHS + NEW
    f.u.mem_write(SLOT, bytes(4)); f.u.mem_write(BUSY, bytes(4))
    f.extra_prefixes = tuple(f.extra_prefixes) + (DS_PATH,)
    print('Executing loader and module initialization', flush=True)
    assert f.call(h['symbols']['z7_module_load_once'], STATE) == 8
    base = f.words()[12]
    S = lambda n: base + m['symbols'][n]
    rd = lambda addr: int.from_bytes(f.u.mem_read(addr, 4), 'little')
    wr = lambda addr, v: f.u.mem_write(addr, struct.pack('<I', v))
    word = lambda n: rd(S(n))
    call = lambda n, *args: f.call(S(n), *args)
    f.base = base; f.symbols = m['symbols']; f.setup(base, m['symbols'])
    f.setword(40, 8)
    f.reply_addr=S('z7_vm_reply'); f.called_addr=S('z7_vm_d2_called')
    wr(S('sm_lcd_rows_ready'), 1)
    f.stubs_on = True
    checks = []
    def check(name, ok):
        checks.append(dict(name=name, passed=bool(ok)))
        print(('PASS ' if ok else 'FAIL ') + name, flush=True)
        if not ok: raise AssertionError(name)
    check('stock-default-and-fingerprint', word('z7_ds_style') == 0 and word('z7_ds_available') == 3)
    # Menu cycling preserves the independent horizon setting.
    wr(S('z7_ds_style'), 1)
    for expected, label in ((3, 'Small'), (7, 'Clr'), (1, 'Full')):
        call('z7_ds_menu_next', 8)
        check('menu-cycle-' + label, word('z7_ds_style') == expected)
    # Widget is supplied, painter and rectangle ownership code execute.
    f.u.mem_write(HW, bytes(0x120)); wr(CH_CONTROL + 0x24, HW)
    wr(HW + 0x48, CH_PARENT); wr(HW + 0x4c, STOCK_G); wr(HW + 0x28, 1)
    bins = [1000 + (i * 137) % 29000 for i in range(256)]
    f.u.mem_write(CH_BINS, struct.pack('<256I', *bins)); f.scale_value = 30000
    def paint(style, output=0, movie=0):
        wr(S('z7_ds_style'), style)
        f.u.mem_write(OUTPUT, bytes([output])); f.u.mem_write(0xa201d510, bytes([movie]))
        f.call(h['symbols']['z7_display_before_paint']); f.clear_log(); call('ch_paint', HW, 0, 0, 0)
    paint(2)
    opaque = expected_compact(bins, 30000)
    check('small-original-fill-list', f.fills == opaque)
    wr(HW + 0x44, 0); paint(6)
    clear = [((466, 254, 162, 82), 0x2eb)] + opaque[1:]
    check('clear-clears-entire-old-chart-and-preserves-bars', f.fills == clear)
    check('style-change-invalidates-widget', rd(HW + 0x44) == 1)
    check('compact-bounds-and-owned-slot', struct.unpack('<4h', f.u.mem_read(CH_RECT, 8)) == COMPACT and rd(HW + 0x4c) == S('ch_paint') | 1)
    f.u.mem_write(CH_BINS, bytes(1024)); paint(6)
    check('falling-bars-erased-at-zero-counts', f.fills == [clear[0]] + expected_compact([0] * 256, 30000)[1:])
    f.u.mem_write(CH_BINS, struct.pack('<256I', *bins))
    paint(6, movie=1); check('movie-keeps-original-compact-background', f.fills == opaque)
    paint(6, output=2); check('evf-delegates-to-native-painter', f.stock_g == [HW] and not f.fills)
    paint(6, output=1); check('external-delegates-to-native-painter', f.stock_g == [HW] and not f.fills)
    paint(6); wr(HW + 0x28, 0); f.clear_log(); call('ch_paint', HW, 0, 0, 0)
    check('hidden-clears-owned-rectangle', f.hides == [(0x1f, 0, 0x2eb)] and not f.fills)
    wr(HW + 0x28, 1); paint(0)
    check('full-restores-native-bounds-and-painter', struct.unpack('<4h', f.u.mem_read(CH_RECT, 8)) == STOCK_BOUNDS and rd(HW + 0x4c) == STOCK_G)
    # A foreign widget painter must never be replaced.
    wr(HW + 0x4c, 0x100202b5); wr(S('z7_ds_style'), 6); f.call(h['symbols']['z7_display_before_paint'])
    check('foreign-painter-retained', rd(HW + 0x4c) == 0x100202b5)
    # Actual record writer/reader, including old records and malformed new bits.
    f.extra_prefixes = ('A:' + chr(92),)
    wr(S('z7_ds_style'), 7)
    def zero_page(u, access, address, size, value, context):
        if not 0xa0000000 <= address < 0xb0000000: return False
        u.mem_map(address & ~0xfff, 4096); return True
    handle=f.u.hook_add(UC_HOOK_MEM_UNMAPPED,zero_page)
    try:
        for _ in range(5): call('persistence_worker')
    finally: f.u.hook_del(handle)
    check('worker-saves-clear', f.sound_files.get(DS_PATH) == struct.pack('<4I', DS_MAGIC, 1, 7, ds_check(7)))
    for style, expected in ((7, 7), (3, 3), (0, 0), (4, 0), (8, 0)):
        f.sound_files[DS_PATH] = struct.pack('<4I', DS_MAGIC, 1, style, ds_check(style))
        wr(S('z7_ds_style'), 0); call('z7_ds_prepare')
        check('record-load-%d' % style, word('z7_ds_style') == expected)
    # Mismatched firmware inhibits the style even with a stored preference.
    original = bytes(f.u.mem_read(0x102f1600, 1))
    f.u.mem_write(0x102f1600, bytes([original[0] ^ 1])); wr(S('z7_ch_status'), 0)
    call('z7_ds_prepare')
    check('firmware-mismatch-inhibits-histogram', not word('z7_ds_available') & 2)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dict(passed=True, checks=checks, module_sha256=m['module_sha256'],
        scope='Compiled module, supplied GUI objects and drawing/file services; no hardware pixels'), indent=2) + '\n')


if __name__ == '__main__': main()
