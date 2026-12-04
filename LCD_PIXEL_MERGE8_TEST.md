# Eight-shot in-camera merge

December 3, 2026. Merge item 3 (part one), after [LCD_PIXEL_MERGE3_TEST.md](LCD_PIXEL_MERGE3_TEST.md).

| | |
| --- | --- |
| Build | `--pixel-merge8`, `.private/builds/20261203-pixel-merge8-01` |
| Module | 62,440 bytes, SHA-256 `d16a3ef07f0d93ed259ff48bff1dd6543c04cc4811f5084176fd185cd5bcc58b` |
| Source | `lcd_pixel_merge8_checkpoint.c`, `pixel_merge_job.h`, `pixel_merge_core.h`, `pixel_merge_dng.h` |
| Base | The merge3 build (calibration step 1, TIF and DNG through temporary files). |

## What changes

In-camera merge now also takes an 8-shot group. Eight shots visit the four
Bayer corners twice. Every frame is measured against the first and placed on
its own plan, and the merge averages the two four-frame sets: each output pixel
gets two red, four green and two blue samples instead of one, two and one. The
image size is the same (8256 x 5504), with less noise. Each set has to cover
all four Bayer positions, or the merge stops with E21 as before.

The group record on the card (`Z7PSM.DAT`) is now version 3, with the shot
count and up to eight files. Version 1 and 2 records still load. 4-shot merges
are unchanged.

All of it is behind `Z7_PIXEL_MERGE8`. The earlier builds rebuild byte for
byte. In this build the TIF and DNG header writers are kept out of line, which
takes the merge's stack frame from 528 to 168 bytes (the deepest path is now
the DNG header writer, 404 bytes, which calls no camera functions).

## Checks run

- PC harness (`tools/z7_pixel_merge_host.c`, built with and without
  `-DZ7_PIXEL_MERGE8`) on the camera-verified group DSC_8966-8969:
  - the 8-shot code given four frames writes the same TIF and DNG as the
    4-shot code, byte for byte;
  - without alignment, the 8-shot DNG of DSC_8966-8973 is exactly the mean of
    the two 4-shot DNGs;
  - the same four frames given twice measure the same plans again and give the
    4-shot DNG byte for byte; the TIF keeps the half level the 4-shot path
    rounds off (mean error against an exact float reference 11.9 vs 13.9).
- Emulator, `audit_z7_pixel_nikon.py --only merge-tmp` on this build: the same 9
  checks as merge3 pass (4-shot group recorded, temporary names, PC bands,
  failure cleanup, renames, E16 cases).
- Rebuilds: de08429d, d4966745, 56151c72, 9174c2bc and 0948df9e are
  byte-identical.

Not checked off the camera: a real 8-shot group. DSC_8970-8973 (the start of
the 32-shot calibration run) sit about 5 px from DSC_8966-8969, so those two
sets do not form a group (E21).

## Camera steps

1. Tripod, steady light, 1/8 s or slower.
2. Custom Setting c3 Power off delay, Menus: 10 minutes. The merge takes a few
   minutes.
3. Pixel shift shooting, Number of shots: 8. Shoot one group.
4. In-camera merge. It should end with OK and `PS_nnnn.TIF` and `PS_nnnn.DNG`
   on the card root, and no `.TMP` files.
5. Merge the same group a second time. It should end the same way and replace
   both files (the temporary-file check from merge3).

## Camera run, December 3 (DSC_9085-9092)

One 8-shot group from a tripod at 1/6 s, f/4, ISO 500, then In-camera merge:
OK in 240 s. The card root held `PS_9085.TIF` and `PS_9085.DNG` and no `.TMP`
files, and `Z7PSM.DAT` was a version 3 record with all eight files.

- Both files are byte-for-byte equal to the PC harness merge of the same eight
  NEFs. The second set measured within about 1/4 px of the first (plans in
  `.private/research/20261203-merge8/camera-9085/meta.json`).
- Noise, measured on the DNG with a Laplacian estimator in three 600-row bands
  against a 4-shot merge of the first four frames: 0.70-0.72 (R, G) and
  0.73-0.77 (B) of the 4-shot level. Averaging two sets should give 0.71.

8-shot capture and merge are camera-verified.
