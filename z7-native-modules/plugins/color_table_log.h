/* SPDX-License-Identifier: MIT. Read-only colour-table logger, original Z7 C 3.80.
 * Concept (ISP root / RGB / CPXS tables at the upload workers) follows JKWTCN's
 * MIT z7ii-extensions; every Z7 address here was derived from the Z7 firmware:
 * two upload workers, A 0x100D6130 (task object 0xA1D87FD0, installer
 * 0x100D6234) and B 0x100D6024 (object 0xA1D8813C, installer 0x100D6244), are
 * message entries whose slot is object+0x2C (0x101F242A). Messages
 * 0x42170801/02 carry an ISP root at +0x14; A uploads it to target
 * [0xA180B694+4] and/or [+8], B to [+8]. Other codes go on to 0x100D56EC.
 *
 * The hooks only read: they copy the root and the tables it points at (or,
 * for other codes, the first eight message words), then jump to the stock
 * worker with every register restored. Files are written from the module's
 * own worker task, never from an upload task: after three quiet seconds, at
 * most every ten seconds, and at most forty times per power-on.
 *
 * Version 2 file (A:\Z7CLR.DAT; not .BIN, so Z7APP.BIN stays the card's only
 * .BIN file), fixed size: struct clr_log as laid out
 * below. entries[w] says how many of worker w's 16 slots are valid (first
 * four, then a ring of the latest twelve).
 */
#ifndef Z7_COLOR_TABLE_LOG_H
#define Z7_COLOR_TABLE_LOG_H
#define CLR_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define CLR_SLOT_A 0xa1d87ffcu
#define CLR_NATIVE_A 0x100d6131u
#define CLR_SLOT_B 0xa1d88168u
#define CLR_NATIVE_B 0x100d6025u
#define CLR_CODE 0x42170801u
enum { CLR_FIRST=4u, CLR_RING=12u, CLR_ENTRIES=CLR_FIRST+CLR_RING, CLR_ROOT=53u, CLR_MATRIX=176u,
       CLR_RGB=6u, CLR_RGB_BYTES=132u, CLR_CPXS=12u, CLR_CPXS_BYTES=64u, CLR_OTHER=32u, CLR_OTHER_WORDS=8u,
       CLR_QUIET_MS=3000u, CLR_BUSY_MS=10000u, CLR_MAX_SAVES=40u };
struct clr_entry {
    uint32_t seq,ms,code,msg,root,flags;      /* flags: bit0 matrix, bits 8-13 RGB, bits 16-27 CPXS copied */
    uint32_t words[CLR_ROOT];
    uint32_t rgb_ptr[CLR_RGB],cpxs_ptr[CLR_CPXS];
    uint8_t matrix[CLR_MATRIX];
    uint8_t rgb[CLR_RGB][CLR_RGB_BYTES];
    uint8_t cpxs[CLR_CPXS][CLR_CPXS_BYTES];
};
struct clr_other { uint32_t worker_seq,ms,msg,words[CLR_OTHER_WORDS]; };   /* worker in bit 31 */
struct clr_header {
    uint32_t magic,version,entry_bytes,other_bytes,entries[2],events[2],by_code[2][3],installed,others,saves,pad;
    struct clr_other other[CLR_OTHER];
};
struct clr_log { struct clr_header h; struct clr_entry entry[2][CLR_ENTRIES]; };
static _Alignas(64) struct clr_log z7_clr_log;
volatile uint32_t z7_clr_events[2],z7_clr_others,z7_clr_installed,z7_clr_last_ms,z7_clr_written,
    z7_clr_saves,z7_clr_save_errors,z7_clr_save_ms;
static const char z7_clr_path[]="A:\\Z7CLR.DAT";
/* Where worker B's hook continues: the stock worker, or its relocated copy. */
__attribute__((used)) volatile uint32_t z7_clr_target_b=CLR_NATIVE_B;

