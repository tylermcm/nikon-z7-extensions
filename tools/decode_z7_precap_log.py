#!/usr/bin/env python3
"""Decode A:\\Z7PRE.DAT (read-only pre-capture probe log, version 2) to JSON.
usage: decode_z7_precap_log.py Z7PRE.DAT out.json"""
import json, struct, sys
KIND = ('file', 'card', 'notify')
d = open(sys.argv[1], 'rb').read()
magic, version, ebytes, events, stored, installed, saves, *by_kind = struct.unpack_from('<10I', d)
assert magic == 0x4552375a and version == 2 and ebytes == 440, (hex(magic), version, ebytes)
codes = struct.unpack_from('<64I', d, 40)
out = dict(events=events, stored=stored, installed=installed, saves=saves,
           by_kind=dict(zip(KIND, by_kind)),
           codes={'0x%08x' % codes[2 * i]: codes[2 * i + 1] for i in range(32) if codes[2 * i + 1]}, log=[])
rows = []
for k in range(stored):
    e = struct.unpack_from('<110I', d, 296 + 440 * k)
    rows.append(dict(seq=e[0], ms=e[1], kind=KIND[e[2]] if e[2] < 3 else e[2], a0='0x%x' % e[3], a1='0x%x' % e[4],
                     ptr='0x%x' % e[5], words=['%08x' % w for w in e[6:102]],
                     derived=dict(zip(('owner', 'context', 'destination', 'card_lease', 'file_lease', 'id_status', 'file_count', 'card_count'), ('0x%x' % w for w in e[102:110])))))
out['log'] = sorted(rows, key=lambda r: r['seq'])
open(sys.argv[2], 'w').write(json.dumps(out, indent=1))
t0 = out['log'][0]['ms'] if out['log'] else 0
for r in out['log']:
    print('%4d %7d %-6s a0=%-10s a1=%-10s %s' % (r['seq'], r['ms'] - t0, r['kind'], r['a0'], r['a1'], ' '.join(r['words'][:8])))
print(json.dumps({k: v for k, v in out.items() if k != 'log'}))
