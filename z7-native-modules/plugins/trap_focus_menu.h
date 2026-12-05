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
 * The Z7 has no "a14" code image, so the code is text ("a14", "*a14" when
 * ON) in label slot TFA_CODE_SLOT, in a code-style font descriptor held in
 * module memory (as nikon_row_style.h does for rows). Nikon's list paint
 * re-sets codes only on rows it finds by control id, and that lookup stops at
 * the real a13, so it never points this text widget at an image id; tfa_guard
 * checks before and after every paint and counts any stray id.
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
#define TFA_CODE_SLOT 50u
/* Code font: face 16 as Nikon's rows. OFF "a14" fills the 36 x 36 code box
 * (x 78..113) as Nikon's "a12" does; ON "*a14" is a size smaller so it ends
 * before the label and draws nothing left of the row (QEMU, Dec 5). */
#ifndef TFA_CODE_FACE
#define TFA_CODE_FACE 0x10u
#define TFA_CODE_SIZE 0x2cu
#define TFA_CODE_WIDTH 0x2cu
#define TFA_CODE_SIZE_ON 0x28u
#define TFA_CODE_WIDTH_ON 0x28u
#endif
static uint32_t tfa_events[SLV_EVENTS][4], tfa_label_widget, tfa_dirty, tfa_code_key, tfa_code_widget;
static uint8_t tfa_desc[32];
volatile uint32_t z7_tfa_toggles, z7_tfa_code_strays, z7_tfa_code_binds;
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
/* The code font is a descriptor at the font copies' 16-byte phase, so the
 * label's font number reaches it (copies + font * 16). Stock font 94 if the
 * table moved. */
static uint32_t tfa_code_font(uint32_t size, uint32_t width)
{
    uint32_t copies = W(NRS_FONT_TABLE);
    if (copies != NRS_FONT_COPIES) return NRS_FONT;
    uint32_t at = (uint32_t)(uintptr_t)tfa_desc;
    at += (copies - at) & 15u;
    for (uint32_t i = 0; i < 16; ++i) B(at + i) = 0;
    B(at) = TFA_CODE_FACE; B(at + 1) = size; B(at + 2) = width;
    return (at - copies) >> 4;
}
/* Slot TFA_CODE_SLOT holds the code text: 1 changed, 0 same, 2 no buffer. */
static uint32_t tfa_code_text(uint32_t on)
{
    const char *text = on ? "*a14" : "a14";
    uint32_t record = SLV_LABELS + TFA_CODE_SLOT * 12u, buffer = W(record + 4), length = on ? 4u : 3u;
    uint32_t size = (on ? TFA_CODE_SIZE_ON : TFA_CODE_SIZE) & 0xffu, width = (on ? TFA_CODE_WIDTH_ON : TFA_CODE_WIDTH) & 0xffu;
    uint32_t font = tfa_code_font(size, width);
    uint32_t key = (on ? 1u : 0u) | (TFA_CODE_FACE & 0xffu) << 8 | size << 16 | width << 24;
    if (!ram(buffer & ~3u, 8)) return 2;
    uint32_t same = key == tfa_code_key && W(record) == length && W(record + 8) == font;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)text[j]) { same = 0; break; }
    if (same) return 0;
    F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(text, TFA_CODE_SLOT, NRS_FONT);
    W(record + 8) = font; tfa_code_key = key;
    return 1;
}
/* A text widget rebuilds its layout from the slot in widget + 8 whenever its
 * content is set, so that slot must always be ours. */
static void tfa_guard(uint32_t pool)
{
    uint32_t prefix = pool ? slv_widget(pool, TFA_INDEX, 3) : 0;
    if (!prefix || !ram(prefix, 0x68) || W(prefix + 12) != 2) return;
    if (W(prefix + 8) != TFA_CODE_SLOT) { ++z7_tfa_code_strays; W(prefix + 8) = TFA_CODE_SLOT; }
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
    tfa_guard(pool);
    uint32_t text = tfa_code_text(on);
    if (text == 2) { slv_image(prefix, 0); return; }   /* no code rather than a13's */
    if (text || W(prefix + 12) != 2 || prefix != tfa_code_widget) {
        slv_bind_text(prefix, TFA_CODE_SLOT); tfa_code_widget = prefix; ++z7_tfa_code_binds;
    }
    W(prefix + 0x38) = color;
}
static void tfa_enter(void) { tfa_seed(); tfa_label_widget = 0; tfa_dirty = 1; tfa_code_widget = 0; tfa_code_key = 0; }
static uint32_t tfa_toggle(void)
{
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
    if (W(SLV_LABELS + TFA_CODE_SLOT * 12u)) return 18;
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
