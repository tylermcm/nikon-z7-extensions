"""Emulator test bench for a top (shoulder) display picture splash.

The top display is drawn by the companion MCU firmware ex1610. MAIN only sends
it a 112-byte state snapshot (SPI0, channel 8, tag 4). A picture splash
therefore needs a modified ex1610. This tool builds such a modification IN
MEMORY ONLY and checks it in Unicorn. It writes no update container and
flashes nothing.

What it does:
  1. Loads the user's own extracted ex1610 image (pinned SHA-256).
  2. Runs ex1610's own startup table (copy / decompress / zero) so the
     renderer's initialized data is the firmware's own.
  3. Builds a patch: the compositor entry (0x080289F8) branches to a hook in
     an all-zero flash gap. The hook copies a 1-bit 128x96 splash bitmap
     into the framebuffer when snapshot byte 4 equals SPLASH_MAGIC. Otherwise
     it replays the two displaced instructions and returns to stock code.
     Snapshot byte 4 is carried by MAIN's packer (from the top-display
     model record byte 0) and is not one of the 65 fields the MCU validates
     or draws.
  4. Feeds frames through the stock path: wire frame -> receive
     (0x080274BC) -> publish (0x08029854) -> compositor. It compares stock
     and patched output: identical when the trigger is off, the exact
     bitmap when it is on.
  5. Reports the CRC-16/XMODEM a resealed update module would need (the
     stock trailer is verified with the same algorithm).

Nikon images rendered here are private: output must go under .private/.
The bitmap is original art made below, or a PNG you supply.
"""
import argparse
import hashlib
import json
import random
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FLASH = 0x08000000
FLASH_SIZE = 0x80000
SRAM = 0x20000000
SRAM_SIZE = 0x40000
STOP = 0x2003EFF0
STACK = 0x2003B000
EX1610_SHA = 'be90188211f7899cf974255a9c1527f589a5b5129e4cfc2d61efc545ea8fd42e'
STOCK_TRAILER_CRC = 0x79AC  # big-endian trailer of the stock module in Z_7_0380.bin

STARTUP_TABLE = 0x080038CC
STARTUP_COPY, STARTUP_DECOMPRESS, STARTUP_ZERO = 0x08003894, 0x08003838, 0x080038B0
RECEIVE, PUBLISH, PUBLISH_ARG = 0x080274BC, 0x08029854, 0x20013A86
PUBLISHED_STATE = 0x2001822C
COMPOSITOR = 0x080289F8
VALIDATOR = 0x08027538
EVENT_POST = 0x0802155A
FB_ADDR = 0x20030800
STATE_ADDR = 0x20030000

# Stock compositor prologue that the hook displaces (6 bytes).
STOCK_PROLOGUE = bytes.fromhex('2de9f041' '344e')  # push.w {r4-r8,lr}; ldr r6,[pc,#0xd0]
PROLOGUE_LITERAL = 0x08028AD0  # literal loaded by the displaced ldr
# Zero gap 0x08049658..0x0807FFE0 (no code or data references it). The cave
# sits in flash sector 6 so that sector 7, which holds the commit/version
# marker at 0x0807FFF0 and the footer block at 0x0807FF80, stays identical.
CAVE = 0x08050000
# STM32F2/F4 512 KiB layout: sectors 0-3 16 KiB, 4 64 KiB, 5-7 128 KiB.
SECTORS = [(0x08000000 + 0x4000 * i, 0x4000) for i in range(4)] + [(0x08010000, 0x10000)] + \
    [(0x08020000 + 0x20000 * i, 0x20000) for i in range(3)]
VERSION_GOLDEN, VERSION_MARKER, MAIN_VERSION_READ = 0x080037F0, 0x0807FFF0, 0x08003700
EX_FILE_SIZE = 0x80002
SPLASH_MAGIC = 0x5A
TRIGGER_OFFSET = 4

