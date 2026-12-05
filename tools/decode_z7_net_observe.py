"""MIT. Version-2 original-Z7 network observation format; addresses only."""
import struct
import zlib
from decode_z7_net_log import ADDRESSES as V1_ADDRESSES, NAMES as V1_NAMES, STATES

ADDRESSES = V1_ADDRESSES + (0xa18e1f59, 0xa18e1f58, 0xa18e1dc8, 0xa18e1de8, 0xa18e1de9, 0xa1808bb4)
WIDTHS = (1, 1, 1, 1, 1, 4, 1, 1, 1, 1, 1, 4)
NAMES = V1_NAMES + ('owner_lifecycle', 'owner_activity', 'owner_phase', 'owner_service', 'owner_request', 'core_terminal_latch')
HEADER_BYTES, RECORD_BYTES, FILE_BYTES, TAG = 192, 76, 19648, 0x4e4f0001
HEADER_NAMES = ('magic', 'version', 'header_bytes', 'record_bytes', 'fields', 'first_capacity',
                'tail_capacity', 'session', 'events', 'changes', 'polls', 'first_stored',
                'tail_stored', 'first_ms', 'last_change_ms', 'last_begin_ms', 'last_end_ms',
                'max_gap_ms', 'prior_saves', 'prior_errors', 'reason', 'candidate_tag',
                'records_crc', 'header_crc')


def decode(data):
    if len(data) != FILE_BYTES:
        raise ValueError('Expected 19648 bytes for version 2')
    words = struct.unpack_from('<48I', data)
    h = dict(zip(HEADER_NAMES, words[:24]))
    header = bytearray(data[:HEADER_BYTES])
    header[92:96] = bytes(4)
    if zlib.crc32(header) != h['header_crc'] or zlib.crc32(data[HEADER_BYTES:]) != h['records_crc']:
        raise ValueError('Network observation CRC mismatch')
    if (words[:7] != (0x544e375a, 2, 192, 76, 12, 32, 224) or
            words[24:36] != ADDRESSES or words[36:] != WIDTHS or
            not 1 <= h['session'] <= 4 or h['candidate_tag'] != TAG or
            h['reason'] & ~15 or h['changes'] > h['events'] or (h['events'] and not h['changes']) or h['events'] > h['polls'] or
            h['first_stored'] != min(h['changes'], 32) or h['tail_stored'] != min(h['events'], 224) or
            (h['reason'] & 1 and h['events'])):
        raise ValueError('Invalid network observation header')
    retained = {}

    def record(index):
        w = struct.unpack_from('<19I', data, HEADER_BYTES + RECORD_BYTES * index)
        if (w[1] != h['session'] or w[0] >= h['events'] or w[5] & ~15 or
                not w[5] or w[6] != 0xfff or any(v >= 256 for v, n in zip(w[7:], WIDTHS) if n == 1)):
            raise ValueError('Invalid network observation record')
        if bool(w[5] & 1) != (w[0] == 0) or (w[5] & 1 and not w[5] & 2):
            raise ValueError('Invalid initial record')
        if bool(w[5] & 8) != (w[4] > 250) or (w[5] & 2 and w[5] & 4):
            raise ValueError('Invalid record flags')
        if w[0] in retained and retained[w[0]] != w:
            raise ValueError('Conflicting pinned and tail records')
        retained[w[0]] = w
        return w

    first = [record(i) for i in range(h['first_stored'])]
    if any(not w[5] & 2 for w in first) or any(a[0] >= b[0] for a, b in zip(first, first[1:])):
        raise ValueError('Invalid pinned changes')
    for seq in range(h['events'] - h['tail_stored'], h['events']):
        if record(32 + seq % 224)[0] != seq:
            raise ValueError('Invalid recent tail sequence')
    entries = []
    for seq, w in sorted(retained.items()):
        values = dict(zip(NAMES, w[7:]))
        meanings = {NAMES[j]: STATES[j].get(w[7+j], 'unknown ' + str(w[7+j])) for j in range(5)}
        meanings['pc_ipv4'] = '.'.join(str(w[12] >> (8*j) & 255) for j in range(4))
        for name in NAMES[6:]:
            meanings[name] = 'raw native state ' + str(values[name])
        entries.append(dict(seq=seq, session=w[1], begin_ms=w[2], end_ms=w[3],
                            read_span_ms=(w[3]-w[2]) & 0xffffffff, gap_ms=w[4], flags=w[5],
                            valid_mask=w[6], adjacent_to_previous=bool(entries and seq == entries[-1]['seq']+1),
                            raw=values, decoded=meanings))
    return dict(h, format='network-observation-v2', slot_filename=f"Z7N200{h['session']}.DAT",
                candidate_identity='trial tag bound to the frozen review; not an embedded module SHA-256',
                metadata=[dict(name=n, address=f'0x{a:08x}', width=b,
                               interpretation='last published IPv4; may be stale' if n == 'pc_ipv4' else
                               'terminal-notification latch; not an auxiliary epoch' if n == 'core_terminal_latch' else
                               'raw native state; separate non-atomic observation') for n, a, b in zip(NAMES, ADDRESSES, WIDTHS)],
                stored_unique=len(entries), dropped=h['events']-len(entries), entries=entries,
                limits=['Clock domains are per module session; do not subtract across slots.',
                        'Heartbeat alone does not trigger a save; shutdown tail may be absent.',
                        'Service-state timing is not socket cancel-and-drain latency.',
                        'Latch values do not prove auxiliary retention or reset.'])
