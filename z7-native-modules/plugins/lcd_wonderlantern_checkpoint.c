/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The RAW movie menu build (lcd_raw_menu_checkpoint.c) with every
 * WonderLantern/wonder-lantern-z7 (MIT, commit 2f61604) port of issue #13
 * turned on together, all in this card module (no host or body change):
 *   a15 Wide-area AF detection        (wide_af_detect_menu.h)
 *   d13 Focal length display          (focal_display_menu.h)
 *   f8  Auto ISO double-press         (iso_double_press_menu.h)
 *   f9  Custom AF-ON function         (af_on_function_menu.h)
 *   f10 Sub-selector navigation       (subselector_nav_menu.h)
 *   Type A horizon and compact histogram styles (display_styles.h)
 *   Display settings pages in Nikon's row font  (settings_menu_policy.h)
 * The builder adds Z7_GRID_2X2 and Z7_BATTERY_RED. Every row defaults to
 * OFF (or Nikon's own look), so the module starts out looking stock.
 */
#define Z7_WIDE_AF_DETECT 1
#define Z7_FOCAL_DISPLAY 1
#define Z7_ISO_DOUBLE_PRESS 1
#define Z7_AF_ON_FUNCTION 1
#define Z7_SUBSELECTOR_NAV 1
#define Z7_TYPE_A_HORIZON 1
#define Z7_COMPACT_HISTOGRAM 1
#define Z7_SETTINGS_ROW_STYLE 1
#include "lcd_raw_menu_checkpoint.c"
