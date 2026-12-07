# Bird head labeling guide — bird-head-v1

Status: proposed protocol with one provisional positive example. It requires
calibration by a second reviewer before becoming the annotation standard.
This guide labels head detection, not species recognition or eye autofocus.

## 1. What we want the detector to find

The target is the **anatomical head core**, excluding protruding beak, neck,
body and isolated decorative crest feathers. Draw a tight rectangular head box
in original-image coordinates. The exporter converts it to a square target:
center = rectangle midpoint; side = max(rectangle width, rectangle height).
Store the rectangle as well as the derived target so definitions can be audited
and changed without discarding the underlying annotation.

An eye may be recorded as a separate future landmark; it must not replace the
head-center label. A detector that hits the head has not demonstrated eye focus.
Upstream's native AF/display side clamp is separate from the training target.

### Consistent boundaries

- Top: crown/skull contour, ignoring sparse crest tips.
- Bottom: transition from cheek/jaw/head to neck. Do not include the chest just
  because head and neck feathers blend. If the boundary cannot be placed
  confidently, flag uncertainty rather than choosing a convenient larger box.
- Front: head/beak junction. Exclude the projecting bill, including long bills.
  Keep the facial feather region and cere where it forms part of the head core.
- Back: occipital/nape head contour before the neck extends away from the skull.
- Frontal view: include both sides of the head core, not the shoulders.
- Rear view: use the visible skull/crown/nape core without inventing unseen eyes.
- Owls: include the facial disk where it forms the head contour, excluding
  isolated ear tufts. Ducks, raptors and songbirds use the same anatomical rule.
- Very long necks or unusual head shapes: mark uncertainty and request
  adjudication; do not silently introduce a species-specific multiplier.

The boundary choices above are an explicit hypothesis about useful labels.
Validate them with human agreement and original-Z7 behavior before treating
this as the optimal AF target. Preserve legacy labels for a controlled ablation.

## 2. Positive, ignore and negative are different judgments

**Positive:** a real bird head can be located with enough confidence to draw the
head core. Label every visible/localizable head, including birds smaller than
the model's supported size; the importer decides whether the rendered size is
scorable. Species identity is optional for detection. Do not exclude a difficult
bird just because identification is uncertain.

**Ignore:** a bird is present but the head cannot be localized reliably. Draw a
region covering where a detector could reasonably respond to that uncertain
bird/head. Use a whole-bird region if the head is hidden. Examples: head outside
the frame, strong blur, heavy occlusion, an indeterminate distant speck, or a
cut-off head whose center cannot be estimated. Ignore means “do not score this
region,” not “teach this region is background.”

**Negative:** the reviewer inspected the entire frame and found no real bird
and no unresolved bird-like instance. Missing bird annotations in a dataset
are not sufficient. Another mammal is a valid bird-negative if no birds are
present. Reflections of actual birds, realistic printed birds/statues and toy
birds require a declared special stratum; initially exclude ambiguous examples
from primary metrics rather than silently choosing their class.

**Mixed:** a frame may contain confident heads plus ignore regions. Never drop
later instances in a crowd. Retain all labels or fail the sample explicitly.

## 3. Occlusion, truncation, blur and size

Use `occlusion = none / partial / heavy / unknown` and record uncertainty in
notes. These categories are reviewer judgments, not measurements of visible
area. For partial occlusion, infer only the small missing contour that the
visible anatomy supports. If two plausible centers differ substantially,
ignore it. Do not draw a precise amodal box around a mostly hidden head.

For clipping at an image edge, preserve visible geometry. If a credible whole
head center is inside the frame and boundaries are sufficiently supported,
keep a positive with a truncation note; otherwise use ignore. Version 1 uses
in-image rectangles and does not pretend to recover geometry outside the frame.
This limits evaluation of clipped heads and must be reported.

Record motion blur and defocus separately in notes during the pilot. A sharp
body with a moving head is not the same as global image blur. Preserve hard
examples in challenge strata even when they are unscorable in the primary set.

