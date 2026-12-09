/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 menu binding.
 * Subject tracking as Custom Setting a16, appended to group a (Autofocus)
 * right after a15 Wide-area AF detection, the way firmware updates add
 * items. OK toggles OFF/ON with Nikon's value images; the value is z7_stk_on
 * (subject_track.h), saved in A:\Z7STK.DAT by the worker, OFF by default.
 * Built exactly as a15 (wide_af_detect_menu.h): the row lives in Starlight's
 * copy of Nikon's list (starlight_menu.h) at index 15, so b1..d8 move down
 * one more and SLV_INDEX counts a16. Same checks as Starlight: any table that
 * differs from stock C 3.80 leaves the whole list Nikon's, and a16 then
 * stays OFF whatever the card file says. Known limits as for a14 and a15:
 * My Menu and Recent settings can't list it, and Reset custom settings
 * leaves it alone. The code column shows the text "a16" from label slot
 * STK_CODE_SLOT in group a's color, as a15 does.
 */
#ifndef Z7_STARLIGHT
#error "Subject tracking a16 is published with Starlight's list copy"
#endif
#ifndef Z7_WIDE_AF_DETECT
#error "Subject tracking a16 sits after Wide-area AF detection a15"
#endif
#include "nikon_row_style.h"
#include "subject_track.h"
#define STK_INDEX 15u
#define STK_SLOT 58u            /* label slot (claims: a15 51, f8 52, f9 53, f10 54, d13 55/56, a15 code 57) */
#define STK_CODE_SLOT 59u       /* "a16" code text */
#define STK_GROUP_ID 0x19c1u    /* a13's control id: group lookups resolve to a */
#define STK_NEXT_ID 0x18b7u     /* b1 */
#define STK_COLOR 0x1du         /* group a's code color (Nikon's code table 0x10658F00) */
static uint32_t stk_events[SLV_EVENTS][4], stk_label_widget, stk_code_widget, stk_dirty;
volatile uint32_t z7_stk_toggles;
static const char stk_label[] = "Subject tracking";
/* Nikon marks a changed Custom Setting with "*" before its code ("*a14" is
 * image 0xB2F): a16 is changed when ON. */
static const char stk_code_text[] = "*a16";
/* Nikon's code images are condensed: "a14" is 36 px wide (QEMU, x 78-113).
 * "a16" in the label font is 59 px and at the row look's 75% still 50 px, so
 * it runs into the row name; the code text is laid out in the row face at
 * STK_CODE_WIDTH instead, the way nrs_style builds the label's layout. */
#define STK_CODE_WIDTH 0x36u   /* 54% */
/* The code text changes with the value ("a16"/"*a16"), and Nikon rebuilds a
 * re-registered text's layout at draw time from the record's font: label
 * and code therefore name fonts of the module's own (descriptors in module
 * memory, as nrs_font and d14-d17's codes), never stock entry 94 (wide). */
static uint8_t stk_code_desc[32];
static uint32_t stk_code_font(void)
{
    uint32_t copies = W(NRS_FONT_TABLE);
    if (copies != NRS_FONT_COPIES) return NRS_FONT;
    uint32_t at = (uint32_t)(uintptr_t)stk_code_desc;
    at += (copies - at) & 15u;
    for (uint32_t i = 0; i < 16; ++i) B(at + i) = 0;
    B(at) = NRS_FACE; B(at + 1) = 0x24u; B(at + 2) = STK_CODE_WIDTH;
    return (at - copies) >> 4;
}
static uint32_t stk_seed_slot(const char *text, uint32_t length, uint32_t slot, uint32_t font)
{
    uint32_t record = SLV_LABELS + slot * 12u, buffer = W(record + 4);
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t same = W(record) == length && W(record + 8) == font;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)text[j]) { same = 0; break; }
    if (!same) {
        F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(text, slot, NRS_FONT);
        W(record + 8) = font; stk_dirty = 1;
    }
    return 1;
}
static uint32_t stk_seed(void) { return stk_seed_slot(stk_label, sizeof(stk_label) - 1u, STK_SLOT, nrs_font()); }
static uint32_t stk_seed_code(void)
{
    uint32_t on = z7_stk_on & 1u;
    return stk_seed_slot(stk_code_text + !on, sizeof(stk_code_text) - 1u - !on, STK_CODE_SLOT, stk_code_font());
}
static void stk_code_style(uint32_t widget)
{
    uint32_t copy = NRS_FONT_COPIES + NRS_FONT * 16u;
    if (!widget || !ram(widget, 0x68) || W(NRS_FONT_TABLE) != NRS_FONT_COPIES ||
        W(widget + 12) != 2 || W(widget + 8) != STK_CODE_SLOT) return;
    uint32_t layout = W(widget + 0x60);
    if (layout && ram(layout, 0xf4) && W(layout) == widget &&
        B(layout + 0x19) == NRS_FACE && B(layout + 0x12) == STK_CODE_WIDTH) return;
    if (B(copy) != 0x14u || B(copy + 1) != 0x24u || B(copy + 2) != 0x64u) return;   /* entry 94 as stock */
    uint32_t keep = W(copy);
    B(copy) = NRS_FACE; B(copy + 2) = STK_CODE_WIDTH;
    F(0x10487501u, uint32_t, uint32_t)(widget);
    W(copy) = keep;
    W(widget + 0x44) = 1;
}
/* After Nikon's paint, as for a15: label in Nikon's row look, OFF/ON value
 * image, and the code text in group a's color. */
