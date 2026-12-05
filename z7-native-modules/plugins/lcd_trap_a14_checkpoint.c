/* SPDX-License-Identifier: MIT. The dry trap on the 1/8 px pixel-shift line
 * (lcd_trap_dry_lk2_checkpoint.c) with menus where Nikon puts them:
 * - Pixel shift shooting in the Photo shooting menu right after Focus shift
 *   shooting, value OFF/ON, as on Nikon's Z8 and Z6III. Its page uses Nikon's
 *   row look.
 * - Trap focus as Custom Setting a14 at the end of group a (Autofocus).
 * The Pixel shift page's "More" page is gone; In-camera merge is its last row
 * again. The trap still never releases the shutter.
 */
#define Z7_TRAP_A14 1
#define Z7_PHOTO_MENU_NATIVE_ROW 1
#define Z7_PN_ROW_STYLE 1
#include "lcd_trap_dry_lk2_checkpoint.c"
