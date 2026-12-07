/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * RAW movie recording as a row of Nikon's Movie shooting menu (page 0x0D2),
 * right after "Movie file type", the setting where Nikon's newer bodies pick
 * RAW video. OK toggles OFF/ON with Nikon's value images. ON lets the RAW
 * recorder (raw_probe.h, Z7_RAW_REC) write A:\Z7RF files for the clips that
 * start while it is ON; OFF, the default, leaves every clip to Nikon alone
 * and writes no RAW or crop file. The value is saved as the marker file
 * A:\Z7RAW.ON (present = ON) by the RAW worker while the card is free
 * (raw_probe.h, z7_rvm_sync).
 * Built from copies of Nikon's list: 27 rows become 28. Nikon's paint and its
 * sub-page table (0x10663B4C, used by callback 3) find rows by control id, so
 * an inserted row with an id of its own moves nothing they draw. If any table
 * differs from stock C 3.80, nothing is published, the list stays Nikon's and
 * RAW recording stays off. Known limits: My Menu and Recent settings can't
 * list it, and Reset movie shooting menu leaves it alone.
 */
#ifndef Z7_STARLIGHT
#error "RAW movie recording uses Starlight's row helpers (starlight_menu.h)"
#endif
#include "nikon_row_style.h"
#define RVM_OBJECT (0xa1833548u + 0xd2u * 44u)
#define RVM_NATIVE 27u
#define RVM_ROWS 28u
#define RVM_INDEX 6u          /* after Movie file type (stock row 5); ISO sensitivity settings moves to 7 */
#define RVM_TEMPLATE 13u      /* Diffraction compensation (id 0x182c): Nikon's OFF/ON row */
#define RVM_SLOT 50u
#define RVM_ID 0x7c02u        /* own control id: no Nikon table names it */
#define RVM_EVENTS 64u
static uint32_t rvm_meta[7], rvm_callbacks[10], rvm_controls[RVM_ROWS][7], rvm_maps[RVM_ROWS];
static uint32_t rvm_events[RVM_EVENTS][4];
static uint32_t rvm_label_widget, rvm_dirty;
volatile uint32_t z7_rvm_on, z7_rvm_toggles, z7_rvm_paints;
volatile uint32_t z7_rvm_menu = 0xffffffffu;   /* 0 once the row is published */
static const char rvm_label[] = "RAW movie recording";
static uint32_t rvm_seed(void)
{
    uint32_t record = SLV_LABELS + RVM_SLOT * 12u, buffer = W(record + 4), length = sizeof(rvm_label) - 1u;
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t same = W(record) == length && W(record + 8) == NRS_FONT;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)rvm_label[j]) { same = 0; break; }
    if (!same) { F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(rvm_label, RVM_SLOT, NRS_FONT); rvm_dirty = 1; }
    return 1;
}
/* The row's index in the list as Nikon's paint finds its own rows. */
static int32_t rvm_index(uint32_t object)
{
    return F(0x10402b97u, int32_t, uint32_t, uint32_t)(object, RVM_ID);
}
/* After Nikon's paint: label in Nikon's row look, OFF/ON value image. */
static uint32_t rvm_paint(uint32_t object)
{
    uint32_t seeded = object == RVM_OBJECT && rvm_seed();
    uint32_t result = F(0x1048f259u, uint32_t, uint32_t)(object);
    if (object != RVM_OBJECT) return result;
    uint32_t pool = W(object + 36);
    int32_t index = rvm_index(object);
    if (!pool || !ram(pool, 16) || index < 0) return result;
    ++z7_rvm_paints;
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8), at = reserved + (uint32_t)index;
    if (seeded && pointers && at < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + at * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == RVM_SLOT) {
            if (row != rvm_label_widget || rvm_dirty) { slv_bind_text(row, RVM_SLOT); rvm_label_widget = row; rvm_dirty = 0; }
            nrs_style(row, RVM_SLOT);
        }
    }
    slv_image(slv_widget(pool, (uint32_t)index, 0), z7_rvm_on & 1u ? 0xd2u : 0xd1u);
    return result;
}
static uint32_t rvm_enter(uint32_t object)
{
    if (object == RVM_OBJECT) { rvm_seed(); rvm_label_widget = 0; rvm_dirty = 1; }
    return F(0x1048f211u, uint32_t, uint32_t)(object);
}
/* OK on the row: flip the value and repaint it, as Starlight's d9. */
static uint32_t rvm_toggle(void)
{
    z7_rvm_on = !(z7_rvm_on & 1u); ++z7_rvm_toggles;
    uint32_t pool = W(RVM_OBJECT + 36);
    if (W(RVM_OBJECT + 40) == (uint32_t)(uintptr_t)rvm_meta && pool && ram(pool, 16)) {
        rvm_paint(RVM_OBJECT);
        int32_t index = rvm_index(RVM_OBJECT);
        if (index >= 0) {
            uint32_t at = SLV_H(pool + 4) + (uint32_t)index;
            slv_dirty_chain(slv_widget(pool, (uint32_t)index, 0));
            if (at < SLV_H(pool) && ram(W(pool + 8), SLV_H(pool) * 4u)) slv_dirty_chain(W(W(pool + 8) + at * 4u));
        }
        uint32_t component = W(RVM_OBJECT + 12);
        if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
        F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
    }
    return 0;
}
static uint32_t rvm_prepare(void)
{
    const uint32_t *o = (const uint32_t *)(uintptr_t)RVM_OBJECT;
    if (o[0] != 0x00d20002u || o[1] != 0xa1833574u || o[3] || o[9] ||
        o[4] != 0x1066c468u || o[10] != 0xa1873248u) return 1;
    const uint32_t *m = (const uint32_t *)(uintptr_t)o[10];
    if (m[0] != 0x1003u || m[3] != 0x11341b40u || m[4] != 0x113630e8u || m[5] != 0x0008001bu) return 2;
    if (!readable(m[3], RVM_NATIVE * 28u) || !readable(m[4], RVM_NATIVE * 4u) || !readable(o[4], 40)) return 3;
    const uint32_t *c = (const uint32_t *)(uintptr_t)m[3], *maps = (const uint32_t *)(uintptr_t)m[4];
    if (c[5 * 7 + 6] != 0x1805u || c[6 * 7 + 6] != 0x1799u || c[RVM_TEMPLATE * 7 + 6] != 0x182cu ||
        (c[RVM_TEMPLATE * 7 + 4] & 0x200u)) return 4;
    for (uint32_t i = 0; i < RVM_NATIVE; ++i) if (c[i * 7 + 6] == RVM_ID) return 4;
    const uint32_t *cb = (const uint32_t *)(uintptr_t)o[4];
    if (cb[0] != 0x1048f211u || cb[4] != 0x1048f259u) return 5;
    if (W(SLV_LABELS + RVM_SLOT * 12u)) return 6;
    /* Event list: Diffraction compensation's, no help event, ends with 0x2F2;
     * OK (0x239, 0x252, 0x25F) toggles instead of opening its page 0x109. */
    uint32_t source = maps[RVM_TEMPLATE], activations = 0, ended = 0;
    for (uint32_t i = 0; i < RVM_EVENTS && !ended; ++i) {
        if (!readable(source + i * 16u, 16u)) return 7;
        for (uint32_t j = 0; j < 4; ++j) rvm_events[i][j] = W(source + i * 16u + j * 4u);
        uint32_t event = rvm_events[i][0];
        if (event == 0x2f2u) { ended = 1; continue; }
        if (event == 0x261u) return 8;
        if (event == 0x239u || event == 0x252u || event == 0x25fu) {
            if (rvm_events[i][1] != 0x10404f89u || rvm_events[i][3] != 0x109u) return 9;
            rvm_events[i][1] = (uint32_t)(uintptr_t)rvm_toggle; rvm_events[i][3] = 0x3a0u; ++activations;
        }
    }
    if (activations != 3 || !ended) return 10;
    for (uint32_t i = 0, k = 0; i < RVM_ROWS; ++i) {
        if (i == RVM_INDEX) continue;
        for (uint32_t j = 0; j < 7; ++j) rvm_controls[i][j] = c[k * 7 + j];
        rvm_maps[i] = maps[k++];
    }
    /* Diffraction compensation's record plus 0x200: label from slot 50.
     * Minus 0x1000: with it, OK first runs Nikon's pressed colours
     * (0x10405A92), which a Movie row only undoes by leaving for its page;
     * a row that stays would keep a dark bar. The flag gates nothing else
     * (its two tests, 0x1048B50C and 0x1050CAF4, both skip only that call). */
    for (uint32_t j = 0; j < 7; ++j) rvm_controls[RVM_INDEX][j] = c[RVM_TEMPLATE * 7 + j];
    rvm_controls[RVM_INDEX][0] = RVM_SLOT; rvm_controls[RVM_INDEX][1] = 0xffff; rvm_controls[RVM_INDEX][2] = 0xffff;
    rvm_controls[RVM_INDEX][4] = (rvm_controls[RVM_INDEX][4] | 0x200u) & ~0x1000u;
    rvm_controls[RVM_INDEX][5] = 0xd1u; rvm_controls[RVM_INDEX][6] = RVM_ID;
    rvm_maps[RVM_INDEX] = (uint32_t)(uintptr_t)rvm_events;
    for (uint32_t i = 0; i < 7; ++i) rvm_meta[i] = m[i];
    for (uint32_t i = 0; i < 10; ++i) rvm_callbacks[i] = cb[i];
    rvm_meta[3] = (uint32_t)(uintptr_t)rvm_controls;
    rvm_meta[4] = (uint32_t)(uintptr_t)rvm_maps;
    rvm_meta[5] = 0x00080000u | RVM_ROWS;
    rvm_callbacks[0] = (uint32_t)(uintptr_t)rvm_enter;
    rvm_callbacks[4] = (uint32_t)(uintptr_t)rvm_paint;
    return 0;
}
/* Runs in z7_main with the other menu publications and cannot fail the
 * module. A mismatch leaves the page Nikon's and RAW recording off
 * (raw_probe.h checks z7_rvm_menu). */
static void z7_rvm_publish(void)
{
    uint32_t status = rvm_prepare();
    z7_rvm_menu = status;
    if (status) return;
    W(RVM_OBJECT + 40) = (uint32_t)(uintptr_t)rvm_meta;
    __asm__ volatile("dmb sy" ::: "memory");
    W(RVM_OBJECT + 16) = (uint32_t)(uintptr_t)rvm_callbacks;
}
