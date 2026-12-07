# Original Z7 subject detection: integration research

December 7, 2026. Source review only; no new original-Z7 firmware addresses,
frame captures, camera tests or performance measurements are claimed.

Reviewed upstream `4219f346ab150dad02ee51d987ccdcd9a607865f`, especially
`plugins/bird_af/bird_af.c` and `bird_direct_live.h`, alongside this repository's
[tracking research](SUBJECT_TRACKING_RESEARCH.md). The tracking note references
an earlier upstream revision and its original-Z7 counterparts are evidence for
that tracker, not proof that the new bird detector's entire pipeline is mapped.

## Contracts to establish

| Boundary | Upstream behavior | Original-Z7 work still required |
| --- | --- | --- |
| Frame producer | Verifies job dimensions/stride, ring membership/alignment and ROI before capture | Locate and verify the C 3.80 producer, format, ring lifetime and cache coherency; capture real frames before inference |
| Snapshot ownership | Atomic idle/filling/ready/busy state; copies a 384×256 byte frame into owned aligned storage | Establish safe copy timing and memory ownership; do not infer a stable frame from a pointer alone |
| Worker lifetime | Generation changes invalidate work; fresh input is limited to 125 ms; capture throttles at 65 ms | Verify Z7 task scheduling, clock units, mode transitions and cancellation |
| Search/tracking | Nine tile origins; re-centering aligned to eight pixels; two misses release the target | Test temporal sequences, occlusion and reacquisition; static replay is not this full state machine |
| AF/display output | Converts picks to native coordinates; clamps head side to 8–44 before native output; uses separate display state | Find AF/display contracts independently, preserve Nikon fallback and prove cancellation on mode changes |
| Performance | Parallel-inference helper and processor affinity are part of upstream integration | Measure on the original Z7; host CPU timings do not predict its single-EXPEED execution |

At upstream's 65 ms capture interval, nine search positions span about 585 ms
before accounting for scheduling and dropped inputs. Static replay evaluates
nine tiles of one unchanged scene, so its frame-level lock rate cannot be read
as a moving subject's per-frame acquisition probability or latency.

The 8–44 output-side clamp is also distinct from the model's 4–103 size table.
A training-label audit should preserve that distinction: fitting the visible
head and choosing the native AF/display region are related but separate tasks.

## Proposed sequence once firmware/hardware access is available

1. Verify producer/disassembly evidence against the exact original-Z7 C 3.80
   input hash and record expected bytes, bounds and calling conventions.
2. Build a read-only, bounded face-frame capture probe before AF modifications.
   Record dimensions, stride, frame counter, timestamp, mode, orientation and
   relevant exposure information when reliably available. A raw gray frame is
   98,304 bytes; explicitly cap capture count and queue depth. No file I/O in
   producer/paint callbacks; preserve stock processing and drop captures when
   the owned queue is full.
3. Inspect captures from positive and empty scenes. Establish polarity,
   coordinate orientation, noise/contrast and whether the buffer has real
   image content. Replay existing released models offline on these captures.
4. Time single-tile inference and snapshot overhead with a monotonic clock;
   report distributions and mode-transition behavior, not just one average.
5. Introduce an overlay-only experiment before allowing AF target changes.
   Keep native fallback and stale-result invalidation explicit. Only then
   consider AF handoff after its contracts and recovery behavior are verified.

This document is a porting plan, not an executable capture probe or a camera
installation recommendation. None of the upstream Z7 II addresses should be
copied into original-Z7 code as a substitute for verification.
