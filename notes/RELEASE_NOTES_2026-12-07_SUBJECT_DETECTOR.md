# Subject detection for birds, people and animals: first models

**December 7, 2026. Source update; no firmware or module binary is
distributed.** Read the [risk notice](../RISK_NOTICE.md) before trying anything.

The original Z7 can't find birds, and in its stock firmware it finds people
and animals only by their faces and eyes. This release is the first step
towards subject detection for AF on the original Z7. It has three trained
head detectors, for **birds**, **people** and **animals**, and the tools
that trained and tested them.

The detectors use the exact format of the bird AF detector in
[JKWTCN's Z7 II extensions](https://github.com/JKWTCN/z7ii-extensions): a
very small fixed-point neural network that looks for heads in the camera's
small face-detection image. That network had only been trained for birds.
Retrained here, it finds people too, and it finds birds about 2.5 times as
often as before, at the same rate of false locks.

*Not on the camera yet. No module runs these detectors on the original Z7
so far, and they have never seen a real frame from a camera. Everything
below was measured on a PC. See [Limits](#limits).*

## Results

Each number is the share of test frames with a subject where the camera's
search logic first locks onto that subject's head. **Higher is better.**
Every model is held to the same false-lock rate, 10% here: on frames with no
subject in them, it locks onto something 10% of the time.

| Subject | New model | Upstream's bird model | A 2x wider network |
| --- | --- | --- | --- |
| Birds | **30.6%** | 12.3% | 41.1% |
| People | **26.9%** | 2.6% | 33.7% |
| Animals | **13.6%** (weak) | 1.9% | 19.9% |

The test includes heads only a few pixels across, because the camera
detects on a 384x256 preview, not on the 45 MP photo. Close subjects do
much better: birds with heads of 48 px or more are found 54% of the time on
a single frame, people 48%. A wider network helps every subject, but costs
about 3 times the compute. That trade has to be timed on the Z7.

[SUBJECT_DETECTOR.md](SUBJECT_DETECTOR.md) has the full results at 2% to
20% false locks, results by head size, how the models were trained and
tested, and what comes next.

## What's included

- **Weights**, in [tools/z7det/models/](../tools/z7det/models/README.md):
  - `bird_dropin.h`, `person_dropin.h`, `animal_dropin.h` each replace
    upstream's `bird_direct_weights.h` as is.
  - `bird_direct.h`, `person_direct.h`, `animal_direct.h` hold the same
    weights under their own names, so more than one model can go in a
    build.

  Built with upstream's own C inference on a PC, every header matches the
  Python model exactly, in every output cell and every pick.
- **Training and test tools**, in [tools/z7det/](../tools/z7det/README.md):
  an exact integer model of upstream's detector, tile generation from public
  datasets, quantization-aware training, a replay of upstream's search and
  lock logic on whole frames, model export, and the C exactness check.

**Data terms.** The bird and animal models were trained on datasets with
non-commercial terms (CUB-200-2011, and AP-10K as described by MMPose), so
all three headers are offered for non-commercial research and educational
use only. The datasets and their terms are listed in the
[weights README](../tools/z7det/models/README.md#training-data-and-terms).

## Also in this release

**Research only, not for everyday use.** These builds were made and
camera-run on the owner's Z7 in the days since the last release:

- **RAW video, step 1** (`--raw-probe`): a measurement build that records
  no RAW video. It ran on the camera twice. The module wrote to the card at
  about 208 MB/s sustained, which is enough for 1080p at 30p but not for 4K
  at 30p. It also found where the sensor's raw frames are while recording,
  and saved small raw crops that came out as real images.
  [RAW_VIDEO_PROBE_TEST.md](RAW_VIDEO_PROBE_TEST.md)
- **RAW video, step 2** (`--raw-rec`): writes uncompressed 12-bit RAW
  frames to the card next to Nikon's own 1080p movie. Its first camera run
  wrote clean frames that matched the sensor, but each RAW file stopped
  after 8 frames. The fix, RAW recorder 2, hasn't run on the camera yet.
  [RAW_VIDEO_REC_TEST.md](RAW_VIDEO_REC_TEST.md)
- **RAW movie recording switch** (`--raw-menu`): an OFF/ON row in the
  Movie shooting menu, right after Movie file type, for the RAW recorder.
  Checked in the emulator; not yet run on the camera.
  [RAW_MOVIE_MENU_TEST.md](RAW_MOVIE_MENU_TEST.md)
- **RAW video export** (`tools/z7_raw_video_export.py`): turns the RAW
  files into CinemaDNG folders lined up with the camera's MP4, with its
  sound. Checked on the first run's files. [RAW_VIDEO_EXPORT.md](RAW_VIDEO_EXPORT.md)
- **Stabilizer chip write test** (`--vr-write`): changed one value in the
  stabilizer (VR) chip's working memory for about 30 seconds and put it
  back. It passed on the camera: only that one value changed, it held, the
  undo restored it, and after a power-off the chip had Nikon's value again.
  It tests whether a safe write is possible, not whether a new value helps. [VR_WRITE_TEST.md](VR_WRITE_TEST.md)
- **Stabilizer motion log** (`--vr-motion`): saves the camera's own record
  of where the stabilized sensor is, 125 times a second, to the card.
  [VR_MOTION_LOG.md](VR_MOTION_LOG.md)

## Limits

- **Subject detection isn't on the camera.** Porting it means finding the
  original Z7's own face-detection image, AF hooks and display hooks in
  C 3.80. No Z7 II address or value carries over.
- **Web photos, not camera frames.** The models were trained and tested on
  web photos made to look like the camera's face-detection image. Real
  frames will differ in noise, sharpening and contrast. The gate in each
  header, the sensitivity setting, must be tuned on the camera.
- **Speed unknown.** Upstream runs its detector every 65 ms. The Z7 has one
  EXPEED 6 where the Z7 II has two, so even the current size needs timing.
- **Animals are weak.** 54 species is a lot for a network this small.
- **The research builds above** are single-camera experiments. The RAW
  recorder writes large files while Nikon records; use a card with nothing
  important on it.
- **No binaries.** No stock or modified Nikon firmware and no module files
  are distributed. Running a module needs the module host on the camera. A
  failed or incorrect flash can brick a camera. Read the
  [risk notice](../RISK_NOTICE.md).

The detector format and the bird AF idea come from
[JKWTCN's Z7 II extensions](https://github.com/JKWTCN/z7ii-extensions)
(MIT). Training data: CUB-200-2011, COCO 2017, AP-10K and Oxford-IIIT Pet.
See [CREDITS.md](../CREDITS.md).
