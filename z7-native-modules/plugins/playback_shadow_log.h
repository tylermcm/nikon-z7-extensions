/* SPDX-License-Identifier: MIT. Independent original-Z7 C3.80 log-only shadow.
 * Runtime native copies, branch stubs and per-site hooks follow JKWTCN's MIT
 * z7ii-extensions. Corrected Z7 spans/RAM tables: MAP-2 and this lab's generator.
 * No filter decision is changed. All table stores run on the playback task.
 */
#ifndef Z7_PLAYBACK_SHADOW_LOG_H
#define Z7_PLAYBACK_SHADOW_LOG_H
#include "module.h"
#include "playback_shadow_log_bindings.h"
#define PBS_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define PBS_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define PBS_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
#define PBS_N(a) (sizeof(a)/sizeof((a)[0]))
#define PBS_BARRIER() __asm__ volatile("dmb sy" ::: "memory")
enum { PBS_SLOT=0xa288f2f0u,PBS_NATIVE=0x102b5461u,PBS_RECORDS=256u,
       PBS_BAD_SLOT=1u,PBS_BAD_TABLE=2u,PBS_BAD_ROM=4u,PBS_NO_MEMORY=8u,PBS_BAD_COPY=16u };
struct pbs_event { uint32_t seq,ms,hook,phase,args[4],result[4],mode,active;uint8_t spec[44],descriptor[20];uint32_t filter; };
struct pbs_header { uint32_t magic,version,event_bytes,events,stored,attempted,published,reason,active,installs,restores,saves,errors,counts[28]; };
struct pbs_log { struct pbs_header h;struct pbs_event e[PBS_RECORDS]; };
struct pbs_frame { uint32_t args[4],spec,descriptor,filter; };
static struct pbs_log z7_pbs_log,z7_pbs_snapshot;
static struct pbs_frame z7_pbs_frames[16];
static uint32_t z7_pbs_depth,z7_pbs_attempted,z7_pbs_published,z7_pbs_reason,z7_pbs_active,
    z7_pbs_installs,z7_pbs_restores,z7_pbs_buffer,z7_pbs_allocation,z7_pbs_copy_hash,
    z7_pbs_saves,z7_pbs_errors,z7_pbs_save_ms,z7_pbs_written=0xffffffffu;
static volatile uint32_t z7_pbs_events,z7_pbs_version,z7_pbs_last_ms;
__attribute__((used)) uint32_t z7_pbs_targets[28];
static uint32_t z7_pbs_now(void) { uint32_t t[2]={0,0};PBS_F(0x101f50cdu,void,uint32_t *)(t);return t[1]; }
static uint32_t pbs_hash(uint32_t p,uint32_t n)
{
    uint32_t h=2166136261u;for (uint32_t i=0;i<n;++i) h=(h^PBS_B(p+i))*16777619u;return h;
}
static uint32_t pbs_translate(uint32_t p)
{
    for (uint32_t i=0;i<PBS_N(pbs_spans);++i) if ((p&~1u)>=pbs_spans[i].start && (p&~1u)<pbs_spans[i].start+pbs_spans[i].bytes)
        return z7_pbs_buffer+pbs_spans[i].offset+p-pbs_spans[i].start;
    if (p>=0x11545dc4u && p<0x11545e78u) return z7_pbs_buffer+PBS_TABLE+p-0x11545dc4u;
    return p;
}
static uint32_t pbs_readable(uint32_t p,uint32_t n) { return p>=0xa0000000u && p<=0xb0000000u-n; }
static void pbs_bytes(uint8_t *out,uint32_t p,uint32_t n)
{
    uint32_t ok=pbs_readable(p,n);for (uint32_t i=0;i<n;++i) out[i]=ok ? PBS_B(p+i) : 0;
}
static void pbs_record(uint32_t hook,uint32_t phase,const struct pbs_frame *f,const uint32_t *result)
{
    ++z7_pbs_version;PBS_BARRIER();uint32_t n=z7_pbs_events;
    struct pbs_event *e=&z7_pbs_log.e[n%PBS_RECORDS];
    e->seq=n;e->ms=z7_pbs_now();e->hook=hook;e->phase=phase;e->mode=PBS_B(0xa18e4c1du);e->active=z7_pbs_active;
    for (uint32_t i=0;i<4u;++i) { e->args[i]=f ? f->args[i] : 0;e->result[i]=result ? result[i] : 0; }
    pbs_bytes(e->spec,f ? f->spec : 0,44u);pbs_bytes(e->descriptor,f ? f->descriptor : 0,20u);
    uint32_t filter=f ? f->filter : 0;
    if (phase==1u && hook<28u && pbs_sites[hook].kind==4u && result) filter=result[0];
    e->filter=pbs_readable(filter,2u) ? PBS_B(filter)|((uint32_t)PBS_B(filter+1u)<<8) : 0xffffffffu;
    z7_pbs_last_ms=e->ms;z7_pbs_events=n+1u;PBS_BARRIER();++z7_pbs_version;
}
/* These helpers touch only module RAM. No post, wait, property or file call. */
__attribute__((used,noinline)) void z7_pbs_before(uint32_t hook,const uint32_t *args)
{
    if (hook>=28u) return;
    ++z7_pbs_log.h.counts[hook];uint32_t depth=z7_pbs_depth++;
    if (depth>=16u) { pbs_record(hook,0,0,0);return; }
    struct pbs_frame *f=&z7_pbs_frames[depth];for (uint32_t i=0;i<4u;++i) f->args[i]=args[i];
    f->spec=0;f->descriptor=0;f->filter=0;uint32_t kind=pbs_sites[hook].kind;
    if (kind==1u || kind==2u) { f->descriptor=args[0];f->filter=args[1]; }
    if (kind==3u || kind==4u) f->spec=args[0];
    if (kind==3u) f->descriptor=args[1];
    if (kind==8u) f->spec=args[1];
    if (pbs_sites[hook].site==0x102d1e5cu) f->spec=(uint32_t)(uintptr_t)args+32u;
    pbs_record(hook,0,f,0);
}
__attribute__((used,noinline)) void z7_pbs_after(uint32_t hook,const uint32_t *result)
{
    uint32_t depth=z7_pbs_depth ? --z7_pbs_depth : 16u;
    pbs_record(hook,1u,depth<16u ? &z7_pbs_frames[depth] : 0,result);
}
#define PBS_TEXT2(x) #x
#define PBS_TEXT(x) PBS_TEXT2(x)
/* All 28 native signatures use at most r0-r3. Preserve those, r12, callee
 * registers and return flags; an eight-byte frame retains caller LR across
 * the original call. No synthesized input or filter result is returned. */
