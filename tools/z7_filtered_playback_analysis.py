# SPDX-License-Identifier: MIT
"""Original-Z7 C 3.80 filtered-playback shadow table generator (research).

Credits: the design and the record format follow JKWTCN's MIT z7ii-extensions
(tools/filtered_playback_analysis.py and sdk/playback_shadow_native.h, commit
8916ac34), which copies Nikon's Z 7II playback code into module RAM and runs
the copy with its filter decisions patched in. This is independent work for
the original Z7: the Z7 counterpart of the upstream region is not one block
but a few spans (see FILTERED_PLAYBACK_MAP.md in the private research folder).

What it does:
  1. checks the Z7 image anchors;
  2. walks the playback task's code from its entry and its tables (recursive
     descent, the way upstream's records were produced), inside the pages
     where twins of the upstream region live; grows and then tightens the
     spans until every reached instruction, literal and branch table sits in
     a span and no narrow branch leaves its span;
  3. writes a playback_shadow_native.h-style table (addresses only) plus a
     JSON summary into the private research folder;
  4. offline check: lays the spans out in a virtual buffer, applies the
     records as upstream's playback_shadow.h does (BL/B.W to an 8-byte
     `ldr.w pc,[pc]` stub for native targets, direct BL/B.W for other spans,
     translated literals and tables) and proves that every branch in the copy
     resolves to the same native target as the original.

--validate-z72 reruns the walker on the Z 7II image and compares the result
with upstream's own playback_shadow_native.h.
"""
import argparse, json, re, struct, sys
from pathlib import Path

try:
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
except ImportError:  # pragma: no cover
    sys.exit('capstone is required (use the lab .venv)')

ROOT = Path(__file__).resolve().parents[1]
BASE = 0x10020000
TEXT_END = 0x10f00000
Z7_IMAGE = ROOT / '.private/builds/20261020-laptop-01/stock-main.bin'
Z72_IMAGE = ROOT / '.private/stock-z7ii/z72-main.bin'
UPSTREAM_H = ROOT / '.private/upstream-z7ii-full/sdk/playback_shadow_native.h'
OUT = ROOT / '.private/research/20261204-filtered-playback/generated'
COND = ('eq', 'ne', 'cs', 'hs', 'cc', 'lo', 'mi', 'pl', 'vs', 'vc', 'hi', 'ls', 'ge', 'lt', 'gt', 'le')
IMM = r'#(-?0x[0-9a-f]+|-?\d+)'

# Playback task (Z7II slot 0xB29D2EC0 / entry 0x1063DC05).
TASK_ENTRY = 0x102b5461
TASK_OBJECT = 0xa288f2c4          # getter literal 0xA288F2F4 minus 0x30; callback at +0x2C
TASK_SLOT = TASK_OBJECT + 0x2c
# Tables the copied code reads (Z7II: all inside 0x119E04BC + 0xCC4).
TABLES = [(0x11545dc4, 0xb4)]  # one ROM block; A/B stay in initialized RAM
RAM_TABLES = ((0xa18e4224, 0x11f80438, 83, 12, (4,)),
              (0xa18e4680, 0x11f80894, 26, 16, (0,4)))
# Z7 pages where twins of the upstream region's functions concentrate.
PAGES = [(0x102b5000, 0x102b6000), (0x102c7000, 0x102c9000), (0x102cf000, 0x102d8000),
         (0x102e3000, 0x102e6000), (0x10303000, 0x10309000), (0x1030e000, 0x10310000),
         (0x10324000, 0x10327000), (0x10339000, 0x1033c000), (0x10355000, 0x10358000),
         (0x1035f000, 0x10361000), (0x10372000, 0x10373000), (0x10376000, 0x10379000),
         (0x10384000, 0x10386000), (0x10438000, 0x1043a000), (0x10450000, 0x1045f000),
         (0x10463000, 0x10465000), (0x1046b000, 0x10471000), (0x10476000, 0x1047b000)]

