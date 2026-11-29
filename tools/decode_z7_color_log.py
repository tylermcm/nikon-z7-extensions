#!/usr/bin/env python3
"""Decode A:\\Z7CLR.BIN, the read-only colour-table log (MIT).

Each entry is one upload-worker message with an ISP root: the 53 root words,
the 176-byte matrix block (root[21]), six RGB tables of 66 u16 (root[25]) and
twelve CPXS tables of 32 s16 (root[26]). Version 2 logs both upload workers
(A and B) and summarises every other message (first eight words). This prints
the layout on the original Z7 (pointer masks, node ranges, live vs capture)
so the Z7II assumptions can be confirmed before anything writes a table.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

MAGIC, ENTRY, OTHER = 0x4C43375A, 2044, 44
M0, R0 = 308, 308 + 176   # after 6 header words, 53 root words and 18 table pointers
C0 = R0 + 6 * 132


def entry(e):
    seq, ms, code, msg, root, flags = struct.unpack_from('<6I', e)
    words = struct.unpack_from('<53I', e, 24)
    ptrs = struct.unpack_from('<18I', e, 236)
    rgb = [struct.unpack_from('<66H', e, R0 + 132 * i) for i in range(6)]
    cpxs = [struct.unpack_from('<32h', e, C0 + 64 * i) for i in range(12)]
    return {
        'seq': seq, 'ms': ms, 'code': code, 'msg': '%#x' % msg, 'root': '%#x' % root, 'flags': '%#x' % flags,
        'root_21_matrix': '%#x' % words[21], 'root_25_rgb': '%#x' % words[25], 'root_26_cpxs': '%#x' % words[26],
        'root_51': '%#x' % words[51], 'matrix_selector_0x3a': e[M0 + 0x3A],
        'rgb_pointer_mask': '%#x' % sum(1 << i for i, p in enumerate(ptrs[:6]) if p),
        'rgb': [{'ptr': '%#x' % ptrs[i], 'first': t[:4], 'last': t[-4:], 'max': max(t)} for i, t in enumerate(rgb)],
        'cpxs': [{'ptr': '%#x' % ptrs[6 + i], 'min': min(t), 'max': max(t)} for i, t in enumerate(cpxs)],
        'root_words': ['%#x' % w for w in words]}


def decode(data):
    if len(data) < 16:
        raise ValueError('file too short')
    magic, version = struct.unpack_from('<2I', data)
    if magic != MAGIC or version not in (1, 2):
        raise ValueError('not a colour log')
    if version == 1:
        _, _, eb, n, events, c0, c1, other, installed, last = struct.unpack_from('<10I', data)
        if eb != ENTRY or len(data) != 40 + n * ENTRY:
            raise ValueError('bad version 1 size')
        return {'version': 1, 'workers': {'A': {'events': events, 'by_code': [c0, c1, other],
                'entries': [entry(data[40 + k * ENTRY:40 + (k + 1) * ENTRY]) for k in range(n)]}}, 'installed': installed}
    h = struct.unpack_from('<18I', data)
    _, _, eb, ob, na, nb, ea, ebv, a0, a1, a2, b0, b1, b2, installed, others, saves, _ = h
    header = 72 + 32 * OTHER
    if eb != ENTRY or ob != OTHER or len(data) != header + 32 * ENTRY or na > 16 or nb > 16:
        raise ValueError('bad version 2 layout')
    other = []
    for k in range(min(others, 32)):
        w = struct.unpack_from('<11I', data, 72 + k * OTHER)
        other.append({'worker': 'B' if w[0] >> 31 else 'A', 'seq': w[0] & 0x7FFFFFFF, 'ms': w[1], 'msg': '%#x' % w[2],
                      'code': '%#x' % w[7], 'words': ['%#x' % x for x in w[3:11]]})
    other.sort(key=lambda o: o['seq'])
    workers = {}
    for name, n, events, codes, base in (('A', na, ea, (a0, a1, a2), header), ('B', nb, ebv, (b0, b1, b2), header + 16 * ENTRY)):
        es = [entry(data[base + k * ENTRY:base + (k + 1) * ENTRY]) for k in range(n)]
        es.sort(key=lambda e: e['seq'])
        workers[name] = {'events': events, 'by_code': list(codes), 'entries': es}
    return {'version': 2, 'installed': installed, 'saves': saves, 'others_total': others, 'workers': workers, 'other': other}


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('log', type=Path)
    p.add_argument('--full', action='store_true', help='include every root word')
    a = p.parse_args()
    out = decode(a.log.read_bytes())
    if not a.full:
        for w in out['workers'].values():
            for e in w['entries']:
                e.pop('root_words')
    json.dump(out, sys.stdout, indent=1)
    print()


if __name__ == '__main__':
    main()
