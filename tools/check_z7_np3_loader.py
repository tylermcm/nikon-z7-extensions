#!/usr/bin/env python3
"""Run the Z7 C 3.80 picture-control file parser on NP3 files, offline.

The camera lists a PICCONnn.NP3 under Manage Picture Control > Load/save
only when its parser (0x101F0252) returns 1. This runs that routine from the
stock firmware image in Unicorn with its four file calls answered from the
given bytes, and checks known-bad controls are refused, so a pass means
something. It does not prove how the camera renders the look.
"""
import argparse
import json
import struct
from pathlib import Path

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

BASE = 0x10020000
PARSE = 0x101F0252
OPEN, SEEK, READ, CLOSE = 0x102D8566, 0x102D86E6, 0x102D86D8, 0x102D85F2
CACHE = 0x101E9F76
FILE_OK = 0x4390080
STOP = 0x0FFF0000


def parse_on_z7(image, data):
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(BASE, (len(image) + 0xFFFF) & ~0xFFFF)
    u.mem_write(BASE, image)
    u.mem_map(0xA0000000, 0x04000000)
    u.mem_map(STOP, 0x10000)
    u.mem_map(0x20000000, 0x100000)
    path, out = 0x20020000, 0x20010000
    u.mem_write(path, b'B:\\NIKON\\CUSTOMPC\\PICCON01.NP3\0')
    pos = [0]

    def ret(v):
        u.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR) | 1)

    def hook(uc, addr, size, _):
        r1, r2, r3 = (uc.reg_read(x) for x in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        if addr == OPEN:
            pos[0] = 0; ret(FILE_OK)
        elif addr == SEEK:
            pos[0] = r1 if r2 == 0 else (len(data) + r1 if r2 == 2 else pos[0] + r1)
            if r3:
                uc.mem_write(r3, struct.pack('<I', pos[0] & 0xFFFFFFFF))
            ret(1)
        elif addr == READ:
            chunk = data[pos[0]:pos[0] + r2]
            uc.mem_write(r1, chunk); pos[0] += len(chunk)
            if r3:
                uc.mem_write(r3, struct.pack('<I', len(chunk)))
            ret(FILE_OK if len(chunk) == r2 else 0)
        elif addr in (CLOSE, CACHE):
            ret(0)

    for a in (OPEN, SEEK, READ, CLOSE, CACHE):
        u.hook_add(UC_HOOK_CODE, hook, begin=a, end=a)
    u.reg_write(UC_ARM_REG_SP, 0x200F0000)
    u.reg_write(UC_ARM_REG_R0, path)
    u.reg_write(UC_ARM_REG_R1, out)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    try:
        u.emu_start(PARSE | 1, STOP, count=5_000_000)
    except UcError as e:
        return {'accepted': False, 'fault': str(e)}
    return {'accepted': u.reg_read(UC_ARM_REG_R0) == 1,
            'name': bytes(u.mem_read(out, 20)).split(b'\0')[0].decode('ascii', 'replace'),
            'base': struct.unpack('<H', bytes(u.mem_read(out + 0x50, 2)))[0]}


def controls(good):
    def patch(off, new):
        b = bytearray(good); b[off:off + len(new)] = new; return bytes(b)
    return {'bad-magic': patch(0, b'XCP\0'), 'version-0200': patch(12, b'0200'),
            'truncated': good[:150], 'no-terminator': good[:-4]}


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--stock-main', type=Path, required=True, help='Z7 C 3.80 main firmware image')
    p.add_argument('--reference', type=Path, required=True, help='an NP3 the camera itself saved')
    p.add_argument('files', nargs='+', type=Path)
    a = p.parse_args()
    image = a.stock_main.read_bytes()
    ref = a.reference.read_bytes()
    checks = {'camera-saved-reference-accepted': parse_on_z7(image, ref)['accepted']}
    for k, b in controls(ref).items():
        checks['control-%s-refused' % k] = not parse_on_z7(image, b)['accepted']
    files = {}
    for f in a.files:
        r = parse_on_z7(image, f.read_bytes())
        files[f.name] = r
        checks['%s-accepted' % f.name] = r['accepted']
    print(json.dumps({'passed': all(checks.values()), 'checks': checks, 'files': files}, indent=2))
    raise SystemExit(0 if all(checks.values()) else 1)


if __name__ == '__main__':
    main()
