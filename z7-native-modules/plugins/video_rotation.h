/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 video rotation.
 * Per-file pose and native shadow design follows JKWTCN's MIT z7ii-extensions,
 * pinned f298964f, docs/video-rotation.md. All bindings are original-Z7 only.
 * Uses the installed API44 worker. No highlights or API72 services.
 */
#ifndef Z7_VIDEO_ROTATION_H
#define Z7_VIDEO_ROTATION_H
#include "module.h"
#include "movie_orientation.h"
#define VROT_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define VROT_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
#define VROT_BARRIER() __asm__ volatile("dmb sy" ::: "memory")
enum { VROT_CONTROL=0xa1f53338u,VROT_SLOT=0xa1f53324u,VROT_NATIVE=0x1027e797u,
       VROT_BAD_SLOT=1u,VROT_BAD_CONTROL=2u,VROT_STATE=4u,VROT_FILES=8u,VROT_OPEN=16u,VROT_CLOSE=32u,
       VROT_HASH=64u,VROT_RACE=128u,VROT_NO_LATCH=256u,VROT_AMBIGUOUS=512u,VROT_BAD_FILE=1024u,
       VROT_FAILED_OPEN=2048u,VROT_UNKNOWN=4096u,VROT_TRACK_FAILED=8192u,VROT_EVENTS=128u };
struct vr_event { uint32_t seq,ms,kind,file,context,pose,result,reason;uint8_t matrix[36]; };
struct vr_header { uint32_t magic,version,event_bytes,events,stored,attempted,installed,reason,slot_install,slot_write,saves,errors; };
struct vr_log { struct vr_header h;struct vr_event e[VROT_EVENTS]; };
static struct vr_log z7_vrot_log,z7_vrot_snapshot;
static volatile uint32_t z7_vrot_version,z7_vrot_events,z7_vrot_last_ms;
static uint32_t z7_vrot_attempted,z7_vrot_installed,z7_vrot_reason,z7_vrot_slot,
    z7_vrot_saves,z7_vrot_errors,z7_vrot_save_ms,z7_vrot_written=0xffffffffu;
static uint32_t z7_vrot_now(void)
{
    uint32_t time[2]={0,0};VROT_F(0x101f50cdu,void,uint32_t *)(time);return time[1];
}
static uint32_t z7_vrot_guard(void)
{
    uint32_t reason=0;
    if (VROT_W(VROT_SLOT)!=VROT_NATIVE) reason|=VROT_BAD_SLOT;
    if (VROT_W(0xa1815030u)!=VROT_CONTROL) reason|=VROT_BAD_CONTROL;
    if (VROT_W(0xa181503cu)) reason|=VROT_STATE;
    if (VROT_W(VROT_CONTROL)) reason|=VROT_FILES;
    if (VROT_W(VROT_CONTROL+0x50u)) reason|=VROT_OPEN;
    if (VROT_W(VROT_CONTROL+0x64u)) reason|=VROT_CLOSE;
    return reason;
}
static uint32_t z7_vrot_idle(void)
{
    /* The slot may be ours or foreign after a refusal. Do not save while the
     * mux is active, has any file, or has queued open/close work. */
    return VROT_W(0xa1815030u)==VROT_CONTROL && !VROT_W(0xa181503cu) &&
        !VROT_W(VROT_CONTROL) && !VROT_W(VROT_CONTROL+0x50u) && !VROT_W(VROT_CONTROL+0x64u);
}
static void z7_vrot_install_log(uint32_t reason)
{
    z7_vrot_reason=reason;z7_vrot_installed=!reason;z7_vrot_last_ms=z7_vrot_now();
}
static uint32_t z7_vrot_track_hash(void)
{
    uint32_t hash=2166136261u;
    for (uint32_t i=0;i<0x730u;++i) hash=(hash^*(volatile uint8_t *)(uintptr_t)(0x102a9c2cu+i))*16777619u;
    return hash==0xcdbe68cdu;
}
/* Mux task is the sole ring producer. Worker never locks or stalls it. */
static void z7_vrot_record(uint32_t kind,uint32_t file,uint32_t context,uint32_t pose,
    uint32_t result,uint32_t reason,const uint8_t *matrix)
{
    ++z7_vrot_version;VROT_BARRIER();
    uint32_t n=z7_vrot_events;struct vr_event *e=&z7_vrot_log.e[n%VROT_EVENTS];
    e->seq=n;e->ms=z7_vrot_now();e->kind=kind;e->file=file;e->context=context;
    e->pose=pose;e->result=result;e->reason=reason;
    for (uint32_t i=0;i<36u;++i) e->matrix[i]=matrix ? matrix[i] : 0;
    z7_vrot_last_ms=e->ms;z7_vrot_events=n+1u;VROT_BARRIER();++z7_vrot_version;
}
static void z7_vrot_latched(uint32_t file,uint32_t context,uint32_t reply,uint32_t pose,uint32_t valid,uint32_t offset)
{
    uint32_t reason=(!file || file>10u) ? VROT_BAD_FILE : reply ? VROT_FAILED_OPEN : !context ? VROT_NO_LATCH : !valid ? VROT_UNKNOWN : 0;
    z7_vrot_record(offset==0x318u ? 2u : 1u,file,context,valid ? pose : 0xffffffffu,reply,reason,0);
}
static void z7_vrot_track(uint32_t context,uint32_t result,const struct z7_movie_pose *poses,const uint32_t *current)
{
    uint32_t file=0,matches=0,reason=0,pose=0xffffffffu;
    if (result) reason=VROT_TRACK_FAILED;
    else if (!context || !current) reason=VROT_NO_LATCH;
    else {
        for (uint32_t i=1;i<=10u;++i) if (current[i]==context) { file=i;++matches; }
        if (matches>1u) reason=VROT_AMBIGUOUS;
        else if (matches!=1u || poses[file].context!=context || poses[file].pose>3u) reason=VROT_NO_LATCH;
        else {
            pose=z7_movie_pose_find(poses,current,11u,context);
            z7_movie_matrix_apply(pose,(uint8_t *)(uintptr_t)(context+0x109u),36u);
        }
    }
    z7_vrot_record(3u,file,context,pose,result,reason,(!result && context) ? (const uint8_t *)(uintptr_t)(context+0x109u) : 0);
}
#define Z7_MOVIE_ROTATION_EMBEDDED 1
#include "movie_rotation_module.c"
/* API44 module worker only. Stable snapshot, quiet idle mux, bounded retries.
 * There is no shutdown flush or physical scheduler/quiescence guarantee. */
