/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 movie slow range,
 * step 2 of the movie slow shutter study. EXPERIMENTAL.
 *
 * In movie mode M the movie shutter list (property 0x20b) also offers 1/15, 1/8
 * and 1/4 s (codes 96, 72, 48). Those speeds must not record yet, so while one
 * is selected the module sets the movie service's spare reason word 2, which
 * stock firmware never writes; the native start check then refuses the start.
 * A refused start leaves the service in its "started" state with nothing
 * recording; the module returns it to idle with the service's own stop (0x20)
 * and reset (0x80) events, a few hundred ms after the press.
 *
 * Order rules: set the word only while the service and recorder are idle;
 * recover before clearing; never touch the word or post while the recorder
 * runs. The list goes back to stock when a recording starts, on leaving movie
 * mode M and on any error. Nothing is saved in flash; a power cycle restores
 * stock. Credits: the study follows JKWTCN's MIT z7ii-extensions
 * (movie_slow_shutter). No Z7 II addresses are used here.
 */
#ifndef Z7_MOVIE_SLOW_RANGE_H
#define Z7_MOVIE_SLOW_RANGE_H
#ifndef Z7_MOVIE_SLOW_RANGE
#error "movie_slow_range.h is built only with Z7_MOVIE_SLOW_RANGE"
#endif
#include "module.h"
#define MSR_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define MSR_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define MSR_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
enum {
    MSR_TV=0xa24e2e2cu,            /* movie Tv value, property 0x20b, Tv x 24 codes (1 s = 0) */
    MSR_RANGES=0xa18bd69cu,MSR_ROWS=243u,MSR_ID=0x20bu,
    MSR_SVC=0xa18e2a0cu,MSR_STATE=0xa18e2a0du,   /* movie service, +1 = state byte */
    MSR_REC=0xa18e2a5cu,           /* recorder-active word, 1 only after a real start */
    MSR_LEVER=0xa285f30cu,         /* reason word 2: 1 = refuse movie starts (reason 0x40) */
    MSR_ENC_PHASE=0xa18152dcu,     /* recorder phase byte: 0 idle */
    MSR_MUX_CONTROL=0xa1815030u,MSR_MUX_STATE=0xa181503cu,MSR_MUX=0xa1f53338u,
    MSR_PUBLISH=0x10207425u,       /* native range publish (descriptor) */
    MSR_STOP=0x1037b5c9u,MSR_RESET=0x1037b5d1u,  /* post service events 0x20 and 0x80 */
    MSR_GET=0x104065a5u,MSR_DELAY=0x1017081fu,MSR_CLOCK=0x101f50cdu,
    MSR_PROP_MOVIE=0x138du,MSR_PROP_MODE=0x136fu,MSR_MODE_M=3u,
    MSR_POLL_MS=20u,MSR_LIST_MS=100u,MSR_RECOVER_MS=300u,MSR_REPEAT_MS=200u,MSR_STUCK_MS=500u,
    MSR_SETTLE_MS=300u,MSR_IDLE_MS=500u,MSR_WIDEN_GAP_MS=1000u,MSR_FIGHT_WINDOW_MS=60000u,MSR_FIGHT_WIDENS=20u,
    MSR_MAX=109u,MSR_ADDED=3u,MSR_EVENTS=64u,MSR_SAVE_LIMIT=40u
};
/* Codes added below the stock slowest value: 1/4, 1/8, 1/15 (ascending). */
static const int32_t z7_msr_added[MSR_ADDED]={48,72,96};
enum { MSR_EV_START=1,MSR_EV_SET,MSR_EV_CLEAR,MSR_EV_REFUSED,MSR_EV_POST,MSR_EV_RECOVERED,MSR_EV_STUCK,
       MSR_EV_WIDEN,MSR_EV_RESTORE,MSR_EV_NATIVE,MSR_EV_SLOW_BUSY,MSR_EV_SET_RACE,MSR_EV_PUBLISH_ERROR,
       MSR_EV_READBACK,MSR_EV_FOREIGN,MSR_EV_FIGHT,MSR_EV_LOST,MSR_EV_MODE };
