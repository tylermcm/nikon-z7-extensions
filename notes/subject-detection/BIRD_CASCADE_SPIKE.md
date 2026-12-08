# Larger bird cascade spike — exploratory results

Run date: 2026-12-07. Recommendation: retain our released direct bird model as
the baseline. The current proposal/direct hybrid does not improve head recall
on this provisional set. Upstream's shipped cascade finds some additional heads,
but also produces substantially more off-head and bird-free locks here. These
are dataset-specific observations at shipped gates, not a matched-rate benchmark
or a reason to port upstream firmware hooks.

## Collection and annotation

The curated bird catalogue supplied 143 candidates. Fresh iNaturalist observation
API checks and image retrieval succeeded for 141 photos across 54 families. One
photo's fresh API license was CC BY-NC, despite the old catalogue recording CC0;
it was excluded. A second used an unsupported uppercase image extension and was
excluded by the strict initial importer. API responses and original image bytes
are retained locally. CC0 API metadata is evidence of declared terms, not proof
of ownership. Observation authors must not be assumed to own every photo.

A deterministic first 48 photos by SHA-256 of `z7det-blind-pilot-v1:SOURCE` among
these 141 were inspected **before larger-run predictions**. The assistant drew
provisional head-core rectangles following `bird-head-v1`: exclude projecting
beaks, necks and isolated crest tips. This supplied 46 positive frames / 47 heads
and two ignore-only frames (distant flight and vegetation occlusion). The other
93 bird frames remain explicitly unlabeled and contribute no accuracy or
false-lock denominator. Single-pass contact-sheet labels need independent,
original-resolution review. No benchmark promotion fields were manufactured.

For negatives, request the 12 latest-ID research-grade CC0 observations for each
of Plantae, Mammalia, Insecta and Fungi. Of 48 candidates, two unsupported image
formats were excluded, and one byte-identical image was deduplicated. All 45
remaining full-frame previews were visually inspected before inference on
negatives; no real bird was found. This is provisional negative ground truth,
not an inference from the observation's taxon. Strata: 12 plants, 10 mammals,
12 insects, 11 fungi. Mammal observations include animal signs, marine mammals
and carcasses; insects include macro photographs. These are broader than texture
patches, but do not represent the full distribution of bird-photography scenes.

The combined **186 images** have unique original-byte hashes. A dHash screen at
Hamming distance ≤5 yielded one candidate pair: two `Gastrodia sesamoides`
photos by the same observer. The full previews differ in scale/composition but
may be the same subject/session. Both remain in this exploratory set; they
cannot be assumed independent samples. Other sessions/observers and photographic
near-duplicates are not exhaustively audited. There is no selection/test split
in this fixed-gate run, and training-set overlap remains unverified.

## Frozen protocol

All arms see identical letterboxed 384×256 grayscale frames. Labels refer to the
same 384×256 normalized coordinate space. Our trained weights and upstream
revision match the initial pilot. No thresholds, weights or boxes were fitted
to the predictions. Original label geometry is preserved in the frozen manifest.

1. Our direct head model: exact-integer inference, nine search origins, first
   passing candidate in the existing scan order, gate −250.
2. Original upstream v0.30 cascade: body gate −768, head gate −425, small fallback
   gate 320. Actual upstream C callback acceptance agrees with diagnostic logic
   on all 186 frames, including accepted positive cases.
3. Proposal/direct hybrid: same upstream body gate, our unchanged head model and
   −250 gate in one native-scale 192×128 tile centered on the proposal crop.
   This is an exploratory adapter, not training our weights into the incompatible
   upstream 64×64 head network. Candidate bounds match the direct arm's frame ROI.

A correct lock's center is within `max(4, annotated_head_side/2)` of any labeled
head center. A wrong lock is an accepted prediction outside all head tolerances
and ignore regions on a positive frame. A false lock is any accepted prediction
on a visually reviewed bird-free frame. These are per-frame outcomes, not
per-head recall, eye accuracy or physical focus acquisition.

