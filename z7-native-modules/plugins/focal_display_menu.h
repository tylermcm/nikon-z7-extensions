/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * Focal length display as a Custom Setting in group d (Shooting/display),
 * after Nikon's last d item, the way firmware updates add items. The feature
 * and its three choices follow WonderLantern/wonder-lantern-z7 (MIT), commit
 * 2f61604, Custom Setting d12 (focal_length_menu_z7.py). Here the row is d13:
 * Starlight view (photo Lv) is already d9, so Nikon's d9..d11 show as
 * d10..d12. C 3.80's image table holds "d13" (0xECE) and "*d13" (0xED2) in
 * the same glyphs as d11/d12, so the code is Nikon's own image.
 *
 * OK steps the value OFF -> Always display -> Detailed view only -> OFF.
 * The value column shows Nikon's OFF/ON images (ON = Always display) and
 * the word FDM_DETAILED_TEXT for Detailed view only, in Nikon's row look.
 * The value is z7_fdm_mode, saved in A:\Z7FLD.DAT by the module worker.
 * OFF is the default and the state whenever the row could not be published.
 *
 * The row lives in Starlight's copy of Nikon's list (starlight_menu.h). Its
 * control record is a copy of View all in continuous mode's with that row's
 * id: Nikon's lookups by id stop at the real row, so code, value and label
 * are ours to set (same method as a14, trap_focus_menu.h). Known limits:
 * My Menu and Recent settings can't list it, it has no help text (no help
 * ids in its record), and Reset custom settings leaves it alone.
 */
#ifndef Z7_STARLIGHT
#error "Focal length display d13 is published with Starlight's list copy"
#endif
#include "nikon_row_style.h"
#define FDM_INDEX (SLV_INDEX + 4u)   /* after d10..d12 (Nikon's d9..d11) */
#define FDM_TEMPLATE 30u             /* View all in continuous mode, Nikon's list */
#define FDM_GROUP_ID 0x19cdu         /* its control id: group lookups resolve to d */
#define FDM_NEXT_ID 0x1904u          /* e1 */
#define FDM_SLOT 55u                 /* row name */
#define FDM_VALUE_SLOT 56u           /* value text for Detailed view only */
#define FDM_COLOR 0x20u              /* group d's code color */
#define FDM_CODE 0xeceu              /* "d13" */
#define FDM_CODE_CHANGED 0xed2u      /* "*d13": differs from the OFF default */
#define FDM_DETAILED_TEXT "Full"
enum { FDM_OFF, FDM_ALWAYS, FDM_DETAILED, FDM_MODES };
volatile uint32_t z7_fdm_mode;                 /* d13 value, FDM_OFF..FDM_DETAILED */
volatile uint32_t z7_fdm_menu = 0xffffffffu;   /* 0 once the row is published */
volatile uint32_t z7_fdm_cycles, z7_fdm_paints, z7_fdm_loaded, z7_fdm_saves, z7_fdm_errors;
static uint32_t fdm_events[SLV_EVENTS][4], fdm_label_widget, fdm_dirty, fdm_value_dirty;
static uint32_t fdm_saved, fdm_observed, fdm_quiet, fdm_retry;
static _Alignas(64) uint32_t fdm_record[16];
static const char fdm_label[] = "Focal length display";
static const char fdm_value_text[] = FDM_DETAILED_TEXT;
static const char fdm_path[] = "A:\\Z7FLD.DAT";
/* Readout pages for the current value; the readout (display_focal_policy.h)
 * also requires a published row. Nikon's photo LCD DISP pages: 0 is the
 * detailed (indicators on) page, 1-3 the others with live view. */
static uint32_t fdm_page_wanted(uint32_t page)
{
    uint32_t mode = z7_fdm_mode;
    if (z7_fdm_menu) return 0;
    if (mode == FDM_ALWAYS) return page <= 3u;
    if (mode == FDM_DETAILED) return page == 0u;
    return 0;
}
static uint32_t fdm_text_seed(uint32_t slot, const char *text, uint32_t length)
{
    uint32_t record = SLV_LABELS + slot * 12u, buffer = W(record + 4);
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t same = W(record) == length && W(record + 8) == NRS_FONT;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)text[j]) { same = 0; break; }
    if (same) return 1;
    F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(text, slot, NRS_FONT);
    return 2;
}
static uint32_t fdm_seed(void)
{
    uint32_t a = fdm_text_seed(FDM_SLOT, fdm_label, sizeof(fdm_label) - 1u);
    if (a == 2) fdm_dirty = 1;
    uint32_t b = fdm_text_seed(FDM_VALUE_SLOT, fdm_value_text, sizeof(fdm_value_text) - 1u);
    if (b == 2) fdm_value_dirty = 1;
    return a && b;
}
/* Value column: Nikon's images for OFF and ON, the word for the third
 * choice. Kind 0 is an image, kind 2 a label (sm_bind_text's bridge). */
