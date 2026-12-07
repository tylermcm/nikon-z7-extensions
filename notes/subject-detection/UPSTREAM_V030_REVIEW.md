# Upstream v0.30 subject-AF investigation

Reviewed JKWTCN/z7ii-extensions at
`bcfd45e50b46fd7a8c26b1bd935380d45bd217f1` (v0.30.0). Aircraft/vehicle work
arrives in `2f1ee02a7162a5266e6f3cf149a50e1c2828db93`. Compare with our initial
model reference `4219f346ab150dad02ee51d987ccdcd9a607865f`.
This review is source/doc inspection plus a limited host-inference smoke check;
no original-Z7 AF integration or accuracy improvement is claimed.

## What changed

| Component | Previous reference | v0.30 implementation |
| --- | --- | --- |
| Bird search | Direct head detector scans nine 192×128 tiles | Full 384×256 body proposal, then local head detector in a 64×64 crop (original or 2× sampling) |
| Bird acceptance | One direct-model gate | Body gate −768, head gate −425, plus a small-bird fallback gate 320 |
| Vehicles | Not part of our reference pipeline | Full-frame stride-8 vehicle center/extent prediction, gate −619 |
| Aircraft | Not part of our reference pipeline | Full-frame stride-8 aircraft proposal/extent prediction, gate −495 |
| Native integration | Much of it lived in the bird plugin | Shared `subject_af` SDK owns frame snapshots, inference task, candidate-association/display hooks and tracking; detectors register through a common interface |
| Weight layout | Our 15-layer direct-model parser and fixed shift assumptions | Cascade operators with per-layer `weight_shift` and different body/head output layouts |

The legacy direct weights remain in the tree and match the old upstream file;
the active bird plugin defines `BIRD_CASCADE_TRIAL` and uses the new cascade.
Our trained bird/person/animal headers remain useful as a baseline, but they are
not direct replacements for the cascade's body/head weight tables. Keep the old
arithmetic model intact and add a separately validated adapter when evaluating
these models. Do not silently make the old strict parser accept a new layout.

The body stage evaluates the whole scene before refining a head location; this
is worth testing against small-head/background failures of the direct tile
search. It does not guarantee better results: a body-stage miss prevents head
refinement, and the small-target fallback needs its own false-lock audit.

## Evidence and limits in upstream's published results

These numbers are upstream's reports, not locally reproduced benchmarks.

- **Bird cascade:** 83/128 body-point hits on one holdout, 11/24 head hits on
  another, and 10/32 false detections on bird-free frames (31.25%). The first
  metric accepts a point anywhere in the annotated bird body; the second uses
  max(5 px, 35% head span). Neither matches our current head-scoring definition.
  Samples are small. The preceding-version larger CUB/FBD results describe a
  different version and cannot be substituted for this cascade's results.
- **Vehicles:** reported center-hit rates 90.92% and 83.99%, with box recall
  89.72% and 81.63% on two held-out positive sets; false positives 49/3,519
  (1.39%). Most positive boxes exceed 128 px on their long side at 384×256.
  This is evidence for relatively large subjects, not established distant-car
  performance or successful focus on a particular part of a car.
- **Aircraft:** held-out box recall 40.95%, center hits 45.80%, false positives
  4.74%. None of the 117 examples smaller than 8 px on the longest side had a
  qualifying box. Evaluate distant aircraft explicitly before promising them.
- Published on-camera examples photograph the Z7 II detecting images/footage
  on screens. Some bird examples are from an earlier version. These demonstrate
  aspects of live integration, not outdoor tracking/focus success on the Z7.

Model headers name training/export scripts under `tools/bird_cascade`,
`tools/vehicle_detector` and `tools/aircraft_af`. Those directories are not in
this fetched source tree. The AF result tables do not supply enough dataset/
checkpoint provenance to reproduce the training, audit overlap or settle every
image-use question. Request/locate that evidence before retraining or importing
new training collections. Code license headers are not a dataset license.

## Shared SDK: useful design, substantial port work

`extensions/sdk/core/subject_af.c` centralizes:

