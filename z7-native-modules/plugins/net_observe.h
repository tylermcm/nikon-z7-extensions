/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * Worker-only extension of net_log.h. No Nikon callbacks or network calls.
 * First-change plus recent-tail design follows this lab's lv_boost.h.
 */
#ifndef Z7_NET_OBSERVE_H
#define Z7_NET_OBSERVE_H
#ifndef Z7_NET_OBSERVE
#error This logger requires its isolated build macro
#endif
#include "module.h"
#define N2_W(a) (*(volatile const uint32_t *)(uintptr_t)(a))
#define N2_B(a) (*(volatile const uint8_t *)(uintptr_t)(a))
#define N2_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
enum { N2_FIELDS=12, N2_FIRST=32, N2_TAIL=224, N2_TAG=0x4e4f0001,
       N2_LAYOUT=1, N2_FILE=2, N2_HEADER=4, N2_FULL=8,
       N2_INITIAL=1, N2_CHANGE=2, N2_HEARTBEAT=4, N2_GAP=8 };
static const uint32_t n2_addresses[N2_FIELDS]={
    0xa18e20dd,0xa18e20de,0xa18e2f0b,0xa18e2e0c,0xa18e2e70,0xa286ef49,
    0xa18e1f59,0xa18e1f58,0xa18e1dc8,0xa18e1de8,0xa18e1de9,0xa1808bb4};
static const uint32_t n2_widths[N2_FIELDS]={1,1,1,1,1,4,1,1,1,1,1,4};
struct n2_record { uint32_t seq,session,begin_ms,end_ms,gap_ms,flags,valid_mask,value[N2_FIELDS]; };
struct n2_header {
    uint32_t magic,version,header_bytes,record_bytes,fields,first_capacity,tail_capacity,session,
        events,changes,polls,first_stored,tail_stored,first_ms,last_change_ms,last_begin_ms,
        last_end_ms,max_gap_ms,saves,errors,reason,candidate_tag,records_crc,header_crc;
    uint32_t address[N2_FIELDS],width[N2_FIELDS];
};
struct n2_log { struct n2_header h;struct n2_record first[N2_FIRST],tail[N2_TAIL]; };
_Static_assert(sizeof(struct n2_record)==76,"network observation record");
_Static_assert(sizeof(struct n2_header)==192,"network observation header");
_Static_assert(sizeof(struct n2_log)==19648,"network observation file");
static struct n2_log z7_n2_log;
static uint32_t z7_n2_ready,z7_n2_previous[N2_FIELDS],z7_n2_heartbeat,
    z7_n2_save_ms,z7_n2_written=0xffffffffu,z7_n2_owned,z7_n2_io_stopped;
static char z7_n2_path[16]="A:\\Z7N2001.DAT";
static uint32_t n2_now(void) { uint32_t t[2]={0,0};N2_F(0x101f50cdu,void,uint32_t *)(t);return t[1]; }
static uint32_t n2_crc(const void *data,uint32_t bytes)
{
    static const uint32_t table[16]={0,0x1db71064,0x3b6e20c8,0x26d930ac,
        0x76dc4190,0x6b6b51f4,0x4db26158,0x5005713c,0xedb88320,0xf00f9344,
        0xd6d6a3e8,0xcb61b38c,0x9b64c2b0,0x86d3d2d4,0xa00ae278,0xbdbdf21c};
    const uint8_t *p=data;uint32_t crc=0xffffffffu;
    for (uint32_t i=0;i<bytes;++i) {
        crc^=p[i];crc=(crc>>4)^table[crc&15];crc=(crc>>4)^table[crc&15];
    }
    return ~crc;
}
static void n2_init(uint32_t now)
{
    struct n2_header *h=&z7_n2_log.h;
    h->magic=0x544e375a;h->version=2;h->header_bytes=sizeof(*h);h->record_bytes=sizeof(struct n2_record);
    h->fields=N2_FIELDS;h->first_capacity=N2_FIRST;h->tail_capacity=N2_TAIL;
    h->first_ms=h->last_change_ms=now;h->candidate_tag=N2_TAG;
    for (uint32_t i=0;i<N2_FIELDS;++i) { h->address[i]=n2_addresses[i];h->width[i]=n2_widths[i]; }
    if (N2_W(0x102b2674)!=0xa18e2038 || N2_W(0x102b42a0)!=0xa18e2f30 ||
        N2_W(0x102cd680)!=0xa18e2dbc || N2_W(0x102ce2cc)!=0xa286eedc ||
        N2_W(0x1029db80)!=0xa18e1dfd || N2_W(0x102e92b4)!=0xa1808bb0) h->reason=N2_LAYOUT;
    z7_n2_save_ms=now;z7_n2_heartbeat=now;z7_n2_ready=1;
}
static uint32_t n2_header_valid(struct n2_header *h,uint32_t slot)
{
    uint32_t crc=h->header_crc;h->header_crc=0;
    if (crc!=n2_crc(h,sizeof(*h)) || h->magic!=0x544e375a || h->version!=2 ||
        h->header_bytes!=sizeof(*h) || h->record_bytes!=sizeof(struct n2_record) ||
        h->fields!=N2_FIELDS || h->first_capacity!=N2_FIRST || h->tail_capacity!=N2_TAIL ||
        h->session!=slot || h->candidate_tag!=N2_TAG) return 0;
    for (uint32_t i=0;i<N2_FIELDS;++i)
        if (h->address[i]!=n2_addresses[i] || h->width[i]!=n2_widths[i]) return 0;
    return 1;
}
/* Four fixed names, at most four read opens/headers per module lifetime.
 * Only the native not-found result admits creation; every other error refuses.
 * The native file-service existence caller at 0x1027BD4C distinguishes this
 * result from other read-open errors. No callback/directory scan is installed.
 */
