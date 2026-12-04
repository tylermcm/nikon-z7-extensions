/* SPDX-License-Identifier: MIT. The JPEG build (calibration step 1, 4- and
 * 8-shot merge to TIF, DNG and JPEG through temporary files) plus a fourth
 * output: NEFX, the merged raw NX Studio develops, PS_nnnnN.TMP renamed to
 * PS_nnnn.NEFX.
 */
#define Z7_PIXEL_DNG 1
#define Z7_PIXEL_TMP_OUT 1
#define Z7_PIXEL_MERGE8 1
#define Z7_PIXEL_JPEG 1
#define Z7_PIXEL_NEFX 1
#include "lcd_pixel_cal_checkpoint.c"
