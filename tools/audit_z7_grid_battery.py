"""Compiled module 2x2 persistence and native low-battery ink audit (MIT).

Unicorn supplies files, GUI/font/pixel services and battery telemetry. No camera.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from audit_z7_display_persistence import PersistenceFixture
from audit_z7_battery_percent import ICON
from audit_z7_lcd_grid_persistence import NEW, PATHS
from build_z7_module_host import STATE
from audit_splash_image import ARGUMENTS, SAVED, STACK, STOP
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

class Fixture(PersistenceFixture):
    def call(self,address,*args):
        # Parallel lab processes can exceed the older fixture's 30s wall budget.
        # Retain its 10M instruction cap, return, stack and callee-save checks.
        u=self.u
        for reg in ARGUMENTS:u.reg_write(reg,0)
        for reg,value in zip(ARGUMENTS,args):u.reg_write(reg,value)
        guards={reg:0x51510000+i for i,reg in enumerate(SAVED)}
        for reg,value in guards.items():u.reg_write(reg,value)
        u.reg_write(UC_ARM_REG_SP,STACK);u.reg_write(UC_ARM_REG_LR,STOP|1)
        u.emu_start(address|1,STOP,timeout=90000000,count=10000000)
        assert u.reg_read(UC_ARM_REG_PC)==STOP and u.reg_read(UC_ARM_REG_SP)==STACK
        assert all(u.reg_read(reg)==value for reg,value in guards.items())
        return u.reg_read(UC_ARM_REG_R0)



def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('host','module','stock','output'): p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    h=json.loads((a.host/'module-host.emulator.json').read_text())
    m=json.loads((a.module/'module.json').read_text())
    raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    packet=(a.module/'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256']
    assert m['configuration']['grid_2x2'] and m['configuration']['battery_red']
    stock=a.stock.read_bytes(); checks=[]; sy=m['symbols']
    def check(name,good):
        assert good,name
        checks.append(name)
    for address,expected in ((0x102f412e,'96f8aa01012838d0'),(0x102f41a8,'40f21a36c8e7'),(0x102f2f9e,'a563')):
        check('stock-fingerprint-'+hex(address),stock[address-0x10020000:address-0x10020000+len(bytes.fromhex(expected))]==bytes.fromhex(expected))
    def load(files=None,corrupt=None):
        f=Fixture(raw,h,packet,files)
        f.file_paths=PATHS+NEW
        if corrupt:
            f.u.mem_write(corrupt,bytes([f.u.mem_read(corrupt,1)[0]^1]))
        check('load-'+str(len(checks)),f.call(h['symbols']['z7_module_load_once'],STATE)==8)
        f.base=f.words()[12]
        f.setword(40,8)
        f.write(f.base+sy['z7_battery_enabled'],1)
        return f
    def invoke(f,name,*args):return f.call(f.base+sy[name],*args)
    def paint(f,percent,native=1):
        f.write(0xa235aefc,percent)
        for _ in range(16):f.call(h['symbols']['z7_display_before_paint'])
        f.call(h['symbols']['z7_display_after_paint'])
        obj=f.read(f.base+sy['z7_battery_object'])
        f.write(ICON+52,0x1000);f.write(ICON+56,native)
        f.paint_calls.clear();invoke(f,'painter',obj,0,0,0)
        shapes=[struct.unpack('<24I',event[1]) for event in f.paint_calls]
        return shapes,obj
    f=load()
    for percent in (21,20,19,0,21,100):
        shapes,obj=paint(f,percent)
        ink=0x31a if percent<=20 else 1
        check('ink-'+str(percent)+'-'+str(len(checks)),all(shapes[i][13:15]==(0x1000,ink) for i in (1,3,5)))
        check('label-'+str(percent),f.labels[-1][0]==str(percent)+'%')
        check('clear-and-interior-transparent-'+str(percent),all(shapes[i][14]==0 for i in (0,2,4)))
    shapes,_=paint(f,21,0x31a)
    check('native-warning-preserved-above-threshold',shapes[-1][14]==0x31a)
    f.write(f.base+sy['z7_battery_enabled'],0)
    f.call(h['symbols']['z7_display_before_paint'])
    f.paint_calls.clear();invoke(f,'painter',obj,0,0,0)
    check('disabled-retires-to-stock',len(f.paint_calls)==2 and not f.read(obj+40))
    # Value 4 uses the existing one-line-per-axis table and existing v3 journal.
    before=list(f.file_events);invoke(f,'center')
    check('2x2-selection-no-gui-file-io',before==f.file_events)
    check('2x2-native-setting-remains-boolean',f.property_writes[-1]==(0x102d,1))
    check('2x2-model-value-4',f.read(f.base+sy['z7_menu_settings']+40)==4)
    check('2x2-one-line-per-axis',all(struct.unpack('<48H',f.u.mem_read(f.base+sy['tables']+192,96))[i] == 1 for i in (5,11,21,27,37,43)))
    check('2x2-label-present',b'2x2 grid' in packet)
    f.write(f.base+sy['sm_lcd_rows_ready'],1)
    for _ in range(4):f.call(h['symbols']['z7_module_worker_tick'])
    check('worker-saves-owned-journal',any(path in f.files for path in NEW))
    files=dict(f.files)
    del f
    import gc;gc.collect()
    cold=load(files)
    check('fresh-cpu-restores-2x2',cold.read(cold.base+sy['checkpoint_grid_value'])==4 and cold.read(cold.base+sy['z7_menu_settings']+40)==4)
    del cold;gc.collect()
    for address in (0x102f412e,0x102f4132,0x102f41a8,0x102f41ac,0x102f2f9e):
        bad=load(corrupt=address)
        check('mismatch-stays-off-'+hex(address),not bad.read(bad.base+sy['battery_red_ready']))
        shapes,_=paint(bad,20)
        check('mismatch-preserves-native-ink-'+hex(address),shapes[-1][14]==1)
        del bad;gc.collect()
    result=dict(passed=True,checks=len(checks),check_names=checks,module_sha256=m['module_sha256'],host_sha256=h['main_payload_sha256'],scope='Compiled ARM; supplied file, GUI, font, pixel and telemetry boundaries; no hardware')
    a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(passed=True,checks=len(checks))))

if __name__=='__main__':main()
