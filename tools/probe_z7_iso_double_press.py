#!/usr/bin/env python3
"""Custom Setting f8 Auto ISO double-press in assisted QEMU, native keys only (MIT).

The QEMU menu walk cannot run a full NEFX-line module, so this tool first
builds a private probe module (never staged) from this checkout's own
headers: the --pixel-nikon-menu settings line with Starlight's Custom
Settings list copy holding the same module rows as --wonderlantern (a14,
a15, d9, d13, f8, f9, f10; 58 rows). Group f then reads f7 (row 48), f8
(49), f9 (50), f10 (51) and g1 (52), as on --wonderlantern. Nikon pages
the list eight rows at a time from f1, so f1-f8 share one screen and f9,
f10 and g1-g6 the next.

It then runs tools/probe_z7_display_module.py with its settings-root walk
replaced by the f8 walk below: MENU > Custom Settings > f Controls, down to
g1 and back up to f8, OK (ON), down to f9 and back, OK (OFF). Each step
saves the screen, the module values (f8, f9, f10, d9, a14) and the value and
code images that Nikon's widgets hold for f7, f8, f9, f10 and g1, read from
the list's widget table (the table Nikon's getter 0x103FCF3A reads).

No camera, no card. The module's own files pass through to the emulator's
file service; the offline audit covers Z7ISO.DAT.

usage: probe_z7_iso_double_press.py --host HOST_BUILD --output .private/builds/NEW_DIR
       [--lab-root CHECKOUT_WITH_BUILT_QEMU]
The host's report must match this checkout's host sources byte for byte
(for example .private/builds/20261208-wl-iso-f8-02/existing-host-proof with
LF sources). In a worktree, point --lab-root at the main checkout, which
holds z7-qemu/.local.
"""
import argparse, json, runpy, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE_C = '''/* Private UI-only probe; never stage. Custom Settings list with the module
 * rows --wonderlantern has (a14, a15, d9, d13, f8, f9, f10) on the
 * --pixel-nikon-menu line (Starlight and trap stubs). Built by
 * tools/probe_z7_iso_double_press.py. */
#include <stdint.h>
#define Z7_VALUES_FIT_CARD 1
#define Z7_PHOTO_MENU_FULL_EVENTS 1
#define Z7_PHOTO_MENU_LABEL_REBIND 1
#define Z7_PHOTO_MENU_NATIVE_ROW 1
#define Z7_PN_ROW_STYLE 1
#define Z7_STARLIGHT 1
#define Z7_TRAP_DRY 1
#define Z7_TRAP_A14 1
#define Z7_WIDE_AF_DETECT 1
#define Z7_FOCAL_OVERLAY_PROBE 1
#define Z7_FOCAL_DISPLAY 1
#define Z7_ISO_DOUBLE_PRESS 1
#define Z7_AF_ON_FUNCTION 1
#define Z7_SUBSELECTOR_NAV 1
volatile uint32_t z7_slv_on, z7_slv_menu = 0xffffffffu;
static volatile uint32_t z7_td_enabled;
static void z7_td_set(uint32_t enabled) { z7_td_enabled = !!enabled; }
#include "%s"
'''
START = "        elif args.view == 'settings-root':"
END = "        elif args.view in ('settings-menu', 'settings-entry'):"
# Replaces the settings-root branch of tools/probe_z7_display_module.py.
F8_WALK = r'''
        elif args.view == 'settings-root':
            # --- f8 Auto ISO double-press walk (private probe; never staged) ---
            # Probe module rows as on --wonderlantern: a14 13, a15 14, d9 30, d13 34,
            # then group f reads f7 (48), f8 (49), f9 (50), f10 (51) and g1 (52), all on
            # one page of Nikon's eight-row list. Without a15 and d13 everything from
            # d9 on moves up (f8 47) and the page ends after f8.
            rd=lambda a:int.from_bytes(camera.remote.memory(a,4),'little')
            sym=lambda n:rd(base+module['symbols'][n])
            has=lambda n:n in module['symbols']
            F8=45+1+1+has('z7_wad_on')+has('z7_fdm_mode');F7,F9,F10,G1=F8-1,F8+1,F8+2,F8+3
            ROWS=51+1+1+has('z7_wad_on')+has('z7_fdm_mode')+3
            result['rows']=dict(f7=F7,f8=F8,f9=F9,f10=F10,g1=G1,list=ROWS)
            NAMES=(('f7',F7),('f8',F8),('f9',F9),('f10',F10),('g1',G1))
            def cell(r,c):
                # Nikon's widget getter 0x103FCF3A, read-only: pool+12 holds row*7+column pointers.
                pool=rd(0xa18367fc+36);table=rd(pool+12) if pool else 0
                w=rd(table+(r*7+c)*4) if table else 0
                return dict(widget=hex(w),image=hex(rd(w+8)),kind=rd(w+12),color=hex(rd(w+0x38))) if w else None
            def cells():
                return {n:dict(value=cell(r,0),code=cell(r,3)) for n,r in NAMES}
            def values():
                return {n:sym(n) for n in ('z7_iso_on','z7_iso_menu','z7_iso_ready','z7_iso_menu_toggles','z7_iso_loaded','z7_iso_saves',
                                          'z7_iso_errors','z7_afo_mode','z7_afo_menu','z7_ssn_on','z7_ssn_menu','z7_slv_on','z7_slv_menu',
                                          'z7_td_enabled','z7_wad_on','z7_wad_menu','z7_fdm_mode','z7_fdm_menu') if has(n)}
            def page_row():
                p=pages();return (p[-1]['page'],p[-1]['row'])
            soft=[]
            def expect(name,ok,detail=None):
                soft.append(dict(name=name,passed=bool(ok),**({} if detail is None else dict(detail=detail))))
                result['f8_checks']=soft;save();print(('PASS ' if ok else 'FAIL ')+name,flush=True);return ok
            def snap(tag,settle=2):
                capture(tag,settle=settle)
                d=dict(tag=tag,page_row=page_row(),values=values(),cells=cells())
                result.setdefault('f8',[]).append(d);save();return d
            def image(d,n,col):
                c=d['cells'][n][col];return int(c['image'],16) if c else None
            def tap(name,settle=1.5):
                advance(.2);camera.key(checkpoint(),name);advance(settle)
            v0=values()
            expect('starlight-list-and-f8-row-published',v0['z7_slv_menu']==0 and v0['z7_iso_menu']==0 and v0['z7_iso_ready']==1,v0)
            expect('f8-starts-OFF',v0['z7_iso_on']==0)
            meta_p=rd(0xa18367fc+40)
            expect('list-object-uses-module-meta',meta_p==base+module['symbols']['slv_meta'],hex(meta_p))
            m=struct.unpack('<7I',camera.remote.memory(meta_p,28))
            ctl={n:list(struct.unpack('<7I',camera.remote.memory(m[3]+28*r,28))) for n,r in NAMES}
            result['f_records']=ctl;result['list_rows']=m[5]&0xffff
            expect('list-has-%d-rows'%ROWS,m[5]==0x80000|ROWS,hex(m[5]))
            expect('f8-record-slot-52-f7-group-id',ctl['f8'][0]==52 and ctl['f8'][6]==0x1979,ctl['f8'])
            expect('group-f-ids-f7-f8-f9-f10-then-g1',[ctl[n][6] for n in ('f7','f8','f9','f10','g1')]==[0x1979]*4+[0x1a69])
            key('left',lambda:on_page(1));row(1,3);key('right',lambda:on_page(0x125))
            row(0x125,6);snap('01-custom-groups',settle=1)
            key('right',lambda:on_page(0x127));result['f_entry_row']=pages()[-1]['row']
            row(0x127,G1);snap('02-g1-cursor')
            row(0x127,F8);off=snap('03-f8-OFF')
            expect('cursor-on-f8',off['page_row']==(0x127,F8),off['page_row'])
            # The label is seeded when the list paints, so read it with the list open.
            length,buf,font=struct.unpack('<3I',camera.remote.memory(0xa2019e78+52*12,12))
            result['f8_label']=dict(length=length,font=font,text=camera.remote.memory(buf,32).split(b'\0',1)[0].decode('ascii','replace') if buf else None)
            expect('label-slot-52-Auto-ISO-double-press',result['f8_label']['text']=='Auto ISO double-press',result['f8_label'])
            expect('f8-OFF-value-0xD1-code-f8-0x76E',image(off,'f8','value')==0xd1 and image(off,'f8','code')==0x76e)
            expect('f7-code-f7-0x76D',image(off,'f7','code')==0x76d)
            expect('f9-OFF-code-f9-0x76F',image(off,'f9','value')==0xd1 and image(off,'f9','code')==0x76f)
            expect('f10-OFF-code-f10-0x770',image(off,'f10','value')==0xd1 and image(off,'f10','code')==0x770)
            tap('ok');on=snap('04-f8-ON')
            expect('OK-turns-f8-ON',on['values']['z7_iso_on']==1 and on['values']['z7_iso_menu_toggles']==1,on['values'])
            expect('f8-ON-value-0xD2-code-star-f8-0x7B0',image(on,'f8','value')==0xd2 and image(on,'f8','code')==0x7b0)
            expect('cursor-stays-on-f8',on['page_row']==(0x127,F8),on['page_row'])
            same=lambda a,b,names:all(a['cells'][n]==b['cells'][n] for n in names)
            expect('f9-f10-g1-widgets-unchanged-by-OK',same(on,off,('f9','f10','g1')),{n:[off['cells'][n],on['cells'][n]] for n in ('f9','f10','g1')})
            expect('f7-code-image-unchanged-by-OK',image(on,'f7','code')==image(off,'f7','code') and image(on,'f7','value')==image(off,'f7','value'))
            expect('other-module-values-unchanged',all(on['values'][k]==off['values'][k] for k in on['values'] if not k.startswith('z7_iso_')))
            a_img=Image.open(output/'03-f8-OFF.png').convert('RGB');b_img=Image.open(output/'04-f8-ON.png').convert('RGB')
            # Visible changes only (difference luminance over 16); one list row is 52 px.
            box=ImageChops.difference(a_img,b_img).convert('L').point(lambda v:255 if v>16 else 0).getbbox();result['off_on_diff_box']=box
            expect('OFF-to-ON-pixels-change-in-one-row-band',box is not None and box[3]-box[1]<=56,box)
            row(0x127,F9);snap('05-f8-ON-cursor-f9')
            row(0x127,F8);back=snap('06-f8-ON-refocused')
            expect('f8-stays-ON-after-moving-away',back['values']['z7_iso_on']==1 and image(back,'f8','value')==0xd2 and image(back,'f8','code')==0x7b0)
            tap('ok');again=snap('07-f8-OFF-again')
            expect('second-OK-turns-f8-OFF',again['values']['z7_iso_on']==0 and image(again,'f8','value')==0xd1 and image(again,'f8','code')==0x76e)
            expect('f9-f10-g1-widgets-unchanged-after-two-OKs',same(again,off,('f9','f10','g1')))
            # The emulator has no card: the worker's Z7ISO.DAT saves fail and are only
            # counted (z7_iso_errors); the offline audit covers the file itself.
            result['z7iso_dat_in_qemu']={k:again['values'][k] for k in ('z7_iso_loaded','z7_iso_saves','z7_iso_errors')}
            expect('module-values-back-to-start',all(again['values'][k]==off['values'][k] for k in again['values']
                                                     if k not in ('z7_iso_menu_toggles','z7_iso_saves','z7_iso_errors')))
            result['f8_passed']=all(c['passed'] for c in soft);save()
            check('f8-walk-expectations',result['f8_passed'])
'''


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host', type=Path, required=True, help='module host build (module-host.emulator.*)')
    p.add_argument('--output', type=Path, required=True, help='new directory under .private/builds')
    p.add_argument('--lab-root', type=Path, default=ROOT, help='checkout holding the built emulator (z7-qemu/.local)')
    a = p.parse_args()
    out = a.output.resolve()
    if not out.is_relative_to((ROOT / '.private/builds').resolve()) or out.exists():
        p.error('Choose a new directory under .private/builds')
    module = out / 'probe-module'
    module.mkdir(parents=True)
    (module / 'probe.c').write_text(PROBE_C % (ROOT / 'z7-native-modules/plugins/lcd_pixel_nikon_checkpoint.c').as_posix(),
                                    encoding='utf-8', newline='\n')
    sys.path.insert(0, str(ROOT / 'tools'))
    import build_z7_lcd_volatile as builder
    original = builder.build
    builder.build = lambda source, *x, **k: original(module / 'probe.c', *x, **k)
    sys.argv = ['build_z7_lcd_volatile.py', '--output', str(module / 'out'), '--pixel-nikon-menu']
    builder.main()
    builder.build = original
    record = module / 'out/module.json'
    meta = json.loads(record.read_text())
    meta.update(do_not_stage=True, research_probe='f8 Auto ISO double-press QEMU walk')
    record.write_text(json.dumps(meta, indent=1) + '\n')
    source = (ROOT / 'tools/probe_z7_display_module.py').read_text(encoding='utf-8').split('\n')
    start, end = source.index(START), source.index(END)
    walk = out / 'walk.py'
    walk.write_text('\n'.join(source[:start] + F8_WALK.strip('\n').split('\n') + source[end:]), encoding='utf-8', newline='\n')
    sys.path.insert(0, str(ROOT / 'z7-qemu/tools'))
    import interactive as ui
    ui.PROJECT = a.lab_root.resolve() / 'z7-qemu'
    ui.BUILD_MANIFEST = ui.PROJECT / '.local/build-manifest.json'
    sys.argv = [str(walk), '--build', str(a.host), '--module', str(module / 'out'), '--view', 'settings-root',
                '--output', str(out / 'qemu')]
    runpy.run_path(str(walk), run_name='__main__')


if __name__ == '__main__':
    main()
