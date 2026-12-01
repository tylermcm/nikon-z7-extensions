/* SPDX-License-Identifier: MIT. Reacquire after occlusion, original Z7
 * C 3.80 (EXPERIMENTAL, Z7_REACQUIRE). Port of JKWTCN's MIT z7ii-extensions
 * "Reacquire after occlusion" (sdk/subject_tracking.h at 126a292).
 *
 * Nikon's subject tracker task dispatches messages 0x202 and 0x205 through
 * two RAM handler slots to its match step (0x100B85F7, the twin of the
 * Z 7II's 0x102711ED). That step runs the template matcher (0x10100ED3) on
 * the tracker work block and delivers the result. While On, this module puts
 * its own copy of the step in both slots. The copy is Nikon's step with one
 * change: during a streak of weak matches, the matcher starts its search at
 * the last position that matched cleanly twice in a row (kept 400 ms, used at
 * most every 80 ms). Off puts Nikon's step back, so Off is the stock tracker.
 *
 * Z7 twins (ROM C 3.80, .private research notes 2026-12-01): the step and its
 * helpers match the Z 7II instruction for instruction, with the same job and
 * work-block offsets (+0x10 extent, +0x18..+0x44 match state). The model at
 * +0x2A4 is inferred: its neighbors +0x290..+0x2C8 line up at all six twin
 * sites, but no reader of +0x2A4 itself was found on either camera.
 * Upstream's further gates (Auto-area byte in the job, standby word, the
 * subject-type check and the live-view state bytes) have no Z7 counterpart
 * yet. The job fields Nikon's own setup uses to pick a tracking source
 * (+0x180 set, +0x184 clear) are kept.
 */
#ifndef Z7_TRACK_REACQUIRE_H
#define Z7_TRACK_REACQUIRE_H
enum {
    Z7_TRK_SLOT_202=0xa18bb70cu, Z7_TRK_SLOT_205=0xa18bc90cu,
    Z7_TRK_STEP=0x100b85f7u, Z7_TRK_MATCH=0x10100ed3u,
    Z7_TRK_WORK=0xa238fd6cu, Z7_TRK_STATUS=0xa18f226cu,
    Z7_TRK_TEMPLATE=0xa18f22bcu, Z7_TRK_WEAK=0xa18f235cu,
    Z7_TRK_JOB_FRAME=0x100b851du, Z7_TRK_ATTACH=0x100b6e73u,
    Z7_TRK_DELIVER=0x100f922fu, Z7_TRK_SEND_A=0x100f9485u, Z7_TRK_SEND_B=0x100f94b7u,
    Z7_TRK_CLOCK=0x103ffa2du,
    Z7_TRK_REACQUIRE_MS=400u, Z7_TRK_RETRY_MS=80u
};
#define Z7_TRK_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define Z7_TRK_H(a) (*(volatile uint16_t *)(uintptr_t)(a))
#define Z7_TRK_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define Z7_TRK_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))

static uint32_t z7_trk_enabled,z7_trk_error,z7_trk_generation;
/* Owned by Nikon's tracker task. Coordinates are in its input image space. */
static struct {
    uint32_t generation,model,extent,position,tick,retry_tick;
    uint8_t valid,clean;
} z7_trk_anchor;
static uint32_t z7_trk_assists;   /* matches started from the anchor (diagnostic) */

static uint32_t z7_trk_fits(uint32_t position,uint32_t extent,uint32_t side)
{
    return side && !(position&0x80008000u) && (position&0xffffu)+side<=(extent&0xffffu) &&
           (position>>16)+side<=(extent>>16);
}
/* Nikon's 0x202/0x205 step body, keeping the matcher's return code (the
 * stock step returns zero even when the matcher fails). */
