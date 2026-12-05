# 16-shot merge with automatic placement test

Build `--merge16-lk`. It is the 16-shot merge build `276f0f00` plus automatic
placement. Module SHA-256:
`5ffe3a57a31a59682e055f3f2cc9c21df09af8251d772cb44166e76334038e3f`.
Experimental; not yet tested on the camera. It can stand in for `--merge16`
in the printed-page test: on a print it measures, otherwise it merges the
same way.

## What it adds

- During a 16-shot merge, the camera measures where each frame actually
  landed. It uses twelve small windows across the middle of the frame and
  needs a flat black-and-white subject. On a simulated printed page it is
  within about 1/500 px.
- When at least 8 of the 15 moved frames measure cleanly, every frame is
  placed where it landed, to the merge's 1/16 px step. A frame that didn't
  measure cleanly gets its planned position plus the typical offset.
- Otherwise (color or blank subjects, a moved tripod), the merge uses the
  planned positions plus drift, exactly as `--merge16`.
- Each 16-shot merge writes `PSL_nnnn.CSV` on the card root, a small text
  file. Per frame it lists the planned and measured positions, each window's
  result and the position the merge used. Positions are in 1/4096 px.
- 4- and 8-shot merges are unchanged.

## Before you start

- At least 4 GB free on the card, and a full battery, as for `--merge16`.
- The measurement adds a short step before the merge. Note the total time.

## Steps

1. Use a tripod and steady light, with no LED or fluorescent flicker. Set ISO
   64-500 and 1/8 s or slower.
2. Aim square-on at a flat black-and-white print, such as a book page or
   printed text, filling the frame. Focus sharply.
3. Set **Pixel shift shooting > Number of shots** to **16**. Shoot one group,
   and don't touch the camera while it shoots.
4. Start **In-camera merge** and touch nothing. Note the start time.
5. **Pass:**
   - the status counts up to `OK`;
   - the screen stays on the whole time;
   - the card root has `PS_nnnn.TIF`, `PS_nnnn.DNG` and `PSL_nnnn.CSV`, and
     no `PS_nnnn*.TMP`.
6. If the status shows an error, note it. The codes are those of
   `LCD_MERGE16_TEST.md` (E21, E20, E14, E11, E13, E16).
7. Optional: open `PSL_nnnn.CSV`. On a print, its last line should read
   `counted 15 of 15, measurement used 1`, or close to that.

## After

Copy the 16 NEFs, both outputs, `PSL_nnnn.CSV` and `Z7PSM.DAT` to the PC.
Then:
- the PC harness measures the same NEFs and must match the CSV exactly;
- the camera's 2x image is compared with a PC merge on the planned
  positions. Measured placement should be sharper where half steps landed
  off.

## Checked offline

- Synthetic printed page (`tools/test_z7_pixel_merge16_lk.py`, 17 checks):
  every frame within 8/4096 px of its true position. Brightness steps of
  10% are fine; blank windows, a frame of a different page and too few
  matching frames are refused as designed.
- This exact module in the emulator (`tools/audit_z7_merge16_lk.py`, 22
  checks): the measurement equals the PC harness on a print, blank paper,
  refused memory and real camera NEFs. Every file is closed and all memory
  freed. The CSV matches the measurement.
- On real camera NEFs of an LCD screen (not a neutral print), only 2 of 15
  frames counted, so the merge kept its earlier plan.
- 22 earlier builds rebuild byte-identically.

Not checked: speed on the camera, a real print, and image quality with
measured placement.

## Undo

`.private/restore-after-lcd-merge16-lk-01.py` copies the logs and every
`PSL_*.CSV`, then puts the everyday module `8dcee0e0` back. It deletes
nothing.
