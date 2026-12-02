#!/usr/bin/env python3
"""Per-function fingerprints of a Z7 module source, independent of layout (MIT).

Compiles the module source once more, for analysis only, with the shipping
flags plus -ffunction-sections -fdata-sections -fno-pic, so every function
and variable lands in its own section at offset 0. A section's fingerprint is
SHA-256 over its type, size and bytes, with every relocation site replaced by
the relocation type and target: a symbol name, or for merged string
constants the string itself. Moving code around therefore changes nothing; a
changed function body, an inlined helper, a struct layout, a constant or a
string a function uses all change that function's fingerprint.

usage: z7_function_fingerprint.py SOURCE [--ref GIT_REF] --output fp.json
       z7_function_fingerprint.py --compare OLD.json NEW.json
With --ref the source tree is taken from that git commit (git archive) rather
than the working tree.
"""
import argparse, hashlib, json, os, re, struct, subprocess, tarfile, tempfile, io
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZIG = ROOT / '.private/toolchain/zig-x86_64-windows-0.15.2/zig.exe'
if not ZIG.is_file():   # Linux/cloud: same Zig 0.15.2 release
    import shutil as _shutil
    _linux = ROOT / '.private/toolchain/zig-x86_64-linux-0.15.2/zig'
    ZIG = _linux if _linux.is_file() else Path(_shutil.which('zig') or _linux)
FLAGS = ['-mfloat-abi=soft', '-Os', '-fno-pic', '-fvisibility=hidden', '-ffreestanding', '-fno-builtin',
         '-fno-unwind-tables', '-fno-asynchronous-unwind-tables', '-fno-stack-protector',
         '-ffunction-sections', '-fdata-sections', '-Wall', '-Wextra', '-Werror']
WORD_RELOCS = {2, 3}            # R_ARM_ABS32, R_ARM_REL32: addend in the word
MOVW, MOVT = {43, 47}, {44, 48}  # (THM_)MOVW_ABS_NC, (THM_)MOVT_ABS


def compile_object(source, root, out):
    env = os.environ.copy()
    env['ZIG_GLOBAL_CACHE_DIR'] = str(ROOT / '.private/toolchain/zig-cache')
    env['ZIG_LOCAL_CACHE_DIR'] = str(ROOT / '.private/tmp/zig-cache')
    sdk = root / 'z7-native-modules' / 'sdk'
    subprocess.run([str(ZIG), 'cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9'] + FLAGS +
                   ['-I', str(sdk), '-c', str(source), '-o', str(out)], check=True, env=env)


def thumb_imm16(b, off):
    h1, h2 = struct.unpack_from('<HH', b, off)
    return ((h1 & 0xf) << 12) | (((h1 >> 10) & 1) << 11) | (((h2 >> 12) & 7) << 8) | (h2 & 0xff)


