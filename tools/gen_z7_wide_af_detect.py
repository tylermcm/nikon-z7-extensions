"""Generate the span table for Custom Setting a15 Wide-area AF detection (MIT).

The card module runs four pieces of Nikon's C 3.80 detection code from RAM
copies so it can change them where WonderLantern/wonder-lantern-z7 (MIT,
commit 2f61604) patches ROM. This tool reads the stock MAIN image, decodes
every instruction those copies can reach, and writes
z7-native-modules/plugins/wide_af_detect_spans.h with:

- each span's ROM start, length and FNV-1a hash (the module copies the bytes
  on the camera only when the hash matches, so Z7APP.BIN holds no Nikon code);
- every call or branch that leaves a span, re-pointed through an 8-byte
  absolute stub (``ldr.w pc, [pc]``) to the same ROM target;
- the site overlays and the adapter blob, both assembled here from
  wide_af_detect_adapters.S (our code: WonderLantern's adapters, with each
  ROM ``resume`` turned into a branch inside the copy).

Run:  python tools/gen_z7_wide_af_detect.py [--check]
--check regenerates in memory and fails if the committed header differs.
"""
import argparse
import re
import struct
import subprocess
import tempfile
from pathlib import Path

import capstone
from capstone import arm

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / '.private/builds/20261020-laptop-01/stock-main.bin'
BASE = 0x10020000
ZIG = ROOT / '.private/toolchain/zig-x86_64-windows-0.15.2/zig.exe'
ADAPTERS = ROOT / 'z7-native-modules/plugins/wide_af_detect_adapters.S'
HEADER = ROOT / 'z7-native-modules/plugins/wide_af_detect_spans.h'

# Spans: name, ROM functions run from the copy (the first is the one a RAM
# slot dispatches to), and the sites changed inside it.
SPANS = (
    ('frontend', (0x10074288, 0x1007406C, 0x10073FAE, 0x10073B2C, 0x100736FA)),   # last: shared epilogue reached by a 16-bit b
    ('video', (0x100B722E,)),
    ('window', (0x100B900C, 0x100B9166, 0x100B8ED6, 0x100B8A8E)),   # last: shared epilogue
    ('subject', (0x100BB5DC, 0x100BB210, 0x100BAC7C, 0x100BAA0E)),
)
# Sites: adapter label, ROM address, stock bytes (WonderLantern's SITES).
SITES = (
    ('cv_wide_animal_stage', 0x10073CFE, '06280dd0'),
    ('cv_submit_wide_roi', 0x10073F96, '75f13ff9'),
    ('cv_wide_video_window', 0x100B734A, '062901d1'),
    ('cv_wide_detection_window', 0x100B8F12, 'fff758ff'),
    ('cv_keep_wide_subject', 0x100BB242, '062d09d0'),
    ('cv_route_wide_subject', 0x100BB310, '0628d3d1'),
)
# The CV publisher's call to the detection-result writer (0x1016E18E): goes
# to the module's result filter (the stub's word is set on the camera).
RING_SITE, RING_BYTES, RING_TARGET = 0x100BAC6E, 'b3f08efa', 0x1016E18E

