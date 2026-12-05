/* SPDX-License-Identifier: MIT. Original-Z7 API44 NEFX line plus movie slow
 * range step 2 (EXPERIMENTAL): movie mode M also offers 1/15, 1/8 and 1/4 s,
 * and a recording start at those speeds is refused (movie_slow_range.h).
 */
#define Z7_MOVIE_SLOW_RANGE 1
#include "movie_slow_range.h"
#include "worker.h"
static void z7_msr_combined_worker(void);
static void persistence_worker(void) __attribute__((noinline,used));
#define register_worker(callback) register_worker(z7_msr_combined_worker)
#include "lcd_pixel_merge_nefx_checkpoint.c"
#undef register_worker
static void z7_msr_combined_worker(void) { z7_msr_run(persistence_worker); }