## Results

| Arm | Correct head locks / 46 positives | Wrong locks / 46 positives | False locks / 45 negatives |
| --- | ---: | ---: | ---: |
| Our released direct model | 17 (37.0%) | 2 (4.3%) | 1 (2.2%) |
| Upstream cascade | 14 (30.4%) | 11 (23.9%) | 12 (26.7%) |
| Upstream proposal + our head model | 13 (28.3%) | 0 | 0 |

Accepted predictions across all 186 frames, including unlabeled photos: 60 for
our direct model, 103 upstream, 41 hybrid. Acceptance is not correctness.
Upstream body proposals pass on 160/186 frames, including 44/46 labeled positives;
passing a gate does not establish correct body localization.

On labeled positives, our direct model alone is correct in nine cases where
upstream is not; upstream alone is correct in six cases where ours is not.
The hybrid has no unique correct locks beyond our direct model, and loses four
of its correct locks. All four lost frames have passing body proposals. Their
hybrid head scores fall below −250; in some cases the proposal crop excludes or
mis-centers the head. Thus the hybrid's extra misses are not solely body-gate
rejections. The duck and wren examples are useful localization failures to retain.

Visual disagreement review found upstream locks on wings, backs and nearby
foliage; it also genuinely locates some heads our released gate rejects. No
post-prediction relabeling or threshold adjustment was used to rescue results.
Upstream negative locks by stratum: plants 1/12, mammals 6/10, insects 5/12,
fungi 0/11. Our one false lock is on an ant macro image; the hybrid rejects it.
Zero hybrid false locks in 45 scenes does **not** establish a zero false-lock
probability. The three gates have not been calibrated to equal false-lock rates.
Small sample size, provisional labels, photographic clustering and curated
selection prevent an overall model-superiority claim.

## Artifacts and reproduction

- [Frozen source/label manifest](../../tools/z7det/review/larger-spike-manifest.jsonl)
- [Freeze protocol and manifest hash](../../tools/z7det/review/larger-spike-freeze.json)
- [Report with input, code, source and weight hashes](BIRD_CASCADE_SPIKE_RESULTS.json)
- [Per-frame stage scores and predictions](../../tools/z7det/review/larger-spike-predictions.jsonl)

Original photos/API evidence: `.private/inat-bird-spike-01/` and
`.private/inat-bird-negatives-01/download/`. Combined frames and visual review
sheets: `.private/bird-spike-corpus-01/`. Final run:
`.private/bird-spike-larger-02/`. Images remain ignored by Git.

```sh
python tools/z7det/spike_frames.py tools/z7det/review/larger-spike-manifest.jsonl \
  NEW_CORPUS --image-roots .private/inat-bird-spike-01 \
  .private/inat-bird-negatives-01/download
python tools/z7det/spike.py --repo .private/z7det-upstream \
  --test NEW_CORPUS/frames --weights tools/z7det/models/bird_dropin.h --out NEW_RUN
```

Rebuilding all 186 frames from original photos reproduces the pixels, annotation
arrays and sample manifest byte for byte. The collector can re-fetch the frozen
source list with fresh CC0 checks; missing sources, changed licenses, changed
original bytes or changed normalization must be reviewed rather than silently
accepted. No GPU/training server is required for this host spike.

## Next experiment

First obtain an independent review of these labels and expand natural negatives,
flight/distant/occluded birds and whole-bird boxes. Audit training overlap and
session/photographer clusters. Reserve new photo-disjoint selection and test
sets. Calibrate each arm to the same negative-scene false-lock target on selection
only, freeze gates, and score test with uncertainty grouped by independent photo
sessions. The exposed data here belongs in development/review, not a blind test.
Evaluate the two-stage architecture after compatible body/head training and
measure original-Z7 CPU/memory/latency before changing the camera baseline.