#define PBS_HOOK(index) \
__attribute__((naked,used)) static void z7_pbs_hook_##index(void) { \
    __asm__ volatile( \
      "push {r0,r1,r2,r3,r4,r5,r12,lr}\n mrs r4,apsr\n" \
      "movs r0,#" PBS_TEXT(index) "\n mov r1,sp\n bl z7_pbs_before\n" \
      "msr APSR_nzcvq,r4\n pop {r0,r1,r2,r3,r4,r5,r12,lr}\n" \
      "push {r4,lr}\n ldr lr,=z7_pbs_targets\n ldr lr,[lr,#(" PBS_TEXT(index) "*4)]\n blx lr\n" \
      "push {r0,r1,r2,r3,r4,r5,r12,lr}\n mrs r4,apsr\n" \
      "movs r0,#" PBS_TEXT(index) "\n mov r1,sp\n bl z7_pbs_after\n" \
      "msr APSR_nzcvq,r4\n pop {r0,r1,r2,r3,r4,r5,r12,lr}\n pop {r4,pc}\n .ltorg\n"); }
PBS_HOOKS(PBS_HOOK)
#define PBS_ADDRESS(index) z7_pbs_hook_##index,
static void (*const pbs_hooks[28])(void)={PBS_HOOKS(PBS_ADDRESS)};
static void pbs_branch(uint32_t site,uint32_t target,uint32_t link)
{
    uint32_t d=target-site-4u,s=d>>24&1u,j1=1u^((d>>23&1u)^s),j2=1u^((d>>22&1u)^s);
    *(uint16_t *)(uintptr_t)site=(uint16_t)(0xf000u|(s<<10)|(d>>12&1023u));
    *(uint16_t *)(uintptr_t)(site+2u)=(uint16_t)((link ? 0xd000u : 0x9000u)|(j1<<13)|(j2<<11)|(d>>1&2047u));
}
static void pbs_stub(uint32_t at,uint32_t target) { PBS_W(at)=0xf000f8dfu;PBS_W(at+4u)=target; }
static uint32_t pbs_rom_ok(void)
{
    for (uint32_t i=0;i<PBS_N(pbs_spans);++i) if (pbs_hash(pbs_spans[i].start,pbs_spans[i].bytes)!=pbs_spans[i].hash) return 0;
    return pbs_hash(0x11545dc4u,0xb4u)==PBS_TABLE_HASH;
}
static uint32_t pbs_tables_ok(uint32_t active)
{
    for (uint32_t i=0;i<PBS_N(pbs_handlers);++i)
        if (PBS_W(pbs_handlers[i].address)!=(active ? pbs_translate(pbs_handlers[i].native) : pbs_handlers[i].native)) return 0;
    return 1;
}
/* Only the playback task calls this store loop. It owns the full set after
 * a successful activation. Initial foreign words are never overwritten. */
