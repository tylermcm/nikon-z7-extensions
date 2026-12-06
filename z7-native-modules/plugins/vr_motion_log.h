/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * RAM-ONLY body-VR (IBIS) motion logger, for Gyroflow and the IBIS study
 * (.private/research/20261206-gyroflow/LOGGER-DESIGN.md, LOGGER-SAFETY.md).
 *
 * Nikon's body-VR task keeps its own history of the stabilizer's measured
 * sensor position in main RAM: eight request slots, each with a microsecond
 * request time (0xA235B690) and four samples per axis 8 ms apart (axis 0 =
 * -X, axis 1 = -(Y1+Y2)/2, axis 2 = roll; 0xA235B6D0/B750/B7D0), filled from
 * the chip's D0 replies. This module only COPIES that RAM. It sends nothing
 * to the stabilizer chip: no BodyVr request, no F040/F041, no command or
 * queue call. Native calls: the millisecond clock 0x101F50CD (z7_pn_now), the
 * microsecond time 0x101B329C (counter / 48, no side effects), the delay
 * 0x1017081F and the card file calls open/create/write/close/clean.
 *
 * Read rule (Codex REPORT-02, checked against the C 3.80 code): response
 * counters P/C/W at 0xA18B6070/74/78 and slot index J at 0xA18B5928, read
 * before and after two copies; P == C, W == 0, J < 8 and all unchanged, and
 * the two copies equal, else the poll is skipped. Slot J is never used (its
 * time can be newer than its samples). A batch is stored once, found by its
 * (slot, request time); seen again later with another interval byte, the
 * stored byte is updated (flag COUNT_REVISED); with other samples, the stored
 * batch is flagged CONTRADICT. Batches of a session's first accepted poll are
 * flagged FIRST: they may predate the session and their continuity is not
 * claimed. Heartbeats and raw snapshots are single unguarded copies:
 * diagnostics only, never motion data.
 *
 * Sessions: from the worker tick that sees a half or full press, a capture or
 * movie recording, until 0.5 s after all of them have ended (stills at most
 * 30 s from the start or the end of a recording; recording until the buffer
 * is full). A session that ends idle allows the next press at once (build
 * aba07955 waited for a worker tick without a press, so a press within
 * about 1 s of a session's end was missed whole). Recording is the recorder phase byte
 * (0xA18152DC: 0, 1 while recording, 3 for about a second at stop, 0; seen
 * on camera by the movie shutter log). The recorder word 0xA18E2A5C (desk
 * map only) is logged in state bit 5 but no longer counts (camera run 1
 * saved nothing after movie mode; a word staying set is one explanation).
 * The capture byte and the capture-pending word always count in photo mode.
 * In movie mode (movie byte set), set and with both raw values unchanged for
 * 60 s, they are taken as stuck (header stuck bits and time) and stop
 * counting until a raw value changes or movie mode ends. A session polls
 * every 10 ms and runs the trap log and persistence worker steps once a
 * second after they last finished, as the host's delay(1000) does (they keep
 * their own behavior, their own saves included, as in the base build). The host's own per-tick step
 * waits for the session, so no session starts in the first 5 s. The worker
 * sees a press up to about 1 s late; Nikon's history reaches about 0.22 s
 * back. Outside sessions: one heartbeat per worker tick (counters, newest
 * request time and samples, camera state): every tick for 512 ticks, then
 * every 8th tick or on a state change.
 *
 * No session while Pixel shift is on or running, a merge runs, the trap is
 * armed or owes a release, or a VR move test runs or is owed; any of these
 * ends a session. Firmware check first: FNV-1a hashes of 19 code ranges (134
 * words: Nikon's reply handler and its literals, the request builder, the
 * microsecond time and its divide helper, the recorder word and phase users,
 * clock, delay and file entries) plus the literal values; a mismatch turns
 * the module off before any RAM read or file call. File: A:\Z7VRMOT.DAT, or
 * the first free of Z7VRMOT1..9.DAT, named about 5 s after start, then saved
 * at once (a first save, whatever it holds). Naming and every save of this
 * module wait for: no session, press, capture, recording or pixel-shift/merge
 * job, 3 s after the last recording seen, logger streams quiet 3 s. Saves
 * are 15 s apart after new session data, 120 s apart for heartbeats only, at
 * most 60 per power-on. File version 2: header word 0xEC = stuck bits
 * (state bits 2 and 3, movie mode only), 0xF0 = when they were last taken
 * as stuck.
 */
#ifndef Z7_VR_MOTION_LOG_H
#define Z7_VR_MOTION_LOG_H
#include <stdint.h>
#if !defined(Z7_TRAP_FIRE) || !defined(Z7_PIXEL_NIKON_MENU) || !defined(Z7_VR_RESTORE) || !defined(Z7_TRAP_LOG)
#error "The VR motion logger builds on the trap-fire line only"
#endif
#if defined(Z7_VR_SURVEY) || defined(Z7_VR_WRITE)
#error "The VR motion logger never shares a build with the F040 survey or the write test"
#endif