# Hook and decision sites: (name, upstream counterpart, sites, expected native callee).
SITES = [
    ('seek', 'filter_target 0x106D3285 (site 0x1063E6AE)', [0x1033a620], 0x104db475),
    ('count', 'filter_target 0x106D32CD (site 0x1063EB84)', [0x1033aa54], 0x104db4b7),
    ('rating_filter', 'descriptor_calls -> 0x1063E777', [0x1033a77c, 0x1033a7c4, 0x1033a84a, 0x1033a8e6,
                                                         0x1033a98e, 0x1033aa3a, 0x1033b658], 0x1033a653),
    ('normalise', 'filter_query_calls (no Z7 no-op calls; query entry)',
     [0x1033a754, 0x1033a79a, 0x1033a826, 0x1033a8b2, 0x1033a950, 0x1033aa4c, 0x1033b268, 0x1033b650], 0x1033a677),
    ('plain_ordinal', 'ordinal_calls 0x106672DC/0x1066D32C (Z7 calls the plain index directly)',
     [0x102d1e5c, 0x102d1f36, 0x102d4036, 0x102d403e, 0x10304cca, 0x10304cdc, 0x1030856e], 0x1033ac05),
    ('directory_ordinal', 'ordinal_calls 0x1067019C/0x106702BA', [0x102d4a26, 0x102d4b22], 0x1030681b),
    ('workspace', 'ordinal workspace 0x1066719A', [0x10306746], 0x103d44c5),
    ('view_state', 'ordinal_calls 0x10669F7A', [0x10306842], 0x103602a7),
]
NATIVE = {  # upstream native helpers -> Z7
    'copy_bytes(0x10360FAC)': 0x10170a1c, 'zero(0x10361035)': 0x10170a81,
    'catalogue_object(0x1063EA8B)': 0x1033a9c1, 'object_open(0x105683B3)': 0x103f84eb,
    'protected(0x10567E19)': 0x103f7f87, 'capture_date(0x10567F05)': 0x103f8073,
    'object_close(0x1056788B)': 0x103f7a4d, 'seek(0x106D3285)': 0x104db475, 'count(0x106D32CD)': 0x104db4b7,
    'rating_filter(0x1063E777)': 0x1033a653, 'normalise(0x1063E6E3)': 0x1033a677,
    'plain_ordinal(0x1063ECF5)': 0x1033ac05, 'directory_ordinal(0x10669F53)': 0x1030681b,
    'view_state(0x1063E2F3)': 0x103602a7,
}
RAM = {'mode_byte(0xB188B57B)': 0xa18e4c1d, 'select_word(0xB188B580)': 0xa18e4c20,
       'other_word(0xB188B588)': 0xa18e4c28}
QUERY_API = [0x1033a705, 0x1033a785, 0x1033a813, 0x1033a86d, 0x1033a903, 0x1033aa1d, 0x1033b24f, 0x1033b639]
ANCHORS = [  # (address, word) checked before anything else
    (0x102b5460, 0xb1296901), (0x102b5854, 0x102b5461), (0x1033a9b0, 0x0439008f),
    (0x104db7c0, 0x042a0083),
]
NATIVE_FOUND, NATIVE_NO_MATCH = 0x042a0080, 0x042a0083


class Image:
    def __init__(self, path):
        self.data = Path(path).read_bytes()
        self.md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        self.cache = {}

    def W(self, a):
        return struct.unpack_from('<I', self.data, a - BASE)[0]

    def H(self, a):
        return struct.unpack_from('<H', self.data, a - BASE)[0]

    def B(self, a, n):
        return self.data[a - BASE:a - BASE + n]

    def insn(self, a):
        if a not in self.cache:
            self.cache[a]=next(self.md.disasm(self.data[a-BASE:a-BASE+4],a),None)
        return self.cache[a]


def fnv1a(b):
    h = 0x811c9dc5
    for x in b:
        h = ((h ^ x) * 0x01000193) & 0xffffffff
    return h


def decode_bl(h1, h2, a):
    if h1 & 0xf800 != 0xf000 or h2 & 0xd000 not in (0xd000, 0xc000, 0x9000):
        return None
    s = h1 >> 10 & 1
    d = (s << 24) | ((1 ^ ((h2 >> 13 & 1) ^ s)) << 23) | ((1 ^ ((h2 >> 11 & 1) ^ s)) << 22) | \
        ((h1 & 1023) << 12) | ((h2 & 2047) << 1)
    if s:
        d -= 1 << 25
    t = (a + 4 + d) & 0xffffffff
    if h2 & 0xd000 == 0xc000:
        return t & ~3, 'blx'
    return t, 'bl' if h2 & 0xd000 == 0xd000 else 'b.w'


