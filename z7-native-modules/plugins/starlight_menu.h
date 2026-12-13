/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * Starlight view (photo Lv) as Custom Setting d9, right after d8 "Apply
 * settings to live view", the spot Nikon's newer bodies use. Nikon's d9..d11
 * (Framing grid, Peaking highlights, View all in continuous mode) show as
 * d10..d12 in the list and on their own pages. OK toggles OFF/ON with Nikon's
 * value images; the value is z7_slv_on (lv_boost.h), saved by the worker.
 * Built from copies of Nikon's list (page 0x127): 51 rows become 52. If any
 * table differs from stock C 3.80, nothing is published and the list stays
 * Nikon's. Known limits: My Menu and Recent settings keep Nikon's old codes,
 * and Reset custom settings leaves this value alone.
 */
#define SLV_OBJECT 0xa18367fcu
#define SLV_NATIVE 51u
#ifdef Z7_ISO_DOUBLE_PRESS
#define SLV_ISO_ROWS 1u   /* Auto ISO double-press f8 (iso_double_press_menu.h) */
#else
#define SLV_ISO_ROWS 0u
#endif
#ifdef Z7_SUBSELECTOR_NAV
#define SLV_SSN_ROWS 1u   /* Sub-selector navigation f10 (subselector_nav_menu.h) */
#else
#define SLV_SSN_ROWS 0u
#endif
#ifdef Z7_FOCAL_DISPLAY
#define SLV_FOCAL_ROWS 1u   /* Focal length display d13 (focal_display_menu.h) */
#else
#define SLV_FOCAL_ROWS 0u
#endif
#ifdef Z7_AF_ON_FUNCTION
#define SLV_AFO_ROWS 1u   /* Custom AF-ON function f9 (af_on_function_menu.h) */
#else
#define SLV_AFO_ROWS 0u
#endif
#ifdef Z7_WIDE_AF_DETECT
#define SLV_WAD_ROWS 1u   /* a15 Wide-area AF detection (wide_af_detect_menu.h), above d9 */
#else
#define SLV_WAD_ROWS 0u
#endif
#ifdef Z7_SUBJECT_TRACK
#define SLV_STK_ROWS 1u   /* a16 Subject tracking (subject_track_menu.h), above d9 */
#else
#define SLV_STK_ROWS 0u
#endif
#ifdef Z7_COMP_REF_ROW
#define SLV_CRM_ROWS 1u   /* d18 Composition reference (comp_ref_menu.h), after d17 */
#else
#define SLV_CRM_ROWS 0u
#endif
#ifdef Z7_NATIVE_PLACEMENT
#ifdef Z7_PHOTO_HIGHLIGHTS
#define SLV_NDM_ROWS 6u
#else
#define SLV_NDM_ROWS 4u   /* d14-d17 display settings after d13 (native_display_menu.h) */
#endif
#else
#define SLV_NDM_ROWS 0u
#endif
#ifdef Z7_TRAP_A14
#define SLV_ROWS (53u + SLV_SSN_ROWS + SLV_FOCAL_ROWS + SLV_AFO_ROWS + SLV_WAD_ROWS + SLV_STK_ROWS + SLV_ISO_ROWS + SLV_NDM_ROWS + SLV_CRM_ROWS)
#define SLV_INDEX (29u + SLV_WAD_ROWS + SLV_STK_ROWS)   /* Trap focus a14 (trap_focus_menu.h), a15 and a16 sit above d9 */
#else
#define SLV_ROWS (52u + SLV_SSN_ROWS + SLV_FOCAL_ROWS + SLV_AFO_ROWS + SLV_WAD_ROWS + SLV_STK_ROWS + SLV_ISO_ROWS + SLV_NDM_ROWS + SLV_CRM_ROWS)
#define SLV_INDEX 28u
#endif
/* Group f module rows follow Nikon's f7 (native row 44) in this order:
 * f8 Auto ISO double-press, f9 Custom AF-ON function, f10 Sub-selector
 * navigation. Each sits one row lower for every module row above it: d9
 * always, then a14, a15, a16, d13, d14-d17 and d18 when they are built in. */
