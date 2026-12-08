# Bird AF research report and visual review

Date: December 7, 2026 (America/Denver). This report consolidates the upstream
review, three-model comparison, threshold sweep, user visual review, and the
confidence-training experiment. Its linked images, PDFs, logs and candidate
headers are committed with the report; viewing them does not require the Cloud
session. Download HTML galleries to use their offline filters and zoom.

**Current decision:** retain the released direct model. Keep the −300 gate and
fine-tuned headers as experimental candidates. The user's visual review shows
useful head localization in many rejected predictions. This work has not yet
established a better acceptance policy on a representative independent dataset,
nor measured real-camera autofocus acquisition speed.

## Open the evidence first

| Item | Portable artifact |
| --- | --- |
| All 11 reviewed examples, three models side by side | [3-page training comparison PDF](reports/2026-12-07/training-comparison.pdf) |
| Training examples #5, #18, #30, #31 | [Image 1](reports/2026-12-07/images/comparison-1.jpg) |
| Training examples #32, #78, #91, #114 | [Image 2](reports/2026-12-07/images/comparison-2.jpg) |
| Training examples #115, #122, #128 | [Image 3](reports/2026-12-07/images/comparison-3.jpg) |
| Original 186-frame comparison: positive cases and false locks | [58-page PDF](reports/2026-12-07/initial-three-model-comparison.pdf) |
| All scored frames, model/category filters and zoom | [Download offline original review gallery](reports/2026-12-07/initial-review.html) |
| Direct-model −300 trial | [Download offline threshold trial gallery](reports/2026-12-07/threshold-minus300-review.html) |
| Machine-readable latest user judgments | [33 reviewed candidates](reports/2026-12-07/metrics/user-visual-review.jsonl) |
| Detailed experiment records and weights | [Evidence directory](reports/2026-12-07/) |

**Overlay legend:** white rectangles are our provisional reference annotations.
Dashed amber/yellow boxes are diagnostic model candidates that were **rejected**
by the gate. Cyan boxes/crosses are accepted model predictions. An amber box on
a head is evidence of useful localization even though the system did not accept
it. A score is an internal fixed-point detection logit, not an overlap score or
a calibrated probability.

## 1. What was compared

Our model uses the older upstream direct-detector architecture with our trained
weights. Upstream's active v0.30 bird implementation is a body/head cascade,
pinned at `bcfd45e50b46fd7a8c26b1bd935380d45bd217f1`.

| Arm | Search/inference | Gates in initial comparison |
| --- | --- | --- |
| Our released direct bird model | Nine 192×128 tile origins on the same 384×256 static scene; first passing tile wins | −250 |
| Upstream cascade | 384×256 full-frame body proposal, then 64×64 head stage with small-head fallback | Body −768; head −425; small 320 |
| Exploratory hybrid | Upstream proposal followed by our unchanged model in a native-scale 192×128 tile centered on its crop | Body −768; our head −250 |

The hybrid is a crop adapter. Our weights cannot simply replace upstream's
64×64 head network because the architectures differ. Nine-position static-scene
search is not equal compute or a temporal camera replay. On-camera direct search
cycles through origins over time. Diagnostic probes also add inference passes,
so their execution time must not be presented as shipped-model latency.

### Size, runtime and porting findings

Our numeric weights/biases occupy **12,440 bytes (12.1 KiB)**; upstream's cascade
occupies **29,732 bytes (29.0 KiB)**. Ours is approximately **42% of the cascade's
model-array size**, or 58% smaller. It is the same storage/architecture as
upstream's older direct model. This excludes executable code, layer tables,
alignment and working buffers.

The cascade's five explicit scratch/output arrays total 95,232 bytes; its shared
SDK snapshot adds 98,304 bytes before other state. These are source inventories,
not total linked Z7 memory measurements or a complete direct-versus-cascade RAM
comparison. Smaller weights and a smaller per-inference input do not prove
faster total acquisition; comparable physical-camera timing remains unmeasured.

A compiled upstream SDK division helper emits `udiv`. The actual helper was
executed under emulated Cortex-A9/A15: A9 rejected the instruction, while A15
returned the correct quotient. That is a concrete compatibility issue to resolve
before a Z7 port, not a physical-camera test. Native Z7II SDK addresses cannot be
copied into Z7 firmware. See the [upstream review](UPSTREAM_V030_REVIEW.md) and
[ISA evidence](reports/2026-12-07/metrics/upstream-isa.json).

