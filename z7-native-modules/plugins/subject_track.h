/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * Subject tracking, Custom Setting a16 (notes/SUBJECT_TRACKING.md).
 *
 * Design follows JKWTCN's MIT z7ii-extensions "Subject tracking"
 * (docs/subject-tracking.md at 126a292): no tracker of our own, only Nikon's
 * Auto-area tracking, the reticle that OK raises in Auto-area. The bindings
 * are independent Z7 work (notes/SUBJECT_TRACKING_RESEARCH.md):
 *
 *  - Nikon's tracking state 0x103E9FC7 returns 5 when the AF-area is not
 *    Auto-area, 0 or 1 with no reticle, 2 with the reticle up, 3 while
 *    tracking.
 *  - Nikon's enter 0x10296FC1 (the call its own OK handler 0x10366F63 makes
 *    in states 0/1, argument a zero byte) raises the reticle and returns
 *    non-zero on success. After a success the handler stores 2 in its GUI
 *    byte 0xA1828E76 through 0x10366F5B; Nikon's reconciler 0x1036FF67
 *    clears it once the tracker reports state 2, and the OK handler ignores
 *    keys while it is set. The module does the same, only after a success.
 *
 * With a16 ON, in photo mode, AF-C and Auto-area, on the shooting screen with
 * no menu or playback page open and neither half-press nor AF-ON held, the
 * module raises the reticle whenever Nikon's state is 0 or 1, as if OK had
 * been pressed. Half-press then tracks from the reticle and release returns
 * it, all Nikon's own behaviour. Any other AF-area mode, AF-S, MF or movie:
 * nothing. a16 OFF: nothing at all.
 *
 * Limits: at most one attempt per 500 ms; after three failures in a row, one
 * per 3 s. Nikon's GUI byte must be 0 (no change of Nikon's own in flight).
 * During a pixel-shift series nothing is done. Every stock word relied on is
 * checked (z7_stk_stock); any mismatch, or an unpublished a16 row, keeps a16
 * off. Saved in A:\Z7STK.DAT (16 bytes), OFF by default.
 * GUI task only (the display's before-update hook) for the tracker calls;
 * the module worker loads, checks and saves.
 */
#ifndef Z7_SUBJECT_TRACK_H
#define Z7_SUBJECT_TRACK_H
#include <stdint.h>
#define STK_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define STK_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define STK_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))

enum {
    STK_STATE=0x103e9fc7u,       /* Nikon's tracking state (GUI) */
    STK_ENTER=0x10296fc1u,       /* Nikon's enter tracking (GUI event 0x38) */
    STK_GUI_SET=0x10366f5bu,     /* stores Nikon's GUI tracking byte */
    STK_GUI_BYTE=0xa1828e76u,    /* 0 settled; 2 enter in flight (0xA1828E70 + 6) */
    STK_GET=0x104065a5u,         /* Nikon's property getter */
    STK_PAGES=0x10406239u,       /* GUI pages over the shooting screen */
    STK_MODE=0x1015ba57u,        /* (0x138D): 0 photo, 1 movie */
    STK_CLOCK=0x101f50cdu,       /* Nikon's millisecond clock (time[1]) */
    STK_HALF=0xa18b89e0u,        /* half-press held (trap_fire.h) */
    STK_AF_ON=0xa18b89e8u,       /* AF-ON held (af_on_function.h) */
    STK_PROP_FOCUS=0x567u, STK_AF_C=2u, STK_MOVIE_QUERY=0x138du,
    STK_RETRY_MS=500u, STK_BACKOFF_MS=3000u, STK_FAILS_BEFORE_BACKOFF=3u,
};
/* z7_stk_why: why the last update did not raise the reticle. */
enum { STK_WHY_RAISED=0u, STK_WHY_OFF=1u, STK_WHY_NOT_READY=2u, STK_WHY_PAGE=3u, STK_WHY_MOVIE=4u,
       STK_WHY_FOCUS=5u, STK_WHY_HELD=6u, STK_WHY_BUSY=7u, STK_WHY_GUI=8u, STK_WHY_STATE=9u,
       STK_WHY_WAIT=10u, STK_WHY_FAILED=11u };

volatile uint32_t z7_stk_on;                    /* a16: 0 OFF (default), 1 ON */
volatile uint32_t z7_stk_menu=0xffffffffu;      /* 0 once the a16 row is published */
volatile uint32_t z7_stk_status=0xffffffffu;    /* 0 checks passed; else first failing check */
volatile uint32_t z7_stk_ready;                 /* checks passed and row published */
volatile uint32_t z7_stk_updates, z7_stk_raised, z7_stk_failed, z7_stk_why, z7_stk_state;
static uint32_t z7_stk_last_ms, z7_stk_fails, z7_stk_attempted;

static const uint32_t z7_stk_stock[][2] = {
    /* state 0x103E9FC7 (whole) */
    {0x103e9fc4u,0xb510bd00u}, {0x103e9fc8u,0x6d84f5adu}, {0x103e9fccu,0x4120f240u},
    {0x103e9fd0u,0xf5864668u}, {0x103e9fd4u,0x2405fd55u}, {0x103e9fd8u,0xf04d4668u},
    {0x103e9fdcu,0xf89df8d9u}, {0x103e9fe0u,0x28060044u}, {0x103e9fe4u,0xf89dd119u},
    {0x103e9fe8u,0xb1100055u}, {0x103e9fecu,0xd00c2801u}, {0x103e9ff0u,0xf89de013u},
    {0x103e9ff4u,0xb1200056u}, {0x103e9ff8u,0xd0022802u}, {0x103e9ffcu,0xd0022801u},
    {0x103ea000u,0x2401e00au}, {0x103ea004u,0x2400e009u}, {0x103ea008u,0xf89de007u},
    {0x103ea00cu,0xb1400056u}, {0x103ea010u,0xd0082801u}, {0x103ea014u,0xd0062802u},
    {0x103ea018u,0x46202404u}, {0x103ea01cu,0x6d84f50du}, {0x103ea020u,0x2402bd10u},
    {0x103ea024u,0x2403e7f9u}, {0x103ea028u,0xb510e7f7u},
    /* enter 0x10296FC1 (whole) and its two literals */
    {0x10296fc0u,0x4606b57cu}, {0x10296fc4u,0x2501481au}, {0x10296fc8u,0x07c07800u},
    {0x10296fccu,0xf1ced001u}, {0x10296fd0u,0x4818f937u}, {0x10296fd4u,0x63842400u},
    {0x10296fd8u,0xf76c4630u}, {0x10296fdcu,0x2300f9fau}, {0x10296fe0u,0x461a4606u},
    {0x10296fe4u,0x20384601u}, {0x10296fe8u,0x94019400u}, {0x10296fecu,0xfc89f168u},
    {0x10296ff0u,0x2500b106u}, {0x10296ff4u,0xbd7c4628u},
    {0x10297030u,0xa181c988u}, {0x10297034u,0xa181c708u},
    /* GUI byte setter 0x10366F5B and its literal (0xA1828E7C - 0xC + 6) */
    {0x10366f58u,0x4956e507u}, {0x10366f5cu,0x7188390cu}, {0x103670b4u,0xa1828e7cu},
    /* core enter 0x102033D3 head */
    {0x102033d0u,0xb57ce7f8u}, {0x102033d4u,0x24017800u}, {0x102033d8u,0xfdb2f76au},
    {0x102033dcu,0x2000b1d0u},
    /* property getter, page count, photo/movie (as af_on_function.h), ms clock */
    {0x104065a4u,0xbf03f5ceu},
    {0x10406238u,0x68004801u}, {0x1040623cu,0xbe93f6deu}, {0x10406240u,0xa181f91cu},
    {0x1015ba54u,0xa128bbe0u}, {0x1015ba58u,0x32f9f640u}, {0x1015ba5cu,0xba49f014u},
    {0x101f50ccu,0x4604b51cu}, {0x101f50d0u,0x90002000u},
};
static uint32_t z7_stk_mismatch(void)
{
    for (uint32_t i=0;i<sizeof(z7_stk_stock)/sizeof(z7_stk_stock[0]);++i)
        if (STK_W(z7_stk_stock[i][0])!=z7_stk_stock[i][1]) return 1u+i;
    return 0;
}
static uint32_t z7_stk_now(void)
{
    uint32_t time[2]={0,0};
    STK_F(STK_CLOCK,void,uint32_t *)(time);
    return time[1];
}
#ifdef Z7_PIXEL_NIKON_MENU
static uint32_t z7_pn_busy(void);
#define STK_BUSY() z7_pn_busy()
#else
#define STK_BUSY() 0u
#endif

/* GUI task, once per shooting-display update. */
__attribute__((noinline)) static void z7_stk_gui(void)
{
    ++z7_stk_updates;
    uint32_t why;
    if (!__atomic_load_n(&z7_stk_on,__ATOMIC_ACQUIRE)) why=STK_WHY_OFF;
    else if (!__atomic_load_n(&z7_stk_ready,__ATOMIC_ACQUIRE)) why=STK_WHY_NOT_READY;
    else if (STK_F(STK_PAGES,uint32_t,void)()) why=STK_WHY_PAGE;
    else if (STK_F(STK_MODE,uint32_t,uint32_t)(STK_MOVIE_QUERY)) why=STK_WHY_MOVIE;
    else if (STK_F(STK_GET,uint32_t,uint32_t)(STK_PROP_FOCUS)!=STK_AF_C) why=STK_WHY_FOCUS;
    else if (STK_W(STK_HALF) || STK_W(STK_AF_ON)) why=STK_WHY_HELD;
    else if (STK_BUSY()) why=STK_WHY_BUSY;
    else if (STK_B(STK_GUI_BYTE)) why=STK_WHY_GUI;
    else {
        uint32_t state=STK_F(STK_STATE,uint32_t,void)();
        z7_stk_state=state;
        if (state>1u) why=STK_WHY_STATE;   /* not Auto-area, reticle up, tracking, or unknown */
        else {
            uint32_t now=z7_stk_now();
            uint32_t wait=z7_stk_fails>=STK_FAILS_BEFORE_BACKOFF ? STK_BACKOFF_MS : STK_RETRY_MS;
            if (z7_stk_attempted && now-z7_stk_last_ms<wait) why=STK_WHY_WAIT;
            else {
                uint8_t arg=0;
                z7_stk_attempted=1;z7_stk_last_ms=now;
                if (STK_F(STK_ENTER,uint32_t,uint8_t *)(&arg)) {
                    STK_F(STK_GUI_SET,void,uint32_t)(2u);
                    ++z7_stk_raised;z7_stk_fails=0;why=STK_WHY_RAISED;
                } else { ++z7_stk_failed;++z7_stk_fails;why=STK_WHY_FAILED; }
            }
        }
    }
    z7_stk_why=why;
}

/* z7_main, after the a16 row is published (or not). */
__attribute__((noinline)) static void z7_stk_publish(void)
{
    uint32_t status=z7_stk_menu ? 0x300u : z7_stk_mismatch();
    z7_stk_status=status;
    __atomic_store_n(&z7_stk_ready,status ? 0u : 1u,__ATOMIC_RELEASE);
}

/* a16 is saved in its own 16-byte file, A:\Z7STK.DAT, by the module worker
 * after the value has been stable for two worker ticks. No file or a damaged
 * one: OFF. Same format as a15's Z7WAD.DAT. */
enum { STK_MAGIC=0x4b53375au /* "Z7SK" */, STK_VERSION=1u };
volatile uint32_t z7_stk_loaded, z7_stk_saves, z7_stk_errors;
static uint32_t z7_stk_saved, z7_stk_observed, z7_stk_quiet, z7_stk_retry;
static _Alignas(64) uint32_t z7_stk_record[16];
static const char z7_stk_path[]="A:\\Z7STK.DAT";
static uint32_t z7_stk_check(uint32_t s) { return STK_MAGIC^(STK_VERSION<<8)^s*0x9e3779b1u; }
static void z7_stk_load(void)
{
    z7_stk_loaded=2u;
    uint32_t fd=STK_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_stk_path,0,0),actual=0;
    if ((int32_t)fd>=0) {
        STK_F(0x101e9f77u,void,void *,uint32_t)(z7_stk_record,sizeof(z7_stk_record));
        uint32_t r=STK_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_stk_record,sizeof(z7_stk_record),&actual);
        STK_F(0x101e9f77u,void,void *,uint32_t)(z7_stk_record,sizeof(z7_stk_record));
        uint32_t closed=STK_F(0x1027bfcdu,uint32_t,uint32_t)(fd),s=z7_stk_record[2];
        if (!r && !closed && actual==16u && z7_stk_record[0]==STK_MAGIC && z7_stk_record[1]==STK_VERSION &&
            s<=1u && z7_stk_record[3]==z7_stk_check(s)) { z7_stk_on=s; z7_stk_loaded=1u; }
    }
    z7_stk_saved=z7_stk_observed=z7_stk_on;
}
static void z7_stk_save(void)
{
    uint32_t s=z7_stk_on;
    if (s==z7_stk_saved) return;
    if (s!=z7_stk_observed) { z7_stk_observed=s; z7_stk_quiet=0; return; }
    if (z7_stk_quiet<2u) { ++z7_stk_quiet; return; }
    if (z7_stk_retry) { --z7_stk_retry; return; }
    z7_stk_record[0]=STK_MAGIC; z7_stk_record[1]=STK_VERSION; z7_stk_record[2]=s; z7_stk_record[3]=z7_stk_check(s);
    STK_F(0x101e9f39u,void,const void *,uint32_t)(z7_stk_record,sizeof(z7_stk_record));
    uint32_t fd=STK_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_stk_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=STK_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_stk_record,16u,&actual);
        uint32_t closed=STK_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=16u)) r=1u;
    }
    if (!r) { z7_stk_saved=s; ++z7_stk_saves; } else { ++z7_stk_errors; z7_stk_retry=5u; }
}
/* Module worker: load once, then save changes. */
__attribute__((noinline)) static void z7_stk_worker(void)
{
    if (!z7_stk_loaded) z7_stk_load();
    z7_stk_save();
}
#endif
