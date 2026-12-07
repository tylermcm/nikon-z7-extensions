# Trained subject-detector weights

Three head detectors (birds, people, animals) in the exact fixed-point format
of the bird AF detector in
[JKWTCN's Z7 II extensions](https://github.com/JKWTCN/z7ii-extensions)
(commit `4219f34`, MIT). Each is the same small network as upstream's:
about 5,600 int16 weights, 3.6 M multiply-adds per 192x128 tile of the
camera's 384x256 face frame. Training and test results are in
[notes/SUBJECT_DETECTOR.md](../../../notes/SUBJECT_DETECTOR.md).

**None of these has run on a camera.** They were trained and tested on web
photos made to look like the camera's face frame. See the limits below.

| Subject | Drop-in header | Own-name header | Gate in the header | Stricter gate (2% false locks) |
| --- | --- | --- | --- | --- |
| Birds | `bird_dropin.h` | `bird_direct.h` | -250 | 88 |
| People | `person_dropin.h` | `person_direct.h` | -458 | -143 |
| Animals | `animal_dropin.h` | `animal_direct.h` | -316 | -146 |

- **`<subject>_dropin.h`** replaces upstream's `bird_direct_weights.h` as is:
  the same array names and the same `BIRD_DIRECT_GATE` enum.
- **`<subject>_direct.h`** holds the same weights under their own names
  (`person_direct_layers`, `PERSON_DIRECT_GATE`, ...), so more than one model
  can be linked into a build. Upstream's inference reads one layer table
  (`l=bird_direct_layers` in `bird_fixed_infer.h`); to switch models, point
  it at another table.

**Exact.** Built with upstream's own C inference on a PC, each header gives
the same value as the Python integer model in every output cell, and the same
picks. The training model's GPU version agrees too.

**Gates.** Each header's gate gives about 10% false locks on subject-free
test frames. Raise it to be stricter; the last column gives about 2%. Real
camera frames differ from these test frames, so the gate has to be tuned on
the camera.

## Training data and terms

The weights contain no images, but they were learned from these datasets:

| Model | Datasets | Terms as published |
| --- | --- | --- |
| Birds | [CUB-200-2011](https://www.vision.caltech.edu/datasets/cub_200_2011/) (heads); COCO 2017 photos without birds (negatives) | CUB: images for non-commercial research and educational use |
| People | [COCO 2017](https://cocodataset.org/#termsofuse) person keypoints (heads); COCO 2017 photos without people (negatives) | COCO: annotations CC BY 4.0; images under the Flickr terms of use |
| Animals | [AP-10K](https://github.com/AlexTheBad/AP-10K) (54 mammal species), [Oxford-IIIT Pet](https://www.robots.ox.ac.uk/~vgg/data/pets/) head boxes; COCO 2017 photos without animals (negatives) | AP-10K: CC BY 4.0 in its repository, but [MMPose's docs](https://github.com/open-mmlab/mmpose/blob/0.x/docs/en/tasks/2d_animal_keypoint.md) call it non-commercial; Oxford-IIIT Pet: CC BY-SA 4.0 |

Because two of the datasets carry non-commercial terms, **all three headers
are offered for non-commercial research and educational use only.** This is
a summary of the published terms, not legal advice; check them yourself
before other uses.

Dataset credits:

- C. Wah, S. Branson, P. Welinder, P. Perona, S. Belongie. *The Caltech-UCSD
  Birds-200-2011 Dataset.* Caltech technical report CNS-TR-2011-001, 2011.
- T.-Y. Lin et al. *Microsoft COCO: Common Objects in Context.* ECCV 2014.
- H. Yu et al. *AP-10K: A Benchmark for Animal Pose Estimation in the Wild.*
  NeurIPS 2021 Datasets and Benchmarks Track.
- O. M. Parkhi, A. Vedaldi, A. Zisserman, C. V. Jawahar. *Cats and Dogs.*
  CVPR 2012.
