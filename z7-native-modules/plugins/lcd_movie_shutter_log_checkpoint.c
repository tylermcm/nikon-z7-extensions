/* SPDX-License-Identifier: MIT. Original-Z7 API44 NEFX line, read-only movie shutter log. */
#define Z7_MOVIE_SHUTTER_LOG 1
#include "movie_shutter_log.h"
#include "worker.h"
static void z7_mss_combined_worker(void);
static void persistence_worker(void) __attribute__((noinline,used));
#define register_worker(callback) register_worker(z7_mss_combined_worker)
#include "lcd_pixel_merge_nefx_checkpoint.c"
#undef register_worker
static void z7_mss_combined_worker(void) { z7_mss_worker();persistence_worker(); }
