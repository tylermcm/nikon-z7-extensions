/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The screenshot build (lcd_screenshot_checkpoint.c: native placement, a16,
 * d18 and screenshots) plus the rear-monitor start-up splash (splash.h,
 * notes/SPLASH.md): with A:\\Z7SPLASH.RFG on the card the module shows it
 * after it starts, for 2 s or until a button changes, then puts Nikon's screen
 * back exactly. Without the file nothing changes. The splash hook runs from
 * the composition reference's after-paint chain (comp_ref.h), after it.
 */
#define Z7_SPLASH 1
#include "module.h"
#include "splash.h"
#include "lcd_screenshot_checkpoint.c"
