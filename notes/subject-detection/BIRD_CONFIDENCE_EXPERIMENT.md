# User-reviewed bird confidence experiment

## Decision

Retain the released model. This bounded experiment did not demonstrate improved
correct-lock recall at a selection-calibrated operating point. The diagnostic
examples are useful development data, but training on eleven difficult photos
plus small rehearsal/negative sets did not solve their confidence problem.

## Inputs and protocol

User-confirmed diagnostic localizations: **#5, #18, #30, #31, #32, #78, #91, #114,
#115, #122, #128**. The [review record](../../tools/z7det/review/user-reviewed-localizations.jsonl)
records the user's localization judgment. It is not a statement of gate acceptance,
independent annotation approval, or a license/training-overlap clearance. The
existing provisional reference boxes are preserved rather than changed to fit
predictions.

The observer-grouped [split](../../tools/z7det/review/confidence-experiment-split.json)
forces all eleven reviewed photos into training and separates source photos,
observation duplicate groups and named observers across roles:

| Role | Bird-positive photos | Bird-free photos | Purpose |
| --- | ---: | ---: | --- |
| Training | 22 | 19 | Includes 11 user-reviewed and 11 rehearsal positives |
| Validation | 8 | 8 | Select epoch/checkpoint |
| Selection | 8 | 8 | Select whole-frame acceptance gate |
| Internal holdout | 8 | 10 | Compare after checkpoint/gate freeze |

Only explicitly labeled photos enter these splits. The 93 unlabeled bird photos
and two ignore-only photos are excluded. Training has 456 natural-image crops;
validation has 186. Crops use the nine scan origins plus head-centered variations.
Partial heads become ignore regions rather than negative labels. Existing
photometric/flip augmentation is used during training. No photos are pasted over
other backgrounds.

These photos were already exposed in earlier work. Separation is internal to this
experiment, **not a new blind external test**. Observer grouping is conservative
but uses recorded display names; it is not an exhaustive photographic-session or
cross-dataset overlap audit. The ten holdout negatives are from one observer
(mostly plant scenes), so zero false locks there supplies particularly weak
independent-negative evidence. No broad accuracy or zero-false-lock claim follows.

## Crop and scale diagnosis

Run the released exact-integer model at scales 0.75, 1 and 1.25, using the nine
search origins and additional offsets around a head-centered crop. This changes
presentation only, not weights or gates. Among correctly centered diagnostic
candidates:

- #30 can reach −136 and #31 can reach +88: crop/scale sensitivity can determine
  whether a head passes the original −250 gate.
- #91 remains below threshold (best −433 in this sweep; original scene −587).
- #78 remains very low (best −1064): score calibration alone is unlikely to
  separate this head from hard negatives robustly.
- #5 has a label/tolerance disagreement: its original strongest candidate center
  is about 17.72 pixels from the reference center, beyond the 11-pixel tolerance,
  despite the user's visual localization acceptance. Preserve both observations
  for adjudication; do not silently expand the scoring tolerance.

The crop diagnostic is developmental and does not establish scene-scale invariance.

## Training

All runs initialize from released `bird_dropin.h` and execute on CPU:

- **Confidence-only:** three seeds, 20 epochs each, batch 32, learning rate
  0.0005. Freeze layers 0–13 and the final coordinate/size rows. Update only the
  final confidence row (16 weights and its bias). Disable weight decay to avoid
  modifying masked coordinate parameters. Verify exported frozen parameters
  against the original header.
- **Full-network control:** seed 0, 10 epochs, learning rate 0.0001, batch 32.
  Same data/augmentation, permitting feature and coordinate updates. This control
  was declared before selection/test evaluation, not added in response to test
  results.

Both use the existing focal-style score/coordinate/size losses, with one hard
background score and weight 0.1. Validation chooses the checkpoint at target
10% tile false locks. All four best checkpoints occur at epoch 0; later epochs
fail to improve validation recall. Choose the deployment candidate by validation
recall, with ties favoring confidence-only and then the smaller seed. This selects
confidence-only seed 0. Do not select a candidate by the holdout result.

Calibrate each variant's whole-frame gate independently on selection negatives,
then save `evaluation-freeze.json` before reading holdout data. Eight selection
negatives mean a 10% target permits **zero** selection false locks after integer
rounding; these are sparse empirical operating points, not precise equal-FPR
estimates.

## Results

| Variant | Selection gate | Holdout correct / 8 | Holdout wrong / 8 | Holdout false locks / 10 |
| --- | ---: | ---: | ---: | ---: |
| Released baseline | −107 | 4 | 0 | 0 |
| Confidence-only seed 0, validation choice | −119 | 4 | 0 | 0 |
| Confidence-only seed 1 | −120 | 4 | 0 | 0 |
| Confidence-only seed 2 | −119 | 4 | 0 | 0 |
| Full-network control | −84 | 4 | 0 | 0 |

At a common fixed −250 gate, baseline and full-network control each have four
correct and one wrong holdout lock; the confidence-only variants have four
correct and zero wrong locks. This is a small exploratory difference, not an
independently validated replacement.

On the eleven reviewed training photos at fixed −250, released/selected
confidence-only checkpoints accept **0/11 correctly**, and full-network control
accepts **1/11 correctly**. At their stricter selection-calibrated gates, none of
the variants correctly accepts these eleven. This trial did not solve the examples
it was intended to address; do not disguise that by lowering a gate on training.

For #91, the original strongest score is −587, confidence-only seeds produce
−595/−595/−594, and the full-network control produces −528. The latter is movement
in the right direction, but remains rejected and does not establish separation
from background.

## Artifacts and next action

[Archival metrics, hashes and command records](BIRD_CONFIDENCE_EXPERIMENT_RESULTS.json).
Local run: `.private/bird-confidence-02/`, including all checkpoints, training
logs, splits, crop diagnostics, before/after reviewed predictions and candidate
header. Reproduce from the repository root with:

```sh
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 python tools/z7det/confidence_experiment.py NEW_RUN
```

Released headers and camera code are unchanged. The next training experiment
needs a larger, independently reviewed natural-image corpus, representative
negative scenes in every split, and adjudication of head-boundary disagreements.
Retain these eleven as development/training cases. In particular, distinguish
heads whose scores depend on search-tile presentation from heads whose learned
features score poorly across presentations. Do not keep tuning against this same
tiny holdout and call the resulting gains independent validation.

## Subsequent user visual review

The user inspected all 33 displayed before/after candidates and judged every
localization useful except #18 in the full-network control, which moved onto
the body. Some predictions appeared better fitted than our provisional boxes.
This does not change gate acceptance or automatically replace frozen reference
metrics. See the [consolidated report](AF_RESEARCH_REPORT.md) and its committed
[visual evidence](reports/2026-12-07/training-comparison.pdf).
