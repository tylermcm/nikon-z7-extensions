/* SPDX-License-Identifier: MIT. Read-only JPEG pre-capture probe, original Z7 C 3.80.
 * Concept (intercepting the still-image card writers) follows JKWTCN's MIT
 * z7ii-extensions plugins/pre_capture; every Z7 address was derived from the
 * Z7 firmware and confirmed in an assisted QEMU boot (each slot held its
 * native, the only such word in RAM):
 *   file task dispatcher  slot 0xA2343618 = 0x100AAE57  (flags; request [0xA188D78C+0x1C])
 *   card task dispatcher  slot 0xA23435E4 = 0x100AB0AB  (flags; request [0xA188D78C+0x18])
 *   pipeline notify       slot 0xA188D798 = 0x101F5D3B  (event, argument; 0x041Axxxx)
 * The image-saved notice (0xA18D2750) is not hooked here: this build's shutter
 * sound and inverted playback already wrap it.
 *
 * The hooks only read. Each copies its arguments, a timestamp and 96 words
 * of the request/argument, then jumps to the stock handler
 * with every register restored and no extra stack. Files are written from the
 * module's own worker task, never from a writer task: after three quiet
 * seconds, at most every ten seconds, at most forty times per power-on.
 *
 * Request layout (from the Z7 writers 0x100AAD54 / 0x100AAFE0): owner +0xC,
 * card count +0x7C, card record n at +0x90*n+0x20, file count +0x2C0, file
 * record n at +0x90*n+0x268; owner context +0x3A4, destination byte
 * context+0x249E, leases owner+0x330 (card) / +0x340 (file), id status
 * owner+0x2C. File requests copy words +0x0..+0xFC and +0x2A0..+0x31C; card
 * requests +0x0..+0x17C; notify arguments +0x0..+0x17C.
 *
 * File A:\Z7PRE.DAT (not .BIN), fixed size, struct pre_log below: the first
 * 32 events, then a ring of the latest 128.
 */
#ifndef Z7_PRECAP_LOG_H
#define Z7_PRECAP_LOG_H
#define PRE_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define PRE_SLOT_FILE 0xa2343618u
#define PRE_NATIVE_FILE 0x100aae57u
#define PRE_SLOT_CARD 0xa23435e4u
#define PRE_NATIVE_CARD 0x100ab0abu
#define PRE_SLOT_NOTIFY 0xa188d798u
#define PRE_NATIVE_NOTIFY 0x101f5d3bu
#define PRE_FILE_STATE 0xa188d78cu
enum { PRE_FIRST=32u, PRE_RING=128u, PRE_EVENTS=PRE_FIRST+PRE_RING, PRE_WORDS=96u, PRE_CODES=32u,
       PRE_QUIET_MS=3000u, PRE_BUSY_MS=10000u, PRE_MAX_SAVES=40u };
/* kind 0 file dispatcher, 1 card dispatcher, 2 pipeline notify.
 * a0/a1: flags,request (0, 1) or event,argument (2). ptr: the block copied
 * into words (request for 0/1, argument for 2); 0 when not readable RAM.
 * derived (0/1 only, 0 when unreadable): owner, context, destination byte,
 * card lease, file lease, id status, file count, card count. */
struct pre_event { uint32_t seq,ms,kind,a0,a1,ptr,words[PRE_WORDS],derived[8]; };
struct pre_header {
    uint32_t magic,version,event_bytes,events,stored,installed,saves,by_kind[3];
    uint32_t codes[PRE_CODES][2];   /* notify event code, count */
};
struct pre_log { struct pre_header h; struct pre_event event[PRE_EVENTS]; };
static _Alignas(64) struct pre_log z7_pre_log;
volatile uint32_t z7_pre_events,z7_pre_installed,z7_pre_last_ms,z7_pre_written,
    z7_pre_saves,z7_pre_save_errors,z7_pre_save_ms,z7_pre_busy;
static const char z7_pre_path[]="A:\\Z7PRE.DAT";

