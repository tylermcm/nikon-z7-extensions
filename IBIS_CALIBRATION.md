# Pixel-shift sensor calibration on the original Z7

Plan written December 3, 2026. Nothing in this plan is built yet.

## Why

Pixel shift moves the sensor with stabilization (VR) commands. The camera
turns a command count into a physical move, and the counts for one pixel
differ from body to body. If a move lands off target, the merged image shows
color fringes on edges. Four-shot merges tolerate small errors because the
in-camera merge measures each frame and corrects for it. 16- and 32-shot
series rely on half-pixel moves, which have to land within about an eighth of
a pixel to add detail.

Upstream added automatic calibration for the Z7 II in preview.53
([their guide](https://github.com/JKWTCN/z7ii-extensions/blob/86c6a37/docs/IBIS-calibration.md)).
The design here is our own for the Z7 C 3.80. No Z7 II command values are used.

## What we already know on this Z7

From [PIXEL_SHIFT_RESEARCH.md](PIXEL_SHIFT_RESEARCH.md), all measured on the camera:

- The move command is the 10-byte `0xF1F1` payload with signed 16-bit x and y.
- One pixel is about **20 counts in x** and **18 counts in y**. This was
  measured by hand from NEFs on the PC.
- Moves are linear over several pixels. Upward y moves from 0 fall about
  0.3 px short. Approaching every target from 36 counts above removes this.
- The body settles for about 5 s after the release, so the series waits 7 s.
- The four-shot set lands within about 0.15 px of each target.
- The half-pixel steps for 16/32 shots (10 and 9 counts) have never been
  tried on the camera.
- The in-camera merge (`pixel_merge_core.h`) already measures each frame
  against the first one, with a 36-tile probe band, a ±6 px search and
  1/16 px precision. It matched the PC measurement byte for byte on Nov 28.

So the camera can already measure where a frame landed. Calibration adds a
loop: move, shoot, measure, correct the command, and check again.

## Design

**Calibration run.** Use a tripod and a flat, detailed target. One full press
starts it. A round shoots the current shot count's positions in the normal
order, then a closing frame back at the center to measure drift. After each
round the camera:

1. measures every frame against the first with the merge's alignment pass;
2. removes the drift, interpolated between the first and closing center frames;
3. compares each frame with its target and fits new x and y counts per pixel,
   plus a separate half-pixel correction for 16/32 shots;
4. runs another round with the new values.

It stops after at most four rounds. A profile is saved only when every frame
in one round lands within **0.125 px on both axes** and the drift check is
usable. Each shot count (4, 8, 16, 32) gets its own profile.

**Files on the card.** A small profile file per shot count, plus a CSV log
for every round: shot, target, command, measured x/y, error, and the round's
result. Originals stay in `DCIM`.

**Using a profile.** A regular series loads its shot count's profile when one
exists and uses the hand-measured 20/18 otherwise.

**Menu.** Add Shift calibration to the Pixel shift menu, with Calibrate and a
status value (none, saved, failed). Values must fit the "Card" width.

## Steps

1. **Measure-only round, then a camera trial.** One calibration round at
   today's 20/18 and 10/9 values, measured in camera and logged to CSV. No
   corrections. Check the camera's numbers against
   `tools/measure_z7_raw_shift.py` on the same NEFs. This is also the first
   camera test of the 16-shot half-pixel positions.
2. **The correction loop and profile save** (offline gates, then a camera trial).
3. **Regular series use the profile**, then a before/after 16-shot comparison.
4. **Menu entry and status.**

This is groundwork for the next item on the list: 8/16/32-shot in-camera
merging with JPEG, NEFX and DNG output.

## Open questions

- The probe band covers only the middle of the frame. Calibration may need
  tiles across the whole frame to separate rotation from a shift.
- Measurement memory: holding probes for up to 33 frames, or measuring each
  frame as it is written.
- Whether 32-shot positions need their own corrections or reuse the 16-shot ones.
