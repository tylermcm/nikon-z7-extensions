"""Offline assisted-QEMU host boot matrix (SPDX-License-Identifier: GPL-2.0-or-later).

Original kernel/UI and host code run. Files and directory-list outcomes are
supplied at the native dispatcher. Names/callback parsing are proved separately
in Unicorn. No real card, updater, camera, RF or firmware write.
"""
import argparse, hashlib, io, json, struct, sys, threading, time
from PIL import Image
from pathlib import Path
from build_z7_module_host import ROOT, STATE
from module_file_fixture import ModuleFileFixture, ModuleFileRemote
sys.path.insert(0,str(ROOT/'z7-qemu/tools'))
import interactive as ui

class Files(ModuleFileFixture):
    def __init__(self,packet,update):
        super().__init__(packet or bytes(64))
        self.has_module=bool(packet);self.update=update;self.module_finished=False
    def request(self,remote,pointer):
        data=remote.memory(pointer,168);w=struct.unpack('<42I',data);op=data[0x9c]
        if op==24:
            path=remote.memory(w[0x74//4],16).split(b'\0',1)[0].decode()
            self.events.append(dict(operation='list',path=path,flags=data[0x78],task_priority=int.from_bytes(remote.memory(STATE+8,4),'little'),supplied=True))
            if self.update and self.update.startswith(path):
                # Explicit supplied result; real callback/matcher runs in Unicorn.
                remote.write_memory(STATE+224,struct.pack('<I',1))
            return 0
        if op in (5,16):
            ptr=w[4]
            if 0x10020000<=ptr<0x12000000 or 0xa1800000<=ptr<0xc0000000:
                name=remote.memory(ptr,32).split(b'\0',1)[0]
                if name==b'A:\\Z7APP.BIN' and not self.has_module:
                    self.events.append(dict(operation='missing-module'));return 0x80000010
                if name!=b'A:\\Z7APP.BIN':return None
        result=super().request(remote,pointer)
        if self.finished:self.module_finished=True;self.finished=False
        return result

class Camera(ui.Camera):
    fixture=None;result_address=None;waited=False
    def update(self,**values):
        super().update(**values)
        if values.get('message'):print(values['message'],flush=True)
    def run_to(self,address):
        self.remote.sock.settimeout(30)
        self.remote.refresh_fixture_breakpoint()
        return super().run_to(address)
    def continue_guest(self):
        if not self.waited:
            self.waited=True
            state=struct.unpack('<64I',self.remote.memory(STATE,256))
            if state[10] in (0,1) and state[17]<100:self.run_to(self.result_address&~1)
            self.loader_seconds=time.perf_counter()-self.boot_started
        return super().continue_guest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--module',type=Path);p.add_argument('--update')
    a=p.parse_args();out=a.output.resolve();assert out.is_relative_to(ROOT/'.private') and not out.exists();out.mkdir(parents=True)
    report=json.loads((a.build/'module-host.emulator.json').read_text());raw=(a.build/'module-host.emulator.main.bin').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==report['main_payload_sha256']
    ui.FIRMWARE=a.build/'module-host.emulator.main.bin';ui.FIRMWARE_REPORT=a.build/'module-host.emulator.json'
    ui.STOCK_CONTAINER=ROOT/'.private/stock/Z_7_0380.bin'
    ui.validate_firmware=lambda *args,**kw:dict(modified=True,camera_verified=False)
    fixture=Files(a.module.read_bytes() if a.module else None,a.update)
    class BoundRemote(ModuleFileRemote):
        def __init__(self,port):super().__init__(port,fixture)
    ui.Remote=BoundRemote
    camera=Camera(0,profile='menu');camera.result_address=report['symbols']['z7_module_result']
    result=dict(main_sha256=report['main_payload_sha256'],update=a.update,module=str(a.module) if a.module else None,scope=__doc__,passed=False)
    def save():(out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    def stop():
        if camera.proc and camera.proc.poll() is None:camera.proc.terminate()
    watchdog=threading.Timer(50,stop);watchdog.start()
    try:
        camera.boot();time.sleep(2);camera.pause()
        state=struct.unpack('<64I',camera.remote.memory(STATE,256))
        result.update(status=state[10],attempts=state[17],loader_ran=state[17]>0,loaded=bool(state[12]),
            loader_result_seconds=camera.loader_seconds,priority=state[2],module_result=state[16],state=list(state))
        draws=[]
        for attempt in range(10):
            camera.refresh()
            pixels=Image.open(io.BytesIO(camera.png)).convert("RGB").tobytes()
            bright=sum(v>48 for v in pixels)
            draws.append(dict(attempt=attempt,bright_channels=bright))
            if bright>100000:break
            camera.continue_guest();time.sleep(1);camera.pause()
        (out/'menu.png').write_bytes(camera.png)
        result['draws']=draws
        result['frame_sha256']=hashlib.sha256(camera.png).hexdigest()
        result['app']=camera.remote.memory(0xa1829af4,1).hex()
        ctype=int.from_bytes(camera.remote.memory(0xa29f8fb8,4),'little')
        result['ctype_pointer']=hex(ctype)
        if ctype:
            table=camera.remote.memory(ctype,256)
            result['native_ASCII_lowercase_fold']=all(table[x]&8 for x in range(97,123))
        result['ui_reached_menu']=bright>100000
        # MENU was injected by the native boot flow; screenshots require review.
        result['passed']=result['ui_reached_menu'] and (state[10]==12 if a.update and report.get('hardened') else state[10]==8 if a.module else state[10]==1)
    except Exception as error:
        result['error']=repr(error)
        try:
            camera.remote.sock.settimeout(3)
            if camera.running:camera.pause()
            result['failure_state']=list(struct.unpack('<64I',camera.remote.memory(STATE,256)))
            result['failure_registers']=camera.remote.registers()
        except Exception as snapshot_error:result['snapshot_error']=repr(snapshot_error)
    finally:
        watchdog.cancel();result['events']=fixture.events;result['session_directory']=str(camera.directory);save()
        try:camera.close_guest()
        except Exception:stop()
    print(json.dumps({k:v for k,v in result.items() if k not in ('state','events','scope')}),flush=True)
    if not result['passed']:raise SystemExit(1)

if __name__=='__main__':main()
