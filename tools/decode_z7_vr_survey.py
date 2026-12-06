"""Decode the read-only original-Z7 VR chip RAM survey Z7VRMAP.DAT (MIT).

The module (z7-native-modules/plugins/vr_survey.h) reads stabilizer-chip RAM
0x0000..0x2FFF with Nikon's F040 reads and stores one record per dump, in a
new file each power-on (Z7VRMAP.DAT, then Z7VRMAP1..9.DAT; header file_index):

  header (1024 bytes): counters, the two dump sets' address ranges, and two
      copies of main RAM 0xA18B592C..0xA18B5A2F (the BodyVr descriptor table;
      F041 write entry at +0xA8: cmd +0xAA, sub +0xAB; F040 read entry at
      +0xE4: cmd +0xE6, sub +0xE7), at the first worker tick and at the save;
  version 2 only, at 0x400 (1024 bytes): the time of the header-only marker
      save, the gate bits of every worker tick until the first read, Nikon's
      BodyVr service state at the first timeout and on later ticks (a ring of
      48), and how many dumps a VR Off change stopped;
  records (from header_bytes: 0x400 in version 1, 0x800 in version 2): a
      64-byte header, then the bytes read, in the set's range order. A dump
      that stopped early keeps only what it read (bytes == valid).

Output (a new directory under .private/): summary.json, and one .bin per
record holding exactly the bytes read. Files from the VR write test build
(plugins/vr_write_test.h, result file: tools/decode_z7_vr_write.py) also hold
reason 5 records: the sets 3 (blocks A and B) and 4 (0x0058..0x0067), and
full dumps. With --defaults DIR (holding
vr_paramA_default.bin and vr_paramB_default.bin) each full dump's parameter
blocks are compared with the chip program's ROM defaults.
"""
import argparse
import json
import struct
from pathlib import Path

MAGIC, VERSION, RECORD_MAGIC, EXT_MAGIC = 0x5356375a, 2, 0x31525356, 0x32585356
HEADER_BYTES, RECORD_BYTES, DESC_BYTES = 0x400, 64, 0x104
VERSIONS = {1: HEADER_BYTES, 2: HEADER_BYTES + 0x400}   # version: header_bytes (records start there)
EXT_FIELDS = ('magic', 'gate_ticks', 'ring_count', 'first_read_ms', 'marker_ms', 'stop_ms', 'stop_state', 'stop_busy',
              'stop_slot', 'vr_aborts')
GATE_LOG, RING = 48, 48
DESC_ADDRESS = 0xa18b592c
HEADER_FIELDS = (
    'magic', 'version', 'header_bytes', 'record_bytes', 'file_bytes', 'records', 'data_used', 'data_size',
    'chunk', 'flags', 'stop_reason', 'boot_ms', 'now_ms', 'ticks', 'sends', 'completions',
    'refused', 'errors', 'timeouts', 'not_idle', 'gated', 'gate_last', 'dropped', 'late',
    'saves', 'save_errors', 'last_save_ms', 'presses', 'read_ms_total', 'read_ms_max', 'reads_timed', 'inflight_busy',
    'inflight_last', 'vr_mode', 'focal', 'lens', 'full_dumps', 'small_dumps', 'vr_mode_dumps', 'lens_dumps',
    'desc_first_ms', 'desc_last_ms', 'bindings', 'file_index')
RECORD_FIELDS = ('magic', 'reason', 'set', 'seq', 'press', 'index', 'start_ms', 'end_ms', 'status', 'fail_address',
                 'bytes', 'valid', 'reads', 'read_ms_max', 'vr_mode', 'focal', 'lens', 'd2')
