/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The RAW video probe build (lcd_raw_probe_checkpoint.c) plus the RAW
 * recorder, step 2 (plugins/raw_probe.h part 4): 1080p at 30 fps or less,
 * each completed sensor bank written to A:\Z7RF<log digit><n>.RAW in one
 * call while Nikon records. Log A:\Z7RVP.DAT as the probe.
 */
#define Z7_RAW_REC 1
#include "lcd_raw_probe_checkpoint.c"
