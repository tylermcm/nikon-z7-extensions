/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The RAW recorder build (lcd_raw_rec_checkpoint.c) with RAW movie recording
 * as an OFF/ON row of Nikon's Movie shooting menu, after Movie file type
 * (plugins/raw_movie_menu.h). The recorder writes A:\Z7RF files only for
 * clips that start while the row is ON. OFF by default; the value is saved
 * as the marker file A:\Z7RAW.ON. Log A:\Z7RVP.DAT as the probe.
 */
#define Z7_RAW_REC_MENU 1
#include "lcd_raw_rec_checkpoint.c"
