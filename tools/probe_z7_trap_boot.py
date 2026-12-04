"""Read AF callback slot and switch handles after an assisted stock Z7 boot (MIT).

No module fixture, guest writes or camera access. Private boot evidence only.
"""
import argparse,hashlib,json,sys,threading
from pathlib import Path
from build_z7_module_host import ROOT,validate_candidate
from probe_z7_module_host import HostCamera
from prepare_flash_review import require_private_output
sys.path.insert(0,str(ROOT/'z7-qemu/tools'))
import interactive as ui

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);out.mkdir(parents=True)
    ui.FIRMWARE=a.host/'module-host.emulator.main.bin';ui.FIRMWARE_REPORT=a.host/'module-host.emulator.json'
    ui.STOCK_CONTAINER=ROOT/'.private/stock/Z_7_0380.bin';ui.validate_firmware=validate_candidate
    HostCamera.module_fixture=None
    camera=HostCamera(0,profile='shooting')
    timer=threading.Timer(300,lambda:camera.proc.terminate() if camera.proc and camera.proc.poll() is None else None);timer.daemon=True;timer.start()
    try:
        camera.boot_shooting()
        if camera.running:camera.pause()
        slot=int.from_bytes(camera.remote.memory(0xa1882a78,4),'little')
        handles=[int.from_bytes(camera.remote.memory(addr,4),'little') for addr in (0xa18b89d0,0xa18b89d4,0xa18b89d8)]
        checks={'AF-slot-native':slot==0x10061673,'three-nonzero-switch-handles':all(handles),'three-distinct-switch-handles':len(set(handles))==3}
        result=dict(passed=all(checks.values()),count=len(checks),checks=checks,slot=hex(slot),handles=[hex(v) for v in handles],
                    host_main_sha256=hashlib.sha256(ui.FIRMWARE.read_bytes()).hexdigest(),assisted_qemu=True,camera_access=False,guest_writes=False)
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');assert result['passed'],result
        print(json.dumps(result),flush=True)
    finally:
        timer.cancel();camera.close_guest()

if __name__=='__main__':main()
