/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The RAW movie menu build (lcd_raw_menu_checkpoint.c) plus Sub-selector
 * navigation as Custom Setting f10 (plugins/subselector_nav_menu.h,
 * plugins/subselector_nav.h): while ON, in MENU and in photo playback the
 * sub-selector acts as the multi-selector and its center press as OK;
 * shooting is unchanged. OFF by default, saved as A:\Z7SSN.DAT. Ported from
 * WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604, f10.
 */
#define Z7_SUBSELECTOR_NAV 1
#include "lcd_raw_menu_checkpoint.c"