static int z7_trk_match(uint32_t job,uint32_t use_anchor)
{
    if (Z7_TRK_W(Z7_TRK_WORK+0x18u) &&
        !Z7_TRK_F(Z7_TRK_ATTACH,uint32_t,uint32_t,uint32_t)(
            job+0x2cu,Z7_TRK_F(Z7_TRK_JOB_FRAME,uint32_t,uint32_t,uint32_t)(job,7u)))
        Z7_TRK_W(Z7_TRK_WORK+0x18u)=0;
    uint32_t previous=Z7_TRK_W(Z7_TRK_WORK+0x44u);
    if (use_anchor) Z7_TRK_W(Z7_TRK_WORK+0x44u)=z7_trk_anchor.position;
    int status=Z7_TRK_F(Z7_TRK_MATCH,int,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t)(
        Z7_TRK_WORK,Z7_TRK_WORK+0x3cu,Z7_TRK_WORK+0x1cu,Z7_TRK_WORK+0x20u,
        Z7_TRK_WORK+0x28u,Z7_TRK_WORK+0x30u);
    if (status && use_anchor) Z7_TRK_W(Z7_TRK_WORK+0x44u)=previous;
    Z7_TRK_W(Z7_TRK_WORK+0x40u)=Z7_TRK_W(Z7_TRK_WORK+0x44u);
    if (!Z7_TRK_F(Z7_TRK_DELIVER,uint32_t,void)()) return status;
    uint32_t frame=Z7_TRK_W(job);
    uint32_t output=Z7_TRK_W(Z7_TRK_WORK+0x20u);
    if (output) Z7_TRK_F(Z7_TRK_SEND_A,void,uint32_t,uint32_t,uint32_t *)(frame,job+0x88u,&output);
    output=Z7_TRK_W(Z7_TRK_WORK+0x28u);
    if (Z7_TRK_W(Z7_TRK_WORK+0x1cu) && output)
        Z7_TRK_F(Z7_TRK_SEND_B,void,uint32_t,uint32_t,uint32_t *)(frame,job+0x88u,&output);
    return status;
}
static uint32_t z7_trk_step(uint32_t job)
{
    if (!__atomic_load_n(&z7_trk_enabled,__ATOMIC_ACQUIRE) ||
        Z7_TRK_W(job+4u) || Z7_TRK_W(job+0x80u) ||
        !Z7_TRK_W(job+0x180u) || Z7_TRK_W(job+0x184u) ||
        Z7_TRK_B(Z7_TRK_TEMPLATE) || Z7_TRK_B(Z7_TRK_STATUS)>1u ||
        !Z7_TRK_W(Z7_TRK_WORK+0x2a4u)) {
        z7_trk_anchor.valid=z7_trk_anchor.clean=0;
        return Z7_TRK_F(Z7_TRK_STEP,uint32_t,uint32_t)(job);
    }
    uint32_t generation=__atomic_load_n(&z7_trk_generation,__ATOMIC_ACQUIRE);
    uint32_t now=Z7_TRK_F(Z7_TRK_CLOCK,uint32_t,void)();
    uint32_t model=Z7_TRK_W(Z7_TRK_WORK+0x2a4u),extent=Z7_TRK_W(Z7_TRK_WORK+0x10u);
    if (z7_trk_anchor.generation!=generation || z7_trk_anchor.model!=model ||
        z7_trk_anchor.extent!=extent) {
        z7_trk_anchor.generation=generation;
        z7_trk_anchor.model=model;
        z7_trk_anchor.extent=extent;
        z7_trk_anchor.valid=z7_trk_anchor.clean=0;
    }
    if (z7_trk_anchor.valid &&
        (now-z7_trk_anchor.tick>=Z7_TRK_REACQUIRE_MS ||
         !z7_trk_fits(z7_trk_anchor.position,extent,Z7_TRK_H(Z7_TRK_WORK+0x3cu))))
        z7_trk_anchor.valid=0;
    /* Nikon's status 1 uses a saved rectangle and its own recovery. The weak
     * streak begins earlier, while status is still zero and the seed is used. */
    uint32_t use_anchor=z7_trk_anchor.valid && !Z7_TRK_B(Z7_TRK_STATUS) &&
        Z7_TRK_H(Z7_TRK_WEAK) && Z7_TRK_W(Z7_TRK_WORK+0x44u)!=z7_trk_anchor.position &&
        now-z7_trk_anchor.retry_tick>=Z7_TRK_RETRY_MS;
    if (use_anchor) { z7_trk_anchor.retry_tick=now;++z7_trk_assists; }
    int result=z7_trk_match(job,use_anchor);
    uint32_t position=Z7_TRK_W(Z7_TRK_WORK+0x44u);
    if (result || Z7_TRK_B(Z7_TRK_TEMPLATE) || Z7_TRK_B(Z7_TRK_STATUS) ||
        Z7_TRK_H(Z7_TRK_WEAK) || !z7_trk_fits(position,extent,Z7_TRK_H(Z7_TRK_WORK+0x3cu))) {
        z7_trk_anchor.clean=0;
    } else if (z7_trk_anchor.clean) {
        z7_trk_anchor.position=position;
        z7_trk_anchor.tick=now;
        z7_trk_anchor.retry_tick=now-Z7_TRK_RETRY_MS;
        z7_trk_anchor.valid=1;
    } else {
        z7_trk_anchor.clean=1;
    }
    return 0;
}
/* Nikon's code still matches the port: step and matcher prologues, the
 * step's work-block literal, the matcher's template literal, and the
 * literal the step's job-frame helper loads. */
