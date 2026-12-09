/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * Native placement (Z7_NATIVE_PLACEMENT, notes/NATIVE_MENU_PLACEMENT.md,
 * decision 6): "Shutter sound" as a row of Nikon's Setup menu (page 0x19B),
 * right after Beep options, where Nikon's newer bodies keep Camera sounds.
 * OK or right opens the module's Shutter sound page (Volume, Type:
 * settings_menu_policy.h view 5); Back returns to this row. Nikon's Beep
 * options page is not touched. The value column shows "--" (image 0xD7), as
 * Beep options does.
 *
 * Built from copies of Nikon's list, as the Movie menu's RAW row
 * (raw_movie_menu.h): 35 rows become 36. Nikon's Setup callbacks find rows
 * by control id (paint 0x104C1A89, greying table 0x1066574C), so an inserted
 * row with an id of its own moves nothing they draw. Setup rows have four
 * activation events (0x239, 0x23E, 0x252 with guard 0x10405009, 0x25F), all
 * {0x10404F89, arg 0x1E4} on Beep options; the copy runs ssm_open and stays
 * (0x3A0). QEMU research: .private/research/20261209-native-placement/setup-row.
 * If any table differs from stock C 3.80, nothing is published and the list
 * stays Nikon's. Known limits: My Menu and Recent settings can't list it,
 * Reset all settings leaves it alone, and Nikon's saved Setup position below
 * Beep options lands one row off when the module is not loaded.
 */
#ifndef Z7_STARLIGHT
#error "The Setup row uses Starlight's row helpers (starlight_menu.h)"
#endif
#include "nikon_row_style.h"
#define SSM_OBJECT (0xa1833548u + 0x19bu * 44u)
#define SSM_NATIVE 35u
#define SSM_ROWS 36u
#define SSM_INDEX 20u          /* after Beep options (stock row 19); Touch controls moves to 21 */
#define SSM_TEMPLATE 19u       /* Beep options (id 0x1d0e) */
#define SSM_SLOT 211u          /* after d14-d17's 201-210 (native_display_menu.h) */
#define SSM_ID 0x7c03u         /* own control id: no Nikon table names it */
#define SSM_EVENTS 64u
static uint32_t ssm_meta[7], ssm_callbacks[10], ssm_controls[SSM_ROWS][7], ssm_maps[SSM_ROWS];
static uint32_t ssm_events[SSM_EVENTS][4];
static uint32_t ssm_label_widget, ssm_dirty;
volatile uint32_t z7_ssm_paints, z7_ssm_opens;
volatile uint32_t z7_ssm_menu = 0xffffffffu;   /* 0 once the row is published */
static const char ssm_label[] = "Shutter sound";
static uint32_t np_open_sound(void);   /* settings_menu_policy.h: the Shutter sound page */
/* Label in Nikon's row look: registered in NRS_FONT, record font from
 * nrs_font, so every layout Nikon builds for it keeps the look. */
