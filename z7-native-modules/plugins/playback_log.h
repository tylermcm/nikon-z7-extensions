/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 playback probe.
 * Read-only RAM observation, not a playback shadow or filter installation.
 * Bounded worker file logging follows this lab's trap_log.h. Shadow research
 * credits JKWTCN's MIT z7ii-extensions. No Z7 II addresses are used here.
 */
#ifndef Z7_PLAYBACK_LOG_H
#define Z7_PLAYBACK_LOG_H
#include "module.h"
#define PBK_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define PBK_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
enum { PBK_SLOT=0xa288f2f0u,PBK_NATIVE=0x102b5461u,PBK_WORDS=135u,PBK_RECORDS=64u };
/* Includes the two null B function words: 135 slots, 133 non-null handlers. */
struct pbk_record { uint32_t seq,ms,slot,mode[5],handlers[PBK_WORDS],bad[5]; };
struct pbk_header {
    uint32_t magic,version,record_bytes,events,stored,saves,errors,polls,handler_slots,code_handlers,bad_ever[5];
    uint32_t address[PBK_WORDS],expected[PBK_WORDS];
};
struct pbk_log { struct pbk_header h;struct pbk_record record[PBK_RECORDS]; };
static struct pbk_log z7_pb_log;
static struct pbk_record z7_pb_sample,z7_pb_previous;
static uint32_t z7_pb_ready,z7_pb_events,z7_pb_last_ms,z7_pb_written,z7_pb_saves,z7_pb_errors,z7_pb_save_ms;
static uint32_t z7_pb_now(void)
{
    uint32_t time[2]={0,0};PBK_F(0x101f50cdu,void,uint32_t *)(time);return time[1];
}
static void z7_pb_init(void)
{
    struct pbk_header *h=&z7_pb_log.h;
    h->magic=0x4250375au;h->version=1;h->record_bytes=sizeof(struct pbk_record);h->handler_slots=PBK_WORDS;
    for (uint32_t i=0;i<PBK_WORDS;++i) {
        uint32_t offset=i<83u ? 12u*i+4u : 16u*((i-83u)/2u)+4u*((i-83u)%2u);
        h->address[i]=(i<83u ? 0xa18e4224u : 0xa18e4680u)+offset;
        h->expected[i]=PBK_W((i<83u ? 0x11f80438u : 0x11f80894u)+offset);
        if (h->expected[i]) ++h->code_handlers;
    }
    z7_pb_ready=1;
}
/* Resident module worker only. No playback entry is invoked or overwritten. */
__attribute__((noinline,used)) static void z7_pb_worker(void)
{
    if (!z7_pb_ready) z7_pb_init();
    struct pbk_header *h=&z7_pb_log.h;struct pbk_record *e=&z7_pb_sample;
    uint32_t now=z7_pb_now(),changed=!z7_pb_events;
    ++h->polls;e->slot=PBK_W(PBK_SLOT);
    for (uint32_t i=0;i<5u;++i) { e->mode[i]=PBK_W(0xa18e4c18u+4u*i);e->bad[i]=0; }
    if (e->slot!=PBK_NATIVE) e->bad[0]|=1u;
    if (e->slot!=z7_pb_previous.slot) changed=1;
    for (uint32_t i=0;i<PBK_WORDS;++i) {
        e->handlers[i]=PBK_W(h->address[i]);
        if (e->handlers[i]!=h->expected[i]) e->bad[(i+1u)/32u]|=1u<<((i+1u)%32u);
        if (e->handlers[i]!=z7_pb_previous.handlers[i]) changed=1;
    }
    for (uint32_t i=0;i<5u;++i) {
        if (e->mode[i]!=z7_pb_previous.mode[i]) changed=1;
        h->bad_ever[i]|=e->bad[i];
    }
    if (changed) {
        e->seq=z7_pb_events;e->ms=now;
        volatile const uint32_t *src=(volatile const uint32_t *)e;
        uint32_t *dst=(uint32_t *)&z7_pb_log.record[z7_pb_events%PBK_RECORDS],*previous=(uint32_t *)&z7_pb_previous;
        for (uint32_t i=0;i<sizeof(*e)/4u;++i) { uint32_t value=src[i];dst[i]=value;previous[i]=value; }
        ++z7_pb_events;z7_pb_last_ms=now;
    }
    if (z7_pb_events==z7_pb_written || now-z7_pb_last_ms<3000u || z7_pb_saves+z7_pb_errors>=40u ||
        (z7_pb_saves+z7_pb_errors && now-z7_pb_save_ms<10000u)) return;
    h->events=z7_pb_events;h->stored=z7_pb_events<PBK_RECORDS ? z7_pb_events : PBK_RECORDS;
    h->saves=z7_pb_saves;h->errors=z7_pb_errors;
    uint32_t bytes=sizeof(z7_pb_log),actual=0;z7_pb_save_ms=now;
    PBK_F(0x101e9f39u,void,const void *,uint32_t)(&z7_pb_log,bytes);
    uint32_t fd=PBK_F(0x1027c0dbu,uint32_t,const char *,uint32_t)("A:\\Z7PBK.DAT",0),r=fd;
    if ((int32_t)fd>=0) {
        r=PBK_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_pb_log,bytes,&actual);
        uint32_t closed=PBK_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_pb_errors;else { ++z7_pb_saves;z7_pb_written=z7_pb_events; }
}
#endif
