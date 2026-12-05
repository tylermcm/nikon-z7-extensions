/* SPDX-License-Identifier: MIT. The Starlight view build plus keep-awake:
 * while an in-camera merge runs, the merge worker refreshes display, menu and
 * standby activity, so the c3 Power off delay can't end a merge.
 */
#define Z7_PIXEL_AWAKE 1
#include "lcd_starlight_checkpoint.c"