# 65 validated fields (validator 0x08027538) and their allowed values.
FIELDS = {}
for o in (0xc, 0xd, 0xe, 0x18, 0x19, 0x1a, 0x1b, 0x24, 0x2c, 0x2d, 0x2f, 0x38, 0x40,
          0x48, 0x4a, 0x58, 0x5a, 0x64, 0x65):
    FIELDS[o] = list(range(5))
for o in (0x14, 0x20, 0x32, 0x52, 0x6a, 5, 0x25, 0x2e, 0x39, 0x49, 0x6b, 0x6d):
    FIELDS[o] = [0, 1]
for o in (0x21, 0x22):
    FIELDS[o] = list(range(16)) + [255]
for o in (0x10, 0x11, 0x12, 0x1f, 0x30, 0x31, 0x4c, 0x4d, 0x4e, 0x4f, 0x50, 0x51, 0x68, 0x69):
    FIELDS[o] = list(range(10)) + [255]
for o in (0x13, 0x1d, 0x1e, 0x5b, 0x5d, 0x67):
    FIELDS[o] = list(range(10)) + [255, 11]
FIELDS[0x5c] = list(range(10)) + [255, 11, 12]
for o, n in ((0xa, 4), (0xf, 9), (0x1c, 6), (0x3a, 6), (0x4b, 4), (0x59, 4), (0x66, 9), (0x6c, 4)):
    FIELDS[o] = list(range(n))


def crc16_xmodem(data):
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def wire_frame(payload):
    """MAIN's SPI0 frame layout as captured in QEMU: header, payload, trailer, checksum."""
    if len(payload) != 112 or payload[0] != 4:
        raise ValueError('tag 4 payload must be 112 bytes')
    frame = bytearray(256)
    frame[0:4] = bytes((8, 2, 112, 0))
    frame[8:120] = payload
    frame[252] = frame[253] = 1
    frame[255] = (255 - sum(frame)) & 255
    return bytes(frame)


def parse_wire(frame):
    if len(frame) != 256 or frame[0] != 8 or struct.unpack_from('<H', frame, 2)[0] != 112 or frame[8] != 4:
        raise ValueError('not a channel 8 / tag 4 frame')
    if sum(frame) & 255 != 255 or not frame[252] >= frame[253] > 0:
        raise ValueError('bad checksum or trailer')
    return frame[8:120]