RECORD_FORMAT = '<IHHIHH' + 'I' * 12
assert struct.calcsize(RECORD_FORMAT) == RECORD_BYTES
REASONS = {1: 'boot', 2: 'vr-mode', 3: 'half-press', 4: 'lens', 5: 'write-test'}
SETS = {1: 'full', 2: 'half-press', 3: 'blocks-a-b', 4: 'write-field'}
WRITE_SETS = {3: [(0x0000, 0x0b00), (0x2000, 0x0100)], 4: [(0x0058, 0x0010)]}   # fixed in vr_survey.h
FLAGS = {1: 'native', 2: 'bound', 4: 'stopped', 8: 'area-full', 16: 'descriptor-copied'}
STOPS = {0: None, 1: 'two timeouts', 2: 'three device errors', 3: 'firmware mismatch', 4: 'no free file name'}
GATES = {1: 'pixel shift', 2: 'VR move', 4: 'merge', 8: 'trap', 16: 'capture', 32: 'movie', 64: 'half-press',
         128: 'VR off or unsettled'}
VR_MODES = {0: 'Off', 1: 'Normal', 2: 'Sport'}
BLOCKS = {'A': (0x0000, 0x0b00), 'B': (0x2000, 0x0100)}


def status_name(status):
    if status == 0:
        return 'ok'
    if status & 0x200:
        return 'gated: ' + ', '.join(n for b, n in GATES.items() if status & b)
    return {0x100: 'service not idle', 0x101: 'send refused', 0x102: 'timeout', 0x103: 'wrong event',
            0x105: 'range check', 0x106: 'no room'}.get(status, 'device status %d' % status)


def bits(value, names):
    return [n for b, n in names.items() if value & b]


def parse(data):
    """Validate and split a Z7VRMAP.DAT image. Raises ValueError on a bad file."""
    if len(data) < HEADER_BYTES:
        raise ValueError('shorter than the header')
    words = struct.unpack_from('<%dI' % len(HEADER_FIELDS), data, 0)
    h = dict(zip(HEADER_FIELDS, words))
    if h['magic'] != MAGIC or h['version'] not in VERSIONS:
        raise ValueError('not a version-1 or version-2 survey file')
    start = VERSIONS[h['version']]
    if h['header_bytes'] != start or h['record_bytes'] != RECORD_BYTES:
        raise ValueError('unexpected header or record size')
    if h['file_bytes'] != start + h['data_used'] or h['file_bytes'] > len(data) or h['data_used'] > h['data_size']:
        raise ValueError('file size does not match the header')
    ext = None
    if h['version'] >= 2:
        ext = dict(zip(EXT_FIELDS, struct.unpack_from('<%dI' % len(EXT_FIELDS), data, 0x400)))
        if ext['magic'] != EXT_MAGIC or ext['gate_ticks'] > GATE_LOG or ext['ring_count'] > RING:
            raise ValueError('bad version-2 block')
        ext['gate_log'] = list(struct.unpack_from('<%dI' % ext['gate_ticks'], data, 0x440))
        ext['ring'] = [dict(zip(('ms', 'state', 'busy', 'slot'), struct.unpack_from('<4I', data, 0x500 + 16 * i)))
                       for i in range(ext['ring_count'])]
    ranges = {}
    for s in (1, 2):
        rs = []
        for k in range(8):
            a, n = struct.unpack_from('<HH', data, 0xb0 + (s - 1) * 32 + 4 * k)
            if not n:
                break
            if a + n > 0x3000:
                raise ValueError('range outside 0x0000..0x2FFF')
            rs.append((a, n))
        ranges[s] = rs
    desc_first = data[0x100:0x100 + DESC_BYTES]
    desc_last = data[0x280:0x280 + DESC_BYTES]
    records, offset, end = [], start, start + h['data_used']
    while offset < end:
        if offset + RECORD_BYTES > end:
            raise ValueError('record header runs past the data')
        r = dict(zip(RECORD_FIELDS, struct.unpack_from(RECORD_FORMAT, data, offset)))
        if r['set'] in WRITE_SETS and r['set'] not in ranges:
            ranges[r['set']] = WRITE_SETS[r['set']]
        if r['magic'] != RECORD_MAGIC or r['set'] not in ranges or r['bytes'] != r['valid'] or r['bytes'] % 4:
            raise ValueError('bad record at 0x%x' % offset)
        total = sum(n for _, n in ranges[r['set']])
        if r['bytes'] > total or offset + RECORD_BYTES + r['bytes'] > end:
            raise ValueError('record data too long at 0x%x' % offset)
        r['data'] = data[offset + RECORD_BYTES:offset + RECORD_BYTES + r['bytes']]
        r['offset'] = offset
        records.append(r)
        offset += RECORD_BYTES + r['bytes']
    if len(records) != h['records']:
        raise ValueError('record count does not match the header')
    return dict(header=h, ranges=ranges, desc_first=desc_first, desc_last=desc_last, records=records, ext=ext)