# RAM slots pointed at the copies while a15 is ON: {slot, stock value, ROM
# entry}. The CV handler tables are Nikon .data (their ROM image is checked
# here); the two task objects are filled at task start (0x1017085E), from
# the literals at 0x100751DC and 0x100BB7A4.
DATA_IMAGE, DATA_RAM = 0x11E9C214, 0xA1800000
SLOTS = (
    (0xA2558AF4, 0x10074288),   # front-end task (object 0xA2558AC8 + 0x2C)
    *((s, 0x100B722E) for s in (0xA18BA788, 0xA18BAEA0, 0xA18BB5B8, 0xA18BBBB8, 0xA18BC0A0, 0xA18BC7B8, 0xA18BCDB8)),
    *((s, 0x100B900C) for s in (0xA18BA2D0, 0xA18BA7B8, 0xA18BAED0, 0xA18BB60C)),
    *((s, 0x100B9166) for s in (0xA18BBBE8, 0xA18BC0D0, 0xA18BC80C)),
    (0xA261C75C, 0x100BB5DC),   # CV subject task (object 0xA261C730 + 0x2C)
)
TASK_LITERALS = ((0x100751DC, 0x10074289), (0x100BB7A4, 0x100BB5DD))
# Everything else the feature relies on, fingerprinted on the camera before
# anything is copied or installed: {ROM address, bytes} (FNV-1a computed here).
CHECKS = (
    (0x1016E0F0, 0x1B2),   # latest-result copy 0x1016E0F0 and result writer 0x1016E18E
    (0x10169DC6, 0x2EC),   # AF target builder (subject path the filter feeds)
    (0x1016B3D8, 0x14),    # display notify: [0xA18B6108](0x4370001, packet)
    (0x1016B5B8, 8),       # its literals: 0xA18B6108, 0x4370001
    (0x1016B1BC, 4),       # packet literal 0xA2367974 in the packet builder
    (0x10164588, 0x14),    # notify registration (set once)
    (0x1042B19A, 0x14),    # stock notify handler
    (0x1042B2D4, 4),       # its registration literal 0x1042B19B
    (0x1036629C, 0x34),    # display classification: mode 6 -> subject styles
    (0x10365D74, 0x20),    # display position: mode 6 -> subject position
    (0x1043691C, 0x124),   # outline call site (blx [drawers + 4], return 0x10436A31)
    (0x10464528, 0x10),    # drawer table getter
    (0x10523C9C, 0x10),    # stock drawer head (one stack argument)
    (0x10170A80, 0x10),    # memset
    (0x10365542, 0x10),    # focus geometry
    (0x104641F0, 0x10),    # clip focus rectangles
    (0x1048895A, 0x10),    # focus palette entry
    (0x105245D4, 0x10),    # add focus outline
    (0x10163ABC, 0x26),    # box center (adapters)
    (0x100731C0, 0x10),    # AF-to-CV map (adapters)
    (0x101E9218, 0x10),    # CV submit (adapters)
    (0x114D5254, 4),       # property record storage: live AF area 0xA24F3D60
    (0x114D2E34, 4),       # property record storage: a4 0xA24F1784
    (DATA_IMAGE + 0xA181B998 - DATA_RAM, 4),   # drawer slot .data image: 0x10523C9D
    *((0x100751DC, 4), (0x100BB7A4, 4)),
)

data = MAIN.read_bytes() if MAIN.is_file() else b''
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
md.detail = True


def rd(a, n):
    return data[a - BASE:a - BASE + n]


def w32(a):
    return struct.unpack_from('<I', data, a - BASE)[0]


def fnv(b):
    h = 0x811c9dc5
    for x in b:
        h = ((h ^ x) * 0x01000193) & 0xffffffff
    return h


def one(a):
    for ins in md.disasm(rd(a, 4), a):
        return ins
    raise SystemExit(f'undecodable instruction at {a:#x}')


def imm_target(ins):
    for o in ins.operands:
        if o.type == arm.ARM_OP_IMM:
            return o.imm
    raise SystemExit(f'no immediate target at {ins.address:#x}')


def pc_literal(ins):
    """(address, size) of a PC-relative data access, or None."""
    for o in ins.operands:
        if o.type == arm.ARM_OP_MEM and o.mem.base == arm.ARM_REG_PC and o.mem.index == 0:
            return ((ins.address + 4) & ~3) + o.mem.disp
    return None


SIZES = {arm.ARM_INS_LDR: 4, arm.ARM_INS_LDRB: 1, arm.ARM_INS_LDRSB: 1, arm.ARM_INS_LDRH: 2,
         arm.ARM_INS_LDRSH: 2, arm.ARM_INS_LDRD: 8, arm.ARM_INS_VLDR: 8, arm.ARM_INS_PLD: 1}


