/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 AF logger.
 * AF slot chaining and first/latest RAM logs follow ideas from JKWTCN's MIT
 * z7ii-extensions trap_focus.h and this lab's precap_log.h. Z7 addresses only.
 * One producer per stream: AF service, input task, module worker. No locks,
 * posting, properties, waits or file calls in either callback. Nikon runs first.
 */
#ifndef Z7_TRAP_LOG_H
#define Z7_TRAP_LOG_H
#define TL_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define TL_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define TL_BARRIER() __asm__ volatile("dmb sy" ::: "memory")
enum { TL_SLOT=0xa1882a78u, TL_NATIVE=0x10061673u,
       TL_AF=288u, TL_INPUT=64u, TL_POLL=256u };
/* Little endian, 68 bytes. packed: report bytes 0,1,B8,B9. detail: +E halfword.
 * state: held half/full/AF-ON, SW0, AF mask, body, inhibit, focus mode, area,
 * packed input focus/last code/service phase/capture, packed cached/input/candidate.
 * Input event is slot 0..5; poll event is 0; absent report fields are zero.
 */
struct tl_event { uint32_t seq,ms,event,packed,unconfirmed,detail,state[11]; };
struct tl_stream { volatile uint32_t version,count,last_ms; };
struct tl_header {
    uint32_t magic,version,header_bytes,event_bytes,guard,slot_install,slot_write;
    uint32_t counts[3],stored[3],saves,errors,subscriber_count,subscribers[2];
    uint32_t guard_words[3],input_slot;
};
struct tl_file { struct tl_header h; struct tl_event af[TL_AF],input[TL_INPUT],poll[TL_POLL]; };
static struct tl_file z7_tl_log,z7_tl_snapshot;
static struct tl_stream z7_tl_stream[3];
static uint32_t z7_tl_attempted,z7_tl_guard,z7_tl_slot_install,z7_tl_saves,z7_tl_errors,
    z7_tl_save_ms,z7_tl_written[3],z7_tl_previous[11],z7_tl_polled;