static void fdm_value(uint32_t widget, uint32_t mode)
{
    if (!widget || !ram(widget, 0x68)) return;
    if (mode == FDM_DETAILED) {
        if (W(widget + 12) != 2 || W(widget + 8) != FDM_VALUE_SLOT || fdm_value_dirty) {
            slv_bind_text(widget, FDM_VALUE_SLOT); fdm_value_dirty = 0;
        }
        nrs_style(widget, FDM_VALUE_SLOT);
        return;
    }
    uint32_t id = mode == FDM_ALWAYS ? 0xd2u : 0xd1u;
    if (W(widget + 12) == 2) { F(0x103fb341u, uint32_t, uint32_t, uint32_t, uint32_t)(widget, id, 0); W(widget + 0x44) = 1; }
    else slv_image(widget, id);
}
/* OK on d13 gives d12 Nikon's pressed look (its control id is d12's): the
 * generic fix is in starlight_menu.h (slv_unpress). */
/* After Nikon's paint, as for d9 and a14. */
static void fdm_paint(uint32_t object, uint32_t pool)
{
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    uint32_t seeded = fdm_seed();
    ++z7_fdm_paints;
    if (seeded && pointers && reserved + FDM_INDEX < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + (reserved + FDM_INDEX) * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == FDM_SLOT) {
            if (row != fdm_label_widget || fdm_dirty) { slv_bind_text(row, FDM_SLOT); fdm_label_widget = row; fdm_dirty = 0; }
            nrs_style(row, FDM_SLOT);
        }
    }
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(FDM_COLOR, theme);
    uint32_t mode = z7_fdm_mode;
    if (mode >= FDM_MODES) mode = FDM_OFF;
    if (seeded) fdm_value(slv_widget(pool, FDM_INDEX, 0), mode);
    uint32_t prefix = slv_widget(pool, FDM_INDEX, 3);
    if (!prefix || !ram(prefix, 0x68)) return;
    slv_image(prefix, mode ? FDM_CODE_CHANGED : FDM_CODE);
    W(prefix + 0x38) = color;
}
static void fdm_enter(void)
{
    fdm_seed(); fdm_label_widget = 0; fdm_dirty = fdm_value_dirty = 1;
}
static uint32_t fdm_cycle(void)
{
    slv_unpress();
    uint32_t mode = z7_fdm_mode;
    z7_fdm_mode = mode == FDM_OFF ? FDM_ALWAYS : mode == FDM_ALWAYS ? FDM_DETAILED : FDM_OFF;
    ++z7_fdm_cycles;
    if (W(SLV_OBJECT + 40) == (uint32_t)(uintptr_t)slv_meta && W(SLV_OBJECT + 36)) {
        slv_paint(SLV_OBJECT);
        uint32_t pool = W(SLV_OBJECT + 36);
        slv_dirty_chain(slv_widget(pool, FDM_INDEX, 0));
        slv_dirty_chain(slv_widget(pool, FDM_INDEX, 3));
        if (SLV_H(pool + 4) + FDM_INDEX < SLV_H(pool) && ram(W(pool + 8), SLV_H(pool) * 4u))
            slv_dirty_chain(W(W(pool + 8) + (SLV_H(pool + 4) + FDM_INDEX) * 4u));
        uint32_t component = W(SLV_OBJECT + 12);
        if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
        F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
    }
    return 0;
}
/* View all's record (group d), name from FDM_SLOT, d9's events with OK
 * stepping the value. Call after slv_events is built. */