def decode(functions):
    """Recursive descent over the functions' own code. Calls are not
    followed, nor branches that leave [first function, last function +
    0x1000) (tail calls). Returns {address: insn}, {address: data bytes}."""
    low, high = min(functions), max(functions) + 0x1000
    code, data_at, work = {}, {}, list(functions)
    it_left = {}
    while work:
        a = work.pop()
        conditional = it_left.get(a, 0)
        while a not in code:
            ins = one(a)
            code[a] = ins
            cond = conditional > 0
            conditional = max(conditional - 1, 0)
            i = ins.id
            nxt = a + ins.size
            if i == arm.ARM_INS_IT:
                conditional = len(ins.mnemonic) - 1
                it_left[nxt] = conditional
                a = nxt
                continue
            lit = pc_literal(ins)
            if lit is not None:
                if i not in SIZES and not (i == arm.ARM_INS_LDR and ins.operands[0].reg == arm.ARM_REG_PC):
                    raise SystemExit(f'unhandled PC-relative access at {a:#x}: {ins.mnemonic} {ins.op_str}')
                data_at[lit] = SIZES.get(i, 4) if i != arm.ARM_INS_VLDR else (8 if ins.op_str.startswith('d') else 4)
            if i == arm.ARM_INS_ADR:
                data_at[((a + 4) & ~3) + ins.operands[1].imm] = 1
            if i in (arm.ARM_INS_TBB, arm.ARM_INS_TBH):
                entries = table_entries(code, a, ins)
                width = 1 if i == arm.ARM_INS_TBB else 2
                for k in range(entries):
                    e = rd(a + 4 + k * width, width)
                    off = e[0] if width == 1 else struct.unpack('<H', e)[0]
                    work.append(a + 4 + 2 * off)
                data_at[a + 4] = entries * width
                break
            if i in (arm.ARM_INS_B, arm.ARM_INS_CBZ, arm.ARM_INS_CBNZ):
                t = imm_target(ins)
                if low <= t < high:
                    work.append(t)
                if i == arm.ARM_INS_B and ins.cc in (arm.ARM_CC_AL, arm.ARM_CC_INVALID) and not cond:
                    break
                a = nxt
                continue
            ops = ins.op_str
            terminal = ((i == arm.ARM_INS_BX) or
                        (i in (arm.ARM_INS_POP, arm.ARM_INS_LDM) and 'pc' in ops) or
                        (i == arm.ARM_INS_LDR and ops.startswith('pc')) or
                        (i == arm.ARM_INS_MOV and ops.startswith('pc')))
            if terminal and not cond and ins.cc in (arm.ARM_CC_AL, arm.ARM_CC_INVALID):
                break
            if i in (arm.ARM_INS_ADD, arm.ARM_INS_ADDW, arm.ARM_INS_SUB, arm.ARM_INS_SUBW, arm.ARM_INS_MOV) and \
                    any(o.type == arm.ARM_OP_REG and o.reg == arm.ARM_REG_PC for o in ins.operands[1:]):
                raise SystemExit(f'PC used as a value at {a:#x}: {ins.mnemonic} {ops}')
            a = nxt
    return code, data_at


def table_entries(code, a, ins):
    """Entries of a TBB/TBH table from `cmp index, #n` and the bound check
    between it and the table branch (bhs: n entries, bhi: n + 1)."""
    index = ins.operands[0].mem.index
    before = sorted((x for x in code if a - 12 <= x < a), reverse=True)
    for k, b in enumerate(before):
        p = code[b]
        if p.id == arm.ARM_INS_CMP and p.operands[0].reg == index and p.operands[1].type == arm.ARM_OP_IMM:
            checks = [code[x] for x in before[:k] if code[x].id == arm.ARM_INS_B]
            if len(checks) != 1:
                break
            if checks[0].cc == arm.ARM_CC_HS:
                return p.operands[1].imm
            if checks[0].cc == arm.ARM_CC_HI:
                return p.operands[1].imm + 1
            break
    raise SystemExit(f'table bound not found for {ins.mnemonic} at {a:#x}')