static uint32_t n2_claim(void)
{
    struct n2_header old;
    for (uint32_t slot=1;slot<=4;++slot) {
        z7_n2_path[9]=(char)('0'+slot);
        uint32_t fd=N2_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_n2_path,0,0);
        if (fd==0x80000010u) {
            z7_n2_log.h.session=slot;
            for (uint32_t i=0;i<N2_FIRST;++i) z7_n2_log.first[i].session=slot;
            for (uint32_t i=0;i<N2_TAIL;++i) z7_n2_log.tail[i].session=slot;
            return 1;
        }
        if ((int32_t)fd<0) { z7_n2_log.h.reason|=N2_FILE;return 0; }
        uint32_t actual=0,r=N2_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,&old,sizeof(old),&actual);
        uint32_t close=N2_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (r || close || actual!=sizeof(old)) { z7_n2_log.h.reason|=N2_FILE;return 0; }
        if (!n2_header_valid(&old,slot)) { z7_n2_log.h.reason|=N2_HEADER;return 0; }
    }
    z7_n2_log.h.reason|=N2_FULL;return 0;
}
static void n2_save(uint32_t now)
{
    struct n2_header *h=&z7_n2_log.h;
    if (z7_n2_io_stopped || h->saves+h->errors>=40 ||
        (h->saves+h->errors && now-z7_n2_save_ms<10000) ||
        (h->changes==z7_n2_written) ||
        (now-h->last_change_ms<3000 && now-z7_n2_save_ms<10000)) return;
    z7_n2_save_ms=now;
    if (!h->session && !n2_claim()) { ++h->errors;z7_n2_io_stopped=1;return; }
    /* Subsequent creates rewrite only the slot acquired by this same worker.
     * No other firmware service owns these reserved logger names. */
    uint32_t fd=N2_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_n2_path,0);
    if ((int32_t)fd<0) { ++h->errors;h->reason|=N2_FILE;z7_n2_io_stopped=1;return; }
    z7_n2_owned=1;
    h->records_crc=n2_crc(z7_n2_log.first,sizeof(z7_n2_log.first)+sizeof(z7_n2_log.tail));
    h->header_crc=0;h->header_crc=n2_crc(h,sizeof(*h));
    uint32_t actual=0,r=N2_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_n2_log,sizeof(z7_n2_log),&actual);
    uint32_t close=N2_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
    if (r || close || actual!=sizeof(z7_n2_log)) ++h->errors;
    else { ++h->saves;z7_n2_written=h->changes; }
    if (close) { h->reason|=N2_FILE;z7_n2_io_stopped=1; }
}
/* Sole entry from the existing resident worker. No lifecycle hook or final save. */
__attribute__((noinline,used)) static void z7_net_observe_worker(void)
{
    uint32_t begin=n2_now();struct n2_header *h=&z7_n2_log.h;
    if (!z7_n2_ready) n2_init(begin);
    uint32_t gap=h->polls ? begin-h->last_begin_ms : 0;
    if (!h->polls || gap>=100) {
        uint32_t first=!h->polls,changed=first,values[N2_FIELDS];
        ++h->polls;h->last_begin_ms=begin;
        if (gap>h->max_gap_ms) h->max_gap_ms=gap;
        if (!(h->reason&N2_LAYOUT)) {
            for (uint32_t i=0;i<N2_FIELDS;++i) {
                uint32_t v=0;for (uint32_t j=0;j<n2_widths[i];++j) v|=(uint32_t)N2_B(n2_addresses[i]+j)<<(8*j);
                values[i]=v;if (v!=z7_n2_previous[i]) changed=1;
            }
        }
        uint32_t end=n2_now();h->last_end_ms=end;
        if (!(h->reason&N2_LAYOUT) && (changed || begin-z7_n2_heartbeat>=1000 || gap>250)) {
            struct n2_record *e=&z7_n2_log.tail[h->events%N2_TAIL];
            e->seq=h->events++;e->session=h->session;e->begin_ms=begin;e->end_ms=end;e->gap_ms=gap;
            e->flags=(first ? N2_INITIAL : 0)|(changed ? N2_CHANGE : 0)|
                (!changed && begin-z7_n2_heartbeat>=1000 ? N2_HEARTBEAT : 0)|(gap>250 ? N2_GAP : 0);
            e->valid_mask=0xfff;
            for (uint32_t i=0;i<N2_FIELDS;++i) e->value[i]=z7_n2_previous[i]=values[i];
            if (changed) {
                if (h->changes<N2_FIRST) {
                    volatile uint32_t *dst=(volatile uint32_t *)&z7_n2_log.first[h->changes];
                    const uint32_t *src=(const uint32_t *)e;
                    for (uint32_t j=0;j<sizeof(*e)/4;++j) dst[j]=src[j];
                    ++h->first_stored;
                }
                ++h->changes;h->last_change_ms=begin;
            }
            if (h->tail_stored<N2_TAIL) ++h->tail_stored;
            z7_n2_heartbeat=begin;
        }
    }
    n2_save(begin);
}
#endif