def chip_bytes(record, ranges):
    """{chip address: byte} for every byte the record holds."""
    out, p, data = {}, 0, record['data']
    for a, n in ranges[record['set']]:
        take = min(n, len(data) - p)
        for i in range(max(0, take)):
            out[a + i] = data[p + i]
        p += n
        if p >= len(data):
            break
    return out


def span(memory, start, length):
    """bytes for [start, start+length) or None if any byte is missing."""
    try:
        return bytes(memory[start + i] for i in range(length))
    except KeyError:
        return None


def diff_ranges(old, new):
    """Address ranges [start, end) where two chip_bytes maps differ (common addresses only)."""
    changed = sorted(a for a in old.keys() & new.keys() if old[a] != new[a])
    out = []
    for a in changed:
        if out and out[-1][1] == a:
            out[-1][1] = a + 1
        else:
            out.append([a, a + 1])
    return [(s, e) for s, e in out]


def descriptor(desc):
    """F041 write and F040 read entries of the BodyVr descriptor table."""
    if len(desc) < DESC_BYTES or not any(desc):
        return None
    return dict(write_entry=desc[0xa8:0xa8 + 8].hex(), write_cmd=desc[0xaa], write_sub=desc[0xab],
                read_entry=desc[0xe4:0xe4 + 8].hex(), read_cmd=desc[0xe6], read_sub=desc[0xe7])


def block_check(memory, defaults=None):
    out = {}
    for name, (a, n) in BLOCKS.items():
        b = span(memory, a, n)
        if b is None:
            continue
        e = dict(signature=b[:4] == b'BVR1' and b[-4:] == b'EMDM', date=b[-8:-4].hex())
        if defaults and name in defaults:
            d = defaults[name]
            diffs = [i for i in range(min(len(d), n)) if b[i] != d[i]]
            e['differs_from_rom_default'] = len(diffs)
            e['first_differences'] = ['0x%04x' % (a + i) for i in diffs[:16]]
        out[name] = e
    return out


def service(state, busy=None, slot=None):
    """A version-2 service word: state byte, VR mode, callback slot set / ours, half-press."""
    e = dict(state_byte=state & 255, vr_mode=VR_MODES.get(state >> 8 & 255, state >> 8 & 255),
             slot_set=bool(state >> 16 & 1), slot_ours=bool(state >> 17 & 1), half_press=bool(state >> 18 & 1))
    if busy is not None:
        e.update(busy=busy, slot='0x%08x' % slot, idle=e['state_byte'] == 1 and busy != 1 and not slot)
    return e


def gate_tick(word):
    """A version-2 gate-log word: gate bits, service idle, VR mode, file named, time in 0.1 s."""
    return dict(t_s=(word >> 16) / 10, gates=bits(word & 255, GATES), idle=bool(word >> 8 & 1),
                vr_mode=VR_MODES.get(word >> 9 & 7, word >> 9 & 7), named=bool(word >> 12 & 1))


