# Bird data collection and qualification plan

## Objective and present state

Build evidence that bird-head detection improves original-Z7 autofocus use,
without claiming PC replay proves camera AF. Separate annotation quality,
recognition, temporal behavior, integration correctness and actual focus.

Current deliverables are a proposed annotation guide, a review-only starter set,
a source ledger, offline labeling tools and tests. The starter set contains one
captive golden-eagle photograph and three texture negatives. It is a workflow
calibration aid, not a diverse bird benchmark. No image has independent double
review or a completed training-overlap audit; gold-eligible count is zero.

The candidate catalogue has 143 photos recorded as CC0 across 54 families,
from a pinned third-party iNaturalist index. Their image bytes have not been
retrieved or independently checked on iNaturalist. Metadata does not equal
permission verification, image quality, head annotation or held-out status.
Network requests to iNaturalist/photo storage were denied. The configuration
draft now includes only the three required host additions; saving that draft
has not itself applied access or published the environment.

## Distinct sets and budgets

| Set | Starting budget | Role | Can influence training? |
| --- | --- | --- | --- |
| Protocol calibration | 30–50 source photos, deliberately varied | Refine head definition and reviewer agreement | Yes, but never promote exposed examples to blind test |
| Training-data audit | 300 source photos stratified across existing sources + 200 negative-source photos | Estimate label defects, conversion errors and negative contamination | Yes; record corrections and retain originals |
| Initial natural-image pilot | 150 positive + 150 negative source photos | Exercise metrics and reveal gaps | Development only; results may guide collection |
| Qualification holdout | Initially 600 positive + 1,000 negative independent source groups | Frozen-gate evaluation after model selection | No; opening results consumes the holdout |
| Camera-domain holdout | Separate original-Z7 sessions and scenes; target counts after pilot | Domain gap, temporal behavior and timing | Keep blind sessions separate from adaptation data |

These are proposed budgets, not completed counts or a statistical power result.
Count source groups, photographers, scenes and bursts, not crop count. Estimate
power and adjust after seeing development-set variability. Avoid promising a
small pilot will distinguish a few percentage points of improvement.

For perspective, if there are zero false locks in 1,000 independent negatives,
the one-sided exact 95% upper bound is `1 - 0.05^(1/1000)`, about 0.30%. For
300 negatives it is about 0.99%. These bounds assume independent representative
trials. Video frames and repeated crops do not meet that assumption simply
because they have different filenames. Rare operational false locks require
long, scene-diverse negative sequences, not just more still-image crops.

## Coverage matrix

Tag coverage before choosing quotas, and allow tags to overlap. Do not fill a
box with repeated photographs of the same cooperative bird.

- Head scale at 384×256: 4–12, 12–24, 24–48, 48+ px. Keep below-range heads in
  a documented ignore/challenge category, not an easy-negative bucket.
- Pose: frontal, both profiles, oblique, rear, looking down/up. Record head
  pose independently of body orientation and whether eyes are visible.
- Morphology: raptors, owls, waterfowl, waders/long bills, songbirds, parrots,
  pigeons/doves, woodpeckers and hummingbirds. Audit which groups are absent.
- Appearance: juveniles, seasonal plumage and dark/light birds; species labels
  alone do not capture these variations. Unknown tags remain unknown.
- Scene: plain sky, water/reflections, foliage/twigs, grass, rocks, man-made
  structures; low contrast, backlight and mixed illumination.
- Difficulty: motion blur, defocus, partial occlusion, clipped heads, multiple
  birds, birds with people/animals, perched versus flying.
- Negative challenges: branches, seed heads, knots, leaves, rocks, distant
  lights, repeated patterns, mammals and people. Inspect every negative for
  small real birds. Separate printed birds, statues and reflections explicitly.

Aim for at least 20 independently sourced positives in each major development
stratum before interpreting its rate. This is a reporting floor, not a claim
of adequate precision. Do not demand a full Cartesian product of tags; report
sparse intersections rather than hiding them in a pooled metric.

The iNaturalist candidate index favors one well-framed bird, excludes visible
people during its framing filter, and has one photo per species. It is useful
for diversity, but cannot supply realistic multi-bird/person scenes, sufficient
within-species variation, or motion coverage on its own. Add targeted sources
and owner captures to fill those gaps. Do not infer pose/blur/visibility from
species IDs or metadata identification counts.

## Sources and rights

Preferred collection order:

1. Owner-created original-Z7 face frames and corresponding reference photos,
   with documented permission, session grouping and camera configuration.
2. Photographer-authorized natural photos or verified CC0/CC BY photos with
   exact photo-level terms and retained attribution. This is not a blanket
   endorsement of every image on a hosting platform.
3. Existing CUB/COCO/AP-10K/Pets examples for auditing legacy targets, under their
   actual terms. Keep dataset-derived images out of independent holdouts until
   exact/near-duplicate and source-group overlap is checked.
4. Additional head/pose datasets only after checking target compatibility,
   photographer/image terms and contamination. Bigger is not automatically better.

The current 143-row index deliberately selects recorded CC0 entries, avoiding
unverified version assumptions for the index's CC BY/CC BY-SA links. Still
verify the original photo page/API. The compilation itself is credited under
CC BY 4.0; the photo's license is a separate field. A repository's MIT license
must not be substituted for image rights. Preserve photographer profile links
when the index has no author display name. Honor opt-outs and record removals.
Do not redistribute image archives merely because metadata can be downloaded.

## Acquisition and duplicate-control procedure

- Pin metadata source revision; save retrieval evidence and byte hashes.
- Fetch bounded-size HTTPS images with normal certificate verification. Record
  the actual downloaded dimensions/hash, not the index's original dimensions
  when using a `large` rendition. Never enlarge it and call it original detail.
- Normalize EXIF before annotation; preserve raw download and transformed hash.
- Assign a stable photo ID and a broader observation/burst/clip group.
- Match exact file hashes, decoded image identity where available, source IDs
  and known dataset filenames/URLs. Run perceptual screening at several scales;
  manually inspect candidate crops/rotations and close-but-distinct photographs.
- Join all confirmed matches into connected duplicate groups before splitting.
  A reviewer flag or a hash threshold is not a complete duplicate graph audit.
- Keep a report of comparisons against every training inventory and its hash.
  Mark overlap `pending` while the server's training inventories are unavailable.
- Split by source group. For camera frames, prefer session/scene separation;
  assess photographer/site overlap as an additional stricter generalization test.

Current `reviewset.py report` implements within-set dHash screening and export
checks exact hashes/source groups across splits. It does not implement a complete
multiscale/cross-training deduplication service. That remains an explicit gate,
not a completed task hidden behind `overlap_audit: passed`.

## Experimental and release decisions

Freeze baseline weights, rendering, matching tolerance and gate calibration.
First compare original versus curated labels with the same architecture, data
budget, optimization and several seeds. Then test mined negatives and capacity
or distillation separately. Record failure examples by category.

Report correct first locks, wrong positive-frame locks, subject-free false locks,
tracking/reacquisition results, counts, clustered uncertainty, and size/pose/
morphology strata. Do not equate a lower score threshold with a better detector.
Report head-size fitting separately from center localization. Pre-register which
metric and acceptable regression margin decide an experiment before opening the
qualification holdout; set numeric margins from baseline/development evidence
rather than inventing favorable thresholds after the result.

For camera use, also measure latency distributions, new false-lock events per
minute of empty scenes, duration of incorrect locks, acquisition latency after
entry/occlusion, mode-transition cleanup, native-AF fallback and real focus
success. A nine-position scan over one static frame cannot establish these.
The original Z7's real face-frame capture and timing work is still outstanding.
