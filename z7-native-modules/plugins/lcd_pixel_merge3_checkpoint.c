/* SPDX-License-Identifier: MIT. Calibration step 1 plus the 4-shot merge
 * writing TIF and DNG through temporary files: PS_nnnnT.TMP / PS_nnnnD.TMP
 * are renamed to PS_nnnn.TIF / .DNG when the merge completes and deleted when
 * it fails. The Dec 3 file-call probe is done and left out.
 */
#define Z7_PIXEL_DNG 1
#define Z7_PIXEL_TMP_OUT 1
#include "lcd_pixel_cal_checkpoint.c"
