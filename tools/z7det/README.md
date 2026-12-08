# z7det: subject-detector training tools

Training and test tools for head detectors in the exact fixed-point format of the
bird AF detector from JKWTCN z7ii-extensions (4219f34, MIT): a 5,604-weight CNN
that reads a 192x128 tile of the camera's 384x256 8-bit face frame. Trained
weights are written as `bird_direct_weights.h`-style headers and run unchanged in
upstream's C inference (`bird_fixed_infer.h`, `bird_direct_select.h`).

| File | Use |
|---|---|
| `zdet.py` | exact integer model (numpy), PyTorch training twin, header read/write |
| `gen.py` | training tiles or whole frames from CUB-200-2011, COCO 2017 person keypoints, AP-10K, Oxford-IIIT Pet |
| `train.py` | quantization-aware training and exact-integer evaluation |
| `replay.py` | whole-frame test with upstream's live logic (9-tile search, first pick over the gate locks, re-centered tracking) |
| `final.py` | picks each subject's model, sets its gate for a target false-lock rate, exports headers |
| `check_exact.py`, `detect_host.c` | builds upstream's C inference on the host and checks C == numpy == GPU, outputs and picks |
| `viz.py` | contact sheets of tiles, labels and picks |

The C check needs upstream's `bird_fixed_infer.h`, `bird_direct_select.h`, `bird_result.h`
and `bird_dot4.h` in the folder named by `Z7DET_UPSTREAM` (default `~/z7det/upstream`).
Training ran on a V100 with PyTorch 2.x (cu126 build).

## Development and evaluation

Use Python 3.12 with NumPy, PyTorch and `opencv-python-headless` (generation).
Evaluation, replay, export and `check_exact.py` automatically use CPU when CUDA
is unavailable. Set `Z7DET_DEVICE=cpu` to force CPU on a GPU machine. CUDA runs
retain the shared-server cap `Z7DET_GPU_FRACTION` (default 0.11); increase it only
after checking other workloads. On a V100, retain a PyTorch/CUDA build supporting
its compute capability 7.0; check the installed build before upgrading.

From the repository root:

```sh
OMP_NUM_THREADS=2 .venv/bin/python -m unittest discover -s tools/z7det/tests -v
Z7DET_UPSTREAM=/path/to/upstream/headers .venv/bin/python tools/z7det/check_exact.py tools/z7det/models/bird_dropin.h
```

### Separate source photos before selecting models

Changing the generation seed changes crops, not the source-photo split. For new
experiments, split validation photos into deterministic selection/test halves:

```sh
python tools/z7det/gen.py bird val /data/bird-selection --frame --partition selection --seed 1
python tools/z7det/gen.py bird val /data/bird-test --frame --partition test --seed 2
```

The partition is independent of crop seed and machine-specific dataset root.
It covers positive images, negative images and the entire background pool.
Each generated directory records `sources.json`; `final.py` requires manifests
and rejects overlapping selection/test sources. Older generated directories must
be regenerated before final export. Output directories must be empty to prevent
accidentally overwriting existing samples. Source IDs track dataset-relative
paths, so duplicate images stored under different names still need a separate
content-deduplication audit.

Select the model and exported gate on selection frames. Treat `sel_gate` in the
test report as the held-out result at the frozen operating point. The `fl2` /
`fl5` / `fl10` / `fl20` rows fit gates on test negatives; they describe the test
curve, not an independently validated deployed gate. False-lock calibration
uses the camera's inclusive `score >= gate` rule, rejects empty negative sets,
and handles tied scores conservatively. Its bound applies to calibration
samples; unseen scenes may have a higher false-lock rate.

Datasets go under `~/z7det/data/` (`cub/CUB_200_2011`, `coco/{train2017,val2017,annotations}`,
`ap10k/ap10k-pose`, `pets`). Each script takes `--help`.

Trained weights are in [models/](models/README.md), with the training data terms (non-commercial
research and educational use). Results and method: [notes/SUBJECT_DETECTOR.md](../../notes/SUBJECT_DETECTOR.md).

## Data-quality workflow

1. `gen.py` now allocates enough label slots for all instances in the source
   records. Worker overflow raises an error instead of truncating heads/ignores.
   Regenerate old datasets to recover dropped labels; existing arrays are not
   repaired automatically. New generation records one source ID per sample in
   `samples.jsonl`, plus its label capacity and renderer in `meta.json`.