def encode_branch(site, target, link):
    """Same encoding as upstream playback_shadow.h branch()."""
    delta = (target - site - 4) & 0xffffffff
    s = delta >> 24 & 1
    j1 = 1 ^ ((delta >> 23 & 1) ^ s)
    j2 = 1 ^ ((delta >> 22 & 1) ^ s)
    h1 = 0xf000 | (s << 10) | (delta >> 12 & 0x3ff)
    h2 = (0xd000 if link else 0x9000) | (j1 << 13) | (j2 << 11) | (delta >> 1 & 0x7ff)
    return struct.pack('<HH', h1, h2)


def target_of(i):
    m = re.search(r'#(0x[0-9a-f]+)$', i.op_str)
    return int(m.group(1), 16) if m else None


def tb_entries(hist, idx):
    """Entries of a TBB/TBH from the bounds check on its index register."""
    bound = None
    for k in range(len(hist) - 2, max(-1, len(hist) - 10), -1):
        h = hist[k]
        m = re.match(r'(\w+), ' + IMM + '$', h.op_str)
        if h.mnemonic.startswith('cmp') and m and m.group(1) == idx:
            n = int(m.group(2), 0)
            # the conditional branch to the default case follows the cmp
            for g in hist[k + 1:]:
                if g.mnemonic.startswith(('bhs', 'bcs')):
                    return n
                if g.mnemonic.startswith('bhi'):
                    return n + 1
            return n + 1
        if h.mnemonic.startswith(('sub', 'add', 'mov', 'ldr', 'uxt', 'and')) and h.op_str.split(',')[0] == idx and bound is None:
            bound = h  # index rewritten before its check: keep looking (subs r0,#k ; cmp r0,#n)
    return 0


