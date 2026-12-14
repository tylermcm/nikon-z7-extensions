/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 JKWTCN; Nikon Z7 Extensions contributors.
 * Original-Z7 review redesign. GUI publishes; loader worker submits immutable
 * requests; DisplayService alone converts/records parameters. The two selected
 * source-loop callsites alone own the frame role. No exclusive instructions.
 */
#ifndef Z7_PHOTO_HIGHLIGHTS_SERIAL_H
#define Z7_PHOTO_HIGHLIGHTS_SERIAL_H
#include "serial_zebra.h"
#include "../plugins/highlight_context.h"
#define SZ_COMMAND 0x7a375a42u
#define SZ_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
static void sz_barrier(void) { __asm__ volatile("dmb sy" ::: "memory"); }
static volatile _Atomic uint32_t sz_intent[2],sz_turn;
_Static_assert(sizeof(_Atomic uint32_t)==4,"Word publication ABI");
/* Nonwaiting Peterson admission. One writer per role; aligned turn stores
 * may have both writers. DMB before/after turn gives the ordering required by
 * Peterson. All shared publications use load/store-only word atomics; there
 * is no fetch, exchange or CAS. A loser withdraws, never polls for release. */
static __attribute__((noinline)) uint32_t sz_enter(uint32_t role)
{
    if (sz_intent[role]) return 0; /* Same-task recursion is not a second owner. */
    sz_intent[role]=1;sz_barrier();sz_turn=1u-role;sz_barrier();
    uint32_t peer=sz_intent[1u-role];sz_barrier();uint32_t turn=sz_turn;sz_barrier();
    if (peer && turn==1u-role) { sz_intent[role]=0;sz_barrier();return 0; }
    return 1;
}
static void sz_leave(uint32_t role) { sz_barrier();sz_intent[role]=0;sz_barrier(); }
static volatile struct { _Atomic uint32_t sequence,value,eligible,state; } sz_gui;
static volatile _Atomic uint32_t sz_consumer_fault,sz_applied,sz_applied_state,sz_armed;
static uint32_t sz_depth,sz_cleanup_needed; /* sole writer: consumer */
static volatile struct { _Atomic uint32_t sequence,state,generation,data[25]; } sz_baseline;
static struct {
    uint32_t descriptor[7],payload[26];
    volatile _Atomic uint32_t state,send_returned,completed;
    uint32_t value,epoch,display_state,generation;
} sz_request;
/* 0 idle -> 1 building -> 2 pending -> 3 consuming -> 4 retired.
 * The worker owns 0/1/2 and immutable metadata; the sole native consumer owns
 * 3/4 and completion. Only the worker retires 4 to 0 after send returns. */
static uint32_t sz_input_pointer,sz_input_permission; /* sole writer: source task */
volatile uint32_t z7_sz_submitted,z7_sz_applied,z7_sz_cancelled,z7_sz_frames,z7_sz_parked;
static uint32_t sz_read(uint32_t *value,uint32_t *eligible,uint32_t *state,uint32_t *epoch)
{
    for (uint32_t n=0;n<3;++n) {
        uint32_t seq=sz_gui.sequence;if (seq&1u) continue;
        sz_barrier();uint32_t v=sz_gui.value,e=sz_gui.eligible,s=sz_gui.state;sz_barrier();
        if (seq && seq==sz_gui.sequence) { *value=v;*eligible=e;*state=s;*epoch=seq;return 1; }
    }
    return 0;
}
static uint32_t sz_context(struct z7_highlight_context *c)
{
    uint32_t pages=W(0xa181f91cu),menu=B(0xa182ed2cu),playback=B(0xa183de04u);
    return z7_ndm_menu==0 && !B(0xa18237c6u) && !B(0xa201d510u) &&
        (menu==0 || menu==4) && (playback==0 || playback==4) &&
        !information_components_blocked() && ram(pages,16) && !W(pages+8) &&
        z7_highlight_context_read(c) && c->mode==0 && c->output_kind==1 &&
        c->selector==0 && c->ready==1 && (c->service==3 || c->service==4);
}
static __attribute__((noinline)) void serial_gui_publish(void)
{
    struct z7_highlight_context c;uint32_t v=z7_ph_value,e=sz_context(&c),state=e?c.state:0;
    if (!ph_valid(v)) v=4;
    if (sz_gui.sequence && sz_gui.value==v && sz_gui.eligible==e && sz_gui.state==state) return;
    uint32_t seq=sz_gui.sequence;
    if (seq>=0xfffffffcu) { sz_gui.sequence=0xffffffffu;return; } /* Park; never reuse an identity. */
    sz_gui.sequence=seq+1;sz_barrier();sz_gui.value=v;sz_gui.eligible=e;sz_gui.state=state;
    sz_barrier();sz_gui.sequence=seq+2;
}
static uint32_t sz_snapshot(uint32_t *state,uint32_t *generation,uint32_t *data)
{
    for (uint32_t n=0;n<3;++n) {
        uint32_t seq=sz_baseline.sequence;if (!seq || (seq&1u)) continue;
        sz_barrier();uint32_t s=sz_baseline.state,g=sz_baseline.generation;
        for (uint32_t i=0;i<25;++i) data[i]=sz_baseline.data[i];
        sz_barrier();if (seq==sz_baseline.sequence) { *state=s;*generation=g;return 1; }
    }
    return 0;
}
static void sz_note_native(const uint32_t *data,uint32_t state)
{
    uint32_t seq=sz_baseline.sequence;
    if (seq>=0xfffffffcu || sz_baseline.generation==0xffffffffu) { sz_consumer_fault=1;return; }
    sz_baseline.sequence=seq+1;sz_barrier();sz_baseline.state=state;sz_baseline.generation=sz_baseline.generation+1;
    for (uint32_t i=0;i<25;++i) sz_baseline.data[i]=data[0]?data[i]:0;
    sz_barrier();sz_baseline.sequence=seq+2;
}
static void sz_complete(uint32_t command,void *context)
{
    if (context==&sz_request && (command==0x42060007u || command==SZ_COMMAND) && sz_request.state==3) {
        sz_request.completed=1;sz_barrier();
    }
}
/* MIT photo_highlights request construction from JKWTCN, independently bound
 * to the original Z7 converter. All padding is initialized. */
