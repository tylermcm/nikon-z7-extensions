# Network buffer lifetime

December 4, 2026. Original Z7 C 3.80. Offline research only.

`tools/audit_z7_network_lifetime.py` passes 81 scoped checks.
Its result deliberately says `safety_proved: false`.
RTOS waits, queues, TCP transport and hardware boundaries are supplied.
No network module or step-5 probe was built.

## What the code proves

The phone stop handler requests listener stop before radio stop.
AP and STA use different group-2 RPC operations. The RPC reply precedes
the separate driver-stop event. It does not prove that a socket is idle.

The driver-stop event reaches Nikon's context teardown. A generic group-6
socket without a Nikon worker context survives that teardown in the fixture.
Managed teardown waits for its busy word without a local deadline.
Removing the driver callback discards a later stop event.

Initial RPC replies match a sequence number. Later socket results match
operation and descriptor. A delayed matching result is accepted after
descriptor reuse, including a modeled reset of descriptor state.
Buffer pointers remain live after queueing. Their data is not copied.

## Mappings and caches

Both boot tables map the same physical shared-RAM sections.
The low main cached alias is not an auxiliary pointer.
The auxiliary image writes TTBR only in reset. Main's scheduler can install
a different per-task TTBR. Boot tables alone cannot certify runtime sharing.

Send cleans before publication. Receive prepares its buffer before publication
and has no final invalidate in its wrapper. Cache helpers also touch padding
beyond the requested range. A synthetic refill model illustrates a limit of
that ordering; it is not an observed camera cache fault.

An uncached shared alias avoids that model's local cache issue under matching
mappings. Its physical visibility and publication ordering still need evidence.
Buffers and their padding must stay owned until terminal completion or proved
quiescence. A restart must invalidate the caller's ownership epoch.

## What remains open

Complete physical Wi-Fi-off, sleep and power-off cancellation chains remain
uncertified. Software stop requests and driver completion are mapped, but the
physical sleep/off event origins and wake/reset sequence are not proved here.
Further static work may identify more of those links.

A camera run is needed for physical event correlation, retained versus restarted
auxiliary state, actual cancellation latency and cache/bus visibility.
The current main-only polled logger cannot establish all of those facts.
No new camera observation plan is authorized by this research.

Run 1's two phone sessions and zero logging errors do not prove cancellation.
Connect to PC remains for the separately planned run 2.
Manual FTP and a step-5 status exchange remain unbuilt and uncleared.

## Lifecycle origin follow-up

`tools/audit_z7_network_origins.py` passes 31 additional scoped checks.
Main lifecycle notification `0x05020101` reaches the network owner's policy
byte through `0x1005CEC4`. The stop decision depends on the owner state.
The auxiliary terminal-notification field is a latch, not a restart counter.
Its value cannot establish uninterrupted auxiliary retention.

The private observation plan extends the existing main-only logger in design
only. It includes Connect to PC, standby and a stock transfer interrupted by
the power switch. It separates observed service-state timing from socket-drain
latency. Physical action origins, complete cancellation, runtime mappings and
general cache/bus visibility remain uncertified. A main-only polled log cannot
settle all of those questions, even when a stock file transfer succeeds.
