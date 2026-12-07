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

Datasets go under `~/z7det/data/` (`cub/CUB_200_2011`, `coco/{train2017,val2017,annotations}`,
`ap10k/ap10k-pose`, `pets`). Each script takes `--help`.

Trained weights are in [models/](models/README.md), with the training data terms (non-commercial
research and educational use). Results and method: [notes/SUBJECT_DETECTOR.md](../../notes/SUBJECT_DETECTOR.md).
