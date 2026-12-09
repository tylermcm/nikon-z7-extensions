/* SPDX-License-Identifier: MIT
 * Independent adaptation of the <=20% policy from WonderLantern/wonder-lantern-z7
 * (MIT), commit 2f61604, src/z7_extensions/features/display_type_a_z7.c.
 * Uses Nikon's indexed low-battery red rather than upstream's literal pixels.
 */
#ifndef Z7_BATTERY_RED_H
#define Z7_BATTERY_RED_H
#include <stdint.h>
static uint32_t battery_red_ready;
static void battery_red_initialize(void)
{
    /* Stock 102F412E tests bar==1; 102F41A8 loads palette 31A.
     * Stock 102F2F9E stores the selected palette into object+38.
     * Fingerprint before publishing this optional behavior; mismatch stays off.
     */
    battery_red_ready =
        *(volatile uint32_t *)(uintptr_t)0x102f412eu == 0x01aaf896u &&
        *(volatile uint32_t *)(uintptr_t)0x102f4132u == 0xd0382801u &&
        *(volatile uint32_t *)(uintptr_t)0x102f41a8u == 0x361af240u &&
        *(volatile uint16_t *)(uintptr_t)0x102f41acu == 0xe7c8u &&
        *(volatile uint16_t *)(uintptr_t)0x102f2f9eu == 0x63a5u;
}
static void battery_red_ink(uint32_t percent, uint32_t *mode, uint32_t *ink)
{
    if (battery_red_ready && percent <= 20) { *mode = 0x1000; *ink = 0x31a; }
}
#endif
