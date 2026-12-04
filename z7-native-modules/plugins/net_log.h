/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 network logger.
 * Worker-only reads of proved main-CPU fields. No hooks or network API calls.
 * Bounded file pattern follows this lab; first records plus recent tail follow
 * lv_boost.h. No upstream addresses, auxiliary reads or cache operations.
 */
#ifndef Z7_NET_LOG_H
#define Z7_NET_LOG_H
#include "module.h"
#define NET_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define NET_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define NET_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
enum { NET_FIELDS=6u,NET_RECORDS=256u,NET_FIRST=32u,NET_TAIL=224u };
static const uint32_t net_addresses[NET_FIELDS]={0xa18e20ddu,0xa18e20deu,0xa18e2f0bu,0xa18e2e0cu,0xa18e2e70u,0xa286ef49u};
static const uint32_t net_widths[NET_FIELDS]={1,1,1,1,1,4};
struct net_record { uint32_t seq,ms,value[NET_FIELDS]; };
struct net_header {
    uint32_t magic,version,record_bytes,capacity,first_capacity,events,stored,polls,
        first_ms,last_change_ms,last_poll_ms,saves,errors,reason,fields,reserved;
    uint32_t address[NET_FIELDS],width[NET_FIELDS];
};
struct net_log { struct net_header h;struct net_record record[NET_RECORDS]; };
static struct net_log z7_net_log;
static uint32_t z7_net_ready,z7_net_events,z7_net_previous[NET_FIELDS],z7_net_last_poll,
    z7_net_last_change,z7_net_save_ms,z7_net_written=0xffffffffu,z7_net_saves,z7_net_errors;
static uint32_t net_now(void) { uint32_t t[2]={0,0};NET_F(0x101f50cdu,void,uint32_t *)(t);return t[1]; }
static void net_init(uint32_t now)
{
    struct net_header *h=&z7_net_log.h;
    h->magic=0x544e375au;h->version=1;h->record_bytes=sizeof(struct net_record);
    h->capacity=NET_RECORDS;h->first_capacity=NET_FIRST;h->fields=NET_FIELDS;
    h->first_ms=now;z7_net_last_change=now;
    for (uint32_t i=0;i<NET_FIELDS;++i) { h->address[i]=net_addresses[i];h->width[i]=net_widths[i]; }
    if (NET_W(0x102b2674u)!=0xa18e2038u || NET_W(0x102b42a0u)!=0xa18e2f30u ||
        NET_W(0x102cd680u)!=0xa18e2dbcu || NET_W(0x102ce2ccu)!=0xa286eedcu) h->reason=1;
    z7_net_ready=1;
}
/* Called only by the existing resident module worker. Unsigned elapsed time
 * handles clock wrap. Field reads are separate observations, not an atomic
 * Nikon status transaction. First 32 changes survive tail-ring overflow.
 */
__attribute__((noinline,used)) static void z7_net_worker(void)
{
    uint32_t now=net_now();struct net_header *h=&z7_net_log.h;
    if (!z7_net_ready) net_init(now);
    if (!h->polls || now-z7_net_last_poll>=100u) {
        z7_net_last_poll=now;h->last_poll_ms=now;++h->polls;
        if (!h->reason) {
            uint32_t values[NET_FIELDS],changed=!z7_net_events;
            for (uint32_t i=0;i<NET_FIELDS;++i) {
                uint32_t v=0;
                for (uint32_t j=0;j<net_widths[i];++j) v|=(uint32_t)NET_B(net_addresses[i]+j)<<(8u*j);
                values[i]=v;if (v!=z7_net_previous[i]) changed=1;
            }
            if (changed) {
                uint32_t n=z7_net_events,index=n<NET_FIRST ? n : NET_FIRST+(n-NET_FIRST)%NET_TAIL;
                struct net_record *e=&z7_net_log.record[index];e->seq=n;e->ms=now;
                for (uint32_t i=0;i<NET_FIELDS;++i) e->value[i]=z7_net_previous[i]=values[i];
                ++z7_net_events;z7_net_last_change=now;
            }
        }
    }
    if (z7_net_events==z7_net_written || z7_net_saves+z7_net_errors>=40u ||
        (z7_net_saves+z7_net_errors && now-z7_net_save_ms<10000u) ||
        (now-z7_net_last_change<3000u && now-z7_net_save_ms<10000u)) return;
    h->events=z7_net_events;h->stored=z7_net_events<NET_RECORDS ? z7_net_events : NET_RECORDS;
    h->last_change_ms=z7_net_last_change;h->saves=z7_net_saves;h->errors=z7_net_errors;
    uint32_t bytes=sizeof(z7_net_log),actual=0;z7_net_save_ms=now;
    uint32_t fd=NET_F(0x1027c0dbu,uint32_t,const char *,uint32_t)("A:\\Z7NET.DAT",0),r=fd;
    if ((int32_t)fd>=0) {
        r=NET_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_net_log,bytes,&actual);
        uint32_t closed=NET_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_net_errors;else { ++z7_net_saves;z7_net_written=z7_net_events; }
}
#endif