static uint32_t clr_ram(uint32_t p,uint32_t bytes)
{
    return !(p&3u) && p>=0xa0000000u && p<0xb0000000u && bytes<=0xb0000000u-p;
}
static void clr_copy(uint8_t *to,uint32_t from,uint32_t bytes)
{
    for (uint32_t i=0;i<bytes;i+=4u) {
        uint32_t w=CLR_W(from+i);
        to[i]=(uint8_t)w;to[i+1]=(uint8_t)(w>>8);to[i+2]=(uint8_t)(w>>16);to[i+3]=(uint8_t)(w>>24);
    }
}
__attribute__((noinline)) static void clr_capture(struct clr_entry *e,uint32_t seq,uint32_t code,uint32_t msg,uint32_t root)
{
    e->seq=seq;e->ms=z7_pn_now();e->code=code;e->msg=msg;e->root=root;e->flags=0;
    for (uint32_t i=0;i<CLR_ROOT;++i) e->words[i]=CLR_W(root+4u*i);
    uint32_t m=e->words[21],r=e->words[25],c=e->words[26];
    if (clr_ram(m,CLR_MATRIX)) { clr_copy(e->matrix,m,CLR_MATRIX);e->flags|=1u; }
    for (uint32_t i=0;i<CLR_RGB;++i) {
        uint32_t p=clr_ram(r,4u*CLR_RGB) ? CLR_W(r+4u*i) : 0;
        e->rgb_ptr[i]=p;
        if (clr_ram(p,CLR_RGB_BYTES)) { clr_copy(e->rgb[i],p,CLR_RGB_BYTES);e->flags|=1u<<(8u+i); }
    }
    for (uint32_t i=0;i<CLR_CPXS;++i) {
        uint32_t p=clr_ram(c,4u*CLR_CPXS) ? CLR_W(c+4u*i) : 0;
        e->cpxs_ptr[i]=p;
        if (clr_ram(p,CLR_CPXS_BYTES)) { clr_copy(e->cpxs[i],p,CLR_CPXS_BYTES);e->flags|=1u<<(16u+i); }
    }
}
/* Runs on an upload task for every message. Read-only. Worker 0 = A, 1 = B. */
__attribute__((used,noinline)) void z7_clr_record(uint32_t msg,uint32_t worker)
{
    if (worker>1u || !clr_ram(msg,4u*CLR_OTHER_WORDS)) return;
    uint32_t code=CLR_W(msg+0x10u)-CLR_CODE,root=CLR_W(msg+0x14u);
    z7_clr_log.h.by_code[worker][code<2u ? code : 2u]++;
    if (code<2u && clr_ram(root,4u*CLR_ROOT)) {
        uint32_t seq=z7_clr_events[worker]++;
        clr_capture(&z7_clr_log.entry[worker][seq<CLR_FIRST ? seq : CLR_FIRST+(seq-CLR_FIRST)%CLR_RING],seq,code,msg,root);
    } else {
        uint32_t n=z7_clr_others++;
        struct clr_other *o=&z7_clr_log.h.other[n%CLR_OTHER];
        o->worker_seq=(worker<<31)|(n&0x7fffffffu);o->ms=z7_pn_now();o->msg=msg;
        for (uint32_t i=0;i<CLR_OTHER_WORDS;++i) o->words[i]=CLR_W(msg+4u*i);
    }
    z7_clr_last_ms=z7_pn_now();
}
/* Entries installed in the task slots. Each records, restores every argument
 * register and jumps to its stock worker, so the stock code runs with the same
 * registers and no extra stack (the upload tasks' stack sizes are unknown). */
__attribute__((naked,used)) void z7_clr_hook_a(void)
{
    __asm__ volatile(
        "push {r0, r1, r2, r3, r12, lr}\n"
        "movs r1, #0\n"
        "bl z7_clr_record\n"
        "pop {r0, r1, r2, r3, r12, lr}\n"
        "ldr r12, =0x100d6131\n"
        "bx r12\n"
        ".ltorg\n");
}
__attribute__((naked,used)) void z7_clr_hook_b(void)
{
    __asm__ volatile(
        "push {r0, r1, r2, r3, r12, lr}\n"
        "movs r1, #1\n"
        "bl z7_clr_record\n"
        "pop {r0, r1, r2, r3, r12, lr}\n"
        "ldr r12, =z7_clr_target_b\n"
        "ldr r12, [r12]\n"
        "bx r12\n"
        ".ltorg\n");
}
#ifdef Z7_COLOR_TINT
#include "color_tint.h"
#endif
static uint32_t clr_total(void) { return z7_clr_events[0]+z7_clr_events[1]+z7_clr_others; }
__attribute__((noinline)) static void z7_clr_save(void)
{
    struct clr_log *l=&z7_clr_log;
    uint32_t total=clr_total();
    l->h.magic=0x4c43375au;l->h.version=2;l->h.entry_bytes=sizeof(struct clr_entry);l->h.other_bytes=sizeof(struct clr_other);
    for (uint32_t w=0;w<2u;++w) {
        uint32_t n=z7_clr_events[w];
        l->h.events[w]=n;l->h.entries[w]=n<CLR_ENTRIES ? n : CLR_ENTRIES;
    }
    l->h.installed=z7_clr_installed;l->h.others=z7_clr_others;l->h.saves=z7_clr_saves;
#ifdef Z7_COLOR_TINT
    l->h.pad=z7_tint_applied;      /* tint builds: photo uploads that were tinted */
#endif
    uint32_t bytes=(uint32_t)sizeof(*l);
    VM_F(0x101e9f39u,void,const void *,uint32_t)(l,bytes);
    uint32_t fd=VM_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_clr_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=VM_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,l,bytes,&actual);
        uint32_t closed=VM_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_clr_save_errors; else { ++z7_clr_saves;z7_clr_written=total; }
}
/* Module worker task: install each hook once, only over its stock entry,
 * then save after uploads have been quiet for three seconds. */
__attribute__((noinline)) static void z7_clr_worker(void)
{
    if (!(z7_clr_installed&1u) && CLR_W(CLR_SLOT_A)==CLR_NATIVE_A) {
        z7_clr_installed|=1u;
        __asm__ volatile("dmb sy" ::: "memory");
        CLR_W(CLR_SLOT_A)=(uint32_t)(uintptr_t)z7_clr_hook_a|1u;
    }
    if (!(z7_clr_installed&2u) && CLR_W(CLR_SLOT_B)==CLR_NATIVE_B) {
#ifdef Z7_COLOR_TINT
        if (!z7_tint_prepared) z7_clr_target_b=z7_tint_prepare();
#endif
        z7_clr_installed|=2u;
        __asm__ volatile("dmb sy" ::: "memory");
        CLR_W(CLR_SLOT_B)=(uint32_t)(uintptr_t)z7_clr_hook_b|1u;
    }
    uint32_t n=clr_total(),now=z7_pn_now();
    if (n==z7_clr_written || z7_clr_saves+z7_clr_save_errors>=CLR_MAX_SAVES) return;
    if (now-z7_clr_last_ms>=CLR_QUIET_MS || now-z7_clr_save_ms>=CLR_BUSY_MS) { z7_clr_save_ms=now;z7_clr_save(); }
}
#endif