enum { MSR_FAULT_GUARD=1,MSR_FAULT_FOREIGN,MSR_FAULT_STUCK,MSR_FAULT_PUBLISH,MSR_FAULT_FIGHT };
struct msr_event { uint32_t ms;uint8_t kind,state,aux,flags;int16_t tv,floor; };
struct msr_header {
    uint32_t magic,version,header_bytes,capacity,events,saves,errors,polls,fault,guard,
        sets,clears,refusals,posts,repeats,recoveries,stuck,widens,restores,natives,
        slow_busy,set_races,publish_errors,readbacks,lost,loops,max_gap_ms,reserved;
};
struct msr_log { struct msr_header h;struct msr_event e[MSR_EVENTS]; };
struct msr_desc { uint32_t id;uint8_t flag,pad[3];uint32_t count;const int32_t *values; };
static struct msr_log z7_msr_log;
static struct msr_desc z7_msr_desc;
static int32_t z7_msr_stock[MSR_MAX],z7_msr_list[MSR_MAX];
static uint32_t z7_msr_ready,z7_msr_guard,z7_msr_index=0xffffffffu,z7_msr_fault,
    z7_msr_stock_count,z7_msr_list_count,z7_msr_flag,z7_msr_owned,z7_msr_episode,z7_msr_posts,
    z7_msr_seen_ms,z7_msr_post_ms,z7_msr_busy_ms,z7_msr_list_ms,z7_msr_row_ms,z7_msr_row_key,
    z7_msr_widen_ms,z7_msr_fight_ms,z7_msr_fight_count,z7_msr_movie,z7_msr_mode_m,z7_msr_slow_logged,
    z7_msr_last_poll,z7_msr_looping,z7_msr_written,z7_msr_last_event_ms,z7_msr_save_ms;
