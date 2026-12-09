/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80: Wide-area AF detection,
 * Custom Setting a15 (notes/WIDE_AREA_AF_DETECTION.md).
 *
 * Port of WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604,
 * src/z7_extensions/features/wide_area_af_z7.S and .py (their a14): with a15
 * ON, Wide-area AF (L) follows a4 (face and eye, face only, animal). Subject
 * detection runs inside the L box; a subject whose center is inside the box
 * becomes the AF target and Nikon's subject box shows; the L box is drawn
 * around it, red until focus and green once focus is confirmed. With a4 off,
 * no subject, or a subject outside the box, only the plain L box shows.
 *
 * WonderLantern patches 13 places in ROM. This card module changes no
 * firmware; it uses RAM routes instead:
 * - Detection (6 of their patches): Nikon's front-end, video-window,
 *   detection-window and CV subject task code runs from RAM copies made on
 *   the camera (wide_af_detect_spans.h), with WonderLantern's adapters at the
 *   same six places. The RAM slots that dispatch to that code point at the
 *   copies while a15 is ON and back at Nikon's code while it is OFF.
 * - AF target (their af_select_subject, af_preview_job, af_frame_job): the
 *   copy of the CV publisher hands its result to z7_wad_ring, which keeps the
 *   first subject only if its center is inside the frame's L box (else "no
 *   subject") before Nikon's writer stores it. Both AF paths read results
 *   only from that store, so Nikon's own target builder does the rest.
 * - Display (their af_display_mode and af_display_position): when their own
 *   subject test passes, z7_wad_notify marks the display packet Auto-area (6)
 *   before Nikon's display notification; Nikon's display code treats mode 6
 *   exactly as their two patches treat an L subject.
 * - Outline (their af_draw_wide_outline): z7_wad_draw wraps drawer slot
 *   0xA181B998 and, for the subject call made from 0x1043691C only, appends
 *   the L outline in the same way.
 * Their af_publish_subject (the AF result getter) has no RAM route and is not
 * ported: notes say what it changes.
 *
 * Install: every span hash, fingerprint and slot must be stock first;
 * otherwise nothing is copied or installed and a15 stays OFF.
 */
#ifndef Z7_WIDE_AF_DETECT_H
#define Z7_WIDE_AF_DETECT_H
#include <stdint.h>
#include "wide_af_detect_spans.h"

enum {
    WAD_AREA=0xa24f3d60u,          /* live AF-area word (WonderLantern's af_area) */
    WAD_A4=0xa24f1784u,            /* a4 word: 0 off, 1 face+eye, 2 face, 3 animal */
    WAD_WIDE_L=4u, WAD_AUTO=6u,
    WAD_NOTIFY=0xa18b6108u,        /* display notify slot (0xA18B60D0 + 0x38) */
    WAD_NOTIFY_STOCK=0x1042b19bu,
    WAD_EVENT=0x4370001u,
    WAD_PACKET=0xa2367974u,        /* display packet built by 0x1016B160 */
    WAD_DRAW=0xa181b998u,          /* drawer table 0xA181B994 + 4 */
    WAD_DRAW_STOCK=0x10523c9du,
    WAD_DRAW_RETURN=0x10436a31u,   /* the subject call in 0x1043691C */
    WAD_DISPLAY=0xa181b7d8u,       /* AF display object: +0x6C packet, +0x40 */
    WAD_WRITER=0x1016e18fu,        /* detection-result writer */
    WAD_RESULT=0x610u,
    WAD_LINES_MAX=42u,             /* Nikon's retained line capacity */
};
#define WAD_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define WAD_H(a) (*(volatile uint16_t *)(uintptr_t)(a))
#define WAD_S(a) (*(volatile int16_t *)(uintptr_t)(a))
#define WAD_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define WAD_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))

