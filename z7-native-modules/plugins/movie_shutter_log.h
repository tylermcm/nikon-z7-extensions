/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 movie shutter probe.
 * Step 1 of the movie slow shutter study: read-only RAM observation of the
 * movie Tv value and range, the sensor timing request and state, and the
 * recorder words, while the owner records in movie mode M. It writes no
 * firmware RAM and calls no movie, sensor or property code. Bounded worker
 * file saves follow this lab's playback_log.h and run only when the movie
 * encoder is idle. The study credits JKWTCN's MIT z7ii-extensions
 * (movie_slow_shutter). No Z7 II addresses are used here.
 */
#ifndef Z7_MOVIE_SHUTTER_LOG_H
#define Z7_MOVIE_SHUTTER_LOG_H
#include "module.h"
#define MSS_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define MSS_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define MSS_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
enum {
    MSS_ENC=0xa18152d0u,MSS_ENC_PHASE=0xa18152dcu,
    MSS_SENSOR_BASE=0xa18fa598u,MSS_SENSOR=0xa18fa624u,
    MSS_EVENTS=0xa2383048u,MSS_REQUEST=0xa23830d0u,
    MSS_RECORDER=0xa1f71118u,MSS_RECORDER_B=0xa1f71260u,MSS_FPS=0xa1f71ba0u,
    MSS_PROPS=0xa24e2e00u,MSS_RANGES=0xa18bd69cu,MSS_RANGE_ROWS=0x114d05acu,MSS_MOVIE_TV=0x20bu,
    MSS_MUX_CONTROL=0xa1815030u,MSS_MUX_STATE=0xa181503cu,MSS_MUX=0xa1f53338u,
    MSS_RECORDS=96u,MSS_VALUES=16u
};
/* Window sizes in words. Decoder offsets: tools/decode_z7_movie_shutter_log.py. */
enum { MSS_N_ENC=16u,MSS_N_SBASE=8u,MSS_N_SENSOR=48u,MSS_N_EVENTS=13u,MSS_N_REQUEST=16u,
       MSS_N_REC=24u,MSS_N_REC_B=16u,MSS_N_FPS=8u,MSS_N_PROPS=20u,MSS_N_RANGE=8u };
struct mss_record {
    uint32_t seq,ms,flags,range_index;
    uint32_t enc[MSS_N_ENC],sbase[MSS_N_SBASE],sensor[MSS_N_SENSOR],events[MSS_N_EVENTS],request[MSS_N_REQUEST];
    uint32_t rec[MSS_N_REC],rec_b[MSS_N_REC_B],fps[MSS_N_FPS],props[MSS_N_PROPS],range[MSS_N_RANGE],values[MSS_VALUES];
};
struct mss_header {
    uint32_t magic,version,record_bytes,capacity,events,stored,saves,errors,polls,guard,range_rows,range_index;
    uint32_t recording_polls,idle_saves_skipped,windows[10];
};
struct mss_log { struct mss_header h;struct mss_record record[MSS_RECORDS]; };
static struct mss_log z7_mss_log;
static struct mss_record z7_mss_sample;
static uint32_t z7_mss_key[24];
static uint32_t z7_mss_ready,z7_mss_guard,z7_mss_events,z7_mss_last_ms,z7_mss_written,
    z7_mss_saves,z7_mss_errors,z7_mss_save_ms,z7_mss_range_index=0xffffffffu;