__attribute__((noinline)) static void z7_vrot_worker(void)
{
    if (!z7_vrot_attempted || !z7_vrot_idle()) return;
    uint32_t now=z7_vrot_now(),version=z7_vrot_version;VROT_BARRIER();
    uint32_t n=z7_vrot_events;
    if ((version&1u) || n==z7_vrot_written || now-z7_vrot_last_ms<3000u ||
        z7_vrot_saves+z7_vrot_errors>=40u ||
        (z7_vrot_saves+z7_vrot_errors && now-z7_vrot_save_ms<10000u)) return;
    volatile const uint32_t *src=(volatile const uint32_t *)&z7_vrot_log;
    uint32_t *dst=(uint32_t *)&z7_vrot_snapshot;
    for (uint32_t i=0;i<sizeof(z7_vrot_log)/4u;++i) dst[i]=src[i];
    VROT_BARRIER();if (version!=z7_vrot_version || !z7_vrot_idle()) return;
    struct vr_header *h=&z7_vrot_snapshot.h;
    h->magic=0x5256375au;h->version=1;h->event_bytes=sizeof(struct vr_event);h->events=n;
    h->stored=n<VROT_EVENTS ? n : VROT_EVENTS;h->attempted=z7_vrot_attempted;h->installed=z7_vrot_installed;
    h->reason=z7_vrot_reason;h->slot_install=z7_vrot_slot;h->slot_write=VROT_W(VROT_SLOT);
    h->saves=z7_vrot_saves;h->errors=z7_vrot_errors;
    uint32_t bytes=sizeof(z7_vrot_snapshot),actual=0;
    VROT_F(0x101e9f39u,void,const void *,uint32_t)(&z7_vrot_snapshot,bytes);
    if (!z7_vrot_idle()) return;
    z7_vrot_save_ms=now;
    uint32_t fd=VROT_F(0x1027c0dbu,uint32_t,const char *,uint32_t)("A:\\Z7VROT.DAT",0),r=fd;
    if ((int32_t)fd>=0) {
        r=VROT_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_vrot_snapshot,bytes,&actual);
        uint32_t closed=VROT_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_vrot_errors;else { ++z7_vrot_saves;z7_vrot_written=n; }
}
#endif
