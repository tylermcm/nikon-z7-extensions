# Subject detection: bird, people and animal head detectors

Status: **trained and tested on the PC, December 7, 2026. Not on the camera
yet.** No module runs these detectors on the original Z7 so far.

JKWTCN's Z7 II extensions added bird AF to the Z7 II with a very small
fixed-point neural network that finds bird heads in the camera's 384x256
face-detection frame (commit `4219f34`, MIT). Before porting it to the
original Z7, the question was whether the same tiny network can also find
**people** and **animals**. It can, and retraining it on more data also
makes it find birds better.

- **Weights:** [tools/z7det/models/](../tools/z7det/models/README.md), three
  headers in upstream's exact format, plus their data terms.
- **Tools:** [tools/z7det/](../tools/z7det/README.md), the training and test
  code.

## Results

These numbers come from held-out test frames, run through upstream's own
search-and-lock logic. Each number is the share of frames with a subject
where the first lock lands on that subject's head. **Higher is better.**

Every detector has a sensitivity setting, its gate. A lower gate finds more
subjects, but also locks onto things in empty scenes more often. So each
model is compared at the same rate of false locks on frames with no subject
in them: 2%, 5%, 10% or 20%.

| Subject | Model | 2% | 5% | 10% | 20% |
| --- | --- | --- | --- | --- | --- |
| Birds | **new** | **18.4%** | **25.7%** | **30.6%** | **37.3%** |
| Birds | upstream's bird model | 4.3% | 7.4% | 12.3% | 18.7% |
| People | **new** | **18.9%** | **23.5%** | **26.9%** | **31.5%** |
| People | upstream's bird model | 0.5% | 1.4% | 2.6% | 5.2% |
| Animals | **new** | **6.8%** | **10.3%** | **13.6%** | **17.3%** |
| Animals | upstream's bird model | 0.4% | 1.0% | 1.9% | 3.9% |

At the same false-lock rate, the new bird model finds the bird about 2.5
times as often as upstream's. People work about as well as birds. Animals
are weak: 54 species is a lot for a network this small.

**Why the numbers look low.** The test includes tiny, distant subjects. The
camera runs detection on a small 384x256 preview, not on the 45 MP photo, so
a far-off bird can be a few pixels across there. Each frame is also scored
on its own, as a single still. By head size, at 10% false locks:

| Head size in the 384x256 frame | 4-12 px | 12-24 px | 24-48 px | 48+ px |
| --- | --- | --- | --- | --- |
| Birds, new | 11% | 20% | 42% | 54% |
| Birds, upstream | 3% | 14% | 21% | 13% |
| People, new | 2% | 19% | 44% | 48% |
| Animals, new | 11% | 10% | 16% | 18% |

**Tracking.** Once a head is locked, the next tile is centered on it, and it
finds the same head again almost every time. For birds at 10% false locks,
28.8% of frames track correctly against 30.6% that lock correctly.

