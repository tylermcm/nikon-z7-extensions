/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 module route.
 * WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604, gesture semantics.
 * Unlike its ROM trampoline, this reads the existing switch object in GUI
 * context. No ROM, host, native input callback or switch data is changed.
 * The f8 row (iso_double_press_menu.h) lives in Starlight's copy of the
 * Custom Settings list; the value is z7_iso_on, kept in A:\Z7ISO.DAT by the
 * module worker below, OFF by default. Display settings are not involved.
 */
#ifndef Z7_ISO_DOUBLE_PRESS_H
#define Z7_ISO_DOUBLE_PRESS_H
#include "iso_double_press_policy.h"
#define ISO_MASK 0x20000000u
volatile uint32_t z7_iso_on;                  /* f8: 0 OFF (default), 1 ON */
static struct z7_iso_gesture z7_iso_gesture;
volatile uint32_t z7_iso_menu=0xffffffffu;    /* 0 once the f8 row is published */
volatile uint32_t z7_iso_ready, z7_iso_toggles, z7_iso_refused;
static uint32_t iso_controls_previous, iso_controls_sampled;
static uint32_t iso_fnv(uint32_t at, uint32_t size)
{
    uint32_t h = 0x811c9dc5u;
    for (uint32_t i = 0; i < size; ++i) h = (h ^ B(at + i)) * 0x1000193u;
    return h;
}
static uint32_t iso_matches(void)
{
    static const uint32_t windows[][3] = {
        {0x106342a4u,16,0xcb38da34u}, /* ISO = SW1 bit29 */
        {0x101ae622u,20,0xe97f1fcdu}, /* current/previous/edges layout */
        {0x101b4a60u,4,0x8347c082u}, {0x101b4a9cu,4,0xf01f57f9u},
        {0x104ee1aeu,162,0xe30d7c24u}, /* native f7 value/default badge decision */
        {0x11ecb664u,4,0x38ac58abu}, /* native f7 scalar key 106E */
        {0x114d13bcu,16,0x0f7301dfu}, /* photo Auto ISO descriptor -> A24E3278 */
        {0x114d8e28u,16,0x9a115938u}, /* group-5 scalar catalog */
        {0x104065a4u,24,0xadde10d3u}, /* menu scalar get/set wrappers */
        {0x1012978cu,16,0xab9f2af1u}, {0x10129908u,16,0x436cc209u},
        {0x10406238u,12,0xad395eb4u}, {0x1015ba56u,12,0x61446253u},
        {0x101f50ccu,12,0x059a6abbu}
    };
    for (uint32_t i = 0; i < sizeof(windows)/sizeof(windows[0]); ++i)
        if (iso_fnv(windows[i][0],windows[i][1]) != windows[i][2]) return 0;
    return 1;
}
static uint32_t iso_enabled(void) { return __atomic_load_n(&z7_iso_on,__ATOMIC_ACQUIRE)==1u; }
/* Called once on every GUI update, before the histogram throttle. All native
 * inputs continue through Nikon without delay, including ISO+command dial. */
static __attribute__((noinline)) void z7_iso_gui(void)
{
    if (!z7_iso_ready) return;
    /* Stay entirely passive while disabled or while Nikon's menu task is
     * active. In particular no shooting-task eligibility query in a menu. */
    if (!iso_enabled() || B(0xa182ed2cu)==1) {
        z7_iso_gesture.phase=0; z7_iso_gesture.sampled=0;
        iso_controls_sampled=0; return;
    }
    uint32_t stamp[2] = {0,0};
    F(0x101f50cdu, void, uint32_t *)(stamp);
    uint32_t held = !!(W(0xa1f90ab8u) & ISO_MASK);
    /* Change of any other switch or command dial cancels the sequence. */
    static const uint16_t offsets[] = {4,0x2c,0x40,0x54,0x58,0x5c,0x60,0x64,0x6c,0x74,0x7c,0x8c,0xa0,0xb4,0x13c};
    uint32_t signature = W(0xa1f90ab8u) & ~ISO_MASK;
    for (uint32_t i=0;i<sizeof(offsets)/sizeof(offsets[0]);++i)
        signature = (signature * 0x1000193u) ^ W(0xa1f90aa0u + offsets[i]);
    uint32_t cancel = iso_controls_sampled && signature != iso_controls_previous;
    iso_controls_previous = signature; iso_controls_sampled = 1;
    uint32_t mode = F(0x1015ba57u,uint32_t,uint32_t)(2);
    uint32_t allowed = iso_enabled() && mode >= 0x1du && mode <= 0x20u &&
        !F(0x1015ba57u,uint32_t,uint32_t)(0x138d) &&
        !F(0x10406239u,uint32_t,void)() &&
        F(0x1012978du,uint32_t,uint32_t,uint32_t)(5,0) &&
        F(0x10129909u,uint32_t,uint32_t)(5);
    if (!z7_iso_gesture_step(&z7_iso_gesture,stamp[1],held,allowed,cancel,mode)) return;
    uint32_t value = F(0x104065a5u,uint32_t,uint32_t)(0x508);
    if (value > 1) { ++z7_iso_refused; return; }
    F(0x104065b1u,uint32_t,uint32_t,uint32_t)(0x508,value^1u);
    if (F(0x104065a5u,uint32_t,uint32_t)(0x508) == (value^1u)) ++z7_iso_toggles;
    else ++z7_iso_refused;
}

