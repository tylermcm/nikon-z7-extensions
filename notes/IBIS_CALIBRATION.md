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

## Measuring sub-pixel shifts (December 3)

Three camera runs of step 1 showed the sensor moves repeat within about
1/16 px, but the camera's measurement and the PC's raw-plane measurement of
the same NEFs disagreed by up to 1 px. `tools/simulate_z7_pixel_align.py`
renders Bayer frames of one scene at exactly known shifts and runs both
methods on them (the camera's own code through `tools/z7_pixel_align_sim.c`).
Worst error over 41 shifts (16 series positions, x and y sweeps in 1/8 px):

| Scene | Camera method | PC method |
| --- | --- | --- |
| Real target with fine text, sharp | 0.56 px x, 5.4 px y (two wrong matches) | 0.66 px x, 0.79 px y |
| Same, smoothed (sigma 2 px) | 0.19 px x, 0.31 px y | 0.07 px x, 0.08 px y |
| Smooth noise, sigma 2 px | 0.06 px | 0.03 px |
| Smooth noise, sigma 4 px | 0.06 px | 0.07 px |

Detail finer than about 4 pixels per cycle aliases in each Bayer colour plane
(each samples every second pixel) and pulls both methods toward whole plane
samples. On smooth texture both are accurate to 1/16 px, which is the
camera's reporting step. The real soft-target run was noisy for a second
reason: most tiles had no texture, so their random results pulled the PC's
median off.

Calibration target: `tools/make_z7_calibration_target.py` writes three letter
sheets of smooth grey noise (sigma 0.25 mm, edges fading to white). Taped in
one row on a flat wall, shot square-on and in sharp focus with the row filling
the frame width, the smoothing is about 2.5 px on the sensor and the camera's
probe band (the middle 4% of the frame height) lies inside the sheets. Compare
with `compare_z7_pixel_cal.py ... --band 1900 3600` so the PC measures only
where the sheets are.

The sharp-scene result also matters for the merge itself: on fine repeating
detail the camera's alignment can lock onto a match several pixels away.

## Open questions

- The probe band covers only the middle of the frame. Calibration may need
  tiles across the whole frame to separate rotation from a shift.
- Measurement memory: holding probes for up to 33 frames, or measuring each
  frame as it is written.
- Whether 32-shot positions need their own corrections or reuse the 16-shot ones.

## Joint measurement (December 4)

`tools/joint_z7_pixel_cal.py` measures all frames of a series at once instead
of pair by pair. It fits one gray scene on a 0.5 px grid, seen by every frame
through the RGGB pattern at that frame's own offset, with a gain per color
channel and per frame (optionally per row band, for flicker), and alternates
between rebuilding the scene and re-fitting each frame's offset. Start: the
commanded positions. Each 240 px crop is measured separately; the spread
between crops is the error bar.

Simulated sharp UI text (no low-pass filter, RGGB, noise), known shifts:

| Test | Worst error |
| --- | --- |
| 32-shot positions, each off by up to ±0.3 px | 0.007 px |
| Same, very sharp lens | 0.010 px |
| x and y swept in 1/16 px steps | 0.002 px, no pull toward whole or half pixels |
| Gray text, softer | 0.003 px |
| 16-shot positions, started from the commands | 0.014 px |

The old pairwise methods miss the same kind of scene by 0.5-5 px.

On the two calibration runs on the PC it did **not** give usable positions:

| Run | Result |
| --- | --- |
| Run 2 (laptop screen, sharp) | Crops agree to about 0.03 px, but the fit is 4-15x worse than noise and the answer depends on the start (20 counts = 0.96 px from the commands, 1.76 px from phase correlation). Half counts land at 0.28 px (x) and 0.99 px (y): not physical. |
| Run 1 (soft label, ISO 3200, flicker) | Crops disagree by 0.2-0.7 px. |

The screen's RGB subpixels are color detail at the scale of the Bayer
pattern, which a one-pixel move also changes, so a gray-scene model cannot
tell them apart. What run 2 does show: **the moves repeat**. The same command
in the second 16-frame pass lands within 0.013 px (x) and 0.022 px (y) sd of
the first (worst 0.04 / 0.07 px), with a drift of about 0.01 px per minute.

So the half-pixel counts cannot be set from these photos; 20/18 and 10/9
stay. Next: one 32-shot run on the gray noise sheets (or a sharp
black-and-white print, not a screen), base ISO, steady light, then this tool
on 3-4 crops. Accept the result only if the crops agree within 1/32 px.
