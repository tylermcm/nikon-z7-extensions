/* SPDX-License-Identifier: MIT. Independent original-Z7 dry trap experiment.
 * Episode hysteresis follows the MIT JKWTCN/z7ii-extensions design idea.
 * No Z7 II bindings. No release, input injection, or saved setting.
 */
#ifndef Z7_TRAP_DRY_STATE_H
#define Z7_TRAP_DRY_STATE_H
#include <stdint.h>
static volatile uint32_t z7_td_enabled,z7_td_generation,z7_td_arm_seq,z7_td_arm_ms;
static void z7_td_set(uint32_t enabled);
static void z7_td_worker(void);
struct tl_file;
static const void *z7_td_pack(const struct tl_file *,uint32_t *);
/* Snapshot fields are raw values, not just pass bits. Zero focus mode is MF:
 * original-Z7 menu setter 0x104A2D49; AF-S/AF-C setters precede it.
 */
struct td_gates {
    uint32_t movie,menu,owned_menu,capture,release,focus;
    uint32_t pixel_mode,pixel_running,pixel_requested,pixel_job,pixel_pending,precap;
    uint32_t body,af,inhibit,half,full,af_on;
};
struct td_episode { uint32_t fired,loss,loss_ms; };
__attribute__((noinline,used)) static uint32_t z7_td_rule(struct td_episode *s,
    uint32_t code,uint32_t report_ms,uint32_t now,const struct td_gates *g)
{
    /* Loss must be observed; a silent or slow code-2 stream is not a loss. */
    if (code<2u) {
        if (!s->loss) { s->loss=1;s->loss_ms=report_ms; }
        return 0;
    }
    if (code!=2u) return 0;
    if (s->loss && report_ms-s->loss_ms>=150u) s->fired=0;
    s->loss=0;
    if (now-report_ms>150u || s->fired || g->movie || g->menu || g->owned_menu ||
        g->capture || g->release || g->focus || g->pixel_mode || g->pixel_running ||
        g->pixel_requested || g->pixel_job || g->pixel_pending || g->precap) return 0;
    s->fired=1;return 1;
}
#endif