/* f8 is saved in its own 16-byte file, A:\Z7ISO.DAT, by the module worker
 * after the value has been stable for two worker ticks, like f10's Z7SSN.DAT.
 * No file or a damaged one: OFF. The worker does nothing until the row is
 * published (z7_iso_ready), and never touches the Z7DSP/Z7CFG journals. */
enum { ISO_MAGIC=0x5349375au /* "Z7IS" */, ISO_VERSION=1u };
volatile uint32_t z7_iso_loaded, z7_iso_saves, z7_iso_errors;
static uint32_t z7_iso_saved, z7_iso_observed, z7_iso_quiet, z7_iso_retry;
static _Alignas(64) uint32_t z7_iso_record[16];
static const char z7_iso_path[]="A:\\Z7ISO.DAT";
static uint32_t z7_iso_check(uint32_t s) { return ISO_MAGIC^(ISO_VERSION<<8)^s*0x9e3779b1u; }
static void z7_iso_load(void)
{
    z7_iso_loaded=2u;
    uint32_t fd=F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_iso_path,0,0),actual=0;
    if ((int32_t)fd>=0) {
        F(0x101e9f77u,void,void *,uint32_t)(z7_iso_record,sizeof(z7_iso_record));
        uint32_t r=F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_iso_record,sizeof(z7_iso_record),&actual);
        F(0x101e9f77u,void,void *,uint32_t)(z7_iso_record,sizeof(z7_iso_record));
        uint32_t closed=F(0x1027bfcdu,uint32_t,uint32_t)(fd),s=z7_iso_record[2];
        if (!r && !closed && actual==16u && z7_iso_record[0]==ISO_MAGIC && z7_iso_record[1]==ISO_VERSION &&
            s<=1u && z7_iso_record[3]==z7_iso_check(s)) { z7_iso_on=s; z7_iso_loaded=1u; }
    }
    z7_iso_saved=z7_iso_observed=z7_iso_on;
}
static void z7_iso_save(void)
{
    uint32_t s=z7_iso_on;
    if (s==z7_iso_saved) return;
    if (s!=z7_iso_observed) { z7_iso_observed=s; z7_iso_quiet=0; return; }
    if (z7_iso_quiet<2u) { ++z7_iso_quiet; return; }
    if (z7_iso_retry) { --z7_iso_retry; return; }
    z7_iso_record[0]=ISO_MAGIC; z7_iso_record[1]=ISO_VERSION; z7_iso_record[2]=s; z7_iso_record[3]=z7_iso_check(s);
    F(0x101e9f39u,void,const void *,uint32_t)(z7_iso_record,sizeof(z7_iso_record));
    uint32_t fd=F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_iso_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_iso_record,16u,&actual);
        uint32_t closed=F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=16u)) r=1u;
    }
    if (!r) { z7_iso_saved=s; ++z7_iso_saves; } else { ++z7_iso_errors; z7_iso_retry=5u; }
}
static __attribute__((noinline)) void z7_iso_worker(void)
{
    if (!z7_iso_ready) return;
    if (!z7_iso_loaded) z7_iso_load();
    z7_iso_save();
}
#endif