#define VMO_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define VMO_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define VMO_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
#define VMO_DMB() __asm__ volatile("dmb sy" ::: "memory")
enum {
    /* Nikon's body-VR history (read only). */
    VMO_TS=0xa235b690u, VMO_AX0=0xa235b6d0u, VMO_AX1=0xa235b750u, VMO_AX2=0xa235b7d0u, VMO_COUNTS=0xa235b850u,
    VMO_J=0xa18b5928u, VMO_P=0xa18b6070u, VMO_C=0xa18b6074u, VMO_WB=0xa18b6078u,
    VMO_RAW=0xa23630b4u, VMO_RAW_BYTES=3u*0xc0u,
    /* Camera state (read only), as the survey, movie_slow_range.h and the trap. */
    VMO_HALF=0xa18b89e0u, VMO_FULL=0xa18b89e4u, VMO_CAPTURE=0xa18b83c0u, VMO_CAPTURE_SLOT=0xa238bb28u,
    VMO_MOVIE=0xa201d510u, VMO_REC=0xa18e2a5cu, VMO_PHASE=0xa18152dcu,
    VMO_RAM_VR=0xa24e33fcu, VMO_RAM_FOCAL=0xa24e25a8u, VMO_RAM_LENS=0xa24e2600u,
    /* Native calls. */
    VMO_US=0x101b329du, VMO_DELAY=0x1017081fu,
    VMO_OPEN=0x1027bfa3u, VMO_CREATE=0x1027c0dbu, VMO_WRITE=0x1027c049u, VMO_CLOSE=0x1027bfcdu, VMO_CLEAN=0x101e9f39u,
    /* Sizes and timing. */
    VMO_NAMES=10u, VMO_DATA=229376u, VMO_TICKS=768u, VMO_RESERVE=1024u,
    VMO_POLL_MS=10u, VMO_TAIL_MS=500u, VMO_STILL_MAX_MS=30000u, VMO_YIELD_MS=1000u, VMO_SNAP_MS=5000u,
    VMO_BOOT_MS=5000u, VMO_QUIET_MS=3000u, VMO_REC_QUIET_MS=3000u, VMO_STUCK_MS=60000u,
    VMO_SAVE_GAP_MS=15000u, VMO_TICK_SAVE_GAP_MS=120000u, VMO_MAX_SAVES=60u,
    VMO_DENSE_TICKS=512u, VMO_TICK_EVERY=8u, VMO_MAX_DC=7u,
    VMO_MAGIC=0x4d56375au /* "Z7VM" */, VMO_VERSION=2u
};
/* Record types in the data area; every record starts with type, words (its
 * length in 32-bit words). */
enum { VMO_R_SESSION=1u, VMO_R_EVENT=2u, VMO_R_BATCH=3u, VMO_R_SNAP=4u };
enum { VMO_E_START=1u, VMO_E_END=2u, VMO_E_STATE=3u, VMO_E_OVERRUN=4u };   /* OVERRUN: state = C delta */
enum { VMO_END_IDLE=1u, VMO_END_CAP=2u, VMO_END_GATE=3u, VMO_END_FULL=4u };
/* Batch flags: first accepted poll of a session (may predate it), a sample
 * reads -32768 (chip not in mode 8), the poll saw C advance by more than 7,
 * Nikon later changed the slot's interval byte (updated here), the same
 * (slot, time) was later seen with other samples (kept as first stored). */
enum { VMO_B_FIRST=1u, VMO_B_INVALID=2u, VMO_B_OVERRUN=4u, VMO_B_COUNT_REVISED=8u, VMO_B_CONTRADICT=16u };
/* State word: press/capture/movie bits, VR mode in bits 8..15, gates << 16. */
enum { VMO_S_HALF=1u<<0, VMO_S_FULL=1u<<1, VMO_S_CAPTURE=1u<<2, VMO_S_SLOT=1u<<3, VMO_S_MOVIE=1u<<4,
       VMO_S_REC=1u<<5, VMO_S_PHASE=1u<<6, VMO_S_SESSION=1u<<7 };
#define VMO_S_ACTIVE (VMO_S_HALF|VMO_S_FULL|VMO_S_CAPTURE|VMO_S_SLOT|VMO_S_PHASE)   /* REC: logged only */
#define VMO_S_RECORDING VMO_S_PHASE
#define VMO_S_HELD (VMO_S_CAPTURE|VMO_S_SLOT)   /* movie mode: raw values unchanged 60 s = stuck */
enum { VMO_G_PIXEL=1u<<0, VMO_G_VR=1u<<1, VMO_G_MERGE=1u<<2, VMO_G_TRAP=1u<<3 };
/* Header flags. */
enum { VMO_NATIVE=1u<<0, VMO_OFF=1u<<1, VMO_FULL_DATA=1u<<2, VMO_NAMED=1u<<3, VMO_NO_NAME=1u<<4,
       VMO_TICKS_FULL=1u<<5, VMO_SAVES_USED=1u<<6 };