static uint32_t z7_trk_ready(void)
{
    return Z7_TRK_W(Z7_TRK_STEP-1u)==0x4604b57cu && Z7_TRK_W(Z7_TRK_MATCH-1u)==0x4fffe92du &&
           Z7_TRK_W(0x100b875cu)==Z7_TRK_WORK && Z7_TRK_W(0x10100fb8u)==Z7_TRK_TEMPLATE;
}
static uint32_t z7_trk_installed(void)
{
    const uint32_t mine=(uint32_t)(uintptr_t)z7_trk_step;
    return Z7_TRK_W(Z7_TRK_SLOT_202)==mine && Z7_TRK_W(Z7_TRK_SLOT_205)==mine;
}
/* Swap both slots between Nikon's step and this module's. Refuses, changing
 * nothing, unless both slots hold one of the two. Returns 0 on success. */
static uint32_t z7_trk_set(uint32_t on)
{
    const uint32_t mine=(uint32_t)(uintptr_t)z7_trk_step,from=on ? Z7_TRK_STEP : mine,to=on ? mine : Z7_TRK_STEP;
    if (!z7_trk_ready()) return 1;
    for (uint32_t i=0;i<2u;++i) {
        uint32_t v=Z7_TRK_W(i ? Z7_TRK_SLOT_205 : Z7_TRK_SLOT_202);
        if (v!=Z7_TRK_STEP && v!=mine) return 2;
    }
    __atomic_add_fetch(&z7_trk_generation,1u,__ATOMIC_RELEASE);
    __atomic_store_n(&z7_trk_enabled,on,__ATOMIC_RELEASE);
    __atomic_compare_exchange_n((uint32_t *)(uintptr_t)Z7_TRK_SLOT_202,&(uint32_t){from},to,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
    __atomic_compare_exchange_n((uint32_t *)(uintptr_t)Z7_TRK_SLOT_205,&(uint32_t){from},to,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
    return 0;
}
static void z7_trk_menu_next(void)
{
    uint32_t on=!z7_trk_installed();
    z7_trk_error=z7_trk_set(on);
}
static const char *z7_trk_value_text(void)
{
    if (z7_trk_error) return "N/A";
    return z7_trk_installed() ? "On" : "Off";
}
#undef Z7_TRK_F
#undef Z7_TRK_B
#undef Z7_TRK_H
#undef Z7_TRK_W
#endif