def summary(parsed, defaults=None):
    h, ranges = parsed['header'], parsed['ranges']
    hs = dict(h)
    hs['flags_named'] = bits(h['flags'], FLAGS)
    hs['stop_named'] = 'a timeout' if h['version'] >= 2 and h['stop_reason'] == 1 else \
        STOPS.get(h['stop_reason'], h['stop_reason'])
    hs['gate_last_named'] = bits(h['gate_last'], GATES)
    hs['read_ms_mean'] = round(h['read_ms_total'] / h['reads_timed'], 2) if h['reads_timed'] else None
    hs['vr_mode_named'] = VR_MODES.get(h['vr_mode'])
    hs['file_name'] = 'Z7VRMAP%s.DAT' % (h['file_index'] or '')
    out = dict(header=hs, ranges={SETS[s]: [('0x%04x' % a, n) for a, n in r] for s, r in ranges.items()},
               descriptor_first=descriptor(parsed['desc_first']), descriptor_last=descriptor(parsed['desc_last']),
               records=[])
    x = parsed.get('ext')
    if x:
        out['version2'] = dict(
            marker_ms=x['marker_ms'], first_read_ms=x['first_read_ms'], vr_aborts=x['vr_aborts'],
            gate_ticks=x['gate_ticks'], gate_log=[gate_tick(w) for w in x['gate_log']],
            stop_ms=x['stop_ms'], stop=service(x['stop_state'], x['stop_busy'], x['stop_slot']) if x['stop_ms'] else None,
            ring=[dict(ms=e['ms'], **service(e['state'], e['busy'], e['slot'])) for e in x['ring']])
    previous = {}
    for r in parsed['records']:
        mem = chip_bytes(r, ranges)
        e = {k: r[k] for k in RECORD_FIELDS if k != 'magic'}
        e.update(reason_named=REASONS.get(r['reason'], r['reason']), set_named=SETS[r['set']],
                 status_named=status_name(r['status']), ms=r['end_ms'] - r['start_ms'],
                 vr_mode_named=VR_MODES.get(r['vr_mode']), focal_mm=r['focal'] / 10,
                 d2_selection=[r['d2'] & 255, r['d2'] >> 8 & 255], d2_flags=r['d2'] >> 16 & 255,
                 service_state=r['d2'] >> 24, fail_address='0x%04x' % r['fail_address'])
        if r['reads'] and e['ms']:
            e['ms_per_read'] = round(e['ms'] / r['reads'], 2)
        e['blocks'] = block_check(mem, defaults)
        key = r['set']
        if key in previous:
            e['changed_since_previous_same_set'] = [('0x%04x' % s, '0x%04x' % t) for s, t in diff_ranges(previous[key], mem)]
        previous[key] = mem
        out['records'].append(e)
    return out


def main():
    from prepare_flash_review import require_private_output
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('input', type=Path)
    p.add_argument('--output', type=Path, required=True, help='new directory under .private/')
    p.add_argument('--defaults', type=Path, help='directory with vr_paramA_default.bin and vr_paramB_default.bin')
    a = p.parse_args()
    parsed = parse(a.input.read_bytes())
    defaults = None
    if a.defaults:
        defaults = {'A': (a.defaults / 'vr_paramA_default.bin').read_bytes(),
                    'B': (a.defaults / 'vr_paramB_default.bin').read_bytes()}
    out = require_private_output(a.output)
    out.mkdir(parents=True)
    result = summary(parsed, defaults)
    (out / 'summary.json').write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')
    for r in parsed['records']:
        (out / ('rec%03d_%s_%s.bin' % (r['seq'], REASONS.get(r['reason'], 'r%d' % r['reason']),
                                       SETS[r['set']]))).write_bytes(r['data'])
    h = result['header']
    print(json.dumps(dict(version=h['version'], records=len(parsed['records']), sends=h['sends'], errors=h['errors'],
                          timeouts=h['timeouts'], read_ms_mean=h['read_ms_mean'], flags=h['flags_named'])))


if __name__ == '__main__':
    main()
