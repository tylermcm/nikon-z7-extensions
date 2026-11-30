/* SPDX-License-Identifier: MIT. Colour-table logger plus the CPXS response
 * probe on photos (in-camera colour port, step 5): fourteen photo uploads in
 * the first ten minutes after power-on, one known colour-table change each.
 */
#define Z7_COLOR_STYLE 1
#define Z7_COLOR_PROBE 1
#define TINT_WINDOW_MS 600000u
#include "lcd_color_tint_checkpoint.c"