def corrected_walk(img, ranges, roots, data_ranges=()):
    def rng(t):
        for k, (x, y) in enumerate(ranges):
            if x <= t < y:
                return k
        return None

    def ind(t):
        return any(x <= t < y for x, y in data_ranges)

    seen, prov = set(), {}
    work = []
    for r in roots:
        if rng(r & ~1) is not None:
            work.append((r & ~1, 'root'))
    recs, xrecs, pools, crossing, lits, tbytes, tb_unknown, indirect = set(), set(), set(), set(), set(), set(), [], []
    reads = set()
    pending = []   # TBB/TBH met before their bounds check was walked

    def back_hist(a):
        """Instructions before a, by address, through already walked code."""
        out, x = [img.insn(a)], a
        for _ in range(9):
            c = [p for p in (x - 2, x - 4) if p in seen and img.insn(p).size == x - p]
            if not c:
                break
            x = c[0]
            out.insert(0, one(img, x))
        return out

    def cases(a, m, n):
        tb = a + 4
        reads.add((a,tb,n*(1 if m=="tbb" else 2)))
        for k in range(n):
            off = img.data[tb + k - BASE] if m == 'tbb' else img.H(tb + 2 * k)
            work.append((tb + 2 * off, 'case %08x' % a))
        for b in range(tb, tb + ((n * (1 if m == 'tbb' else 2) + 1) & ~1), 2):
            tbytes.add(b)

    while work or pending:
        if not work:
            # second chance: size pending tables from the code walked since
            for a, m, idx in pending:
                n = tb_entries(back_hist(a), idx)
                if n:
                    cases(a, m, n)
                else:
                    tb_unknown.append(a)
            pending = []
            continue
        a, why = work.pop()
        hist = []
        while a not in seen and rng(a) is not None:
            i = img.insn(a)
            if i is None:
                break
            seen.add(a); prov.setdefault(a, why)
            m, ops = i.mnemonic, i.op_str
            nxt = a + i.size
            hist.append(i)
            base = m.split('.')[0]
            mm = re.search(r'#(0x[0-9a-f]+)$', ops)
            tgt = int(mm.group(1), 16) if mm else None
            mp = re.search(r'\[pc, ' + IMM + r'\]', ops)
            if mp:
                la = ((a + 4) & ~3) + int(mp.group(1), 0)
                n = 8 if (m.startswith(('ldrd', 'vldr')) and ops.startswith('d')) or m.startswith('ldrd') else 4
                reads.add((a,la,n))
                for b in range(la, la + n, 2):
                    lits.add(b)
                if m.startswith('ldr') and n == 4:
                    v = img.W(la)
                    if rng(v & ~1) is not None or ind(v):
                        pools.add((la, v))
                        if v & 1 and rng(v & ~1) is not None:
                            work.append((v & ~1, 'pool %08x' % la))
            if base in ('bl', 'blx') and tgt is not None:
                if rng(tgt) is not None:
                    work.append((tgt, 'call %08x' % a))
                    if rng(tgt) != rng(a):
                        xrecs.add((a, tgt | (0 if base == 'blx' else 1), 1))
                else:
                    recs.add((a, tgt | (0 if base == 'blx' else 1), 1))
                a = nxt
                continue
            if m in ('tbb', 'tbh'):
                idx = re.search(r', (\w+)(, lsl #1)?\]', ops).group(1)
                n = tb_entries(hist, idx)
                if n:
                    cases(a, m, n)
                else:
                    pending.append((a, m, idx))
                break
            if (base == 'b' or (base.startswith('b') and base[1:] in COND)) and tgt is not None:
                cond = base != 'b'
                if rng(tgt) is not None:
                    work.append((tgt, 'branch %08x' % a))
                    if rng(tgt) != rng(a):
                        if i.size == 4 and not cond:
                            xrecs.add((a, tgt | 1, 0))
                        else:
                            crossing.add((a, m, tgt))
                elif i.size == 4 and not cond:
                    recs.add((a, tgt | 1, 0))
                else:
                    crossing.add((a, m, tgt))
                if not cond:
                    break
                a = nxt
                continue
            if base in ('cbz', 'cbnz') and tgt is not None:
                if rng(tgt) is not None:
                    work.append((tgt, 'branch %08x' % a))
                    if rng(tgt) != rng(a):
                        crossing.add((a, m, tgt))
                else:
                    crossing.add((a, m, tgt))
                a = nxt
                continue
            if (m.startswith(('bx', 'blx')) and not ops.startswith('#') and ops != 'lr') or \
               (m.startswith(('ldr', 'mov', 'add')) and ops.startswith('pc')):
                indirect.append((a, m, ops))
            if m in ('bx', 'pop', 'pop.w', 'ldm', 'ldm.w', 'ldmia.w') and 'pc' in ops or m == 'bx':
                break
            if m.startswith('ldr') and ops.startswith('pc,'):
                break
            if m in ('udf', 'b.w'):
                break
            a = nxt
    return dict(reads=reads,seen=seen, prov=prov, recs=recs, xrecs=xrecs, pools=pools, crossing=crossing,
                lits=lits, tbytes=tbytes, tb_unknown=tb_unknown, indirect=indirect)



def walk(img,spans,roots,tables):
    raw=corrected_walk(img,spans,roots,[(a,a+n) for a,n in tables])
    branches=[]
    for a in sorted(raw['seen']):
        i=img.insn(a);base=i.mnemonic.split('.')[0];t=target_of(i)
        if t is not None and (base in ('bl','blx','b','cbz','cbnz') or (base.startswith('b') and base[1:] in COND)):
            branches.append((a,base if base in ('bl','blx') else i.mnemonic,t&~3 if base=='blx' else t|1))
    return dict(seen={a:img.insn(a).size for a in raw['seen']},native=raw['recs'],cross=raw['xrecs'],
                pools={a for a,v in raw['pools']},crossing=raw['crossing'],reads=raw['reads'],branches=branches,
                tb_unknown=raw['tb_unknown'],literal_bytes=raw['lits'],switch_bytes=raw['tbytes'])

def ram_redirects(img,spans):
    out=[]
    for ram,rom,count,stride,offsets in RAM_TABLES:
        for i in range(count):
            for offset in offsets:
                value=img.W(rom+stride*i+offset)
                if value&1 and any(a<=value&~1<b for a,b in spans):out.append((ram+stride*i+offset,value))
    return out


