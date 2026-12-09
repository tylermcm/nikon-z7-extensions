/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 menu binding.
 * Wide-area AF detection as Custom Setting a15, appended to group a
 * (Autofocus) right after a14 Trap focus, the way firmware updates add items.
 * WonderLantern/wonder-lantern-z7 (MIT, commit 2f61604) has it as their a14;
 * ours is a15 because a14 is Trap focus. OK toggles OFF/ON with Nikon's
 * value images; the value is z7_wad_on (wide_af_detect.h), saved in
 * A:\Z7WAD.DAT by the worker, OFF by default.
 * The row lives in Starlight's copy of Nikon's list (starlight_menu.h), like
 * a14: index 14, so b1..d8 move down one more and d9 is row 30 (SLV_INDEX
 * counts a15). Same checks as Starlight: any table that differs from stock
 * C 3.80 leaves the whole list Nikon's, and a15 then stays OFF whatever the
 * card file says. Known limits as for a14: My Menu and Recent settings can't
 * list it, and Reset custom settings leaves it alone.
 * Code: C 3.80's image table has "a14" (0xB2E, 0xB2F) but no "a15" image,
 * and Z7APP.BIN ships no Nikon art, so the code column shows the text "a15"
 * from label slot WAD_CODE_SLOT in group a's color (an owner choice,
 * notes/WIDE_AREA_AF_DETECTION.md).
 */
#ifndef Z7_STARLIGHT
#error "Wide-area AF detection a15 is published with Starlight's list copy"
#endif
#ifndef Z7_TRAP_A14
#error "Wide-area AF detection a15 sits after Trap focus a14"
#endif
#include "nikon_row_style.h"
#include "wide_af_detect.h"
#define WAD_INDEX 14u
#define WAD_SLOT 51u            /* label slot (claims: a15 51, f8 52, f9 53, f10 54, d13 55/56) */
#define WAD_CODE_SLOT 57u       /* "a15" code text */
#define WAD_GROUP_ID 0x19c1u    /* a13's control id: group lookups resolve to a */
#define WAD_NEXT_ID 0x18b7u     /* b1 */
#define WAD_COLOR 0x1du         /* group a's code color (Nikon's code table 0x10658F00) */
static uint32_t wad_events[SLV_EVENTS][4], wad_label_widget, wad_code_widget, wad_dirty;
volatile uint32_t z7_wad_toggles;
static const char wad_label[] = "Wide-area AF detection";
/* Nikon marks a changed Custom Setting with "*" before its code ("*a14" is
 * image 0xB2F): a15 is changed when ON. */
static const char wad_code_text[] = "*a15";
/* Nikon's code images are condensed: "a14" is 36 px wide (QEMU, x 78-113).
 * "a15" in the label font is 59 px and at the row look's 75% still 50 px, so
 * it runs into the row name; the code text is laid out in the row face at
 * WAD_CODE_WIDTH instead, the way nrs_style builds the label's layout. */
#define WAD_CODE_WIDTH 0x36u   /* 54% */
/* The code text changes with the value ("a15"/"*a15"), and Nikon rebuilds a
 * re-registered text's layout at draw time from the record's font: label
 * and code therefore name fonts of the module's own (descriptors in module
 * memory, as nrs_font and d14-d17's codes), never stock entry 94 (wide). */
static uint8_t wad_code_desc[32];
static uint32_t wad_code_font(void)
{
    uint32_t copies = W(NRS_FONT_TABLE);
    if (copies != NRS_FONT_COPIES) return NRS_FONT;
    uint32_t at = (uint32_t)(uintptr_t)wad_code_desc;
    at += (copies - at) & 15u;
    for (uint32_t i = 0; i < 16; ++i) B(at + i) = 0;
    B(at) = NRS_FACE; B(at + 1) = 0x24u; B(at + 2) = WAD_CODE_WIDTH;
    return (at - copies) >> 4;
}
static uint32_t wad_seed_slot(const char *text, uint32_t length, uint32_t slot, uint32_t font)
{
    uint32_t record = SLV_LABELS + slot * 12u, buffer = W(record + 4);
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t same = W(record) == length && W(record + 8) == font;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)text[j]) { same = 0; break; }
    if (!same) {
        F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(text, slot, NRS_FONT);
        W(record + 8) = font; wad_dirty = 1;
    }
    return 1;
}
static uint32_t wad_seed(void) { return wad_seed_slot(wad_label, sizeof(wad_label) - 1u, WAD_SLOT, nrs_font()); }
static uint32_t wad_seed_code(void)
{
    uint32_t on = z7_wad_on & 1u;
    return wad_seed_slot(wad_code_text + !on, sizeof(wad_code_text) - 1u - !on, WAD_CODE_SLOT, wad_code_font());
}
static void wad_code_style(uint32_t widget)
{
    uint32_t copy = NRS_FONT_COPIES + NRS_FONT * 16u;
    if (!widget || !ram(widget, 0x68) || W(NRS_FONT_TABLE) != NRS_FONT_COPIES ||
        W(widget + 12) != 2 || W(widget + 8) != WAD_CODE_SLOT) return;
    uint32_t layout = W(widget + 0x60);
    if (layout && ram(layout, 0xf4) && W(layout) == widget &&
        B(layout + 0x19) == NRS_FACE && B(layout + 0x12) == WAD_CODE_WIDTH) return;
    if (B(copy) != 0x14u || B(copy + 1) != 0x24u || B(copy + 2) != 0x64u) return;   /* entry 94 as stock */
    uint32_t keep = W(copy);
    B(copy) = NRS_FACE; B(copy + 2) = WAD_CODE_WIDTH;
    F(0x10487501u, uint32_t, uint32_t)(widget);
    W(copy) = keep;
    W(widget + 0x44) = 1;
}
/* After Nikon's paint, as for a14: label in Nikon's row look, OFF/ON value
 * image, and the code text in group a's color. */