Inspect both original pixels and the final 384×256 frame. A clear head in a
large photograph may be unresolvable after rendering. The model represents
sizes about 4–103 px; outside this range `natural.py` creates ignores. Use size
bins 4–12, 12–24, 24–48 and 48+ px, reporting counts as well as hit rates.
Very small-head localization deserves its own visual audit: the current
4 px minimum hit tolerance can be generous relative to a tiny head.

## 4. Required record for each image

The JSONL ledger keeps:

- Stable source ID, image path, actual byte SHA-256, dimensions and orientation.
- Source/photo/observation links, photographer or profile, recorded license,
  license evidence URL, verification status and the verifier's ID.
- Species/family if known; uncertainty must remain explicit. A source's species
  identification does not validate our head annotation.
- Duplicate group covering the same photograph, observation/burst or video clip.
- `split`: initially `review_only`; promote only after review and overlap audit.
- `guide_version`, `presence`, `regions`, uncertainty notes and independent
  reviewer records bound to the current annotation hash.

A head region contains `kind: head`, `box: [x0,y0,x1,y1]`, `pose`, `occlusion`
and optional confidence/notes. Ignore regions use `kind: ignore` and a box.
Coordinates are continuous original-image pixels, origin at the top left;
`0 <= x0 < x1 <= width`, likewise for height. The opposite corner is the
rectangle extent, not an extra inclusive pixel. Do not apply YOLO-normalized
coordinates or COCO width/height without an explicit conversion.

Normalize EXIF orientation before labeling, and keep the normalized bytes'
hash. Resizing or rotating after annotation invalidates the image/label pair
unless coordinates are transformed and the record is reviewed again.

## 5. Review protocol and disagreement

1. Reviewer A inspects source and rendered image without detector predictions.
   Label all instances; record uncertain cases instead of omitting them.
2. Reviewer B independently draws labels on a blank copy. Do not simply approve
   A's rectangles. Keep the independent proposal in review evidence.
3. Compare matched head boxes, count mismatches and center/size disagreement.
   Report head-count agreement, normalized center distance, rectangle IoU and
   side ratio by pose/size. Low IoU on tiny boxes needs contextual interpretation.
4. Pilot triggers for adjudication: any unmatched head, differing positive/
   ignore judgment, center difference >0.15 of the mean head side, side ratio
   outside 0.8–1.25, or rectangle IoU <0.6. These are proposed review thresholds,
   not validated performance criteria. Fix the guide if a category repeatedly
   disagrees; do not resolve every case by averaging incompatible definitions.
5. A third named adjudicator records the chosen geometry and reason. Both
   acceptances must refer to the finalized annotation hash. Retain older
   proposals/disputes rather than rewriting history.
6. Repeat a blinded subset to measure within-reviewer consistency. If the
   protocol changes, increment the guide version and re-review affected labels.

A single AI assistant is one reviewer, regardless of how many passes it makes.
Different reviewer IDs are records, not proof of independent people. The tools
check that fields and hashes exist; the project must establish actual review
independence. The current pilot has only `assistant-primary` review and is not
eligible for gold export.

## 6. Promotion and leakage rules

Keep calibration examples exposed during protocol development out of the final
blind benchmark. No filename, crop seed or directory name establishes image
independence. Compare source IDs, image hashes, observation/burst/clip groups,
perceptual candidates and known CUB/COCO/AP-10K/Pets training inventories.
Inspect near-duplicate candidates manually; a hash distance is not a verdict.

The gatekeeper requires verified rights evidence, two current acceptances,
resolved disputes, completed duplicate review and a referenced overlap-audit
report before export. It does not establish these facts by itself. Keep final
selection/test assignments at duplicate-group level. Never put alternate
crops/scales or frames from one burst on both sides of a split.

Do not train on blind-test images, backgrounds, pseudo-labels or derivatives.
Choose gates and checkpoints before opening final-test results. If test
failures become training examples, retire/version that test set and collect
an independent replacement.
