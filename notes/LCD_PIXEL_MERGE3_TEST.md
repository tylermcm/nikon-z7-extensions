# Pixel-shift merge through temporary files

December 3, 2026. Merge groundwork item 0, after [LCD_PIXEL_MERGE2_TEST.md](LCD_PIXEL_MERGE2_TEST.md).

| | |
| --- | --- |
| Build | `--pixel-merge3`, `.private/builds/20261203-pixel-merge3-02` |
| Module | 61,992 bytes, SHA-256 `0948df9e7ca514549da61e395038ae537313090682eb4184ed81f5331bae3675` |
| Source | `lcd_pixel_merge3_checkpoint.c`, `pixel_merge_job.h` |
| Base | The merge2 build (camera-verified TIF and DNG, Dec 3) without the file-call probe. |

## What changes

The 4-shot merge writes `PS_nnnnT.TMP` and `PS_nnnnD.TMP` while it works and
renames them to `PS_nnnn.TIF` and `PS_nnnn.DNG` only when it completes. A
failed merge deletes them, and an earlier merge of the same group stays on the
card until a new one finishes. If the camera refuses a rename the merge shows
E16 and keeps the complete `.TMP` file. Calibration step 1 is unchanged.

## Checks run

- Emulator, `audit_z7_pixel_nikon.py --only merge-tmp`, 9 checks: only
  temporary names are created, they hold the same TIF and DNG bands as the PC,
  a failed merge deletes them and keeps the earlier output, a complete one
  replaces it, and refused or missing files give E16 without losing data.
- Rebuilds: de08429d, d4966745, the calibration build and the merge2 build
  9174c2bc are byte-identical.

## Camera steps

A 4-shot group and In-camera merge, as before. Then merge the same group a
second time. Both times the card root should end with `PS_nnnn.TIF` and
`PS_nnnn.DNG` and no `.TMP` files.

## Calibration run, December 3 (PSC_8970.CSV, merge2 build)

1/8 s, f/4, ISO 500, no flicker. Frames 17-32 repeat frames 1-16 within about
1/16 px, so the sensor moves are very repeatable. But the camera's measurement
and the PC's raw-plane measurement of the same NEFs differ by up to 0.45 px in
x (rms 0.20) and 0.89 px in y (rms 0.44), most at the half-pixel positions.
Fine detail near the sensor's resolution limit biases both sub-pixel methods,
so neither can be used as calibration yet. Next: the same 32-shot run with the
target slightly out of focus, which removes that detail; if camera and PC then
agree, those numbers are the calibration data.

## Calibration run with a soft target, December 3 (PSC_9002.CSV)

Same setup with the target slightly out of focus. The camera now reads the
four whole-pixel frames exactly, but both measurements got noisier: repeated
positions differ by up to 0.75 px (against 1/16 px when sharp), and camera
and PC still differ by up to 0.98 px in y (rms 0.48). Defocus removes the
detail that biases the measurement and also the texture it needs.

Calibration waits on a better measurement: test both methods on simulated
frames with known shifts, and shoot a printed target with smooth, high-contrast
detail several pixels wide, in sharp focus.

## Calibration run on a monitor, December 3 (PSC_9053.CSV, merge3 build)

The full-screen noise image (`make_z7_calibration_target.py --screen 1366 768
--sigma-px 1.5`) shot from a tripod at 1/10 s, f/6.3, ISO 500. All 32 frames
measured with no errors. Each screen pixel covers about 5.1 sensor pixels, and
at f/6.3 the screen's pixel grid is sharp on the sensor in both directions.
The Z7 has no low-pass filter, so the grid's edges alias on the color planes,
and blurring the frames afterward can't undo that. With the grid blurred out
on the PC, the green planes still read 10 counts as 0.14-0.20 px, 20 counts as
0.51-0.66 px and 30 counts as 1.45-1.66 px: pulled toward whole plane samples,
the pattern the simulation gives for sharp detail. y reads close to zero for
every command (0.00-0.32 px for 18 and 27 counts). Camera and PC differ by up
to 0.55 px in x (rms 0.33) and 1.31 px in y (rms 0.56). Not usable as
calibration data.

Next try on the monitor: the lens at f/22 (or its smallest aperture). At f/22
diffraction removes detail finer than about 2.8 sensor pixels before it reaches
the sensor, which takes out the grid's aliasing harmonics and keeps the noise
pattern. Exposure about 1 s at ISO 500.