/* ROM words that bind every address above to C 3.80 code. Reads only. */
static const uint32_t z7_msr_guards[][2]={
    {0x114d0c3cu,7u},{0x114d0c40u,4u},{0x114d0c44u,MSR_TV},          /* property 0x20b value entry */
    {0x114d05acu,MSR_ROWS},{0x10207584u,MSR_RANGES},                  /* range rows, writer's table */
    {0x10207424u,0x2101b508u},{0x10207428u,0x46689000u},{0x1020742cu,0xffd7f7ffu}, /* publish */
    {0x1020732cu,0xdc0d2880u},{0x10207588u,0x1020730fu},              /* count cap 0x80, sort */
    {0x1037b5c8u,0xbdbbf6e3u},{0x1037b5d0u,0xbdc9f6e3u},              /* stop / reset veneers */
    {0x1025f142u,0x212048cbu},{0x1025f146u,0xf711386cu},              /* post 0x20 */
    {0x1025f166u,0x218048c2u},{0x1025f16au,0xf711386cu},              /* post 0x80 */
    {0x1025f470u,0xa285f304u},{0x1025f46cu,MSR_SVC},{0x102761c4u,MSR_REC},{0x102671c8u,MSR_ENC_PHASE},
    {0x1025d6d4u,0xf0022002u},{0x1025d6d8u,0x2801f8afu},              /* evaluator reads word 2 */
    {0x1025f838u,0x316c491eu},{0x1025f83cu,0x0020f851u},{0x1025f8b4u,0xa285f298u}, /* word getter */
    {0x1017081eu,0xbc37f6c5u},{0x101f50ccu,0x4604b51cu},{0x104065a4u,0xbf03f5ceu}  /* delay, clock, getter */
};
static uint32_t z7_msr_now(void)
{
    uint32_t time[2]={0,0};MSR_F(MSR_CLOCK,void,uint32_t *)(time);return time[1];
}
static void z7_msr_sleep(uint32_t ms) { MSR_F(MSR_DELAY,void,uint32_t)(ms); }
static uint32_t z7_msr_get(uint32_t key) { return MSR_F(MSR_GET,uint32_t,uint32_t)(key); }
static void z7_msr_event(uint32_t kind,uint32_t aux,int32_t tv,int32_t floor)
{
    struct msr_header *h=&z7_msr_log.h;
    struct msr_event *e=&z7_msr_log.e[h->events%MSR_EVENTS];
    e->ms=z7_msr_now();e->kind=(uint8_t)kind;e->state=MSR_B(MSR_STATE);e->aux=(uint8_t)aux;
    e->flags=(uint8_t)((z7_msr_owned ? 1u : 0u)|(z7_msr_episode ? 2u : 0u)|(z7_msr_movie ? 4u : 0u)|
        (z7_msr_mode_m ? 8u : 0u)|(MSR_W(MSR_REC) ? 16u : 0u)|(MSR_B(MSR_ENC_PHASE) ? 32u : 0u)|(z7_msr_fault ? 64u : 0u));
    e->tv=(int16_t)tv;e->floor=(int16_t)floor;
    ++h->events;z7_msr_last_event_ms=e->ms;
}
static void z7_msr_set_fault(uint32_t fault,int32_t tv)
{
    if (!z7_msr_fault) z7_msr_fault=fault;
    z7_msr_log.h.fault=z7_msr_fault;
    z7_msr_event(fault==MSR_FAULT_STUCK ? MSR_EV_STUCK : fault==MSR_FAULT_FOREIGN ? MSR_EV_FOREIGN :
        fault==MSR_FAULT_FIGHT ? MSR_EV_FIGHT : MSR_EV_PUBLISH_ERROR,fault,tv,0);
}
static void z7_msr_init(void)
{
    struct msr_header *h=&z7_msr_log.h;
    h->magic=0x524d375au;h->version=1;h->header_bytes=sizeof(*h);h->capacity=MSR_EVENTS;
    uint32_t ok=1;
    for (uint32_t i=0;i<sizeof(z7_msr_guards)/sizeof(z7_msr_guards[0]);++i)
        if (MSR_W(z7_msr_guards[i][0])!=z7_msr_guards[i][1]) ok=0;
    if (ok) {
        for (uint32_t i=0;i<MSR_ROWS;++i)
            if (MSR_W(MSR_RANGES+32u*i)==MSR_ID) { z7_msr_index=i;break; }
        if (z7_msr_index>=MSR_ROWS) ok=0;
    }
    /* Stock never writes reason word 2: a nonzero word here is not ours. */
    if (ok && MSR_W(MSR_LEVER)) { ok=0;z7_msr_fault=MSR_FAULT_FOREIGN; }
    if (!ok && !z7_msr_fault) z7_msr_fault=MSR_FAULT_GUARD;
    z7_msr_guard=ok;h->guard=ok;h->fault=z7_msr_fault;z7_msr_ready=1;
    z7_msr_event(MSR_EV_START,ok,(int32_t)MSR_W(MSR_TV),0);
}
/* The 0x20b row, or 0 if its header is not a sane list. */
static volatile uint32_t *z7_msr_row(void)
{
    if (z7_msr_index>=MSR_ROWS) return 0;
    volatile uint32_t *r=(volatile uint32_t *)(uintptr_t)(MSR_RANGES+32u*z7_msr_index);
    uint32_t count=r[2],values=r[3],cap=r[4];
    if (r[0]!=MSR_ID || !count || count>cap || cap>128u || (values&3u) ||
        values<0xa1800000u || values>0xa4000000u-4u*cap) return 0;
    return r;
}
static int32_t z7_msr_first(volatile uint32_t *r) { return ((const volatile int32_t *)(uintptr_t)r[3])[0]; }
static uint32_t z7_msr_row_equals(volatile uint32_t *r,const int32_t *list,uint32_t count)
{
    if (!r || !count || r[2]!=count || (r[1]&255u)!=z7_msr_flag) return 0;
    const volatile int32_t *v=(const volatile int32_t *)(uintptr_t)r[3];
    for (uint32_t i=0;i<count;++i) if (v[i]!=list[i]) return 0;
    return 1;
}
static uint32_t z7_msr_ours(void)
{
    return z7_msr_list_count && z7_msr_row_equals(z7_msr_row(),z7_msr_list,z7_msr_list_count);
}
/* A stock 24/25/30p list: settable, ascending, first 1/25 or 1/30 (1/3 or 1/2 steps). */
static uint32_t z7_msr_native_ok(volatile uint32_t *r)
{
    if (!r || (r[1]&255u) || r[2]<2u || r[2]+MSR_ADDED>r[4] || r[2]+MSR_ADDED>MSR_MAX) return 0;
    const volatile int32_t *v=(const volatile int32_t *)(uintptr_t)r[3];
    int32_t first=v[0];
    if (first!=108 && first!=112 && first!=120) return 0;
    for (uint32_t i=1;i<r[2];++i) if (v[i]<=v[i-1] || v[i]>312) return 0;
    return 1;
}
static uint32_t z7_msr_publish(const int32_t *list,uint32_t count)
{
    z7_msr_desc.id=MSR_ID;z7_msr_desc.flag=(uint8_t)z7_msr_flag;z7_msr_desc.count=count;z7_msr_desc.values=list;
    uint32_t r=MSR_F(MSR_PUBLISH,uint32_t,struct msr_desc *)(&z7_msr_desc);
    if (!r) { ++z7_msr_log.h.publish_errors;return 0; }
    if (!z7_msr_row_equals(z7_msr_row(),list,count)) { ++z7_msr_log.h.readbacks;z7_msr_event(MSR_EV_READBACK,count,0,0); }
    return 1;
}
static void z7_msr_restore(int32_t tv)
{
    if (z7_msr_publish(z7_msr_stock,z7_msr_stock_count)) {
        z7_msr_row_key=0;   /* our own restore is not a native rewrite */
        ++z7_msr_log.h.restores;z7_msr_event(MSR_EV_RESTORE,z7_msr_stock_count,tv,z7_msr_stock[0]);
    } else z7_msr_set_fault(MSR_FAULT_PUBLISH,tv);
}
static void z7_msr_widen(volatile uint32_t *r,uint32_t now,int32_t tv)
{
    if (now-z7_msr_fight_ms>=MSR_FIGHT_WINDOW_MS) { z7_msr_fight_ms=now;z7_msr_fight_count=0; }
    if (++z7_msr_fight_count>MSR_FIGHT_WIDENS) { z7_msr_set_fault(MSR_FAULT_FIGHT,tv);return; }
    const volatile int32_t *v=(const volatile int32_t *)(uintptr_t)r[3];
    uint32_t count=r[2];
    z7_msr_flag=r[1]&255u;
    for (uint32_t i=0;i<count;++i) z7_msr_stock[i]=v[i];
    z7_msr_stock_count=count;
    for (uint32_t i=0;i<MSR_ADDED;++i) z7_msr_list[i]=z7_msr_added[i];
    for (uint32_t i=0;i<count;++i) z7_msr_list[MSR_ADDED+i]=z7_msr_stock[i];
    z7_msr_list_count=count+MSR_ADDED;z7_msr_widen_ms=now;
    if (z7_msr_publish(z7_msr_list,z7_msr_list_count)) {
        z7_msr_row_key=1u;
        ++z7_msr_log.h.widens;z7_msr_event(MSR_EV_WIDEN,z7_msr_list_count,tv,z7_msr_stock[0]);
    } else z7_msr_set_fault(MSR_FAULT_PUBLISH,tv);
}
/* Post the service's stop then reset event, only for a refused start of ours. */
static uint32_t z7_msr_recover(void)
{
    uint32_t state=MSR_B(MSR_STATE);
    if ((state!=1u && state!=2u) || MSR_W(MSR_REC) || MSR_B(MSR_ENC_PHASE) || MSR_W(MSR_LEVER)!=1u) return 0;
    MSR_F(MSR_STOP,void,void)();
    MSR_F(MSR_RESET,void,void)();
    ++z7_msr_log.h.posts;
    return 1;
}
static uint32_t z7_msr_is_added(int32_t tv)
{
    for (uint32_t i=0;i<MSR_ADDED;++i) if (tv==z7_msr_added[i]) return 1;
    return 0;
}
/* List upkeep, every 100 ms: widen in movie mode M, restore otherwise. */
static void z7_msr_list_step(uint32_t now,int32_t tv,uint32_t recording)
{
    volatile uint32_t *r=z7_msr_row();
    uint32_t movie=z7_msr_get(MSR_PROP_MOVIE)==1u,mode_m=z7_msr_get(MSR_PROP_MODE)==MSR_MODE_M;
    if (movie!=z7_msr_movie || mode_m!=z7_msr_mode_m) {
        z7_msr_movie=movie;z7_msr_mode_m=mode_m;z7_msr_event(MSR_EV_MODE,movie|mode_m<<1,tv,0);
    }
    if (z7_msr_list_count && z7_msr_row_equals(r,z7_msr_list,z7_msr_list_count)) {
        z7_msr_row_key=1u;  /* while ours, any native rewrite counts as a change and settles */
        if (!movie || !mode_m || recording || z7_msr_fault) z7_msr_restore(tv);
        return;
    }
    /* The row is native. Track when it last changed, so a recompute settles first. */
    uint32_t key=0;
    if (r) {
        const volatile int32_t *v=(const volatile int32_t *)(uintptr_t)r[3];
        key=(r[2]*0x9e3779b1u)^(r[1]&255u)^((uint32_t)v[0]*0x85ebca6bu)^(uint32_t)v[r[2]-1u]^(r[3]<<1);
    }
    if (key!=z7_msr_row_key) {
        if (z7_msr_list_count && z7_msr_row_key) { ++z7_msr_log.h.natives;z7_msr_event(MSR_EV_NATIVE,r ? r[2] : 0,tv,r ? z7_msr_first(r) : 0); }
        z7_msr_row_key=key;z7_msr_row_ms=now;
    }
    if (!movie || !mode_m || recording || z7_msr_fault || z7_msr_episode) return;
    if (now-z7_msr_busy_ms<MSR_IDLE_MS || now-z7_msr_row_ms<MSR_SETTLE_MS) return;
    if (z7_msr_widen_ms && now-z7_msr_widen_ms<MSR_WIDEN_GAP_MS) return;
    if (z7_msr_native_ok(r)) z7_msr_widen(r,now,tv);
}
/* One poll: lever, refusal watch and recovery every call; list every 100 ms.
 * Returns nonzero while the fast poll must keep running. */
