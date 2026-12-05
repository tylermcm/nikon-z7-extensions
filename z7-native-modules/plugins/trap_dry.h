/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 dry trap.
 * The AF callback is unchanged. This consumer runs only on the worker.
 * The legacy logger file is an unchanged prefix followed by a tagged trailer.
 */
#ifndef Z7_TRAP_DRY_H
#define Z7_TRAP_DRY_H
enum { TD_MARKERS=128u };
struct td_marker { uint32_t seq,ms,report_ms,packed,unconfirmed,detail;
    struct td_gates gates; uint32_t path_a_busy; };
struct td_trailer { uint32_t magic,version,bytes,record_bytes,count,stored,dropped,enabled;
    struct td_marker records[TD_MARKERS]; };
static struct td_trailer z7_td_log;
static struct { struct tl_file legacy;struct td_trailer dry; } z7_td_file;
static struct td_episode z7_td_episode;
static uint32_t z7_td_seen,z7_td_epoch;
static void z7_td_copy(void *dst,const void *src,uint32_t bytes)
{
    volatile uint32_t *d=dst;volatile const uint32_t *s=src;
    for (uint32_t i=0;i<bytes/4u;++i) d[i]=s[i];
}
__attribute__((noinline,used)) static void z7_td_gates(struct td_gates *g)
{
    g->movie=TL_W(0xa201d510u);g->menu=TL_B(0xa18237c6u);
    g->owned_menu=sm_menu_visible();g->capture=TL_B(0xa18b83c0u);
    g->release=TL_W(0xa238bb28u);g->focus=TL_W(0xa24e33f4u);
    g->pixel_mode=z7_pn_mode;g->pixel_running=z7_pm_running;
    g->pixel_requested=z7_pm_requested;g->pixel_job=z7_pn_job_active;
    g->pixel_pending=z7_pn_full_pending;
    /* NEFX has no pre-capture feature. Reject accidental future composition. */
#ifdef Z7_PRECAP
#error Trap dry requires a separate pre-capture exclusion binding
#endif
    g->precap=0;
    g->body=TL_W(0xa238c22cu);g->af=TL_W(0xa238c284u);g->inhibit=TL_W(0xa238c238u);
    g->half=TL_W(0xa18b89e0u);g->full=TL_W(0xa18b89e4u);g->af_on=TL_W(0xa18b89e8u);
}
/* This is the trap row handler. It never calls an existing capture control. */
__attribute__((noinline,used)) static void z7_td_set(uint32_t enabled)
{
    if (enabled && (z7_pn_mode || z7_pm_running || z7_pm_requested ||
        z7_pn_job_active || z7_pn_full_pending)) return;
    z7_td_arm_seq=z7_tl_stream[0].count;z7_td_arm_ms=z7_pn_now();
    z7_td_enabled=!!enabled;TL_BARRIER();++z7_td_generation;
}
__attribute__((noinline,used)) static void z7_td_mark(const struct tl_event *e,
    uint32_t now,const struct td_gates *g)
{
    uint32_t n=z7_td_log.count;
    /* First 16 and latest 112; no effect on any legacy AF/input/poll record. */
    struct td_marker *m=&z7_td_log.records[n<16u ? n : 16u+(n-16u)%112u];
    m->seq=n;m->ms=now;m->report_ms=e->ms;m->packed=e->packed;
    m->unconfirmed=e->unconfirmed;m->detail=e->detail;z7_td_copy(&m->gates,g,sizeof(*g));
    /* Only the proved busy checks are predicted; this is not a return code
     * from capture, and does not predict capacity or all native refusals. */
    m->path_a_busy=!!(g->capture || g->body || g->af);
    z7_td_log.count=n+1u;
    /* Use the existing camera-tested pixel-series clip service, once, without
     * waiting or retry. If no clip is loaded or sound is busy, the log remains.
     */
    if (z7_sound_installed) {
        uint32_t level=__atomic_load_n(&z7_sl_level,__ATOMIC_ACQUIRE);
        if (!level || level>SL_LEVELS) level=SL_DEFAULT;
        z7_sound_enqueue(0u,SL_VOLUME(level),0u);
    }
}
__attribute__((noinline,used)) static void z7_td_worker(void)
{
    uint32_t epoch=z7_td_generation;TL_BARRIER();
    if (epoch!=z7_td_epoch) {
        z7_td_seen=z7_td_arm_seq;z7_td_episode=(struct td_episode){0,0,0};z7_td_epoch=epoch;
    }
    if (!z7_td_enabled || !z7_tl_guard || TL_W(TL_SLOT)!=((uint32_t)(uintptr_t)z7_tl_af|1u)) return;
    uint32_t version=z7_tl_stream[0].version;TL_BARRIER();
    if (version&1u) return;
    uint32_t count=z7_tl_stream[0].count,start=z7_td_seen;
    if (count<start) { z7_td_seen=count;z7_td_episode.fired=1;return; }
    if (count-start>256u && count>TL_AF) {
        z7_td_log.dropped+=count-256u-start;start=count-256u;
        z7_td_episode=(struct td_episode){1,0,0};
    }
    for (uint32_t n=start;n<count;++n) {
        struct tl_event e;z7_td_copy(&e,&z7_tl_log.af[n<32u ? n : 32u+(n-32u)%256u],sizeof(e));
        TL_BARRIER();if (version!=z7_tl_stream[0].version) return;
        z7_td_seen=n+1u;
        if (e.seq!=n || e.event!=0x04260011u || (int32_t)(e.ms-z7_td_arm_ms)<0) continue;
        struct td_gates g;z7_td_gates(&g);uint32_t now=z7_pn_now();
        if (!z7_td_enabled || epoch!=z7_td_generation) return;
        if (z7_td_rule(&z7_td_episode,e.packed&255u,e.ms,now,&g)) z7_td_mark(&e,now,&g);
    }
}
__attribute__((noinline,used)) static const void *z7_td_pack(const struct tl_file *legacy,uint32_t *bytes)
{
    z7_td_copy(&z7_td_file.legacy,legacy,sizeof(*legacy));
    z7_td_copy(&z7_td_file.dry,&z7_td_log,sizeof(z7_td_log));
    struct td_trailer *t=&z7_td_file.dry;
    t->magic=0x4454375au;t->version=1;t->bytes=sizeof(*t);t->record_bytes=sizeof(struct td_marker);
    t->stored=t->count<TD_MARKERS ? t->count : TD_MARKERS;t->enabled=z7_td_enabled;
    *bytes=sizeof(z7_td_file);return &z7_td_file;
}
#endif