#ifdef Z7_TRAP_A14
#define SLV_A14_ROWS 1u
#else
#define SLV_A14_ROWS 0u
#endif
#define SLV_F_ROWS_ABOVE (1u + SLV_A14_ROWS + SLV_WAD_ROWS + SLV_STK_ROWS + SLV_FOCAL_ROWS + SLV_NDM_ROWS + SLV_CRM_ROWS)
#define SLV_F8_INDEX (45u + SLV_F_ROWS_ABOVE)
#ifdef Z7_AF_ON_FUNCTION
#define AFO_INDEX (SLV_F8_INDEX + SLV_ISO_ROWS)
#endif
#define SLV_SLOT 48u
#define SLV_GROUP_ID 0x1a67u   /* d8's control id: group lookups resolve to d */
#define SLV_EVENTS 40u
#define SLV_LABELS 0xa2019e78u
#define SLV_H(a) (*(volatile uint16_t *)(uintptr_t)(a))
#ifndef SLV_FONT
/* Label slots take a font from Nikon's table (0xA182158C). Entry 94 (face 20,
 * 36 px, proportional) is the fallback look. Nikon's rows are resource
 * strings drawn in face 16 at 75% width, which no table entry has, so
 * slv_style_row() builds the d9 text layout with those two values. */
#define SLV_FONT 94u
#endif
#define SLV_FACE 0x10u           /* Nikon's menu-row face (QEMU capture, Dec 4) */
#define SLV_WIDTH 0x4bu          /* and its 75% width */
#define SLV_FONT_COPIES 0xa201ac88u   /* active descriptor copies, 16 B per font */
#define SLV_FONT_TABLE 0xa1f13400u    /* GUI's pointer to those copies */

static uint32_t slv_meta[7], slv_callbacks[10], slv_controls[SLV_ROWS][7], slv_maps[SLV_ROWS];
static uint32_t slv_events[SLV_EVENTS][4];
static uint32_t slv_label_widget, slv_dirty, slv_styled;
volatile uint32_t z7_slv_paints, z7_slv_toggles, z7_slv_styles;   /* z7_slv_menu: lv_boost.h */
static const char slv_label[] = "Starlight view (photo Lv)";
/* Nikon's paint picks each dN prefix image by control id. Shift the later d
 * rows by one code: {id, plain, starred, new plain, new starred}. */
static const uint16_t slv_remap[3][5] = {
    {0x1900, 0x75d, 0x79f, 0x75e, 0x7a0},   /* Framing grid: d9 -> d10 */
    {0x1b08, 0x75e, 0x7a0, 0xecc, 0xed0},   /* Peaking highlights: d10 -> d11 */
    {0x19cd, 0xecc, 0xed0, 0xecd, 0xed1},   /* View all in continuous mode: d11 -> d12 */
};
/* Page headers show their code image from layout word 8 (meta[2]). Peaking
 * and View all get renumbered copies; Framing grid's page is the module's
 * grid page, so its own metadata[2] gets the copy. */
static const uint32_t slv_sub[2][4] = {
    {0x154u, 0xa1871e20u, 0x75eu, 0xeccu},
    {0x157u, 0xa1871e68u, 0xeccu, 0xecdu},
};
static uint32_t slv_sub_meta[2][7], slv_sub_layout[3][32];

static uint32_t slv_seed(void)
{
    uint32_t record = SLV_LABELS + SLV_SLOT * 12u, buffer = W(record + 4), length = sizeof(slv_label) - 1u;
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t same = W(record) == length && W(record + 8) == SLV_FONT;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)slv_label[j]) { same = 0; break; }
    if (!same) { F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(slv_label, SLV_SLOT, SLV_FONT); slv_dirty = 1; }
    return 1;
}
static void slv_bind_text(uint32_t object, uint32_t label)
{
    if (!object) return;
    if (W(object + 12) != 2) F(0x103fb341u, uint32_t, uint32_t, uint32_t, uint32_t)(object, 0, 0);
    F(0x103fb341u, uint32_t, uint32_t, uint32_t, uint32_t)(object, label, 2);
    F(0x104e983bu, void, uint32_t)(object); W(object + 0x44) = 1;
}
/* Give the d9 text the layout Nikon's own rows get: build it through Nikon's
 * layout builder (0x10487500) while font SLV_FONT's active copy holds face 16
 * and 75% width, then put the copy back, so no other label changes. The
 * widget keeps the layout (widget + 0x60) until its text changes; the paint
 * hook rebuilds it if Nikon has replaced it. */
