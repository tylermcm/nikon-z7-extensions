/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * Trap focus as Custom Setting a14, appended to group a (Autofocus) after
 * a13 "Manual focus ring in AF mode", the way Nikon firmware updates add
 * items. No Nikon body has trap focus; it is an AF behavior, so it goes at the
 * end of group a. OK toggles OFF/ON with Nikon's value images; the value is
 * z7_td_enabled (trap_dry_state.h), never saved, so it starts OFF.
 * The row lives in Starlight's copy of Nikon's list (starlight_menu.h), which
 * then has 53 rows: a14 at 13 moves b1..d8 down one and d9 to 29. Same
 * checks as Starlight: any table that differs from stock C 3.80 leaves the
 * whole list Nikon's. Known limits: My Menu and Recent settings can't list it,
 * and Reset custom settings leaves it alone.
 * The code is Nikon's own image: C 3.80's image table already holds "a14"
 * (0xB2E) and "*a14" (0xB2F, setting changed) in the same 36 x 36 glyphs as
 * a10-a13, beside "f14" and "*f14" (0x774, 0x7B6), though the Custom menu's code
 * table (0x10658F00) stops at a13. Nikon's list paint sets codes only on
 * rows it finds by control id, and that lookup stops at the real a13, so this
 * row's code image is ours to set.
 */
#ifndef Z7_STARLIGHT
#error "Trap focus a14 is published with Starlight's list copy"
#endif
#include "nikon_row_style.h"
#define TFA_INDEX 13u
#define TFA_SLOT 49u
#define TFA_GROUP_ID 0x19c1u   /* a13's control id: group lookups resolve to a */
#define TFA_NEXT_ID 0x18b7u    /* b1 */
#define TFA_COLOR 0x1du        /* group a's code color (Nikon's code table 0x10658F00) */
#define TFA_CODE 0xb2eu          /* "a14" */
#define TFA_CODE_ON 0xb2fu       /* "*a14": ON differs from the OFF default */
static uint32_t tfa_events[SLV_EVENTS][4], tfa_label_widget, tfa_dirty;
volatile uint32_t z7_tfa_toggles;
static const char tfa_label[] = "Trap focus";
static uint32_t tfa_seed(void)
{
    uint32_t record = SLV_LABELS + TFA_SLOT * 12u, buffer = W(record + 4), length = sizeof(tfa_label) - 1u;
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t same = W(record) == length && W(record + 8) == NRS_FONT;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)tfa_label[j]) { same = 0; break; }
    if (!same) { F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(tfa_label, TFA_SLOT, NRS_FONT); tfa_dirty = 1; }
    return 1;
}
/* After Nikon's paint, as for d9: label in Nikon's row look, OFF/ON value
 * image, and the a14 code in group a's color. */
static void tfa_paint(uint32_t object, uint32_t pool)
{
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    if (tfa_seed() && pointers && reserved + TFA_INDEX < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + (reserved + TFA_INDEX) * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == TFA_SLOT) {
            if (row != tfa_label_widget || tfa_dirty) { slv_bind_text(row, TFA_SLOT); tfa_label_widget = row; tfa_dirty = 0; }
            nrs_style(row, TFA_SLOT);
        }
    }
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(TFA_COLOR, theme);
    uint32_t on = z7_td_enabled & 1u;
    slv_image(slv_widget(pool, TFA_INDEX, 0), on ? 0xd2u : 0xd1u);
    uint32_t prefix = slv_widget(pool, TFA_INDEX, 3);
    if (!prefix || !ram(prefix, 0x68)) return;
    slv_image(prefix, on ? TFA_CODE_ON : TFA_CODE);
    W(prefix + 0x38) = color;
}
static void tfa_enter(void) { tfa_seed(); tfa_label_widget = 0; tfa_dirty = 1; }
static uint32_t tfa_toggle(void)
{
    slv_unpress();   /* Nikon's pressed look landed on the group's native row */
    z7_td_set(!z7_td_enabled); ++z7_tfa_toggles;
    if (W(SLV_OBJECT + 40) == (uint32_t)(uintptr_t)slv_meta && W(SLV_OBJECT + 36)) {
        slv_paint(SLV_OBJECT);
        uint32_t pool = W(SLV_OBJECT + 36);
        slv_dirty_chain(slv_widget(pool, TFA_INDEX, 0));
        slv_dirty_chain(slv_widget(pool, TFA_INDEX, 3));
        if (SLV_H(pool + 4) + TFA_INDEX < SLV_H(pool) && ram(W(pool + 8), SLV_H(pool) * 4u))
            slv_dirty_chain(W(W(pool + 8) + (SLV_H(pool + 4) + TFA_INDEX) * 4u));
        uint32_t component = W(SLV_OBJECT + 12);
        if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
        F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
    }
    return 0;
}
/* a13's record (group a), label from slot TFA_SLOT, d9's events with OK
 * toggling the trap. Call after slv_events is built. */
static uint32_t tfa_prepare(const uint32_t *c)
{
    if (c[12 * 7 + 6] != TFA_GROUP_ID || c[13 * 7 + 6] != TFA_NEXT_ID) return 16;
    if (W(SLV_LABELS + TFA_SLOT * 12u)) return 17;
    for (uint32_t i = 0; i < SLV_EVENTS; ++i) for (uint32_t j = 0; j < 4; ++j) {
        uint32_t v = slv_events[i][j];
        tfa_events[i][j] = j == 1 && v == (uint32_t)(uintptr_t)slv_toggle ? (uint32_t)(uintptr_t)tfa_toggle : v;
    }
    for (uint32_t j = 0; j < 7; ++j) slv_controls[TFA_INDEX][j] = c[12 * 7 + j];
    slv_controls[TFA_INDEX][0] = TFA_SLOT; slv_controls[TFA_INDEX][1] = 0xffff; slv_controls[TFA_INDEX][2] = 0xffff;
    slv_controls[TFA_INDEX][4] = 0x1a01; slv_controls[TFA_INDEX][5] = 0; slv_controls[TFA_INDEX][6] = TFA_GROUP_ID;
    slv_maps[TFA_INDEX] = (uint32_t)(uintptr_t)tfa_events;
    return 0;
}
