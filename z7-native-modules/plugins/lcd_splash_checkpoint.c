/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The screenshot build (lcd_screenshot_checkpoint.c: native placement, a16,
 * d18 and screenshots) plus the rear-monitor start-up splash (splash.h,
 * notes/SPLASH.md): with A:\\Z7SPLASH.RFG on the card the module shows it
 * after it starts, for 2 s or until a button changes, then puts Nikon's screen
 * back exactly. A:\\Z7SPLASH.CLP instead plays a clip of up to 3 s, and
 * A:\\Z7SPLASH.WAV plays with it. Without the files nothing changes. The splash hook runs from
 * the composition reference's after-paint chain (comp_ref.h), after it.
 */
#define Z7_SPLASH 1
#define Z7_SPLASH_SOUND 1   /* A:\\Z7SPLASH.WAV with the splash (shutter_sound_playback.h) */
#include "module.h"
#include "splash.h"
#include "lcd_screenshot_checkpoint.c"
