# Subject detector training-data quality audit

December 7, 2026. Code audit and source-document review; the training server,
raw datasets and historic generated samples were unavailable. This does not
measure the released models' annotation-error rate or revise their accuracy.

## Conclusion

Data quality is a credible bottleneck, but the available evidence does not
establish that it dominates network capacity. The larger network's gains are
real evidence for a capacity effect under the existing evaluation protocol;
they do not rule out label noise or a synthetic-to-camera domain gap. Before
another large run, fix silent label loss, define the head target consistently,
and establish an independent test on natural images.

## Findings at initial audit

The overflow finding below was subsequently fixed: generation allocates source-
record capacity and refuses overflow; mixed-capacity collections are padded when
loaded for training. Existing generated datasets still need regeneration.
See the [workflow instructions](../tools/z7det/README.md#data-quality-workflow).

| Finding | Evidence | Consequence / uncertainty |
| --- | --- | --- |
| Most head labels are derived, not directly annotated head boxes | `gen.py`: CUB keypoint spans; COCO ear/eye/nose/shoulder distances; AP-10K eye/nose/neck distances | These are heuristic targets. Pose and species can change their relationship to the actual head. Error frequency is unmeasured. |
| Animal sources use different size definitions | AP-10K uses the maximum of several landmark distances; Pets uses `0.8 * sqrt(box_width * box_height)` | One output is being trained against two geometric definitions. They need a visual calibration audit, especially across long-snouted and round-headed species. |
| The person generator needs facial landmarks for positive heads | `person_head()` returns an ignore box when none of the first five face keypoints are labeled | Rear-facing or occluded heads can be present without positive labels. This dataset path does not establish strong rear-head coverage. |
| Labeled-but-occluded points are included for people and animals | `kp[..., visibility] > 0` in both adapters | COCO-style visibility distinguishes unlabeled, labeled/occluded and visible points. Using occluded labels is not inherently wrong, but needs a deliberate policy and an ablation. |
| Labels and ignore regions silently truncate at eight each | `K=8`; worker writes `H[:K]`, `I[:K]` without overflow handling | Confirmed behavior: a nine-head synthetic fixture retained eight heads and zero overflow ignores. The omitted head can be penalized as background; the frequency in real data is unknown. More crowded data would increase this risk. |
| Class-absence annotations define the negative pool | `negative_paths()` removes COCO images annotated with the target category IDs | “No annotation” is not proof of absence. The animal exclusion list covers COCO bird/cat/dog/horse/sheep/cow/elephant/bear/zebra/giraffe, not all 54 AP-10K species. Potential false negatives need human review or a broader proposal model. |
| Synthetic positives and negatives have different size sampling | Positives target log-uniform head side 5–96 px; negatives scale entire source images by 0.12–1.5 | Pasting both classes helps control a shortcut, but does not prove scene geometry, scale or boundary statistics match. Compare against natural-image evaluation. |
| Whole-frame evaluation uses the same compositor | `--frame` changes the canvas to 384×256; it still calls `make_positive()` / `make_negative()` | A whole-frame test is not automatically a natural-camera test. Photo-disjoint data still shares rendering assumptions with training. |
| Geometry sets a limit on small-head scoring | Replay counts a pick correct within `max(4, side/2)` pixels of the estimated center | For a 4–8 px head, tolerance is as large as half to all its width. Small-head results need manual examples and consistent targets; hit rate is not eye-focus accuracy. |

The prior review added source-photo partitions and overlap checks. That addresses
one evaluation failure mode; it does not correct labels, remove duplicate image
content, establish historical split independence or fix compositor bias.

## What the dataset sources actually offer

**AP-10K** is a body-pose dataset: its official repository specifies 10,015
images, 54 species and 17 landmarks including eyes, nose and neck. It does not
supply our chosen square head target. The current generator reads an intermediate
YOLO-style `ap10k-pose` conversion, while the official annotations are COCO-style
JSON. Before training, verify conversion provenance, coordinate normalization,
keypoint order, visibility and the original split IDs. The eye/nose/neck order in
our code agrees with the published schema; this audit did not find evidence of
a swapped-keypoint bug.

**COCO people** also provide pose landmarks, from which this code estimates a
head. More pose annotations alone will not resolve disagreement about what the
head box should contain. Keep uncertain instances as ignores or lower-confidence
targets rather than forcing every landmark configuration into a confident box.

**SCUT-HEAD** is worth evaluating for people because it supplies direct head
boxes: the authors report 4,405 images and 111,251 heads. Part A is classroom
surveillance; Part B is web imagery. Its annotation policy includes occluded
parts of the head, so it still needs alignment with our chosen target. It is
research-only according to the authors, and classroom imagery has a domain
gap of its own. Split by source/scene when possible. Fix the eight-label limit
before importing it; do not treat the head count as 111,251 independent scenes.

**APT-36K** is a useful candidate for animal motion and tracking tests: the
official repository describes 2,400 video clips, 15 sampled frames per clip,
30 species, and 17 body keypoints. It adds temporal variation, not directly
drawn head boxes. Keep entire clips together when splitting and inspect related
AP-10K images for duplicates. The repository's MIT statement alone should not
be interpreted as clearing every source video's rights.

**Animal-Pose** is a narrower candidate for dogs, cats, sheep, cows and horses.
MMPose documents the five-category VOC-based data and a separate 1,000-image
test set. It could support a focused animal baseline, but it is another pose
source, not a turnkey solution to head-box consistency.

## Recommended experiment order

1. **Write one target specification.** Decide whether the pick should mark a
   visible eye, a visible head center or the center of an inferred whole head.
   Define the square size, beak/snout treatment, truncation and occlusion rules.
   Preserve upstream output compatibility, but do not assume matching its
   predicted size is independent validation of annotation quality.
2. **Audit a few hundred source images before training.** Stratify by source,
   species, frontal/profile/rear pose, occlusion, head size and number of heads.
   Draw derived targets on the original image and on its final 384×256 frame.
   Record center/size errors, missed subjects, false negatives, dropped labels
   and invalid coordinates. Use a manually checked gold subset to judge any
   automatic relabeling. Do not report this audit as completed yet.
3. **Fix deterministic label loss and audit conversion.** Preserve every valid
   target or ignore it explicitly; never silently train on truncated labels.
   Compare the server's AP-10K conversion against official JSON by image and
   instance ID. Log sample rejection and overflow counts.
4. **Build a natural-image holdout.** Use complete, photo-disjoint source scenes
   at 384×256 with documented crop/resize handling. Avoid synthetic compositing
   for this test. Keep a separate synthetic stress test. Later add genuine Z7
   face frames; a resize of an RGB web photo is not a validated sensor model.
5. **Run controlled comparisons on the V100.** Hold the network, optimizer,
   data budget, splits and operating-point calibration fixed. Compare current
   heuristic labels against curated/consistent labels; then test additional
   direct-head data and mined hard negatives separately. Use several seeds.
   Fit gates on selection data and report the frozen gate on the untouched test.
6. **Only then compare capacity or distillation.** This makes it possible to
   tell whether a wider teacher helps because it has more capacity or because
   the training targets and evaluation have changed. Pseudo-labels should
   supplement audited examples, not become their own ground truth.

For birds, prioritize checking CUB-derived head geometry and natural/camera
background negatives before importing a large species-classification corpus.
Image-level species labels and whole-bird boxes do not directly supervise heads.
For animals, report per-species/group performance and macro averages alongside
the pooled result; a better pooled score can hide a failure on a target species.

## Sources consulted

- [Local generator](../tools/z7det/gen.py), [training loss](../tools/z7det/train.py),
  [replay](../tools/z7det/replay.py), and
  [release research note](SUBJECT_DETECTOR.md).
- [AP-10K official repository](https://github.com/AlexTheBad/AP-10K): dataset
  description, landmark table, annotation layout and license statement.
- [MMPose AP-10K dataset implementation](https://github.com/open-mmlab/mmpose/blob/main/mmpose/datasets/datasets/animal/ap10k_dataset.py)
  and [dataset schema](https://github.com/open-mmlab/mmpose/blob/main/configs/_base_/datasets/ap10k.py).
- [SCUT-HEAD authors' repository](https://github.com/HCIILAB/SCUT-HEAD-Dataset-Release):
  annotation policy, counts, splits and research-use restriction.
- [APT-36K official repository](https://github.com/pandorgan/APT-36K): temporal
  sampling, landmark coverage and species count.
- [MMPose animal dataset documentation](https://github.com/open-mmlab/mmpose/blob/main/docs/en/dataset_zoo/2d_animal_keypoint.md):
  Animal-Pose composition and preparation.

Only public documentation and code were retrieved. Direct requests to the CUB,
Oxford Pets and CrowdHuman websites were denied by the current network route;
their current pages and terms were not independently reverified here. No new
dataset was downloaded or added to training.