volatile uint32_t z7_wad_on;                   /* a15: 0 OFF (default), 1 ON */
volatile uint32_t z7_wad_menu=0xffffffffu;     /* 0 once the a15 row is published */
volatile uint32_t z7_wad_state;                /* 0 not prepared, 1 copies ready, 2 refused */
volatile uint32_t z7_wad_refused;              /* 1..: first failing check (see z7_wad_mismatch) */
volatile uint32_t z7_wad_installed;            /* slots now holding the module's targets */
volatile uint32_t z7_wad_foreign;              /* slots found neither stock nor ours */
volatile uint32_t z7_wad_results, z7_wad_kept, z7_wad_dropped;
volatile uint32_t z7_wad_notices, z7_wad_shown, z7_wad_outlines, z7_wad_green;
static volatile uint32_t wad_showing;          /* last packet was marked as a subject */
static _Alignas(64) uint8_t wad_code[WAD_BYTES];
static _Alignas(8) uint8_t wad_result[WAD_RESULT];

static uint32_t wad_ram(uint32_t p, uint32_t n)
{
    return p>=0xa0000000u && p<0xb0000000u && n<=0xb0000000u-p;
}
static uint32_t wad_fnv(uint32_t a, uint32_t n)
{
    uint32_t h=2166136261u;
    for (uint32_t i=0;i<n;++i) h=(h^WAD_B(a+i))*16777619u;
    return h;
}
/* 0 when everything is stock C 3.80, else the first failing check + 1:
 * spans 1..4, fingerprints 5.., then slots and the two wrapped words. */
static uint32_t z7_wad_mismatch(void)
{
    uint32_t k=1;
    for (uint32_t i=0;i<WAD_SPANS;++i,++k) if (wad_fnv(wad_spans[i][0],wad_spans[i][1])!=wad_spans[i][2]) return k;
    for (uint32_t i=0;i<WAD_CHECKS;++i,++k) if (wad_fnv(wad_checks[i][0],wad_checks[i][1])!=wad_checks[i][2]) return k;
    return 0;
}
static uint32_t wad_target(uint32_t i) { return (uint32_t)(uintptr_t)wad_code+wad_slots[i][2]+1u; }

/* Encode BL (kind 0), B.W (1) or Bcc.W (2 + cond) at `site` to `target`. */
static void wad_branch(uint32_t site, uint32_t target, uint32_t kind)
{
    uint32_t off=target-(site+4u),hi,lo;
    if (kind<2u) {
        uint32_t s=(off>>24)&1u,j1=1u^(((off>>23)&1u)^s),j2=1u^(((off>>22)&1u)^s);
        hi=0xf000u|(s<<10)|((off>>12)&0x3ffu);
        lo=(kind ? 0x9000u : 0xd000u)|(j1<<13)|(j2<<11)|((off>>1)&0x7ffu);
    } else {
        hi=0xf000u|(((off>>20)&1u)<<10)|((kind-2u)<<6)|((off>>12)&0x3fu);
        lo=0x8000u|(((off>>18)&1u)<<13)|(((off>>19)&1u)<<11)|((off>>1)&0x7ffu);
    }
    *(volatile uint16_t *)(uintptr_t)site=(uint16_t)hi;
    *(volatile uint16_t *)(uintptr_t)(site+2u)=(uint16_t)lo;
}
static void wad_stub(uint32_t stub, uint32_t target)
{
    *(volatile uint16_t *)(uintptr_t)stub=0xf8dfu;           /* ldr.w pc, [pc] */
    *(volatile uint16_t *)(uintptr_t)(stub+2u)=0xf000u;
    *(volatile uint32_t *)(uintptr_t)(stub+4u)=target;
}
void z7_wad_ring(const uint8_t *block, const uint8_t *stamp);

/* Module task, once: check, copy, re-point, publish. Nothing is installed
 * here; z7_wad_apply moves the slots. */
