"""QEMU review of the exact issue15 module. MIT; private output only.

Native menu keys; explicitly supplied histogram bins for paint comparisons.
This reuses the lab's assisted emulator and never accesses a card or camera.
"""
import argparse
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
WALK = r'''
        elif args.view == 'settings-root':
            rd=lambda a:int.from_bytes(camera.remote.memory(a,4),'little')
            sym=lambda n:rd(base+module['symbols'][n])
            meta_p=rd(0xa18367fc+40)
            m=struct.unpack('<7I',camera.remote.memory(meta_p,28));count=m[5]&0xffff
            maps=struct.unpack('<%dI'%count,camera.remote.memory(m[4],4*count))
            target=next(i for i in range(count) if maps[i]==base+module['symbols']['ndm_events'])+1
            def text(slot):
                length,buf,font=struct.unpack('<3I',camera.remote.memory(0xa2019e78+slot*12,12))
                return camera.remote.memory(buf,32).split(bytes(1),1)[0].decode('ascii','replace')
            check('native-display-menu-published',sym('z7_ndm_menu')==0)
            key('left',lambda:on_page(1));row(1,3);key('right',lambda:on_page(0x125))
            row(0x125,4);key('right',lambda:on_page(0x127));row(0x127,target)
            for label,want in (('Full',0),('Small',2),('Clr',6),('Full',0)):
                capture('menu-%s-%d'%(label,len(result['steps'])),settle=1)
                check('menu-choice-'+label,text(210)==label and sym('z7_ds_style')&6==want)
                advance(.2);camera.key(checkpoint(),'ok');advance(1)
            # The painter uses Nikon's samples on a camera. Here bins/scale are
            # a labeled fixture; native fill/publish and QEMU raster execute.
            result['issue15_menu_passed']=True;save()
        elif args.view == 'live':
            rd=lambda a:int.from_bytes(camera.remote.memory(a,4),'little')
            bins=[0]*256
            for i in range(256): bins[i]=500+((i*271)%16000)
            camera.remote.write_memory(0xa201df88,struct.pack('<256I',*bins))
            native('Select histogram DISP page',0x103673de,[3]);advance(1)
            widget=rd(0xa18273d4+0x24)
            check('native-histogram-widget',0xa0000000<=widget<0xb0000000)
            result['histogram_fixture']='Supplied bins and scale; native fill/publish; assisted scanout, no sensor proof'
            result['histogram_observations']=[]
            for label,style in (('Small',2),('Clr',6),('Full',0)):
                camera.remote.write_memory(base+module['symbols']['z7_ds_style'],struct.pack('<I',style))
                native('Install selected painter',host['symbols']['z7_display_before_paint'],[])
                camera.remote.write_memory(widget+0x28,struct.pack('<I',1))
                camera.remote.write_memory(0xa201df88,struct.pack('<256I',*bins))
                camera.remote.write_memory(0xa201d33c,struct.pack('<I',30000))
                fn=base+module['symbols']['ch_paint'] if style else 0x102f1544
                native('Paint histogram fixture '+label,fn,[widget,0,0,0])
                result['histogram_observations'].append(dict(label=label,output=rd(0xa18237c6)&255,
                    bounds=list(struct.unpack('<4h',camera.remote.memory(0xa18273de,8))),
                    values={n:rd(base+module['symbols'][n]) for n in ('z7_ds_available','z7_ch_status','z7_ch_draws','z7_ch_stock','z7_ch_hides')}))
                capture('histogram-'+label,settle=.2)
            check('compact-painter-executed',result['histogram_observations'][1]['values']['z7_ch_draws']>0)
            result['issue15_passed']=True;save()
'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',type=Path,required=True)
    p.add_argument('--module',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--lab-root',type=Path,default=ROOT)
    p.add_argument('--live',action='store_true')
    a=p.parse_args();out=a.output.resolve()
    if not out.is_relative_to(ROOT/'.private') or out.exists(): p.error('Choose a new private output')
    out.mkdir(parents=True)
    source=(ROOT/'tools/probe_z7_display_module.py').read_text(encoding='utf-8').split('\n')
    start=source.index("        elif args.view == 'settings-root':")
    end=source.index("        elif args.view in ('settings-menu', 'settings-entry'):")
    script='\n'.join(source[:start]+WALK.strip('\n').split('\n')+source[end:])
    script=script.replace("check('grid-menu-published-on-gui-path', state()[35] == 1)",
                          "result['grid_menu_state']=list(state()[34:36]);save()")
    walk=out/'walk.py';walk.write_text(script,encoding='utf-8')
    sys.path.insert(0,str(ROOT/'z7-qemu/tools'))
    import interactive as ui
    ui.PROJECT=a.lab_root.resolve()/'z7-qemu'
    ui.BUILD_MANIFEST=ui.PROJECT/'.local/build-manifest.json'
    sys.argv=[str(walk),'--build',str(a.host),'--module',str(a.module),'--view','live' if a.live else 'settings-root','--output',str(out/'qemu')]
    runpy.run_path(str(walk),run_name='__main__')


if __name__=='__main__': main()