__attribute__((noinline,used)) static uint32_t z7_msr_poll(void)
{
    if (!z7_msr_ready) z7_msr_init();
    struct msr_header *h=&z7_msr_log.h;
    uint32_t now=z7_msr_now();
    ++h->polls;
    if (z7_msr_looping && now-z7_msr_last_poll>h->max_gap_ms) h->max_gap_ms=now-z7_msr_last_poll;
    z7_msr_last_poll=now;
    if (!z7_msr_guard) return 0;
    int32_t tv=(int32_t)MSR_W(MSR_TV);
    uint32_t state=MSR_B(MSR_STATE),rec=MSR_W(MSR_REC),phase=MSR_B(MSR_ENC_PHASE),lever=MSR_W(MSR_LEVER);
    uint32_t idle=!state && !rec && !phase,recording=rec || phase;
    if (!idle) z7_msr_busy_ms=now;
    volatile uint32_t *r=z7_msr_row();
    uint32_t ours=z7_msr_list_count && z7_msr_row_equals(r,z7_msr_list,z7_msr_list_count);
    /* The native slowest value: the saved stock while our list is up, else the row's first. */
    int32_t floor=ours ? z7_msr_stock[0] : r ? z7_msr_first(r) : 0x7fff;
    uint32_t want=z7_msr_is_added(tv) && tv<floor;
    /* 1. Set our word: only while the service and recorder are idle. A word
     * that is nonzero but not ours (stock never writes it) is left alone. */
    if (want && z7_msr_fault!=MSR_FAULT_FOREIGN && !(z7_msr_owned && lever==1u)) {
        if (lever) z7_msr_set_fault(MSR_FAULT_FOREIGN,tv);
        else if (idle) {
            uint32_t again=z7_msr_owned;
            MSR_W(MSR_LEVER)=1u;z7_msr_owned=1;lever=1;++h->sets;z7_msr_slow_logged=0;
            z7_msr_event(MSR_EV_SET,again,tv,floor);
            if (MSR_B(MSR_STATE) || MSR_W(MSR_REC)) { ++h->set_races;z7_msr_event(MSR_EV_SET_RACE,0,tv,floor); }
        } else if (!z7_msr_slow_logged) { z7_msr_slow_logged=1;++h->slow_busy;z7_msr_event(MSR_EV_SLOW_BUSY,0,tv,floor); }
    }
    /* 2. Refusal watch: our word set, state 1 or 2, recorder never started. */
    uint32_t signature=z7_msr_owned && lever==1u && (state==1u || state==2u) && !rec && !phase;
    if (signature && z7_msr_fault!=MSR_FAULT_STUCK) {
        if (!z7_msr_episode) {
            z7_msr_episode=1;z7_msr_posts=0;z7_msr_seen_ms=now;++h->refusals;z7_msr_event(MSR_EV_REFUSED,state,tv,floor);
        } else if (!z7_msr_posts) {
            if (now-z7_msr_seen_ms>=MSR_RECOVER_MS && z7_msr_recover()) {
                z7_msr_posts=1;z7_msr_post_ms=now;z7_msr_event(MSR_EV_POST,1,tv,floor);
            }
        } else if (z7_msr_posts==1u) {
            if (now-z7_msr_post_ms>=MSR_REPEAT_MS && z7_msr_recover()) {
                z7_msr_posts=2;z7_msr_post_ms=now;++h->repeats;z7_msr_event(MSR_EV_POST,2,tv,floor);
            }
        } else if (now-z7_msr_post_ms>=MSR_STUCK_MS) {
            ++h->stuck;z7_msr_set_fault(MSR_FAULT_STUCK,tv);
        }
    } else if (z7_msr_episode && !signature) {
        z7_msr_episode=0;
        if (!state) { ++h->recoveries;z7_msr_event(MSR_EV_RECOVERED,z7_msr_posts,tv,(int32_t)(now-z7_msr_seen_ms)); }
        else { ++h->lost;z7_msr_event(MSR_EV_LOST,state,tv,floor); }
    }
    /* 3. Clear our word: after recovery, never while the service or recorder runs. */
    if (z7_msr_owned && !want && !z7_msr_episode && idle) {
        if (MSR_W(MSR_LEVER)==1u) MSR_W(MSR_LEVER)=0;
        z7_msr_owned=0;++h->clears;z7_msr_event(MSR_EV_CLEAR,0,tv,floor);
    }
    /* 4. List upkeep. */
    if (now-z7_msr_list_ms>=MSR_LIST_MS) { z7_msr_list_ms=now;z7_msr_list_step(now,tv,recording); }
    return z7_msr_movie || z7_msr_ours() || z7_msr_owned || z7_msr_episode;
}
static uint32_t z7_msr_mux_busy(void)
{
    return MSR_W(MSR_MUX_CONTROL)==MSR_MUX && (MSR_W(MSR_MUX_STATE) || MSR_W(MSR_MUX) ||
        MSR_W(MSR_MUX+0x50u) || MSR_W(MSR_MUX+0x64u));
}
/* Event log A:\Z7MSR.DAT: only while our list is not published and all is idle. */
__attribute__((noinline,used)) static void z7_msr_save(void)
{
    struct msr_header *h=&z7_msr_log.h;
    uint32_t now=z7_msr_now();
    if (h->saves+h->errors>=MSR_SAVE_LIMIT || h->events==z7_msr_written) return;
    if (now-z7_msr_last_event_ms<3000u || (h->saves+h->errors && now-z7_msr_save_ms<10000u)) return;
    if (z7_msr_ours() || z7_msr_episode || MSR_B(MSR_STATE) || MSR_W(MSR_REC) || MSR_B(MSR_ENC_PHASE) || z7_msr_mux_busy()) return;
    uint32_t bytes=sizeof(z7_msr_log),actual=0,events=h->events;z7_msr_save_ms=now;
    MSR_F(0x101e9f39u,void,const void *,uint32_t)(&z7_msr_log,bytes);
    uint32_t fd=MSR_F(0x1027c0dbu,uint32_t,const char *,uint32_t)("A:\\Z7MSR.DAT",0),r=fd;
    if ((int32_t)fd>=0) {
        r=MSR_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_msr_log,bytes,&actual);
        uint32_t closed=MSR_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++h->errors;else { ++h->saves;z7_msr_written=events; }
}
/* Resident module worker. While movie mode is on, our list is up, our word is
 * set or a recovery is pending, poll every 20 ms so a newly selected slow
 * speed is guarded before a record press reaches the start check. The other
 * workers still run about once a second from inside the loop. */
static void z7_msr_run(void (*other)(void))
{
    uint32_t last=z7_msr_now();
    while (z7_msr_poll()) {
        z7_msr_looping=1;
        uint32_t now=z7_msr_now();
        if (now-last>=1000u) { ++z7_msr_log.h.loops;z7_msr_save();other();last=z7_msr_now(); }
        z7_msr_sleep(MSR_POLL_MS);
    }
    z7_msr_looping=0;
    z7_msr_save();
    other();
}
#endif
