/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * VR survey 2 (plugins/vr_survey.h) plus VR WRITE TEST 1
 * (plugins/vr_write_test.h): once per card, one 2-byte RAM value in the
 * stabilizer chip (0x005E, the axis-0 gyro drift-filter cutoff) goes from
 * Nikon's 100 to 50 for 30 s and back, through Nikon's F041 (chip RAM write,
 * never flash). Logged to A:\Z7VRWR.DAT and the survey's Z7VRMAP*.DAT.
 */
#define Z7_VR_WRITE 1
#include "lcd_vr_survey_checkpoint.c"
#include "vr_write_test.h"
