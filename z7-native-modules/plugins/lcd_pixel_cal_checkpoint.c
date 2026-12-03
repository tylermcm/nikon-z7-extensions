/* SPDX-License-Identifier: MIT. Pixel-shift build plus calibration step 1
 * (pixel_cal_measure.h): after a complete 16- or 32-shot group the camera
 * measures every frame against the first and writes A:\PSC_nnnn.CSV.
 * Measure only: nothing is corrected. No pre-capture.
 */
#define Z7_PIXEL_CAL_MEASURE 1
#define Z7_VALUES_FIT_CARD 1
#define Z7_PHOTO_MENU_FULL_EVENTS 1
#define Z7_PHOTO_MENU_LABEL_REBIND 1
#include "lcd_pixel_nikon_checkpoint.c"
