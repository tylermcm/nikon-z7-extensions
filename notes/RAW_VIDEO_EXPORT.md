# RAW video export on the PC

`tools/z7_raw_video_export.py` turns the RAW recorder's files
(`Z7RF<log><n>.RAW`) into CinemaDNG sequences that line up with the
camera's own MP4. Each RAW file becomes one folder holding:

- one 16-bit DNG per frame of the movie's timeline;
- the MP4's sound for exactly those frames, as a WAV;
- a frame report (CSV) saying where every DNG came from.

Next to the folder it also writes a quick-look preview MP4 and a JSON file
with the export settings and checks.

## Running it

Copy the card to the PC first, then export every RAW file in the copy:

```
python tools/z7_raw_video_export.py --card <card copy> --out <folder> --compare
```

Card mode finds each RAW file's log (`Z7RVP<n>.DAT`). It pairs every clip
in the log with an MP4 by clip length and by the time between recording
starts. If no MP4 fits, or two fit equally well, it says so; export that
file on its own with `--movie`:

```
python tools/z7_raw_video_export.py Z7RF31.RAW --movie DSC_1234.MP4 --out <folder>
```

`--compare` puts the camera's MP4 beside the RAW frames in the preview.
The tool needs numpy, plus ffmpeg for anything that uses the movie
(`--ffmpeg PATH`, the `Z7_FFMPEG` variable, or ffmpeg on the PATH).

In DaVinci Resolve, add the `_CinemaDNG` folder to the media pool. It shows
up as one clip with its sound. Set the clip's RAW decode to "As shot".

## What it does with the frames

- **Timing.** The recorder writes the frames it can, not every frame. The
  log says when each written frame was seen and which of the 4 frame
  buffers it came from. That gives the exact number of movie frames
  between two written frames. A missing frame is filled with the previous
  written one (`--fill black` uses a black frame instead). The sequence
  therefore keeps the movie's frame count and stays in sync with the sound.
- **Untrusted frames.** Frames the log does not trust (TORN, LATE, ENDED,
  short write, write error, BYTES mismatch) are left out and filled the
  same way; `--keep-untrusted` uses them.
- **Start of the clip.** The first frame's place comes from a rule. With
  `--movie`, the tool also compares the pictures with the MP4 at -3 to +3
  frames and moves the clip when one offset clearly fits better. A still
  scene fits every offset about equally, so the tool reports "not
  decisive" and keeps the rule. `--offset N` sets it by hand.
- **Color.** RGGB at the frame origin, black 252, white 4095. The color
  matrix is Adobe's Nikon Z 7 matrix. As-shot white balance and exposure
  are set so that the picture's average color and brightness match the
  camera's own movie frame (`--wb gray`, `--neutral R G B` and
  `--baseline-ev` override this).
- **CinemaDNG tags.** Every DNG carries the movie's exact frame rate (for
  example 30000/1001), a timecode for its place on the movie's timeline,
  and a reel name.

## Checked so far (camera run 1 files, December 6)

- **RGGB.** Developed with RGGB, a RAW frame's colors match the camera's
  MP4 (correlation 0.82 and 0.86). The other three Bayer orders give
  negative correlation.
- **Color matrix.** LibRaw 0.22 reports the same nine matrix numbers for
  one of the owner's own Z7 NEFs. Adobe uses one matrix for the Z 7 and
  Z 7II, which share a sensor.
- **DNGs open in LibRaw** (an independent reader). It reads the right
  Bayer order, black and white levels, white balance and matrix. Its
  picture matches the camera's MP4 in color and brightness.
- **Card mode** paired clips 1-4 with DSC_9215-9218, which is correct.
- **WAV and preview.** Both files were written. The preview shows the RAW
  frames beside the camera's MP4.

## Not checked yet

- **DaVinci Resolve import.** Resolve is not installed on this PC.
- **First-frame timing.** Run 1's two RAW files hold 8 frames each, of a
  nearly still scene. The comparison with the MP4 cannot tell the offsets
  apart. The panning clip in camera run 2 (step 3) is the test.
- **Full 15-second files.** These are about 450 frames and 1.6 GB. Run 1's
  files stopped at frame 8.
- **Field of view.** On run 1's 30p clip, the MP4 showed a slightly
  different area than the RAW frame (shifted about 70 RAW pixels); the 24p clip
  did not. The cause is unknown. It does not affect the export.