static uint32_t slv_row_styled(uint32_t row)
{
    uint32_t layout = W(row + 0x60);
    return layout && layout == slv_styled && ram(layout, 0xf4) && W(layout) == row &&
           B(layout + 0x19) == SLV_FACE && B(layout + 0x12) == SLV_WIDTH;
}
static void slv_style_row(uint32_t row)
{
    uint32_t copy = SLV_FONT_COPIES + SLV_FONT * 16u;
    if (W(SLV_FONT_TABLE) != SLV_FONT_COPIES || W(row + 12) != 2 || W(row + 8) != SLV_SLOT) return;
    if (B(copy) != 0x14u || B(copy + 1) != 0x24u || B(copy + 2) != 0x64u) return;   /* entry 94 as stock */
    uint32_t keep = W(copy);
    B(copy) = SLV_FACE; B(copy + 2) = SLV_WIDTH;
    F(0x10487501u, uint32_t, uint32_t)(row);
    W(copy) = keep;
    slv_styled = W(row + 0x60); ++z7_slv_styles;
    W(row + 0x44) = 1;
}
/* An existing widget only; never allocate one from a paint callback. */
static uint32_t slv_widget(uint32_t pool, uint32_t row, uint32_t column)
{
    if (!F(0x103fcf3bu, uint32_t, uint32_t, uint32_t, uint32_t)(pool, row, column)) return 0;
    return F(0x103fcf5du, uint32_t, uint32_t, uint32_t, uint32_t)(pool, row, column);
}
static void slv_image(uint32_t widget, uint32_t id)
{
    if (widget && W(widget + 12) != 2 && W(widget + 8) != id) F(0x103fb345u, void, uint32_t, uint32_t)(widget, id);
}
#ifdef Z7_TRAP_A14
static void tfa_paint(uint32_t object, uint32_t pool);
static void tfa_enter(void);
#endif
#ifdef Z7_ISO_DOUBLE_PRESS
static void iso_paint(uint32_t object, uint32_t pool);
static void iso_enter(void);
#endif
#ifdef Z7_SUBSELECTOR_NAV
static void ssn_paint(uint32_t object, uint32_t pool);
static void ssn_enter(void);
#endif
#ifdef Z7_FOCAL_DISPLAY
static void fdm_paint(uint32_t object, uint32_t pool);
static void fdm_enter(void);
#endif
#ifdef Z7_AF_ON_FUNCTION
static void afo_paint(uint32_t object, uint32_t pool);
static void afo_enter(void);
#endif
#ifdef Z7_WIDE_AF_DETECT
static void wad_paint(uint32_t object, uint32_t pool);
static void wad_enter(void);
#endif
#ifdef Z7_SUBJECT_TRACK
static void stk_paint(uint32_t object, uint32_t pool);
static void stk_enter(void);
#endif
#ifdef Z7_NATIVE_PLACEMENT
static void ndm_paint(uint32_t object, uint32_t pool);
static void ndm_enter(void);
#endif
#ifdef Z7_COMP_REF_ROW
static void crm_paint(uint32_t object, uint32_t pool);
static void crm_enter(void);
#endif
/* Native rows that take Nikon's pressed look for the module's rows (slv_unpress). */
#define SLV_LOOK_ROWS 4u
#define SLV_LOOK_WIDGETS 4u
static const uint16_t slv_look_id[SLV_LOOK_ROWS] = {0x19c1u /* a13 */, 0x1a67u /* d8 */, 0x19cdu /* d12 */, 0x1979u /* f7 */};
static const uint8_t slv_look_at[6] = {0x34, 0x38, 0x3c, 0x40, 0xac, 0xb0};
static uint32_t slv_look_widget[SLV_LOOK_ROWS][SLV_LOOK_WIDGETS], slv_look[SLV_LOOK_ROWS][SLV_LOOK_WIDGETS][6];
volatile uint32_t z7_slv_unpressed;   /* native rows put back after OK on a module row */
static void slv_look_keep(uint32_t pool);
static uint32_t slv_paint(uint32_t object)
{
    uint32_t pool = object == SLV_OBJECT ? W(object + 36) : 0;
    uint32_t seeded = object == SLV_OBJECT && slv_seed();
    uint32_t result = F(0x104ecf15u, uint32_t, uint32_t)(object);
    if (object != SLV_OBJECT || !pool || W(object + 36) != pool || !ram(pool, 16)) return result;
    ++z7_slv_paints;
    slv_look_keep(pool);
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    if (seeded && pointers && reserved + SLV_INDEX < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + (reserved + SLV_INDEX) * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == SLV_SLOT) {
            if (row != slv_label_widget || slv_dirty) { slv_bind_text(row, SLV_SLOT); slv_label_widget = row; slv_dirty = 0; }
            if (!slv_row_styled(row)) slv_style_row(row);
        }
    }
    /* Same color rule as Nikon's paint: group d is 0x20. */
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(0x20, theme);
    uint32_t on = z7_slv_on & 1u;
    slv_image(slv_widget(pool, SLV_INDEX, 0), on ? 0xd2u : 0xd1u);
    uint32_t prefix = slv_widget(pool, SLV_INDEX, 3);
    if (prefix) { slv_image(prefix, on ? 0x79fu : 0x75du); W(prefix + 0x38) = color; }
    for (uint32_t k = 0; k < 3; ++k) {
        int32_t index = F(0x10402b97u, int32_t, uint32_t, uint32_t)(object, slv_remap[k][0]);
        if (index < 0) continue;
        uint32_t widget = slv_widget(pool, (uint32_t)index, 3);
        if (!widget || W(widget + 12) == 2) continue;
        uint32_t now = W(widget + 8);
        if (now == slv_remap[k][1]) slv_image(widget, slv_remap[k][3]);
        else if (now == slv_remap[k][2]) slv_image(widget, slv_remap[k][4]);
    }
