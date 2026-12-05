"""Scoped offline API44 hardened-host audit (SPDX-License-Identifier: MIT).

Executes original Z7 wrappers and compiled host/module code. Kernel, filesystem,
heap and UI boundaries are supplied. Firmware pages are read/execute only.
Private auditor scripts are reused for patch windows and absent-module states.
No camera, card, updater, flash writer or real scheduler is exercised.
"""
import argparse
import ast
import contextlib
import hashlib
import importlib
import io
import json
from pathlib import Path
import struct
import sys

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
from unicorn import UC_HOOK_CODE, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import *
from audit_z7_module_host import HostFixture
from audit_grid_native_value import NativeValueGrid
from audit_splash_image import BASE, MEM, STACK, STOP
from build_z7_module import pack_module
from build_z7_module_host import ROOT, STATE, CURSOR, validate_candidate
from prepare_flash_review import require_private_output


class FastFixture(HostFixture):
    """Retain native execution; hook only supplied service boundaries."""
    def __init__(self, raw, report, packet=b'', present=None, close_error=False):
        super().__init__(raw, report, packet)
        self.present, self.update_close_error = present, close_error
        self.update_fd = False
        self.scan_error=0
        self.long_name=None;self.entry_directory=False
        # Native C locale table observed after assisted QEMU startup.
        # Both the original matcher and original case-fold table execute/read.
        put(self.u,0xa29f8fb8,0x11e9c0b1)
        self.u.mem_protect(BASE, (len(raw)+4095)&~4095, UC_PROT_READ | UC_PROT_EXEC)
        self.u.hook_del(self.native_code_hook)
        boundaries = (0x1016fe38, 0x1016fe4a, 0x10239398, 0x1027beae,
            0x10035fdc, 0x10035e6c, 0x10035e48, 0x10036440, 0x102697f4, 0x1017089c,
            0x101e3bb8, 0x101e3da0, 0x1017081e, 0x101f50cc, 0x101e9f9a, 0x101e9fd0,
            report['symbols']['z7_module_result'] & ~1)
        for entry in set(boundaries) | set(self.cache_pcs):
            self.u.hook_add(UC_HOOK_CODE, self.hook, begin=entry, end=entry)

    def hook(self, u, address, size, context):
        if address == 0x101f50cc:
            u.mem_write(u.reg_read(UC_ARM_REG_R0),bytes(8))
            self.events.append(('clock',0))
            self.ret(0)
            return
        if address == 0x1027beae:
            message = u.reg_read(UC_ARM_REG_R0)
            words = struct.unpack('<42I', u.mem_read(message, 168))
            op = bytes(u.mem_read(message+0x9c, 1))[0]
            if op == 24 and self.report.get('update_guard_directory_scan'):
                path=self.cstring(words[0x74//4])
                self.events.append(('update-scan',path,bytes(u.mem_read(message+0x78,1))[0]))
                if self.scan_error:
                    self.ret(self.scan_error);return
                if self.present and self.present.startswith(path) and '\\' not in self.present[len(path):]:
                    entry=MEM+0x38000;u.mem_write(entry,bytes(0x220));u.mem_write(entry,self.present[len(path):].encode()+b'\0')
                    if self.long_name:u.mem_write(entry+14,self.long_name.encode('utf-16le')+bytes(2))
                    if self.entry_directory:u.mem_write(entry+0x20e,bytes([0x10]))
                    # Redirect into real callback, then supply the dispatch
                    # return through a tiny guest trampoline. Never nest emu_start.
                    trampoline=MEM+0x3a000
                    code=bytes(Ks(KS_ARCH_ARM,KS_MODE_THUMB).asm('pop {r1,lr}; movs r0,#0; bx lr',trampoline)[0])
                    u.mem_write(trampoline,code)
                    sp=u.reg_read(UC_ARM_REG_SP)-8
                    u.mem_write(sp,struct.pack('<2I',0,u.reg_read(UC_ARM_REG_LR)))
                    u.reg_write(UC_ARM_REG_SP,sp);u.reg_write(UC_ARM_REG_LR,trampoline|1)
                    u.reg_write(UC_ARM_REG_R0,entry);u.reg_write(UC_ARM_REG_PC,words[0x7c//4])
                    return
                self.ret(0)
                return
            if op == 5:
                name = self.cstring(words[4])
                if name != 'A:\\Z7APP.BIN':
                    assert words[5:7] == (0, 0), 'Update probe is not read-only'
                    self.events.append(('update-probe' if name in self.report.get('update_guard_names',[]) else 'missing-settings', name, 0, 0))
                    self.update_fd = name == self.present
                    self.ret(7 if self.update_fd else 0x80000010)
                    return
            if self.update_fd and op in (16, 6):
                if op == 16:
                    u.mem_write(words[0x54//4]+0x218, struct.pack('<Q', 123))
                else:
                    self.events.append(('update-close', words[7]))
                    self.update_fd = False
                self.ret(0x80000041 if op == 6 and self.update_close_error else 0)
                return
        super().hook(u, address, size, context)

    def call(self, address, *args):
        # Larger real modules run CRC twice. Scoped native execution remains
        # bounded, while avoiding a Python callback on each CRC instruction.
        u = self.u
        regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        for r in regs:
            u.reg_write(r, 0)
        for r, v in zip(regs, args):
            u.reg_write(r, v)
        saved = {r: 0x51510000+i for i,r in enumerate(range(UC_ARM_REG_R4, UC_ARM_REG_R11+1))}
        for r,v in saved.items():
            u.reg_write(r,v)
        u.reg_write(UC_ARM_REG_SP,STACK)
        u.reg_write(UC_ARM_REG_LR,STOP|1)
        u.emu_start(address|1,STOP,timeout=30000000,count=150000000)
        assert u.reg_read(UC_ARM_REG_PC)==STOP and u.reg_read(UC_ARM_REG_SP)==STACK
        assert all(u.reg_read(r)==v for r,v in saved.items())
        return u.reg_read(UC_ARM_REG_R0)


def put(u, address, value):
    u.mem_write(address, struct.pack('<I',value))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args = parser.parse_args()
    out = require_private_output(args.output)
    out.mkdir(parents=True)
    build = args.build
    raw = (build/'module-host.emulator.main.bin').read_bytes()
    report = json.loads((build/'module-host.emulator.json').read_text())
    stock = (ROOT/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    installed_dir = ROOT/'.private/builds/20261124-host-display-current-01'
    installed = (installed_dir/'module-host.emulator.main.bin').read_bytes()
    installed_report = json.loads((installed_dir/'module-host.emulator.json').read_text())
    assert report.get('hardened') and report['api_bytes']==44
    checks, traces = [], []
    def check(name, condition):
        assert condition,name
        checks.append(name)
        print(name,flush=True)
    check('main-fingerprint',hashlib.sha256(raw).hexdigest()==report['main_payload_sha256'])
    check('unchanged-patch-sites-and-original-bytes',
        [(e['offset'],e['size'],e['expected_hex']) for e in report['edits']]==
        [(e['offset'],e['size'],e['expected_hex']) for e in installed_report['edits']])
    check('state-256-and-cache-line-reservation',report['state_bytes']==256)
    # Opcode scan uses decoded instructions, not a raw byte-pattern claim.
    cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB);cs.skipdata=True
    start=int(report['host_address'],16)
    instructions=list(cs.disasm(raw[start-BASE:start-BASE+report['host_bytes']],start))
    check('no-exclusive-instructions',not any(i.mnemonic.startswith(('ldrex','strex','clrex')) for i in instructions))
    packet=(ROOT/'.private/research/20261204-hardened-host/probe.BIN').read_bytes()
    def fixture(**kw):
        return FastFixture(raw,report,packet,**kw)
    if report.get('update_guard_directory_scan'):
        rows=json.loads((ROOT/'.private/research/20261204-hardened-host/round2/patterns.json').read_text())
        for pattern in sorted({x['pattern'] for x in rows}):
            name='A:\\'+pattern.replace('?','1')
            for variant in (name,name.lower().replace('a:', 'A:')):
                f=fixture(present=variant)
                check('update-pattern-'+variant,f.call(report['symbols']['z7_module_load_once'],STATE)==12 and not f.open_count and not f.allocations)
        for folder in ('A:\\firmware\\','B:\\','B:\\firmware\\'):
            f=fixture(present=folder+'Z_7_0381.BIN')
            if folder.startswith('B:'):f.u.mem_write(0xa18d1ad8,bytes([2]))
            check('update-location-'+folder,f.call(report['symbols']['z7_module_load_once'],STATE)==12)
        f=fixture();f.scan_error=0x80000041
        check('uncertain-scan-refuses-module',f.call(report['symbols']['z7_module_load_once'],STATE)==1 and not f.open_count)
        f.scan_error=0;f.present='A:\\Z_7_0381.BIN'
        check('next-attempt-rechecks-updates',f.call(report['symbols']['z7_module_load_once'],STATE)==12 and not f.open_count)
        for pattern in sorted({x['pattern'] for x in rows}):
            f=fixture(present='A:\\'+pattern.replace('?','1').replace('.BIN','.BIM'))
            check('near-miss-extension-'+pattern,f.call(report['symbols']['z7_module_load_once'],STATE)==8)
        f=fixture(present='A:\\Z_7_03~1.BIN');f.long_name='Z_7_0381 updated.bin'
        check('matching-short-alias-with-LFN-refused',f.call(report['symbols']['z7_module_load_once'],STATE)==12)
        f=fixture(present='A:\\EG161080.BIN');f.entry_directory=True
        check('updater-directory-entry-is-excluded',f.call(report['symbols']['z7_module_load_once'],STATE)==8)
        f=fixture(present='A:\\Z_7_0380.BIN.old')
        check('update-near-miss-loads',f.call(report['symbols']['z7_module_load_once'],STATE)==8)
        f=fixture()
        check('update-absent-loads',f.call(report['symbols']['z7_module_load_once'],STATE)==8)
    else:
        raise AssertionError('Round-2 directory guard required')
    check('clean-invalidate-after-reads',any(e[0]=='native-invalidate-line' for e in f.cache))
    f=fixture();put(f.u,CURSOR,STATE)
    check('stale-workspace-cursor-refused',f.call(report['symbols']['z7_module_load_once'],STATE)==11 and not f.events)
    f=fixture();f.call(report['symbols']['z7_autoop_init'])
    created=next(e for e in f.events if e[0]=='create')
    check('priority-40-and-original-stack',created[1][3:5]==(40,8192))
    baseline=FastFixture(installed,installed_report,packet);baseline.call(installed_report['symbols']['z7_autoop_init'])
    old=next(e for e in baseline.events if e[0]=='create')
    check('only-task-priority-field-changed',created[1][0]==old[1][0] and created[1][2]==old[1][2] and created[1][4:]==old[1][4:] and created[2]==old[2])
    # A >64 KiB image with a larger zero tail exercises CRC, copy, zero and
    # streaming read yield sites; native code still performs each operation.
    payload=bytearray(131072);payload[:128]=packet[64:192]
    struct.pack_into('<I',payload,68,len(payload))
    big=pack_module(payload,131072,0,(68,72))
    f=FastFixture(raw,report,big)
    check('chunked-yields-load',f.call(report['symbols']['z7_module_load_once'],STATE)==8)
    check('crc-copy-zero-and-read-yields',sum(e==('delay',1) for e in f.events)>=11)
    too_large=pack_module(packet[64:192],2<<20,0,(68,72))
    f=FastFixture(raw,report,too_large)
    check('two-MiB-cap-before-body-allocation',f.call(report['symbols']['z7_module_load_once'],STATE)==6 and len(f.allocations)==1 and not f.live)

    f=fixture();f.setword(0,0x01000102);f.setword(8,40)
    f.u.reg_write(UC_ARM_REG_R0,STATE);f.u.reg_write(UC_ARM_REG_SP,STACK);f.u.reg_write(UC_ARM_REG_LR,STOP|1)
    f.u.emu_start(report['symbols']['z7_module_worker'],0,timeout=10000000,count=10000000)
    check('native-priority-40-to-28-before-worker-park',f.result_seen and f.words()[2]==28 and ('priority',0x01000102,28) in f.events and f.events[-1]==('delay',1000))
    # Native wrapper returns previous priority and clamps requested range.
    f=fixture();f.setword(0,0x01000102);f.setword(8,40)
    check('native-priority-wrapper-returns-old-value',f.call(0x101707fa,STATE,28)==40 and f.words()[2]==28)
    # Continued below: native nested reads, all no-module entries, differential
    # patch windows, real frozen modules and independent candidate validation.
    run_bridges(raw,report,stock,out,check)
    modules=[ROOT/'.private/builds/20261204-starlight-03/Z7APP.BIN',
             ROOT/'.private/builds/20261203-pixel-merge-nefx-02/Z7APP.BIN',
             ROOT/'.private/builds/20261125-lcd-folder-playback-02/Z7APP.BIN']
    for path in modules:
        data=path.read_bytes();prefix=hashlib.sha256(data).hexdigest()[:8];results=[]
        for image,meta in ((installed,installed_report),(raw,report)):
            f=FastFixture(image,meta,data)
            f.u.mem_map(0xa1910000,0xff0000);f.u.mem_map(0xa2a00000,0x600000)
            result=f.call(meta['symbols']['z7_module_load_once'],STATE)
            f.setword(40,8)
            entered=[]
            f.u.hook_add(UC_HOOK_CODE,lambda *unused:entered.append(True),begin=f.words()[49]&~1,end=f.words()[49]&~1)
            before=len(f.events)
            f.call(meta['symbols']['z7_module_worker_tick'])
            check('frozen-module-idle-worker-'+prefix+('-hardened' if meta.get('hardened') else '-installed'),f.words()[51]==0 and len(entered)==1)
            results.append(dict(status=result,worker_returned=True,worker_events=f.events[before:],events=f.events,registration=list(f.words()[22:53]),module_result=f.words()[16]))
        traces.append(dict(module=prefix,results=results))
        check('frozen-module-load-'+prefix,results[0]['status']==results[1]['status']==8
              and results[0]['module_result']==results[1]['module_result']==0
              and results[0]['registration']==results[1]['registration'] and results[0]['worker_events']==results[1]['worker_events'])
    check('independent-main-and-EG-validation',validate_candidate(build/'module-host.emulator.main.bin',
          build/'module-host.emulator.json',ROOT/'.private/stock/Z_7_0380.bin')['independently_rebuilt'])
    # Positive validation above rebuilds independently. Isolate the file checks
    # below so corruption cases do not repeatedly compile an unchanged host.
    from unittest.mock import patch
    import build_z7_module_host as builder
    mutation=out/'eg-mutation';mutation.mkdir()
    main=mutation/'module-host.emulator.main.bin'
    meta=mutation/'module-host.emulator.json'
    eg=mutation/'module-host.emulator.eg.bin'
    main.write_bytes(raw);meta.write_text(json.dumps(report))
    original=(build/'module-host.emulator.eg.bin').read_bytes()
    broken=bytearray(original);broken[-1]^=1;eg.write_bytes(broken)
    with patch.object(builder,'build_image',return_value=(original,report)):
        for label in ('tampered','missing'):
            if label=='missing':eg.unlink()
            refused=False
            try:validate_candidate(main,meta,ROOT/'.private/stock/Z_7_0380.bin')
            except ValueError:refused=True
            check('EG-'+label+'-refused',refused)
    result=dict(passed=True,count=len(checks),checks=checks,traces=traces,
        main_sha256=report['main_payload_sha256'],scope=__doc__,
        held_key_bypass='Omitted: no proved boot-time input lifetime and conflict-free button',
        camera_access=False,card_access=False,flashing_cleared=False)
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PASSED',len(checks))


# Bridge test functions are defined separately to keep scope explicit.

def run_bridges(raw,report,stock,out,check):
    symbols=report['symbols']
    ks=Ks(KS_ARCH_ARM,KS_MODE_THUMB)
    callback,record=MEM+0x10000,MEM+0x30000
    def ready(f):
        f.u.mem_map(0xa1910000,0x7f0000)
        f.setword(48,callback);f.setword(52,callback);f.setword(56,4096)
        f.setword(92,1)
        f.u.mem_write(0xa1829af4,bytes([13]))
        put(f.u,0xa20207bc+13*4,0xa182d16c)
    # Each callback recursively invokes its own C host bridge. Widget and
    # histogram share one gate. Other bridges must return their native value.
    contracts=[('z7_display_grid_source',104,None,(),0x1064fd90),
        ('z7_display_grid_geometry',108,None,(),None),
        ('z7_display_scalar',112,None,(5,77),77),
        ('z7_display_histogram_gate',116,None,(2,),1),
        ('z7_display_before_paint',120,None,(),None),
        ('z7_display_after_paint',124,None,(),None),
        ('z7_display_before_update',144,148,(),None),
        ('z7_display_disp_cycle',152,156,(),0),
        ('z7_display_after_gui_update',160,164,(),None),
        ('z7_display_information_cycle',172,176,(),0),
        ('z7_display_before_information_update',180,184,(),1)]
    for name,offset,registered,args,expected in contracts:
        f=FastFixture(raw,report);ready(f)
        f.setword(offset,callback|1)
        if registered is not None:f.setword(registered,1)
        body=f"push {{r4,lr}}; ldr r4,={record}; ldr r0,[r4]; adds r0,#1; str r0,[r4]; movs r0,#5; movs r1,#77; ldr r3,={symbols[name]}; blx r3; str r0,[r4,#4]; movs r0,#2; pop {{r4,pc}}"
        if name=='z7_display_histogram_gate':body=body.replace('movs r0,#5','movs r0,#2')
        f.u.mem_write(callback,bytes(ks.asm(body,callback)[0]))
        f.call(symbols[name],*args)
        count,nested=struct.unpack('<2I',f.u.mem_read(record,8))
        check('nested-native-fallback-'+name,count==1 and (expected is None or nested==expected)
              and bytes(f.u.mem_read(STATE+212,12))==bytes(12))
    f=FastFixture(raw,report);ready(f)
    f.setword(112,callback+0x101);f.setword(144,callback|1);f.setword(148,1)
    f.u.mem_write(callback+0x100,bytes(ks.asm('movs r0,#9; bx lr',callback+0x100)[0]))
    body=f'push {{r4,lr}}; movs r0,#5; movs r1,#1; ldr r3,={symbols["z7_display_scalar"]}; blx r3; ldr r1,={record}; str r0,[r1]; pop {{r4,pc}}'
    f.u.mem_write(callback,bytes(ks.asm(body,callback)[0]));f.call(symbols['z7_display_before_update'])
    check('cross-bridge-scalar-override-remains-nine',int.from_bytes(f.u.mem_read(record,4),'little')==9)
    # Real indexed property read through the firmware-wide 0x10070234 patch.
    f=NativeValueGrid(raw);f.u.mem_map(STATE,4096)
    f.u.mem_protect(BASE,(len(raw)+4095)&~4095,UC_PROT_READ|UC_PROT_EXEC)
    f.initialize();f.set_raw(1)
    put(f.u,CURSOR,STATE+256);put(f.u,STATE+32,0x5a37484d)
    for off in range(240,256,4):put(f.u,STATE+off,0xa5a5a5a5)
    put(f.u,STATE+48,callback);put(f.u,STATE+56,4096);put(f.u,STATE+92,1);put(f.u,STATE+112,callback|1)
    body=f"push {{r4,lr}}; ldr r4,={record}; ldr r0,[r4]; adds r0,#1; str r0,[r4]; movw r0,#0x102d; ldr r1,={record+8}; ldr r3,=0x10070235; blx r3; str r0,[r4,#4]; movs r0,#9; pop {{r4,pc}}"
    f.u.mem_write(callback,bytes(ks.asm(body,callback)[0]))
    check('nested-real-scalar-read',f.call(0x10070234,0x102d,record+16)==1 and f.word(record)==1
          and f.word(record+4)==1 and f.word(record+8)==1 and f.word(record+16)==9 and f.word(STATE+212)==0)
    # Module asks to skip information update by changing the native context.
    f=FastFixture(raw,report);ready(f);f.setword(180,callback|1);f.setword(184,1)
    code=f"ldr r0,=0xa1829af4; movs r1,#0; strb r1,[r0]; bx lr"
    f.u.mem_write(callback,bytes(ks.asm(code,callback)[0]))
    check('information-skip-returns-zero',f.call(symbols['z7_information_update_bridge'],0xabcdef)==0)

    audit_root=ROOT/'.private/review/20261204-firmware-audit/scripts'
    tree=ast.parse((audit_root/'fw-audit-boot/nomodule.py').read_text())
    state_fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='state')
    scope={};exec(compile(ast.Module(body=[state_fn],type_ignores=[]),'<private no-module state contracts>','exec'),scope)
    entries=next(ast.literal_eval(n.iter) for n in ast.walk(tree) if isinstance(n,ast.For)
                 and isinstance(n.target,ast.Tuple) and isinstance(n.target.elts[0],ast.Name) and n.target.elts[0].id=='name')
    for kind in ('zero','nofile','initfail','loaded-noreg','stale-ready-noimage'):
        for name,args,expected in entries:
            f=FastFixture(raw,report);f.u.mem_write(STATE,struct.pack('<64I',*scope['state'](kind)))
            before=bytes(f.u.mem_read(STATE,256));v=f.call(symbols[name],*args)
            check('absent-'+kind+'-'+name,(expected is None or v==expected)
                  and not f.events and before==bytes(f.u.mem_read(STATE,256)))
    # Reuse the auditors' seeded differential harness and window contracts.
    sys.path.insert(0,str(audit_root/'fw-audit-sites'))
    diff=importlib.import_module('diff')
    diff.MOD=raw+bytes(2)
    diff.REC=report
    original_make=diff.make
    def rx_make(image,seed,state_mode):
        u=original_make(image,seed,state_mode)
        put(u,CURSOR,STATE+256)
        u.mem_protect(BASE,(len(image)+4095)&~4095,UC_PROT_READ|UC_PROT_EXEC)
        return u
    diff.make=rx_make
    namespace=dict(vars(diff))
    src=(audit_root/'fw-audit-sites/cases.py').read_text().split('for k in (which or cases):')[0]
    capture=io.StringIO()
    with contextlib.redirect_stdout(capture):
        exec(compile(src,'<private patch-window cases>','exec'),namespace)
        for name,case in namespace['cases'].items():
            c=dict(case)
            diff.compare(name,c.pop('start'),c.pop('exits'),c.pop('stubs'),trials=4,**c)
    log=capture.getvalue();(out/'patch-windows.log').write_text(log)
    check('nine-case-groups-cover-ten-display-windows',log.count('0 differing;')==9 and 'DIFF' not in log and 'err=None' in log)
    wrapper_tree=ast.parse((audit_root/'fw-audit-sites/wrappers.py').read_text())
    wrapper_fn=next(n for n in wrapper_tree.body if isinstance(n,ast.FunctionDef) and n.name=='wcompare')
    exec(compile(ast.Module(body=[wrapper_fn],type_ignores=[]),'<private pointer-window cases>','exec'),namespace)
    capture=io.StringIO()
    with contextlib.redirect_stdout(capture):
        for name,orig,bridge,strict in [('gui',0x1030db42,symbols['z7_gui_update_bridge'],True),
                ('information',0x102fda08,symbols['z7_information_update_bridge'],True)]:
            namespace['wcompare'](name,orig,bridge&~1,trials=4,strict=strict)
    log=capture.getvalue();(out/'pointer-windows.log').write_text(log)
    check('two-display-pointer-windows-stock-vs-hardened',log.count('0 differing;')==2 and 'DIFF' not in log)
    # AUTOOP intentionally creates a task. Its native function has no input
    # arguments, so comparing arbitrary incoming r0-r3 as inputs is invalid.
    # Reuse the auditors' AUTOOP ABI/result test, including supplied creation.
    namespace['REC']=report
    capture=io.StringIO()
    with contextlib.redirect_stdout(capture):
        exec(compile((audit_root/'fw-audit-sites/autoop.py').read_text(),'<private AUTOOP cases>','exec'),namespace)
    log=capture.getvalue();(out/'autoop-window.log').write_text(log)
    check('autoop-pointer-native-result-and-callee-state',namespace['bad']==0)

    f=FastFixture(raw,report)
    check('cold-window-native-register-and-flag-contract',f.call(0x101e3d94)==STATE and f.heap_observation==
        dict(r0=STATE,r1=CURSOR,r2=0x22334455,r3=0x66778899,flags=0xf8000000))


if __name__=='__main__':
    main()
