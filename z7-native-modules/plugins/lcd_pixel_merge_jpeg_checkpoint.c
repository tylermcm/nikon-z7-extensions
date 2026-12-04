/* SPDX-License-Identifier: MIT. The merge8 build (calibration step 1, 4- and
 * 8-shot merge to TIF and DNG through temporary files) plus a third output:
 * a baseline JPEG of the TIF rows, PS_nnnnJ.TMP renamed to PS_nnnn.JPG.
 */
#define Z7_PIXEL_DNG 1
#define Z7_PIXEL_TMP_OUT 1
#define Z7_PIXEL_MERGE8 1
#define Z7_PIXEL_JPEG 1
#include "lcd_pixel_cal_checkpoint.c"
