/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The combined trap-fire build (trap focus a14 plus pixel shift) with the
 * RAW video probe, step 1 (plugins/raw_probe.h): a once-per-card write
 * benchmark (only while A:\Z7RVB.RUN exists), a read-only frame source probe
 * while recording, and a center crop of one frame copied to RAM during
 * recording and written to the card after it. Log A:\Z7RVP.DAT, crops A:\Z7RCnn.RAW.
 */
#define Z7_RAW_PROBE 1
#include "lcd_trap_fire_checkpoint.c"
#include "raw_probe.h"
