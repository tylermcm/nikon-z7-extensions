/* SPDX-License-Identifier: MIT. Original-Z7 NEFX line; worker-only observation. */
#define Z7_NET_OBSERVE 1
#include "net_observe.h"
#include "worker.h"
static void z7_net_observe_combined_worker(void);
static void persistence_worker(void) __attribute__((noinline,used));
#define register_worker(callback) register_worker(z7_net_observe_combined_worker)
#include "lcd_pixel_merge_nefx_checkpoint.c"
#undef register_worker
static void z7_net_observe_combined_worker(void) { z7_net_observe_worker();persistence_worker(); }