def thumb_branch(site, target, link, cond=None):
    """Encode BL / B.W / Bcc.W from site to target."""
    off = target - (site + 4)
    if cond is None:
        if not -(1 << 24) <= off < (1 << 24):
            raise SystemExit('branch out of range')
        s = (off >> 24) & 1
        i1, i2 = (off >> 23) & 1, (off >> 22) & 1
        j1, j2 = 1 ^ i1 ^ s, 1 ^ i2 ^ s
        hi = 0xf000 | (s << 10) | ((off >> 12) & 0x3ff)
        lo = (0xd000 if link else 0x9000) | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7ff)
    else:
        if not -(1 << 20) <= off < (1 << 20):
            raise SystemExit('conditional branch out of range')
        s = (off >> 20) & 1
        hi = 0xf000 | (s << 10) | (cond << 6) | ((off >> 12) & 0x3f)
        lo = 0x8000 | (((off >> 18) & 1) << 13) | (((off >> 19) & 1) << 11) | ((off >> 1) & 0x7ff)
    return struct.pack('<HH', hi, lo)


def layout():
    if not data:
        raise SystemExit(f'stock MAIN not found: {MAIN}')
    spans, escapes, offset = [], [], 0
    sites = {s[1]: s for s in SITES}
    for name, functions in SPANS:
        code, data_at = decode(functions)
        lo = min(min(code), min(data_at) if data_at else min(code))
        hi = max(max(a + i.size for a, i in code.items()), max((a + n for a, n in data_at.items()), default=0))
        lo &= ~3
        hi = (hi + 3) & ~3
        for a, n in data_at.items():
            if not lo <= a and a + n <= hi:
                raise SystemExit(f'{name}: literal {a:#x} outside span')
            for b, i in code.items():
                if b < a + n and a < b + i.size:
                    raise SystemExit(f'{name}: data {a:#x} overlaps code {b:#x}')
        offset = (offset + 3) & ~3          # same address mod 4 as ROM (lo is 4-aligned)
        span = dict(name=name, lo=lo, bytes=hi - lo, fnv=fnv(rd(lo, hi - lo)), dest=offset,
                    entries=[f for f in functions], code=code)
        local = set(functions)
        targets = {}
        for a, ins in sorted(code.items()):
            i = ins.id
            if a in sites or a == RING_SITE:
                continue
            if i in (arm.ARM_INS_BL, arm.ARM_INS_BLX) and ins.operands[0].type == arm.ARM_OP_IMM:
                t = imm_target(ins)
                if t in local:
                    continue
                arm_target = i == arm.ARM_INS_BLX
                escapes.append(dict(span=name, at=offset + a - lo, rom=a, target=t if arm_target else t | 1, kind='bl'))
            elif i == arm.ARM_INS_B and ins.size == 4:
                t = imm_target(ins)
                if lo <= t < hi:
                    continue
                cond = None if ins.cc in (arm.ARM_CC_AL, arm.ARM_CC_INVALID) else ins.cc - 1
                escapes.append(dict(span=name, at=offset + a - lo, rom=a, target=t | 1,
                                    kind='b' if cond is None else 'bcc', cond=cond))
            elif i in (arm.ARM_INS_B, arm.ARM_INS_CBZ, arm.ARM_INS_CBNZ):
                t = imm_target(ins)
                if not lo <= t < hi:
                    raise SystemExit(f'{name}: short branch leaves the span at {a:#x}')
            if i in (arm.ARM_INS_B, arm.ARM_INS_CBZ, arm.ARM_INS_CBNZ):
                targets[imm_target(ins)] = a
        for site, s in list(sites.items()) + [(RING_SITE, ('ring', RING_SITE, RING_BYTES))]:
            if lo <= site < hi:
                if site not in code or rd(site, 4).hex() != s[2]:
                    raise SystemExit(f'{name}: site {site:#x} not as expected')
                if site + 2 in targets:
                    raise SystemExit(f'{name}: a branch lands inside site {site:#x}')
                if code[site].size == 2 and (site + 2) not in code:
                    raise SystemExit(f'{name}: site {site:#x} second half not decoded')
                if any(it.id == arm.ARM_INS_IT and site - 8 <= b < site for b, it in code.items()):
                    raise SystemExit(f'{name}: site {site:#x} may sit in an IT block')
        span['targets'] = targets
        spans.append(span)
        offset += hi - lo
    return spans, escapes, offset


