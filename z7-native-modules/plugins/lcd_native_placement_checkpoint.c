/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The WonderLantern build (lcd_wonderlantern_checkpoint.c) with the module's
 * settings where Nikon's newer bodies put them (notes/NATIVE_MENU_PLACEMENT.md):
 *   d14 Virtual horizon type, d15 Histogram size, d16 Battery percentage and
 *   d17 Custom monitor shooting display (Display 1-4) in Custom Settings
 *   group d (native_display_menu.h); Display 1-4 start as the Z7's own four
 *   live-view screens, so an untouched camera looks stock (no master switch);
 *   the module's "h Display settings" group and its Extras page are gone
 *   (Pixel shift shooting stays in the Photo shooting menu).
 * Card module only; no host or body change.
 */
#define Z7_NATIVE_PLACEMENT 1
#include "lcd_wonderlantern_checkpoint.c"
