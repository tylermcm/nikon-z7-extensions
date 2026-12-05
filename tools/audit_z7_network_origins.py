"""MIT. Original-Z7 lifecycle-origin fixtures; addresses only, private ROM.

Runs native main lifecycle-message routing and network policy publication with
explicit scheduler, other-service and event boundaries. Physical controller
inputs, radio hardware and cache visibility are not modeled.
"""
import argparse
import hashlib
import json
from pathlib import Path

from audit_z7_network_lifetime import Main, REGS, ROOT
from prepare_flash_review import require_private_output


class Origins(Main):
    def __init__(self, raw):
        self.boundaries = []
        super().__init__(raw)

    def hook(self, u, address, size, context):
        args = [u.reg_read(r) for r in REGS]
        if address in (0x10170bf6, 0x10170c14):
            self.waits += 1
            self.events.append(dict(kind='wait', event=args[0], mask=args[1]))
            if args[2]:
                self.w(args[2], args[1])
            self.ret(0)
            return
        if address in (0x50002000, 0x1015b88e, 0x1015bb30, 0x1015bbf2, 0x1017081e):
            self.boundaries.append(dict(address=hex(address), args=args))
            self.ret(0)
            return
        if address in (0x1029ed56, 0x10170bee, 0x10170be8):
            self.boundaries.append(dict(address=hex(address), args=args))
            self.ret(0)
            return
        super().hook(u, address, size, context)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = require_private_output(args.output)
    output.mkdir(parents=True)
    raw = (ROOT / '.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    checks, trace = [], []

    def check(name, passed):
        if not passed:
            raise AssertionError(name)
        checks.append(name)

    check('exact-original-stock-image', hashlib.sha256(raw).hexdigest() ==
          'e6df1764323fb1c287159dd3ce1c84ac93c72b96ba6eb09c070295c093fecbff')

    for state in range(6):
        f = Origins(raw)
        owner, payload = 0xa2908000, 0xa2909000
        f.w(owner + 0x120, 0x50002001)  # Supplied registered upstream client.
        f.u.mem_write(payload, bytes([state]) + bytes(7))
        f.u.mem_write(0xa18e1f59, b'\xff')
        f.call(0x1005cec4, owner, 0x05020101, payload)
        expected = state if 1 <= state <= 4 else 0
        check('lifecycle-state-reaches-network-owner-' + str(state),
              bytes(f.u.mem_read(0xa18e1f59, 1)) == bytes([expected]))
        published = [b for b in f.boundaries if b['address'] == '0x1029ed56']
        check('lifecycle-state-publishes-policy-bit-' + str(state),
              len(published) == 1 and published[0]['args'][0] == 2)
        check('lifecycle-state-waits-for-owner-policy-' + str(state),
              f.waits == 1 and f.events[-1]['mask'] == 0x80)
        trace.append(dict(lifecycle_state=state, network_state=expected,
                          boundaries=f.boundaries, events=f.events))

    for command, registered in ((0x05020102, True), (0x05020101, False)):
        f = Origins(raw)
        owner, payload = 0xa2908000, 0xa2909000
        f.w(owner + 0x120, 0x50002001 if registered else 0)
        f.w(payload, 3)
        f.u.mem_write(0xa18e1f59, b'\xff')
        f.call(0x1005cec4, owner, command, payload)
        check('wrong-message-or-unregistered-client-does-not-publish-' + str(command),
              not any(b['address'] == '0x1029ed56' for b in f.boundaries)
              and bytes(f.u.mem_read(0xa18e1f59, 1)) == b'\xff')

    # Execute the actual owner-mask reducer, with other services supplied.
    for mask, expected in ((0x80, 1), (0x100, 2), (0x180, 4)):
        f = Origins(raw)
        owner = 0xa18e1da8
        f.u.mem_write(owner, bytes(0x500))
        f.u.mem_write(owner + 0x20, b'\x06')
        f.u.mem_write(owner + 0x40, b'\x03')
        f.call(0x1029e0c0, owner, mask)
        check('owner-mask-sets-request-state-' + hex(mask),
              bytes(f.u.mem_read(owner + 0x41, 1)) == bytes([expected]))
        stop_requested = any(b['address'] == '0x10170be8'
                             and b['args'][1] == 0x200 for b in f.boundaries)
        check('phone-stop-depends-on-owner-request-state-' + hex(mask),
              f.waits == 0 and stop_requested == (mask != 0x80))
        trace.append(dict(owner_mask=hex(mask), request_state=expected,
                          boundaries=f.boundaries))

    f = Origins(raw)
    f.w(0xa1808bb0, 0)
    f.w(0xa1808bb4, 0)
    f.call(0x102e917e, 1, 0xa2909000)
    check('aux-terminal-notification-sets-main-latch', f.r(0xa1808bb4) == 1)
    f.call(0x102e917e, 1, 0xa2909000)
    check('main-terminal-latch-is-not-a-restart-counter', f.r(0xa1808bb4) == 1)
    f.call(0x102e920a)
    request = [e for e in f.events if e['kind'] == 'RPC']
    check('main-stop-request-clears-terminal-latch-before-RPC', f.r(0xa1808bb4) == 0
          and len(request) == 1 and request[0]['group'] == 0
          and request[0]['op'] == 0 and request[0]['wait_reply'] == 1)
    check('main-stop-requests-dispatch-loop-exit',
          f.boundaries[-1]['address'] == '0x10170be8'
          and f.boundaries[-1]['args'][1] == 0x100)
    trace.append(dict(core_lifecycle=f.events, boundaries=f.boundaries,
                      latch=f.r(0xa1808bb4)))

    result = dict(passed=True, count=len(checks), checks=checks,
                  stock_sha256=hashlib.sha256(raw).hexdigest(),
                  physical_event_meanings_proved=False,
                  supplied_boundaries=['upstream registered client', 'other service policy',
                                       'owner event publication', 'RTOS waits/signals'],
                  scope=__doc__)
    (output / 'trace.json').write_text(json.dumps(trace, indent=2) + '\n')
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(dict(passed=True, count=len(checks))))


if __name__ == '__main__':
    main()