2. Run `python tools/z7det/audit.py DATA NEW_AUDIT_DIR`. This scans arrays using
   memory maps, reports malformed/out-of-range labels, crowded/small-head review
   cases, exact duplicate frames and conflicting duplicate labels, and renders
   both flagged examples and a random sample. The output must be a new directory.
   Review sheets show green heads and red ignores. They cannot automatically
   establish whether a head was missed, whether its semantic size is right, or
   whether differently resized images are duplicates.
3. For a natural-image holdout, annotate a JSONL manifest explicitly:

   ```json
   {"image":"birds/example.jpg","source":"dataset/image-id","heads":[[120,80,24]],"ignore":[],"species":"bird","pose":"profile"}
   ```

   Run `python tools/z7det/natural.py MANIFEST IMAGE_ROOT NEW_DATA_DIR`.
   Coordinates refer to the original image. The importer preserves aspect ratio,
   resizes and gray-letterboxes to 384×256 without compositing photos. Out-of-range
   head sizes become ignores. EXIF-rotated inputs must first be normalized along
   with their annotations. Letterbox padding remains part of the scored frame,
   including negative frames; use consistent aspect distributions and report this
   artifact. This rendering is a documented test condition, not a camera model.
4. Run `python tools/z7det/benchmark.py SELECTION TEST WEIGHTS.h NEW_RESULT_DIR`.
   It rejects source overlap, fits one gate on selection negatives, then freezes
   that gate for the test. Output includes raw per-frame outcomes, rates/counts,
   source-photo bootstrap intervals and species/pose/largest-head-size strata.
   Provide complete `samples.jsonl` provenance. Missing species/pose metadata is
   reported as unknown; multiple-species scenes should be explicitly labeled
   mixed. Intervals are approximate, not a guarantee of statistical coverage;
   fewer than two contributing source photos gives no interval. Shared synthetic
   backgrounds and near duplicates violate the independence assumption.
5. Prepare a JSON experiment configuration and run
   `python tools/z7det/experiments.py CONFIG NEW_RUN_DIR` to validate and save
   a plan. Add `--execute` to train on the current machine. No SSH connection or
   remote execution is implicit. Example structure (replace every path):

   ```json
   {
     "validation":"/data/checkpoint-validation-tiles",
     "selection":"/data/gate-selection-frames",
     "test":"/data/untouched-test-frames",
     "variants":[
       {"name":"baseline","data":["/data/baseline-tiles"]},
       {"name":"curated","data":["/data/curated-tiles"]}
     ],
     "seeds":[0,1,2],"epochs":30,"bs":256,"lr":0.004,"fp":0.1
   }
   ```

   Training/checkpoint validation use 192×128 tiles; selection/test use 384×256
   frames. All evaluation roles must be source-disjoint from training and each
   other. Variants can share training photos to make a controlled comparison.
   Each plan records commands, package versions, code/data hashes and execution
   status. Hashing full arrays can take time. The baseline/curated/hard-negative
   datasets must actually be prepared and reviewed; a config does not create
   them. Match data budgets when comparing variants. Choose the final candidate
   using selection data before running its final untouched-test benchmark.

[Data-quality audit](../../notes/SUBJECT_DETECTOR_DATA_QUALITY.md) ·
[Original-Z7 integration research](../../notes/SUBJECT_DETECTOR_Z7_INTEGRATION.md).

For three disjoint evaluation roles from the original validation photo pool,
use stable folds (the same fold count for every role), for example:

```sh
python tools/z7det/gen.py bird val /data/checkpoint-validation-tiles --fold 0 --folds 3
python tools/z7det/gen.py bird val /data/gate-selection-frames --frame --fold 1 --folds 3
python tools/z7det/gen.py bird val /data/untouched-test-frames --frame --fold 2 --folds 3
```

Folds include backgrounds and are independent of crop seeds. Do not mix these
three-way datasets with the earlier two-way `--partition` datasets without an
explicit overlap audit. The same generator supports folds on training sources
when reserving a training-only development subset. This is still synthetic
rendering; use `natural.py` and independently reviewed manifests for the
natural-image comparison.

## Bird-focused collection and independent review

Start with the proposed [labeling guide](../../notes/subject-detection/LABELING_GUIDE.md),
[collection plan](../../notes/subject-detection/COLLECTION_PLAN.md) and
[source ledger](../../notes/subject-detection/SOURCE_LEDGER.md). Do not treat
candidate catalogue entries as downloaded or gold-labeled images.

