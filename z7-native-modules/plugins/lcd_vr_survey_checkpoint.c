/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The combined trap-fire build (trap focus a14 plus pixel shift) with a
 * READ-ONLY VR chip RAM survey (plugins/vr_survey.h): F040 reads through
 * Nikon's BodyVr send only, logged to A:\Z7VRMAP.DAT. Nothing is written to
 * the stabilizer chip.
 */
#define Z7_VR_SURVEY 1
#include "lcd_trap_fire_checkpoint.c"
#include "vr_survey.h"