def clone(spans, rom):
    for s in spans:
        if s['lo'] <= rom < s['lo'] + s['bytes']:
            return s['dest'] + rom - s['lo']
    raise SystemExit(f'{rom:#x} is not in a span')


RESUME = re.compile(r'^(\s*)resume\s+0x([0-9a-fA-F]+)\s*$', re.M)


def assemble(spans, adapters_at):
    """Assemble the site overlays and the adapters at their buffer offsets.
    Each `resume 0xADDR` becomes `b.w` to ADDR's place in the copy."""
    src = ADAPTERS.read_text(encoding='ascii')
    resumes = {int(m.group(2), 16) & ~1 for m in RESUME.finditer(src)}
    src = RESUME.sub(lambda m: f'{m.group(1)}b.w clone_{int(m.group(2), 16) & ~1:08x}', src)
    marks = {}
    for name, site, _ in SITES:
        marks.setdefault(clone(spans, site), []).append(f'    b.w {name}')
    for r in sorted(resumes):
        marks.setdefault(clone(spans, r), []).insert(0, f'clone_{r:08x}:')
    body = ['.syntax unified', '.thumb', '.text', 'wad_buffer:']
    for off in sorted(marks):
        body.append(f'    .org {off:#x}')
        body += marks[off]
    body += [f'    .org {adapters_at:#x}', 'wad_adapters:', src, 'wad_adapters_end:']
    with tempfile.TemporaryDirectory(dir=ROOT / '.private/tmp') as tmp:
        s, o = Path(tmp) / 'wad.S', Path(tmp) / 'wad.o'
        s.write_text('\n'.join(body) + '\n', encoding='ascii')
        subprocess.run([str(ZIG), 'cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9', '-g0',
                        '-c', str(s), '-o', str(o)], check=True)
        elf = o.read_bytes()
    return elf_text(elf), symbols(elf)