def fingerprints(obj):
    d = obj.read_bytes()
    assert d[:7] == b'\x7fELF\x01\x01\x01' and struct.unpack_from('<H', d, 16)[0] == 1, 'expected ELF32 relocatable'
    shoff, = struct.unpack_from('<I', d, 32)
    shsize, count, shstr = struct.unpack_from('<HHH', d, 46)
    secs = [struct.unpack_from('<10I', d, shoff + i * shsize) for i in range(count)]
    names = d[secs[shstr][4]:secs[shstr][4] + secs[shstr][5]]
    sname = lambda i: names[secs[i][0]:names.index(b'\0', secs[i][0])].decode()
    symtab = next(i for i, s in enumerate(secs) if s[1] == 2)
    strs = d[secs[secs[symtab][6]][4]:][:secs[secs[symtab][6]][5]]
    syms = []
    for off in range(secs[symtab][4], secs[symtab][4] + secs[symtab][5], 16):
        n, value, size, info, _, index = struct.unpack_from('<IIIBBH', d, off)
        label = strs[n:strs.index(b'\0', n)].decode()
        if info & 15 == 3 and index < count:   # section symbol
            label = sname(index)
        syms.append((label, value, index))
    def content(i):
        s = secs[i]
        return d[s[4]:s[4] + s[5]] if s[1] != 8 else b''
    merged = {i for i, s in enumerate(secs) if s[2] & 0x10}   # SHF_MERGE: string or constant pools

    def pooled(i, off):
        data = content(i)
        if secs[i][2] & 0x20:   # strings
            end = data.find(b'\0', off)
            return ('str', data[off:end if end >= 0 else len(data)].hex())
        size = secs[i][9] or 4
        return ('const', data[off:off + size].hex())

    def local(label):   # compiler-numbered local labels renumber when others are added
        return re.sub(r'\.\d+$', '', label) if label.startswith('.L') else label
    relocs = {}
    for s in secs:
        if s[1] == 9 and s[7] < count:
            relocs.setdefault(s[7], []).extend(struct.unpack_from('<II', d, o) for o in range(s[4], s[4] + s[5], 8))
    out = {}
    for i, s in enumerate(secs):
        name = sname(i)
        if not (s[2] & 2) or s[1] not in (1, 8) or i in merged:
            continue
        data = bytearray(content(i))
        parts = []
        movw = {}
        for off, info in sorted(relocs.get(i, [])):
            kind, sym = info & 255, info >> 8
            label, value, index = syms[sym]
            target = local(label)
            if kind in WORD_RELOCS:
                addend = struct.unpack_from('<i', data, off)[0]
                target = pooled(index, value + addend) if index in merged and kind == 2 else (target, addend if kind == 2 else 'rel')
            elif kind in MOVW:
                low = thumb_imm16(data, off) if kind == 47 else 0
                target = pooled(index, value + low) if index in merged else (target, low, 'lo')
                movw[sym] = target
            elif kind in MOVT:
                target = movw.get(sym, (target, 'hi')) if index in merged else (target, thumb_imm16(data, off) if kind == 48 else 0, 'hi')
            data[off:off + 4] = bytes(4)   # the site itself depends only on layout
            parts.append((off, kind, target))
        h = hashlib.sha256(json.dumps([s[1], s[5], bytes(data).hex(), parts]).encode()).hexdigest()
        key = local(name.split('.', 2)[-1] if name.count('.') >= 2 else name)
        out[key] = dict(section=name, bytes=s[5], sha256=h)
    return out


def from_ref(source, ref, work):
    archive = subprocess.run(['git', 'archive', ref, 'z7-native-modules'], cwd=ROOT, check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as t:
        t.extractall(work, filter='data')
    return work / Path(source).resolve().relative_to(ROOT)


def compare(old, new):
    a, b = old['functions'], new['functions']
    return dict(changed=sorted(n for n in a if n in b and a[n]['sha256'] != b[n]['sha256']),
                added=sorted(n for n in b if n not in a), removed=sorted(n for n in a if n not in b),
                unchanged=sum(1 for n in a if n in b and a[n]['sha256'] == b[n]['sha256']))


def fingerprint(source, ref=None):
    tmp_root = ROOT / '.private/tmp'
    tmp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='z7-fp-', dir=tmp_root) as folder:
        folder = Path(folder)
        root = ROOT
        src = Path(source).resolve()
        if ref:
            src = from_ref(source, ref, folder / 'tree'); root = folder / 'tree'
        compile_object(src, root, folder / 'm.o')
        commit = subprocess.run(['git', 'rev-parse', ref or 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        return dict(schema=1, source=Path(source).resolve().relative_to(ROOT).as_posix(), ref=ref, commit=commit if ref else None,
                    working_tree=not ref, functions=fingerprints(folder / 'm.o'))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('source', nargs='?', type=Path)
    p.add_argument('--ref')
    p.add_argument('--output', type=Path)
    p.add_argument('--compare', nargs=2, type=Path)
    a = p.parse_args()
    if a.compare:
        r = compare(*(json.loads(x.read_text()) for x in a.compare))
        print(json.dumps(r, indent=1)); return
    fp = fingerprint(a.source, a.ref)
    text = json.dumps(fp, indent=1, sort_keys=True) + '\n'
    if a.output:
        a.output.write_text(text)
    print('%d sections' % len(fp['functions']))


if __name__ == '__main__':
    main()
