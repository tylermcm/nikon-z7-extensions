"""Read stock playback slot and boot-initialized RAM tables in QEMU (MIT).

No module file fixture or explicit guest writes. All dumps stay private.
"""
import argparse,hashlib,json,sys,threading
from pathlib import Path
from build_z7_module_host import ROOT,validate_candidate
from probe_z7_module_host import HostCamera
from prepare_flash_review import require_private_output
sys.path.insert(0,str(ROOT/'z7-qemu/tools'))
import interactive as ui

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--host',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);out.mkdir(parents=True)
    ui.FIRMWARE=a.host/'module-host.emulator.main.bin';ui.FIRMWARE_REPORT=a.host/'module-host.emulator.json'
    ui.STOCK_CONTAINER=ROOT/'.private/stock/Z_7_0380.bin';ui.validate_firmware=validate_candidate
    HostCamera.module_fixture=None;camera=HostCamera(0,profile='shooting')
    timer=threading.Timer(300,lambda:camera.proc.terminate() if camera.proc and camera.proc.poll() is None else None);timer.daemon=True;timer.start()
    raw=ui.FIRMWARE.read_bytes();checks={};result=dict(assisted_qemu=True,camera_access=False,guest_writes=False)
    try:
        camera.boot_shooting()
        if camera.running:camera.pause()
        slot=int.from_bytes(camera.remote.memory(0xa288f2f0,4),'little');checks['native-slot']=slot==0x102b5461
        result['slot']=hex(slot);result['tables']={}
        for name,ram,rom,n in [('A',0xa18e4224,0x11f80438,0x3e4),('B-struct',0xa18e4658,0x11f8086c,0x1d8)]:
            data=camera.remote.memory(ram,n);expected=raw[rom-0x10020000:rom-0x10020000+n]
            (out/(name+'-RAM.bin')).write_bytes(data);(out/(name+'-ROM.bin')).write_bytes(expected)
            checks[name+'-equals-ROM']=data==expected
            result['tables'][name]=dict(ram=hex(ram),rom=hex(rom),bytes=n,sha256=hashlib.sha256(data).hexdigest(),
                differing_offsets=[i for i,(x,y) in enumerate(zip(data,expected)) if x!=y])
        result.update(passed=all(checks.values()),count=len(checks),checks=checks,host_main_sha256=hashlib.sha256(raw).hexdigest())
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');assert result['passed'],result
        print(json.dumps(result),flush=True)
    finally:timer.cancel();camera.close_guest()

if __name__=='__main__':main()
