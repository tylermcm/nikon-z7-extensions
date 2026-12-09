#!/usr/bin/env python3
"""Custom Setting d18 Composition reference in assisted QEMU, native keys only (MIT).

As tools/probe_z7_subject_track.py: builds a private probe module (never
staged) on the --pixel-nikon-menu settings line with Starlight's Custom
Settings list copy holding the module rows of --comp-ref-d18 (a14, a15, a16,
d9, d13, d14-d17, d18, f8, f9, f10), then walks MENU > Custom Settings > d to
d18 and steps it with OK: OFF (Nikon's value image 0xD1), 25%, 50%, 75%
(text in Nikon's row font) and OFF again. Each step saves the screen, the
module values and the value/code widgets of d17, d18 and e1.

The reference picture itself is not drawn here (no Z7REF1.RFG in the QEMU
file fixture); tools/audit_z7_comp_ref_d18.py covers loading and drawing.
No camera, no card.

usage: probe_z7_comp_ref_d18.py --host HOST_BUILD --output .private/builds/NEW_DIR
       [--lab-root CHECKOUT_WITH_BUILT_QEMU]
"""
import argparse, json, runpy, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE_C = '''/* Private UI-only probe; never stage. Custom Settings list with the module
 * rows --subject-track has (a14, a15, a16, d9, d13, f8, f9, f10) on the
 * --pixel-nikon-menu line (Starlight and trap stubs). Built by
 * tools/probe_z7_comp_ref_d18.py. */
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
#define Z7_TYPE_A_HORIZON 1
#define Z7_COMPACT_HISTOGRAM 1
#define Z7_SETTINGS_ROW_STYLE 1
#define Z7_NATIVE_PLACEMENT 1
#define Z7_COMP_REF 1
#define Z7_COMP_REF_ROW 1
#include "module.h"
#include "%s"
volatile uint32_t z7_slv_on, z7_slv_menu = 0xffffffffu;
static volatile uint32_t z7_td_enabled;
static void z7_td_set(uint32_t enabled) { z7_td_enabled = !!enabled; }
#include "%s"
'''
START = "        elif args.view == 'settings-root':"
END = "        elif args.view in ('settings-menu', 'settings-entry'):"
# Replaces the settings-root branch of tools/probe_z7_display_module.py.
D18_WALK = r'''
        elif args.view == 'settings-root':
            # --- d18 Composition reference walk (private probe; never staged) ---
            rd=lambda a:int.from_bytes(camera.remote.memory(a,4),'little')
            sym=lambda n:rd(base+module['symbols'][n])
            has=lambda n:n in module['symbols']
            meta_p=rd(0xa18367fc+40)
            m=struct.unpack('<7I',camera.remote.memory(meta_p,28));ROWS=m[5]&0xffff
            maps=struct.unpack('<%dI'%ROWS,camera.remote.memory(m[4],4*ROWS))
            D18=next(i for i in range(ROWS) if maps[i]==base+module['symbols']['crm_events'])
            D17,E1=D18-1,D18+1
            NAMES=(('d17',D17),('d18',D18),('e1',E1))
            def cell(r,c):
                pool=rd(0xa18367fc+36);table=rd(pool+12) if pool else 0
                w=rd(table+(r*7+c)*4) if table else 0
                return dict(widget=hex(w),image=hex(rd(w+8)),kind=rd(w+12),color=hex(rd(w+0x38))) if w else None
            def cells():
                return {n:dict(value=cell(r,0),code=cell(r,3)) for n,r in NAMES}
            def values():
                return {n:sym(n) for n in ('z7_cr_level','z7_crm_menu','z7_crm_steps','z7_cr_loads','z7_cr_status','z7_slv_menu',
                                          'z7_ndm_menu','z7_stk_on','z7_wad_on') if has(n)}
            def text(slot):
                length,buf,font=struct.unpack('<3I',camera.remote.memory(0xa2019e78+slot*12,12))
                return camera.remote.memory(buf,32).split(b'\\0',1)[0].decode('ascii','replace') if buf else None
            def page_row():
                p=pages();return (p[-1]['page'],p[-1]['row'])
            soft=[]
            def expect(name,ok,detail=None):
                soft.append(dict(name=name,passed=bool(ok),**({} if detail is None else dict(detail=detail))))
                result['d18_checks']=soft;save();print(('PASS ' if ok else 'FAIL ')+name,flush=True);return ok
            def snap(tag,settle=2):
                capture(tag,settle=settle)
                d=dict(tag=tag,page_row=page_row(),values=values(),cells=cells(),texts={s:text(s) for s in (212,213,214)})
                result.setdefault('d18',[]).append(d);save();return d
            def tap(name,settle=1.5):
                advance(.2);camera.key(checkpoint(),name);advance(settle)
            def goto(target):
                for _ in range(60):
                    cur=page_row()[1]
                    if cur==target:return
                    key('down' if cur<target else 'up',lambda c=cur:on_page(0x127) and page_row()[1]!=c)
                raise RuntimeError('d18 walk: row %d not reached'%target)
            v0=values();result['rows']=dict(list=ROWS,d17=D17,d18=D18,e1=E1)
            expect('list-and-d18-published',v0['z7_slv_menu']==0 and v0['z7_crm_menu']==0 and v0['z7_ndm_menu']==0,v0)
            expect('d18-starts-OFF-nothing-loaded',v0['z7_cr_level']==0 and v0['z7_cr_loads']==0,v0)
            key('left',lambda:on_page(1));row(1,3);key('right',lambda:on_page(0x125))
            row(0x125,4);snap('01-custom-groups',settle=1)   # bank 0, a 1, b 2, c 3, d 4
            key('right',lambda:on_page(0x127))
            goto(D18);off=snap('02-d18-OFF')
            expect('cursor-on-d18',off['page_row']==(0x127,D18),off['page_row'])
            expect('label-Composition-reference',off['texts'][212]=='Composition reference',off['texts'])
            expect('code-text-d18',off['texts'][213]=='d18',off['texts'])
            c=off['cells']['d18']['value']
            expect('OFF-is-nikon-value-image-0xD1',c and c['kind']!=2 and int(c['image'],16)==0xd1,c)
            seen=[]
            for want,label in ((1,'25%'),(2,'50%'),(3,'75%')):
                tap('ok');d=snap('03-d18-%s'%label.rstrip('%'))
                c=d['cells']['d18']['value'];seen.append(d)
                expect('OK-steps-to-%s'%label,d['values']['z7_cr_level']==want and d['texts'][214]==label and c and c['kind']==2 and
                       int(c['image'],16)==214,dict(level=d['values']['z7_cr_level'],text=d['texts'][214],cell=c))
                expect('code-star-d18-at-%s'%label,d['texts'][213]=='*d18',d['texts'][213])
                expect('d18-%s-reads-no-file-in-qemu'%label,d['values']['z7_cr_status'] in (0,2),d['values'])
            tap('ok');back=snap('04-d18-OFF-again')
            c=back['cells']['d18']['value']
            expect('fourth-OK-back-to-OFF-image',back['values']['z7_cr_level']==0 and c and c['kind']!=2 and int(c['image'],16)==0xd1,c)
            expect('code-text-d18-again',back['texts'][213]=='d18')
            same=lambda a,b,names:all(a['cells'][n]==b['cells'][n] for n in names)
            expect('d17-e1-widgets-unchanged',same(back,off,('d17','e1')) and all(same(s,off,('d17','e1')) for s in seen))
            expect('other-module-values-unchanged',all(back['values'][k]==off['values'][k] for k in ('z7_stk_on','z7_wad_on') if k in back['values']))
            expect('cursor-stays-on-d18',back['page_row']==(0x127,D18),back['page_row'])
            result['d18_passed']=all(c['passed'] for c in soft);save()
            check('d18-walk-expectations',result['d18_passed'])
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
    (module / 'probe.c').write_text(PROBE_C % ((ROOT / 'z7-native-modules/plugins/comp_ref.h').as_posix(),
                                               (ROOT / 'z7-native-modules/plugins/lcd_pixel_nikon_checkpoint.c').as_posix()),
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
    meta.update(do_not_stage=True, research_probe='d18 Composition reference QEMU walk')
    record.write_text(json.dumps(meta, indent=1) + '\n')
    source = (ROOT / 'tools/probe_z7_display_module.py').read_text(encoding='utf-8').split('\n')
    start, end = source.index(START), source.index(END)
    walk = out / 'walk.py'
    text = '\n'.join(source[:start] + D18_WALK.strip('\n').split('\n') + source[end:])
    # Native placement removes the module's own Display settings group, so no grid
    # menu is registered with the host and there is nothing to commit: the shared
    # check then only requires that none was registered (state word 34 is 0).
    old = "check('grid-menu-published-on-gui-path', state()[35] == 1)"
    assert old in text
    text = text.replace(old, "result['grid_menu_state']=list(state()[34:36]);save();check('grid-menu-published-on-gui-path', state()[35] == 1 or state()[34] == 0)")
    walk.write_text(text, encoding='utf-8', newline='\n')
    sys.path.insert(0, str(ROOT / 'z7-qemu/tools'))
    import interactive as ui
    ui.PROJECT = a.lab_root.resolve() / 'z7-qemu'
    ui.BUILD_MANIFEST = ui.PROJECT / '.local/build-manifest.json'
    sys.argv = [str(walk), '--build', str(a.host), '--module', str(module / 'out'), '--view', 'settings-root',
                '--output', str(out / 'qemu')]
    runpy.run_path(str(walk), run_name='__main__')


if __name__ == '__main__':
    main()
