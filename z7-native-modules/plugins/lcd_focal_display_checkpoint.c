/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The RAW movie menu build (lcd_raw_menu_checkpoint.c) plus Focal length
 * display as Custom Setting d13 (plugins/focal_display_menu.h): OFF, Always
 * display or Detailed view only, saved as A:\Z7FLD.DAT. It drives the
 * existing rear-LCD focal readout (examples/display_focal_policy.h) from
 * Nikon's own DISP pages. Ported from WonderLantern/wonder-lantern-z7 (MIT),
 * commit 2f61604, d12. OFF by default.
 */
#define Z7_FOCAL_DISPLAY 1
#include "lcd_raw_menu_checkpoint.c"