- Native candidate-association hooks 0x200/0x203, display subscription, an owned
  384×256 snapshot, a single inference task, and matched-result following.
- Provider/area generation numbers so mode changes invalidate old frames/results.
- Capture interval 65 ms, fresh-source check 125 ms and maximum-source age 650 ms.
- AF-S/AF-C admission, auto/wide ROI handling, and normalized Q16 hit geometry.
- Detector settings for preview association and focus-patch size; these matter
  because object detection and selecting the native AF patch are separate jobs.

The bird plugin still has its own auxiliary parallel-inference task. Aircraft
and vehicle inference explicitly decline that parallel helper and run scalar
fallback operators in the detector unit. Do not assume the same scheduling cost
or copy a Z7 II core-affinity choice to the original Z7.

**Instruction-set check:** `subject_af.h` explicitly emits UDIV under ARM via
`.arch_extension idiv`. Our module compiler targets Cortex-A9 and existing pixel
code uses a software divider for that target. Verify/replace the division path
when porting; do not infer instruction compatibility from successful host builds.

Every native address, producer format/lifetime, cache operation, clock unit,
association slot, display hook and mode/property binding needs original-Z7
verification. Previously mapped tracker 0x202/0x205 routines are not proof of
the new subject SDK's 0x200/0x203 association bindings. Keep those paths distinct.
No production Z7 II hooks or model headers were copied into Z7 camera modules.

## Local host smoke check

Compiled the actual bird, vehicle and aircraft detector translation units from
this pin with GCC. Supplied host stubs only for SDK epoch/admission/task setup;
the bird assist task remained disabled, using scalar inference. Executed three
384×256 inputs: constant gray, seeded noise and the already-exposed eagle
protocol example. Also called each detector with a stale epoch.

All programs completed; all three inputs produced no accepted detection for
all three detectors, including no bird hit on the eagle example. Stale calls
also returned no detection. With no accepted positive control, this does not
prove successful stale-positive cancellation, accuracy, bit-exact conformance
or target performance. It establishes host compilation/execution only. The
single captive-eagle example is not a benchmark and cannot rank the models.

## Recommended next steps

1. Keep the direct released models as the frozen baseline; add an independent
   host adapter for the new cascade and object models. Check exact integer
   outputs against upstream C before building a PyTorch training twin.
2. Run old/new bird models on identical reviewed natural images and eventual Z7
   frames, fitting gates on selection data at matched false-lock rates. Include
   body-proposal misses and small-target false locks as explicit categories.
3. Retain separate definitions for bird heads and whole vehicles/aircraft.
   Extend the manifest/matcher for rectangular whole-object boxes rather than
   pretending the current square head target is universal.
4. Port a verified, bounded frame capture and SDK lifetime skeleton first. Test
   overlay-only output before native AF handoff; measure per-detector latency,
   memory and mode-switch cleanup on the original Z7.
5. Add vehicles/aircraft only after their data lineage, distant-subject behavior,
   AF patch policy and original-Z7 performance are assessed. UI/menu additions
   come after those contracts, not as evidence that detection is functional.

## Sources

- [Pinned upstream tree](https://github.com/JKWTCN/z7ii-extensions/tree/bcfd45e50b46fd7a8c26b1bd935380d45bd217f1)
- [Bird documentation](https://github.com/JKWTCN/z7ii-extensions/blob/bcfd45e50b46fd7a8c26b1bd935380d45bd217f1/docs/bird-af.md)
- [Vehicle documentation](https://github.com/JKWTCN/z7ii-extensions/blob/bcfd45e50b46fd7a8c26b1bd935380d45bd217f1/docs/vehicle-af.md)
- [Aircraft documentation](https://github.com/JKWTCN/z7ii-extensions/blob/bcfd45e50b46fd7a8c26b1bd935380d45bd217f1/docs/aircraft-af.md)
- Shared SDK: `extensions/sdk/core/subject_af.{c,h}`; inference and decoding:
  `extensions/plugins/{bird_af,vehicle_af,aircraft_af}` at the same pin.
