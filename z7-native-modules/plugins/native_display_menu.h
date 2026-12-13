/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * Native placement (Z7_NATIVE_PLACEMENT, notes/NATIVE_MENU_PLACEMENT.md): the
 * display settings that lived in the module's own "h Display settings" group
 * become Custom Settings in group d, after d13, in the order Nikon's newer
 * bodies use (Z8: d17 Virtual horizon type, d19 Custom monitor shooting
 * display):
 *
 *   d14 Virtual horizon type             B = Type B (the Z7's own, default) / A = Type A (Z8 look)
 *   d15 Histogram size                   NDM_LARGE (the Z7's own, default) / NDM_SMALL (Z8 layout)
 *
 * Values fit the 75 px value column ("Card"): "Type A" / "Type B" are 95 px
 * in Nikon's row font, so the column shows the letter, as Nikon's own value
 * column shows a short form of a long choice name.
 *   d16 Battery percentage               OFF / ON (Nikon's value images)
 *   d17 Custom monitor shooting display  opens Display 1-4 (the module's page)
 *
 * OK steps d14-d16 through their values, as d13 does; d17 opens its page and
 * Back returns here. d14/d15 are the display styles (display_styles.h, own
 * file Z7DSTY.DAT); d16 is the battery flag of the display journal.
 *
 * The rows live in Starlight's copy of Nikon's list (starlight_menu.h), right
 * after d13: records are copies of View all in continuous mode's with that
 * row's id, like d13 (focal_display_menu.h), so Nikon's id lookups stop at
 * the real row and code, value and label are ours to set. C 3.80's image
 * table has codes up to "d13", so d14-d17 draw their code as text in group
 * d's color, the way a15 does. OK's pressed look lands on d12 (shared id);
 * slv_unpress (starlight_menu.h) puts d12's colors back.
 */
#ifndef Z7_FOCAL_DISPLAY
#error "Native placement d14-d17 follow d13 Focal length display"
#endif
#if !defined(Z7_TYPE_A_HORIZON) || !defined(Z7_COMPACT_HISTOGRAM)
#error "d14/d15 are the two display styles"
#endif
#include "nikon_row_style.h"
#define NDM_INDEX (FDM_INDEX + 1u)   /* d14; d15-d17 follow */
#ifdef Z7_PHOTO_HIGHLIGHTS
#define NDM_ROWS 6u
#define NDM_VALUE_COUNT 6u
#else
#define NDM_ROWS 4u
#define NDM_VALUE_COUNT 2u
#endif
#define NDM_SLOT 201u                /* 201-204 names, 205-208 codes, 209-210 value texts.
                                      * Nikon writes slots up to 200 only (58-61 and 67 are
                                      * playback Shooting data); the module has 230-244, 298, 299 */
#define NDM_CODE_SLOT (NDM_SLOT + 4u)
#define NDM_VALUE_SLOT (NDM_SLOT + 8u)
#ifdef Z7_PHOTO_HIGHLIGHTS
#define NDM_SLOTS 10u
#else
#define NDM_SLOTS 10u
#endif
#define NDM_CODE_WIDTH 0x36u         /* as a15's code text (wide_af_detect_menu.h) */
#ifndef NDM_LARGE
#define NDM_LARGE "Full"     /* row font, QEMU: "Large" 77 px, "Normal" ~104 px; "Small" 73 px */
#define NDM_SMALL "Small"
#endif
#ifdef Z7_PHOTO_HIGHLIGHTS
#define NDM_NAME(k) ((k)<4u ? NDM_SLOT+(k) : 219u+(k)-4u)
#define NDM_CODE(k) ((k)<4u ? NDM_CODE_SLOT+(k) : 221u+(k)-4u)
#define NDM_VALUE(k) ((k)<4u ? NDM_VALUE_SLOT+(k) : 223u+(k)-4u)
#define NDM_INDEX_AT(k) (NDM_INDEX+(k)+((k)>=4u ? SLV_CRM_ROWS : 0u))
#else
#define NDM_NAME(k) (NDM_SLOT+(k))
#define NDM_CODE(k) (NDM_CODE_SLOT+(k))
#define NDM_VALUE(k) (NDM_VALUE_SLOT+(k))
#define NDM_INDEX_AT(k) (NDM_INDEX+(k))
#endif
enum { NDM_HORIZON, NDM_HISTOGRAM, NDM_BATTERY, NDM_CUSTOM };
volatile uint32_t z7_ndm_menu = 0xffffffffu;   /* 0 once d14-d17 are published */
volatile uint32_t z7_ndm_steps, z7_ndm_paints, z7_ndm_opens;
static uint32_t ndm_events[NDM_ROWS][SLV_EVENTS][4];
static uint32_t ndm_label_widget[NDM_ROWS], ndm_code_widget[NDM_ROWS], ndm_value_widget[NDM_VALUE_COUNT], ndm_dirty;
static const char *const ndm_labels[NDM_ROWS] = {
    "Virtual horizon type", "Histogram size", "Battery percentage", "Custom monitor shooting display"
#ifdef Z7_PHOTO_HIGHLIGHTS
    ,"Photo highlights", "Highlight threshold"
#endif
};
/* "*" before the code when the value differs from its default, as Nikon
 * marks a changed Custom Setting ("*d13" is image 0xED2). */
static const char *const ndm_codes[NDM_ROWS] = {"*d14", "*d15", "*d16", "*d17"
#ifdef Z7_PHOTO_HIGHLIGHTS
    ,"*d19", "*d20"  /* d18 is reserved for Composition reference. */
#endif
};
static const char *ndm_code_text(uint32_t k)
{
#ifdef Z7_PHOTO_HIGHLIGHTS
    if (k>=4u) return ndm_codes[k]+!(k==4u ? (z7_ph_value&3u)!=0 : (z7_ph_value>>2)!=1u);
#endif
    uint32_t changed = k == NDM_HORIZON ? z7_ds_horizon_type_a() : k == NDM_HISTOGRAM ? z7_ds_histogram_compact() :
        (z7_menu_settings.flags & (k == NDM_BATTERY ? Z7_SETTINGS_BATTERY : Z7_SETTINGS_CUSTOM)) != 0u;
    return ndm_codes[k] + !changed;
}
static const char *ndm_value_text(uint32_t k)
{
#ifdef Z7_PHOTO_HIGHLIGHTS
    if (k==4u) return (z7_ph_value&3u)==1u ? "1" : (z7_ph_value&3u)==2u ? "2" : "OFF";
    if (k==5u) return ph_levels[(z7_ph_value>>2)&7u];
#endif
    if (k == NDM_HORIZON) return z7_ds_horizon_type_a() ? "A" : "B";
    if (z7_ds_histogram_clear()) return "Clr";
    return z7_ds_histogram_compact() ? NDM_SMALL : NDM_LARGE;
}
/* Code texts get a label font of their own, as nrs_font does for the row
 * look: a descriptor in module memory, so every layout Nikon builds for them
 * (also at draw time) is condensed like Nikon's code images. */
#define NDM_CODE_FACE 0x14u   /* label font 94's face: heavier than the row face, closer to
                               * Nikon's code images (QEMU comparison of faces 0x10/0x13/0x14) */
static uint8_t ndm_code_desc[32];
static uint32_t ndm_code_font(void)
{
    uint32_t copies = W(NRS_FONT_TABLE);
    if (copies != NRS_FONT_COPIES) return NRS_FONT;
    uint32_t at = (uint32_t)(uintptr_t)ndm_code_desc;
    at += (copies - at) & 15u;
    for (uint32_t i = 0; i < 16; ++i) B(at + i) = 0;
    B(at) = NDM_CODE_FACE; B(at + 1) = 0x24u; B(at + 2) = NDM_CODE_WIDTH;
    return (at - copies) >> 4;
}
/* Slot holds `text` in label font `font`; returns 0 if the table is
 * unusable, 2 if it had to be registered (bound widgets must take it again).
 * Registered in NRS_FONT, then the record names the module's font, so a
 * layout Nikon rebuilds after a value change keeps the look (nrs_register). */
static uint32_t ndm_seed_slot(uint32_t slot, const char *text, uint32_t font)
{
    uint32_t record = SLV_LABELS + slot * 12u, buffer = W(record + 4), length = 0;
    if (!ram(buffer & ~3u, 56)) return 0;
    while (text[length]) ++length;
    uint32_t same = W(record) == length && W(record + 8) == font;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)text[j]) { same = 0; break; }
    if (same) return 1;
    F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(text, slot, NRS_FONT);
    W(record + 8) = font;
    return 2;
}
static uint32_t ndm_seed(void)
{
    uint32_t ok = 1, row = nrs_font(), code = ndm_code_font();
    for (uint32_t k = 0; k < NDM_ROWS; ++k) {
        uint32_t a = ndm_seed_slot(NDM_NAME(k), ndm_labels[k], row), b = ndm_seed_slot(NDM_CODE(k), ndm_code_text(k), code);
        if (a == 2 || b == 2) ndm_dirty |= 1u << k;
        ok &= a && b;
    }
    for (uint32_t k = 0; k < NDM_VALUE_COUNT; ++k) {
#ifdef Z7_PHOTO_HIGHLIGHTS
        if (k==NDM_BATTERY || k==NDM_CUSTOM) continue;
#endif
        uint32_t v = ndm_seed_slot(NDM_VALUE(k), ndm_value_text(k), row);
        if (v == 2) ndm_dirty |= 0x10u << k;
        ok &= v != 0;
    }
    return ok;
}
/* A code widget whose layout predates its font: build it again now. */
static void ndm_code_style(uint32_t widget, uint32_t slot)
{
    if (!widget || !ram(widget, 0x68) || W(NRS_FONT_TABLE) != NRS_FONT_COPIES ||
        W(widget + 12) != 2 || W(widget + 8) != slot) return;
    uint32_t layout = W(widget + 0x60);
    if (layout && ram(layout, 0xf4) && W(layout) == widget &&
        B(layout + 0x19) == NDM_CODE_FACE && B(layout + 0x12) == NDM_CODE_WIDTH) return;
    F(0x10487501u, uint32_t, uint32_t)(widget);
    W(widget + 0x44) = 1;
}
/* Value and label widgets: the row look (record font from nrs_font). */
static void ndm_row_style(uint32_t widget, uint32_t slot)
{
    if (!widget || !ram(widget, 0x68) || W(NRS_FONT_TABLE) != NRS_FONT_COPIES ||
        W(widget + 12) != 2 || W(widget + 8) != slot || nrs_styled(widget)) return;
    F(0x10487501u, uint32_t, uint32_t)(widget);
    W(widget + 0x44) = 1;
}
/* After Nikon's paint, as for d13: names and code texts, then each value. */
static void ndm_paint(uint32_t object, uint32_t pool)
{
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    uint32_t seeded = ndm_seed();
    ++z7_ndm_paints;
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(FDM_COLOR, theme);
    for (uint32_t k = 0; k < NDM_ROWS && seeded; ++k) {
        uint32_t index = NDM_INDEX_AT(k);
        if (pointers && reserved + index < count && ram(pointers, count * 4u)) {
            uint32_t row = W(pointers + (reserved + index) * 4u);
            if (row && ram(row, 0x68) && W(row + 8) == NDM_NAME(k)) {
                if (row != ndm_label_widget[k] || (ndm_dirty & (1u << k))) { slv_bind_text(row, NDM_NAME(k)); ndm_label_widget[k] = row; }
                ndm_row_style(row, NDM_NAME(k));
            }
        }
        uint32_t prefix = slv_widget(pool, index, 3);
        if (prefix && ram(prefix, 0x68)) {
            if (prefix != ndm_code_widget[k] || (ndm_dirty & (1u << k)) || W(prefix + 12) != 2 || W(prefix + 8) != NDM_CODE(k)) {
                slv_bind_text(prefix, NDM_CODE(k)); ndm_code_widget[k] = prefix;
            }
            ndm_code_style(prefix, NDM_CODE(k));
            W(prefix + 0x38) = color;
        }
        uint32_t value = slv_widget(pool, index, 0);
        if (!value || !ram(value, 0x68)) continue;
        if (k <= NDM_HISTOGRAM
#ifdef Z7_PHOTO_HIGHLIGHTS
            || k>=4u
#endif
        ) {
            /* Text value in the row look (kind 2), like d13's "Full". */
            if (value != ndm_value_widget[k] || (ndm_dirty & (0x10u << k)) || W(value + 12) != 2 || W(value + 8) != NDM_VALUE(k)) {
                slv_bind_text(value, NDM_VALUE(k)); ndm_value_widget[k] = value;
            }
            ndm_row_style(value, NDM_VALUE(k));
            continue;
        }
        /* Images (kind 0): battery OFF/ON, d17 "--" as Nikon's page rows. */
        uint32_t id = k == NDM_CUSTOM ? 0xd7u : (z7_menu_settings.flags & Z7_SETTINGS_BATTERY) ? 0xd2u : 0xd1u;
        if (W(value + 12) == 2) { F(0x103fb341u, uint32_t, uint32_t, uint32_t, uint32_t)(value, id, 0); W(value + 0x44) = 1; }
        else slv_image(value, id);
    }
    if (seeded) ndm_dirty = 0;
}
static void ndm_enter(void)
{
    ndm_seed();
    for (uint32_t k = 0; k < NDM_ROWS; ++k) ndm_label_widget[k] = ndm_code_widget[k] = 0;
    ndm_value_widget[0] = ndm_value_widget[1] = 0;
    ndm_dirty = 0x3fu;
}
/* Repaint one row after its value changed (d13's sequence). */
static void ndm_refresh(uint32_t index)
{
    slv_unpress();
    if (W(SLV_OBJECT + 40) != (uint32_t)(uintptr_t)slv_meta || !W(SLV_OBJECT + 36)) return;
    slv_paint(SLV_OBJECT);
    uint32_t pool = W(SLV_OBJECT + 36);
    slv_dirty_chain(slv_widget(pool, index, 0));
    slv_dirty_chain(slv_widget(pool, index, 3));
    if (SLV_H(pool + 4) + index < SLV_H(pool) && ram(W(pool + 8), SLV_H(pool) * 4u))
        slv_dirty_chain(W(W(pool + 8) + (SLV_H(pool + 4) + index) * 4u));
    uint32_t component = W(SLV_OBJECT + 12);
    if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
    F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
}
static uint32_t ndm_horizon(void) { z7_ds_menu_next(DS_ROW_HORIZON); ++z7_ndm_steps; ndm_refresh(NDM_INDEX); return 0; }
static uint32_t ndm_histogram(void) { z7_ds_menu_next(DS_ROW_HISTOGRAM); ++z7_ndm_steps; ndm_refresh(NDM_INDEX + 1u); return 0; }
#ifdef Z7_PHOTO_HIGHLIGHTS
static uint32_t ndm_zebra(void) {
    uint32_t v=z7_ph_value;
    __atomic_store_n(&z7_ph_value,(v&~3u)|(((v&3u)+1u)%3u),__ATOMIC_RELEASE);
    ndm_refresh(NDM_INDEX_AT(4u));return 0;
}
static uint32_t ndm_threshold(void) {
    uint32_t v=z7_ph_value;
    __atomic_store_n(&z7_ph_value,(v&3u)|((((v>>2)+1u)&7u)<<2),__ATOMIC_RELEASE);
    ndm_refresh(NDM_INDEX_AT(5u));return 0;
}
#endif
static uint32_t ndm_battery(void)
{
    struct z7_display_settings staged = z7_menu_settings;
    if (z7_settings_valid(&staged) && z7_settings_flag(&staged, 1, !(staged.flags & Z7_SETTINGS_BATTERY))) {
        persistence_commit(&staged);
        z7_battery_enabled = !!(z7_menu_settings.flags & Z7_SETTINGS_BATTERY);
    }
    ++z7_ndm_steps; ndm_refresh(NDM_INDEX + 2u);
    return 0;
}
static uint32_t np_open_displays(void);   /* settings_menu_policy.h: the Display 1-4 page */
static uint32_t ndm_custom(void)
{
    slv_unpress();
    ++z7_ndm_opens;
    return np_open_displays();
}
/* d14-d17 could not be published (a list table differs from stock C 3.80):
 * with no menu to change them, the displays stay Nikon's whatever the files
 * say. RAM only, no revision: the saved files keep the owner's choices. */
static void ndm_unpublished(void)
{
    __atomic_store_n(&z7_menu_settings.flags, z7_menu_settings.flags & ~(Z7_SETTINGS_CUSTOM | Z7_SETTINGS_BATTERY), __ATOMIC_RELEASE);
    z7_battery_enabled = 0;
    z7_ds_style = 0; z7_ds_saved = z7_ds_observed = 0;
}
/* Custom Settings > Reset custom settings (decision 4): Nikon's Yes also
 * puts d14-d17 back: Type B, Full, battery OFF, Displays 1-4 stock (CUSTOM
 * clear, so the release filter derives it off). The files follow through the
 * usual workers. Page 0x126's Yes row runs 0x104F43DC for OK (0x25F) and
 * right (0x239); in a copy of its event list both run ncr_yes, which resets
 * ours and then calls Nikon's handler unchanged (it posts the group-4 reset
 * and waits for it). QEMU trace: .private/research/20261209-native-placement/
 * reset-slots/FINDINGS_A.md. Setup > Reset all settings restarts the camera
 * and leaves our files alone. */
#define NCR_OBJECT (0xa1833548u + 0x126u * 44u)
#define NCR_YES 0x104f43ddu
#define NCR_EVENTS 16u
static uint32_t ncr_meta[6], ncr_maps[2], ncr_events[NCR_EVENTS][4];
volatile uint32_t z7_ncr_hook = 0xffffffffu, z7_ncr_resets;   /* 0 once hooked */
static void ndm_reset(void)
{
    struct z7_display_settings staged = z7_menu_settings;
    if (z7_settings_valid(&staged)) {
        for (uint32_t page = 0; page < 4; ++page) z7_settings_reset(&staged, page);
        staged.enabled_pages = Z7_NP_STOCK_PAGES;
        staged.flags &= ~(Z7_SETTINGS_CUSTOM | Z7_SETTINGS_BATTERY);
        persistence_commit(&staged);
    }
    z7_battery_enabled = 0;
    z7_ds_style = 0;
#ifdef Z7_PHOTO_HIGHLIGHTS
    z7_ph_value=4u;
#endif
}
static uint32_t ncr_yes(void)
{
    ++z7_ncr_resets;
    ndm_reset();
#ifdef Z7_AF_AREA_ROLES
    z7_afr_reset();   /* f2 AF-area roles OFF; Nikon's reset sets the f2 properties */
#endif
    return F(NCR_YES, uint32_t, void)();
}
static uint32_t ncr_prepare(void)
{
    const uint32_t *o = (const uint32_t *)(uintptr_t)NCR_OBJECT;
    if (o[0] != 0x01260002u || o[1] != 0xa1833574u || o[4] != 0x1066caf8u || o[10] != 0xa18719d0u) return 1;
    const uint32_t *m = (const uint32_t *)(uintptr_t)o[10];
    if (m[0] != 0x1028u || m[3] != 0x112d6ab0u || m[4] != 0x11307aecu || m[5] != 0x00020002u) return 2;
    const uint32_t *maps = (const uint32_t *)(uintptr_t)m[4];
    if (maps[0] != 0x112db5dcu || maps[1] != 0x112db6ccu || !readable(maps[0], NCR_EVENTS * 16u)) return 3;
    if (W(NCR_YES - 1u) != 0x2050b510u || W(NCR_YES + 3u) != 0x34fff04fu ||
        W(NCR_YES + 7u) != 0xf8baf743u || W(NCR_YES + 11u) != 0xf57f2004u) return 4;
    uint32_t hooked = 0, ended = 0;
    for (uint32_t i = 0; i < NCR_EVENTS && !ended; ++i) {
        for (uint32_t j = 0; j < 4; ++j) ncr_events[i][j] = W(maps[0] + i * 16u + j * 4u);
        if (ncr_events[i][0] == 0x2f2u) { ended = 1; continue; }
        if (ncr_events[i][1] != NCR_YES) continue;
        if ((ncr_events[i][0] != 0x239u && ncr_events[i][0] != 0x25fu) || ncr_events[i][3] != 0x3a1u) return 5;
        ncr_events[i][1] = (uint32_t)(uintptr_t)ncr_yes; ++hooked;
    }
    if (hooked != 2 || !ended) return 6;
    for (uint32_t i = 0; i < 6; ++i) ncr_meta[i] = m[i];
    ncr_maps[0] = (uint32_t)(uintptr_t)ncr_events; ncr_maps[1] = maps[1];
    ncr_meta[4] = (uint32_t)(uintptr_t)ncr_maps;
    return 0;
}
/* After d14-d17 are published; a mismatch leaves the page Nikon's. */
static void z7_ncr_publish(void)
{
    uint32_t status = ncr_prepare();
    z7_ncr_hook = status;
    if (!status) W(NCR_OBJECT + 40) = (uint32_t)(uintptr_t)ncr_meta;
}
/* View all's record (group d), names from NDM_SLOT.., d9's events with OK
 * running each row's action. Call after slv_events is built. */
static uint32_t ndm_prepare(const uint32_t *c)
{
    static uint32_t (*const action[NDM_ROWS])(void) = {ndm_horizon, ndm_histogram, ndm_battery, ndm_custom
#ifdef Z7_PHOTO_HIGHLIGHTS
    ,ndm_zebra,ndm_threshold
#endif
};
    if (c[FDM_TEMPLATE * 7 + 6] != FDM_GROUP_ID || c[(FDM_TEMPLATE + 1) * 7 + 6] != FDM_NEXT_ID) return 22;
    for (uint32_t s = 0; s < NDM_SLOTS; ++s) if (W(SLV_LABELS + (NDM_SLOT + s) * 12u)) return 23;
#ifdef Z7_PHOTO_HIGHLIGHTS
    for (uint32_t slot=219u;slot<=224u;++slot) if (W(SLV_LABELS+slot*12u)) return 24;
#endif
    for (uint32_t k = 0; k < NDM_ROWS; ++k) {
        for (uint32_t i = 0; i < SLV_EVENTS; ++i) for (uint32_t j = 0; j < 4; ++j) {
            uint32_t v = slv_events[i][j];
            ndm_events[k][i][j] = j == 1 && v == (uint32_t)(uintptr_t)slv_toggle ? (uint32_t)(uintptr_t)action[k] : v;
        }
        uint32_t index = NDM_INDEX_AT(k);
        for (uint32_t j = 0; j < 7; ++j) slv_controls[index][j] = c[FDM_TEMPLATE * 7 + j];
        slv_controls[index][0] = NDM_NAME(k); slv_controls[index][1] = 0xffff; slv_controls[index][2] = 0xffff;
        slv_controls[index][4] = 0x1a01; slv_controls[index][5] = k == NDM_CUSTOM ? 0xd7u : 0; slv_controls[index][6] = FDM_GROUP_ID;
        slv_maps[index] = (uint32_t)(uintptr_t)ndm_events[k];
    }
    return 0;
}