def elf_sections(elf):
    shoff, = struct.unpack_from('<I', elf, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from('<HHH', elf, 0x2e)
    secs = [struct.unpack_from('<10I', elf, shoff + i * shentsize) for i in range(shnum)]
    names = secs[shstrndx]

    def name(s):
        n = elf[names[4] + s[0]:]
        return n[:n.index(0)].decode()
    return [(name(s), s) for s in secs]


def elf_text(elf):
    secs = elf_sections(elf)
    for n, s in secs:
        if n in ('.rel.text', '.rela.text') and s[5]:
            raise SystemExit(f'adapters need relocation ({n}); use local labels and absolute constants only')
    for n, s in secs:
        if n == '.text':
            return elf[s[4]:s[4] + s[5]]
    raise SystemExit('no .text')


def symbols(elf):
    secs = elf_sections(elf)
    out = {}
    for n, s in secs:
        if s[1] == 2:  # SYMTAB
            strtab = secs[s[6]][1]
            for k in range(s[5] // 16):
                st_name, value, size, info, other, shndx = struct.unpack_from('<IIIBBH', elf, s[4] + k * 16)
                nm = elf[strtab[4] + st_name:]
                out[nm[:nm.index(0)].decode()] = value
    return out


def check_static(spans):
    for slot, entry in SLOTS:
        if slot < 0xA2000000 and w32(DATA_IMAGE + slot - DATA_RAM) != entry | 1:
            raise SystemExit(f'slot {slot:#x} .data image is not {entry | 1:#x}')
        clone(spans, entry)
    for lit, value in TASK_LITERALS:
        if w32(lit) != value:
            raise SystemExit(f'task literal {lit:#x} is not {value:#x}')
    expect = {0x1016B5B8: 0xA18B6108, 0x1016B5BC: 0x4370001, 0x1016B1BC: 0xA2367974, 0x1042B2D4: 0x1042B19B,
              0x114D5254: 0xA24F3D60, 0x114D2E34: 0xA24F1784, DATA_IMAGE + 0xA181B998 - DATA_RAM: 0x10523C9D}
    for a, v in expect.items():
        if w32(a) != v:
            raise SystemExit(f'{a:#x} is not {v:#x}')


def generate():
    spans, escapes, copy_bytes = layout()
    check_static(spans)
    stubs_at = (copy_bytes + 7) & ~7
    ring_stub = stubs_at + 8 * len(escapes)
    adapters_at = ring_stub + 8
    image, syms = assemble(spans, adapters_at)
    end = syms['wad_adapters_end']
    total = (end + 63) & ~63
    overlays = []
    for name, site, _ in SITES:
        at = clone(spans, site)
        overlays.append((at, image[at:at + 4], name, site))
        if syms.get(name) is None or not adapters_at <= syms[name] < end:
            raise SystemExit(f'adapter {name} missing')
    ring_at = clone(spans, RING_SITE)
    overlays.append((ring_at, thumb_branch(ring_at, ring_stub, True), 'result filter', RING_SITE))
    for at, b, *_ in overlays:
        if any(e['at'] == at for e in escapes):
            raise SystemExit('overlay on an escape')
    blob = image[adapters_at:end]
    return dict(spans=spans, escapes=escapes, stubs_at=stubs_at, ring_stub=ring_stub, adapters_at=adapters_at,
                blob=blob, total=total, overlays=overlays, syms=syms)


def emit(g):
    L = []
    L.append('/* SPDX-License-Identifier: MIT. GENERATED by tools/gen_z7_wide_af_detect.py from the')
    L.append(' * stock C 3.80 MAIN image; do not edit. Custom Setting a15 Wide-area AF detection')
    L.append(' * (notes/WIDE_AREA_AF_DETECTION.md). Holds no Nikon code: spans are ROM ranges the')
    L.append(' * module copies on the camera after their FNV-1a hash matches. The adapter blob is')
    L.append(' * assembled from wide_af_detect_adapters.S (WonderLantern/wonder-lantern-z7, MIT,')
    L.append(' * commit 2f61604, wide_area_af_z7.S, with each ROM resume made a branch in the copy).')
    L.append(' */')
    L.append('#ifndef Z7_WIDE_AF_DETECT_SPANS_H')
    L.append('#define Z7_WIDE_AF_DETECT_SPANS_H')
    L.append(f'#define WAD_SPANS {len(g["spans"])}u')
    L.append(f'#define WAD_ESCAPES {len(g["escapes"])}u')
    L.append(f'#define WAD_OVERLAYS {len(g["overlays"])}u')
    L.append(f'#define WAD_STUBS_AT {g["stubs_at"]:#x}u')
    L.append(f'#define WAD_RING_STUB {g["ring_stub"]:#x}u   /* ldr.w pc, [pc]; word = module result filter */')
    L.append(f'#define WAD_ADAPTERS_AT {g["adapters_at"]:#x}u')
    L.append(f'#define WAD_ADAPTER_BYTES {len(g["blob"])}u')
    L.append(f'#define WAD_BYTES {g["total"]:#x}u')
    L.append('/* {ROM start, bytes, FNV-1a, buffer offset}; entries are what the RAM slots get. */')
    L.append('static const uint32_t wad_spans[WAD_SPANS][4] = {')
    for s in g['spans']:
        L.append(f'    {{{s["lo"]:#010x}u, {s["bytes"]:#06x}u, {s["fnv"]:#010x}u, {s["dest"]:#06x}u}},   /* {s["name"]} */')
    L.append('};')
    for s in g['spans']:
        L.append(f'#define WAD_{s["name"].upper()}_ENTRY {s["dest"] + s["entries"][0] - s["lo"]:#06x}u   /* copy of {s["entries"][0]:#x} */')
    L.append(f'#define WAD_SLOTS {len(SLOTS)}u')
    L.append('/* RAM slots: {slot, stock value, buffer offset of the copy}. */')
    L.append('static const uint32_t wad_slots[WAD_SLOTS][3] = {')
    for slot, entry in SLOTS:
        L.append(f'    {{{slot:#010x}u, {entry | 1:#010x}u, {clone(g["spans"], entry):#06x}u}},')
    L.append('};')
    L.append(f'#define WAD_CHECKS {len(CHECKS)}u')
    L.append('/* ROM fingerprints: {address, bytes, FNV-1a}. */')
    L.append('static const uint32_t wad_checks[WAD_CHECKS][3] = {')
    for a, n in CHECKS:
        L.append(f'    {{{a:#010x}u, {n:#05x}u, {fnv(rd(a, n)):#010x}u}},')
    L.append('};')
    L.append('/* Calls and branches leaving a span: {buffer offset, ROM target, kind 0 BL / 1 B.W / 2+cond Bcc.W}. */')
    L.append('static const uint32_t wad_escapes[WAD_ESCAPES][3] = {')
    row = []
    for e in g['escapes']:
        kind = 0 if e['kind'] == 'bl' else 1 if e['kind'] == 'b' else 2 + e['cond']
        row.append(f'{{{e["at"]:#06x}u, {e["target"]:#010x}u, {kind}u}}')
        if len(row) == 3:
            L.append('    ' + ', '.join(row) + ',')
            row = []
    if row:
        L.append('    ' + ', '.join(row) + ',')
    L.append('};')
    L.append('/* Site overlays: {buffer offset, 4 bytes}; the adapters follow the stubs. */')
    L.append('static const uint32_t wad_overlays[WAD_OVERLAYS][2] = {')
    for at, b, name, site in g['overlays']:
        L.append(f'    {{{at:#06x}u, {struct.unpack("<I", b)[0]:#010x}u}},   /* {site:#x} -> {name} */')
    L.append('};')
    L.append('static const uint8_t wad_adapters[WAD_ADAPTER_BYTES] = {')
    blob = g['blob']
    for k in range(0, len(blob), 16):
        L.append('    ' + ', '.join(f'0x{x:02x}' for x in blob[k:k + 16]) + ',')
    L.append('};')
    L.append('#endif')
    return '\n'.join(L) + '\n'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--check', action='store_true')
    p.add_argument('--verbose', action='store_true')
    a = p.parse_args()
    g = generate()
    text = emit(g)
    if a.verbose:
        for s in g['spans']:
            print(f"{s['name']}: {s['lo']:#x}+{s['bytes']:#x} -> {s['dest']:#x} fnv {s['fnv']:#x} insns {len(s['code'])}")
        for e in g['escapes']:
            print(f"  escape {e['span']} rom {e['rom']:#x} -> {e['target']:#x} {e['kind']}")
        print(f"stubs {g['stubs_at']:#x} ring {g['ring_stub']:#x} adapters {g['adapters_at']:#x}+{len(g['blob'])} total {g['total']:#x}")
    if a.check:
        if HEADER.read_text(encoding='ascii') != text:
            raise SystemExit('wide_af_detect_spans.h is stale: run tools/gen_z7_wide_af_detect.py')
        print('spans header matches the stock image')
        return
    HEADER.write_text(text, encoding='ascii', newline='\n')
    print(f'wrote {HEADER.relative_to(ROOT)} ({g["total"]} bytes of module buffer)')


if __name__ == '__main__':
    main()
