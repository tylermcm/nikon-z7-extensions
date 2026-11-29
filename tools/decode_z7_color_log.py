#!/usr/bin/env python3
"""Decode A:\\Z7CLR.BIN, the read-only colour-table log (MIT).

Each entry is one upload-worker message with an ISP root: the 53 root words,
the 176-byte matrix block (root[21]), six RGB tables of 66 u16 (root[25]) and
twelve CPXS tables of 32 s16 (root[26]). This prints what the layout looks
like on the original Z7 (pointer masks, node ranges, live vs capture) so the
Z7II assumptions can be confirmed before anything writes a table.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

MAGIC, HEADER, ENTRY = 0x4C43375A, 40, 2044
M0, R0 = 308, 308 + 176   # after 6 header words, 53 root words and 18 table pointers
C0 = R0 + 6 * 132


def decode(data):
    if len(data) < HEADER:
        raise ValueError('file too short')
    magic, version, entry_bytes, entries, events, c0, c1, other, installed, last = struct.unpack_from('<10I', data)
    if magic != MAGIC or version != 1 or entry_bytes != ENTRY:
        raise ValueError('not a version 1 colour log')
    if len(data) != HEADER + entries * ENTRY:
        raise ValueError('size %d does not match %d entries' % (len(data), entries))
    out = {'events': events, 'messages_by_code': {'0': c0, '1': c1, 'other': other}, 'installed': installed, 'entries': []}
    for k in range(entries):
        e = data[HEADER + k * ENTRY:HEADER + (k + 1) * ENTRY]
        seq, ms, code, msg, root, flags = struct.unpack_from('<6I', e)
        words = struct.unpack_from('<53I', e, 24)
        ptrs = struct.unpack_from('<18I', e, 236)
        rgb = [struct.unpack_from('<66H', e, R0 + 132 * i) for i in range(6)]
        cpxs = [struct.unpack_from('<32h', e, C0 + 64 * i) for i in range(12)]
        rgb_mask = sum(1 << i for i, p in enumerate(ptrs[:6]) if p)
        out['entries'].append({
            'seq': seq, 'ms': ms, 'code': code, 'msg': '%#x' % msg, 'root': '%#x' % root, 'flags': '%#x' % flags,
            'root_21_matrix': '%#x' % words[21], 'root_25_rgb': '%#x' % words[25], 'root_26_cpxs': '%#x' % words[26],
            'root_51': '%#x' % words[51], 'matrix_selector_0x3a': e[M0 + 0x3A],
            'rgb_pointer_mask': '%#x' % rgb_mask,
            'rgb': [{'ptr': '%#x' % ptrs[i], 'first': t[:4], 'last': t[-4:], 'max': max(t)} for i, t in enumerate(rgb)],
            'cpxs': [{'ptr': '%#x' % ptrs[6 + i], 'min': min(t), 'max': max(t)} for i, t in enumerate(cpxs)],
            'root_words': ['%#x' % w for w in words]})
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('log', type=Path)
    p.add_argument('--full', action='store_true', help='include every root word')
    a = p.parse_args()
    out = decode(a.log.read_bytes())
    if not a.full:
        for e in out['entries']:
            e.pop('root_words')
    json.dump(out, sys.stdout, indent=1)
    print()


if __name__ == '__main__':
    main()