static void stk_paint(uint32_t object, uint32_t pool)
{
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    uint32_t seeded = stk_seed(), code = stk_seed_code();
    if (seeded && pointers && reserved + STK_INDEX < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + (reserved + STK_INDEX) * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == STK_SLOT) {
            if (row != stk_label_widget || stk_dirty) { slv_bind_text(row, STK_SLOT); stk_label_widget = row; }
            nrs_style(row, STK_SLOT);
        }
    }
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(STK_COLOR, theme);
    uint32_t on = z7_stk_on & 1u;
    slv_image(slv_widget(pool, STK_INDEX, 0), on ? 0xd2u : 0xd1u);
    uint32_t prefix = slv_widget(pool, STK_INDEX, 3);
    if (!prefix || !ram(prefix, 0x68)) { stk_dirty = 0; return; }
    if (code && (prefix != stk_code_widget || stk_dirty || W(prefix + 12) != 2 || W(prefix + 8) != STK_CODE_SLOT)) {
        slv_bind_text(prefix, STK_CODE_SLOT); stk_code_widget = prefix;
    }
    stk_code_style(prefix);
    W(prefix + 0x38) = color;
    stk_dirty = 0;
}
static void stk_enter(void) { stk_seed(); stk_seed_code(); stk_label_widget = 0; stk_code_widget = 0; stk_dirty = 1; }
static uint32_t stk_toggle(void)
{
    slv_unpress();   /* Nikon's pressed look landed on the group's native row */
    __atomic_store_n(&z7_stk_on, z7_stk_on ? 0u : 1u, __ATOMIC_RELEASE); ++z7_stk_toggles;
    if (W(SLV_OBJECT + 40) == (uint32_t)(uintptr_t)slv_meta && W(SLV_OBJECT + 36)) {
        slv_paint(SLV_OBJECT);
        uint32_t pool = W(SLV_OBJECT + 36);
        slv_dirty_chain(slv_widget(pool, STK_INDEX, 0));
        slv_dirty_chain(slv_widget(pool, STK_INDEX, 3));
        if (SLV_H(pool + 4) + STK_INDEX < SLV_H(pool) && ram(W(pool + 8), SLV_H(pool) * 4u))
            slv_dirty_chain(W(W(pool + 8) + (SLV_H(pool + 4) + STK_INDEX) * 4u));
        uint32_t component = W(SLV_OBJECT + 12);
        if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
        F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
    }
    return 0;
}
/* a13's record (group a), label from slot STK_SLOT, d9's events with OK
 * toggling a16. Call after slv_events is built. */
static uint32_t stk_prepare(const uint32_t *c)
{
    if (c[12 * 7 + 6] != STK_GROUP_ID || c[13 * 7 + 6] != STK_NEXT_ID) return 24;
    if (W(SLV_LABELS + STK_SLOT * 12u) || W(SLV_LABELS + STK_CODE_SLOT * 12u)) return 25;
    for (uint32_t i = 0; i < SLV_EVENTS; ++i) for (uint32_t j = 0; j < 4; ++j) {
        uint32_t v = slv_events[i][j];
        stk_events[i][j] = j == 1 && v == (uint32_t)(uintptr_t)slv_toggle ? (uint32_t)(uintptr_t)stk_toggle : v;
    }
    for (uint32_t j = 0; j < 7; ++j) slv_controls[STK_INDEX][j] = c[12 * 7 + j];
    slv_controls[STK_INDEX][0] = STK_SLOT; slv_controls[STK_INDEX][1] = 0xffff; slv_controls[STK_INDEX][2] = 0xffff;
    slv_controls[STK_INDEX][4] = 0x1a01; slv_controls[STK_INDEX][5] = 0; slv_controls[STK_INDEX][6] = STK_GROUP_ID;
    slv_maps[STK_INDEX] = (uint32_t)(uintptr_t)stk_events;
    return 0;
}
