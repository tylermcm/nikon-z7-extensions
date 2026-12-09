/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * Custom AF-ON function as Custom Setting f9 (af_on_function.h), appended to
 * group f (Controls) after Nikon's f7 "Reverse indicators", the way Nikon
 * firmware updates add items; an f8 row from the Auto ISO port goes between.
 * WonderLantern/wonder-lantern-z7 (MIT, 2f61604) also puts it at f9.
 * OK steps OFF -> AF-C -> center point -> OFF. Values are Nikon's own 72 x 36
 * value images (no text): 0x00D1 "OFF", 0x0044 "AF-C" (the focus-mode
 * glyph) and 0x1329 (a frame with a center dot) for Center point. The code
 * column is Nikon's "f9" (0x076F), or "*f9" (0x07B1) when not OFF; the
 * Custom menu's code table stops at f7, so like a14 the code is ours to set.
 * The row lives in Starlight's copy of Nikon's list (starlight_menu.h) and
 * takes the same checks: any table that differs from stock C 3.80 leaves the
 * whole list Nikon's, and f9 stays off (z7_afo_menu). Known limits as for
 * a14: My Menu and Recent settings can't list it; Reset custom settings
 * leaves it alone.
 */
#ifndef Z7_STARLIGHT
#error "Custom AF-ON function f9 is published with Starlight's list copy"
#endif
#include "nikon_row_style.h"
#define AFO_SLOT 53u           /* label slot (side-session claim: 51 a15, 52 f8, 53 f9, 54 f10) */
#define AFO_NATIVE_F7 44u      /* Nikon's f7 row in its own 51-row list */
#define AFO_GROUP_ID 0x1979u   /* f7's control id: group lookups resolve to f */
#define AFO_NEXT_ID 0x1a69u    /* g1 */
#define AFO_COLOR 0x22u        /* group f's code color (Nikon's code table 0x10658F00) */
#define AFO_CODE 0x76fu        /* "f9" */
#define AFO_CODE_SET 0x7b1u    /* "*f9": differs from the OFF default */
static const uint16_t afo_values[AFO_CHOICES] = { 0xd1u, 0x44u, 0x1329u };   /* OFF, AF-C, center */
static uint32_t afo_events[SLV_EVENTS][4], afo_label_widget, afo_dirty;
volatile uint32_t z7_afo_steps;
static const char afo_label[] = "Custom AF-ON function";
static uint32_t afo_seed(void)
{
    uint32_t record = SLV_LABELS + AFO_SLOT * 12u, buffer = W(record + 4), length = sizeof(afo_label) - 1u;
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t same = W(record) == length && W(record + 8) == NRS_FONT;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)afo_label[j]) { same = 0; break; }
    if (!same) { F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(afo_label, AFO_SLOT, NRS_FONT); afo_dirty = 1; }
    return 1;
}
/* After Nikon's paint, as for a14: label in Nikon's row look, the value
 * image, and the f9 code in group f's color. */
static void afo_paint(uint32_t object, uint32_t pool)
{
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    if (afo_seed() && pointers && reserved + AFO_INDEX < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + (reserved + AFO_INDEX) * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == AFO_SLOT) {
            if (row != afo_label_widget || afo_dirty) { slv_bind_text(row, AFO_SLOT); afo_label_widget = row; afo_dirty = 0; }
            nrs_style(row, AFO_SLOT);
        }
    }
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(AFO_COLOR, theme);
    uint32_t mode = z7_afo_mode;
    if (mode >= AFO_CHOICES) mode = AFO_OFF;
    slv_image(slv_widget(pool, AFO_INDEX, 0), afo_values[mode]);
    uint32_t prefix = slv_widget(pool, AFO_INDEX, 3);
    if (!prefix || !ram(prefix, 0x68)) return;
    slv_image(prefix, mode ? AFO_CODE_SET : AFO_CODE);
    W(prefix + 0x38) = color;
}
static void afo_enter(void) { afo_seed(); afo_label_widget = 0; afo_dirty = 1; }
/* OK steps the value in place, like d9 and a14. Known cosmetic limit: f9
 * shares f7's control id (no spare group-f id exists in Nikon's code table),
 * and Nikon draws its OK "pressed" look on the first row with the current id,
 * so f7's row goes a lighter gray without its code until the cursor moves.
 * Seen in QEMU; resetting f7's widget style does not help (the draw pass
 * applies it), so it stays documented, not patched. */
static uint32_t afo_step(void)
{
    slv_unpress();   /* Nikon's pressed look landed on the group's native row */
    uint32_t mode = z7_afo_mode + 1u;
    __atomic_store_n(&z7_afo_mode, mode >= AFO_CHOICES ? AFO_OFF : mode, __ATOMIC_RELEASE);
    ++z7_afo_steps;
    if (W(SLV_OBJECT + 40) == (uint32_t)(uintptr_t)slv_meta && W(SLV_OBJECT + 36)) {
        slv_paint(SLV_OBJECT);
        uint32_t pool = W(SLV_OBJECT + 36);
        slv_dirty_chain(slv_widget(pool, AFO_INDEX, 0));
        slv_dirty_chain(slv_widget(pool, AFO_INDEX, 3));
        if (SLV_H(pool + 4) + AFO_INDEX < SLV_H(pool) && ram(W(pool + 8), SLV_H(pool) * 4u))
            slv_dirty_chain(W(W(pool + 8) + (SLV_H(pool + 4) + AFO_INDEX) * 4u));
        uint32_t component = W(SLV_OBJECT + 12);
        if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
        F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
    }
    return 0;
}
/* f7's record (group f), label from slot AFO_SLOT, d9's events with OK
 * stepping f9. Call after slv_events is built. */
static uint32_t afo_prepare(const uint32_t *c)
{
    if (c[AFO_NATIVE_F7 * 7 + 6] != AFO_GROUP_ID || c[(AFO_NATIVE_F7 + 1) * 7 + 6] != AFO_NEXT_ID) return 18;
    if (W(SLV_LABELS + AFO_SLOT * 12u)) return 19;
    for (uint32_t i = 0; i < SLV_EVENTS; ++i) for (uint32_t j = 0; j < 4; ++j) {
        uint32_t v = slv_events[i][j];
        afo_events[i][j] = j == 1 && v == (uint32_t)(uintptr_t)slv_toggle ? (uint32_t)(uintptr_t)afo_step : v;
    }
    for (uint32_t j = 0; j < 7; ++j) slv_controls[AFO_INDEX][j] = c[AFO_NATIVE_F7 * 7 + j];
    slv_controls[AFO_INDEX][0] = AFO_SLOT; slv_controls[AFO_INDEX][1] = 0xffff; slv_controls[AFO_INDEX][2] = 0xffff;
    slv_controls[AFO_INDEX][4] = 0x1a01; slv_controls[AFO_INDEX][5] = 0; slv_controls[AFO_INDEX][6] = AFO_GROUP_ID;
    slv_maps[AFO_INDEX] = (uint32_t)(uintptr_t)afo_events;
    return 0;
}
