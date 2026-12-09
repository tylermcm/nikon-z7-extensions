/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The native-placement WonderLantern build (lcd_native_placement_checkpoint.c)
 * plus Custom Setting a16 Subject tracking (subject_track.h,
 * subject_track_menu.h; notes/SUBJECT_TRACKING.md). Card module only; no host
 * or body change. a16 is OFF by default, so the module starts out as the
 * native-placement build.
 */
#define Z7_SUBJECT_TRACK 1
#include "lcd_native_placement_checkpoint.c"