static void z7_wad_prepare(void)
{
    if (z7_wad_state) return;
    uint32_t bad=z7_wad_mismatch();
    if (bad) { z7_wad_refused=bad; z7_wad_state=2u; return; }
    uint32_t code=(uint32_t)(uintptr_t)wad_code;
    for (uint32_t i=0;i<WAD_SPANS;++i)
        for (uint32_t j=0;j<wad_spans[i][1];++j) wad_code[wad_spans[i][3]+j]=WAD_B(wad_spans[i][0]+j);
    for (uint32_t i=0;i<WAD_ESCAPES;++i) {
        uint32_t stub=code+WAD_STUBS_AT+8u*i;
        wad_stub(stub,wad_escapes[i][1]);
        wad_branch(code+wad_escapes[i][0],stub,wad_escapes[i][2]);
    }
    for (uint32_t i=0;i<WAD_OVERLAYS;++i) *(volatile uint32_t *)(uintptr_t)(code+wad_overlays[i][0])=wad_overlays[i][1];
    wad_stub(code+WAD_RING_STUB,(uint32_t)(uintptr_t)z7_wad_ring|1u);
    for (uint32_t i=0;i<WAD_ADAPTER_BYTES;++i) wad_code[WAD_ADAPTERS_AT+i]=wad_adapters[i];
    /* Publish as Starlight's relocated worker does (lv_boost.h): clean the
     * data cache, then invalidate the instruction cache and predictors. */
    WAD_F(0x101e9f39u,void,const void *,uint32_t)(wad_code,sizeof(wad_code));
    uint32_t zero=0;
    __asm__ volatile("dsb sy\n mcr p15,0,%0,c7,c1,0\n mcr p15,0,%0,c7,c1,6\n dsb sy\n isb sy" :: "r"(zero) : "memory");
    z7_wad_state=1u;
}

