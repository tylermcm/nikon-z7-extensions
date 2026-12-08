/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 module route.
 * WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604, gesture semantics.
 * Unlike its ROM trampoline, this reads the existing switch object in GUI
 * context. No ROM, host, native input callback or switch data is changed.
 */
#include "iso_double_press_policy.h"
#define ISO_MASK 0x20000000u
#define ISO_SETTING_FLAG 4u
static struct z7_iso_gesture z7_iso_gesture;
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
        {0x114d8e28u,16,0x9a115938u}, /* group-5 scalar catalogue */
        {0x104065a4u,24,0xadde10d3u}, /* menu scalar get/set wrappers */
        {0x1012978cu,16,0xab9f2af1u}, {0x10129908u,16,0x436cc209u},
        {0x10406238u,12,0xad395eb4u}, {0x1015ba56u,12,0x61446253u},
        {0x101f50ccu,12,0x059a6abbu}
    };
    for (uint32_t i = 0; i < sizeof(windows)/sizeof(windows[0]); ++i)
        if (iso_fnv(windows[i][0],windows[i][1]) != windows[i][2]) return 0;
    return 1;
}
static uint32_t iso_enabled(void) { return (z7_menu_settings.flags & ISO_SETTING_FLAG) != 0; }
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
