/* SPDX-License-Identifier: MIT. Read-only colour-table logger, original Z7 C 3.80.
 * Concept (ISP root / RGB / CPXS tables at the upload worker) follows JKWTCN's
 * MIT z7ii-extensions; every Z7 address here was derived from the Z7 firmware:
 * the stock upload worker 0x100D6130 is the message entry of the task object
 * 0xA1D87FD0 (installer 0x100D6234), whose entry slot is object+0x2C
 * (0x101F242A). Messages 0x42170801/02 carry an ISP root at +0x14, which the
 * worker hands unchanged to the uploader 0x100D59C6.
 *
 * The hook only reads: it copies the root and the tables it points at, then
 * calls the stock worker with the same arguments. Files are written from the
 * module's own worker task, never from the upload task: after three quiet
 * seconds, at most every ten seconds, and at most forty times per power-on.
 */
#ifndef Z7_COLOR_TABLE_LOG_H
#define Z7_COLOR_TABLE_LOG_H
#define CLR_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define CLR_SLOT 0xa1d87ffcu
#define CLR_NATIVE 0x100d6131u
#define CLR_CODE 0x42170801u
enum { CLR_FIRST=4u, CLR_RING=12u, CLR_ENTRIES=CLR_FIRST+CLR_RING, CLR_ROOT=53u, CLR_MATRIX=176u,
       CLR_RGB=6u, CLR_RGB_BYTES=132u, CLR_CPXS=12u, CLR_CPXS_BYTES=64u, CLR_QUIET_MS=3000u, CLR_BUSY_MS=10000u, CLR_MAX_SAVES=40u };
struct clr_entry {
    uint32_t seq,ms,code,msg,root,flags;      /* flags: bit0 matrix, bits 8-13 RGB, bits 16-27 CPXS copied */
    uint32_t words[CLR_ROOT];
    uint32_t rgb_ptr[CLR_RGB],cpxs_ptr[CLR_CPXS];
    uint8_t matrix[CLR_MATRIX];
    uint8_t rgb[CLR_RGB][CLR_RGB_BYTES];
    uint8_t cpxs[CLR_CPXS][CLR_CPXS_BYTES];
};
struct clr_log {
    uint32_t magic,version,entry_bytes,entries,events,by_code[3],installed,last_seq;
    struct clr_entry entry[CLR_ENTRIES];
};
static _Alignas(64) struct clr_log z7_clr_log;
volatile uint32_t z7_clr_events,z7_clr_installed,z7_clr_last_ms,z7_clr_written,z7_clr_saves,z7_clr_save_errors,z7_clr_save_ms;
static const char z7_clr_path[]="A:\\Z7CLR.BIN";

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
/* Runs on the upload task for every message. Read-only: it copies what the
 * root points at. Kept out of the hand-over path below. */
__attribute__((used,noinline)) void z7_clr_record(uint32_t msg)
{
    if (!clr_ram(msg,0x18u)) return;
    uint32_t code=CLR_W(msg+0x10u)-CLR_CODE;
    z7_clr_log.by_code[code<2u ? code : 2u]++;
    uint32_t root=CLR_W(msg+0x14u);
    if (code<2u && clr_ram(root,4u*CLR_ROOT)) {
        uint32_t seq=z7_clr_events++;
        clr_capture(&z7_clr_log.entry[seq<CLR_FIRST ? seq : CLR_FIRST+(seq-CLR_FIRST)%CLR_RING],seq,code,msg,root);
        z7_clr_last_ms=z7_pn_now();
    }
}
/* Entry installed in the task slot. It records, restores every argument
 * register and jumps to the stock worker, so the stock code runs with the
 * same registers and no extra stack (the upload task's stack size is unknown). */
__attribute__((naked,used)) void z7_clr_hook(void)
{
    __asm__ volatile(
        "push {r0, r1, r2, r3, r12, lr}\n"
        "bl z7_clr_record\n"
        "pop {r0, r1, r2, r3, r12, lr}\n"
        "ldr r12, =0x100d6131\n"
        "bx r12\n"
        ".ltorg\n");
}
__attribute__((noinline)) static void z7_clr_save(void)
{
    uint32_t n=z7_clr_events;
    struct clr_log *l=&z7_clr_log;
    l->magic=0x4c43375au;l->version=1;l->entry_bytes=sizeof(struct clr_entry);
    l->entries=n<CLR_ENTRIES ? n : CLR_ENTRIES;l->events=n;l->installed=z7_clr_installed;l->last_seq=n ? n-1u : 0;
    uint32_t bytes=(uint32_t)(sizeof(*l)-sizeof(l->entry)+l->entries*sizeof(struct clr_entry));
    VM_F(0x101e9f39u,void,const void *,uint32_t)(l,bytes);
    uint32_t fd=VM_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_clr_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=VM_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,l,bytes,&actual);
        uint32_t closed=VM_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_clr_save_errors; else { ++z7_clr_saves;z7_clr_written=n; }
}
/* Module worker task: install once (only over the stock entry), then save the
 * log after uploads have been quiet for three seconds. */
__attribute__((noinline)) static void z7_clr_worker(void)
{
    if (!z7_clr_installed) {
        if (CLR_W(CLR_SLOT)!=CLR_NATIVE) return;
        z7_clr_installed=1;
        __asm__ volatile("dmb sy" ::: "memory");
        CLR_W(CLR_SLOT)=(uint32_t)(uintptr_t)z7_clr_hook|1u;
        return;
    }
    /* At most one save per ten seconds while uploads keep coming, and at most
     * CLR_MAX_SAVES in all, so a busy pipeline cannot keep the card writing. */
    uint32_t n=z7_clr_events,now=z7_pn_now();
    if (n==z7_clr_written || z7_clr_saves+z7_clr_save_errors>=CLR_MAX_SAVES) return;
    if (now-z7_clr_last_ms>=CLR_QUIET_MS || now-z7_clr_save_ms>=CLR_BUSY_MS) { z7_clr_save_ms=now;z7_clr_save(); }
}
#endif
