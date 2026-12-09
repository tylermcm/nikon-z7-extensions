"""Render f8 with native keys in assisted QEMU; no camera or card (MIT)."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import time
import threading
from build_z7_module_host import validate_candidate
from probe_z7_module_host import HostCamera, ui
from module_file_fixture import ModuleFileRemote
from settings_file_fixture import SettingsFileFixture
from probe_z7_display_module import DisplayCamera


def verify_pixels(folder):
    from PIL import Image
    frames=[Image.open(folder/(name+'.png')).convert('RGB') for name in ('f8-off','f8-on','f8-off-again')]
    value=[im.crop((623,426,701,475)).tobytes() for im in frames]
    # Nikon may repaint the row background shade; compare the solid native
    # purple code ink, not the background or its antialias fringe.
    badge=[]
    for im in frames:
        data=im.crop((73,374,116,423)).tobytes()
        badge.append(bytes((r,g,b)==(184,144,248) for r,g,b in zip(data[0::3],data[1::3],data[2::3])))
    checks=[dict(name='visible-value-changes-to-ON',passed=value[0]!=value[1]),
            dict(name='visible-value-restores-OFF',passed=value[0]==value[2]),
            dict(name='native-f7-badge-preserved',passed=sum(badge[0])>100 and badge[0]==badge[1]==badge[2])]
    assert all(c['passed'] for c in checks),checks
    return checks


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('host','module','lab-root','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True)
    meta=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(packet).hexdigest()==meta['module_sha256']
    ui.FIRMWARE=a.host/'module-host.emulator.main.bin';ui.FIRMWARE_REPORT=a.host/'module-host.emulator.json'
    ui.STOCK_CONTAINER=a.lab_root/'.private/stock/Z_7_0380.bin'
    zig=a.lab_root/'.private/toolchain/zig-x86_64-windows-0.15.2/zig.exe'
    ui.validate_firmware=lambda f,r,s:validate_candidate(f,r,s,zig=zig)
    ui.PROJECT=a.lab_root/'z7-qemu';ui.BUILD_MANIFEST=ui.PROJECT/'.local/build-manifest.json'
    fixture=SettingsFileFixture(packet)
    fixture.paths += (b'A:\\Z7ISO0.DAT', b'A:\\Z7ISO1.DAT')
    class BoundRemote(ModuleFileRemote):
        def __init__(self,port):
            for attempt in range(3):
                try:super().__init__(port,fixture);return
                except (TimeoutError,ConnectionRefusedError):time.sleep(.1)
            raise TimeoutError('QEMU debugger did not become available')
    ui.Remote=BoundRemote
    HostCamera.module_fixture=fixture
    host=json.loads(ui.FIRMWARE_REPORT.read_text())
    HostCamera.module_result_address=host['symbols']['z7_module_result'];HostCamera.module_waited=False
    camera=DisplayCamera(0,profile='shooting')
    result=dict(module_sha256=meta['module_sha256'],host_sha256=host['main_payload_sha256'],checks=[],camera_access=False)
    def save():(a.output/'result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    def advance(seconds=.4):
        if camera.running:camera.pause()
        camera.remote.fixture_stop_requested=False
        timer=threading.Timer(seconds,camera.remote.request_fixture_stop);timer.daemon=True
        camera.remote.send('c');camera.running=True;timer.start()
        try:camera.receive_stop()
        finally:
            timer.cancel();timer.join(1);camera.remote.fixture_stop_requested=False
        return camera.run_to(0x100531bc)
    def word(at):return int.from_bytes(camera.remote.memory(at,4),'little')
    def pages():
        at=word(0xa181f91c)
        stride,capacity,count,data=struct.unpack('<4I',camera.remote.memory(at,16))
        assert 0<=count<=min(capacity,20)
        out=[]
        for i in range(count):
            obj=word(data+i*stride)
            row=sum(struct.unpack('<HH',camera.remote.memory(obj+22,4)))
            out.append((word(obj)>>16,row))
        return out
    def key(k,expected=None):
        for _ in range(3):
            advance(.2)
            if camera.running:camera.pause()
            camera.key(camera.run_to(0x100531bc),k)
            for _ in range(12):
                advance(.3)
                if expected is None or expected():return
        raise AssertionError(('key did not settle',k,pages()))
    def frame(name):
        advance(1)
        camera.refresh();(a.output/(name+'.png')).write_bytes(camera.png)
        pool=word(0xa18367fc+36)
        widgets=[]
        for col in ((0,3) if pool else ()):
            answer=ui.call_fixture(camera.remote,camera.run_to(0x100531bc),0x103fcf5d,bytes(8),[pool,45,col])
            at=int(answer['return_r0'],16)
            widgets.append(dict(column=col,address=hex(at),words=list(struct.unpack('<26I',camera.remote.memory(at,104))) if at else []))
        result.setdefault('frames',[]).append(dict(name=name,widgets=widgets,flags=word(base+meta['symbols']['z7_menu_settings'])))
        save()
    try:
        camera.boot(announce_ready=False);advance()
        base=word(0xa9700000+48)
        assert base
        assert word(base+meta['symbols']['z7_iso_ready'])==1
        for _ in range(20):
            if word(0xa9700000+35*4):break
            advance()
        print('Initial pages',pages(),flush=True)
        frame('initial-menu')
        key('left',lambda:pages()[-1][0]==1)
        for target in range(1,4):key('down',lambda t=target:pages()[-1]==(1,t))
        key('right',lambda:pages()[-1][0]==0x125)
        for target in range(1,7):key('down',lambda t=target:pages()[-1]==(0x125,t))
        key('right',lambda:pages()[-1][0]==0x127)
        print('Controls pages',pages(),flush=True)
        frame('controls-entry')
        while pages()[-1][1]<45:
            target=pages()[-1][1]+1
            key('down',lambda t=target:pages()[-1]==(0x127,t))
        result['pages']=pages()
        frame('f8-off')
        result['before_flags']=word(base+meta['symbols']['z7_menu_settings'])
        key('ok',lambda:bool(word(base+meta['symbols']['z7_menu_settings'])&4));frame('f8-on')
        result['after_flags']=word(base+meta['symbols']['z7_menu_settings'])
        result['checks'].append(dict(name='native-OK-enables-f8',passed=bool(result['after_flags']&4) and not result['before_flags']&4))
        key('ok',lambda:not word(base+meta['symbols']['z7_menu_settings'])&4);frame('f8-off-again')
        result['checks'].append(dict(name='native-OK-disables-f8',passed=not word(base+meta['symbols']['z7_menu_settings'])&4))
        result['checks'].extend(verify_pixels(a.output))
        result['passed']=all(c['passed'] for c in result['checks']);save()
        assert result['passed'],result
    finally:
        if getattr(camera,'live_log',None) and camera.live_log.exists():
            (a.output/'qemu-console.log').write_bytes(camera.live_log.read_bytes())
        camera.close_guest()
    print(json.dumps(dict(passed=result['passed'],checks=len(result['checks']),module_sha256=meta['module_sha256'])))
if __name__=='__main__':main()
