/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 read-only AF log.
 * Compose the existing worker through its API; no shared worker header edits.
 */
#define Z7_TRAP_LOG 1
#include "worker.h"
static void z7_tl_combined_worker(void);
static void persistence_worker(void) __attribute__((noinline,used));
/* The SDK type is already parsed. Redirect only the base's registration call. */
#define register_worker(callback) register_worker(z7_tl_combined_worker)
#if defined(Z7_TRAP_LK2)
#include "lcd_merge16_lk2_checkpoint.c"
#elif defined(Z7_TRAP_NEFX)
#include "lcd_pixel_merge_nefx_checkpoint.c"
#else
#include "lcd_pixel_nikon_checkpoint.c"
#endif
#undef register_worker
#ifdef Z7_PHOTO_SERIAL
#define Z7_TL_DISPLAY_WORKER serial_worker
#elif defined(Z7_PHOTO_HIGHLIGHTS)
#define Z7_TL_DISPLAY_WORKER highlight_combined_worker
#else
#define Z7_TL_DISPLAY_WORKER persistence_worker
#endif
#ifdef Z7_VR_SURVEY
static void z7_vrs_worker(void);
static void z7_tl_combined_worker(void) { z7_tl_worker();Z7_TL_DISPLAY_WORKER();z7_vrs_worker(); }
#elif defined(Z7_VR_MOTION)
static void z7_vmo_worker(void);
static void z7_tl_combined_worker(void) { z7_tl_worker();Z7_TL_DISPLAY_WORKER();z7_vmo_worker(); }
#elif defined(Z7_RAW_PROBE)
static void z7_rvp_worker(void);
static void z7_tl_combined_worker(void) { z7_tl_worker();Z7_TL_DISPLAY_WORKER();z7_rvp_worker(); }
#else
static void z7_tl_combined_worker(void) { z7_tl_worker();Z7_TL_DISPLAY_WORKER(); }
#endif

#undef Z7_TL_DISPLAY_WORKER