static uint32_t fdm_prepare(const uint32_t *c)
{
    if (c[FDM_TEMPLATE * 7 + 6] != FDM_GROUP_ID || c[(FDM_TEMPLATE + 1) * 7 + 6] != FDM_NEXT_ID) return 18;
    if (W(SLV_LABELS + FDM_SLOT * 12u) || W(SLV_LABELS + FDM_VALUE_SLOT * 12u)) return 19;
    for (uint32_t i = 0; i < SLV_EVENTS; ++i) for (uint32_t j = 0; j < 4; ++j) {
        uint32_t v = slv_events[i][j];
        fdm_events[i][j] = j == 1 && v == (uint32_t)(uintptr_t)slv_toggle ? (uint32_t)(uintptr_t)fdm_cycle : v;
    }
    for (uint32_t j = 0; j < 7; ++j) slv_controls[FDM_INDEX][j] = c[FDM_TEMPLATE * 7 + j];
    slv_controls[FDM_INDEX][0] = FDM_SLOT; slv_controls[FDM_INDEX][1] = 0xffff; slv_controls[FDM_INDEX][2] = 0xffff;
    slv_controls[FDM_INDEX][4] = 0x1a01; slv_controls[FDM_INDEX][5] = 0; slv_controls[FDM_INDEX][6] = FDM_GROUP_ID;
    slv_maps[FDM_INDEX] = (uint32_t)(uintptr_t)fdm_events;
    return 0;
}
/* A:\Z7FLD.DAT, 16 bytes: magic "Z7FL", version 1, value, check. Read
 * once by the worker; a missing or damaged file leaves OFF. */
static uint32_t fdm_check(uint32_t mode) { return 0x4c46375au ^ (1u << 8) ^ mode * 0x9e3779b1u; }
static void fdm_load(void)
{
    z7_fdm_loaded = 2;
    uint32_t fd = F(0x1027bfa3u, uint32_t, const char *, uint32_t, uint32_t)(fdm_path, 0, 0), actual = 0;
    if ((int32_t)fd < 0) { fdm_saved = fdm_observed = z7_fdm_mode; return; }
    F(0x101e9f77u, void, void *, uint32_t)(fdm_record, sizeof(fdm_record));
    uint32_t r = F(0x1027c019u, uint32_t, uint32_t, void *, uint32_t, uint32_t *)(fd, fdm_record, sizeof(fdm_record), &actual);
    F(0x101e9f77u, void, void *, uint32_t)(fdm_record, sizeof(fdm_record));
    uint32_t closed = F(0x1027bfcdu, uint32_t, uint32_t)(fd), mode = fdm_record[2];
    if (!r && !closed && actual == 16u && fdm_record[0] == 0x4c46375au && fdm_record[1] == 1u &&
        mode < FDM_MODES && fdm_record[3] == fdm_check(mode) && !z7_fdm_cycles) { z7_fdm_mode = mode; z7_fdm_loaded = 1; }
    fdm_saved = fdm_observed = z7_fdm_mode;
}
/* Saves the d13 value after it has been stable for two worker ticks. */
static void z7_fdm_worker(void)
{
    if (!z7_fdm_loaded) { fdm_load(); return; }
    uint32_t mode = z7_fdm_mode;
    if (mode == fdm_saved || mode >= FDM_MODES) return;
    if (mode != fdm_observed) { fdm_observed = mode; fdm_quiet = 0; return; }
    if (fdm_quiet < 2u) { ++fdm_quiet; return; }
    if (fdm_retry) { --fdm_retry; return; }
    fdm_record[0] = 0x4c46375au; fdm_record[1] = 1u; fdm_record[2] = mode; fdm_record[3] = fdm_check(mode);
    F(0x101e9f39u, void, const void *, uint32_t)(fdm_record, sizeof(fdm_record));
    uint32_t fd = F(0x1027c0dbu, uint32_t, const char *, uint32_t)(fdm_path, 0), actual = 0, r = fd;
    if ((int32_t)fd >= 0) {
        r = F(0x1027c049u, uint32_t, uint32_t, const void *, uint32_t, uint32_t *)(fd, fdm_record, 16u, &actual);
        uint32_t closed = F(0x1027bfcdu, uint32_t, uint32_t)(fd);
        if (!r && (closed || actual != 16u)) r = 1;
    }
    if (!r) { fdm_saved = mode; ++z7_fdm_saves; } else { ++z7_fdm_errors; fdm_retry = 5; }
}
