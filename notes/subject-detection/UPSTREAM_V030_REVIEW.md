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

## Follow-up: reproducible runner and instruction-set experiment

Rechecked upstream HEAD on December 7, 2026: it is still the pin above. Current
original-Z7 baseline is main `30183c484f4cab63d423a11cd576ed7ed1e6720a`.
No pixel-shift integration changes are part of this follow-up.

### Run the actual upstream inference code

`tools/z7det/upstream.py` now archives the selected source paths from a full
Git commit SHA, compiles the original detector translation units with a local
host harness, and evaluates byte-exact 384×256 grayscale inputs. It records the
revision, source/harness hashes, input-pixel hash, compiler version, ROI and
one ordered prediction per frame. Upstream license texts accompany the output.
It runs no native prepare, task-start, AF-association or display hooks. Bird
parallel assistance remains disabled; this is scalar CPU inference.

This runner uses **shipped gates only**. It does not yet implement gate sweeps,
raw-logit export, an exact NumPy cascade twin, accuracy scoring for rectangular
objects, or the shared SDK's temporal tracking. Those are required before a fair
old/new comparison at matched false-lock rates. Object boxes use Q16 center-x,
center-y, width, height; they are not top-left/bottom-right coordinates.

A run on two constant-gray workflow fixtures completed for all three detectors,
with no accepted candidates. Those fixtures contain no actual annotated bird,
car or aircraft and establish no accuracy result. Separate protocol tests use
synthetic detector sources in a temporary Git repository: they produce a known
accepted result, check that its geometry survives a stale-epoch call, and ensure
that the stale call is rejected. That validates the harness protocol, not the
real models' positive detection behavior or full runtime cancellation.

### UDIV compatibility: now reproduced in CPU emulation

`tools/z7det/upstream_isa.py` compiles a tiny function calling the actual pinned
`z72_subject_af_div` helper with Zig 0.15.2, targeting `thumb-freestanding-eabi`,
`cortex_a9`. Capstone disassembly shows:

```text
push {r7, lr}
mov r7, sp
udiv r0, r0, r1
pop {r7, pc}
```

With a mapped stack, mapped code and a controlled 9/3 input, Unicorn's
Cortex-A9 CPU model rejects the UDIV instruction (`UC_ERR_INSN_INVALID`), while
its Cortex-A15 model returns 3. This independently supports the instruction-set
port concern; it does not identify the physical camera CPU by measurement or
validate any original-Z7 native binding. Replace the division helper with a
verified target-supported implementation and retain arithmetic boundary tests
before porting the SDK. A successful compiler invocation alone is insufficient:
the inline `.arch_extension idiv` permits emitting this instruction despite the
chosen Cortex-A9 compilation target.

### Model storage and scratch-space inventory

Counts from the pinned headers (numeric int16 weight and int32 bias arrays;
exclude layer tables, alignment and executable code):

| Model | int16 values | int32 values | Array bytes |
| --- | ---: | ---: | ---: |
| Legacy direct bird | 5,604 | 308 | 12,440 |
| Bird cascade, body + head | 13,472 | 697 | 29,732 |
| Vehicle | 7,348 | 360 | 16,136 |
| Aircraft | 7,348 | 360 | 16,136 |

The cascade header's five explicit scratch/output arrays total **95,232 bytes**.
The shared SDK snapshot is another **98,304 bytes**, before display state,
tracking, stack and task storage. These are source-level array totals, not a
linked original-Z7 module memory measurement. Scratch arrays are static to each
detector translation unit; a shared inference task does not automatically make
all providers share one allocation. Inventory actual resident memory if multiple
providers are enabled.

### Consequences for the collection/training plan

Keep head-center/size labels and whole-object labels distinct. A cascade-body
training experiment needs whole-bird boxes as well as head targets; the current
head-only guide cannot supply those by reinterpretation. Cars/aircraft need
rectangular object annotations and separate matching rules. First establish
positive/negative reference outputs and compare at frozen, selection-calibrated
operating points. The upstream small bird-free sample (10/32 false detections)
is a reason to test false locks carefully, not evidence that our direct model
is superior under a different dataset and scoring protocol.

### Three-arm spike including our trained bird model

The host spike now runs our released `bird_dropin.h` (SHA-256
`69377aa69ccf02d8fa31b84fc405331edd2b4a3b1ed3660d18d6a6052013059e`)
alongside upstream's pinned cascade. A third exploratory arm uses the same
upstream body proposal with our unchanged direct model, in a native-scale
192×128 tile centered on that proposal's crop. This is a crop adapter, not a
weight swap into the incompatible upstream 64×64 architecture. The direct arm
uses nine positions, so this comparison is not compute-equivalent or a temporal
camera replay. Diagnostic stage probes also perform extra inference passes.

Initial run used the existing **provisional** natural-frame workflow pilot:
one captive golden-eagle image and three grass/gravel/brick texture negatives.
These are exposed fixtures, not independent validation or representative bird-free
camera scenes. Frame pixel SHA-256:
`4543c2a071c919174e787ef4db955df8c6e6a6fa45aff79af1c7c65b847d4564`.
Local artifacts: `.private/bird-spike-pilot-03/{report.json,predictions.jsonl}`.

| Arm, released gates | Correct locks / positive frames | Wrong locks / positive frames | False locks / negative frames |
| --- | ---: | ---: | ---: |
| Our direct model | 0/1 | 0/1 | 0/3 |
| Upstream cascade | 0/1 | 0/1 | 0/3 |
| Upstream proposal + our model | 0/1 | 0/1 | 0/3 |

All four upstream body proposals failed the shipped −768 gate. The eagle scored
−770. A diagnostic run of its upstream head stage produced −140 (above its
−425 gate); our strongest direct candidate and hybrid candidate scored −299
(below our −250 gate). Both the upstream diagnostic head center (184,72) and our
hybrid head center (187,70) lie within the provisional head tolerance, centered
at approximately (189.46,70.18), side 28.18. These diagnostic candidates are **not
accepted detections**. They identify the body gate and our head threshold as
failure points for this fixture; changing gates to rescue this exposed image
would not establish an improvement. No gates were tuned on it.

The direct and hybrid use the same image-edge bounds for candidate validity.
Synthetic tests cover scan-order selection, head/fallback precedence, inclusive
thresholds, body rejection, tied-score calibration budgets, and ignore-aware
scoring. The actual pinned C callback's acceptance agrees with the diagnostic
cascade decision for every pilot frame. All 29 AF tests pass. This establishes
runner behavior, not a real-model positive control or accuracy advantage.

Next evidence needed: separately audited, photo-disjoint selection and test sets
with multiple bird species, whole-bird boxes plus head labels, head sizes,
occlusion, flight/perch poses, difficult natural negatives, and training-overlap
checks. Freeze selection operating points before looking at test results; report
body proposal recall, head recall conditional on a qualifying proposal, end-to-end
correct/wrong/false locks and confidence intervals. The hybrid cannot recover a
bird rejected by its body stage. A future two-stage model trained with our data
requires body-training labels and compatible head training; this spike preserves
existing trained weights and does not claim to have trained that architecture.

The later [186-frame exploratory spike](BIRD_CASCADE_SPIKE.md) adds real-model
accepted positive controls, 46 provisionally labeled positive frames and 45
visually reviewed natural negatives. It supersedes the four-frame pilot's lack
of accepted positives. Our direct model remains the recommended baseline; the
hybrid loses correct locks, while upstream's shipped cascade yields more wrong
and false locks on this exposed, provisional collection.
