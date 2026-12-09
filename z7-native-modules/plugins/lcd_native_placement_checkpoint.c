/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The WonderLantern build (lcd_wonderlantern_checkpoint.c) with the module's
 * settings where Nikon's newer bodies put them (notes/NATIVE_MENU_PLACEMENT.md):
 *   d14 Virtual horizon type, d15 Histogram size, d16 Battery percentage and
 *   d17 Custom monitor shooting display (Display 1-5) in Custom Settings
 *   group d (native_display_menu.h); Display 1-4 start as the Z7's own four
 *   live-view screens and Display 5 as its information display, so an
 *   untouched camera looks stock (no master switch);
 *   the module's "h Display settings" group and its Extras page are gone
 *   (Pixel shift shooting stays in the Photo shooting menu).
 * Card module only; no host or body change.
 */
#define Z7_NATIVE_PLACEMENT 1
/* Display 5 is Nikon's information display: while a Display is custom, the
 * module's DISP cycle reaches it through Nikon's own information application
 * (display_information_policy.h, host information-cycle API). */
#define Z7_INFORMATION_APP_PROBE 1
/* f2 Custom control assignment: "AF-area mode" and "AF-area mode + AF-ON"
 * roles for Fn1, Fn2, AF-ON, sub-selector center and movie record (AF-area
 * mode only), before None as on the Z8 (af_area_roles_menu.h); the hold
 * runtime and A:\Z7AFR.DAT are af_area_roles.h. Default: no button has one. */
#define Z7_AF_AREA_ROLES 1
#include "lcd_wonderlantern_checkpoint.c"