#ifdef Z7_TRAP_A14
    tfa_paint(object, pool);
#endif
#ifdef Z7_ISO_DOUBLE_PRESS
    iso_paint(object, pool);
#endif
#ifdef Z7_SUBSELECTOR_NAV
    ssn_paint(object, pool);
#endif
#ifdef Z7_FOCAL_DISPLAY
    fdm_paint(object, pool);
#endif
#ifdef Z7_AF_ON_FUNCTION
    afo_paint(object, pool);
#endif
#ifdef Z7_WIDE_AF_DETECT
    wad_paint(object, pool);
#endif
#ifdef Z7_SUBJECT_TRACK
    stk_paint(object, pool);
#endif
#ifdef Z7_NATIVE_PLACEMENT
    ndm_paint(object, pool);
#endif
#ifdef Z7_COMP_REF_ROW
    crm_paint(object, pool);
#endif
    return result;
}
static uint32_t slv_enter(uint32_t object)
{
    if (object == SLV_OBJECT) {
        slv_seed(); slv_label_widget = 0; slv_dirty = 1;
        for (uint32_t k = 0; k < SLV_LOOK_ROWS; ++k)
            for (uint32_t i = 0; i < SLV_LOOK_WIDGETS; ++i) slv_look_widget[k][i] = 0;   /* new list: keep again */
    }
#ifdef Z7_TRAP_A14
    if (object == SLV_OBJECT) tfa_enter();
#endif
#ifdef Z7_ISO_DOUBLE_PRESS
    if (object == SLV_OBJECT) iso_enter();
#endif
#ifdef Z7_SUBSELECTOR_NAV
    if (object == SLV_OBJECT) ssn_enter();
#endif
#ifdef Z7_FOCAL_DISPLAY
    if (object == SLV_OBJECT) fdm_enter();
#endif
#ifdef Z7_AF_ON_FUNCTION
    if (object == SLV_OBJECT) afo_enter();
#endif
#ifdef Z7_WIDE_AF_DETECT
    if (object == SLV_OBJECT) wad_enter();
#endif
#ifdef Z7_SUBJECT_TRACK
    if (object == SLV_OBJECT) stk_enter();
#endif
#ifdef Z7_NATIVE_PLACEMENT
    if (object == SLV_OBJECT) ndm_enter();
#endif
#ifdef Z7_COMP_REF_ROW
    if (object == SLV_OBJECT) crm_enter();
#endif
    return F(0x104eca65u, uint32_t, uint32_t)(object);
}
static void slv_dirty_chain(uint32_t widget)
{
    for (uint32_t i = 0; i < 6 && widget && ram(widget, 0x4c); ++i) { W(widget + 0x44) = 1; widget = W(widget + 0x48); }
}
/* OK on a list row: before the row's handler runs, Nikon's dispatcher
 * (0x1048B50C) finds the row by its control id and gives it a pressed look
 * for 50 ms (0x10405A92): new colors for its label, value, column 1 and code
 * widgets. A Custom Settings row then opens its page and the list is built
 * again, so Nikon never undoes the look in this list. The module's rows carry
 * their group's last native control id (a13, d8, d12, f7) so Nikon's group
 * lookups resolve, so the look lands on that native row and stayed (its code
 * drew blank until the menu was left). Keep those rows' colors as the list
 * paints (again whenever their widgets change) and put them back when a
 * module row's action runs. Label: fill and text pairs plus 0xAC/0xB0;
 * columns: the two pairs. QEMU- and camera-checked on d12 (d13, Dec 8). */