**Upstream at its own gate.** Upstream ships its bird model with a gate of
-513. On these test frames that gate locks onto a bird's head in 29.7% of
bird frames, but onto the wrong spot in 50.2%, and it locks onto something
in 72.7% of bird-free frames. Upstream's model presumably does much better
on real camera frames than on these. That is the domain gap described under
[Limits](#limits).

## Network size is the main limit

A wider network does better on every subject. These are from-scratch runs
without the second training round, so they likely have more to give:

| Network (multiply-adds per tile) | Subject | 2% | 5% | 10% | 20% |
| --- | --- | --- | --- | --- | --- |
| upstream size (3.6 M) | birds | 18.4% | 25.7% | 30.6% | 37.3% |
| 1.5x wide (6.9 M) | birds | 22.2% | 29.4% | 34.6% | 40.8% |
| 2x wide (11.2 M) | birds | 28.6% | 34.9% | 41.1% | 46.6% |
| upstream size (3.6 M) | people | 18.9% | 23.5% | 26.9% | 31.5% |
| 2x wide (11.2 M) | people | 20.4% | 28.4% | 33.7% | 37.7% |
| upstream size (3.6 M) | animals | 6.8% | 10.3% | 13.6% | 17.3% |
| 2x wide (11.2 M) | animals | 11.5% | 16.3% | 19.9% | 24.2% |

The wide networks need bigger buffers in upstream's C inference, and about 3
times the compute. The Z7 has one EXPEED 6 where the Z7 II has two, so the
detector has to be timed on the Z7 before choosing a size.

## How it was done

1. **An exact copy of upstream's detector.** `zdet.py` models upstream's
   integer arithmetic: the input features, int16 weights with 12 fractional
   bits, the rounding and clamps, both weight layouts and the pick rule.
   `check_exact.py` builds upstream's own C inference on a PC and checks it
   against the Python model and the GPU training model. For all three
   exported headers, every output cell and every pick matches.
2. **Training tiles.** Photos are turned 8-bit gray and scaled so a head is
   5 to 96 px across, at a random spot in a 192x128 tile, the detector's
   window on the face frame. Each photo is pasted over a random background
   crop. Negatives are made the same way, so the paste edges give nothing
   away. Training adds random gamma, contrast, brightness, blur, noise and
   mirroring.
3. **Training.** Quantization-aware: every forward pass rounds the weights
   and activations to upstream's integer grid, so the exported integers
   behave like the trained model. Loss: a heat-map focal loss on the score,
   plus offset and log-size terms.
4. **Camera replay.** `replay.py` runs upstream's live logic on whole
   384x256 frames. It cycles the 9 tile positions in upstream's order; the
   first pick over the gate locks, and the next tile is centered on it.
5. **A fair test.** Each final model was chosen on one set of frames and is
   reported on a second set with different crops and scales. None of the
   test photos were used in training.

| Subject | Head photos (train / test) | Head label | Negatives |
| --- | --- | --- | --- |
| Birds | CUB-200-2011, 5,994 / 5,794 | center and size from crown, forehead, eye, nape and throat points | COCO 2017 photos with no bird |
| People | COCO 2017 person keypoints, 51,235 / 2,107 | center from ear or face points; size from ear, eye, nose and shoulder spacing | COCO photos with no person |
| Animals | AP-10K, 7,023 / 995, plus Oxford-IIIT Pet cat and dog heads, 3,321 / 365 | center from the eyes, shifted toward the nose; size from eye and eye-nose spacing | COCO photos with no animal |

The bird head-size rule agrees with upstream's own size output (median ratio
0.97), so the box the camera draws keeps its meaning.

What helped: continuing training on freshly made tiles, and starting the
animal model from the people model. What didn't: starting from upstream's
bird weights. Training from scratch catches up within a few epochs.

Training ran on one V100 GPU. To repeat it, put the datasets under
`~/z7det/data/` (`cub/CUB_200_2011`, `coco/{train2017,val2017,annotations}`,
`ap10k/ap10k-pose`, `pets`), then run `gen.py`, `train.py`, `replay.py` and
`final.py` in that order; each takes `--help`.

## Limits

- **Not camera frames.** Everything was trained and tested on web photos
  made to look like the face frame. The real face frame is Nikon's
  live-view brightness image, which will differ in noise, sharpening and
  contrast. The gates must be tuned on the camera.
- **Not on the camera.** The original Z7 doesn't run these yet. Porting
  upstream's bird AF means finding the Z7's own face-frame buffer, AF hooks
  and display hooks; no Z7 II address carries over.
- **Speed unknown.** At upstream's size each tile costs 3.6 M multiply-adds,
  and upstream runs the detector every 65 ms, split across processor
  cores. It still has to be timed on the Z7.
- **The Z7 already has some of this.** Firmware 2.0 added eye detection for
  people, and firmware 3.0 added dog and cat face and eye detection in
  Auto-area AF. These models add birds, other animals, and heads that show
  no face (seen from behind or far away).
- **Data terms.** The bird and animal training data carry non-commercial
  terms, so the weights are for non-commercial research and educational use.
  See [tools/z7det/models/README.md](../tools/z7det/models/README.md).

## Next

1. Port upstream's bird AF plumbing to the Z7, found fresh in C 3.80.
2. A first camera build that records real face frames to the card: birds,
   people, animals and empty scenes. They will set the gates and show how
   big the domain gap is; they can also be used to fine-tune.
3. Time the detector on the Z7, then decide between upstream's size and a
   wider network.
4. Animals: narrow the target and add data, or leave dogs and cats to
   Nikon's own detection.
