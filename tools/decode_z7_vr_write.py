r"""Decode the original-Z7 VR write test result A:\Z7VRWR.DAT (MIT).

The module (z7-native-modules/plugins/vr_write_test.h) writes this 1024-byte
file once per card: created before its first chip write, saved again when it
stops. Its chip reads are records in the survey file (decode_z7_vr_survey.py,
reason 5). Fields: state and stop reason, flags, times (ms since the camera's
clock start), write and undo counts, the chip bytes 0x0058..0x0067 before,
after the no-op write, after the test write and after the undo, the BodyVr
descriptor entries used (+0xA8 write, +0xE4 read), and an event log of 24.
"""
import argparse
import json
import struct
from pathlib import Path

MAGIC, VERSION, BYTES, LOG = 0x5756375a, 1, 0x400, 24
FIELDS = ('magic', 'version', 'state', 'stop', 'flags', 'boot_ms', 'start_ms', 'test_ms', 'undo_ms', 'done_ms',
          'writes', 'write_errors', 'undo_tries', 'hold_checks', 'hold_bad', 'a_crc')
STATES = {0: 'waiting', 1: 'holding 50', 2: 'undo owed', 3: 'final dump', 4: 'done'}
STOPS = {0: None, 1: 'completed', 2: 'ran before on this card (Z7VRWR.DAT existed)', 3: 'block A is not Nikon\'s table',
         4: 'descriptor is not F1 sub 0', 5: '0x0058..0x0067 not Nikon\'s bytes', 6: 'result file not created',
         7: 'survey data area too full', 8: 'survey stopped', 9: 'no-op write failed', 10: 'no-op check failed',
         11: 'test write failed', 12: 'test check failed', 13: 'value changed during hold', 14: 'undo still owed',
         15: 'no boot dump', 16: 'a gate closed mid-sequence'}
FLAGS = {1: 'started', 2: 'no-op checked', 4: 'test value sent', 8: 'test value checked', 16: 'undo checked',
         32: 'final dump'}
EVENTS = {1: 'precheck read', 2: 'result file created', 3: 'write', 4: 'blocks A+B check', 5: 'hold mismatch',
          6: 'undo write', 7: 'final dump', 8: 'stop'}
FORMAT = '<16I64s12s12s4I'
assert struct.calcsize(FORMAT) == 0xa8


def parse(data):
    if len(data) != BYTES:
        raise ValueError('not a 1024-byte write test result')
    w = struct.unpack_from(FORMAT, data, 0)
    r = dict(zip(FIELDS, w[:16]))
    if r['magic'] != MAGIC or r['version'] != VERSION:
        raise ValueError('not a VR write test result')
    snaps = w[16]
    r.update(before=snaps[0:16], after_noop=snaps[16:32], after_test=snaps[32:48], after_undo=snaps[48:64],
             desc_write=w[17], desc_read=w[18])
    r['log_count'], r['last_status'], r['saves'], r['save_errors'] = w[19:23]
    r['log'] = [dict(zip(('ms', 'event', 'status', 'value'), struct.unpack_from('<4I', data, 0xa8 + 16 * i)))
                for i in range(min(r['log_count'], LOG))]
    return r


def summary(r):
    def word(b, a):
        i = a - 0x58
        return b[i] | b[i + 1] << 8 if any(b) else None
    out = {k: r[k] for k in FIELDS}
    out.update(state_named=STATES.get(r['state'], r['state']), stop_named=STOPS.get(r['stop'], r['stop']),
               flags_named=[n for b, n in FLAGS.items() if r['flags'] & b], a_crc='0x%08x' % r['a_crc'],
               log_count=r['log_count'], last_status=r['last_status'], saves=r['saves'], save_errors=r['save_errors'],
               desc_write=r['desc_write'].hex(' '), desc_read=r['desc_read'].hex(' '),
               write_entry_ok=r['desc_write'][1:4] == b'\xf1\xf1\x00', read_entry_ok=r['desc_read'][2:4] == b'\xf2\x00')
    for k in ('before', 'after_noop', 'after_test', 'after_undo'):
        out[k] = r[k].hex(' ')
        out[k + '_0x005e'] = word(r[k], 0x5e)
    out['hold_ms'] = r['undo_ms'] - r['test_ms'] if r['undo_ms'] and r['test_ms'] else None
    out['log'] = [dict(e, event_named=EVENTS.get(e['event'], e['event'])) for e in r['log']]
    out['log_dropped'] = max(0, r['log_count'] - LOG)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('input', type=Path)
    a = p.parse_args()
    print(json.dumps(summary(parse(a.input.read_bytes())), indent=1))


if __name__ == '__main__':
    main()