static uint32_t ssm_seed(void)
{
    uint32_t record = SLV_LABELS + SSM_SLOT * 12u, buffer = W(record + 4), length = sizeof(ssm_label) - 1u;
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t font = nrs_font();
    uint32_t same = W(record) == length && W(record + 8) == font;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)ssm_label[j]) { same = 0; break; }
    if (!same) {
        F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(ssm_label, SSM_SLOT, NRS_FONT);
        W(record + 8) = font; ssm_dirty = 1;
    }
    return 1;
}
/* After Nikon's paint: bind the label (flag 0x200 alone draws it blank). */
static uint32_t ssm_paint(uint32_t object)
{
    uint32_t seeded = object == SSM_OBJECT && ssm_seed();
    uint32_t result = F(0x104c1a89u, uint32_t, uint32_t)(object);
    if (object != SSM_OBJECT) return result;
    uint32_t pool = W(object + 36);
    int32_t index = F(0x10402b97u, int32_t, uint32_t, uint32_t)(object, SSM_ID);
    if (!pool || !ram(pool, 16) || index < 0) return result;
    ++z7_ssm_paints;
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8), at = reserved + (uint32_t)index;
    if (seeded && pointers && at < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + at * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == SSM_SLOT) {
            if (row != ssm_label_widget || ssm_dirty) { slv_bind_text(row, SSM_SLOT); ssm_label_widget = row; ssm_dirty = 0; }
            nrs_style(row, SSM_SLOT);
        }
    }
    return result;
}
static uint32_t ssm_enter(uint32_t object)
{
    if (object == SSM_OBJECT) { ssm_seed(); ssm_label_widget = 0; ssm_dirty = 1; }
    return F(0x104c1a4bu, uint32_t, uint32_t)(object);
}
/* OK / right on the row: the module's Shutter sound page. */
static uint32_t ssm_open(void)
{
    ++z7_ssm_opens;
    return np_open_sound();
}
static uint32_t ssm_prepare(void)
{
    const uint32_t *o = (const uint32_t *)(uintptr_t)SSM_OBJECT;
    if (o[0] != 0x019b0002u || o[1] != 0xa1833574u || o[3] || o[9] ||
        o[4] != 0x1066d41cu || o[10] != 0xa1874640u) return 1;
    const uint32_t *m = (const uint32_t *)(uintptr_t)o[10];
    if (m[0] != 0x1002u || m[3] != 0x113a2ed0u || m[4] != 0x113de640u || m[5] != 0x00080023u) return 2;
    if (!readable(m[3], SSM_NATIVE * 28u) || !readable(m[4], SSM_NATIVE * 4u) || !readable(o[4], 40)) return 3;
    const uint32_t *c = (const uint32_t *)(uintptr_t)m[3], *maps = (const uint32_t *)(uintptr_t)m[4];
    if (c[18 * 7 + 6] != 0x1b8cu || c[SSM_TEMPLATE * 7 + 6] != 0x1d0eu || c[20 * 7 + 6] != 0x1b92u ||
        c[34 * 7 + 6] != 0x1cf2u || c[SSM_TEMPLATE * 7 + 0] != 0x501u || c[SSM_TEMPLATE * 7 + 4] != 0x1001u ||
        c[SSM_TEMPLATE * 7 + 5] != 0xd7u) return 4;
    for (uint32_t i = 0; i < SSM_NATIVE; ++i) if (c[i * 7 + 6] == SSM_ID) return 4;
    const uint32_t *cb = (const uint32_t *)(uintptr_t)o[4];
    if (cb[0] != 0x104c1a4bu || cb[4] != 0x104c1a89u) return 5;
    if (W(SLV_LABELS + SSM_SLOT * 12u)) return 6;
    /* Beep options' events: no help event, ends with 0x2F2; its four
     * activations open page 0x1E4, the copy's open the module's page. */
    uint32_t source = maps[SSM_TEMPLATE], activations = 0, ended = 0;
    for (uint32_t i = 0; i < SSM_EVENTS && !ended; ++i) {
        if (!readable(source + i * 16u, 16u)) return 7;
        for (uint32_t j = 0; j < 4; ++j) ssm_events[i][j] = W(source + i * 16u + j * 4u);
        uint32_t event = ssm_events[i][0];
        if (event == 0x2f2u) { ended = 1; continue; }
        if (event == 0x261u) return 8;
        if (event == 0x239u || event == 0x23eu || event == 0x252u || event == 0x25fu) {
            if (ssm_events[i][1] != 0x10404f89u || ssm_events[i][3] != 0x1e4u) return 9;
            ssm_events[i][1] = (uint32_t)(uintptr_t)ssm_open; ssm_events[i][3] = 0x3a0u; ++activations;
        }
    }
    if (activations != 4 || !ended) return 10;
    for (uint32_t i = 0, k = 0; i < SSM_ROWS; ++i) {
        if (i == SSM_INDEX) continue;
        for (uint32_t j = 0; j < 7; ++j) ssm_controls[i][j] = c[k * 7 + j];
        ssm_maps[i] = maps[k++];
    }
    /* Beep options' record plus 0x200 (label from SSM_SLOT); 0x1000 kept:
     * OK leaves the list for the page, as Beep options does. */
    for (uint32_t j = 0; j < 7; ++j) ssm_controls[SSM_INDEX][j] = c[SSM_TEMPLATE * 7 + j];
    ssm_controls[SSM_INDEX][0] = SSM_SLOT; ssm_controls[SSM_INDEX][1] = 0xffff; ssm_controls[SSM_INDEX][2] = 0xffff;
    ssm_controls[SSM_INDEX][4] |= 0x200u; ssm_controls[SSM_INDEX][6] = SSM_ID;
    ssm_maps[SSM_INDEX] = (uint32_t)(uintptr_t)ssm_events;
    for (uint32_t i = 0; i < 7; ++i) ssm_meta[i] = m[i];
    for (uint32_t i = 0; i < 10; ++i) ssm_callbacks[i] = cb[i];
    ssm_meta[3] = (uint32_t)(uintptr_t)ssm_controls;
    ssm_meta[4] = (uint32_t)(uintptr_t)ssm_maps;
    ssm_meta[5] = 0x00080000u | SSM_ROWS;
    ssm_callbacks[0] = (uint32_t)(uintptr_t)ssm_enter;
    ssm_callbacks[4] = (uint32_t)(uintptr_t)ssm_paint;
    return 0;
}
/* Runs in z7_main with the other menu publications and cannot fail the
 * module. A mismatch leaves Setup Nikon's; the shutter sound then keeps
 * what its file says (the sound hook has fingerprints of its own). */
static void z7_ssm_publish(void)
{
    uint32_t status = ssm_prepare();
    z7_ssm_menu = status;
    if (status) return;
    W(SSM_OBJECT + 40) = (uint32_t)(uintptr_t)ssm_meta;
    __asm__ volatile("dmb sy" ::: "memory");
    W(SSM_OBJECT + 16) = (uint32_t)(uintptr_t)ssm_callbacks;
}