struct z7_vmo_header {                                   /* file offset 0 */
    uint32_t magic, version, header_bytes, data_offset;           /* 0x00 */
    uint32_t file_bytes, data_used, data_size, records;           /* 0x10 */
    uint32_t flags, boot_ms, boot_us_lo, boot_us_hi;              /* 0x20 */
    uint32_t now_ms, ticks, sessions, batches;                    /* 0x30 */
    uint32_t polls, accepted, busy, unstable;                     /* 0x40 */
    uint32_t overruns, invalid, snaps, events;                    /* 0x50 */
    uint32_t saves, save_errors, last_save_ms, file_index;        /* 0x60: 0 Z7VRMOT.DAT, k Z7VRMOTk.DAT */
    uint32_t tick_count, tick_bytes, tick_offset, max_poll_gap_ms;/* 0x70 */
    uint32_t gated_sessions, yields, marker_ms, last_session_ms;  /* 0x80 */
    uint32_t c_first, c_last, now_us_lo, now_us_hi;               /* 0x90 */
    uint32_t addresses[16];                                       /* 0xA0: the RAM this build reads */
    uint32_t contradictions, count_revisions, early_ticks, stuck;   /* 0xE0; early_ticks: active ticks in the first 5 s; stuck: held bits taken as stuck */
    uint32_t stuck_ms;                                            /* 0xF0: when held bits were last taken as stuck */
    uint32_t reserved[195];                                       /* 0xF4 */
};
_Static_assert(sizeof(struct z7_vmo_header)==0x400,"motion header");
struct z7_vmo_tick {                 /* heartbeat, 40 bytes, at file offset 0x400 */
    uint32_t ms, us, p, c, ts, state, lens;   /* ts: low word of the newest completed request time */
    uint16_t focal; uint8_t vr, j;            /* j: slot index, bit 7 = W set */
    int16_t x, y, z, pad;                     /* newest sample per axis of that slot */
};
_Static_assert(sizeof(struct z7_vmo_tick)==40,"motion tick");
struct z7_vmo_batch {                /* one D0 reply as Nikon stored it, 36 bytes */
    uint8_t type, words, slot, count;         /* count: Nikon's interval byte for the slot */
    uint32_t ts;                              /* request time, low 32 bits of microseconds */
    uint16_t c, flags;                        /* Nikon's completion count (low 16 bits) when copied */
    int16_t s[3][4];                          /* per axis, Nikon's element order: 0 = t-24 ms .. 3 = t */
};
_Static_assert(sizeof(struct z7_vmo_batch)==36,"motion batch");
struct z7_vmo_event {
    uint8_t type, words; uint16_t kind;
    uint32_t ms, us, state, c;
    uint8_t j, w, p_minus_c, aux;
};
_Static_assert(sizeof(struct z7_vmo_event)==24,"motion event");
struct z7_vmo_session {
    uint8_t type, words; uint16_t index;
    uint32_t start_ms, end_ms, start_us_lo, start_us_hi, end_us_lo, end_us_hi;
    uint32_t start_state, end_state, end_reason, polls, accepted, busy, unstable, batches;
    uint32_t overruns, invalid, c_start, c_end, max_dc, max_poll_gap_ms, snaps;
};
_Static_assert(sizeof(struct z7_vmo_session)==88,"motion session");
struct z7_vmo_snap {                 /* Nikon's three raw reply cache entries (0xA23630B4, 3 x 0xC0) */
    uint8_t type, words; uint16_t index;
    uint32_t ms, us, p, c, w, j;
    uint8_t raw[VMO_RAW_BYTES];
};
_Static_assert(sizeof(struct z7_vmo_snap)==604,"motion snapshot");
struct z7_vmo_copy { uint64_t ts[8]; int16_t v[8][3][4]; uint8_t count[8]; };
struct z7_vmo_ctl { uint32_t p, c, w, j; };

static _Alignas(64) struct {
    struct z7_vmo_header h;
    struct z7_vmo_tick tick[VMO_TICKS];
    uint8_t data[VMO_DATA];
} z7_vmo_file;
#define VMO_H z7_vmo_file.h
_Static_assert(sizeof(struct z7_vmo_header)+sizeof(struct z7_vmo_tick)*VMO_TICKS==0x7c00u,"motion data offset");
static char z7_vmo_path[16];
static struct z7_vmo_copy z7_vmo_a, z7_vmo_b;
static uint64_t z7_vmo_seen[8];
static uint32_t z7_vmo_started, z7_vmo_off, z7_vmo_named, z7_vmo_marker, z7_vmo_dirty, z7_vmo_tick_dirty;
static uint32_t z7_vmo_full, z7_vmo_latch, z7_vmo_rec_ms, z7_vmo_tick_state, z7_vmo_have_c, z7_vmo_last_c;
static uint32_t z7_vmo_first, z7_vmo_seen_at[8];   /* seen_at: 1 + offset of the slot's stored batch */
static uint32_t z7_vmo_held_cap, z7_vmo_held_slot, z7_vmo_held_ms, z7_vmo_stuck;   /* raw values, since when, bits taken as stuck */

/* Nikon's code, as in the C 3.80 image: FNV-1a over 32-bit words of each
 * range (tools/audit_z7_vr_motion.py recomputes them from the stock image),
 * then the literal values this module relies on. */
