#!/usr/bin/env python3
"""Rear-monitor start-up splash in assisted QEMU (MIT).

Boots the module host with a private probe build of --splash (Z7_SPLASH_MS set
very long, so the splash stays up until the probe ends it) in photo live view,
with a modeled read-only A:\\Z7SPLASH.RFG beside the module's other files.

  1. waits for the module to report SHOWING, saves the screen and checks the
     rear GUI layer (registry logical 2, bottom-up RGBA) is exactly the splash
     scaled 2x;
  2. lets the guest run while Nikon keeps painting (Nikon's screen is put back
     before each walk and the splash redrawn after it), sampling the screen to
     count frames that do not show the splash;
  3. changes the switch word the module watches (SW0, 0xA1F90AA4) as a button
     would, and restores it once the module reports DONE;
  4. saves the screen and the GUI layer after the restore.

--control boots the same module with no splash file (the module reports
MISSING and draws nothing) and saves the GUI layer at the same point, to
compare with step 4. --module uses an already built module as is (for
example the real 2 s build); without it the probe builds its own.

No camera, no card. Output under .private/builds only.

usage: probe_z7_splash.py --host HOST_BUILD --splash-file Z7SPLASH.RFG --output .private/builds/NEW [--control] [--module DIR]
"""
import argparse, hashlib, io, json, struct, sys, threading, time
from PIL import Image
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from build_z7_module_host import STATE, validate_candidate
from probe_z7_display_module import DisplayCamera
from probe_z7_module_host import HostCamera, ui
from cmos_config import active_manifest, active_ingress
from module_file_fixture import ModuleFileRemote
from settings_file_fixture import SettingsFileFixture, NOT_FOUND

SPLASH_PATH = b'A:\\Z7SPLASH.RFG'
SPLASH_FD = 0x6f200001
SW0 = 0xa1f90aa4
REGISTRY = 0xa180ad84
STATES = {0: 'NOT_TRIED', 1: 'READY', 2: 'SHOWING', 3: 'DONE', 4: 'MISSING', 5: 'READ_ERROR', 6: 'SIZE',
          7: 'HEADER_BAD', 8: 'CRC', 9: 'NO_MEMORY', 10: 'FIRMWARE', 11: 'NO_SCREEN', 12: 'CLOSE_ERROR'}
PROBE_C = '''/* Private probe build; never stage. --splash with the splash held up until
 * the probe changes SW0. Built by tools/probe_z7_splash.py. */
#define Z7_SPLASH_MS 600000u
#include "%s"
'''


class SplashFileFixture(SettingsFileFixture):
    """The module's journal files as SettingsFileFixture, plus one read-only splash file."""
    def __init__(self, packet, splash=None, extra=None, **options):
        super().__init__(packet, **options)
        self.splash = splash
        self.files = dict(extra or {})   # path -> bytes, read-only (clip, sound)
        if splash is not None:
            self.files[SPLASH_PATH] = splash
        self.current = None
        self.splash_open = False
        self.splash_position = 0
        self.splash_events = []

    def request(self, remote, pointer):
        data = remote.memory(pointer, 168)
        words = struct.unpack('<42I', data)
        operation = data[0x9c]
        if operation in (5, 13, 16):
            p = words[4]
            if 0x10020000 <= p < 0x12000000 or self.ram(p, 32):
                path = remote.memory(p, 32).split(b'\0', 1)[0]
                if path.startswith(b'A:\\Z7SPLASH.'):
                    if operation != 5 or words[5:7] != (0, 0):
                        raise AssertionError('Splash file must only be opened read-only')
                    self.splash_events.append(dict(operation='open', path=path.decode(), present=path in self.files))
                    if path not in self.files:
                        return NOT_FOUND
                    if self.splash_open:
                        raise AssertionError('Splash file opened twice')
                    self.splash_open, self.splash_position, self.current = True, 0, self.files[path]
                    return SPLASH_FD
        elif operation in (6, 8) and words[7] == SPLASH_FD:
            if not self.splash_open:
                raise AssertionError('Splash read/close without open')
            if operation == 6:
                self.splash_open = False
                self.splash_events.append(dict(operation='close'))
                return 0
            buffer, capacity, actual = words[10:13]
            count = min(capacity, len(self.current) - self.splash_position)
            if count:
                remote.write_memory(buffer, self.current[self.splash_position:self.splash_position + count])
            remote.write_memory(actual, struct.pack('<I', count))
            self.splash_position += count
            self.splash_events.append(dict(operation='read', capacity=capacity, actual=count))
            return 0
        return super().request(remote, pointer)