Upstream vehicle/aircraft models produce whole-object rectangular boxes rather
than bird-head squares. Their training scripts/data lineage were not fully
available in the fetched source. Reported upstream accuracy is not directly
comparable to this collection. Neither provider was integrated into Z7 camera
code by this work.

## 2. Dataset and original automated results

Fresh iNaturalist API checks supplied 141 bird photos across 54 families from a
143-entry curated catalogue. One candidate's current license was CC BY-NC despite
the old catalogue recording CC0; it was excluded. One uppercase image extension
was excluded by the strict initial importer. Added 45 visually inspected,
byte-unique bird-free photos: 12 plants, 10 mammals, 12 insects, 11 fungi. Two
negative downloads were excluded for format, and one exact duplicate was removed.
Fresh API photo-license evidence is [archived here](reports/2026-12-07/metrics/photo-license-evidence.jsonl).
Photo declarations do not prove ownership. Source URLs, image hashes and the
metadata compilation credit are preserved in the [frozen manifest](../../tools/z7det/review/larger-spike-manifest.jsonl).

Of 48 hash-selected bird images inspected before the larger-run predictions,
46 received provisional positive labels (47 heads), and two received ignore-only
regions. Another 93 bird images remain explicitly unlabeled; they count toward
inference coverage but never become negative ground truth. All 186 images were
run through all three arms.

| Initial arm | Accepted correct head locks / 46 | Accepted off-head locks / 46 | False locks / 45 bird-free scenes |
| --- | ---: | ---: | ---: |
| Our direct model | 17 | 2 | 1 |
| Upstream cascade | 14 | 11 | 12 |
| Hybrid | 13 | 0 | 0 |

These counts use the **frozen provisional reference labels** and shipped gates.
Correct means center distance ≤ `max(4, reference_head_side/2)` to any head.
They are accepted-lock results, not the accuracy of every rejected candidate.
They are not a matched-false-lock-rate benchmark, and the later user review has
not been silently substituted into these historical counts.

The direct model alone was correct on nine positive frames where upstream was
not; upstream alone was correct on six where ours was not. Hybrid had no unique
correct locks beyond our direct model and lost four of its correct locks. All
four losses had passing body proposals: crop placement and confidence contributed,
not just body rejection. Upstream false locks included wings/backs/foliage in
positive scenes and mammals/insects/plant details in bird-free scenes. Our one
bird-free false lock was an ant macro photograph.

[Original correct detections](reports/2026-12-07/images/correct.jpg),
[no accepted locks 1–14](reports/2026-12-07/images/misses-1.jpg),
[no accepted locks 15–27](reports/2026-12-07/images/misses-2.jpg), and
[wrong/false locks](reports/2026-12-07/images/wrong-locks.jpg).
The historical sheets say “MISS”; read that label as **no accepted lock**.

## 3. User visual review: the important correction

The user examined the amber diagnostic candidates and identified these eleven
as useful head localizations rejected by confidence:

**#5, #18, #30, #31, #32, #78, #91, #114, #115, #122, #128.**

The original presentation initially obscured the distinction between correct
localization and accepted detection. In particular, the white boxes were our
labels, not detector output. After clarifying the legend, the user confirmed the
eleven amber candidates themselves rather than simply the reference labels.

After reviewing all three before/after columns for these eleven photos, the user
judged **every displayed candidate visually acceptable except #18 in the
full-network control**, which moved onto the body. Some predictions appeared to
fit the head better than our provisional annotations. This is a development review
of 33 displayed candidates, not an independent 32/33 population accuracy estimate.

Therefore keep three separate records:

1. User judgment of a displayed candidate's useful head localization.
2. Match against the current provisional annotation/tolerance.
3. Gate acceptance and actual first-passing-tile lock.

These may disagree. For #5, the original strongest candidate center is 17.72 px
from the reference center, beyond its 11 px tolerance, despite user acceptance.
That calls for annotation adjudication, not assuming the reference is infallible
or silently expanding tolerance. Reference boxes and historical metrics remain
unchanged until that review is performed. A rejected candidate can be visually
excellent without having produced any camera lock.

## 4. Threshold experiment

Replayed all saved nine-tile candidates. Lower gates can recover true heads, but
can also accept an earlier off-head tile before the best displayed candidate is
reached. Correct-lock counts need not rise monotonically.

