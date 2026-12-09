/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 menu binding.
 * Sub-selector navigation as Custom Setting f10, the spot WonderLantern/
 * wonder-lantern-z7 (MIT, commit 2f61604) gives it, appended to group f
 * (Controls) after Nikon's last f row the way firmware updates add items.
 * OK toggles OFF/ON with Nikon's value images; the value is z7_ssn_on
 * (subselector_nav.h), saved in A:\Z7SSN.DAT by the worker, OFF by default.
 * The row lives in Starlight's copy of Nikon's list (starlight_menu.h), like
 * a14: Nikon's f7 is native row 44, so with a14 and d9 in front of it f10 is
 * row 47 (46 without a14). Rows other ports insert above it (d13, f9) move it
 * down one each (SSN_INDEX counts them). Same checks as Starlight: any table that differs from stock C 3.80
 * leaves the whole list Nikon's, and f10 then stays OFF whatever the card file
 * says. Known limits as for a14: My Menu and Recent settings can't list it,
 * and Reset custom settings leaves it alone.
 * The code is Nikon's own image: C 3.80's image table holds "f10" (0x770) and
 * "*f10" (0x7B2, setting changed) beside f1..f7 (0x767..0x76D), though the
 * Custom menu's code table (0x10658F00) stops at f7, so this row's code image
 * is ours to set, in group f's color 0x22.
 */
#ifndef Z7_STARLIGHT
#error "Sub-selector navigation f10 is published with Starlight's list copy"
#endif
#include "nikon_row_style.h"
#include "subselector_nav.h"
#define SSN_F7 44u              /* Nikon's f7 "Reverse indicators" (native row) */
/* f10 is group f's last row: count every row other ports insert above it in
 * Starlight's list copy (d9 always; a14, and when merged d13 and f9). */
#ifdef Z7_TRAP_A14
#define SSN_ABOVE_A14 1u
#else
#define SSN_ABOVE_A14 0u
#endif
#ifdef Z7_FOCAL_DISPLAY
#define SSN_ABOVE_D13 1u
#else
#define SSN_ABOVE_D13 0u
#endif
#ifdef Z7_AF_ON_FUNCTION
#define SSN_ABOVE_F9 1u
#else
#define SSN_ABOVE_F9 0u
#endif
#define SSN_INDEX (SSN_F7 + 2u + SSN_ABOVE_A14 + SSN_ABOVE_D13 + SSN_ABOVE_F9)   /* 47 with a14 and d9 */
#define SSN_SLOT 54u            /* label slot (claims: a15 51, f8 52, f9 53, f10 54) */
#define SSN_GROUP_ID 0x1979u    /* f7's control id: group lookups resolve to f */
#define SSN_NEXT_ID 0x1a69u     /* g1 */
#define SSN_COLOR 0x22u         /* group f's code color (Nikon's code table 0x10658F00) */
#define SSN_CODE 0x770u         /* "f10" */
#define SSN_CODE_ON 0x7b2u      /* "*f10": ON differs from the OFF default */
static uint32_t ssn_events[SLV_EVENTS][4], ssn_label_widget, ssn_dirty;
volatile uint32_t z7_ssn_toggles;
static const char ssn_label[] = "Sub-selector navigation";
static uint32_t ssn_seed(void)
{
    uint32_t record = SLV_LABELS + SSN_SLOT * 12u, buffer = W(record + 4), length = sizeof(ssn_label) - 1u;
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t same = W(record) == length && W(record + 8) == NRS_FONT;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)ssn_label[j]) { same = 0; break; }
    if (!same) { F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(ssn_label, SSN_SLOT, NRS_FONT); ssn_dirty = 1; }
    return 1;
}
/* After Nikon's paint, as for a14: label in Nikon's row look, OFF/ON value
 * image, and the f10 code in group f's color. */
static void ssn_paint(uint32_t object, uint32_t pool)
{
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    if (ssn_seed() && pointers && reserved + SSN_INDEX < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + (reserved + SSN_INDEX) * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == SSN_SLOT) {
            if (row != ssn_label_widget || ssn_dirty) { slv_bind_text(row, SSN_SLOT); ssn_label_widget = row; ssn_dirty = 0; }
            nrs_style(row, SSN_SLOT);
        }
    }
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(SSN_COLOR, theme);
    uint32_t on = z7_ssn_on & 1u;
    slv_image(slv_widget(pool, SSN_INDEX, 0), on ? 0xd2u : 0xd1u);
    uint32_t prefix = slv_widget(pool, SSN_INDEX, 3);
    if (!prefix || !ram(prefix, 0x68)) return;
    slv_image(prefix, on ? SSN_CODE_ON : SSN_CODE);
    W(prefix + 0x38) = color;
}
static void ssn_enter(void) { ssn_seed(); ssn_label_widget = 0; ssn_dirty = 1; }
static uint32_t ssn_toggle(void)
{
    __atomic_store_n(&z7_ssn_on, z7_ssn_on ? 0u : 1u, __ATOMIC_RELEASE); ++z7_ssn_toggles;
    if (W(SLV_OBJECT + 40) == (uint32_t)(uintptr_t)slv_meta && W(SLV_OBJECT + 36)) {
        slv_paint(SLV_OBJECT);
        uint32_t pool = W(SLV_OBJECT + 36);
        slv_dirty_chain(slv_widget(pool, SSN_INDEX, 0));
        slv_dirty_chain(slv_widget(pool, SSN_INDEX, 3));
        if (SLV_H(pool + 4) + SSN_INDEX < SLV_H(pool) && ram(W(pool + 8), SLV_H(pool) * 4u))
            slv_dirty_chain(W(W(pool + 8) + (SLV_H(pool + 4) + SSN_INDEX) * 4u));
        uint32_t component = W(SLV_OBJECT + 12);
        if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
        F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
    }
    return 0;
}
/* f7's record (group f), label from slot SSN_SLOT, d9's events with OK
 * toggling f10. Call after slv_events is built. */
static uint32_t ssn_prepare(const uint32_t *c)
{
    if (c[SSN_F7 * 7 + 6] != SSN_GROUP_ID || c[(SSN_F7 + 1) * 7 + 6] != SSN_NEXT_ID) return 18;
    if (W(SLV_LABELS + SSN_SLOT * 12u)) return 19;
    for (uint32_t i = 0; i < SLV_EVENTS; ++i) for (uint32_t j = 0; j < 4; ++j) {
        uint32_t v = slv_events[i][j];
        ssn_events[i][j] = j == 1 && v == (uint32_t)(uintptr_t)slv_toggle ? (uint32_t)(uintptr_t)ssn_toggle : v;
    }
    for (uint32_t j = 0; j < 7; ++j) slv_controls[SSN_INDEX][j] = c[SSN_F7 * 7 + j];
    slv_controls[SSN_INDEX][0] = SSN_SLOT; slv_controls[SSN_INDEX][1] = 0xffff; slv_controls[SSN_INDEX][2] = 0xffff;
    slv_controls[SSN_INDEX][4] = 0x1a01; slv_controls[SSN_INDEX][5] = 0; slv_controls[SSN_INDEX][6] = SSN_GROUP_ID;
    slv_maps[SSN_INDEX] = (uint32_t)(uintptr_t)ssn_events;
    return 0;
}