static uint32_t z7_vmo_fnv(uint32_t a, uint32_t n)
{
    uint32_t h=0x811c9dc5u;
    for (uint32_t i=0;i<n;++i) { h^=VMO_W(a+4u*i); h*=0x01000193u; }
    return h;
}
static uint32_t z7_vmo_native_ok(void)
{
    static const uint32_t range[][3]={
        {0x100b678cu,61u,0xde298c84u},   /* reply handler: P++, W=1, bases, sample/count stores, W=0, C++, J */
        {0x100b69a0u,7u,0x192873bau},    /* handler literals: P/C/W base, raw cache, J, ts base */
        {0x100b6af8u,9u,0x35d70b50u},    /* request builder: ts[J] = time() before submit */
        {0x100b6dd0u,2u,0xc09ae985u},    /* builder literals: J, ts base */
        {0x100f1780u,2u,0x7575d81du},    /* time veneer */
        {0x101b329cu,6u,0x593fe0fdu},    /* time: counter / 48, store, return */
        {0x10238f48u,16u,0x01c7d322u},   /* 64-bit divide helper entry */
        {0x102760c4u,3u,0x2dc4390au},    /* recorder word reader */
        {0x10276150u,3u,0xbff63880u},    /* recorder word clear */
        {0x102761c4u,1u,0xdff705dbu},    /* recorder literal */
        {0x10266eacu,9u,0x243fecbcu},    /* recorder phase byte users */
        {0x102671c8u,1u,0x716d045bu},    /* phase literal */
        {0x101f50ccu,2u,0x64448b01u},    /* clock */
        {0x1017081cu,2u,0xcc499408u},    /* delay */
        {0x1027bfa0u,2u,0xc025357fu},    /* open */
        {0x1027c0d8u,2u,0x4d60e549u},    /* create */
        {0x1027c048u,2u,0x73682c09u},    /* write */
        {0x1027bfccu,2u,0x86e00911u},    /* close */
        {0x101e9f38u,2u,0xae2d865eu}     /* clean */
    };
    static const uint32_t literal[][2]={
        {0x100b69a0u,VMO_P-4u},{0x100b69b0u,VMO_RAW},{0x100b69b4u,VMO_J},{0x100b69b8u,VMO_TS},
        {0x100b6dd0u,VMO_J},{0x100b6dd4u,VMO_TS},{0x102761c4u,VMO_REC},{0x102671c8u,VMO_PHASE}
    };
    for (uint32_t i=0;i<sizeof(range)/sizeof(range[0]);++i)
        if (z7_vmo_fnv(range[i][0],range[i][1])!=range[i][2]) return 0;
    for (uint32_t i=0;i<sizeof(literal)/sizeof(literal[0]);++i)
        if (VMO_W(literal[i][0])!=literal[i][1]) return 0;
    return 1;
}
static void z7_vmo_sleep(uint32_t ms) { VMO_F(VMO_DELAY,void,uint32_t)(ms); }
static uint64_t z7_vmo_us(void)
{
    uint64_t t=0;
    VMO_F(VMO_US,void,uint64_t *)(&t);
    return t;
}
static uint32_t z7_vmo_gates(void)
{
    uint32_t g=0;
    if (z7_pn_mode|z7_pm_running|z7_pm_requested|z7_pn_job_active|z7_pn_full_pending|
        z7_pn_full_owned|z7_pn_exposure_owned) g|=VMO_G_PIXEL;
    if ((z7_vm_stage && z7_vm_stage!=3u) || Z7_VM_CLEANUP_PENDING()) g|=VMO_G_VR;
    if (z7_pmg_state==PMG_RUNNING || z7_pmg_request) g|=VMO_G_MERGE;
    if (z7_tf_armed|z7_tf_pending|z7_tf_owe_up|z7_tf_physical) g|=VMO_G_TRAP;
    return g;
}
/* The state word. In movie mode, capture/slot bits whose raw values have not
 * changed for 60 s are cleared (taken as stuck until a value changes or movie
 * mode ends; recorded in the header). In photo mode they always count. */
static uint32_t z7_vmo_state(void)
{
    uint32_t cap=VMO_B(VMO_CAPTURE), slot=VMO_W(VMO_CAPTURE_SLOT);
    uint32_t st=(uint32_t)(VMO_W(VMO_HALF)!=0u) | (uint32_t)(VMO_W(VMO_FULL)!=0u)<<1 |
        (uint32_t)(cap!=0u)<<2 | (uint32_t)(slot!=0u)<<3 |
        (uint32_t)(VMO_B(VMO_MOVIE)!=0u)<<4 | (uint32_t)(VMO_W(VMO_REC)!=0u)<<5 |
        (uint32_t)(VMO_B(VMO_PHASE)!=0u)<<6 | (VMO_W(VMO_RAM_VR)&0xffu)<<8 | z7_vmo_gates()<<16;
    uint32_t now=z7_pn_now(), held=st&VMO_S_HELD;
    if (cap!=z7_vmo_held_cap || slot!=z7_vmo_held_slot || !(st&VMO_S_MOVIE)) {
        z7_vmo_held_cap=cap; z7_vmo_held_slot=slot; z7_vmo_held_ms=now; z7_vmo_stuck=0;
    } else if (held && !z7_vmo_stuck && now-z7_vmo_held_ms>=VMO_STUCK_MS) {
        z7_vmo_stuck=held; VMO_H.stuck|=held; VMO_H.stuck_ms=now; z7_vmo_tick_dirty=1;
    }
    return st&~z7_vmo_stuck;
}
/* Card traffic of our own or Nikon's: a press, capture, recording or the 3 s
 * after it, or a pixel-shift or merge job. Naming and saves wait for none. */