def splash_bitmap(png=None):
    """128x96 1bpp, MSB first, 16 bytes per row. Original art unless a PNG is given."""
    from PIL import Image, ImageDraw, ImageFont
    if png:
        image = Image.open(png).convert('L').resize((128, 96))
        image = image.point(lambda v: 255 if v >= 128 else 0)
    else:
        image = Image.new('L', (128, 96), 0)
        draw = ImageDraw.Draw(image)
        draw.rectangle((1, 1, 126, 94), outline=255, width=2)
        draw.text((64, 36), 'Z7', font=ImageFont.load_default(size=34), fill=255, anchor='mm')
        draw.text((64, 72), 'EXTENSIONS', font=ImageFont.load_default(size=13), fill=255, anchor='mm')
    out = bytearray(1536)
    pixels = image.load()
    for y in range(96):
        for x in range(128):
            if pixels[x, y]:
                out[y * 16 + x // 8] |= 0x80 >> (x % 8)
    return bytes(out)


def build_patch(image, bitmap):
    """Return (patched image, list of (address, old, new) changes)."""
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    if image[COMPOSITOR - FLASH:COMPOSITOR - FLASH + 6] != STOCK_PROLOGUE:
        raise ValueError('compositor prologue differs from the pinned image')
    literal = struct.unpack_from('<I', image, PROLOGUE_LITERAL - FLASH)[0]
    back = (COMPOSITOR + 6) | 1
    bitmap_at = CAVE + 0x100

    def load(reg, value):
        return f'movw {reg}, #{value & 0xFFFF:#x}; movt {reg}, #{value >> 16:#x}; '
    hook = (f'ldrb r2, [r1, #{TRIGGER_OFFSET}]; cmp r2, #{SPLASH_MAGIC:#x}; beq splash; '
            'push.w {r4, r5, r6, r7, r8, lr}; '
            + load('r6', literal) + load('ip', back) + 'bx ip; '
            'splash: ' + load('r2', bitmap_at) + 'mov.w r3, #1536; '
            'copy: ldr ip, [r2], #4; str ip, [r0], #4; subs r3, r3, #4; bne copy; bx lr')
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    code = bytes(ks.asm(hook, CAVE)[0])
    if len(code) > 0x100:
        raise ValueError('hook too large')
    branch = bytes(ks.asm(f'b.w {CAVE:#x}', COMPOSITOR)[0]) + bytes.fromhex('00bf')  # + nop
    patched = bytearray(image)
    cave = CAVE - FLASH
    span = 0x100 + len(bitmap)
    if any(patched[cave:cave + span]):
        raise ValueError('code cave is not empty')
    patched[cave:cave + len(code)] = code
    patched[cave + 0x100:cave + 0x100 + len(bitmap)] = bitmap
    entry = COMPOSITOR - FLASH
    patched[entry:entry + 6] = branch
    changes = [(i + FLASH) for i in range(len(image)) if image[i] != patched[i]]
    return bytes(patched), dict(hook_bytes=len(code), branch=branch.hex(), literal=hex(literal),
                                changed_bytes=len(changes),
                                changed_ranges=[hex(min(changes)), hex(max(changes))])


class Mcu:
    """ex1610 renderer functions in Unicorn (function-level, not a full MCU)."""
    def __init__(self, image):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
        from unicorn import UC_PROT_READ, UC_PROT_EXEC
        from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.uc.mem_map(FLASH, FLASH_SIZE)
        self.uc.mem_write(FLASH, image)
        self.uc.mem_protect(FLASH, FLASH_SIZE, UC_PROT_READ | UC_PROT_EXEC)
        self.uc.mem_map(SRAM, SRAM_SIZE)
        self.events = 0

        def skip_event(uc, address, size, user):
            self.events += 1
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        self.uc.hook_add(UC_HOOK_CODE, skip_event, begin=EVENT_POST, end=EVENT_POST)
        for index in range(32):
            src, dst, length, function = struct.unpack_from('<4I', image, STARTUP_TABLE - FLASH + 16 * index)
            if src == 0:
                break
            if not SRAM <= dst <= dst + length <= SRAM + SRAM_SIZE:
                raise ValueError('startup entry outside SRAM')
            if function not in (STARTUP_COPY, STARTUP_DECOMPRESS, STARTUP_ZERO):
                raise ValueError('unknown startup routine')
            self.call(function, 0 if function == STARTUP_ZERO else src, dst, length)
        else:
            raise ValueError('startup table has no terminator')

    def call(self, address, *args):
        from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                                       UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self.uc.reg_write(reg, value)
        self.uc.reg_write(UC_ARM_REG_SP, STACK)
        self.uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        self.uc.emu_start(address | 1, STOP, timeout=2_000_000, count=4_000_000)
        if self.uc.reg_read(UC_ARM_REG_PC) != STOP:
            raise RuntimeError(f'{address:#x} did not return')
        return self.uc.reg_read(UC_ARM_REG_R0)

    def receive(self, frame):
        payload = parse_wire(frame)
        request, source = 0x20031000, 0x20031100
        self.uc.mem_write(source, payload)
        self.uc.mem_write(request, struct.pack('<HHI', 112, 0, source))
        self.call(RECEIVE, request)
        self.call(PUBLISH, PUBLISH_ARG)
        state = bytes(self.uc.mem_read(PUBLISHED_STATE, 0x72))
        if state[:112] != payload:
            raise RuntimeError('published state differs from payload')
        return state

    def compose(self, state):
        self.uc.mem_write(FB_ADDR, bytes(0x600))  # stock wrapper 0x08027E88 clears first
        self.uc.mem_write(STATE_ADDR, state)
        self.call(COMPOSITOR, FB_ADDR, STATE_ADDR)
        return bytes(self.uc.mem_read(FB_ADDR, 0x600))

    def validate(self, state):
        self.uc.mem_write(STATE_ADDR, state)
        return self.call(VALIDATOR, STATE_ADDR) & 0xFF

    def show(self, frame):
        return self.compose(self.receive(frame))


def png(fb):
    import zlib
    rows = b''
    for y in range(96):
        rows += b'\0' + b''.join(bytes((235, 240, 236)) if fb[y * 16 + x // 8] & (0x80 >> (x % 8))
                                 else bytes((14, 18, 16)) for x in range(128))
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 128, 96, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def random_states(base, count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        p = bytearray(base)
        for offset, values in FIELDS.items():
            p[offset] = rng.choice(values)
        yield bytes(p)


def run(ex1610, output, captures, image_png, samples):
    output = output.resolve()
    output.relative_to((ROOT / '.private').resolve())
    output.mkdir(parents=True, exist_ok=True)
    stock = ex1610.read_bytes()
    if len(stock) != FLASH_SIZE or hashlib.sha256(stock).hexdigest() != EX1610_SHA:
        raise ValueError('requires the pinned ex1610 03.70 image extracted from Z_7_0380.bin')
    bitmap = splash_bitmap(image_png)
    patched, patch = build_patch(stock, bitmap)
    checks = []

    def check(name, passed, **detail):
        checks.append(dict(name=name, passed=bool(passed), **detail))

    reference = Mcu(stock)
    modified = Mcu(patched)
    check('startup-data-identical', bytes(reference.uc.mem_read(SRAM, SRAM_SIZE))
          == bytes(modified.uc.mem_read(SRAM, SRAM_SIZE)))
    check('patch-confined', all(COMPOSITOR <= a < COMPOSITOR + 6 or CAVE <= a < CAVE + 0x100 + 1536
                                for a in [i + FLASH for i in range(FLASH_SIZE) if stock[i] != patched[i]]),
          **patch)

    frames = []
    for path in captures:
        raw = Path(path).read_bytes()
        frames += [raw[i:i + 256] for i in range(0, len(raw) - 255, 256)
                   if raw[i] == 8 and raw[i + 8] == 4]
    base = parse_wire(frames[-1]) if frames else bytes([4]) + bytes(111)
    if base[TRIGGER_OFFSET] == SPLASH_MAGIC:
        base = base[:TRIGGER_OFFSET] + b'\0' + base[TRIGGER_OFFSET + 1:]
    states = [parse_wire(f) for f in frames] + list(random_states(base, samples, 7))
    mismatches = faults = main_triggered = 0
    for payload in states:
        if payload[TRIGGER_OFFSET] == SPLASH_MAGIC:
            # A frame MAIN itself sent with the trigger set (model record byte 0).
            main_triggered += modified.show(wire_frame(payload)) == bitmap
            continue
        frame = wire_frame(payload)
        outcome = []
        for mcu in (reference, modified):
            try:
                outcome.append(mcu.show(frame))
            except Exception as error:  # some random field mixes fault in stock code too
                outcome.append(type(error).__name__)
        faults += isinstance(outcome[0], str)
        mismatches += outcome[0] != outcome[1]
    check('trigger-off-matches-stock', mismatches == 0, frames=len(states), captured=len(frames),
          mismatches=mismatches, stock_faults_matched=faults)
    triggered = sum(p[TRIGGER_OFFSET] == SPLASH_MAGIC for p in states)
    if triggered:
        check('main-sent-trigger-frame-shows-splash', main_triggered == triggered, frames=triggered)

    trigger = bytearray(base)
    trigger[TRIGGER_OFFSET] = SPLASH_MAGIC
    trigger = bytes(trigger)
    check('trigger-still-validates', reference.validate(trigger) == reference.validate(base))
    stock_with_trigger = reference.show(wire_frame(trigger))
    check('stock-ignores-trigger-byte', stock_with_trigger == reference.show(wire_frame(base)))
    splash = modified.show(wire_frame(trigger))
    check('splash-exact-bitmap', splash == bitmap)
    after = modified.show(wire_frame(base))
    check('normal-after-splash', after == reference.show(wire_frame(base)))
    for name, fb in (('splash.png', splash), ('normal-after.png', after), ('bitmap.png', bitmap)):
        (output / name).write_bytes(png(fb))

    module_crc = crc16_xmodem(patched)
    check('stock-trailer-crc-algorithm', crc16_xmodem(stock) == STOCK_TRAILER_CRC,
          algorithm='CRC-16/XMODEM, big-endian trailer')
    # MAIN-side gates for an EX1610??.BIN file (0x101B5ECC, 0x101B6E4E) and the
    # MCU's own boot gate (0x08000D3C). Nothing is written for a card here.
    ex_file = patched + module_crc.to_bytes(2, 'big')
    check('ex-file-size', len(ex_file) == EX_FILE_SIZE)
    check('ex-file-crc-gate', crc16_xmodem(ex_file) == 0, rule='CRC-16/XMODEM over whole file == 0')
    check('main-version-read-unchanged', patched[MAIN_VERSION_READ - FLASH:][:14] == stock[MAIN_VERSION_READ - FLASH:][:14])
    golden = patched[VERSION_GOLDEN - FLASH:][:9]
    check('mcu-boot-version-gate-passes', golden == patched[VERSION_MARKER - FLASH:][:9] and golden != b'\xff' * 9)
    changed = [i for i, (base, size) in enumerate(SECTORS)
               if stock[base - FLASH:base - FLASH + size] != patched[base - FLASH:base - FLASH + size]]
    check('only-app-sectors-5-6-change', changed == [5, 6], changed_sectors=changed)
    (output / 'ex1610-splash-patched.bin').write_bytes(patched)
    report = dict(
        tool='shoulder_splash_lab', private=True, flashes_nothing=True, writes_container=False,
        ex1610_sha256=EX1610_SHA, patched_sha256=hashlib.sha256(patched).hexdigest(),
        resealed_trailer_crc=f'{module_crc:04x}', trigger=dict(offset=TRIGGER_OFFSET, value=SPLASH_MAGIC),
        cave=hex(CAVE), events_suppressed=modified.events, checks=checks,
        passed=sum(c['passed'] for c in checks), total=len(checks),
        not_covered=['MCU RTOS, display task scheduling and redraw policy',
                     'the byte-level MAIN->MCU transfer (which sectors the driver erases/rewrites)',
                     'real flash programming, power loss, panel timing'])
    (output / 'report.json').write_text(json.dumps(report, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--ex1610', type=Path, default=ROOT / '.private/research/shoulder/ex1610_037000.bin')
    parser.add_argument('--output', type=Path, default=ROOT / '.private/research/shoulder/splash-lab')
    parser.add_argument('--capture', action='append', default=[],
                        help='raw SPI0 byte stream (256-byte frames) captured from QEMU')
    parser.add_argument('--image', type=Path, help='optional 128x96 PNG to use as the splash')
    parser.add_argument('--samples', type=int, default=300)
    args = parser.parse_args()
    report = run(args.ex1610, args.output, args.capture, args.image, args.samples)
    for c in report['checks']:
        print(('PASS ' if c['passed'] else 'FAIL ') + c['name'])
    print(f"{report['passed']}/{report['total']} checks; resealed CRC {report['resealed_trailer_crc']}")
    sys.exit(0 if report['passed'] == report['total'] else 1)


if __name__ == '__main__':
    main()
