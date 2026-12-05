# 16-shot merge with automatic placement, 1/8 px test

Build `--merge16-lk2`. It is `--merge16-lk` (`5ffe3a57`) with one change: a
frame counts when its measurement windows agree within 1/8 px instead of
1/16 px. Module SHA-256:
`aef3ba1d53e59d22bb76d4eaa76311db7e2843691ffcd955ae1de0ab0a99a7ea`.
Experimental.

## Why

On the camera, `5ffe3a57` merged a 16-shot book page (DSC_9125-9140) in
589 s. Its `PSL_9125.CSV` matched the PC harness exactly. The frames had
drifted up to 0.25 px sideways and 0.13 px down from their planned
positions; the camera's own calibration measure saw the same drift. But
only 6 of 15 frames counted, so the merge kept the planned positions.

The windows on text didn't agree within 1/16 px. One window had little
texture, and the rest differed by about 0.1 px from left to right, as if
the page or lens moved slightly toward or away from the camera. At 1/8 px
all 15 frames count and the merge uses where they landed.

## Steps

1. Same setup as before: tripod, steady light, a flat page square-on,
   **Number of shots** 16. Shoot one group and don't touch the camera.
2. After the group, the camera measures it by itself: the merge row counts
   up and shows `OK`. That is not the merge.
3. Then start **In-camera merge** and touch nothing. It takes about 10
   minutes.
4. **Pass:** the card root has `PS_nnnn.TIF`, `PS_nnnn.DNG` and
   `PSL_nnnn.CSV`, and no `PS_nnnn*.TMP`. The CSV's last line starts
   `# z7 16-shot automatic placement v2 (agree 512)` and, on a page, should
   say `measurement used 1`.

## Checked offline

- PC harness at 1/8 px: the book group counts 15 of 15 and is used. The
  pink-lit medicine box group (DSC_9109-9124) still counts 0 of 15 and is
  refused.
- Synthetic printed page (`tools/test_z7_pixel_merge16_lk.py --agree 512`):
  17 checks pass, the same as at 1/16 px.
- This exact module in the emulator (`tools/audit_z7_merge16_lk.py`, 22
  checks): equals the PC harness on a print, blank paper, refused memory and
  real camera NEFs; every file closed and all memory freed.
- On the earlier LCD-screen NEFs (DSC_8970-8985), 10 of 15 now count, so
  the measured positions would be used there. The pattern looks real: all
  frames about 0.25 px lower than planned, and the 1.5 px columns about
  0.2 px short.
- 23 earlier builds, `5ffe3a57` included, rebuild byte-identically.

Not checked: image quality with measured placement versus planned.

## Undo

`.private/restore-after-lcd-merge16-lk2-01.py` copies the logs and every
`PSL_*.CSV`, then puts the everyday module `8dcee0e0` back. It deletes
nothing.