| Direct gate | Correct / 46 | Wrong / 46 | No accepted lock / 46 | False locks / 45 |
| --- | ---: | ---: | ---: | ---: |
| −250, released | 17 | 2 | 27 | 1 |
| −275 | 18 | 2 | 26 | 1 |
| −300, trial | 20 | 1 | 25 | 1 |
| −350 | 21 | 2 | 23 | 4 |
| −450 | 25 | 4 | 17 | 7 |
| −500 | 27 | 3 | 16 | 10 |
| −800 | 23 | 20 | 3 | 30 |

At −300, #115 and #128 become correct locks, and #4 changes from a wrong wing
lock to a correct lock. No previously correct lock is lost in that trial. It is
an exposed-data candidate, not a new released default. [Trial header](reports/2026-12-07/models/bird_gate_minus300.h)
changes the gate/comment only; numeric weights are identical.

#91 shows why a huge gate reduction is insufficient: its box is visibly on the
head, yet its score is −587. Accepting that score globally also accepts many
background responses. The goal is better positive/background score separation
and a suitable temporal selection policy, not making every diagnostic box a lock.

## 5. Crop diagnosis and actual fine-tuning

All eleven user-reviewed photos were assigned to training. Other labeled photos
were grouped by observer, observation and source into separate roles:

| Role | Positive photos | Bird-free photos |
| --- | ---: | ---: |
| Training | 22 | 19 |
| Validation/checkpoint selection | 8 | 8 |
| Whole-frame gate selection | 8 | 8 |
| Internal holdout | 8 | 10 |

Training used 456 natural-image crops; validation used 186. Partial heads were
ignored rather than taught as background. Unknown bird frames were excluded.
These are **source-separated internal development splits**, not fresh blind
external data; all were previously exposed. The ten holdout negatives come from
one observer and are mostly plant scenes. Observer display names are an imperfect
grouping key. The holdout cannot establish representative false-lock behavior.

### Presentation sensitivity

Exact-model diagnostics varied scene scale (0.75, 1, 1.25) and tile position:

- #30 can reach −136 and #31 +88 with a different presentation: search-tile
  placement/scale can determine acceptance even with the same weights.
- #91's best correctly centered crop in that sweep remained below gate, at −433.
- #78 stayed very low, best −1064, indicating a confidence/feature gap across the
  tested presentations.

### Training and frozen comparison

Three confidence-only seeds ran for 20 epochs at learning rate 0.0005, updating
only the final confidence row (16 weights plus bias). Feature extractor and
coordinate/size parameters were frozen; disabling weight decay prevented masked
rows from drifting. Their exported frozen parameters were verified unchanged.

A separate full-network control ran for 10 epochs at learning rate 0.0001,
allowing all parameters to change. It was declared before selection/holdout
evaluation. Both approaches used the same natural crops, augmentation, batch 32,
and a hard-background ranking term. All runs executed on CPU.

Validation chose each checkpoint. Confidence-only seed 0 won the predeclared
validation tie rule; the full-network control was not the selected candidate.
Whole-frame gates were then selected on selection negatives and recorded before
reading holdout data. Eight negatives mean the 10% target rounds down to zero
allowed selection false locks; this is a sparse empirical operating point.

| Variant | Selection gate | Holdout correct / 8 | Wrong / 8 | False locks / 10 |
| --- | ---: | ---: | ---: | ---: |
| Released model | −107 | 4 | 0 | 0 |
| Confidence-only seed 0, selected | −119 | 4 | 0 | 0 |
| Confidence-only seed 1 | −120 | 4 | 0 | 0 |
| Confidence-only seed 2 | −119 | 4 | 0 | 0 |
| Full-network control | −84 | 4 | 0 | 0 |

No calibrated holdout recall improvement was demonstrated. At fixed −250, the
full-network control correctly accepts #115, moving its score from −272 to −211.
Confidence-only checkpoints correctly accept none of the eleven reviewed training
cases; the full-network checkpoint correctly accepts one. It also damages #18's
localization. At the stricter selection-calibrated gates, none of the eleven is
correctly accepted. Do not call training-set movement independent validation.

| Frame #91 | Strongest score | Accepted at −250? |
| --- | ---: | --- |
| Released | −587 | No |
| Confidence-only seed 0 | −595 | No |
| Full-network control | −528 | No |