static void slv_look_find(uint32_t pool, uint32_t k, uint32_t *w)
{
    uint32_t row = UINT32_MAX;
    for (uint32_t i = 0; i < SLV_ROWS; ++i) if (slv_controls[i][6] == slv_look_id[k]) { row = i; break; }
    for (uint32_t i = 0; i < SLV_LOOK_WIDGETS; ++i) w[i] = 0;
    if (row == UINT32_MAX) return;
    const uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    if (pointers && reserved + row < count && ram(pointers, count * 4u)) {
        uint32_t label = W(pointers + (reserved + row) * 4u);
        if (label && ram(label, 0xb4)) w[0] = label;
    }
    for (uint32_t i = 1; i < SLV_LOOK_WIDGETS; ++i) {
        uint32_t widget = slv_widget(pool, row, i == 3u ? 3u : i - 1u);
        w[i] = widget && ram(widget, 0x68) ? widget : 0;
    }
}
static void slv_look_keep(uint32_t pool)
{
    for (uint32_t k = 0; k < SLV_LOOK_ROWS; ++k) {
        uint32_t w[SLV_LOOK_WIDGETS];
        slv_look_find(pool, k, w);
        for (uint32_t i = 0; i < SLV_LOOK_WIDGETS; ++i) {
            if (w[i] == slv_look_widget[k][i]) continue;
            slv_look_widget[k][i] = w[i];
            for (uint32_t n = 0; w[i] && n < (i ? 4u : 6u); ++n) slv_look[k][i][n] = W(w[i] + slv_look_at[n]);
        }
    }
}
static void slv_unpress(void)
{
    if (W(SLV_OBJECT + 40) != (uint32_t)(uintptr_t)slv_meta || !W(SLV_OBJECT + 36)) return;
    uint32_t pool = W(SLV_OBJECT + 36);
    for (uint32_t k = 0; k < SLV_LOOK_ROWS; ++k) {
        uint32_t w[SLV_LOOK_WIDGETS];
        slv_look_find(pool, k, w);
        for (uint32_t i = 0; i < SLV_LOOK_WIDGETS; ++i) {
            if (!w[i] || w[i] != slv_look_widget[k][i]) continue;
            uint32_t changed = 0;
            for (uint32_t n = 0; n < (i ? 4u : 6u); ++n)
                if (W(w[i] + slv_look_at[n]) != slv_look[k][i][n]) { W(w[i] + slv_look_at[n]) = slv_look[k][i][n]; changed = 1; }
            if (changed) { slv_dirty_chain(w[i]); ++z7_slv_unpressed; }
        }
    }
}
static uint32_t slv_toggle(void)
{
    slv_unpress();   /* d9's look landed on d8 */
    z7_slv_on ^= 1u; ++z7_slv_toggles;
    if (W(SLV_OBJECT + 40) == (uint32_t)(uintptr_t)slv_meta && W(SLV_OBJECT + 36)) {
        slv_paint(SLV_OBJECT);
        uint32_t pool = W(SLV_OBJECT + 36);
        slv_dirty_chain(slv_widget(pool, SLV_INDEX, 0));
        slv_dirty_chain(slv_widget(pool, SLV_INDEX, 3));
        if (SLV_H(pool + 4) + SLV_INDEX < SLV_H(pool) && ram(W(pool + 8), SLV_H(pool) * 4u))
            slv_dirty_chain(W(W(pool + 8) + (SLV_H(pool + 4) + SLV_INDEX) * 4u));
        /* Paint the changed component, then Nikon's refresh request. */
        uint32_t component = W(SLV_OBJECT + 12);
        if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
        F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
    }
    return 0;
}
#ifdef Z7_TRAP_A14
#include "trap_focus_menu.h"
#endif
#ifdef Z7_ISO_DOUBLE_PRESS
#include "iso_double_press_menu.h"
#endif
#ifdef Z7_SUBSELECTOR_NAV
#include "subselector_nav_menu.h"
#endif
#ifdef Z7_FOCAL_DISPLAY
#include "focal_display_menu.h"
#endif
#ifdef Z7_AF_ON_FUNCTION
#include "af_on_function_menu.h"
#endif
#ifdef Z7_WIDE_AF_DETECT
#include "wide_af_detect_menu.h"
#endif
#ifdef Z7_SUBJECT_TRACK
#include "subject_track_menu.h"
#endif
#ifdef Z7_NATIVE_PLACEMENT
#include "native_display_menu.h"
#endif
#ifdef Z7_COMP_REF_ROW
#include "comp_ref_menu.h"
#endif
static uint32_t slv_layout(uint32_t *layout, uint32_t source, uint32_t from, uint32_t to)
{
    if (!readable(source, 128)) return 0;
    for (uint32_t i = 0; i < 32; ++i) layout[i] = W(source + i * 4u);
    if (layout[8] != from || !layout[0]) return 0;
    layout[8] = to;
    return 1;
}
static uint32_t slv_prepare(void)
{
    const uint32_t *o = (const uint32_t *)(uintptr_t)SLV_OBJECT;
    if (o[0] != 0x01270002u || o[1] != 0xa1833574u || o[3] || o[9] ||
        o[4] != 0x1066cb0cu || o[10] != 0xa18719e8u) return 1;
    const uint32_t *m = (const uint32_t *)(uintptr_t)o[10];
    if (m[0] != 0x1200u || m[3] != 0x112d6ae8u || m[4] != 0x11307af4u || m[5] != 0x00080033u) return 2;
    if (!readable(m[3], SLV_NATIVE * 28u) || !readable(m[4], SLV_NATIVE * 4u) || !readable(o[4], 40)) return 3;
    const uint32_t *c = (const uint32_t *)(uintptr_t)m[3], *maps = (const uint32_t *)(uintptr_t)m[4];
    if (c[27 * 7 + 6] != SLV_GROUP_ID || c[28 * 7 + 6] != 0x1900u || c[29 * 7 + 6] != 0x1b08u ||
        c[30 * 7 + 6] != 0x19cdu || c[31 * 7 + 6] != 0x1904u || c[50 * 7 + 6] != 0x1a6cu) return 4;
    const uint32_t *cb = (const uint32_t *)(uintptr_t)o[4];
    if (cb[0] != 0x104eca65u || cb[4] != 0x104ecf15u) return 5;
    if (W(SLV_LABELS + SLV_SLOT * 12u)) return 6;
    /* Event list template: Peaking's (row 29), no help event, ends with 0x2F2. */
    uint32_t source = maps[29], activations = 0, ended = 0;
    for (uint32_t i = 0; i < SLV_EVENTS && !ended; ++i) {
        if (!readable(source + i * 16u, 16u)) return 7;
        for (uint32_t j = 0; j < 4; ++j) slv_events[i][j] = W(source + i * 16u + j * 4u);
        uint32_t event = slv_events[i][0];
        if (event == 0x2f2u) { ended = 1; continue; }
        if (event == 0x261u) return 8;
        if (event == 0x239u || event == 0x252u || event == 0x25fu) {
            if (slv_events[i][1] != 0x10404f89u || slv_events[i][3] != 0x154u) return 9;
            slv_events[i][1] = (uint32_t)(uintptr_t)slv_toggle; slv_events[i][3] = 0x3a0u; ++activations;
        }
    }
    if (activations != 3 || !ended) return 10;
    for (uint32_t i = 0, k = 0; i < SLV_ROWS; ++i) {
        if (i == SLV_INDEX) continue;
#ifdef Z7_TRAP_A14
        if (i == TFA_INDEX) continue;
#endif
#ifdef Z7_ISO_DOUBLE_PRESS
        if (i == ISO_INDEX) continue;
#endif
#ifdef Z7_SUBSELECTOR_NAV
        if (i == SSN_INDEX) continue;
#endif
#ifdef Z7_FOCAL_DISPLAY
        if (i == FDM_INDEX) continue;
#endif
#ifdef Z7_AF_ON_FUNCTION
        if (i == AFO_INDEX) continue;
#endif
#ifdef Z7_WIDE_AF_DETECT
        if (i == WAD_INDEX) continue;
#endif
#ifdef Z7_SUBJECT_TRACK
        if (i == STK_INDEX) continue;
#endif
#ifdef Z7_NATIVE_PLACEMENT
        if (i >= NDM_INDEX && i < NDM_INDEX + NDM_ROWS + SLV_CRM_ROWS) continue;
#endif
#ifdef Z7_COMP_REF_ROW
        if (i == CRM_INDEX) continue;
#endif
        for (uint32_t j = 0; j < 7; ++j) slv_controls[i][j] = c[k * 7 + j];
        slv_maps[i] = maps[k++];
    }
    /* Framing grid's record (flags 0x1801) plus 0x200: label from slot 48. */
    for (uint32_t j = 0; j < 7; ++j) slv_controls[SLV_INDEX][j] = c[28 * 7 + j];
    slv_controls[SLV_INDEX][0] = SLV_SLOT; slv_controls[SLV_INDEX][1] = 0xffff; slv_controls[SLV_INDEX][2] = 0xffff;
    slv_controls[SLV_INDEX][4] = 0x1a01; slv_controls[SLV_INDEX][5] = 0; slv_controls[SLV_INDEX][6] = SLV_GROUP_ID;
    slv_maps[SLV_INDEX] = (uint32_t)(uintptr_t)slv_events;
#ifdef Z7_TRAP_A14
    uint32_t trap = tfa_prepare(c);
    if (trap) return trap;
#endif
#ifdef Z7_ISO_DOUBLE_PRESS
    uint32_t f8 = iso_prepare(c);
    if (f8) return f8;
#endif
#ifdef Z7_SUBSELECTOR_NAV
    uint32_t f10 = ssn_prepare(c);
    if (f10) return f10;
#endif
#ifdef Z7_FOCAL_DISPLAY
    uint32_t focal = fdm_prepare(c);
    if (focal) return focal;
#endif
#ifdef Z7_AF_ON_FUNCTION
    uint32_t afo = afo_prepare(c);
    if (afo) return afo;
#endif
#ifdef Z7_WIDE_AF_DETECT
    uint32_t a15 = wad_prepare(c);
    if (a15) return a15;
#endif
#ifdef Z7_SUBJECT_TRACK
    uint32_t a16 = stk_prepare(c);
    if (a16) return a16;
#endif
#ifdef Z7_NATIVE_PLACEMENT
    uint32_t d14 = ndm_prepare(c);
    if (d14) return d14;
#endif
#ifdef Z7_COMP_REF_ROW
    uint32_t d18 = crm_prepare(c);
    if (d18) return d18;
#endif
    for (uint32_t i = 0; i < 7; ++i) slv_meta[i] = m[i];
    for (uint32_t i = 0; i < 10; ++i) slv_callbacks[i] = cb[i];
    slv_meta[3] = (uint32_t)(uintptr_t)slv_controls;
    slv_meta[4] = (uint32_t)(uintptr_t)slv_maps;
    slv_meta[5] = 0x00080000u | SLV_ROWS;
    slv_callbacks[0] = (uint32_t)(uintptr_t)slv_enter;
    slv_callbacks[4] = (uint32_t)(uintptr_t)slv_paint;
    for (uint32_t k = 0; k < 2; ++k) {
        const uint32_t *s = (const uint32_t *)(uintptr_t)(0xa1833548u + slv_sub[k][0] * 44u);
        if (s[0] != (slv_sub[k][0] << 16 | 2u) || s[3] || s[9] || s[10] != slv_sub[k][1]) return 11 + k;
        const uint32_t *sm = (const uint32_t *)(uintptr_t)s[10];
        for (uint32_t i = 0; i < 7; ++i) slv_sub_meta[k][i] = sm[i];
        if (!slv_layout(slv_sub_layout[k], sm[2], slv_sub[k][2], slv_sub[k][3])) return 13 + k;
        slv_sub_meta[k][2] = (uint32_t)(uintptr_t)slv_sub_layout[k];
    }
    /* The module's grid page (0x153) was copied from Nikon's by grids_histogram.c. */
    if (!slv_layout(slv_sub_layout[2], metadata[2], 0x75du, 0x75eu)) return 15;
    return 0;
}
/* Runs in z7_main with the other menu publications and cannot fail the
 * module. A mismatch leaves every Nikon page as it was, and the boost stays
 * off whatever the card file says (lv_boost.h checks z7_slv_menu). */