static uint32_t z7_mss_now(void)
{
    uint32_t time[2]={0,0};MSS_F(0x101f50cdu,void,uint32_t *)(time);return time[1];
}
/* ROM literals that bind each window to C 3.80 code. Reads only. */
static uint32_t z7_mss_rom_ok(void)
{
    return MSS_W(0x1017b630u)==MSS_SENSOR_BASE && MSS_W(0x102671c8u)==MSS_ENC_PHASE &&
        MSS_W(0x102671ccu)==0x10266ea9u && MSS_W(0x102671d0u)==MSS_RECORDER &&
        MSS_W(0x100f5230u)==0x100f482bu && MSS_W(MSS_RANGE_ROWS)==243u;
}
static void z7_mss_init(void)
{
    struct mss_header *h=&z7_mss_log.h;
    static const uint32_t windows[10]={MSS_ENC,MSS_SENSOR_BASE,MSS_SENSOR,MSS_EVENTS,MSS_REQUEST,
        MSS_RECORDER,MSS_RECORDER_B,MSS_FPS,MSS_PROPS,MSS_RANGES};
    h->magic=0x534d375au;h->version=1;h->record_bytes=sizeof(struct mss_record);h->capacity=MSS_RECORDS;
    for (uint32_t i=0;i<10u;++i) h->windows[i]=windows[i];
    z7_mss_guard=z7_mss_rom_ok();h->guard=z7_mss_guard;
    h->range_rows=z7_mss_guard ? MSS_W(MSS_RANGE_ROWS) : 0;
    z7_mss_ready=1;
}
static void z7_mss_copy(uint32_t *dst,uint32_t address,uint32_t words)
{
    for (uint32_t i=0;i<words;++i) dst[i]=MSS_W(address+4u*i);
}
static uint32_t z7_mss_find_range(void)
{
    uint32_t rows=z7_mss_log.h.range_rows;
    for (uint32_t i=0;i<rows;++i)
        if (MSS_W(MSS_RANGES+32u*i)==MSS_MOVIE_TV) return i;
    return 0xffffffffu;
}
static uint32_t z7_mss_busy(void)
{
    if (MSS_B(MSS_ENC_PHASE)) return 1;
    return MSS_W(MSS_MUX_CONTROL)==MSS_MUX && (MSS_W(MSS_MUX_STATE) || MSS_W(MSS_MUX) ||
        MSS_W(MSS_MUX+0x50u) || MSS_W(MSS_MUX+0x64u));
}
/* Resident module worker only. Nothing here is installed in a firmware slot. */
__attribute__((noinline,used)) static void z7_mss_worker(void)
{
    if (!z7_mss_ready) z7_mss_init();
    struct mss_header *h=&z7_mss_log.h;struct mss_record *e=&z7_mss_sample;
    uint32_t now=z7_mss_now(),changed=0,busy=0;
    ++h->polls;
    if (z7_mss_guard) {
        if (z7_mss_range_index==0xffffffffu) z7_mss_range_index=z7_mss_find_range();
        z7_mss_copy(e->enc,MSS_ENC,MSS_N_ENC);z7_mss_copy(e->sbase,MSS_SENSOR_BASE,MSS_N_SBASE);
        z7_mss_copy(e->sensor,MSS_SENSOR,MSS_N_SENSOR);z7_mss_copy(e->events,MSS_EVENTS,MSS_N_EVENTS);
        z7_mss_copy(e->request,MSS_REQUEST,MSS_N_REQUEST);z7_mss_copy(e->rec,MSS_RECORDER,MSS_N_REC);
        z7_mss_copy(e->rec_b,MSS_RECORDER_B,MSS_N_REC_B);z7_mss_copy(e->fps,MSS_FPS,MSS_N_FPS);
        z7_mss_copy(e->props,MSS_PROPS,MSS_N_PROPS);
        e->range_index=z7_mss_range_index;e->flags=0;
        for (uint32_t i=0;i<MSS_N_RANGE;++i) e->range[i]=0;
        for (uint32_t i=0;i<MSS_VALUES;++i) e->values[i]=0;
        if (z7_mss_range_index<h->range_rows) {
            uint32_t row=MSS_RANGES+32u*z7_mss_range_index;
            z7_mss_copy(e->range,row,MSS_N_RANGE);
            uint32_t values=e->range[3],count=e->range[2];
            if (!(values&3u) && values>=0xa1800000u && values<=0xa4000000u-4u*MSS_VALUES && count) {
                z7_mss_copy(e->values,values,count<MSS_VALUES ? count : MSS_VALUES);e->flags|=2u;
            }
            if (e->range[0]!=MSS_MOVIE_TV) e->flags|=4u;
        }
        busy=z7_mss_busy();
        if (busy) { e->flags|=1u;++h->recording_polls;changed=1; }
        /* Idle: record only when an exposure or timing key changes. */
        uint32_t key[24]={e->enc[3],e->enc[4],e->enc[5],e->enc[6],e->sensor[0],e->sensor[3],e->sensor[4],
            e->sensor[23],e->sensor[24],e->request[2],e->request[3],e->request[7],e->props[4],e->props[11],
            e->props[12],e->props[13],e->range[1],e->range[2],e->range[3],e->values[0],e->values[1],
            e->flags,e->range_index,e->fps[6]};
        uint32_t diff=0;
        for (uint32_t i=0;i<24u;++i) { diff|=key[i]^z7_mss_key[i];z7_mss_key[i]=key[i]; }
        if (diff || !z7_mss_events) changed=1;
    }
    if (changed) {
        e->seq=z7_mss_events;e->ms=now;
        const uint32_t *src=(const uint32_t *)e;
        uint32_t *dst=(uint32_t *)&z7_mss_log.record[z7_mss_events%MSS_RECORDS];
        for (uint32_t i=0;i<sizeof(*e)/4u;++i) dst[i]=src[i];
        ++z7_mss_events;z7_mss_last_ms=now;
    }
    if (z7_mss_saves+z7_mss_errors>=40u || (z7_mss_saves+z7_mss_errors && now-z7_mss_save_ms<10000u)) return;
    if (z7_mss_events==z7_mss_written && (z7_mss_guard || z7_mss_saves)) return;
    if (z7_mss_events!=z7_mss_written && now-z7_mss_last_ms<3000u) return;
    /* Never write the card while the encoder or the movie mux is active. */
    if (busy || (z7_mss_guard && z7_mss_busy())) { ++h->idle_saves_skipped;return; }
    h->events=z7_mss_events;h->stored=z7_mss_events<MSS_RECORDS ? z7_mss_events : MSS_RECORDS;
    h->saves=z7_mss_saves;h->errors=z7_mss_errors;h->range_index=z7_mss_range_index;
    uint32_t bytes=sizeof(z7_mss_log),actual=0;z7_mss_save_ms=now;
    MSS_F(0x101e9f39u,void,const void *,uint32_t)(&z7_mss_log,bytes);
    uint32_t fd=MSS_F(0x1027c0dbu,uint32_t,const char *,uint32_t)("A:\\Z7MSS.DAT",0),r=fd;
    if ((int32_t)fd>=0) {
        r=MSS_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,&z7_mss_log,bytes,&actual);
        uint32_t closed=MSS_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_mss_errors;else { ++z7_mss_saves;z7_mss_written=z7_mss_events; }
}
#endif
