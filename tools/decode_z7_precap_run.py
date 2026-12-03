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
Version 5 extends each generation with five admission snapshots, the raw AF
mask, the bypass count and the copy preparation result (96-byte records).
Correction: that build bypassed body-input state, not the AF-source mask;
its legacy af_raw/af_allowed keys refer to body input. Version 6 retains
96-byte generations, uses the final three fields for owned half/down/up,
and appends four global input counters. It executes the stock capture entry.
Version 7 (owned build with half-press diagnostics) also appends whether the
input hook is live, its dispatch count, the number of half callbacks seen,
the times the ring became ready, and the last 16 half callbacks: kind
(half-down / half-up), the checks that refused ownership, and the raw switch,
body-input and input-busy words.
Version 8 (the ring is leased per burst) appends per generation: Nikon's free
87 MB blocks before leasing, after leasing and after returning the ring; card
jobs seen while not holding; hold attempts; a bit per hold refusal reason;
the first refusal's reason and its detail (n | destination<<8 | kind<<16 |
MB<<24). Version 9 (ring leased once again, 5 slots, JPEG size read from
record +0x10) drops the after-leasing count and adds per generation the first
refusal's JPEG size and pool 0x10's table words +0x20..+0x2C at burst start
and end (the byte at +0x20 decides whether Nikon's free is deferred).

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
HALVES = 16
GDIAG = ('big_start', 'big_leased', 'big_end', 'not_holding', 'attempts', 'why_mask', 'first_why', 'first_detail')
GDIAG9 = ('big_start', 'big_end', 'not_holding', 'attempts', 'why_mask', 'first_why', 'first_detail', 'first_total')
HOLD_WHY = {1: 'request not in RAM or busy', 2: 'multi-file job (NEF+JPEG?)', 3: 'second part of a multi-file job',
            4: 'not one file or owner not in RAM', 5: 'context not in RAM or flag +0xA3 set',
            6: 'destination not card or no card lease', 7: 'not a JPEG kind', 8: 'no ring leased',
            21: 'JPEG over slot (v8: or record shape)', 26: 'size field shape (+0x14 set or under 8 bytes)', 22: 'part getter failed', 23: 'part outside RAM/pool or size',
            24: 'part sizes do not add up', 25: 'not FFD8'}
HALF = ('seq', 'ms', 'kind_why', 'sw0', 'body', 'busy', 'misc', 'fef3')
WHY = ((0, 'ring not idle'), (1, 'pre-capture off'), (2, 'error set'), (3, 'release pending'), (4, 'rearm block'),
       (5, 'switch word shows no half-press'), (6, 'switch word shows full press'), (7, 'pixel-shift mode'),
       (8, 'pixel-shift busy'), (9, 'a201d510 set'), (10, 'a18237c6 set'), (11, 'menu visible'),
       (12, 'not stills (0x576)'), (13, 'capture running'), (14, 'release slot busy'), (15, 'body input a238c22c set'),
       (16, 'input busy a238c284 set'), (17, 'card hook not installed'), (18, 'card slot native'),
       (20, 'already owned'), (21, 'swallowed: release still pending'))


def dcf(i):
    return dict(folder=i >> 19, number=(i >> 5) & 0x3fff, kind=i & 31)


def decode(data):
    h = dict(zip(HEAD, struct.unpack_from('<15I', data)))
    if h['magic'] != 0x5043375A or h['version'] not in (1, 2, 3, 4, 5, 6, 7, 8, 9):
        raise ValueError('not a Z7PCAP.DAT v1-v9 file')
    gb, fb = h['gen_bytes'], h['frame_bytes']
    words = 14 if h['version'] == 1 else 24 if h['version'] >= 5 else 16
    if gb != 4 * words or fb != 32:
        raise ValueError('unexpected record sizes')
    base = 60
    tail = {3: 48, 4: 64, 5: 64, 6: 80, 7: 80 + 16 + HALVES * 32, 8: 80 + 16 + HALVES * 32 + GENS * 32, 9: 80 + 16 + HALVES * 32 + GENS * 64}.get(h['version'], 0)
    if len(data) != base + GENS * gb + FRAMES * fb + tail:
        raise ValueError('unexpected size %d' % len(data))
    if tail:   # v3: heap probe (slot size MB, blocks the heap gave) and JPEGs over the slot size
        w = struct.unpack_from('<12I', data, base + GENS * gb + FRAMES * fb)
        h['heap_probe'] = [dict(slot_mb=w[2 * i], blocks=w[2 * i + 1]) for i in range(5) if w[2 * i]]
        h['too_big'] = w[10]
        if h['version'] >= 4:   # v4: ring memory from Nikon's image pool 0x10
            p = struct.unpack_from('<4I', data, base + GENS * gb + FRAMES * fb + 48)
            h['pool'] = dict(free_16mb=p[0], free_87mb_before=p[1], free_87mb_after=p[2], base=p[3])
        if h['version'] >= 6:
            o = base + GENS * gb + FRAMES * fb + 64
            h['input'] = dict(zip(('half_downs','half_ups','release_pending','early_fulls'),struct.unpack_from('<4I',data,o)))
        if h['version'] >= 7:
            o = base + GENS * gb + FRAMES * fb + 80
            h['hook'] = dict(zip(('input_ready', 'dispatches', 'half_seen', 'idle_entries'), struct.unpack_from('<4I', data, o)))
            halves = []
            for k in range(HALVES):
                e = dict(zip(HALF, struct.unpack_from('<8I', data, o + 16 + 32 * k)))
                if not e['seq']:
                    continue
                e['kind'] = {1: 'half-down', 2: 'half-up'}.get(e['kind_why'] >> 28, e['kind_why'] >> 28)
                e['why'] = e['kind_why'] & 0x0fffffff
                e['why_text'] = [t for b, t in WHY if e['why'] & (1 << b)]
                e.update(state=e['misc'] & 255, window=(e['misc'] >> 8) & 255, error=(e['misc'] >> 16) & 255,
                         capture=e['misc'] >> 24)
                halves.append(e)
            h['halves'] = sorted(halves, key=lambda e: e['seq'])
        if h['version'] >= 8:
            o = base + GENS * gb + FRAMES * fb + 80 + 16 + HALVES * 32
            if h['version'] == 8:
                h['burst'] = [dict(zip(GDIAG, struct.unpack_from('<8I', data, o + 32 * k))) for k in range(GENS)]
            else:
                h['burst'] = []
                for k in range(GENS):
                    w = struct.unpack_from('<16I', data, o + 64 * k)
                    b = dict(zip(GDIAG9, w[:8]));b.update(pool_start=list(w[8:12]), pool_end=list(w[12:16]), big_leased=None)
                    h['burst'].append(b)
    gens = []
    for k in range(GENS):
        values = struct.unpack_from('<%dI' % words, data, base + k * gb)
        g = dict(zip(GEN, values))
        if h['version'] >= 5:
            g['admission'] = dict(zip(('capture_state', 'body_input', 'af_mask', 'input_flag', 'release_ready'), values[16:21]))
        if h['version'] == 5:
            # Legacy field names: the failed v5 build redirected BODY input,
            # not the AF-source getter. Preserve keys for old audit consumers.
            g.update(af_raw=values[21], af_allowed=values[22], prepare=values[23])
            g['bypass_target'] = 'body_input'
        elif h['version'] >= 6:
            g.update(half_owned=values[21],half_downs=values[22],half_ups=values[23])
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
    if 'hook' in h:
        k = h['hook']
        print('input hook %s, %d dispatches, %d half callbacks seen, ring ready %d time(s); owned downs %d ups %d early fulls %d'
              % ('live' if k['input_ready'] else 'NOT live', k['dispatches'], k['half_seen'], k['idle_entries'],
                 h['input']['half_downs'], h['input']['half_ups'], h['input']['early_fulls']))
        for e in h['halves']:
            print('  half #%d %d ms %s: %s; sw0 %#010x body %#x busy %#x state %d window %d error %d capture %d 0x576 %d'
                  % (e['seq'], e['ms'], e['kind'], ', '.join(e['why_text']) or ('owned' if e['kind'] == 'half-down' else 'forwarded'),
                     e['sw0'], e['body'], e['busy'], e['state'], e['window'], e['error'], e['capture'], e['fef3']))
    for g in d['generations']:
        if 'burst' in h:
            b = h['burst'][g['gen'] % GENS]
            print('  burst: 87 MB blocks %d before,%s %d after; jobs while not holding %d; hold attempts %d; refused for %s%s'
                  % (b['big_start'], '' if b['big_leased'] is None else ' %d leased,' % b['big_leased'], b['big_end'], b['not_holding'], b['attempts'],
                     ', '.join(HOLD_WHY.get(k, str(k)) for k in range(32) if b['why_mask'] >> k & 1) or 'nothing',
                     '; first: %s (n %d, destination %d, kind %d, %d MB)' % (HOLD_WHY.get(b['first_why'], b['first_why']),
                     b['first_detail'] & 255, b['first_detail'] >> 8 & 255, b['first_detail'] >> 16 & 255, b['first_detail'] >> 24)
                     if b['first_why'] else ''))
            if 'pool_start' in b:
                print('    pool +0x20..+0x2c at start %s, at end %s; first refused JPEG %d bytes'
                      % (' '.join('%08x' % x for x in b['pool_start']), ' '.join('%08x' % x for x in b['pool_end']), b['first_total']))
        if 'admission' in g:
            print('  admission %s' % g['admission'])
            if 'af_raw' in g:print('  legacy BODY bypass: raw %#x allowed %d; prepare %d' % (g['af_raw'],g['af_allowed'],g['prepare']))
            else:print('  half owned %d, downs %d, ups %d' % (g['half_owned'],g['half_downs'],g['half_ups']))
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
