/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 API44 NEFX line
 * plus the display-only composition reference (comp_ref.h). The base worker
 * and display hooks are composed through their registration calls; no shared
 * header is edited.
 */
#define Z7_COMP_REF 1
#include "module.h"
#include "comp_ref.h"
#include "worker.h"
static void z7_cr_combined_worker(void);
static void persistence_worker(void) __attribute__((noinline,used));
#define register_worker(callback) register_worker(z7_cr_combined_worker)
#define register_display(hooks) register_display(z7_cr_wrap_display(hooks))
#include "lcd_pixel_merge_nefx_checkpoint.c"
#undef register_display
#undef register_worker
static void z7_cr_combined_worker(void) { z7_cr_worker();persistence_worker(); }
