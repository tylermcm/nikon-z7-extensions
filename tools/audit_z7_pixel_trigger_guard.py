"""Compiled pixel-shift input and capture guards with neighbouring mode bytes.

Executes the actual module loader, input dispatcher and capture worker. Hardware,
clock, shutter completion, filesystem and image data are supplied by NikonUnit.
No physical camera, photos, card access or timing validation (MIT).
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
from audit_z7_pixel_nikon import NikonUnit, snapshot
from decode_z7_pixel_menu_log import decode
from audit_z7_lcd_shutter_sound import WAV, wav
from audit_z7_lcd_grid_persistence import NEW, v3record
from audit_z7_settings_files import PATHS
from audit_z7_pixel_release import SW0
from audit_z7_vr_move import SLOT, BUSY, DELAY
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output

MODE = 0xa201d510


class GuardFixture(NikonUnit):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for page in (0xa24e0000,0xa18d0000):
            try:self.u.mem_read(page,4)
            except Exception:self.u.mem_map(page,0x10000)
        self.write(0xa24e2600,1);self.u.mem_write(0xa18d3e96,b'\1')
        self.unreported_aperture=False;self.aperture_reads=0
    def hook(self,u,address,size,context):
        if address==0x103fe8d8 and u.reg_read(UC_ARM_REG_R0)==0x1303:
            self.aperture_reads+=1
            if self.unreported_aperture:
                u.mem_write(u.reg_read(UC_ARM_REG_R1),bytes(8));self.ret(0);return
        case=getattr(self,'stop_case',None)
        if getattr(self,'stop_injected',False):
            if case=='invalid-rational' and address==0x103fe8d8 and u.reg_read(UC_ARM_REG_R0)==0x1308:
                u.mem_write(u.reg_read(UC_ARM_REG_R1),struct.pack('<ii',0,72));self.ret(0);return
            if case=='convert-refusal' and address==0x101c22dc:
                self.ret(0);return
        if case and not getattr(self,'stop_injected',False) and address==DELAY and u.reg_read(UC_ARM_REG_R0)==100:
            log=self.base+self.symbols['z7_vm_log'];count=self.read(log+8)
            last=bytes(u.mem_read(log+329*4+(count-1)*56+4,2)) if count else bytes(2)
            if count and last[0] in (0x44,0x48) and last[1]==1:
                self.stop_injected=True
                if case=='release':self.properties[0x208]=1
                elif case=='quality':self.properties[0x501]=0
                elif case=='bracket':self.properties[0x579]=1
                elif case=='movie':u.mem_write(MODE,b'\1')
                elif case=='native-ui':u.mem_write(0xa18237c6,b'\2')
                elif case=='exposure':self.properties[0x204]=60
                elif case=='lens-change':
                    self.write(0xa24e2600,1);u.mem_write(0xa18d3e96,b'\1')
                elif case=='aperture-setting':self.properties[0x205]+=4
                elif case=='effective-tv':self.effective_bias[0x1308]=4
                elif case=='effective-av':self.effective_bias[0x1303]=4
                elif case=='effective-iso':self.effective_bias[0x1309]=4
                elif case=='capture-slot':self.write(0xa238bb28,0x10123457)
                elif case=='shutter':u.mem_write(SW0,struct.pack('<I',0x40000000))
                elif case=='cancel':
                    self.write(self.base+self.symbols['z7_pm_cancel'],1)
                    self.write(self.base+self.symbols['z7_pn_mode'],0)
        super().hook(u,address,size,context)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('host', 'module', 'output'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--reference-calibration-cases',action='store_true')
    p.add_argument('--manual-lens-cases',action='store_true')
    p.add_argument('--expect-bug', action='store_true')
    p.add_argument('--diagnostic-cases',action='store_true',help='Inject stop conditions during settling and verify decoded snapshots')
    a = p.parse_args(); out = require_private_output(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    h = json.loads((a.host / 'module-host.emulator.json').read_text())
    m = json.loads((a.module / 'module.json').read_text())
    raw = (a.host / 'module-host.emulator.main.bin').read_bytes()
    packet = (a.module / 'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == h['main_payload_sha256']
    assert hashlib.sha256(packet).hexdigest() == m['module_sha256']
    checks = []
    def check(name, ok):
        assert ok, name
        checks.append(name); print(name, flush=True)
    cs = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for address in (0x102f28e6, 0x102f683a):
        off = address - 0x10020000
        insn = next(cs.disasm(raw[off:off+4], address))
        check(f'native-{address:x}-reads-photo-mode-as-byte', insn.mnemonic.startswith('ldrb') and '#0x40]' in insn.op_str)
    check('native-mode-base-literal-matches', struct.unpack_from('<I', raw, 0x102f2908-0x10020000)[0] == MODE-0x40)
    GuardFixture.sound_files = {WAV: wav([0] * 4800)}
    f = GuardFixture(raw, h, packet, {NEW[0]: v3record((3, 15, 1, 0, 5, 0, 127, 7, 0, 127, 4), 0)},
                  no_press=True, post_capture_loss=True)
    f.extra_prefixes = tuple(f.extra_prefixes) + ('A:\\Z7LVB.DAT', 'A:\\Z7SLV.DAT')
    f.u.mem_write(0xa238c1b4, struct.pack('<I', 0x1005f757))
    f.u.mem_write(0xa238c140, struct.pack('<4I', *f.shutter_callbacks()))
    f.file_paths = PATHS + NEW; f.u.mem_write(SLOT, bytes(4)); f.u.mem_write(BUSY, bytes(4))
    check('module-loads', f.call(h['symbols']['z7_module_load_once'], STATE) == 8)
    f.base = f.words()[12]; f.symbols = m['symbols']; f.setword(40, 8)
    f.reply_addr = f.base + f.symbols['z7_vm_reply']; f.called_addr = f.base + f.symbols['z7_vm_d2_called']
    f.setup(f.base, f.symbols)
    restore = snapshot(f)
    def call(name, *args): return f.call(f.base + f.symbols[name], *args)
    def word(name): return f.read(f.base + f.symbols[name])
    def tick(n=1):
        for _ in range(n): f.call(h['symbols']['z7_module_worker_tick'])
    def arm():
        f.stop_case=None;f.stop_injected=False
        # Nikon's L (continuous-low) release setting; setup must temporarily use S.
        f.properties.update({0x007: 0, 0x208: 1, 0x209: 0})
        call('z7_pn_set_mode', 2); tick()
        check('arming-from-L-selects-S-with-mode-On', f.properties[0x007] == 0 and f.properties[0x208] == 0 and f.properties[0x209] == 0 and word('z7_pn_mode') == 2)
    def press():
        f.arm_fires = len(f.fires); f.press_polls = 0; f.long_delays = 0
        for sw, flags in ((0x80000000, 1), (0xc0000000, 2), (0x80000000, 4), (0, 8)):
            f.u.mem_write(SW0, struct.pack('<I', sw)); call('z7_pn_input_dispatch', flags)
    neighbours = (0x00000100, 0x00010000, 0x01000000, 0x03020100)
    for neighbour in neighbours if a.expect_bug else (0, *neighbours):
        restore(); arm(); f.u.mem_write(MODE, struct.pack('<I', neighbour)); press()
        if a.expect_bug:
            check(f'release-{neighbour:x}-forwards-native-full-press', 2 in f.input_forwarded and 4 in f.input_forwarded)
            check(f'release-{neighbour:x}-never-queues-group-and-stays-On', not word('z7_pn_full_pending') and word('z7_pn_mode') == 2)
        else:
            check(f'photo-{neighbour:x}-queues-once-and-owns-full-press', word('z7_pn_full_pending') == 1 and word('z7_pn_input_requests') == 1 and f.input_forwarded == [1, 8])
            check(f'photo-{neighbour:x}-preserves-Nikon-half-press-balance', not f.nikon_half_pressed())
            if neighbour == 0x03020100:
                tick(3)
                check('nonzero-neighbours-capture-four-frames', len(f.fires) == 4)
                check('single-photo-group-finishes-Off-and-restores-L', word('z7_pn_mode') == 0 and f.properties[0x208] == 1)
                if a.diagnostic_cases:
                    saved=decode(f.sound_files['A:'+chr(92)+'Z7PIX.DAT'])
                    check('successful-group-keeps-valid-log-with-clean-start-snapshot',saved['frames']==4 and saved['diagnostics'][0]['reasons']==[])
    if not a.expect_bug:
        for mode in (1, 2, 255):
            restore(); arm(); f.u.mem_write(MODE, bytes([mode, 1, 2, 3])); press()
            check(f'movie-or-unknown-{mode}-never-queues-pixel-group', not word('z7_pn_full_pending') and not f.fires)
        restore(); arm(); f.u.mem_write(MODE, bytes([0, 1, 2, 3])); f.u.mem_write(0xa18237c6, b'\1'); press()
        check('native-menu-playback-guard-still-blocks-trigger', not word('z7_pn_full_pending'))
    if a.diagnostic_cases:
        assert m['configuration'].get('capture_guard_log')
        for case,point,reason in [('release','readiness_after_settle_failed','setup_changed'),
                                  ('quality','readiness_after_settle_failed','quality_not_raw'),
                                  ('bracket','readiness_after_settle_failed','native_bracketing_active'),
                                  ('movie','readiness_after_settle_failed','movie_or_unknown_mode'),
                                  ('native-ui','readiness_after_settle_failed','native_ui_active'),
                                  ('exposure','group_exposure_failed','exposure_changed'),
                                  ('effective-tv','group_exposure_failed',None),
                                  ('effective-av','group_exposure_failed',None),
                                  ('effective-iso','group_exposure_failed',None),
                                  ('invalid-rational','group_exposure_failed',None),
                                  ('convert-refusal','group_exposure_failed',None),
                                  ('capture-slot','frame_stopped','capture_callback_slot_occupied'),
                                  ('shutter','settle_cancelled',None),('cancel','settle_cancelled','cancelled')]:
            restore();arm();f.stop_case=case;f.stop_injected=False;press();tick(3)
            saved=decode(f.sound_files['A:'+chr(92)+'Z7PIX.DAT'])
            record=next((r for r in saved.get('diagnostics',[]) if r['point']==point),None)
            check(f'{case}-injection-stops-before-any-exposure',f.stop_injected and not f.fires and saved['frames']==0)
            check(f'{case}-log-identifies-stop-checkpoint',record is not None)
            if reason:check(f'{case}-log-reports-failing-guard',reason in record['reasons'])
            elif case=='shutter':check('shutter-log-records-pressed-switch',bool(record['shutter_word']&0xf0000000))
            else:
                field={'effective-tv':'shutter','effective-av':'aperture','effective-iso':'ISO',
                       'invalid-rational':'shutter','convert-refusal':'shutter'}[case]
                trace=record['effective_exposure'][field]
                check(f'{case}-configured-exposure-still-matches',record['exposure_mismatch_bits']==0)
                if case.startswith('effective-'):
                    check(f'{case}-live-mismatch-is-identified',record['exposure_check']=='effective_value_mismatch' and trace['rounded']!=trace['expected'])
                    check(f'{case}-raw-rational-and-conversion-are-recorded',trace['raw_denominator']==24 and trace['conversion_result']!=0 and trace['status']=='converted')
                else:
                    check(f'{case}-failed-read-is-identified',record['exposure_check']=='effective_read_failed')
                    check(f'{case}-failure-stage-is-recorded',trace['status']==('invalid_rational' if case=='invalid-rational' else 'conversion_refused'))
            if case=='capture-slot':check('occupied-native-callback-is-recorded-and-never-overwritten',record['capture_slot']==0x10123457 and f.read(0xa238bb28)==0x10123457)
            check(f'{case}-abort-recentres-and-restores',word('z7_pn_mode')==0 and not saved['exposure']['restore_pending'])
    if a.manual_lens_cases:
        assert m['configuration'].get('manual_lens_aperture_policy')
        def lens(kind,context):
            f.write(0xa24e2600,kind);f.u.mem_write(0xa18d3e96,bytes([context]))
            f.unreported_aperture=True;f.aperture_reads=0
            f.properties.update({0x207:184,0x205:168,0x204:72})
        for kind,context in ((0,0),(2,2),(0,4)):
            restore();lens(kind,context);arm();press();tick(3)
            saved=decode(f.sound_files['A:'+chr(92)+'Z7PIX.DAT'])
            start=saved['diagnostics'][0]
            check(f'manual-{kind}-{context}-captures-four-with-unreported-aperture',len(f.fires)==4 and saved['frames']==4)
            check(f'manual-{kind}-{context}-never-reads-unreported-aperture',f.aperture_reads==0)
            check(f'manual-{kind}-{context}-records-policy-without-fabricated-value',start['lens']['manual_aperture']==1 and start['lens']['saved_type']==kind and start['lens']['saved_context']==context and start['effective_exposure']['aperture']['status']=='not_called')
            check(f'manual-{kind}-{context}-restores-L-and-finishes-Off',f.properties[0x208]==1 and word('z7_pn_mode')==0 and not saved['exposure']['restore_pending'])
        for kind,context in ((1,1),(3,3),(4,4),(255,255),(0,1),(2,0)):
            restore();lens(kind,context);arm();press();tick(3)
            saved=decode(f.sound_files['A:'+chr(92)+'Z7PIX.DAT'])
            fail=next(r for r in saved['diagnostics'] if r['point']=='group_exposure_failed')
            check(f'electronic-or-unknown-{kind}-{context}-retains-aperture-guard',not f.fires and f.aperture_reads>0 and fail['lens']['manual_aperture']==0 and fail['exposure_check']=='effective_read_failed')
        for case in ('effective-tv','effective-iso','exposure','aperture-setting','lens-change'):
            restore();lens(0,0);arm();f.stop_case=case;press();tick(3)
            saved=decode(f.sound_files['A:'+chr(92)+'Z7PIX.DAT'])
            fail=next(r for r in saved['diagnostics'] if r['point']=='group_exposure_failed')
            check(f'manual-{case}-still-aborts-before-exposure',f.stop_injected and not f.fires)
            expected='lens_changed' if case=='lens-change' else 'configured_value_changed' if case in ('exposure','aperture-setting') else 'effective_value_mismatch'
            check(f'manual-{case}-records-precise-failure',fail['exposure_check']==expected)
            check(f'manual-{case}-restores-owned-settings',not saved['exposure']['restore_pending'] and f.properties[0x208]==1)
        restore();lens(0,0)
        f.write(0x114d68b4,0xa24e2604)
        arm();press();tick(3)
        check('manual-descriptor-mismatch-refuses-job',not f.fires and not word('z7_pn_job_active'))
    if a.reference_calibration_cases:
        targets=m['configuration']['reference_calibration_targets']
        expected=[[0,0],[20,0],[0,0],[0,18],[0,0],[10,0],[0,0],[0,9],[0,0],[20,18],[0,0],[10,9],[0,0],[20,0],[0,0],[0,0]]
        check('reference-pattern-is-explicit-and-bounded',targets==expected)
        for cancel_after in (None,8):
            restore();lens(0,0)
            f.write(f.base+f.symbols['z7_pm_count_index'],2)
            arm();f.touch_after=cancel_after;press();tick(3)
            saved=decode(f.sound_files['A:'+chr(92)+'Z7PIX.DAT'])
            limit=16 if cancel_after is None else cancel_after
            check(f'reference-{limit}-capture-count',len(f.fires)==limit and saved['frames']==limit)
            check(f'reference-{limit}-fires-only-at-planned-held-positions',[(r['state'],r['target']) for r in f.fires]==[(0x40,[-4*x,-4*y,-4*y]) for x,y in targets[:limit]])
            moves=[r['payload'] for r in f.requests if r['opcode']==0xf1f1]
            check(f'reference-{limit}-approach-and-target-order',all(tuple(struct.unpack('<2h',moves[2*i][1:5]))==(x,y+36) and tuple(struct.unpack('<2h',moves[2*i+1][1:5]))==(x,y) for i,(x,y) in enumerate(targets[:limit])))
            check(f'reference-{limit}-recentres-and-restores-settings',struct.unpack('<2h',moves[-1][1:5])==(0,0) and not saved['exposure']['restore_pending'] and f.properties[0x208]==1 and word('z7_pn_mode')==0)
            check(f'reference-{limit}-completion-status',('series_complete' in saved['flags'])==(cancel_after is None))
    result = dict(passed=True, count=len(checks), checks=checks, reproduces_word_guard_bug=a.expect_bug,
        module_sha256=m['module_sha256'], host_main_sha256=h['main_payload_sha256'], camera_access=False,
        card_written=False, scope=__doc__)
    out.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(dict(passed=True, count=len(checks), reproduces_word_guard_bug=a.expect_bug)))


if __name__ == '__main__': main()