static uint32_t wad_swap(uint32_t slot, uint32_t from, uint32_t to)
{
    uint32_t expected=from;
    return __atomic_compare_exchange_n((uint32_t *)(uintptr_t)slot,&expected,to,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
}
void z7_wad_notify(uint32_t event, uint32_t packet, uint32_t c, uint32_t d);
void z7_wad_draw(void);
enum { WAD_MOVES=WAD_SLOTS+2u };
/* Move k: the subject task first (its copy holds the result filter), then
 * the two display wrappers, then the detection slots; OFF goes in reverse. */
static void wad_move(uint32_t k, uint32_t *slot, uint32_t *stock, uint32_t *ours)
{
    uint32_t i=k==0 ? WAD_SLOTS-1u : k<3u ? WAD_SLOTS+k-1u : k-3u;
    if (i<WAD_SLOTS) { *slot=wad_slots[i][0]; *stock=wad_slots[i][1]; *ours=z7_wad_state==1u ? wad_target(i) : 0; }
    else if (i==WAD_SLOTS) { *slot=WAD_NOTIFY; *stock=WAD_NOTIFY_STOCK; *ours=(uint32_t)(uintptr_t)z7_wad_notify|1u; }
    else { *slot=WAD_DRAW; *stock=WAD_DRAW_STOCK; *ours=(uint32_t)(uintptr_t)z7_wad_draw|1u; }
}
/* Worker and the a15 toggle: ON puts the copies and both wrappers in their
 * slots, all or none: only when every slot holds Nikon's value or ours
 * (a task slot that is still 0 waits). OFF, or anything else in a slot, puts
 * Nikon's values back. Only Nikon's or the module's values are ever moved. */
static void z7_wad_apply(void)
{
    uint32_t want=z7_wad_state==1u && !z7_wad_menu && __atomic_load_n(&z7_wad_on,__ATOMIC_ACQUIRE)==1u;
    uint32_t slot,stock,ours,installed=0,foreign=0;
    for (uint32_t k=0;k<WAD_MOVES;++k) {
        wad_move(k,&slot,&stock,&ours);
        uint32_t now=WAD_W(slot);
        if (now!=stock && now!=ours) { want=0; if (now) ++foreign; }
    }
    for (uint32_t n=0;n<WAD_MOVES;++n) {
        wad_move(want ? n : WAD_MOVES-1u-n,&slot,&stock,&ours);
        uint32_t now=WAD_W(slot);
        if (want && now==stock) { if (wad_swap(slot,stock,ours)) now=ours; }
        else if (!want && ours && now==ours) { if (wad_swap(slot,ours,stock)) now=stock; }
        if (ours && now==ours) ++installed;
    }
    z7_wad_installed=installed; z7_wad_foreign=foreign;
}

static uint32_t wad_want(void)
{
    if (__atomic_load_n(&z7_wad_on,__ATOMIC_ACQUIRE)!=1u || z7_wad_menu || z7_wad_state!=1u) return 0;
    return WAD_W(WAD_AREA)==WAD_WIDE_L && WAD_W(WAD_A4)-1u<=2u;
}
/* WonderLantern's af_validate_roi: signed XYXY with area. */
static uint32_t wad_valid(uint32_t r)
{
    return WAD_S(r)<WAD_S(r+4u) && WAD_S(r+2u)<WAD_S(r+6u);
}
/* Nikon's box center (0x10163ABC) and point-in-box (0x10163CE0). */
static uint32_t wad_inside(uint32_t box, uint32_t subject)
{
    int32_t x=(WAD_S(subject)+WAD_S(subject+4u))/2, y=(WAD_S(subject+2u)+WAD_S(subject+6u))/2;
    x=(int16_t)x; y=(int16_t)y;
    return WAD_S(box)<=x && x<=WAD_S(box+4u) && WAD_S(box+2u)<=y && y<=WAD_S(box+6u);
}

/* CV subject task (the copy of 0x100BAA0E), in place of Nikon's call
 * writer(block, frame + 0x2970). In Wide-area L with a4 on, for a frame that
 * is itself Wide-area L: keep the first subject when its center is inside
 * the frame's L box (frame + 0xE4), else report no subject; as
 * WonderLantern's af_select_subject decides. Nikon's block is not changed. */
__attribute__((used)) void z7_wad_ring(const uint8_t *block, const uint8_t *stamp)
{
    const uint8_t *out=block;
    uint32_t frame=(uint32_t)(uintptr_t)stamp-0x2970u;
    ++z7_wad_results;
    if (wad_want() && wad_ram(frame,0x2978u) && WAD_B(frame+0x20u)==WAD_WIDE_L) {
        for (uint32_t i=0;i<WAD_RESULT;++i) wad_result[i]=block[i];
        uint32_t r=(uint32_t)(uintptr_t)wad_result;
        if (!WAD_B(r+0x20u) && WAD_B(r+0x21u)-1u<=2u && WAD_W(r+0x2cu) &&
            wad_valid(frame+0xe4u) && wad_inside(frame+0xe4u,r+0x38u)) {
            WAD_W(r+0x2cu)=1u; ++z7_wad_kept;
        } else {
            WAD_B(r+0x20u)=0; WAD_B(r+0x21u)=0; WAD_W(r+0x2cu)=0; ++z7_wad_dropped;
        }
        out=wad_result;
    }
    WAD_F(WAD_WRITER,void,const uint8_t *,const uint8_t *)(out,stamp);
}

/* WonderLantern's af_display_subject: the packet and the live settings agree
 * on Wide-area L with a4 on, and the packet holds one valid subject. */
static uint32_t wad_display_subject(uint32_t p)
{
    if (WAD_B(p+0x44u)!=WAD_WIDE_L || WAD_W(WAD_AREA)!=WAD_WIDE_L) return 0;
    uint32_t a4=WAD_W(WAD_A4);
    if (a4!=WAD_B(p+0x5cu) || a4-1u>2u) return 0;
    if (WAD_B(p+0x55u) || WAD_B(p+0x56u)-1u>2u) return 0;
    if (WAD_W(p+0x328u)!=1u || WAD_W(p+0x348u)!=1u) return 0;
    if (!WAD_H(p+0x9cu) || !WAD_H(p+0x9eu)) return 0;
    return wad_valid(p+0xa0u);
}
/* AF task, in Nikon's display notify slot: mark the packet as Auto-area so
 * Nikon's display classifies and places the subject (their two display
 * patches), then Nikon's handler posts it to the GUI. */
__attribute__((used)) void z7_wad_notify(uint32_t event, uint32_t packet, uint32_t c, uint32_t d)
{
    if (event==WAD_EVENT && packet==WAD_PACKET) {
        uint32_t show=wad_want() && wad_display_subject(packet);
        ++z7_wad_notices;
        if (show) { WAD_B(packet+0x44u)=WAD_AUTO; ++z7_wad_shown; }
        wad_showing=show;
    }
    WAD_F(WAD_NOTIFY_STOCK,void,uint32_t,uint32_t,uint32_t,uint32_t)(event,packet,c,d);
}

/* GUI task, from z7_wad_draw after Nikon's drawer returned 0 for the subject
 * call in 0x1043691C: WonderLantern's .Lappend_outline. geometry and lines
 * are that function's r11 (object + 0x40C) and r7 (object + 0x650), record
 * its r5, arg its r10 (the drawer's stack argument). */
__attribute__((used)) void z7_wad_outline(uint32_t drawers, uint32_t geometry, uint32_t lines, uint32_t record, uint32_t arg)
{
    (void)drawers;
    uint32_t object=geometry-0x40cu, packet=WAD_W(WAD_DISPLAY+0x6cu);
    if (lines!=object+0x650u || !wad_showing || !wad_want() || packet!=WAD_PACKET) return;
    if (WAD_B(packet+0x44u)!=WAD_AUTO || WAD_B(record+4u)-5u>1u || WAD_H(lines+0x18u)>=WAD_LINES_MAX) return;
    uint32_t g[0x258u/4u];
    uint32_t a=(uint32_t)(uintptr_t)g;
    WAD_F(0x10170a81u,void,void *,uint32_t)(g,sizeof(g));
    WAD_B(a+4u)=4u;
    WAD_B(a+0x1d0u)=WAD_W(WAD_DISPLAY+0x40u) ? 1u : 0u;
    WAD_F(0x10365543u,void,uint32_t,uint32_t,uint32_t)(a,packet,arg);
    uint32_t w=WAD_H(a+6u), h=WAD_H(a+8u);
    if (!w || !h) return;
    WAD_H(a+4u)=(uint16_t)w; WAD_H(a+6u)=(uint16_t)h;
    /* Palette 1 red, 2 green; green only once focus is confirmed. */
    uint32_t green=WAD_B(packet+0x4cu)==2u && WAD_W(packet+0x7cu);
    WAD_B(a+8u)=(uint8_t)WAD_F(0x1048895bu,uint32_t,uint32_t,uint32_t)(object,green ? 2u : 1u);
    for (uint32_t i=0;i<16u;i+=4u) WAD_W(a+0x1f8u+i)=WAD_W(geometry+0x1f8u+i);
    uint32_t r=WAD_F(0x104641f1u,uint32_t,uint32_t,uint32_t)(a,1u);
    if (!r) return;
    WAD_F(0x105245d5u,void,uint32_t,uint32_t,uint32_t,uint32_t)(r,a,lines,lines+0x18u);
    ++z7_wad_outlines; if (green) ++z7_wad_green;
}
/* In drawer slot 0xA181B998: Nikon's drawer with the same five arguments,
 * then the outline when the call came from 0x1043691C's subject draw and
 * Nikon's drawer returned 0. r5 is that caller's record, untouched here. */
__attribute__((naked,used)) void z7_wad_draw(void)
{
    __asm__ volatile(
        "push {r4, r5, r6, r7, r8, lr}\n"
        "sub sp, #8\n"
        "mov r8, r0\n"
        "mov r6, r1\n"
        "mov r7, r2\n"
        "ldr r4, [sp, #32]\n"
        "str r4, [sp]\n"
        "ldr r12, =0x10523c9d\n"
        "blx r12\n"
        "cbnz r0, 1f\n"
        "ldr r1, [sp, #28]\n"
        "ldr r2, =0x10436a31\n"
        "cmp r1, r2\n"
        "bne 2f\n"
        "mov r0, r8\n"
        "mov r1, r6\n"
        "mov r2, r7\n"
        "mov r3, r5\n"
        "bl z7_wad_outline\n"
        "2:\n"
        "movs r0, #0\n"
        "1:\n"
        "add sp, #8\n"
        "pop {r4, r5, r6, r7, r8, pc}\n"
        ".ltorg\n");
}

/* a15 is saved in its own 16-byte file, A:\Z7WAD.DAT, by the module worker
 * after the value has been stable for two worker ticks. No file or a damaged
 * one: OFF. Same format as f10's Z7SSN.DAT. */
enum { WAD_MAGIC=0x4457375au /* "Z7WD" */, WAD_VERSION=1u };
volatile uint32_t z7_wad_loaded, z7_wad_saves, z7_wad_errors;
static uint32_t z7_wad_saved, z7_wad_observed, z7_wad_quiet, z7_wad_retry;
static _Alignas(64) uint32_t z7_wad_record[16];
static const char z7_wad_path[]="A:\\Z7WAD.DAT";
static uint32_t z7_wad_check(uint32_t s) { return WAD_MAGIC^(WAD_VERSION<<8)^s*0x9e3779b1u; }
static void z7_wad_load(void)
{
    z7_wad_loaded=2u;
    uint32_t fd=WAD_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_wad_path,0,0),actual=0;
    if ((int32_t)fd>=0) {
        WAD_F(0x101e9f77u,void,void *,uint32_t)(z7_wad_record,sizeof(z7_wad_record));
        uint32_t r=WAD_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_wad_record,sizeof(z7_wad_record),&actual);
        WAD_F(0x101e9f77u,void,void *,uint32_t)(z7_wad_record,sizeof(z7_wad_record));
        uint32_t closed=WAD_F(0x1027bfcdu,uint32_t,uint32_t)(fd),s=z7_wad_record[2];
        if (!r && !closed && actual==16u && z7_wad_record[0]==WAD_MAGIC && z7_wad_record[1]==WAD_VERSION &&
            s<=1u && z7_wad_record[3]==z7_wad_check(s)) { z7_wad_on=s; z7_wad_loaded=1u; }
    }
    z7_wad_saved=z7_wad_observed=z7_wad_on;
}
static void z7_wad_save(void)
{
    uint32_t s=z7_wad_on;
    if (s==z7_wad_saved) return;
    if (s!=z7_wad_observed) { z7_wad_observed=s; z7_wad_quiet=0; return; }
    if (z7_wad_quiet<2u) { ++z7_wad_quiet; return; }
    if (z7_wad_retry) { --z7_wad_retry; return; }
    z7_wad_record[0]=WAD_MAGIC; z7_wad_record[1]=WAD_VERSION; z7_wad_record[2]=s; z7_wad_record[3]=z7_wad_check(s);
    WAD_F(0x101e9f39u,void,const void *,uint32_t)(z7_wad_record,sizeof(z7_wad_record));
    uint32_t fd=WAD_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_wad_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=WAD_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_wad_record,16u,&actual);
        uint32_t closed=WAD_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=16u)) r=1u;
    }
    if (!r) { z7_wad_saved=s; ++z7_wad_saves; } else { ++z7_wad_errors; z7_wad_retry=5u; }
}
/* Module worker: load once, prepare once, keep the slots in step, save. */
static void z7_wad_worker(void)
{
    if (!z7_wad_loaded) z7_wad_load();
    z7_wad_prepare();
    z7_wad_apply();
    z7_wad_save();
}
#endif
