/* SPDX-License-Identifier: MIT. Original-Z7 API44 NEFX line; offline step 2. */
#include "playback_shadow_log.h"
#include "worker.h"
static void z7_pbs_combined_worker(void);
static void persistence_worker(void) __attribute__((noinline,used));
#define register_worker(callback) register_worker(z7_pbs_combined_worker)
#include "lcd_pixel_merge_nefx_checkpoint.c"
#undef register_worker
static void z7_pbs_combined_worker(void) { z7_pbs_worker();persistence_worker(); }