def build_probe_module(directory):
    directory.mkdir(parents=True)
    (directory / 'probe.c').write_text(PROBE_C % (ROOT / 'z7-native-modules/plugins/lcd_splash_checkpoint.c').as_posix(),
                                       encoding='utf-8', newline='\n')
    import build_z7_lcd_volatile as builder
    original = builder.build
    builder.build = lambda source, *x, **k: original(directory / 'probe.c', *x, **k)
    argv = sys.argv
    try:
        sys.argv = ['build_z7_lcd_volatile.py', '--output', str(directory / 'out'), '--splash']
        builder.main()
    finally:
        builder.build, sys.argv = original, argv
    record = directory / 'out/module.json'
    meta = json.loads(record.read_text())
    meta.update(do_not_stage=True, research_probe='splash QEMU probe, splash held until SW0 changes')
    record.write_text(json.dumps(meta, indent=1) + '\n')
    return directory / 'out'


def expected_layer(splash):
    """The 720x480 bottom-up RGBA words the splash leaves in the GUI layer."""
    data = splash[128:]
    src = [bytearray(data[y * 368 * 4:(y * 368 + 360) * 4]) for y in range(240)]
    for row in src:
        row[3::4] = b'\xff' * 360
    rows = []
    for r in range(480):
        line = src[(479 - r) >> 1]
        rows.append(b''.join(bytes(line[(x >> 1) * 4:(x >> 1) * 4 + 4]) for x in range(720)))
    return b''.join(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--host', type=Path, required=True, help='module host build (module-host.emulator.*)')
    p.add_argument('--splash-file', type=Path, required=True, help='Z7SPLASH.RFG made by tools/z7_splash_image.py')
    p.add_argument('--output', type=Path, required=True, help='new directory under .private/builds')
    p.add_argument('--module', type=Path, help='use this built module as is (directory with Z7APP.BIN)')
    p.add_argument('--control', action='store_true', help='no splash file on the modeled card')
    p.add_argument('--clip-file', type=Path, help='also serve Z7SPLASH.CLP (tools/z7_splash_clip.py)')
    p.add_argument('--wav-file', type=Path, help='also serve Z7SPLASH.WAV')
    p.add_argument('--present-test', action='store_true', help='draw a red frame between Nikon walks and sample whether the monitor shows it')
    p.add_argument('--expect-time', action='store_true', help='the module ends the splash itself (real 2 s build): check the time-out instead of a button')
    p.add_argument('--swap-trace', action='store_true', help='record layer and saved-buffer contents at each paint hook while the splash is up')
    p.add_argument('--finish-trace', action='store_true', help='record whether Nikon finishes a frame inside its paint walk (no splash checks)')
    p.add_argument('--settle', type=float, default=6.0, help='seconds of guest running while the splash is up')
    a = p.parse_args()
    out = a.output.resolve()
    if not out.is_relative_to((ROOT / '.private/builds').resolve()) or out.exists():
        p.error('Choose a new directory under .private/builds')
    out.mkdir(parents=True)
    splash = a.splash_file.read_bytes()
    module_dir = a.module or build_probe_module(out / 'probe-module')
    module = json.loads((module_dir / 'module.json').read_text())
    packet = (module_dir / 'Z7APP.BIN').read_bytes()
    if hashlib.sha256(packet).hexdigest() != module['module_sha256']:
        raise ValueError('Module fingerprint mismatch')
    symbols = module['symbols']

    ui.FIRMWARE = a.host / 'module-host.emulator.main.bin'
    ui.FIRMWARE_REPORT = a.host / 'module-host.emulator.json'
    ui.STOCK_CONTAINER = ROOT / '.private/stock/Z_7_0380.bin'
    ui.validate_firmware = validate_candidate
    host = json.loads(ui.FIRMWARE_REPORT.read_text())
    paths = ((b'A:\\Z7CFG0.DAT', b'A:\\Z7CFG1.DAT', b'A:\\Z7DSP0.DAT', b'A:\\Z7DSP1.DAT') +
             ((b'A:\\Z7PXL.DAT',) if module['configuration'].get('pixel_nikon_menu') else ()) +
             ((b'A:\\Z7PSM.DAT',) if 'z7_pmg_record_path' in symbols else ()) +
             ((b'A:\\Z7CLR.DAT',) if 'z7_clr_hook_a' in symbols else ()))
    extra = {}
    if a.clip_file and not a.control:
        extra[b'A:\\Z7SPLASH.CLP'] = a.clip_file.read_bytes()
    if a.wav_file and not a.control:
        extra[b'A:\\Z7SPLASH.WAV'] = a.wav_file.read_bytes()
    fixture = SplashFileFixture(packet, None if a.control else splash, extra=extra, paths=paths)

    class BoundRemote(ModuleFileRemote):
        def __init__(self, port):
            super().__init__(port, fixture)
    ui.Remote = BoundRemote
    HostCamera.module_fixture = fixture
    HostCamera.module_result_address = host['symbols']['z7_module_result']
    HostCamera.module_waited = False
    camera = DisplayCamera(0, profile='shooting', capture_control_test=True, raw_source=active_manifest('native0'),
                           exmcu_no_lens=True, tg_periodic_test=True, tg_paired_test=True,
                           raw_ingress_test=active_ingress(), isp_boundary_test=True, orientation_fixture=0,
                           keep_awake=True, photo_liveview=True)
    result = dict(control=a.control, module_sha256=module['module_sha256'], splash_sha256=hashlib.sha256(splash).hexdigest(),
                  camera_access=False, physical_card=False, checks=[], samples=[])

    def save():
        result['splash_file_events'] = fixture.splash_events
        (out / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')

    def check(name, passed, **detail):
        result['checks'].append(dict(name=name, passed=bool(passed), **detail))
        save()

    def paused():
        if camera.running:
            camera.pause()

    def word(name):
        base = struct.unpack('<64I', camera.remote.memory(STATE, 256))[12]
        return int.from_bytes(camera.remote.memory(base + symbols[name], 4), 'little')

    def status():
        names = ('z7_sp_status', 'z7_sp_paints', 'z7_sp_draws', 'z7_sp_swaps', 'z7_sp_end_reason',
                 'z7_sp_shown_ms', 'z7_sp_ended_ms', 'z7_sp_detail')
        return {n[6:]: word(n) for n in names}

    def layer():
        reg = camera.remote.memory(REGISTRY, 8)
        table = struct.unpack_from('<I', reg, 4)[0]
        pixels = struct.unpack_from('<I', camera.remote.memory(table + 40, 4))[0]
        return camera.remote.memory(pixels, 720 * 480 * 4)

    def frame(name):
        camera.refresh()
        (out / name).write_bytes(camera.png)

    def run(seconds):
        if not camera.running:
            camera.continue_guest()
        time.sleep(seconds)
        paused()

    def stop():
        if camera.proc and camera.proc.poll() is None:
            camera.proc.terminate()
    watchdog = threading.Timer(1500, stop)
    watchdog.daemon = True
    watchdog.start()
    try:
        camera.boot_shooting()
        paused()
        s = status()
        result['samples'].append(dict(at='after-start', **s))
        save()
        if a.finish_trace:
            # Where Nikon presents (frame finish) relative to its paint walk.
            r = camera.remote
            before_hook = host['symbols']['z7_display_before_paint'] & ~1
            after_hook = host['symbols']['z7_display_after_paint'] & ~1
            for b in (0x1042eb0e, before_hook, after_hook): r.command(f'Z1,{b:x},2')
            r.sock.settimeout(60)
            events, inside = [], False
            for _ in range(400):
                r.send('c'); got = r.receive()
                if 'thread:' not in got:
                    break
                th = got.split('thread:')[1].split(';')[0]; r.command('Hg' + th)
                reg = r.registers(); pc = int(reg['r15'], 16)
                if pc in (0x1042eb0e, before_hook, after_hook):
                    # Step this CPU past the breakpoint before continuing.
                    r.command(f'z1,{pc:x},2'); r.command('Hc' + th); r.command('s'); r.command('Hc-1')
                    r.command(f'Z1,{pc:x},2')
                if pc == before_hook: events.append('before'); inside = True
                elif pc == after_hook: events.append('after'); inside = False
                elif pc == 0x1042eb0e:
                    events.append('finish-between-hooks' if inside else 'finish')
            for b in (0x1042eb0e, before_hook, after_hook): r.command(f'z1,{b:x},2')
            import collections
            result['finish_trace'] = dict(counts=dict(collections.Counter(events)), sequence=events[:120])
            check('finish-trace-recorded', True, **result['finish_trace']['counts'])
        elif a.control:
            for _ in range(10):
                if s['status'] not in (0, 1):
                    break
                run(1)
                s = status()
            check('control-module-reports-missing', s['status'] == 4, status=STATES.get(s['status']))
            run(a.settle)
            (out / 'layer-control.bin').write_bytes(layer())
            frame('control.png')
            check('control-draws-nothing', status()['draws'] == 0)
        else:
            for _ in range(30):
                if s['status'] not in (0, 1):
                    break
                run(0.5)
                s = status()
                result['samples'].append(dict(at='waiting', **s))
            check('splash-shown', s['status'] in (2, 3), status=STATES.get(s['status']))
            expect = expected_layer(splash)
            def settled_layer():
                # Between Nikon's before- and after-paint the layer holds Nikon's
                # own screen (never presented). Sample until a point between walks.
                for attempt in range(20):
                    current = layer()
                    bad = sum(1 for i in range(0, len(current), 4) if current[i:i + 4] != expect[i:i + 4])
                    if bad == 0:
                        return 0, attempt
                    run(0.1)
                return bad, attempt
            if a.present_test and s['status'] == 2:
                # Does a frame drawn between Nikon's walks reach the monitor?
                # Draw solid red through Nikon's path; the splash hook redraws
                # the splash after the next walk, so red is only ever seen if
                # the monitor takes the layer independently of the walks.
                from probe import call_fixture
                packet = camera.run_to(0x100531bc)
                res = call_fixture(camera.remote, packet, 0x1016FE38, bytes(8), [368 * 240 * 4 + 128, 0])
                buf = (int(res['return_r0'], 16) + 127) & ~127
                packet = 'T05thread:' + res['return_cpu'] + ';'
                camera.remote.write_memory(buf, bytes([255, 0, 0, 255]) * (368 * 240))
                n = [0] * 22; n[1] = 1; n[2] = buf; n[5] = 360 | (240 << 16); n[7] = 720 | (480 << 16); n[18] = 368; n[19] = 240
                hooks_before = word('z7_sp_hook_calls')
                for fn, payload, args in ((0x10413ff5, bytes(8), []), (0x10430257, struct.pack('<22I', *n), [('scratch', 0)]),
                                          (0x1042eb0f, bytes(8), []), (0x10413ffb, bytes(8), [])):
                    packet = camera.call(packet, 'present test', fn, payload, args)
                hooks_drawn = word('z7_sp_hook_calls')
                samples = []
                for i in range(40):
                    run(0.03)
                    camera.refresh()
                    im = Image.open(io.BytesIO(camera.png)).convert('RGB')
                    px = im.resize((128, 85)).tobytes()
                    red = sum(1 for j in range(0, len(px), 3) if px[j] > 200 and px[j + 1] < 60 and px[j + 2] < 60) / (len(px) // 3)
                    samples.append(dict(hooks=word('z7_sp_hook_calls'), red=round(red, 3)))
                    if red > 0.5 and not (out / 'present-red.png').exists():
                        (out / 'present-red.png').write_bytes(camera.png)
                result['present_test'] = dict(hooks_before=hooks_before, hooks_after_draw=hooks_drawn, samples=samples)
                check('present-test-recorded', True, red_frames=sum(1 for x in samples if x['red'] > 0.5),
                      red_frames_without_new_walk=sum(1 for x in samples if x['red'] > 0.5 and x['hooks'] == hooks_drawn))
                return_status = status()
            if a.expect_time and s['status'] in (2, 3):
                if s['status'] == 2:
                    frame('1-splash.png')
                screens = set()
                for _ in range(120):
                    if s['status'] == 3:
                        break
                    run(0.1)
                    camera.refresh()
                    screens.add(hashlib.sha256(camera.png).hexdigest())
                    s = status()
                result['samples'].append(dict(at='timed-out', **s))
                held = (s['ended_ms'] - s['shown_ms']) & 0xffffffff
                if a.clip_file:
                    clip = {n: word('z7_sp_' + n) for n in ('clip', 'frames', 'fps', 'frame', 'frames_drawn', 'sound')}
                    result['clip'] = dict(clip, distinct_screens=len(screens))
                    check('clip-loaded', clip['clip'] == 1, **clip)
                    check('clip-frames-advance', clip['frames_drawn'] >= 3 and len(screens) >= 3, **result['clip'])
                    if a.wav_file:
                        check('sound-handed-to-engine', clip['sound'] in (2, 3), sound=clip['sound'],
                              note='2 started, 3 the engine declined (emulated speaker)')
                check('splash-ends-by-itself', s['status'] == 3 and s['end_reason'] in (1, 3), end_reason=s['end_reason'], shown_for_ms=held)
                low, high = (2900, 3800) if a.clip_file else (2000, 3000)
                check('shown-for-its-length', low <= held <= high, shown_for_ms=held)
            elif s['status'] == 2:
                frame('1-splash.png')
                bad, attempts = settled_layer()
                check('gui-layer-is-exactly-the-splash', bad == 0, differing_pixels=bad, samples=attempts + 1)
                if a.swap_trace:
                    r = camera.remote
                    hook = host['symbols']['z7_display_after_paint'] & ~1
                    before = host['symbols']['z7_display_before_paint'] & ~1
                    trace = []
                    for bp in (hook, before): r.command(f'Z1,{bp:x},2')
                    r.sock.settimeout(60)
                    for _ in range(16):
                        r.send('c'); got = r.receive()
                        th = got.split('thread:')[1].split(';')[0]; r.command('Hg' + th)
                        pc = int(r.registers()['r15'], 16)
                        cur = layer()
                        base = struct.unpack('<64I', camera.remote.memory(STATE, 256))[12]
                        sp_saved = int.from_bytes(r.memory(base + symbols['z7_sp_saved'], 4), 'little')
                        sv = r.memory(sp_saved, 720 * 480 * 4) if sp_saved else b''
                        regb = camera.remote.memory(REGISTRY, 8)
                        tab = struct.unpack_from('<I', regb, 4)[0]
                        recs = camera.remote.memory(tab, 5 * 20)
                        trace.append(dict(saved_ptr=hex(sp_saved), src_ptr=hex(int.from_bytes(r.memory(base + symbols['z7_sp_src'], 4), 'little')), selected=regb[0], ptrs=[hex(struct.unpack_from('<I', recs, i * 20)[0]) for i in range(1, 5)],
                            target=None,
                            at='before' if pc == before else 'after',
                            layer_opaque=sum(1 for i in range(3, len(cur), 4) if cur[i]),
                            layer_is_splash=sum(1 for i in range(0, len(cur), 4) if cur[i:i + 4] == expect[i:i + 4]),
                            saved_opaque=sum(1 for i in range(3, len(sv), 4) if sv[i]), swaps=word('z7_sp_swaps')))
                        r.command(f'z1,{pc:x},2'); r.command('Hc' + th); r.command('s'); r.command('Hc-1'); r.command(f'Z1,{pc:x},2')
                    for bp in (hook, before): r.command(f'z1,{bp:x},2')
                    result['swap_trace'] = trace
                    save()
                shown = Image.open(out / '1-splash.png').convert('RGB').tobytes()
                frames, other = 0, 0
                end = time.time() + a.settle
                while time.time() < end:
                    run(0.1)
                    camera.refresh()
                    pixels = Image.open(io.BytesIO(camera.png)).convert('RGB').tobytes()
                    frames += 1
                    if pixels != shown:
                        other += 1
                        (out / f'not-splash-{other}.png').write_bytes(camera.png)
                s = status()
                result['samples'].append(dict(at='after-settle', **s))
                check('screen-samples-while-up', True, frames=frames, not_splash=other, swaps=s['swaps'])
                bad, attempts = settled_layer()
                check('splash-still-on-top-after-nikon-paints', s['status'] == 2 and bad == 0,
                      differing_pixels=bad, paints=s['paints'], draws=s['draws'], swaps=s['swaps'])
                frame('2-splash-after-settle.png')
                original = camera.remote.memory(SW0, 4)
                changed = bytes([original[0], original[1] ^ 0x40, original[2], original[3]])
                assert camera.remote.command(f'M{SW0:x},4:' + changed.hex()) == 'OK'
                for _ in range(40):
                    run(0.3)
                    s = status()
                    if s['status'] == 3:
                        break
                assert camera.remote.command(f'M{SW0:x},4:' + original.hex()) == 'OK'
                result['samples'].append(dict(at='after-button', **s))
                check('button-change-ends-splash', s['status'] == 3 and s['end_reason'] == 2,
                      status=STATES.get(s['status']), end_reason=s['end_reason'])
            else:
                result['samples'].append(dict(at='already-done', **s))
                check('splash-ended-by-time-or-screen', s['end_reason'] in (1, 3, 4), end_reason=s['end_reason'])
            run(a.settle)
            after = layer()
            (out / 'layer-after.bin').write_bytes(after)
            left = sum(1 for i in range(0, len(after), 4) if after[i:i + 4] == expect[i:i + 4] and after[i + 3])
            check('no-splash-pixels-left', left < 2000, opaque_pixels_equal_to_splash=left)
            frame('3-after.png')
            s = status()
            check('splash-buffers-released', word('z7_sp_saved_owner') == 0 and word('z7_sp_src_owner') == 0)
        result['passed'] = all(c['passed'] for c in result['checks'])
    except Exception as error:
        result['passed'] = False
        result['error'] = repr(error)
        raise
    finally:
        watchdog.cancel()
        save()
        try:
            camera.close_guest()
        except Exception:
            pass
    print(json.dumps(dict(passed=result['passed'], checks=[(c['name'], c['passed']) for c in result['checks']])))


if __name__ == '__main__':
    main()
