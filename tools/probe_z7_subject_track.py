#!/usr/bin/env python3
"""Custom Setting a16 Subject tracking in assisted QEMU, native keys only (MIT).

As tools/probe_z7_iso_double_press.py: builds a private probe module (never
staged) from this checkout's own headers, the --pixel-nikon-menu settings line
with Starlight's Custom Settings list copy holding the module rows of
--subject-track (a14, a15, a16, d9, d13, f8, f9, f10; 59 rows), then runs
tools/probe_z7_display_module.py with its settings-root walk replaced by the
a16 walk below: MENU > Custom Settings > a Autofocus, down to a16, OK (ON),
away and back, OK (OFF). Each step saves the screen, the module values and the
value images Nikon's widgets hold for a13, a14, a15, a16 and b1.

The emulator runs no AF, so the reticle itself is not exercised here; the
offline audit (tools/audit_z7_subject_track.py) covers the tracking step.
No camera, no card.

usage: probe_z7_subject_track.py --host HOST_BUILD --output .private/builds/NEW_DIR
       [--lab-root CHECKOUT_WITH_BUILT_QEMU]
"""
import argparse, json, runpy, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE_C = '''/* Private UI-only probe; never stage. Custom Settings list with the module
 * rows --subject-track has (a14, a15, a16, d9, d13, f8, f9, f10) on the
 * --pixel-nikon-menu line (Starlight and trap stubs). Built by
 * tools/probe_z7_subject_track.py. */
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
#define Z7_SUBJECT_TRACK 1
volatile uint32_t z7_slv_on, z7_slv_menu = 0xffffffffu;
static volatile uint32_t z7_td_enabled;
static void z7_td_set(uint32_t enabled) { z7_td_enabled = !!enabled; }
#include "%s"
'''
START = "        elif args.view == 'settings-root':"
END = "        elif args.view in ('settings-menu', 'settings-entry'):"
# Replaces the settings-root branch of tools/probe_z7_display_module.py.
A16_WALK = r'''
        elif args.view == 'settings-root':
            # --- a16 Subject tracking walk (private probe; never staged) ---
            # Group a reads a13 (12), a14 (13), a15 (14), a16 (15) and b1 (16).
            rd=lambda a:int.from_bytes(camera.remote.memory(a,4),'little')
            sym=lambda n:rd(base+module['symbols'][n])
            has=lambda n:n in module['symbols']
            A13,A14,A15,A16,B1=12,13,14,15,16
            NAMES=(('a13',A13),('a14',A14),('a15',A15),('a16',A16),('b1',B1))
            def cell(r,c):
                pool=rd(0xa18367fc+36);table=rd(pool+12) if pool else 0
                w=rd(table+(r*7+c)*4) if table else 0
                return dict(widget=hex(w),image=hex(rd(w+8)),kind=rd(w+12),color=hex(rd(w+0x38))) if w else None
            def cells():
                return {n:dict(value=cell(r,0),code=cell(r,3)) for n,r in NAMES}
            def values():
                return {n:sym(n) for n in ('z7_stk_on','z7_stk_menu','z7_stk_ready','z7_stk_status','z7_stk_toggles','z7_stk_loaded',
                                          'z7_stk_saves','z7_stk_errors','z7_stk_why','z7_wad_on','z7_wad_menu','z7_slv_on','z7_slv_menu',
                                          'z7_td_enabled','z7_iso_on','z7_afo_mode','z7_ssn_on') if has(n)}
            def page_row():
                p=pages();return (p[-1]['page'],p[-1]['row'])
            soft=[]
            def expect(name,ok,detail=None):
                soft.append(dict(name=name,passed=bool(ok),**({} if detail is None else dict(detail=detail))))
                result['a16_checks']=soft;save();print(('PASS ' if ok else 'FAIL ')+name,flush=True);return ok
            def snap(tag,settle=2):
                capture(tag,settle=settle)
                d=dict(tag=tag,page_row=page_row(),values=values(),cells=cells())
                result.setdefault('a16',[]).append(d);save();return d
            def image(d,n,col):
                c=d['cells'][n][col];return int(c['image'],16) if c else None
            def tap(name,settle=1.5):
                advance(.2);camera.key(checkpoint(),name);advance(settle)
            def goto(target):
                # Nikon skips rows it hides (a13 in this emulator setup), so move one key at a
                # time until the cursor reaches the target row instead of counting row indices.
                for _ in range(40):
                    cur=page_row()[1]
                    if cur==target:return
                    key('down' if cur<target else 'up',lambda c=cur:on_page(0x127) and page_row()[1]!=c)
                raise RuntimeError('a16 walk: row %d not reached'%target)
            v0=values()
            expect('starlight-list-and-a16-row-published',v0['z7_slv_menu']==0 and v0['z7_stk_menu']==0,v0)
            expect('a16-checks-pass-in-qemu-image',v0['z7_stk_status']==0 and v0['z7_stk_ready']==1,v0)
            expect('a16-starts-OFF',v0['z7_stk_on']==0)
            meta_p=rd(0xa18367fc+40)
            expect('list-object-uses-module-meta',meta_p==base+module['symbols']['slv_meta'],hex(meta_p))
            m=struct.unpack('<7I',camera.remote.memory(meta_p,28))
            ctl={n:list(struct.unpack('<7I',camera.remote.memory(m[3]+28*r,28))) for n,r in NAMES}
            result['a_records']=ctl;result['list_rows']=m[5]&0xffff
            expect('list-has-59-rows',m[5]==0x80000|59,hex(m[5]))
            expect('a16-record-slot-58-a13-group-id',ctl['a16'][0]==58 and ctl['a16'][6]==0x19c1,ctl['a16'])
            expect('group-a-ids-a13-a14-a15-a16-then-b1',[ctl[n][6] for n in ('a13','a14','a15','a16','b1')]==[0x19c1]*4+[0x18b7])
            key('left',lambda:on_page(1));row(1,3);key('right',lambda:on_page(0x125))
            row(0x125,1);snap('01-custom-groups',settle=1)   # row 0 is the custom settings bank, a is 1 (f is 6)
            key('right',lambda:on_page(0x127));result['a_entry_row']=pages()[-1]['row']
            goto(B1);snap('02-b1-cursor')
            goto(A16);off=snap('03-a16-OFF')
            expect('cursor-on-a16',off['page_row']==(0x127,A16),off['page_row'])
            length,buf,font=struct.unpack('<3I',camera.remote.memory(0xa2019e78+58*12,12))
            result['a16_label']=dict(length=length,font=font,text=camera.remote.memory(buf,32).split(b'\0',1)[0].decode('ascii','replace') if buf else None)
            expect('label-slot-58-Subject-tracking',result['a16_label']['text']=='Subject tracking',result['a16_label'])
            length,buf,font=struct.unpack('<3I',camera.remote.memory(0xa2019e78+59*12,12))
            result['a16_code_off']=camera.remote.memory(buf,8).split(b'\0',1)[0].decode('ascii','replace') if buf else None
            expect('code-slot-59-a16',result['a16_code_off']=='a16',result['a16_code_off'])
            expect('a16-OFF-value-0xD1',image(off,'a16','value')==0xd1)
            expect('a15-OFF-value-0xD1',image(off,'a15','value')==0xd1)
            tap('ok');on=snap('04-a16-ON')
            expect('OK-turns-a16-ON',on['values']['z7_stk_on']==1 and on['values']['z7_stk_toggles']==1,on['values'])
            expect('a16-ON-value-0xD2',image(on,'a16','value')==0xd2)
            length,buf,font=struct.unpack('<3I',camera.remote.memory(0xa2019e78+59*12,12))
            result['a16_code_on']=camera.remote.memory(buf,8).split(b'\0',1)[0].decode('ascii','replace') if buf else None
            expect('code-slot-59-star-a16-when-ON',result['a16_code_on']=='*a16',result['a16_code_on'])
            expect('cursor-stays-on-a16',on['page_row']==(0x127,A16),on['page_row'])
            same=lambda a,b,names:all(a['cells'][n]==b['cells'][n] for n in names)
            expect('a13-a14-a15-b1-widgets-unchanged-by-OK',same(on,off,('a13','a14','a15','b1')),{n:[off['cells'][n],on['cells'][n]] for n in ('a13','a14','a15','b1')})
            expect('other-module-values-unchanged',all(on['values'][k]==off['values'][k] for k in on['values'] if not k.startswith('z7_stk_')))
            a_img=Image.open(output/'03-a16-OFF.png').convert('RGB');b_img=Image.open(output/'04-a16-ON.png').convert('RGB')
            box=ImageChops.difference(a_img,b_img).convert('L').point(lambda v:255 if v>16 else 0).getbbox();result['off_on_diff_box']=box
            expect('OFF-to-ON-pixels-change-in-one-row-band',box is not None and box[3]-box[1]<=56,box)
            goto(B1);snap('05-a16-ON-cursor-b1')
            goto(A16);back=snap('06-a16-ON-refocused')
            expect('a16-stays-ON-after-moving-away',back['values']['z7_stk_on']==1 and image(back,'a16','value')==0xd2)
            tap('ok');again=snap('07-a16-OFF-again')
            expect('second-OK-turns-a16-OFF',again['values']['z7_stk_on']==0 and image(again,'a16','value')==0xd1)
            expect('neighbours-unchanged-after-two-OKs',same(again,off,('a13','a14','a15','b1')))
            result['z7stk_dat_in_qemu']={k:again['values'][k] for k in ('z7_stk_loaded','z7_stk_saves','z7_stk_errors')}
            result['a16_passed']=all(c['passed'] for c in soft);save()
            check('a16-walk-expectations',result['a16_passed'])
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
    meta.update(do_not_stage=True, research_probe='a16 Subject tracking QEMU walk')
    record.write_text(json.dumps(meta, indent=1) + '\n')
    source = (ROOT / 'tools/probe_z7_display_module.py').read_text(encoding='utf-8').split('\n')
    start, end = source.index(START), source.index(END)
    walk = out / 'walk.py'
    walk.write_text('\n'.join(source[:start] + A16_WALK.strip('\n').split('\n') + source[end:]), encoding='utf-8', newline='\n')
    sys.path.insert(0, str(ROOT / 'z7-qemu/tools'))
    import interactive as ui
    ui.PROJECT = a.lab_root.resolve() / 'z7-qemu'
    ui.BUILD_MANIFEST = ui.PROJECT / '.local/build-manifest.json'
    sys.argv = [str(walk), '--build', str(a.host), '--module', str(module / 'out'), '--view', 'settings-root',
                '--output', str(out / 'qemu')]
    runpy.run_path(str(walk), run_name='__main__')


if __name__ == '__main__':
    main()