The committed `review/bird-candidates.jsonl` contains 143 CC0-recorded photo
candidates from a pinned, credited iNaturalist index; original-source rights
verification, image retrieval and independent annotation are pending. The
`review/local-pilot.jsonl` contains one provisional eagle annotation and three
texture negatives; local files are ignored under `.private/z7det-review/`.
The pilot is exposed protocol-calibration material, not a blind benchmark.

```sh
# Re-fetch known starter bytes into a NEW working root; known hashes are checked.
python tools/z7det/reviewset.py fetch tools/z7det/review/local-pilot.jsonl /path/to/new-review-root --limit 4
# Candidates require access to their original image host; acquisition stops at a failure.
python tools/z7det/reviewset.py fetch tools/z7det/review/bird-candidates.jsonl /path/to/new-candidate-root --limit 24
# Show eligibility failures, perceptual duplicate candidates, and contact sheets.
python tools/z7det/reviewset.py report MANIFEST IMAGE_ROOT NEW_REPORT_DIR
# Generate the static labeling page directly inside IMAGE_ROOT.
python tools/z7det/review_ui.py MANIFEST IMAGE_ROOT IMAGE_ROOT/annotator.html
```

Open the page locally, or serve only the working image directory with a local
HTTP server if file navigation is restricted. No public service is required.
Draw head/ignore boxes; download working JSONL before closing. To resume, generate
another page from the saved JSONL. Browser exports contain draft decisions, not
acceptances. Make independent blank-label proposals for the second reviewer;
showing the first reviewer's boxes does not constitute blinded annotation.
The page never verifies rights, clears overlap or invents a second reviewer.

```sh
python tools/z7det/agreement.py REVIEWER_A.jsonl REVIEWER_B.jsonl NEW_AGREEMENT.json
python tools/z7det/reviewset.py record-review FINALIZED.jsonl SOURCE_ID REVIEWER_ID NEW_REVIEW.jsonl --decision accept --exhaustive
python tools/z7det/reviewset.py export REVIEWED.jsonl IMAGE_ROOT NEW_TEST.jsonl --split test
```

Acceptance hashes bind to current image bytes, guide version and geometry.
Promotion requires two distinct current acceptances, rights evidence/checker,
completed duplicate review and a referenced training-overlap report. A dispute
needs documented independent adjudication. These checks do not authenticate
reviewers or certify annotation truth. Do not set gate fields just to pass.
Export refuses split-crossing exact images and duplicate groups. Duplicate-group
identities propagate through natural-frame sources and bootstrap grouping.
Use `natural.py` on exported selection/test manifests separately. Neither
promotion nor export changes released model weights or starts training.

Review tools require NumPy and Pillow; the browser smoke check additionally uses
Playwright with the installed Chromium. No new runtime dependency is needed for
the review command-line tools themselves.

For a blinded second proposal, generate a separate page with `review_ui.py ...
--blank`; it removes existing regions, notes and review drafts from that page's
working copy. Keep each reviewer's downloaded proposal separately. The optional
interaction check is:

```sh
python tools/z7det/tests/browser_review_smoke.py
```

It uses a temporary synthetic fixture and a local HTTP server, closes both at
completion, and exercises drawing, undo, navigation, notes and JSONL download.
It does not download training data or open a user-facing preview.

## Pinned upstream v0.30 host research

Evaluate the original upstream bird-cascade, vehicle and aircraft C sources
without importing their native hooks into a Z7 camera module:

```sh
python tools/z7det/upstream.py --repo /path/to/upstream-git-repo --frames DATA/tiles.npy --out NEW_RESULT_DIR
```

The default pin is `bcfd45e50b46fd7a8c26b1bd935380d45bd217f1`; supply another
full 40-character SHA with `--revision` only for an explicit comparison. The
revision must already be present locally. This command performs no fetch and
uses `git archive`, so an unmodified checkout is unnecessary. `--models bird
vehicle aircraft` chooses providers; `--roi LEFT TOP RIGHT BOTTOM` restricts their
search region. Inputs must be nonempty uint8 whole-frame arrays, not 192×128 tiles.
The output records Q16 `(center_x, center_y, width, height)` boxes and the shipped
gates' acceptance. It never calls the native SDK prepare/task/AF/display paths.