static void z7_slv_menu_publish(void)
{
    uint32_t status = slv_prepare();
    z7_slv_menu = status;
#ifdef Z7_ISO_DOUBLE_PRESS
    z7_iso_menu = status;
    z7_iso_ready = status == 0;
#endif
#ifdef Z7_SUBSELECTOR_NAV
    z7_ssn_menu = status;   /* f10 stays OFF unless its row is published */
#endif
#ifdef Z7_FOCAL_DISPLAY
    z7_fdm_menu = status;   /* the readout stays off unless d13 is published */
#endif
#ifdef Z7_AF_ON_FUNCTION
    z7_afo_menu = status;   /* f9 stays off unless its row is published */
#endif
#ifdef Z7_WIDE_AF_DETECT
    z7_wad_menu = status;   /* a15 stays OFF unless its row is published */
#endif
#ifdef Z7_SUBJECT_TRACK
    z7_stk_menu = status;   /* a16 stays OFF unless its row is published */
#endif
#ifdef Z7_NATIVE_PLACEMENT
    z7_ndm_menu = status;   /* without d14-d17 the display settings stay Nikon's */
    if (status) ndm_unpublished();
#endif
#ifdef Z7_COMP_REF_ROW
    z7_crm_menu = status;   /* the reference stays off unless d18 is published */
#endif
    if (status) return;
    W(SLV_OBJECT + 40) = (uint32_t)(uintptr_t)slv_meta;
    __asm__ volatile("dmb sy" ::: "memory");
    W(SLV_OBJECT + 16) = (uint32_t)(uintptr_t)slv_callbacks;
    for (uint32_t k = 0; k < 2; ++k) W(0xa1833548u + slv_sub[k][0] * 44u + 40) = (uint32_t)(uintptr_t)slv_sub_meta[k];
    metadata[2] = (uint32_t)(uintptr_t)slv_sub_layout[2];
#ifdef Z7_NATIVE_PLACEMENT
    z7_ncr_publish();   /* Reset custom settings also resets d14-d17 */
#endif
}