static void sz_convert(uint32_t value,uint32_t *data)
{
    struct { uint32_t enabled;uint8_t reserved[2];uint16_t groups[8],padding;
        uint32_t horizontal,vertical;uint8_t patterns[2],tail[2]; } request;
    static const uint16_t levels[]={255,248,235,224,213,202,191,180};
    for (uint32_t i=0;i<sizeof(request);++i) ((volatile uint8_t *)&request)[i]=0;
    request.enabled=!!(value&3u);request.horizontal=request.vertical=4;
    for (uint32_t i=0;i<2;++i) {
        request.groups[i*4]=255;request.groups[i*4+1]=levels[value>>2];
        request.groups[i*4+2]=15;request.groups[i*4+3]=5;request.patterns[i]=(value&3u)?(value&3u)-1u:2u;
    }
    for (uint32_t i=0;i<25;++i) data[i]=0;
    SZ_F(0x1034fe23u,void,void *,const void *,uint32_t)(data,&request,1);
}
static uint32_t sz_before(void *packet)
{
    ++sz_depth;
    uint32_t token=0x200u,own=packet==sz_request.descriptor;
    if (sz_depth!=1) { sz_consumer_fault=1;return token|(own?3u:0u); }
    if (!own) {
        uintptr_t p=(uintptr_t)packet;
        if ((p&3u) || !ram(p,28) || W(p+16)!=0x42060007u || B(0xa180a568u) || W(0xa24e1e00u)) return token;
        uint32_t src=W(p+20),state=W(0xa180a588u);
        if (!ram(src,104) || !ram(state,0x22c) || W(src)>1) return token;
        sz_applied=0;sz_barrier();sz_note_native((const void *)(uintptr_t)src,state);
        if (sz_enter(1)) token|=0x100u;
        else { sz_consumer_fault=1;++z7_sz_parked; }
        return token;
    }
    sz_barrier();if (sz_request.state!=2) return token|3u;
    sz_request.state=3;sz_barrier();
    if (!sz_enter(1)) { ++z7_sz_cancelled;return token|2u; }
    token|=0x100u;
    uint32_t value,eligible,state,epoch;
    if (!sz_read(&value,&eligible,&state,&epoch)) return token|2u;
    if (!eligible || !(value&3u)) value=4;
    struct z7_highlight_context live;
    if (!z7_highlight_context_read(&live) || live.mode || live.selector || live.output_kind!=1 ||
        live.ready!=1 || (live.service!=3 && live.service!=4) || live.state!=sz_request.display_state ||
        ((value&3u) && !sz_context(&live))) return token|2u;
    if (sz_consumer_fault ||
        epoch!=sz_request.epoch || (sz_request.generation && sz_request.generation!=sz_baseline.generation) ||
        W(0xa180a588u)!=sz_request.display_state ||
        (value&3u ? (state!=sz_request.display_state || value!=sz_request.value) : sz_request.value&3u)) {
        ++z7_sz_cancelled;return token|2u;
    }
    if (!sz_request.generation) {
        uint32_t state_now=W(0xa180a588u);
        if (!ram(state_now,0x22c) || W(state_now+0x28)>1) return token|2u;
        sz_note_native((const void *)(uintptr_t)(state_now+0x28),state_now);
    }
    if (value&3u) sz_convert(value,sz_request.payload);
    sz_request.descriptor[4]=0x42060007u;
    return token|1u;
}
static void sz_after(void *packet,uint32_t token)
{
    uint32_t own=packet==sz_request.descriptor,decision=token&255u,cleanup=sz_cleanup_needed;
    if ((token&0x100u) && own && decision==1 && sz_request.payload[25]==1 && sz_request.completed) {
        sz_applied_state=sz_request.display_state;sz_barrier();sz_applied=sz_request.value+1u;sz_cleanup_needed=!!(sz_request.value&3u);++z7_sz_applied;
    }
    if ((token&0x100u) && cleanup && (!own || !(sz_request.value&3u)) && ram(W(0xa180a588u),0x22c) && !W(0xa24e1e00u) && !B(0xa180a568u)) {
        /* This is the unchanged native gate, after its native parameter copy.
         * It owns permission/state bookkeeping; we never write state+0x20. */
        SZ_F(0x1023b76fu,uint32_t,uint32_t)(0);sz_cleanup_needed=0;
    }
    if (token&0x100u) sz_leave(1);
    if (token&0x200u) --sz_depth;
    if (own && decision!=3) sz_request.descriptor[4]=SZ_COMMAND;
    /* LAST request access. Missing completion remains resident, never reused. */
    if (own && decision!=3 && sz_request.state==3 && sz_request.completed) { sz_barrier();sz_request.state=4; }
}
static uint32_t sz_frame(uint32_t output,void *frame)
{
    uint32_t original=(uint32_t)(uintptr_t)frame,value,eligible,state,epoch;
    if (output || (original&3u) || !ram(original,0x4b8) || B(original) ||
        !sz_read(&value,&eligible,&state,&epoch) || !(value&3u) || !eligible || sz_consumer_fault ||
        sz_applied!=value+1u || sz_applied_state!=state || W(0xa180a588u)!=state || W(original+0x34)>1) return 0;
    struct z7_highlight_context live;
    if (!sz_context(&live) || live.state!=state) return 0;
    if (!sz_enter(0)) return 0;
    /* A fresh check follows admission; a parameter owner cannot straddle it. */
    sz_barrier();if (sz_consumer_fault || sz_applied!=value+1u || sz_gui.sequence!=epoch) { sz_leave(0);return 0; }
    /* Nikon retains this exact native metadata pointer. Do not substitute a
     * stack/private copy. Borrow only its aligned input gate word for the
     * existing source call, then restore it before returning to its owner. */
    sz_input_pointer=original+0x34;sz_input_permission=W(sz_input_pointer);
    W(sz_input_pointer)=1;sz_barrier();++z7_sz_frames;
    return 1;
}
static void sz_frame_done(uint32_t token)
{
    if (!token || !sz_input_pointer) return;
    /* Borrowed input is restored unconditionally. This requires exclusive
     * metadata ownership for the duration of the native source call; a native
     * writer of the same word would be overwritten, including a write of 1. */
    W(sz_input_pointer)=sz_input_permission;
    sz_barrier();sz_input_pointer=0;sz_leave(0);
}
static uint32_t sz_available(void) { return !sz_consumer_fault; }
static const struct z7_serial_zebra_hooks serial_hooks={Z7_SERIAL_ZEBRA_MAGIC,sizeof(serial_hooks),sz_before,sz_after,sz_frame,sz_frame_done,sz_available,(const volatile uint32_t *)&sz_armed};
static __attribute__((noinline)) void serial_worker(void)
{
    persistence_worker();
    if (W(0xa1836f8cu+16)!=(uint32_t)(uintptr_t)callbacks) return;
    uint32_t status=sz_request.state;sz_barrier();
    if (status==4 && sz_request.send_returned) { sz_request.state=0;status=0; }
    if (status || sz_consumer_fault) return;
    uint32_t value,eligible,state,epoch,baseline_state,generation,data[25];
    if (!sz_read(&value,&eligible,&state,&epoch)) return;
    if (!(value&3u) && (!sz_applied || !(sz_applied-1u&3u))) { sz_barrier();sz_armed=0;return; }
    uint32_t rearm=!sz_armed;sz_armed=1;sz_barrier();
    if (!sz_snapshot(&baseline_state,&generation,data)) {
        baseline_state=state;generation=0;
        for (uint32_t i=0;i<25;++i) data[i]=0;
    }
    if (!(value&3u) || !eligible) { if (!sz_applied || !(sz_applied-1u&3u)) return;value=4;state=baseline_state; }
    if (sz_applied==value+1u && sz_applied_state==state) return;
    if (state!=baseline_state || W(0xa180a588u)!=state || W(0xa24e1e00u) || B(0xa180a568u)) return;
    sz_request.state=1;sz_request.send_returned=sz_request.completed=0;
    sz_request.value=value;sz_request.epoch=epoch;sz_request.display_state=state;sz_request.generation=rearm?0:generation;
    for (uint32_t i=0;i<26;++i) sz_request.payload[i]=i<25?data[i]:0;
    SZ_F(0x1034efb1u,void *,uint32_t,uint32_t,uint32_t,void *,uint32_t,void *)(16,0,0,sz_request.payload,(uint32_t)(uintptr_t)sz_complete,sz_request.descriptor);
    sz_request.descriptor[6]=(uint32_t)(uintptr_t)&sz_request;
    sz_request.descriptor[4]=SZ_COMMAND; /* Unregistered/inactive host delegates to native rejection, never a parameter write. */
    sz_barrier();sz_request.state=2;sz_barrier();++z7_sz_submitted;
    (void)SZ_F(0x1023aab3u,uint32_t,void *)(sz_request.descriptor);
    sz_barrier();sz_request.send_returned=1;
}
#endif