[Detailed training report](BIRD_CONFIDENCE_EXPERIMENT.md),
[metrics and before/after candidates](reports/2026-12-07/metrics/evaluation.json),
[training logs](reports/2026-12-07/logs/), and
[experimental headers](reports/2026-12-07/models/).

## 6. Validation performed

- 32 AF unit tests pass, including collector license checks, decision/calibration
  semantics, exclusion of unlabeled frames, and frozen-parameter validation.
- Selected candidate: 64-frame C/NumPy/PyTorch exact-integer comparison and header
  round-trip pass, with zero QAT twin output differences. [Exact check log](reports/2026-12-07/logs/exact-check.log).
- All 186 frames rebuild byte-for-byte for pixels, annotation arrays and sample
  manifest from the downloaded originals in the current image-library environment.
- The pinned upstream callback agrees with diagnostic gate decisions on all
  186 frames, including accepted real-model positive cases.
- Offline gallery filters/counts, zoom, rejected-candidate toggle and mobile width
  were checked headlessly. Image sheets and PDF output were inspected.

These checks establish implementation consistency, not camera AF/eye-focus
accuracy, hardware timing, representative statistical performance or annotation
truth. No firmware hook, released model weight or released gate was replaced.

## 7. What to do next

1. Adjudicate reference head boxes using the user's review, preserving both the
   original labels and candidate-localization judgments. Avoid treating every
   small coordinate disagreement as a useful-target failure.
2. Expand independently reviewed natural positives and hard negatives. Keep
   the eleven reviewed cases as development/training material. Include dark
   heads, unusual head shapes, small/distant birds, flight and occlusion.
3. Investigate search presentation and temporal evidence alongside confidence:
   a useful head may be suppressed in one tile and accepted in another. Compare
   candidate retention/ranking policies on sequences; single images cannot prove
   tracking or acquisition behavior.
4. Train with a larger rehearsal corpus and representative negative coverage in
   every role. Separate checkpoint validation, threshold selection and final test
   by photo/session/observer. Do not repeatedly tune on this tiny holdout.
5. Compare acceptance at selection-calibrated operating points, then measure
   original-Z7 latency, resident memory, target handoff and actual focus behavior.

## 8. Related research directions, not completed implementations

A virtual lens could support camera/lens protocol and AF control integration
experiments. The inspected Z7 QEMU baseline has shooting UI and static sensor
input; its local stub models an **absent** lens, and verified AF/PDAF/mechanical
timing remain outside scope. A useful closed-loop simulator additionally needs
scene/focus-dependent image and focus-measurement responses. No reported external
virtual-lens demo was identified from a concrete link in this session.

Nikon model extraction is a possible separate investigation: locating weights is
not equivalent to reconstructing preprocessing, quantization, graph/runtime or
accelerator behavior. No particular newer-camera firmware/model was extracted,
and compatibility with original-Z7 hardware is unproven. Lens-firmware analysis
similarly needs processor/peripheral mapping beyond protocol reply emulation.

## 9. Reproduction and durable access

The portable evidence directory includes images/PDFs, self-contained galleries,
per-frame output, user judgments, threshold sweep, crop diagnostics, training
commands/input hashes, license evidence, logs, and experimental model headers.
Photo pixels embedded in the review artifacts derive from the fresh-API CC0
collection; original source/compilation credits remain in the frozen manifest.

Original large photo downloads and normalized datasets remain ignored rather
than adding machine-specific `.private/` trees to Git. For a new training machine,
use the frozen manifest with `collect_inat.py` to recheck current terms and fetch
source photos, then `spike_frames.py` to verify hashes and rebuild normalized
frames. `confidence_prepare.py --frames PATH --out NEW_RUN` accepts an explicit
rebuilt corpus; the one-command experiment driver defaults to the original local
corpus path. Matching old image bytes is required for exact historical reproduction;
changed/unavailable source photos need review, not silent substitution.

From the repository root with the existing corpus:

```sh
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 python tools/z7det/confidence_experiment.py NEW_RUN
python tools/z7det/confidence_visualize.py --run NEW_RUN --out NEW_REVIEW
```

The HTML galleries open offline after download. GitHub renders the Markdown and
JPG sheets directly; PDFs can be viewed or downloaded. This report, its supporting
code and committed artifacts remain available after the Cloud session ends.