__attribute__((noinline,used)) static void z7_pbs_off(void)
{
    if (!z7_pbs_active) return;
    for (uint32_t i=0;i<PBS_N(pbs_handlers);++i) PBS_W(pbs_handlers[i].address)=pbs_handlers[i].native;
    PBS_BARRIER();z7_pbs_active=0;++z7_pbs_restores;pbs_record(0xffffffffu,3u,0,0);
}
static uint32_t pbs_activate(void)
{
    uint32_t reason=0;
    if (!pbs_tables_ok(0)) reason|=PBS_BAD_TABLE;
    if (!pbs_rom_ok()) reason|=PBS_BAD_ROM;
    if (pbs_hash(z7_pbs_buffer,PBS_BYTES)!=z7_pbs_copy_hash) reason|=PBS_BAD_COPY;
    if (reason) { z7_pbs_reason|=reason;return 0; }
    for (uint32_t i=0;i<PBS_N(pbs_handlers);++i) PBS_W(pbs_handlers[i].address)=pbs_translate(pbs_handlers[i].native);
    PBS_BARRIER();z7_pbs_active=1;++z7_pbs_installs;pbs_record(0xffffffffu,2u,0,0);return 1;
}
__attribute__((noinline,used)) static uint32_t z7_pbs_dispatch(uint32_t message)
{
    if (PBS_W(PBS_SLOT)!=((uint32_t)(uintptr_t)z7_pbs_dispatch|1u)) z7_pbs_reason|=PBS_BAD_SLOT;
    if (z7_pbs_active && !pbs_tables_ok(1)) z7_pbs_reason|=PBS_BAD_TABLE;
    if (z7_pbs_reason || !PBS_B(0xa18e4c1du)) z7_pbs_off();
    else if (!z7_pbs_active) (void)pbs_activate();
    uint32_t target=z7_pbs_active ? pbs_translate(PBS_NATIVE) : PBS_NATIVE;
    uint32_t result=PBS_F(target,uint32_t,uint32_t)(message);
    if (!PBS_B(0xa18e4c1du) || z7_pbs_reason) z7_pbs_off();
    /* An entry event may publish playback mode only after its native handler. */
    else if (!z7_pbs_active) (void)pbs_activate();
    return result;
}
__attribute__((noinline,used)) static void z7_pbs_prepare(void)
{
    if (z7_pbs_attempted) return;
    z7_pbs_attempted=1;z7_pbs_last_ms=z7_pbs_now();
    if (PBS_W(PBS_SLOT)!=PBS_NATIVE) z7_pbs_reason|=PBS_BAD_SLOT;
    if (!pbs_tables_ok(0)) z7_pbs_reason|=PBS_BAD_TABLE;
    if (!pbs_rom_ok()) z7_pbs_reason|=PBS_BAD_ROM;
    if (z7_pbs_reason) return;
    z7_pbs_allocation=PBS_F(0x1016fe39u,uint32_t,uint32_t)(PBS_BYTES+63u);
    if (!z7_pbs_allocation) { z7_pbs_reason|=PBS_NO_MEMORY;return; }
    z7_pbs_buffer=(z7_pbs_allocation+63u)&~63u;
    for (uint32_t i=0;i<PBS_BYTES;++i) *(uint8_t *)(uintptr_t)(z7_pbs_buffer+i)=0;
    for (uint32_t i=0;i<PBS_N(pbs_spans);++i)
        for (uint32_t j=0;j<pbs_spans[i].bytes;++j) *(uint8_t *)(uintptr_t)(z7_pbs_buffer+pbs_spans[i].offset+j)=PBS_B(pbs_spans[i].start+j);
    for (uint32_t i=0;i<0xb4u;++i) *(uint8_t *)(uintptr_t)(z7_pbs_buffer+PBS_TABLE+i)=PBS_B(0x11545dc4u+i);
    for (uint32_t i=0;i<PBS_N(pbs_native);++i) {
        uint32_t stub=z7_pbs_buffer+PBS_STUBS+8u*i;pbs_stub(stub,pbs_native[i].target);
        pbs_branch(pbs_translate(pbs_native[i].site),stub,pbs_native[i].link);
    }
    for (uint32_t i=0;i<PBS_N(pbs_cross);++i) pbs_branch(pbs_translate(pbs_cross[i].site),pbs_translate(pbs_cross[i].target)&~1u,pbs_cross[i].link);
    for (uint32_t i=0;i<PBS_N(pbs_pools);++i) PBS_W(pbs_translate(pbs_pools[i]))=pbs_translate(PBS_W(pbs_pools[i]));
    for (uint32_t i=0;i<0xb4u;i+=4u) PBS_W(z7_pbs_buffer+PBS_TABLE+i)=pbs_translate(PBS_W(0x11545dc4u+i));
    for (uint32_t i=0;i<28u;++i) {
        uint32_t stub=z7_pbs_buffer+PBS_STUBS+8u*(PBS_N(pbs_native)+i);
        z7_pbs_targets[i]=pbs_translate(pbs_sites[i].target);pbs_stub(stub,(uint32_t)(uintptr_t)pbs_hooks[i]);
        pbs_branch(pbs_translate(pbs_sites[i].site),stub,1u);
    }
    z7_pbs_copy_hash=pbs_hash(z7_pbs_buffer,PBS_BYTES);
    PBS_F(0x101e9f39u,void,const void *,uint32_t)((const void *)(uintptr_t)z7_pbs_buffer,PBS_BYTES);
    uint32_t zero=0;
    __asm__ volatile("dsb sy\n mcr p15,0,%0,c7,c5,0\n mcr p15,0,%0,c7,c5,6\n dsb sy\n isb" :: "r"(zero) : "memory");
    if (PBS_W(PBS_SLOT)!=PBS_NATIVE) z7_pbs_reason|=PBS_BAD_SLOT;
    if (!pbs_tables_ok(0)) z7_pbs_reason|=PBS_BAD_TABLE;
    if (z7_pbs_reason) {
        PBS_F(0x1016fe4bu,void,uint32_t)(z7_pbs_allocation);z7_pbs_buffer=0;return;
    }
    PBS_BARRIER();PBS_W(PBS_SLOT)=(uint32_t)(uintptr_t)z7_pbs_dispatch|1u;z7_pbs_published=1;
}
/* Worker may publish only the task slot. It never writes the handler words. */
__attribute__((noinline,used)) static void z7_pbs_worker(void)
{
    z7_pbs_prepare();uint32_t now=z7_pbs_now(),version=z7_pbs_version;PBS_BARRIER();uint32_t n=z7_pbs_events;
    if ((version&1u) || n==z7_pbs_written || now-z7_pbs_last_ms<3000u || z7_pbs_saves+z7_pbs_errors>=40u ||
        (z7_pbs_saves+z7_pbs_errors && now-z7_pbs_save_ms<10000u)) return;
    volatile const uint32_t *src=(volatile const uint32_t *)&z7_pbs_log;uint32_t *dst=(uint32_t *)&z7_pbs_snapshot;
    for (uint32_t i=0;i<sizeof(z7_pbs_log)/4u;++i) dst[i]=src[i];
    PBS_BARRIER();if (version!=z7_pbs_version) return;
    struct pbs_header *h=&z7_pbs_snapshot.h;
    h->magic=0x5350375au;h->version=1;h->event_bytes=sizeof(struct pbs_event);h->events=n;h->stored=n<PBS_RECORDS ? n : PBS_RECORDS;
    h->attempted=z7_pbs_attempted;h->published=z7_pbs_published;h->reason=z7_pbs_reason;h->active=z7_pbs_active;
    h->installs=z7_pbs_installs;h->restores=z7_pbs_restores;h->saves=z7_pbs_saves;h->errors=z7_pbs_errors;
    uint32_t bytes=sizeof(z7_pbs_snapshot),actual=0;z7_pbs_save_ms=now;
    PBS_F(0x101e9f39u,void,const void *,uint32_t)(&z7_pbs_snapshot,bytes);
    uint32_t fd=PBS_F(0x1027c0dbu,uint32_t,const char *,uint32_t)("A:\\Z7PBS.DAT",0),r=fd;
    if ((int32_t)fd>=0) {
        r=PBS_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_pbs_snapshot,bytes,&actual);
        uint32_t closed=PBS_F(0x1027bfcdu,uint32_t,uint32_t)(fd);if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_pbs_errors;else { ++z7_pbs_saves;z7_pbs_written=n; }
}
#endif