This requires GCC, NumPy and the local Git source. The normal direct-model
training/evaluation commands remain separate. Shipped-gate predictions alone
cannot establish a fair comparison at matched false-lock rates. No real-model
positive-control or camera-performance claim is made by the smoke fixtures.

The optional ISA check requires Zig, Capstone and Unicorn:

```sh
python tools/z7det/upstream_isa.py --repo /path/to/upstream-git-repo --zig /path/to/zig --out NEW_ISA_RESULT_DIR
```

It compiles the upstream division helper and compares execution on emulated
Cortex-A9 and Cortex-A15 models. This is a compatibility experiment, not a test
on a physical camera. Detailed findings and resource counts are in the
[upstream review](../../notes/subject-detection/UPSTREAM_V030_REVIEW.md).

### Bird comparison with our released model

```sh
python tools/z7det/spike.py --repo /path/to/upstream-git-repo \
  --test NATURAL_TEST --weights tools/z7det/models/bird_dropin.h --out NEW_SPIKE_DIR
```

Three arms consume identical 384×256 grayscale frames: our exact-integer direct
model across nine search positions; upstream's unchanged bird cascade; and
upstream proposals followed by our model in a native-scale 192×128 tile centered
on the proposal crop. The hybrid is an experimental crop adapter: our weights
cannot replace upstream's different 64×64 head network directly. It retains the
upstream body gate. All hybrid candidates are evaluated diagnostically, including
body-rejected frames; those candidates never bypass the body gate in predictions.
Extra diagnostic inference passes make this unsuitable for speed measurement.

Without `--selection`, released gates are preserved and the report is a pilot,
not a matched-false-lock comparison. With `--selection NATURAL_SELECTION
--target 0.1`, source disjointness is checked, gates are selected on negatives
only, then frozen for test. Direct/hybrid head gates are selected separately;
upstream head/small gates get one common offset with its body gate unchanged.
This calibration does not optimize recall or retrain any model. Reported selection
false locks document the achieved discrete operating point; test rates can differ.
Use audited, sufficiently large independent photo collections for conclusions.

Outputs retain all nine direct candidates, body/head/small scores, hybrid origin
and candidate, final decisions, scoring outcomes, source/weight/runner/pixel
hashes, and selection provenance when supplied. See the review for the small
initial pilot and its limitations. No camera firmware or released weights change.

The [larger exploratory spike](../../notes/subject-detection/BIRD_CASCADE_SPIKE.md)
ran all three arms on 186 frames. Its frozen source/label manifest and predictions
are in `review/larger-spike-*.json*`. Labels are provisional, not benchmark-approved.
Rows with `annotations_status: unlabeled` never count as positive/negative ground
truth; reports separately record accepted predictions over all frames. Unlabeled
selection rows are rejected. The scored subset has 46 positive and 45 negative
frames, plus two ignore-only frames.

`collect_inat.py CATALOG NEW_DOWNLOAD_DIR` verifies each photo's current CC0
license via the observation API before downloading; it saves API evidence,
checksums and failures. Existing source bytes can be rebuilt with
`spike_frames.py MANIFEST NEW_CORPUS --image-roots DOWNLOAD_DIR ...`; it checks raw
and normalized image hashes before preserving the frozen 384×256 label geometry.
The corpus remains development/review material: use new independent selection
and test photos for matched-false-lock comparisons.

### User-reviewed confidence experiment

`confidence_experiment.py NEW_RUN` prepares observer-grouped development splits,
trains three confidence-only seeds plus a low-learning-rate full-network control,
freezes validation/selection choices, and compares the internal holdout. It uses
the existing local natural-image corpus and records the user's eleven reviewed
localizations. It requires PyTorch and can run on CPU.

`train.py train ... --init HEADER --score-only` updates only the final score row,
freezing the feature extractor and coordinate/size rows. It disables weight decay
for the masked parameters. Score changes can still alter the winning cell/tile;
this does not promise identical final boxes. Candidate exports are checked for
unchanged frozen integer parameters before evaluation.

The [initial confidence experiment](../../notes/subject-detection/BIRD_CONFIDENCE_EXPERIMENT.md)
did not improve holdout correct locks and did not resolve the eleven examples.
Its data are small, exposed and provisionally labeled. Released models remain
unchanged; experimental candidate headers are not camera-validated releases.
