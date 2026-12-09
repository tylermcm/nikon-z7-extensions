/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The RAW movie menu build (lcd_raw_menu_checkpoint.c) plus Wide-area AF
 * detection as Custom Setting a15 (plugins/wide_af_detect_menu.h,
 * plugins/wide_af_detect.h): while ON, Wide-area AF (L) follows a4 and a
 * subject inside the L box becomes the AF target, with Nikon's subject box
 * and a red/green L outline. OFF by default, saved as A:\Z7WAD.DAT. Ported
 * from WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604, their a14.
 */
#define Z7_WIDE_AF_DETECT 1
#include "lcd_raw_menu_checkpoint.c"
