#!/usr/bin/env python3
"""Decode A:\\Z7PCAP.DAT from the JPEG pre-capture v1 build (precap.h) (MIT).

Header: magic 'Z7CP' (0x5043375A), version 1, record sizes, ring slots and
slot size, allocation tries, generations, frames held / passed to Nikon,
refused bursts, release-callback events and the last event code, error, and
the number of held frames. Then the last 16 generations and the last 64 held
frames (ring order by sequence number). Version 3 appends the memory probe
(per slot size, blocks obtained) and JPEGs over the slot size; version 4
(ring in Nikon's image pool 0x10) also the pool's free 16 MB blocks before
leasing, its free 87 MB blocks before and after, and the pool base.

usage: decode_z7_precap_run.py Z7PCAP.DAT [--json out.json]
"""
import argparse, json, struct
from pathlib import Path

HEAD = ('magic', 'version', 'frame_bytes', 'gen_bytes', 'slots', 'slot_bytes', 'alloc_tries', 'generations',
        'held', 'passed', 'refusals', 'events', 'last_event', 'error', 'frames')
GEN = ('gen', 'start_ms', 'result', 'press_ms', 'stop_ms', 'end_ms', 'held', 'passed', 'saved', 'failed',
       'first_id', 'last_id', 'window_ms', 'flags', 'rolled_back', 'refreshed')   # version 1: first 14
FRAME = ('gen', 'ms', 'id', 'bytes', 'slot', 'copy_ms', 'state', 'save')
STATES = {0: 'empty', 1: 'held', 2: 'saved', 3: 'save failed', 4: 'dropped'}
ERRORS = {0: None, 1: 'no memory', 2: 'refused', 3: 'not JPEG only', 4: 'burst did not stop'}
GENS, FRAMES = 16, 64


def dcf(i):
    return dict(folder=i >> 19, number=(i >> 5) & 0x3fff, kind=i & 31)


def decode(data):
    h = dict(zip(HEAD, struct.unpack_from('<15I', data)))
    if h['magic'] != 0x5043375A or h['version'] not in (1, 2, 3, 4):
        raise ValueError('not a Z7PCAP.DAT v1-v4 file')
    gb, fb = h['gen_bytes'], h['frame_bytes']
    words = 14 if h['version'] == 1 else 16
    if gb != 4 * words or fb != 32:
        raise ValueError('unexpected record sizes')
    base = 60
    tail = {3: 48, 4: 64}.get(h['version'], 0)
    if len(data) != base + GENS * gb + FRAMES * fb + tail:
        raise ValueError('unexpected size %d' % len(data))
    if tail:   # v3: heap probe (slot size MB, blocks the heap gave) and JPEGs over the slot size
        w = struct.unpack_from('<12I', data, base + GENS * gb + FRAMES * fb)
        h['heap_probe'] = [dict(slot_mb=w[2 * i], blocks=w[2 * i + 1]) for i in range(5) if w[2 * i]]
        h['too_big'] = w[10]
        if h['version'] >= 4:   # v4: ring memory from Nikon's image pool 0x10
            p = struct.unpack_from('<4I', data, base + GENS * gb + FRAMES * fb + 48)
            h['pool'] = dict(free_16mb=p[0], free_87mb_before=p[1], free_87mb_after=p[2], base=p[3])
    gens = []
    for k in range(GENS):
        g = dict(zip(GEN, struct.unpack_from('<%dI' % words, data, base + k * gb)))
        if g['gen']:
            g['flags_text'] = [t for b, t in ((1, 'refused'), (2, 'mixed output'), (4, 'stop timed out')) if g['flags'] & b]
            g['first'] = dcf(g['first_id']); g['last'] = dcf(g['last_id'])
            if g['press_ms']:
                g['press_after_start_ms'] = (g['press_ms'] - g['start_ms']) & 0xffffffff
            gens.append(g)
    gens.sort(key=lambda g: g['gen'])
    frames = []
    n = h['frames']
    for seq in range(max(0, n - FRAMES), n):
        f = dict(zip(FRAME, struct.unpack_from('<8I', data, base + GENS * gb + (seq % FRAMES) * fb)))
        f['seq'] = seq; f['state_text'] = STATES.get(f['state'], f['state']); f.update(dcf(f['id']))
        f['path'] = {0: None, 1: 'Nikon path', 2: 'A:\\PC_nnnn.JPG'}.get(f['save'] & 15)
        f['write_error'] = (f['save'] >> 4) & 15
        f['metadata'] = 'refreshed' if f['save'] & 0x100 else 'refresh failed' if f['save'] & 0x200 else None
        f['rolled_back'] = bool(f['save'] & 0x1000)
        frames.append(f)
    h['error_text'] = ERRORS.get(h['error'], h['error'])
    return dict(header=h, generations=gens, frames=frames)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('log', type=Path)
    p.add_argument('--json', type=Path)
    a = p.parse_args()
    d = decode(a.log.read_bytes())
    h = d['header']
    print('slots %d x %d MB, generations %d, held %d, passed to Nikon %d, refused %d, callback events %d (last %#x), error %s'
          % (h['slots'], h['slot_bytes'] >> 20, h['generations'], h['held'], h['passed'], h['refusals'], h['events'],
             h['last_event'], h['error_text']))
    if 'pool' in h:
        p = h['pool']
        print('image pool 0x10 at %#x: %d free 16 MB blocks before leasing; free 87 MB blocks %d before, %d after'
              % (p['base'], p['free_16mb'], p['free_87mb_before'], p['free_87mb_after']))
    if 'heap_probe' in h:
        print('%s probe: %s; JPEGs larger than the slot: %d' % ('pool' if 'pool' in h else 'heap',
            ', '.join('%d MB x %d' % (p['slot_mb'], p['blocks']) for p in h['heap_probe']) or 'none', h['too_big']))
    for g in d['generations']:
        print('gen %d: result %#x held %d passed %d saved %d failed %d refreshed %s rolled back %s window %d ms%s %s'
              % (g['gen'], g['result'], g['held'], g['passed'], g['saved'], g['failed'], g.get('refreshed', '-'),
                 g.get('rolled_back', '-'), g['window_ms'],
                 ' press +%d ms' % g['press_after_start_ms'] if 'press_after_start_ms' in g else '', ' '.join(g['flags_text'])))
    for f in d['frames']:
        extra = [x for x in (f['path'], 'write error' if f['write_error'] else None, f['metadata'],
                             'number rolled back' if f['rolled_back'] else None) if x]
        print('  #%d gen %d %d/%04d %d bytes copy %d ms: %s%s' % (f['seq'], f['gen'], f['folder'], f['number'], f['bytes'],
              f['copy_ms'], f['state_text'], ' (%s)' % ', '.join(extra) if extra else ''))
    if a.json:
        a.json.write_text(json.dumps(d, indent=1) + '\n')


if __name__ == '__main__':
    main()
