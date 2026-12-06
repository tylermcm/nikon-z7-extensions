/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The combined trap-fire build (trap focus a14 plus pixel shift) with the
 * RAM-ONLY body-VR motion logger (plugins/vr_motion_log.h): copies Nikon's
 * own IBIS position history from main RAM to A:\Z7VRMOT.DAT. Nothing is
 * sent to the stabilizer chip.
 */
#define Z7_VR_MOTION 1
#include "lcd_trap_fire_checkpoint.c"
#include "vr_motion_log.h"