static uint32_t z7_vmo_card_block(uint32_t st, uint32_t now)
{
    return (st&VMO_S_ACTIVE) || now-z7_vmo_rec_ms<VMO_REC_QUIET_MS ||
        z7_pm_running || z7_pn_job_active || z7_pmg_state==PMG_RUNNING || z7_pmg_request;
}
static void z7_vmo_ctl(struct z7_vmo_ctl *k)
{
    VMO_DMB();
    k->p=VMO_W(VMO_P); k->w=VMO_W(VMO_WB); k->c=VMO_W(VMO_C); k->j=VMO_B(VMO_J);
    VMO_DMB();
}
/* Copy the seven usable slots (all but j); slot j keeps time 0. */
static uint32_t z7_vmo_take(struct z7_vmo_copy *s, uint32_t j)
{
    for (uint32_t k=0;k<8u;++k) {
        s->ts[k]=0; s->count[k]=0;
        for (uint32_t a=0;a<3u;++a) for (uint32_t e=0;e<4u;++e) s->v[k][a][e]=0;
        if (k==j) continue;
        uint32_t t=VMO_TS+8u*k, hi=VMO_W(t+4u), lo=VMO_W(t), hi2=VMO_W(t+4u);
        if (hi!=hi2) return 0;
        s->ts[k]=(uint64_t)hi<<32|lo;
        for (uint32_t e=0;e<4u;++e) {
            s->v[k][0][e]=(int16_t)VMO_W(VMO_AX0+16u*k+4u*e);
            s->v[k][1][e]=(int16_t)VMO_W(VMO_AX1+16u*k+4u*e);
            s->v[k][2][e]=(int16_t)VMO_W(VMO_AX2+16u*k+4u*e);
        }
        s->count[k]=VMO_B(VMO_COUNTS+k);
    }
    return 1;
}
static uint32_t z7_vmo_same(void)
{
    const unsigned char *a=(const unsigned char *)&z7_vmo_a, *b=(const unsigned char *)&z7_vmo_b;
    for (uint32_t i=0;i<sizeof(z7_vmo_a);++i) if (a[i]!=b[i]) return 0;
    return 1;
}
/* Room for a record of n bytes; batches and mid-session records keep the
 * reserve free for the session's closing snapshot and event. */
