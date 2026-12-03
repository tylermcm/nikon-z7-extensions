/* SPDX-License-Identifier: MIT. Calibration step 1 build plus merge
 * groundwork: the 4-shot In-camera merge also writes PS_nnnn.DNG
 * (pixel_merge_dng.h), and the first merge after power-on runs the file-call
 * probe (pixel_file_probe.h, A:\Z7FOP.LOG) and logs the merge phase times.
 */
#define Z7_PIXEL_DNG 1
#define Z7_PIXEL_FOP 1
#include "lcd_pixel_cal_checkpoint.c"