def merge(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [tuple(x) for x in out]


def roots_of(img):
    r = [TASK_ENTRY]
    for a, n in TABLES:
        r += [img.W(a + i) for i in range(0, n, 4) if img.W(a + i) & 1 and BASE <= img.W(a + i) < TEXT_END]
    r += [v for a,v in ram_redirects(img,PAGES)]
    return r


def find_spans(img):
    roots = roots_of(img)
    uni = merge(PAGES + [((r & ~1), (r & ~1) + 2) for r in roots])
    for _ in range(30):  # grow over narrow branches into gaps
        w = walk(img, uni, roots, TABLES)
        add = [(min(a, t), max(a, t) + 2) for a, m, t in w['crossing'] if t]
        if not add:
            break
        uni = merge(uni + add)
    used = {}
    for a, s in w['seen'].items():
        k = next(k for k, (x, y) in enumerate(uni) if x <= a < y)
        lo, hi = used.get(k, (a, a + s))
        used[k] = (min(lo, a), max(hi, a + s))
    spans = merge([(lo & ~3, (hi + 3) & ~3) for lo, hi in used.values()])
    for _ in range(30):  # tighten, then re-grow until reads and branches are closed
        w = walk(img, spans, roots, TABLES)
        add = [(min(a, t), max(a, t) + 2) for a, m, t in w['crossing'] if t]
        for site, la, n in w['reads']:
            k = next(k for k, (x, y) in enumerate(spans) if x <= site < y)
            x, y = spans[k]
            if not (x <= la and la + n <= y) and abs(la - site) < 0x1000:
                add.append((min(x, la & ~3), max(y, (la + n + 3) & ~3)))
        if not add:
            break
        spans = merge(spans + add)
    return spans, roots, w


def check_sites(img, w):
    problems = []
    for name, _up, sites, callee in SITES:
        for s in sites:
            d = decode_bl(img.H(s), img.H(s + 2), s)
            if not d or (d[0] | 1) != callee:
                problems.append('%s site %08x does not call %08x' % (name, s, callee))
            if s not in w['seen']:
                problems.append('%s site %08x not reached from the task' % (name, s))
    for a, v in ANCHORS:
        if v is not None and img.W(a) != v:
            problems.append('anchor %08x != %08x' % (a, v))
    if img.W(TASK_ENTRY - 1 + 0x3f4) != TASK_ENTRY:
        problems.append('task entry literal missing')
    return problems


def layout(spans, vbase=0x20000000):
    off, place = 0, []
    for a, b in spans:
        place.append((a, b, vbase + off))
        off = (off + (b - a) + 63) & ~63
    return place, vbase + off


def offline_check(img, spans, tables, w):
    """Apply the records to a virtual copy and resolve every branch again."""
    place, stubs = layout(spans)
    tplace, tb = [], stubs + 8 * (len(w['native']) + 64)
    for a, n in tables:
        tplace.append((a, a + n, tb))
        tb = (tb + n + 63) & ~63
    mem = {}

    def tr(x):
        for a, b, v in place + tplace:
            if a <= (x & ~1) < b:
                return v + (x - a)
        return x

    def untr(x):
        for a, b, v in place + tplace:
            if v <= (x & ~1) < v + (b - a):
                return a + (x - v)
        return x

    buf = {}
    for a, b, v in place:
        buf[v] = bytearray(img.B(a, b - a))
    for a, b, v in tplace:
        buf[v] = bytearray(img.B(a, b - a))
    stub_mem = {}

    def put(addr, data):
        for v, bb in buf.items():
            if v <= addr and addr + len(data) <= v + len(bb):
                bb[addr - v:addr - v + len(data)] = data
                return
        stub_mem[addr] = data

    def get(addr, n):
        for v, bb in buf.items():
            if v <= addr < v + len(bb):
                return bytes(bb[addr - v:addr - v + n]).ljust(n, b'\0')  # narrow insn at a span end
        return stub_mem.get(addr, b'')[:n]

    for k, (site, target, link) in enumerate(sorted(w['native'])):
        stub = stubs + 8 * k
        stub_mem[stub] = struct.pack('<II', 0xf000f8df, target)
        put(tr(site), encode_branch(tr(site), stub, link))
    for site, target, link in sorted(w['cross']):
        put(tr(site), encode_branch(tr(site), tr(target) & ~1 if link else tr(target) & ~1, link))
    for p in w['pools']:
        if isinstance(p, tuple):
            continue
        put(tr(p), struct.pack('<I', tr(img.W(p))))
    for a, b, v in tplace:
        for i in range(0, b - a, 4):
            put(v + i, struct.pack('<I', tr(img.W(a + i))))

    bad, counts = [], {'native': 0, 'cross': 0, 'local': 0, 'pools': 0, 'tables': 0}
    md = img.md
    for site, kind, eff in w['branches']:
        vs = tr(site)
        raw = get(vs, 4)
        if (site, eff, 1) in w['native'] or (site, eff, 0) in w['native']:
            d = decode_bl(*struct.unpack('<HH', raw), vs)
            word = struct.unpack('<II', stub_mem.get(d[0] & ~1, b'\0' * 8)) if d else (0, 0)
            got = word[1] if word[0] == 0xf000f8df else None
            counts['native'] += 1
        elif (site, eff, 1) in w['cross'] or (site, eff, 0) in w['cross']:
            d = decode_bl(*struct.unpack('<HH', raw), vs)
            got = (untr(d[0]) | 1) if d else None
            counts['cross'] += 1
        else:
            i = next(iter(md.disasm(raw, vs)), None)
            t = target_of(i) if i else None
            got = (untr(t) | 1) if t is not None else None
            counts['local'] += 1
        want = eff if kind != 'blx' else eff & ~3
        if got is None or (got | (0 if kind == 'blx' else 1)) != want:
            bad.append((site, kind, want, got))
    for p in w['pools']:
        if isinstance(p, tuple):
            continue
        counts['pools'] += 1
        if untr(struct.unpack('<I', get(tr(p), 4))[0]) != img.W(p):
            bad.append((p, 'pool', img.W(p), None))
    for a, b, v in tplace:
        for i in range(0, b - a, 4):
            counts['tables'] += 1
            if untr(struct.unpack('<I', get(v + i, 4))[0]) != img.W(a + i):
                bad.append((a + i, 'table', img.W(a + i), None))
    return counts, bad


def emit_header(img, spans, w, path):
    L = ['/* SPDX-License-Identifier: MIT */',
         '/* Generated by tools/z7_filtered_playback_analysis.py. Addresses only.',
         ' * Original-Z7 C 3.80 counterpart of JKWTCN z7ii-extensions playback_shadow_native.h.',
         ' * Research output: not used by any plugin yet. */',
         '#define Z7_FILTER_TASK_SLOT 0x%08xu' % TASK_SLOT,
         '#define Z7_FILTER_TASK_STOCK 0x%08xu' % TASK_ENTRY,
         '#define Z7_FILTER_NATIVE_FOUND 0x%08xu' % NATIVE_FOUND,
         '#define Z7_FILTER_NATIVE_NO_MATCH 0x%08xu' % NATIVE_NO_MATCH,
         '#define Z7_FILTER_SPANS %du' % len(spans),
         'static const struct { z7_u32 start,bytes,hash; } z7_filter_spans[]={']
    for a, b in spans:
        L.append('    {0x%08xu,0x%05xu,0x%08xu},' % (a, b - a, fnv1a(img.B(a, b - a))))
    L.append('};')
    L.append('static const struct { z7_u32 start,bytes,hash; } z7_filter_tables[]={')
    for a, n in TABLES:
        L.append('    {0x%08xu,0x%04xu,0x%08xu},' % (a, n, fnv1a(img.B(a, n))))
    L.append('};')

    def sp(x):
        return next(k for k, (a, b) in enumerate(spans) if a <= x < b)
    L.append('/* RAM A/B handler words: redirect in place, never copy ROM A/B. */')
    L.append('static const struct { z7_u32 address,native; } z7_filter_ram_handlers[]={')
    for address,value in ram_redirects(img,spans):L.append('    {0x%08xu,0x%08xu},' % (address,value))
    L.append('};')
    L.append('/* {span, offset, native target, link}: branches to native code (stubbed). */')
    L.append('static const struct { z7_u32 span,offset,target,link; } z7_filter_branches[]={')
    for s, t, l in sorted(w['native']):
        L.append('    {%du,0x%05xu,0x%08xu,%du},' % (sp(s), s - spans[sp(s)][0], t, l))
    L.append('};')
    L.append('/* {span, offset, native target, link}: branches into another span (direct). */')
    L.append('static const struct { z7_u32 span,offset,target,link; } z7_filter_cross[]={')
    for s, t, l in sorted(w['cross']):
        L.append('    {%du,0x%05xu,0x%08xu,%du},' % (sp(s), s - spans[sp(s)][0], t, l))
    L.append('};')
    L.append('/* {span, offset}: literal words to translate. */')
    L.append('static const struct { z7_u32 span,offset; } z7_filter_pools[]={')
    for p in sorted(x for x in w['pools'] if not isinstance(x, tuple)):
        L.append('    {%du,0x%05xu},' % (sp(p), p - spans[sp(p)][0]))
    L.append('};')
    for name, up, sites, callee in SITES:
        L.append('/* %s: upstream %s; native callee 0x%08x */' % (name, up, callee))
        L.append('static const z7_u32 z7_filter_%s_sites[]={%s};' % (name, ','.join('0x%08xu' % s for s in sites)))
    L.append('static const z7_u32 z7_filter_query_api[]={%s};' % ','.join('0x%08xu' % s for s in QUERY_API))
    for k, v in list(NATIVE.items()) + list(RAM.items()):
        nm = re.sub(r'\W', '_', k.split('(')[0]).upper()
        L.append('#define Z7_FILTER_%s 0x%08xu /* upstream %s */' % (nm, v, k.split('(')[1].rstrip(')')))
    path.write_text('\n'.join(L) + '\n')


def validate_z72(path):
    img = Image(path)
    R, N, T, TN = 0x1063dc00, 0x36400, 0x119e04bc, 0xcc4
    roots = [0x1063dc04] + [img.W(T + i) for i in range(0, TN, 4) if img.W(T + i) & 1 and R <= img.W(T + i) < R + N]
    w = walk(img, [(R, R + N)], roots, [(T, TN)])
    txt = UPSTREAM_H.read_text()
    up = {(int(o, 16), int(t, 16), int(l)) for o, t, l in re.findall(r'\{0x([0-9a-f]+)u,0x([0-9a-f]+)u,(\d)u\}', txt)}
    upp = {int(x, 16) for x in re.findall(r'0x([0-9a-f]+)u', re.search(r'filter_pools\[\]=\{(.*?)\};', txt, re.S).group(1))}
    mine = {(a - R, t, l) for a, t, l in w['native']}
    mp = {p - R for p in w['pools'] if not isinstance(p, tuple)}
    hashes = (fnv1a(img.B(R, N)) == int(re.search(r'FILTER_NATIVE_HASH 0x([0-9a-f]+)', txt).group(1), 16),
              fnv1a(img.B(T, TN)) == int(re.search(r'FILTER_TABLE_HASH 0x([0-9a-f]+)', txt).group(1), 16))
    return {'upstream_records': len(up), 'regenerated': len(mine), 'common': len(up & mine),
            'only_upstream': ['%05x->%08x/%d' % x for x in sorted(up - mine)],
            'only_regenerated': len(mine-up), 'pools_regenerated': len(mp), 'pools_upstream': len(upp), 'pools_common': len(upp & mp), 'fnv1a_region_table_match': hashes}


def export_copy(img,spans,w,out):
    """Offline artifact only. No module installs this copy or RAM redirects."""
    place,stubs=layout(spans,0xa4000000)
    table=stubs+8*(len(w['native'])+64);end=table+TABLES[0][1]
    base=place[0][2];data=bytearray(end-base)
    def translate(x):
        for a,b,v in place+[(TABLES[0][0],sum(TABLES[0]),table)]:
            if a<=x&~1<b:return v+x-a
        return x
    for a,b,v in place:data[v-base:v-base+b-a]=img.B(a,b-a)
    a,n=TABLES[0];data[table-base:table-base+n]=img.B(a,n)
    for k,(site,target,link) in enumerate(sorted(w['native'])):
        stub=stubs+8*k
        struct.pack_into('<II',data,stub-base,0xf000f8df,target)
        off=translate(site)-base;data[off:off+4]=encode_branch(translate(site),stub,link)
    for site,target,link in sorted(w['cross']):
        off=translate(site)-base;data[off:off+4]=encode_branch(translate(site),translate(target)&~1,link)
    for p in w['pools']:struct.pack_into('<I',data,translate(p)-base,translate(img.W(p)))
    for p in range(a,a+n,4):struct.pack_into('<I',data,table-base+p-a,translate(img.W(p)))
    (out/'copy.bin').write_bytes(data)
    import hashlib
    metadata=dict(base=base,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),
        image_sha256=hashlib.sha256(img.data).hexdigest(),task_slot=TASK_SLOT,task_entry=TASK_ENTRY,
        spans=place,table_C=[a,n,table],stubs=stubs,
        ram_redirects=[(address,value,translate(value)) for address,value in ram_redirects(img,spans)],
        records=sorted(w['native']),cross=sorted(w['cross']),pools=sorted(w['pools']))
    (out/'copy.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--z7', default=str(Z7_IMAGE))
    ap.add_argument('--out', default=str(OUT))
    ap.add_argument('--validate-z72', nargs='?', const=str(Z72_IMAGE), default=None)
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    if '.private' not in out.parts:
        sys.exit('output must stay under .private/')
    if out.exists():sys.exit("Choose a new private output directory")
    out.mkdir(parents=True)
    summary = {}
    if a.validate_z72:
        summary['z72_validation'] = validate_z72(a.validate_z72)
        print('Z7II validation:', json.dumps(summary['z72_validation']))
    img = Image(a.z7)
    spans, roots, w = find_spans(img)
    problems = check_sites(img, w)
    if w['tb_unknown']:problems.append('Unknown switch tables')
    if len(ram_redirects(img,spans))!=133:problems.append('Expected 133 RAM handler redirects')
    switches=(0x102d4a7c,0x103061a8,0x103062de,0x1030641a,0x10308194)
    if not all(s in w['seen'] for s in switches):problems.append('Missing one of the five corrected switches')
    data_words=w['literal_bytes']|w['switch_bytes']
    if any(site in data_words or site+2 in data_words for site,_,_ in w['native']|w['cross']):
        problems.append('A branch record overlaps literal/switch data')
    if w['crossing']:
        problems += ['unrelocatable branch %08x %s -> %08x' % x for x in sorted(w['crossing'])]
    counts, bad = offline_check(img, spans, TABLES, w)
    summary.update({
        'spans': [['%08x' % x, '%08x' % y, y - x] for x, y in spans],
        'span_bytes': sum(y - x for x, y in spans), 'roots': len(roots),
        'reached_instructions': len(w['seen']), 'native_records': len(w['native']),
        'cross_records': len(w['cross']), 'pool_words': sum(1 for p in w['pools'] if not isinstance(p, tuple)),
        'ram_redirect_words': len(ram_redirects(img,spans)), 'unknown_switch_tables': w['tb_unknown'],
        'corrected_switches_reached': sum(s in w['seen'] for s in switches),
        'hook_sites_reached': sum(s in w['seen'] for _,_,sites,_ in SITES for s in sites),
        'offline_check': counts, 'offline_failures': ['%08x %s want %s got %s' % (s, k, hex(x), hex(g) if g else None)
                                                      for s, k, x, g in bad[:50]],
        'problems': problems,
    })
    emit_header(img, spans, w, out / 'z7_playback_shadow_native.h')
    (out / 'summary.json').write_text(json.dumps(summary, indent=1))
    print('spans %d (%#x bytes), reached %d insns, native %d, cross %d, pools %d' % (
        len(spans), summary['span_bytes'], len(w['seen']), len(w['native']), len(w['cross']), summary['pool_words']))
    print('offline check:', counts, 'failures', len(bad))
    print('problems:', len(problems))
    for p in problems[:20]:
        print('  ', p)
    validation=summary.get('z72_validation')
    invalid=validation and (validation['common']!=1344 or validation['regenerated']!=1344 or validation['pools_common']!=26 or validation['pools_regenerated']!=26 or not all(validation['fnv1a_region_table_match']))
    export_copy(img,spans,w,out)
    return 1 if bad or problems or invalid else 0


if __name__ == '__main__':
    sys.exit(main())