static void *z7_vmo_alloc(uint32_t n, uint32_t keep)
{
    uint32_t used=VMO_H.data_used;
    if (used+n+keep>VMO_DATA) {
        z7_vmo_full=1; VMO_H.flags|=VMO_FULL_DATA;
        return 0;
    }
    uint32_t *w=(uint32_t *)(void *)(z7_vmo_file.data+used);
    for (uint32_t i=0;i<n/4u;++i) w[i]=0;
    VMO_H.data_used=used+n; ++VMO_H.records; z7_vmo_dirty=1;
    return w;
}
static void z7_vmo_event(uint32_t kind, uint32_t st, uint32_t keep)
{
    struct z7_vmo_event *e=z7_vmo_alloc(sizeof(*e),keep);
    if (!e) return;
    struct z7_vmo_ctl k; z7_vmo_ctl(&k);
    e->type=VMO_R_EVENT; e->words=sizeof(*e)/4u; e->kind=(uint16_t)kind;
    e->ms=z7_pn_now(); e->us=(uint32_t)z7_vmo_us(); e->state=st; e->c=k.c;
    e->j=(uint8_t)k.j; e->w=(uint8_t)(k.w!=0u); e->p_minus_c=(uint8_t)(k.p-k.c);
    ++VMO_H.events;
}
/* Nikon's three raw reply cache entries, under the same counter guard. */
static void z7_vmo_snap(struct z7_vmo_session *s, uint32_t keep)
{
    struct z7_vmo_snap *e=z7_vmo_alloc(sizeof(*e),keep);
    if (!e) return;
    struct z7_vmo_ctl a,b;
    z7_vmo_ctl(&a);
    for (uint32_t i=0;i<VMO_RAW_BYTES;++i) e->raw[i]=VMO_B(VMO_RAW+i);
    z7_vmo_ctl(&b);
    e->type=VMO_R_SNAP; e->words=sizeof(*e)/4u; e->index=(uint16_t)s->index;
    e->ms=z7_pn_now(); e->us=(uint32_t)z7_vmo_us(); e->p=a.p; e->c=a.c; e->w=a.w; e->j=a.j;
    if (b.p!=a.p || b.c!=a.c || b.w!=a.w || b.j!=a.j || a.p!=a.c || a.w) e->j|=0x80u;   /* changed or busy while copied */
    ++s->snaps; ++VMO_H.snaps;
}
/* One poll: new batches from Nikon's history, by the read rule above. */
static void z7_vmo_poll(struct z7_vmo_session *s)
{
    struct z7_vmo_ctl a,b;
    ++s->polls; ++VMO_H.polls;
    z7_vmo_ctl(&a);
    if (a.p!=a.c || a.w || a.j>7u) { ++s->busy; ++VMO_H.busy; return; }
    uint32_t ok=z7_vmo_take(&z7_vmo_a,a.j);
    VMO_DMB();
    ok=ok && z7_vmo_take(&z7_vmo_b,a.j);
    z7_vmo_ctl(&b);
    if (!ok || b.p!=a.p || b.c!=a.c || b.w!=a.w || b.j!=a.j || !z7_vmo_same()) {
        ++s->unstable; ++VMO_H.unstable; return;
    }
    ++s->accepted; ++VMO_H.accepted;
    uint32_t dc=z7_vmo_have_c && !z7_vmo_first ? a.c-z7_vmo_last_c : 0u, flags=z7_vmo_first ? VMO_B_FIRST : 0u;
    if (!z7_vmo_have_c) VMO_H.c_first=a.c;
    z7_vmo_have_c=1; z7_vmo_last_c=a.c; VMO_H.c_last=a.c; z7_vmo_first=0;
    if (dc>s->max_dc) s->max_dc=dc;
    if (dc>VMO_MAX_DC) {
        flags|=VMO_B_OVERRUN; ++s->overruns; ++VMO_H.overruns;
        z7_vmo_event(VMO_E_OVERRUN,dc,VMO_RESERVE);
    }
    for (uint32_t i=1;i<8u;++i) {                /* oldest to newest */
        uint32_t k=(a.j+i)&7u;
        uint64_t ts=z7_vmo_a.ts[k];
        if (!ts) continue;
        if (ts==z7_vmo_seen[k]) {                /* stored before: keep it, note Nikon's later changes */
            if (!z7_vmo_seen_at[k]) continue;
            struct z7_vmo_batch *d=(struct z7_vmo_batch *)(void *)(z7_vmo_file.data+z7_vmo_seen_at[k]-1u);
            if (d->count!=z7_vmo_a.count[k]) {
                d->count=z7_vmo_a.count[k]; d->flags|=VMO_B_COUNT_REVISED; ++VMO_H.count_revisions; z7_vmo_dirty=1;
            }
            uint32_t differ=0;
            for (uint32_t x=0;x<3u;++x) for (uint32_t y=0;y<4u;++y) differ|=d->s[x][y]!=z7_vmo_a.v[k][x][y];
            if (differ && !(d->flags&VMO_B_CONTRADICT)) { d->flags|=VMO_B_CONTRADICT; ++VMO_H.contradictions; z7_vmo_dirty=1; }
            continue;
        }
        struct z7_vmo_batch *e=z7_vmo_alloc(sizeof(*e),VMO_RESERVE);
        if (!e) return;
        z7_vmo_seen[k]=ts; z7_vmo_seen_at[k]=1u+(uint32_t)((uint8_t *)e-z7_vmo_file.data);
        e->type=VMO_R_BATCH; e->words=sizeof(*e)/4u; e->slot=(uint8_t)k; e->count=z7_vmo_a.count[k];
        e->ts=(uint32_t)ts; e->c=(uint16_t)a.c; e->flags=(uint16_t)flags;
        for (uint32_t x=0;x<3u;++x) for (uint32_t y=0;y<4u;++y) {
            e->s[x][y]=z7_vmo_a.v[k][x][y];
            if (e->s[x][y]==-32768) e->flags|=VMO_B_INVALID;
        }
        if (e->flags&VMO_B_INVALID) { ++s->invalid; ++VMO_H.invalid; }
        ++s->batches; ++VMO_H.batches;
    }
}
/* The other worker steps, at their usual 1 s cadence while a session runs. */
static void z7_vmo_yield(void)
{
    ++VMO_H.yields;
    z7_tl_worker();
    persistence_worker();
}
static void z7_vmo_session(uint32_t st)
{
    struct z7_vmo_session *s=z7_vmo_alloc(sizeof(*s),VMO_RESERVE);
    if (!s) return;
    uint32_t start=z7_pn_now();
    uint64_t us=z7_vmo_us();
    s->type=VMO_R_SESSION; s->words=sizeof(*s)/4u; s->index=(uint16_t)VMO_H.sessions++;
    s->start_ms=start; s->start_us_lo=(uint32_t)us; s->start_us_hi=(uint32_t)(us>>32);
    s->start_state=st|VMO_S_SESSION; s->c_start=VMO_W(VMO_C);
    VMO_H.last_session_ms=start;
    z7_vmo_event(VMO_E_START,st,VMO_RESERVE);
    z7_vmo_snap(s,VMO_RESERVE);
    z7_vmo_first=1;
    uint32_t last_active=start, last_yield=start, last_snap=start, last_poll=start, cap_from=start, prev=st, reason=0;
    for (;;) {
        uint32_t t=z7_pn_now();
        if (t-last_poll>s->max_poll_gap_ms) s->max_poll_gap_ms=t-last_poll;
        last_poll=t;
        z7_vmo_poll(s);
        st=z7_vmo_state()|VMO_S_SESSION;
        if ((st^prev)&0xff7fu) { z7_vmo_event(VMO_E_STATE,st,VMO_RESERVE); prev=st; }
        t=z7_pn_now();
        if (st&VMO_S_ACTIVE) last_active=t;
        if (st&VMO_S_RECORDING) { z7_vmo_rec_ms=t; cap_from=t; }
        if (st>>16) { reason=VMO_END_GATE; break; }
        if (z7_vmo_full) { reason=VMO_END_FULL; break; }
        if (!(st&VMO_S_ACTIVE) && t-last_active>=VMO_TAIL_MS) { reason=VMO_END_IDLE; break; }
        if (!(st&VMO_S_RECORDING) && t-cap_from>=VMO_STILL_MAX_MS) { reason=VMO_END_CAP; break; }   /* stills: 30 s from the start or the end of recording */
        if (t-last_snap>=VMO_SNAP_MS) { last_snap=t; z7_vmo_snap(s,VMO_RESERVE); }
        if (t-last_yield>=VMO_YIELD_MS) { z7_vmo_yield(); last_yield=z7_pn_now(); }   /* 1 s after they finish, as the host */
        z7_vmo_sleep(VMO_POLL_MS);
    }
    z7_vmo_snap(s,0);                            /* the reserve is for these two */
    z7_vmo_event(VMO_E_END,st,0);
    us=z7_vmo_us();
    s->end_ms=z7_pn_now(); s->end_us_lo=(uint32_t)us; s->end_us_hi=(uint32_t)(us>>32);
    s->end_state=st; s->end_reason=reason; s->c_end=VMO_W(VMO_C);
    if (s->max_poll_gap_ms>VMO_H.max_poll_gap_ms) VMO_H.max_poll_gap_ms=s->max_poll_gap_ms;
    if (reason==VMO_END_IDLE) z7_vmo_latch=0;    /* 0.5 s without activity: the next press is a new one */
    z7_vmo_dirty=1;
}
/* Heartbeat: every tick for 512 ticks, then every 8th or on a state change. */
static void z7_vmo_tick(uint32_t now, uint32_t st)
{
    uint32_t n=VMO_H.tick_count, k=VMO_H.ticks;
    if (n>=VMO_TICKS) { VMO_H.flags|=VMO_TICKS_FULL; return; }
    if (k>VMO_DENSE_TICKS && (k%VMO_TICK_EVERY) && !((st^z7_vmo_tick_state)&0xffffu)) return;
    z7_vmo_tick_state=st;
    struct z7_vmo_ctl c; z7_vmo_ctl(&c);
    uint32_t newest=(c.j+7u)&7u;
    struct z7_vmo_tick *e=&z7_vmo_file.tick[n];
    e->ms=now; e->us=(uint32_t)z7_vmo_us(); e->p=c.p; e->c=c.c; e->state=st;
    e->ts=VMO_W(VMO_TS+8u*newest); e->lens=VMO_W(VMO_RAM_LENS);
    e->focal=(uint16_t)VMO_W(VMO_RAM_FOCAL); e->vr=(uint8_t)VMO_W(VMO_RAM_VR);
    e->j=(uint8_t)((c.j&0x7fu)|(c.w ? 0x80u : 0u));
    e->x=(int16_t)VMO_W(VMO_AX0+16u*newest+12u); e->y=(int16_t)VMO_W(VMO_AX1+16u*newest+12u);
    e->z=(int16_t)VMO_W(VMO_AX2+16u*newest+12u);
    VMO_H.tick_count=n+1; z7_vmo_tick_dirty=1;
}
/* A new file per power-on: the first of Z7VRMOT.DAT, Z7VRMOT1..9.DAT that
 * Nikon's open does not find (as the survey). */
