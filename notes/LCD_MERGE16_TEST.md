# 16-shot in-camera merge test

Build `--merge16`. It is the keep-awake build `973353b4` plus 16-shot merges.
Experimental; not yet tested on the camera.

## What it adds

- A 16-shot pixel-shift group can be merged in the camera into a 2x image:
  `PS_nnnn.TIF` and `PS_nnnn.DNG`, 16512 x 11008 pixels, about 1.09 GB each.
- 16-shot merges make no JPG or NEFX yet.
- 4- and 8-shot merges are unchanged: TIF, DNG, JPG and NEFX.
- Before any group is shot, the merge row reads "No 4/8/16 group yet".
- Frame positions come from the series' planned positions, plus the drift
  measured across all frames. Single-frame measurements aren't trusted for
  half-pixel moves.

## Before you start

- At least 4 GB free on the card: 16 NEFs are about 1.4 GB, and the two
  outputs are about 2.2 GB.
- A full battery. The merge takes about 9-11 minutes.

## Steps

1. Use a tripod and steady light, with no LED or fluorescent flicker. Set ISO
   64-500 and 1/8 s or slower.
2. Aim square-on at a flat black-and-white print, such as a book page or
   printed text, filling the frame. Focus sharply. The same 16 frames also
   serve as calibration data.
3. Set **Pixel shift shooting > Number of shots** to **16**. Shoot one group,
   and don't touch the camera while it shoots.
4. The merge row shows the group (`DSC_aaaa-bbbb`) and `Rdy`. Start
   **In-camera merge** and touch nothing. Note the start time.
5. **Pass:**
   - the status counts up to `OK` in about 9-11 minutes;
   - the screen stays on the whole time;
   - the card root has `PS_nnnn.TIF` and `PS_nnnn.DNG`, and no
     `PS_nnnn*.TMP`.
6. If the status shows an error, note it:

   | Code | Meaning |
   | --- | --- |
   | E21 | Frames misplaced (flicker or a moved tripod) |
   | E20 | Moved more than 6 px |
   | E14 | Out of memory |
   | E11 | Read error |
   | E13 | Write error (card full?) |
   | E16 | A rename was refused; the complete `.TMP` stays |

7. Optional: merge an 8-shot group once to confirm it still works.

## After

Copy the 16 NEFs, both outputs and `Z7PSM.DAT` to the PC. Then:
- compares the camera's TIF and DNG with the PC merge of the same NEFs;
- measures where the half steps landed. They need to land within about
  1/16 px for the 2x image to beat 4 shots on sharp detail.

## Undo

`.private/restore-after-lcd-merge16-01.py` puts the everyday module
`8dcee0e0` back. It deletes nothing.