static uint32_t pre_ram(uint32_t p,uint32_t bytes)
{
    return !(p&3u) && p>=0xa0000000u && p<0xb0000000u && bytes<=0xb0000000u-p;
}
static void pre_code(uint32_t code)
{
    for (uint32_t i=0;i<PRE_CODES;++i) {
        if (z7_pre_log.h.codes[i][0]==code && z7_pre_log.h.codes[i][1]) { ++z7_pre_log.h.codes[i][1];return; }
        if (!z7_pre_log.h.codes[i][1]) { z7_pre_log.h.codes[i][0]=code;z7_pre_log.h.codes[i][1]=1;return; }
    }
}
#ifdef Z7_PRECAP_COPY
#include "precap_copy.h"
#endif
/* Runs on Nikon's writer/notify tasks. Read-only. A claim word keeps two
 * tasks from filling the same slot; a call that loses the claim is counted
 * in by_kind only. */
__attribute__((used,noinline)) void z7_pre_record(uint32_t a0,uint32_t a1,uint32_t kind)
{
    if (kind>2u) return;
    ++z7_pre_log.h.by_kind[kind];
    uint32_t ptr=kind==0u ? PRE_W(PRE_FILE_STATE+0x1cu) : kind==1u ? PRE_W(PRE_FILE_STATE+0x18u) : a1;
    if (kind<2u) a1=ptr;
#ifdef Z7_PRECAP_COPY
    if (kind==1u) z7_prc_card(a0,ptr);
#endif
    uint32_t idle=0;
    if (!__atomic_compare_exchange_n(&z7_pre_busy,&idle,1u,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return;
    if (kind>=2u) pre_code(a0);
    uint32_t seq=z7_pre_events++;
    struct pre_event *e=&z7_pre_log.event[seq<PRE_FIRST ? seq : PRE_FIRST+(seq-PRE_FIRST)%PRE_RING];
    e->seq=seq;e->ms=z7_pn_now();e->kind=kind;e->a0=a0;e->a1=a1;
    if (pre_ram(ptr,4u*PRE_WORDS)) {
        e->ptr=ptr;
        for (uint32_t i=0;i<PRE_WORDS;++i) e->words[i]=PRE_W(ptr+4u*i);
    } else {
        e->ptr=0;
        for (uint32_t i=0;i<PRE_WORDS;++i) e->words[i]=0;
    }
    for (uint32_t i=0;i<8u;++i) e->derived[i]=0;
    if (kind==0u && e->ptr && pre_ram(ptr+0x2a0u,128u))
        for (uint32_t i=0;i<32u;++i) e->words[64u+i]=PRE_W(ptr+0x2a0u+4u*i);
    else if (kind==0u)
        for (uint32_t i=64u;i<PRE_WORDS;++i) e->words[i]=0;
    if (kind<2u && e->ptr) {
        uint32_t owner=PRE_W(ptr+0xcu);
        e->derived[0]=owner;
        if (kind==0u && pre_ram(ptr+0x2c0u,4u)) e->derived[6]=PRE_W(ptr+0x2c0u);
        e->derived[7]=PRE_W(ptr+0x7cu);
        if (pre_ram(owner,0x3a8u)) {
            uint32_t context=PRE_W(owner+0x3a4u);
            e->derived[1]=context;e->derived[3]=PRE_W(owner+0x330u);
            e->derived[4]=PRE_W(owner+0x340u);e->derived[5]=PRE_W(owner+0x2cu);
            if (pre_ram(context&~3u,0x24a0u))
                e->derived[2]=*(volatile uint8_t *)(uintptr_t)(context+0x249eu);
        }
    }
    z7_pre_last_ms=z7_pn_now();
    __atomic_store_n(&z7_pre_busy,0u,__ATOMIC_RELEASE);
}
/* Entries installed in the slots: record, restore every argument register,
 * jump to the stock handler (same registers, no extra stack). */
#define PRE_HOOK(name,kind,native) \
__attribute__((naked,used)) void name(void) \
{ \
    __asm__ volatile( \
        "push {r0, r1, r2, r3, r12, lr}\n" \
        "movs r2, #" #kind "\n" \
        "bl z7_pre_record\n" \
        "pop {r0, r1, r2, r3, r12, lr}\n" \
        "ldr r12, =" #native "\n" \
        "bx r12\n" \
        ".ltorg\n"); \
}
PRE_HOOK(z7_pre_hook_file,0,0x100aae57)
#ifdef Z7_PRECAP
/* Pre-capture: log, then ask precap.h whether it takes this job; if not,
 * the stock dispatcher runs with every register as received. */
__attribute__((used,noinline)) uint32_t z7_pcp_card_take(uint32_t flags);
__attribute__((naked,used)) void z7_pre_hook_card(void)
{
    __asm__ volatile(
        "push {r0, r1, r2, r3, r12, lr}\n"
        "movs r2, #1\n"
        "bl z7_pre_record\n"
        "ldr r0, [sp]\n"
        "bl z7_pcp_card_take\n"
        "cmp r0, #0\n"
        "pop {r0, r1, r2, r3, r12, lr}\n"
        "bne 1f\n"
        "ldr r12, =0x100ab0ab\n"
        "bx r12\n"
        "1: bx lr\n"
        ".ltorg\n");
}
#else
PRE_HOOK(z7_pre_hook_card,1,0x100ab0ab)
#endif
PRE_HOOK(z7_pre_hook_notify,2,0x101f5d3b)
__attribute__((noinline)) static void z7_pre_save(void)
{
    struct pre_log *l=&z7_pre_log;
    uint32_t n=z7_pre_events;
    l->h.magic=0x4552375au;l->h.version=2;l->h.event_bytes=sizeof(struct pre_event);
    l->h.events=n;l->h.stored=n<PRE_EVENTS ? n : PRE_EVENTS;
    l->h.installed=z7_pre_installed;l->h.saves=z7_pre_saves;
    uint32_t bytes=(uint32_t)sizeof(*l);
    VM_F(0x101e9f39u,void,const void *,uint32_t)(l,bytes);
    uint32_t fd=VM_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_pre_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=VM_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,l,bytes,&actual);
        uint32_t closed=VM_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_pre_save_errors; else { ++z7_pre_saves;z7_pre_written=n; }
}
static const uint32_t z7_pre_slots[3]={PRE_SLOT_FILE,PRE_SLOT_CARD,PRE_SLOT_NOTIFY};
static const uint32_t z7_pre_natives[3]={PRE_NATIVE_FILE,PRE_NATIVE_CARD,PRE_NATIVE_NOTIFY};
/* Module worker task: install each hook once, only over its stock entry,
 * then save after the writers have been quiet for three seconds. */
__attribute__((noinline)) static void z7_pre_worker(void)
{
    static void (*const hooks[3])(void)={z7_pre_hook_file,z7_pre_hook_card,z7_pre_hook_notify};
    for (uint32_t i=0;i<3u;++i) {
        if (!(z7_pre_installed&(1u<<i)) && PRE_W(z7_pre_slots[i])==z7_pre_natives[i]) {
            z7_pre_installed|=1u<<i;
            __asm__ volatile("dmb sy" ::: "memory");
            PRE_W(z7_pre_slots[i])=(uint32_t)(uintptr_t)hooks[i]|1u;
        }
    }
    uint32_t n=z7_pre_events,now=z7_pn_now();
#ifdef Z7_PRECAP_COPY
    z7_prc_worker(now-z7_pre_last_ms>=PRE_QUIET_MS);
#endif
    if (n==z7_pre_written || z7_pre_saves+z7_pre_save_errors>=PRE_MAX_SAVES) return;
    if (now-z7_pre_last_ms>=PRE_QUIET_MS || now-z7_pre_save_ms>=PRE_BUSY_MS) { z7_pre_save_ms=now;z7_pre_save(); }
}
#ifdef Z7_PRECAP
#include "precap.h"
#endif
#endif