static uint32_t z7_vmo_pick(void)
{
    static const char stem[]="A:\\Z7VRMOT";
    for (uint32_t k=0;k<VMO_NAMES;++k) {
        uint32_t n=0;
        for (;stem[n];++n) z7_vmo_path[n]=stem[n];
        if (k) z7_vmo_path[n++]=(char)('0'+k);
        z7_vmo_path[n++]='.'; z7_vmo_path[n++]='D'; z7_vmo_path[n++]='A'; z7_vmo_path[n++]='T'; z7_vmo_path[n]=0;
        uint32_t fd=VMO_F(VMO_OPEN,uint32_t,const char *,uint32_t,uint32_t)(z7_vmo_path,0,0);
        if ((int32_t)fd<0) { VMO_H.file_index=k; z7_vmo_named=1; VMO_H.flags|=VMO_NAMED; return 1; }
        VMO_F(VMO_CLOSE,uint32_t,uint32_t)(fd);
    }
    z7_vmo_path[0]=0;
    return 0;
}
static uint32_t z7_vmo_quiet(uint32_t now)
{
    for (uint32_t i=0;i<3u;++i)
        if ((z7_tl_stream[i].version&1u) || now-z7_tl_stream[i].last_ms<VMO_QUIET_MS) return 0;
    return 1;
}
static void z7_vmo_write(uint32_t now)
{
    uint64_t us=z7_vmo_us();
    VMO_H.now_ms=now; VMO_H.now_us_lo=(uint32_t)us; VMO_H.now_us_hi=(uint32_t)(us>>32);
    VMO_H.file_bytes=sizeof(VMO_H)+sizeof(z7_vmo_file.tick)+VMO_H.data_used;
    VMO_H.last_save_ms=now; z7_vmo_dirty=0; z7_vmo_tick_dirty=0;
    if (VMO_H.saves+VMO_H.save_errors+1u>=VMO_MAX_SAVES) VMO_H.flags|=VMO_SAVES_USED;
    uint32_t bytes=VMO_H.file_bytes, actual=0;
    VMO_F(VMO_CLEAN,void,const void *,uint32_t)(&z7_vmo_file,bytes);
    uint32_t fd=VMO_F(VMO_CREATE,uint32_t,const char *,uint32_t)(z7_vmo_path,0), r=fd;
    if ((int32_t)fd>=0) {
        r=VMO_F(VMO_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_vmo_file,bytes,&actual);
        uint32_t closed=VMO_F(VMO_CLOSE,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) { ++VMO_H.save_errors; z7_vmo_dirty=1; }
    else ++VMO_H.saves;
}
static void z7_vmo_save(uint32_t now, uint32_t st)
{
    if (!z7_vmo_named || VMO_H.saves+VMO_H.save_errors>=VMO_MAX_SAVES) return;
    uint32_t since=now-VMO_H.last_save_ms;
    if (!(z7_vmo_dirty && since>=VMO_SAVE_GAP_MS) && !(z7_vmo_tick_dirty && since>=VMO_TICK_SAVE_GAP_MS)) return;
    if (z7_vmo_card_block(st,now) || !z7_vmo_quiet(now)) return;
    z7_vmo_write(now);
}
static void z7_vmo_start(uint32_t now)
{
    z7_vmo_started=1;
    struct z7_vmo_header *h=&VMO_H;
    h->magic=VMO_MAGIC; h->version=VMO_VERSION; h->header_bytes=sizeof(*h);
    h->tick_offset=sizeof(*h); h->tick_bytes=sizeof(struct z7_vmo_tick);
    h->data_offset=sizeof(*h)+sizeof(z7_vmo_file.tick); h->data_size=VMO_DATA;
    h->boot_ms=now;
    static const uint32_t addresses[16]={VMO_TS,VMO_AX0,VMO_AX1,VMO_AX2,VMO_COUNTS,VMO_J,VMO_P,VMO_C,VMO_WB,VMO_RAW,
        VMO_HALF,VMO_FULL,VMO_CAPTURE,VMO_CAPTURE_SLOT,VMO_REC,VMO_PHASE};
    for (uint32_t i=0;i<16u;++i) h->addresses[i]=addresses[i];
    if (!z7_vmo_native_ok()) { z7_vmo_off=1; h->flags|=VMO_OFF; return; }
    h->flags|=VMO_NATIVE;
    uint64_t us=z7_vmo_us();
    h->boot_us_lo=(uint32_t)us; h->boot_us_hi=(uint32_t)(us>>32);
    z7_vmo_rec_ms=now-VMO_REC_QUIET_MS;
}
/* Resident worker only, after Nikon's and our other worker steps. */
__attribute__((noinline,used)) static void z7_vmo_worker(void)
{
    uint32_t now=z7_pn_now();
    if (!z7_vmo_started) { z7_vmo_start(now); return; }
    if (z7_vmo_off) return;                      /* firmware mismatch: no RAM reads, no file calls */
    ++VMO_H.ticks;
    uint32_t st=z7_vmo_state();
    if (st&VMO_S_RECORDING) z7_vmo_rec_ms=now;
    if (!(st&VMO_S_ACTIVE)) z7_vmo_latch=0;
    if ((st&VMO_S_ACTIVE) && !z7_vmo_latch && now-VMO_H.boot_ms<VMO_BOOT_MS) ++VMO_H.early_ticks;
    else if ((st&VMO_S_ACTIVE) && !z7_vmo_latch) {   /* one session per press, capture or recording */
        z7_vmo_latch=1;
        if (st>>16) ++VMO_H.gated_sessions;
        else if (!z7_vmo_full) { z7_vmo_session(st); return; }
    }
    z7_vmo_tick(now,st);
    if (!z7_vmo_named) {                         /* the file is named before any save; the first save follows */
        if (now-VMO_H.boot_ms<VMO_BOOT_MS || z7_vmo_card_block(st,now)) return;
        if (!z7_vmo_pick()) { z7_vmo_off=1; VMO_H.flags|=VMO_NO_NAME; return; }
        z7_vmo_marker=1;
    }
    if (z7_vmo_marker) {                         /* the first save, as soon as named */
        if (z7_vmo_card_block(st,now) || !z7_vmo_quiet(now)) return;
        z7_vmo_marker=0; VMO_H.marker_ms=now; z7_vmo_write(now);
        return;
    }
    z7_vmo_save(now,st);
}
#endif
