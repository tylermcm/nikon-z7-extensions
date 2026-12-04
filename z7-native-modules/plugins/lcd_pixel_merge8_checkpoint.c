/* SPDX-License-Identifier: MIT. The merge3 build (calibration step 1, merge
 * to TIF and DNG through temporary files) plus 8-shot groups: frames 4-7
 * repeat the four Bayer corners, every frame is placed on its own measured
 * plan, and the merge averages the two four-frame sets.
 */
#define Z7_PIXEL_DNG 1
#define Z7_PIXEL_TMP_OUT 1
#define Z7_PIXEL_MERGE8 1
#include "lcd_pixel_cal_checkpoint.c"