static const char z7_tl_path[]="A:\\Z7TRAP.DAT";
static void z7_tl_state(uint32_t *s)
{
    s[0]=TL_W(0xa18b89e0u);s[1]=TL_W(0xa18b89e4u);s[2]=TL_W(0xa18b89e8u);
    s[3]=TL_W(0xa1f90aa4u);s[4]=TL_W(0xa238c284u);s[5]=TL_W(0xa238c22cu);
    s[6]=TL_W(0xa238c238u);s[7]=TL_W(0xa24e33f4u);s[8]=TL_W(0xa24e33f8u);
    s[9]=TL_B(0xa238c28bu)|(TL_B(0xa1882a62u)<<8)|(TL_B(0xa1882b94u)<<16)|(TL_B(0xa18b83c0u)<<24);
    s[10]=TL_B(0xa1882b96u)|(TL_B(0xa238c23fu)<<8)|(TL_B(0xa238c28au)<<16);
}
__attribute__((noinline,used)) static void z7_tl_record(uint32_t kind,uint32_t event,const uint8_t *report)
{
    struct tl_stream *s=&z7_tl_stream[kind];
    ++s->version;TL_BARRIER();
    uint32_t n=s->count,ms=z7_pn_now();
    struct tl_event *e=kind==0u ? &z7_tl_log.af[n<32u ? n : 32u+(n-32u)%256u] :
        kind==1u ? &z7_tl_log.input[n%TL_INPUT] : &z7_tl_log.poll[n%TL_POLL];
    e->seq=n;e->ms=ms;e->event=event;e->packed=0;e->unconfirmed=0;e->detail=0;
    /* Nikon's event owns a BC-byte RAM report. Other events/pointers stay opaque. */
    uint32_t p=(uint32_t)(uintptr_t)report;
    if (kind==0u && event==0x04260011u && p>=0xa0000000u && p<=0xafffff44u) {
        e->packed=report[0]|((uint32_t)report[1]<<8)|((uint32_t)report[0xb8]<<16)|((uint32_t)report[0xb9]<<24);
        e->unconfirmed=(uint32_t)report[0xb4]|((uint32_t)report[0xb5]<<8)|((uint32_t)report[0xb6]<<16)|((uint32_t)report[0xb7]<<24);
        e->detail=report[0xe]|((uint32_t)report[0xf]<<8);
    }
    z7_tl_state(e->state);s->last_ms=ms;s->count=n+1u;
    TL_BARRIER();++s->version;
}
/* Preserve Nikon's return as well as the original arguments. */
__attribute__((noinline,used)) static uint32_t z7_tl_af(uint32_t event,const uint8_t *report)
{
    uint32_t result=VM_F(TL_NATIVE,uint32_t,uint32_t,const uint8_t *)(event,report);
    z7_tl_record(0u,event,report);
#ifdef Z7_TRAP_FIRE
    z7_tf_af(event,report);
#endif
    return result;
}
__attribute__((noinline,used)) static void z7_tl_install(void)
{
    if (z7_tl_attempted) return;
    z7_tl_attempted=1;z7_tl_slot_install=TL_W(TL_SLOT);
    uint32_t *g=z7_tl_log.h.guard_words;
    g[0]=TL_W(0x10061672u);g[1]=TL_W(0x1006194cu);g[2]=TL_W(0x1006219cu);
    z7_tl_guard=(z7_tl_slot_install==TL_NATIVE && g[0]==0x4ab5b51cu &&
        g[1]==0xfbd9ffefu && g[2]==TL_NATIVE);
    if (!z7_tl_guard) return;
    TL_BARRIER();TL_W(TL_SLOT)=(uint32_t)(uintptr_t)z7_tl_af|1u;
}
__attribute__((noinline,used)) static void z7_tl_worker(void)
{
    z7_tl_install();
    uint32_t state[11],changed=!z7_tl_polled;z7_tl_state(state);
    for (uint32_t i=0;i<11u;++i) if (state[i]!=z7_tl_previous[i]) changed=1;
    if (changed) {
        for (uint32_t i=0;i<11u;++i) z7_tl_previous[i]=state[i];
        z7_tl_polled=1;z7_tl_record(2u,0u,0);
    }
#ifdef Z7_TRAP_DRY
    z7_td_worker();
#endif
    uint32_t now=z7_pn_now(),dirty=0,versions[3],counts[3];
    for (uint32_t i=0;i<3u;++i) {
        versions[i]=z7_tl_stream[i].version;TL_BARRIER();
        counts[i]=z7_tl_stream[i].count;
#ifdef Z7_TRAP_FIRE
        if (z7_tf_hold(now,i,versions[i]&1u,now-z7_tl_stream[i].last_ms<3000u)) return;
#else
        if ((versions[i]&1u) || now-z7_tl_stream[i].last_ms<3000u) return;
#endif
        if (counts[i]!=z7_tl_written[i]) dirty=1;
    }
#ifdef Z7_TRAP_FIRE
    if (z7_tf_dirty(now)) dirty=1;
#endif
    if (!dirty || (z7_tl_saves+z7_tl_errors && now-z7_tl_save_ms<10000u) || z7_tl_saves+z7_tl_errors>=40u) return;
    /* Copy to a worker-owned buffer; never hold a callback off during file I/O.
     * Discard a copy if either producer changed, including ring overwrite. */
    volatile const uint32_t *src=(volatile const uint32_t *)&z7_tl_log;
    uint32_t *dst=(uint32_t *)&z7_tl_snapshot;
    for (uint32_t i=0;i<sizeof(z7_tl_log)/4u;++i) dst[i]=src[i];
    TL_BARRIER();
    for (uint32_t i=0;i<3u;++i) if (versions[i]!=z7_tl_stream[i].version) return;
    struct tl_header *h=&z7_tl_snapshot.h;
    h->magic=0x4c54375au;h->version=1;h->header_bytes=sizeof(*h);h->event_bytes=sizeof(struct tl_event);
    h->guard=z7_tl_guard;h->slot_install=z7_tl_slot_install;h->slot_write=TL_W(TL_SLOT);
    for (uint32_t i=0;i<3u;++i) { h->counts[i]=counts[i];z7_tl_written[i]=counts[i]; }
    h->stored[0]=counts[0]<TL_AF ? counts[0] : TL_AF;
    h->stored[1]=counts[1]<TL_INPUT ? counts[1] : TL_INPUT;
    h->stored[2]=counts[2]<TL_POLL ? counts[2] : TL_POLL;
    h->saves=z7_tl_saves;h->errors=z7_tl_errors;h->subscriber_count=TL_B(0xa18b89ccu);
    h->subscribers[0]=TL_W(0xa18b89fcu);h->subscribers[1]=TL_W(0xa18b8a00u);h->input_slot=TL_W(0xa238c1b4u);
    z7_tl_save_ms=now;
    uint32_t bytes=sizeof(z7_tl_snapshot),actual=0;
#ifdef Z7_TRAP_DRY
    const void *data=z7_td_pack(&z7_tl_snapshot,&bytes);
#ifdef Z7_TRAP_FIRE
    if (!data) return;
#endif
    VM_F(0x101e9f39u,void,const void *,uint32_t)(data,bytes);
#else
    VM_F(0x101e9f39u,void,const void *,uint32_t)(&z7_tl_snapshot,bytes);
#endif
    uint32_t fd=VM_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_tl_path,0),r=fd;
    if ((int32_t)fd>=0) {
#ifdef Z7_TRAP_DRY
        r=VM_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,data,bytes,&actual);
#else
        r=VM_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_tl_snapshot,bytes,&actual);
#endif
        uint32_t closed=VM_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) { ++z7_tl_errors;for (uint32_t i=0;i<3u;++i) z7_tl_written[i]=0; }
    else ++z7_tl_saves;
#ifdef Z7_TRAP_FIRE
    z7_tf_saved(r);
#endif
}
#endif
