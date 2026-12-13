"""Photo highlights menu/live state in assisted QEMU (MIT).

The emulator does not rasterize the native warning plane. Do not synthesize
stripes in captured images: record the real guest state and unchanged scanout.
"""
import argparse
from pathlib import Path
import runpy
import struct
import sys

ROOT=Path(__file__).resolve().parents[1]
WALK=r'''
        elif args.view == 'settings-root':
            rd=lambda a:int.from_bytes(camera.remote.memory(a,4),'little')
            sym=lambda n:rd(base+module['symbols'][n])
            mp=rd(0xa18367fc+40);m=struct.unpack('<7I',camera.remote.memory(mp,28));count=m[5]&0xffff
            maps=struct.unpack('<%dI'%count,camera.remote.memory(m[4],4*count))
            first=next(i for i in range(count) if maps[i]==base+module['symbols']['ndm_events'])
            def text(slot):
                n,p,font=struct.unpack('<3I',camera.remote.memory(0xa2019e78+slot*12,12))
                return camera.remote.memory(p,n).decode('ascii','replace')
            check('group-d-published',sym('z7_ndm_menu')==0)
            check('default-off-248',sym('z7_ph_value')==4)
            key('left',lambda:on_page(1));row(1,3);key('right',lambda:on_page(0x125))
            row(0x125,4);key('right',lambda:on_page(0x127));row(0x127,first+4+int(module['configuration'].get('comp_ref',False)))
            for label,want in (('OFF',4),('1',5),('2',6),('OFF',4)):
                capture('photo-highlights-'+label)
                check('pattern-'+label,sym('z7_ph_value')==want and text(223)==label)
                advance(.2);camera.key(checkpoint(),'ok');advance(1)
            # Leave pattern 1 saved and walk every threshold.
            row(0x127,first+5+int(module['configuration'].get('comp_ref',False)))
            for index,label in ((1,'248'),(2,'235'),(3,'224'),(4,'213'),(5,'202'),(6,'191'),(7,'180'),(0,'255'),(1,'248')):
                capture('threshold-'+label+'-'+str(len(result['steps'])))
                check('threshold-'+label,sym('z7_ph_value')==1+(index<<2) and text(224)==label)
                if len(result['steps'])<13:
                    advance(.2);camera.key(checkpoint(),'ok');advance(1)
            advance(1)
            result['saved_zebra_record']={str(k):v.hex() for k,v in fixture.files.items() if k==len(fixture.paths)-1}
            check('choice-written-to-modeled-file',bool(result['saved_zebra_record']))
        elif args.view == 'live':
            rd=lambda a:int.from_bytes(camera.remote.memory(a,4),'little')
            result['raster_limitation']='QEMU scanout does not implement the native highlight-warning plane'
            result['photo_highlights']=[]
            for label,value in (('OFF',4),('pattern1',5),('pattern2',6),('OFF-restored',4)):
                camera.remote.write_memory(base+module['symbols']['z7_ph_value'],struct.pack('<I',value))
                capture('live-'+label,settle=1)
                result['photo_highlights'].append(dict(label=label,values={n:rd(base+module['symbols'][n]) for n in
                    ('z7_ph_value','z7_ndm_menu','z7_highlight_gui_epoch','z7_highlight_worker_eligible','z7_highlight_owned_applied','z7_highlight_owned_parked')},
                    selector=camera.remote.memory(0xa180a568,1).hex(),native_state=hex(rd(0xa180a588))))
                save()
'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',type=Path,required=True);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--live',action='store_true')
    a=p.parse_args();out=a.output.resolve()
    if out.exists() or not out.is_relative_to(ROOT/'.private'):p.error('Choose a new private output')
    out.mkdir(parents=True)
    # Extend the lab's in-memory file fixture with exactly the owned zebra name.
    import settings_file_fixture as fs
    parent=fs.SettingsFileFixture
    class ZebraFiles(parent):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            self.paths=self.paths+(b'A:\\Z7ZBR.DAT',)
        def request(self,remote,pointer):
            packet=remote.memory(pointer,168)
            words=struct.unpack('<42I',packet)
            operation=packet[156]
            handle=self.handles.get(words[7])
            if operation in (8,9) and handle and self.paths[handle['slot']]==b'A:\\Z7ZBR.DAT':
                address,capacity,count_address=words[10:13]
                assert capacity==(64 if operation==8 else 16)
                assert address%64==0 and self.ram(address,capacity) and count_address%4==0 and self.ram(count_address,4)
                assert handle['writable']==(operation==9)
                if operation==9:
                    assert handle['position']==0
                    data=remote.memory(address,16)
                    self.files[handle['slot']]=data
                else:
                    data=self.files[handle['slot']][handle['position']:handle['position']+capacity]
                    if data:remote.write_memory(address,data)
                handle['position']+=len(data)
                remote.write_memory(count_address,struct.pack('<I',len(data)))
                self.events.append(dict(component='photo-highlights',operation='read' if operation==8 else 'write',bytes=len(data)))
                return 0
            return super().request(remote,pointer)
    fs.SettingsFileFixture=ZebraFiles
    source=(ROOT/'tools/probe_z7_display_module.py').read_text(encoding='utf-8').split('\n')
    start=source.index("        elif args.view == 'settings-root':")
    end=source.index("        elif args.view in ('settings-menu', 'settings-entry'):")
    script='\n'.join(source[:start]+WALK.strip('\n').split('\n')+source[end:])
    script=script.replace("check('grid-menu-published-on-gui-path', state()[35] == 1)","result['grid_menu_state']=list(state()[34:36]);save()")
    walk=out/'walk.py';walk.write_text(script,encoding='utf-8',newline='\n')
    sys.argv=[str(walk),'--build',str(a.host),'--module',str(a.module),'--view','live' if a.live else 'settings-root','--output',str(out/'qemu')]
    runpy.run_path(str(walk),run_name='__main__')


if __name__=='__main__':main()