static void wad_paint(uint32_t object, uint32_t pool)
{
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    uint32_t seeded = wad_seed(), code = wad_seed_code();
    if (seeded && pointers && reserved + WAD_INDEX < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + (reserved + WAD_INDEX) * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == WAD_SLOT) {
            if (row != wad_label_widget || wad_dirty) { slv_bind_text(row, WAD_SLOT); wad_label_widget = row; }
            nrs_style(row, WAD_SLOT);
        }
    }
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(WAD_COLOR, theme);
    uint32_t on = z7_wad_on & 1u;
    slv_image(slv_widget(pool, WAD_INDEX, 0), on ? 0xd2u : 0xd1u);
    uint32_t prefix = slv_widget(pool, WAD_INDEX, 3);
    if (!prefix || !ram(prefix, 0x68)) { wad_dirty = 0; return; }
    if (code && (prefix != wad_code_widget || wad_dirty || W(prefix + 12) != 2 || W(prefix + 8) != WAD_CODE_SLOT)) {
        slv_bind_text(prefix, WAD_CODE_SLOT); wad_code_widget = prefix;
    }
    wad_code_style(prefix);
    W(prefix + 0x38) = color;
    wad_dirty = 0;
}
static void wad_enter(void) { wad_seed(); wad_seed_code(); wad_label_widget = 0; wad_code_widget = 0; wad_dirty = 1; }
static uint32_t wad_toggle(void)
{
    slv_unpress();   /* Nikon's pressed look landed on the group's native row */
    __atomic_store_n(&z7_wad_on, z7_wad_on ? 0u : 1u, __ATOMIC_RELEASE); ++z7_wad_toggles;
    z7_wad_apply();
    if (W(SLV_OBJECT + 40) == (uint32_t)(uintptr_t)slv_meta && W(SLV_OBJECT + 36)) {
        slv_paint(SLV_OBJECT);
        uint32_t pool = W(SLV_OBJECT + 36);
        slv_dirty_chain(slv_widget(pool, WAD_INDEX, 0));
        slv_dirty_chain(slv_widget(pool, WAD_INDEX, 3));
        if (SLV_H(pool + 4) + WAD_INDEX < SLV_H(pool) && ram(W(pool + 8), SLV_H(pool) * 4u))
            slv_dirty_chain(W(W(pool + 8) + (SLV_H(pool + 4) + WAD_INDEX) * 4u));
        uint32_t component = W(SLV_OBJECT + 12);
        if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
        F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
    }
    return 0;
}
/* a13's record (group a), label from slot WAD_SLOT, d9's events with OK
 * toggling a15. Call after slv_events is built. */
static uint32_t wad_prepare(const uint32_t *c)
{
    if (c[12 * 7 + 6] != WAD_GROUP_ID || c[13 * 7 + 6] != WAD_NEXT_ID) return 20;
    if (W(SLV_LABELS + WAD_SLOT * 12u) || W(SLV_LABELS + WAD_CODE_SLOT * 12u)) return 21;
    for (uint32_t i = 0; i < SLV_EVENTS; ++i) for (uint32_t j = 0; j < 4; ++j) {
        uint32_t v = slv_events[i][j];
        wad_events[i][j] = j == 1 && v == (uint32_t)(uintptr_t)slv_toggle ? (uint32_t)(uintptr_t)wad_toggle : v;
    }
    for (uint32_t j = 0; j < 7; ++j) slv_controls[WAD_INDEX][j] = c[12 * 7 + j];
    slv_controls[WAD_INDEX][0] = WAD_SLOT; slv_controls[WAD_INDEX][1] = 0xffff; slv_controls[WAD_INDEX][2] = 0xffff;
    slv_controls[WAD_INDEX][4] = 0x1a01; slv_controls[WAD_INDEX][5] = 0; slv_controls[WAD_INDEX][6] = WAD_GROUP_ID;
    slv_maps[WAD_INDEX] = (uint32_t)(uintptr_t)wad_events;
    return 0;
}
