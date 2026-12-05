/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 trap state. */
#ifndef Z7_TRAP_FIRE_STATE_H
#define Z7_TRAP_FIRE_STATE_H
#include <stdint.h>
static volatile uint32_t z7_td_enabled,z7_td_generation;
struct tl_file;
static void z7_td_set(uint32_t enabled);
static void z7_td_worker(void);
static const void *z7_td_pack(const struct tl_file *,uint32_t *);
static void z7_tf_af(uint32_t event,const uint8_t *report);
static uint32_t z7_tf_edge(uint32_t slot);
static void z7_tf_input(void);
static void z7_tf_still(uint32_t key);
static uint32_t z7_tf_dirty(uint32_t now);
static void z7_tf_saved(uint32_t error);
static uint32_t z7_tf_hold(uint32_t now,uint32_t i,uint32_t odd,uint32_t busy);
static uint32_t z7_tf_busy(void);
#endif
