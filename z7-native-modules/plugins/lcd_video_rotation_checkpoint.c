/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 API44 NEFX line.
 * Movie shadows and per-file pose follow credited JKWTCN MIT work.
 */
#define Z7_VIDEO_ROTATION 1
#include "video_rotation.h"
#include "worker.h"
static void z7_video_worker(void);
static void persistence_worker(void) __attribute__((noinline,used));
#define register_worker(callback) register_worker(z7_video_worker)
#include "lcd_pixel_merge_nefx_checkpoint.c"
#undef register_worker
static void z7_video_worker(void) { z7_vrot_worker();persistence_worker(); }
