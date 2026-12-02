/* SPDX-License-Identifier: MIT. Current everyday LCD module (JPEG pre-capture
 * c24db7d1 configuration: pixel shift, pre-capture, Version page) plus
 * AF-AREA BUTTONS (plugins/af_buttons_lcd.h), first built on 8dcee0e0 as
 * e33474d1. Extras gains a sixth row, "AF-area buttons", above Back.
 * Presses are dropped while a pixel-shift series or pre-capture burst runs.
 */
#define Z7_AF_BUTTONS_MENU 1
#define Z7_AB_EXCLUSIVE 1
#include "lcd_precap_checkpoint.c"

static uint32_t z7_ab_exclusive_busy(void)
{
    uint32_t pcp=__atomic_load_n(&z7_pcp_state,__ATOMIC_ACQUIRE);
    return z7_pn_busy() || pcp==PCP_RUNNING || pcp==PCP_FROZEN || pcp==PCP_STOPPING;
}
