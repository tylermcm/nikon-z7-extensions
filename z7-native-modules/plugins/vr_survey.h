/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * READ-ONLY VR (IBIS) chip RAM survey: step 1 of the stabilizer study
 * (.private/research/20261205-ibis-stops/REPORT-02.md, REPORT-03.md).
 *
 * It sends only position-free READS (opcode 0xF040) through Nikon's
 * BodyVrCommandService send 0x100F1F9E, one request at a time, at most 128
 * bytes each (Nikon's own F040 chunk size, 0x100F1C16), only inside chip
 * addresses 0x0000..0x2FFF. It never sends F041, F1F1 or any frame of its
 * own, and writes nothing to the chip. Results go to a new card file each
 * power-on: A:\Z7VRMAP.DAT, or the first free of Z7VRMAP1..9.DAT (picked
 * with Nikon's open 5 s after the worker starts, before any read). With all
 * ten names taken the survey stays off: nothing sent, nothing saved.
 *
 * Dumps (all from the resident worker, no menu row):
 *  - full 0x0000..0x2FFF: once about 5 s after the worker starts; after each
 *    Vibration reduction change (property 0x569: 0 Off, 1 Normal, 2 Sport;
 *    RAM 0xA24E33FC); after a lens or focal-length change (0x1C14 lens
 *    type, 0x1C01 focal length in tenths of mm), each once the value has
 *    been stable for two worker ticks;
 *  - half-press set (telemetry 0x0FE0..0x10A3, control 0x1800..0x1897,
 *    command log 0x1900..0x1D0F, block A 0x0000..0x0AFF, block B
 *    0x2000..0x20FF): 300 ms after the worker sees a half-press, then every
 *    500 ms while it is held, at most 6 per press.
 * A dump stops at the first non-zero status, timeout or gate. The first
 * timeout or the third device error stops the survey for this power-on.
 *
 * Version 2 (after the Dec 5 camera run, where the chip went quiet after
 * Vibration reduction was set Off and Nikon's service stayed busy):
 *  - no read while Vibration reduction is Off, not Normal or Sport, changed
 *    within the last two worker ticks, or not bound to Nikon's getter; a dump
 *    in progress stops at the next read;
 *  - the first timeout stops the survey; the service state at that moment
 *    and on later ticks (every tick for 32 ticks, then every 8th, 48 entries)
 *    goes to the file, so it shows whether Nikon's service recovers;
 *  - the gate bits of every tick until the first read are logged, and the
 *    file is named and a header-only marker saved about 5 s after start even
 *    while a read gate holds (only a half or full press, a capture, movie
 *    mode, a running pixel-shift sequence or merge, or a busy logger stream
 *    delays them).
 *  File version 2: the 1 KiB header, a 1 KiB version-2 block, then records.
 *
 * Idle (sends nothing) while Pixel shift is on, armed, capturing or owns
 * the exposure; while a VR move or restore is running or owed; while a merge
 * runs; while the trap is armed, has a press pending, owes a full-up or
 * follows a physical press; during a full press or capture; in movie mode;
 * and whenever Nikon's BodyVr service is not idle (state byte 0xA18B6030 not
 * 1, busy word +0x34 set, or a callback outstanding at 0xA18B5D88).
 * Saves follow the trap log's rules: no half-press or capture, every logger
 * stream quiet for 3 s, at least 10 s apart, at most 40 per power-on.
 */
#ifndef Z7_VR_SURVEY_H
#define Z7_VR_SURVEY_H
#include <stdint.h>
#if !defined(Z7_TRAP_FIRE) || !defined(Z7_PIXEL_NIKON_MENU) || !defined(Z7_VR_RESTORE)
#error "The VR survey builds on the trap-fire line only"
#endif

#define VRS_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define VRS_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define VRS_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
enum {
    VRS_SEND=0x100f1f9fu, VRS_EVENT=0x042f0021u, VRS_SLOT=0xa18b5d88u,
    VRS_SERVICE=0xa18b6030u, VRS_BUSY=0xa18b6030u+0x34u, VRS_READ=0xf040u,
    VRS_DELAY=0x1017081fu, VRS_GET=0x104065a5u,
    VRS_OPEN=0x1027bfa3u, VRS_NAMES=10u, VRS_CREATE=0x1027c0dbu, VRS_WRITE=0x1027c049u, VRS_CLOSE=0x1027bfcdu, VRS_CLEAN=0x101e9f39u,
    VRS_DESC=0xa18b592cu, VRS_DESC_BYTES=0x104u,
    VRS_KEY_VR=0x569u, VRS_RAM_VR=0xa24e33fcu, VRS_KEY_FOCAL=0x1c01u, VRS_RAM_FOCAL=0xa24e25a8u,
    VRS_KEY_LENS=0x1c14u, VRS_RAM_LENS=0xa24e2600u,
    VRS_HALF=0xa18b89e0u, VRS_FULL=0xa18b89e4u, VRS_CAPTURE=0xa18b83c0u, VRS_CAPTURE_SLOT=0xa238bb28u,
    VRS_MOVIE=0xa201d510u, VRS_D2=0xa235ba44u,
    VRS_CHIP_END=0x3000u, VRS_CHUNK=128u,
    VRS_DATA=262144u, VRS_FULL_BYTES=0x3000u, VRS_SMALL_BYTES=0x116cu,
    VRS_MAX_FULL=8u, VRS_MAX_VR=4u, VRS_MAX_LENS=3u, VRS_MAX_SMALL=36u, VRS_PER_PRESS=6u,
    VRS_MAX_SAVES=40u, VRS_MAX_TIMEOUTS=1u, VRS_MAX_ERRORS=3u,
    VRS_GATE_LOG=48u, VRS_RING=48u, VRS_RING_DENSE=32u, VRS_RING_EVERY=8u, VRS_EXT_MAGIC=0x32585356u /* "VSX2" */,
    VRS_BOOT_MS=5000u, VRS_PERIOD_MS=500u, VRS_SETTLE_MS=300u, VRS_READ_TIMEOUT_MS=500u,
    VRS_IDLE_WAIT_MS=60u, VRS_QUIET_MS=3000u, VRS_SAVE_GAP_MS=10000u, VRS_STABLE_TICKS=2u,
    VRS_MAGIC=0x5356375au /* "Z7VS" */, VRS_RECORD_MAGIC=0x31525356u /* "VSR1" */, VRS_VERSION=2u,
    VRS_WAITING=0xffffffffu
};
/* Read results: 0 ok, 1..0xFF the device status byte. */
enum { VRS_NOT_IDLE=0x100u, VRS_REFUSED=0x101u, VRS_TIMEOUT=0x102u, VRS_BAD_EVENT=0x103u,
       VRS_RANGE=0x105u, VRS_NO_ROOM=0x106u, VRS_GATED=0x200u };
enum { VRS_BOOT=1u, VRS_VR_MODE=2u, VRS_PRESS=3u, VRS_LENS=4u };
enum { VRS_SET_FULL=1u, VRS_SET_SMALL=2u };
#ifdef Z7_VR_WRITE
enum { VRS_WRITE_TEST=5u, VRS_SET_AB=3u, VRS_SET_FIELD=4u };   /* plugins/vr_write_test.h */
#endif
/* Header flags and stop reasons. */
enum { VRS_NATIVE=1u<<0, VRS_BOUND=1u<<1, VRS_STOPPED=1u<<2, VRS_AREA_FULL=1u<<3, VRS_DESC_COPIED=1u<<4 };
enum { VRS_STOP_TIMEOUTS=1u, VRS_STOP_ERRORS=2u, VRS_STOP_NATIVE=3u, VRS_STOP_NO_NAME=4u };
/* Gate bits (a gated record has status VRS_GATED | bits). */
enum { VRS_G_PIXEL=1u<<0, VRS_G_VR=1u<<1, VRS_G_MERGE=1u<<2, VRS_G_TRAP=1u<<3,
       VRS_G_CAPTURE=1u<<4, VRS_G_MOVIE=1u<<5, VRS_G_HALF=1u<<6, VRS_G_VR_OFF=1u<<7 };

struct z7_vrs_request {          /* BodyVr request, 40 bytes (as vr_move_test.h) */
    uint16_t opcode, reserved;
    uint32_t address, length, words[4];
    const void *payload;
    uint32_t word;
    void *output;
};
_Static_assert(sizeof(struct z7_vrs_request)==0x28,"BodyVr request size");
struct z7_vrs_header {
    uint32_t magic, version, header_bytes, record_bytes;            /* 0x00 */
    uint32_t file_bytes, records, data_used, data_size;              /* 0x10 */
    uint32_t chunk, flags, stop_reason, boot_ms;                     /* 0x20 */
    uint32_t now_ms, ticks, sends, completions;                      /* 0x30 */
    uint32_t refused, errors, timeouts, not_idle;                    /* 0x40 */
    uint32_t gated, gate_last, dropped, late;                        /* 0x50 */
    uint32_t saves, save_errors, last_save_ms, presses;              /* 0x60 */
    uint32_t read_ms_total, read_ms_max, reads_timed, inflight_busy; /* 0x70 */
    uint32_t inflight_last, vr_mode, focal, lens;                    /* 0x80 */
    uint32_t full_dumps, small_dumps, vr_mode_dumps, lens_dumps;     /* 0x90 */
    uint32_t desc_first_ms, desc_last_ms, bindings, file_index;      /* 0xA0: 0 Z7VRMAP.DAT, k Z7VRMAPk.DAT */
    uint16_t ranges[2][8][2];        /* 0xB0: per set, up to 8 (address, bytes); 0 ends */
    uint32_t reserved1[4];           /* 0xF0 */
    uint8_t desc_first[VRS_DESC_BYTES]; uint8_t pad0[0x180u-VRS_DESC_BYTES];  /* 0x100 */
    uint8_t desc_last[VRS_DESC_BYTES]; uint8_t pad1[0x180u-VRS_DESC_BYTES];   /* 0x280 */
};
_Static_assert(sizeof(struct z7_vrs_header)==0x400,"survey header");
struct z7_vrs_record {
    uint32_t magic;
    uint16_t reason, set;
    uint32_t seq;
    uint16_t press, index;
    uint32_t start_ms, end_ms, status, fail_address, bytes, valid, reads, read_ms_max;
    uint32_t vr_mode, focal, lens, d2;   /* d2: D2 sel0, sel1, flags, service byte */
};
_Static_assert(sizeof(struct z7_vrs_record)==64,"survey record");
struct z7_vrs_ring { uint32_t ms, state, busy, slot; };   /* state: see z7_vrs_state() */
struct z7_vrs_ext {                  /* file offset 0x400, version 2 */
    uint32_t magic, gate_ticks, ring_count, first_read_ms;      /* 0x400 */
    uint32_t marker_ms, stop_ms, stop_state, stop_busy;         /* 0x410: service at the first timeout */
    uint32_t stop_slot, vr_aborts, reserved[6];                 /* 0x420 */
    uint32_t gate_log[VRS_GATE_LOG];                            /* 0x440: one per tick until the first read */
    struct z7_vrs_ring ring[VRS_RING];                          /* 0x500: after the survey stops */
};
_Static_assert(sizeof(struct z7_vrs_ext)==0x400,"survey v2 block");
static _Alignas(64) struct { struct z7_vrs_header h; struct z7_vrs_ext x; uint8_t data[VRS_DATA]; } z7_vrs_file;
#define VRS_H z7_vrs_file.h
#define VRS_X z7_vrs_file.x
static const uint16_t z7_vrs_full[][2]={{0x0000u,0x3000u}};
static const uint16_t z7_vrs_small[][2]={
    {0x0fe0u,0x00c4u},{0x1800u,0x0098u},{0x1900u,0x0410u},{0x0000u,0x0b00u},{0x2000u,0x0100u}};
_Static_assert(sizeof(z7_vrs_small)/4u==5u,"half-press set");
#ifdef Z7_VR_WRITE
static const uint16_t z7_vrs_ab[][2]={{0x0000u,0x0b00u},{0x2000u,0x0100u}};   /* blocks A and B */
static const uint16_t z7_vrs_field[][2]={{0x0058u,0x0010u}};
#endif
static char z7_vrs_path[16];             /* set by z7_vrs_pick() */
static _Alignas(64) uint8_t z7_vrs_output[VRS_CHUNK];
static struct z7_vrs_request z7_vrs_request;
volatile uint32_t z7_vrs_reply, z7_vrs_waiting;
static uint32_t z7_vrs_named, z7_vrs_started, z7_vrs_off, z7_vrs_dirty, z7_vrs_in_press, z7_vrs_seq;
static uint32_t z7_vrs_marker, z7_vrs_ring_ticks;
static uint32_t z7_vrs_boot_pending, z7_vrs_vr_pending, z7_vrs_lens_pending;
static uint32_t z7_vrs_vr_stable, z7_vrs_lens_stable, z7_vrs_last_vr, z7_vrs_last_focal, z7_vrs_last_lens;

/* Nikon's code at every address used, as surveyed in C 3.80. */
static uint32_t z7_vrs_native_ok(void)
{
    return VRS_W(VRS_SEND-1u)==0x4ff8e92du && VRS_W(VRS_SEND+3u)==0x0b01f04fu &&
        VRS_W(0x100f31ceu)==0x6b404840u && VRS_W(0x100f2000u)==0x13f1f24fu &&
        VRS_W(0x100f3298u)==0x7800480du && VRS_W(VRS_GET-1u)==0xbf03f5ceu &&
        VRS_W(0x104a302eu)==0xf2402101u && VRS_W(0x104a3030u)==0x5069f240u &&
        VRS_W(VRS_OPEN-1u)==0xb0aab570u && VRS_W(VRS_CREATE-1u)==0xb0abb530u && VRS_W(VRS_WRITE-1u)==0xb0abb5f0u &&
        VRS_W(VRS_CLOSE-1u)==0xb0aab510u;
}
static void z7_vrs_sleep(uint32_t ms) { VRS_F(VRS_DELAY,void,uint32_t)(ms); }
/* BodyVr task: completion of our read. */
static void z7_vrs_complete(uint32_t event, const uint8_t *result)
{
    uint32_t status=event==VRS_EVENT && result ? result[0] : VRS_BAD_EVENT;
    if (!__atomic_load_n(&z7_vrs_waiting,__ATOMIC_ACQUIRE)) ++VRS_H.late;
    __atomic_store_n(&z7_vrs_reply,status,__ATOMIC_RELEASE);
}
static uint32_t z7_vrs_idle(void)
{
    return VRS_B(VRS_SERVICE)==1u && VRS_W(VRS_BUSY)!=1u && !VRS_W(VRS_SLOT);
}
static uint32_t z7_vrs_gates(uint32_t press)
{
    uint32_t g=0;
    if (z7_pn_mode|z7_pm_running|z7_pm_requested|z7_pn_job_active|z7_pn_full_pending|
        z7_pn_full_owned|z7_pn_exposure_owned) g|=VRS_G_PIXEL;
    if ((z7_vm_stage && z7_vm_stage!=3u) || Z7_VM_CLEANUP_PENDING()) g|=VRS_G_VR;
    if (z7_pmg_state==PMG_RUNNING || z7_pmg_request) g|=VRS_G_MERGE;
    if (z7_tf_armed|z7_tf_pending|z7_tf_owe_up|z7_tf_physical) g|=VRS_G_TRAP;
    if (VRS_W(VRS_FULL) || VRS_B(VRS_CAPTURE) || VRS_W(VRS_CAPTURE_SLOT)) g|=VRS_G_CAPTURE;
    if (VRS_B(VRS_MOVIE)) g|=VRS_G_MOVIE;
    if (press ? !VRS_W(VRS_HALF) : VRS_W(VRS_HALF)!=0u) g|=VRS_G_HALF;
    if (g) VRS_H.gate_last=g;
    return g;
}
/* Reads also need Vibration reduction Normal or Sport, unchanged for two
 * worker ticks, and bound to Nikon's getter (the chip went quiet with VR Off). */
static uint32_t z7_vrs_vr_gate(void)
{
    uint32_t vr=VRS_W(VRS_RAM_VR);
    return !VRS_H.bindings || vr-1u>1u || vr!=z7_vrs_last_vr || z7_vrs_vr_stable<VRS_STABLE_TICKS ? VRS_G_VR_OFF : 0u;
}
static uint32_t z7_vrs_read_gates(uint32_t press)
{
    uint32_t g=z7_vrs_gates(press)|z7_vrs_vr_gate();
    if (g) VRS_H.gate_last=g;
    return g;
}
/* Service byte, VR mode, callback slot set / holding our callback, half-press. */
static uint32_t z7_vrs_state(void)
{
    uint32_t slot=VRS_W(VRS_SLOT);
    return VRS_B(VRS_SERVICE) | (VRS_W(VRS_RAM_VR)&0xffu)<<8 | (uint32_t)(slot!=0u)<<16 |
        (uint32_t)(slot==(uint32_t)(uintptr_t)z7_vrs_complete)<<17 | (uint32_t)(VRS_W(VRS_HALF)!=0u)<<18;
}
/* Naming and the marker wait only for card traffic: a press, a capture,
 * movie mode, a pixel-shift sequence or a merge. */
static uint32_t z7_vrs_marker_block(void)
{
    return VRS_W(VRS_HALF) || VRS_W(VRS_FULL) || VRS_B(VRS_CAPTURE) || VRS_W(VRS_CAPTURE_SLOT) ||
        VRS_B(VRS_MOVIE) || z7_pm_running || z7_pn_job_active || z7_pmg_state==PMG_RUNNING || z7_pmg_request;
}
/* One F040 read of 1..128 bytes inside 0x0000..0x2FFF; waits for Nikon's
 * completion. Returns 0 (bytes copied to out) or a status. */
static uint32_t z7_vrs_read(uint32_t address, uint32_t length, uint8_t *out)
{
    if (!length || length>VRS_CHUNK || address>=VRS_CHIP_END || length>VRS_CHIP_END-address)
        return VRS_RANGE;
    uint32_t t0=z7_pn_now();
    while (!z7_vrs_idle()) {
        if (z7_pn_now()-t0>=VRS_IDLE_WAIT_MS) { ++VRS_H.not_idle; return VRS_NOT_IDLE; }
        z7_vrs_sleep(2);
    }
    for (uint32_t i=0;i<VRS_CHUNK;++i) z7_vrs_output[i]=0;
    uint32_t *q=(uint32_t *)&z7_vrs_request;
    for (uint32_t i=0;i<sizeof(z7_vrs_request)/4u;++i) q[i]=0;  /* no memset in modules */
    z7_vrs_request.opcode=VRS_READ; z7_vrs_request.address=address;
    z7_vrs_request.length=length; z7_vrs_request.output=z7_vrs_output;
    __atomic_store_n(&z7_vrs_reply,VRS_WAITING,__ATOMIC_RELEASE);
    __atomic_store_n(&z7_vrs_waiting,1u,__ATOMIC_RELEASE);
    ++VRS_H.sends;
    uint32_t start=z7_pn_now();
    if (!VRS_X.first_read_ms) VRS_X.first_read_ms=start;
    if (!VRS_F(VRS_SEND,uint32_t,const struct z7_vrs_request *,void (*)(uint32_t,const uint8_t *))
            (&z7_vrs_request,z7_vrs_complete)) {
        __atomic_store_n(&z7_vrs_waiting,0u,__ATOMIC_RELEASE);
        ++VRS_H.refused; return VRS_REFUSED;
    }
    uint32_t svc=VRS_B(VRS_SERVICE);   /* does a read in flight leave Nikon's state idle? */
    VRS_H.inflight_last=svc; if (svc!=1u) ++VRS_H.inflight_busy;
    for (;;) {
        uint32_t s=__atomic_load_n(&z7_vrs_reply,__ATOMIC_ACQUIRE), ms=z7_pn_now()-start;
        if (s!=VRS_WAITING) {
            __atomic_store_n(&z7_vrs_waiting,0u,__ATOMIC_RELEASE);
            ++VRS_H.completions; VRS_H.read_ms_total+=ms; ++VRS_H.reads_timed;
            if (ms>VRS_H.read_ms_max) VRS_H.read_ms_max=ms;
            if (s) { ++VRS_H.errors; return s; }
            for (uint32_t i=0;i<length;++i) out[i]=z7_vrs_output[i];
            return 0;
        }
        if (ms>=VRS_READ_TIMEOUT_MS) {
            __atomic_store_n(&z7_vrs_waiting,0u,__ATOMIC_RELEASE);
            ++VRS_H.timeouts;
            if (!VRS_X.stop_ms) {           /* Nikon's service right after our first timeout */
                VRS_X.stop_ms=z7_pn_now(); VRS_X.stop_state=z7_vrs_state();
                VRS_X.stop_busy=VRS_W(VRS_BUSY); VRS_X.stop_slot=VRS_W(VRS_SLOT);
            }
            return VRS_TIMEOUT;
        }
        z7_vrs_sleep(1);
    }
}
static uint32_t z7_vrs_d2(void)
{
    return VRS_B(VRS_D2)|VRS_B(VRS_D2+1u)<<8|VRS_B(VRS_D2+8u)<<16|(uint32_t)VRS_B(VRS_SERVICE)<<24;
}
/* One dump as one record: header, then the set's ranges in order. A record
 * stopped early keeps only the bytes read (bytes == valid). */
static uint32_t z7_vrs_dump(uint32_t reason, uint32_t set, uint32_t press, uint32_t index)
{
    const uint16_t (*r)[2]=set==VRS_SET_FULL ? z7_vrs_full : z7_vrs_small;
    uint32_t n=set==VRS_SET_FULL ? 1u : 5u, total=set==VRS_SET_FULL ? VRS_FULL_BYTES : VRS_SMALL_BYTES;
#ifdef Z7_VR_WRITE
    if (set==VRS_SET_AB) { r=z7_vrs_ab; n=2u; total=0xc00u; }
    else if (set==VRS_SET_FIELD) { r=z7_vrs_field; n=1u; total=0x10u; }
#endif
    uint32_t used=VRS_H.data_used;
    if (used+sizeof(struct z7_vrs_record)+total>VRS_DATA) {
        VRS_H.flags|=VRS_AREA_FULL; ++VRS_H.dropped; return VRS_NO_ROOM;
    }
    struct z7_vrs_record *e=(struct z7_vrs_record *)(void *)(z7_vrs_file.data+used);
    uint32_t *w=(uint32_t *)e;
    for (uint32_t i=0;i<sizeof(*e)/4u;++i) w[i]=0;
    e->magic=VRS_RECORD_MAGIC; e->reason=(uint16_t)reason; e->set=(uint16_t)set;
    e->seq=z7_vrs_seq++; e->press=(uint16_t)press; e->index=(uint16_t)index;
    e->start_ms=z7_pn_now(); e->vr_mode=VRS_W(VRS_RAM_VR);
    e->focal=VRS_W(VRS_RAM_FOCAL); e->lens=VRS_W(VRS_RAM_LENS); e->d2=z7_vrs_d2();
    uint8_t *p=(uint8_t *)(e+1);
    uint32_t status=0, before=VRS_H.read_ms_max;
    VRS_H.read_ms_max=0;
    for (uint32_t k=0;k<n && !status;++k) {
        uint32_t a=r[k][0], end=a+r[k][1];
        while (a<end) {
            uint32_t g=z7_vrs_read_gates(reason==VRS_PRESS);
            if (g) {
                ++VRS_H.gated; if (g&VRS_G_VR_OFF) ++VRS_X.vr_aborts;
                status=VRS_GATED|g; e->fail_address=a; break;
            }
            uint32_t len=end-a>VRS_CHUNK ? VRS_CHUNK : end-a;
            ++e->reads;
            uint32_t s=z7_vrs_read(a,len,p);
            if (s) { status=s; e->fail_address=a; break; }
            p+=len; a+=len; e->valid+=len;
        }
    }
    e->read_ms_max=VRS_H.read_ms_max;
    if (before>VRS_H.read_ms_max) VRS_H.read_ms_max=before;
    e->status=status; e->end_ms=z7_pn_now(); e->bytes=e->valid;
    VRS_H.data_used=used+sizeof(*e)+e->bytes; ++VRS_H.records; z7_vrs_dirty=1;
    if (VRS_H.timeouts>=VRS_MAX_TIMEOUTS || VRS_H.errors>=VRS_MAX_ERRORS) {
        z7_vrs_off=1; VRS_H.flags|=VRS_STOPPED;
        VRS_H.stop_reason=VRS_H.timeouts>=VRS_MAX_TIMEOUTS ? VRS_STOP_TIMEOUTS : VRS_STOP_ERRORS;
    }
    return status;
}
/* A gate or a busy Nikon service leaves the dump owed; anything else ends it. */
static uint32_t z7_vrs_retry(uint32_t s) { return s==VRS_NOT_IDLE || (s&VRS_GATED); }
static void z7_vrs_press_session(void)
{
    uint32_t press=++VRS_H.presses;
    z7_vrs_sleep(VRS_SETTLE_MS);
    for (uint32_t i=0;i<VRS_PER_PRESS && !z7_vrs_off;++i) {
        if (VRS_H.small_dumps>=VRS_MAX_SMALL) { ++VRS_H.dropped; return; }
        if (z7_vrs_read_gates(1)) return;
        uint32_t start=z7_pn_now();
        ++VRS_H.small_dumps;
        if (z7_vrs_dump(VRS_PRESS,VRS_SET_SMALL,press,i)) return;
        while (z7_pn_now()-start<VRS_PERIOD_MS) {
            if (!VRS_W(VRS_HALF)) return;
            z7_vrs_sleep(10);
        }
    }
}
/* A new file per power-on: the first of Z7VRMAP.DAT, Z7VRMAP1..9.DAT that
 * Nikon's open (0x1027BFA3, as Starlight's d9 file) does not find. */
static uint32_t z7_vrs_pick(void)
{
    static const char stem[]="A:\\Z7VRMAP";
    for (uint32_t k=0;k<VRS_NAMES;++k) {
        uint32_t n=0;
        for (;stem[n];++n) z7_vrs_path[n]=stem[n];
        if (k) z7_vrs_path[n++]=(char)('0'+k);
        z7_vrs_path[n++]='.'; z7_vrs_path[n++]='D'; z7_vrs_path[n++]='A'; z7_vrs_path[n++]='T'; z7_vrs_path[n]=0;
        uint32_t fd=VRS_F(VRS_OPEN,uint32_t,const char *,uint32_t,uint32_t)(z7_vrs_path,0,0);
        if ((int32_t)fd<0) { VRS_H.file_index=k; z7_vrs_named=1; return 1; }
        VRS_F(VRS_CLOSE,uint32_t,uint32_t)(fd);
    }
    z7_vrs_path[0]=0;
    return 0;
}
static uint32_t z7_vrs_quiet(uint32_t now)
{
    for (uint32_t i=0;i<3u;++i)
        if ((z7_tl_stream[i].version&1u) || now-z7_tl_stream[i].last_ms<VRS_QUIET_MS) return 0;
    return 1;
}
static void z7_vrs_write(uint32_t now)
{
    for (uint32_t i=0;i<VRS_DESC_BYTES;++i) VRS_H.desc_last[i]=VRS_B(VRS_DESC+i);
    VRS_H.desc_last_ms=now; VRS_H.now_ms=now;
    VRS_H.file_bytes=sizeof(VRS_H)+sizeof(VRS_X)+VRS_H.data_used;
    VRS_H.last_save_ms=now; z7_vrs_dirty=0;
    uint32_t bytes=VRS_H.file_bytes, actual=0;
    VRS_F(VRS_CLEAN,void,const void *,uint32_t)(&z7_vrs_file,bytes);
    uint32_t fd=VRS_F(VRS_CREATE,uint32_t,const char *,uint32_t)(z7_vrs_path,0), r=fd;
    if ((int32_t)fd>=0) {
        r=VRS_F(VRS_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_vrs_file,bytes,&actual);
        uint32_t closed=VRS_F(VRS_CLOSE,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) { ++VRS_H.save_errors; z7_vrs_dirty=1; }
    else ++VRS_H.saves;
}
static void z7_vrs_save(uint32_t now)
{
    if (!z7_vrs_named || !z7_vrs_dirty || VRS_H.saves+VRS_H.save_errors>=VRS_MAX_SAVES) return;
    if (VRS_H.saves+VRS_H.save_errors && now-VRS_H.last_save_ms<VRS_SAVE_GAP_MS) return;
    if (z7_vrs_gates(0) || !z7_vrs_quiet(now)) return;
    z7_vrs_write(now);
}
/* Until the first read: the gate bits, idle, VR mode and named flag of each tick. */
static void z7_vrs_log_gates(uint32_t now)
{
    uint32_t n=VRS_X.gate_ticks, vr=VRS_W(VRS_RAM_VR);
    if (VRS_H.sends || n>=VRS_GATE_LOG) return;
    VRS_X.gate_log[n]=((z7_vrs_gates(0)|z7_vrs_vr_gate())&0xffu) | z7_vrs_idle()<<8 | (vr>7u?7u:vr)<<9 |
        (uint32_t)(z7_vrs_named!=0u)<<12 | (now/100u&0xffffu)<<16;
    VRS_X.gate_ticks=n+1; z7_vrs_dirty=1;
}
/* After a stop: Nikon's service state every tick for 32 ticks, then every 8th. */
static void z7_vrs_log_ring(uint32_t now)
{
    uint32_t n=VRS_X.ring_count, k=++z7_vrs_ring_ticks;
    if (n>=VRS_RING || (k>VRS_RING_DENSE && (k-VRS_RING_DENSE)%VRS_RING_EVERY)) return;
    struct z7_vrs_ring *e=&VRS_X.ring[n];
    e->ms=now; e->state=z7_vrs_state(); e->busy=VRS_W(VRS_BUSY); e->slot=VRS_W(VRS_SLOT);
    VRS_X.ring_count=n+1; z7_vrs_dirty=1;
}
static void z7_vrs_start(uint32_t now)
{
    z7_vrs_started=1;
    struct z7_vrs_header *h=&VRS_H;
    h->magic=VRS_MAGIC; h->version=VRS_VERSION; h->header_bytes=sizeof(*h)+sizeof(VRS_X); VRS_X.magic=VRS_EXT_MAGIC;
    h->record_bytes=sizeof(struct z7_vrs_record); h->data_size=VRS_DATA; h->chunk=VRS_CHUNK;
    h->boot_ms=now;
    h->ranges[0][0][0]=z7_vrs_full[0][0]; h->ranges[0][0][1]=z7_vrs_full[0][1];
    for (uint32_t k=0;k<5u;++k) { h->ranges[1][k][0]=z7_vrs_small[k][0]; h->ranges[1][k][1]=z7_vrs_small[k][1]; }
    if (!z7_vrs_native_ok()) { z7_vrs_off=1; h->flags|=VRS_STOPPED; h->stop_reason=VRS_STOP_NATIVE; return; }
    h->flags|=VRS_NATIVE;
    /* BodyVr descriptor table (F041 write entry +0xA8, read entry +0xE4). */
    for (uint32_t i=0;i<VRS_DESC_BYTES;++i) h->desc_first[i]=VRS_B(VRS_DESC+i);
    h->desc_first_ms=now; h->flags|=VRS_DESC_COPIED;
    /* Nikon's getter must return the RAM words read below (as the trap's 0x208). */
    h->bindings=VRS_F(VRS_GET,uint32_t,uint32_t)(VRS_KEY_VR)==VRS_W(VRS_RAM_VR) &&
        VRS_F(VRS_GET,uint32_t,uint32_t)(VRS_KEY_FOCAL)==VRS_W(VRS_RAM_FOCAL) &&
        VRS_F(VRS_GET,uint32_t,uint32_t)(VRS_KEY_LENS)==VRS_W(VRS_RAM_LENS);
    if (h->bindings) h->flags|=VRS_BOUND;
    z7_vrs_last_vr=VRS_W(VRS_RAM_VR); z7_vrs_last_focal=VRS_W(VRS_RAM_FOCAL); z7_vrs_last_lens=VRS_W(VRS_RAM_LENS);
    z7_vrs_boot_pending=1; z7_vrs_dirty=1;
}
#ifdef Z7_VR_WRITE
static uint32_t z7_vrw_step(uint32_t now);
#endif
/* Resident worker only, after Nikon's and our other worker steps. */
__attribute__((noinline,used)) static void z7_vrs_worker(void)
{
    uint32_t now=z7_pn_now();
    if (!z7_vrs_started) { z7_vrs_start(now); return; }
    if (z7_vrs_off && !z7_vrs_named) return;     /* firmware mismatch or no free name: no file calls */
    ++VRS_H.ticks;
    if (VRS_H.bindings) {
        uint32_t vr=VRS_W(VRS_RAM_VR), focal=VRS_W(VRS_RAM_FOCAL), lens=VRS_W(VRS_RAM_LENS);
        VRS_H.vr_mode=vr; VRS_H.focal=focal; VRS_H.lens=lens;
        if (vr!=z7_vrs_last_vr) { z7_vrs_last_vr=vr; z7_vrs_vr_stable=0; z7_vrs_vr_pending=1; }
        else if (z7_vrs_vr_stable<VRS_STABLE_TICKS) ++z7_vrs_vr_stable;
        if (focal!=z7_vrs_last_focal || lens!=z7_vrs_last_lens) {
            z7_vrs_last_focal=focal; z7_vrs_last_lens=lens; z7_vrs_lens_stable=0; z7_vrs_lens_pending=1;
        } else if (z7_vrs_lens_stable<VRS_STABLE_TICKS) ++z7_vrs_lens_stable;
    }
    z7_vrs_log_gates(now);
    if (!z7_vrs_named) {                         /* the file is named before any read; a marker follows */
        if (now-VRS_H.boot_ms<VRS_BOOT_MS || z7_vrs_marker_block()) return;
        if (!z7_vrs_pick()) { z7_vrs_off=1; VRS_H.flags|=VRS_STOPPED; VRS_H.stop_reason=VRS_STOP_NO_NAME; return; }
        z7_vrs_marker=1;
    }
    if (z7_vrs_marker) {                         /* header-only marker before any read, read gates or not */
        if (z7_vrs_marker_block() || !z7_vrs_quiet(now)) return;
        z7_vrs_marker=0; VRS_X.marker_ms=now; z7_vrs_write(now);
        return;
    }
#ifdef Z7_VR_WRITE
    if (z7_vrw_step(now)) { z7_vrs_save(now); return; }   /* the write test owns this tick */
#endif
    if (z7_vrs_off) { z7_vrs_log_ring(now); z7_vrs_save(now); return; }   /* a stopped survey keeps logging */
    if (VRS_W(VRS_HALF)) {                       /* one session per press */
        if (!z7_vrs_in_press && !z7_vrs_read_gates(1) && z7_vrs_idle()) { z7_vrs_in_press=1; z7_vrs_press_session(); }
        return;
    }
    z7_vrs_in_press=0;
    uint32_t reason=z7_vrs_boot_pending && now-VRS_H.boot_ms>=VRS_BOOT_MS ? VRS_BOOT :
        z7_vrs_vr_pending && z7_vrs_vr_stable>=VRS_STABLE_TICKS ? VRS_VR_MODE :
        z7_vrs_lens_pending && z7_vrs_lens_stable>=VRS_STABLE_TICKS ? VRS_LENS : 0u;
    if (reason && !z7_vrs_read_gates(0) && z7_vrs_idle()) {   /* Nikon's service must be idle to start */
        uint32_t *owed=reason==VRS_BOOT ? &z7_vrs_boot_pending : reason==VRS_VR_MODE ? &z7_vrs_vr_pending : &z7_vrs_lens_pending;
        uint32_t *count=reason==VRS_VR_MODE ? &VRS_H.vr_mode_dumps : reason==VRS_LENS ? &VRS_H.lens_dumps : 0;
        uint32_t cap=reason==VRS_VR_MODE ? VRS_MAX_VR : VRS_MAX_LENS;
        if (VRS_H.full_dumps>=VRS_MAX_FULL || (count && *count>=cap)) { *owed=0; ++VRS_H.dropped; return; }
        ++VRS_H.full_dumps; if (count) ++*count;
        uint32_t s=z7_vrs_dump(reason,VRS_SET_FULL,0,0);
        if (!z7_vrs_retry(s)) *owed=0;
        return;                                  /* save on a later tick */
    }
    z7_vrs_save(now);
}
#endif
