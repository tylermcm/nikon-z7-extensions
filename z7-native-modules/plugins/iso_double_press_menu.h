/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * Auto ISO double-press as Custom Setting f8, the spot WonderLantern/
 * wonder-lantern-z7 (MIT, commit 2f61604) gives it: group f (Controls) right
 * after Nikon's f7 "Reverse indicators", before the f9 and f10 module rows.
 * OK toggles OFF/ON with Nikon's value images (0x00D1/0x00D2); the code column
 * is Nikon's "f8" (0x076E), or "*f8" (0x07B0) when ON, in group f's color.
 * The value is z7_iso_on (iso_double_press.h), saved in A:\Z7ISO.DAT by the
 * module worker, OFF by default; Display settings are not involved.
 * The row lives in Starlight's copy of Nikon's list (starlight_menu.h) and
 * takes the same checks, plus the 14 stock windows the ISO gesture reads
 * (iso_matches): any mismatch leaves the whole list Nikon's and f8 stays OFF
 * whatever the card file says. Known limits as for a14: My Menu and Recent
 * settings can't list it, and Reset custom settings leaves it alone.
 */
#ifndef Z7_STARLIGHT
#error "Auto ISO double-press f8 is published with Starlight's list copy"
#endif
#include "nikon_row_style.h"
#include "iso_double_press.h"
/* f8 follows native f7 and precedes the f9/f10 module rows. */
#define ISO_F7 44u              /* Nikon's f7 "Reverse indicators" (native row) */
#define ISO_INDEX SLV_F8_INDEX   /* all preceding module rows counted by Starlight */
#define ISO_SLOT 52u            /* label slot (claims: a15 51, f8 52, f9 53, f10 54) */
#define ISO_GROUP_ID 0x1979u    /* f7's control id: group lookups resolve to f */
#define ISO_NEXT_ID 0x1a69u     /* g1 */
#define ISO_COLOR 0x22u         /* group f's code color (Nikon's code table 0x10658F00) */
#define ISO_CODE 0x76eu         /* "f8" */
#define ISO_CODE_ON 0x7b0u      /* "*f8": ON differs from the OFF default */
static uint32_t iso_events[SLV_EVENTS][4], iso_label_widget, iso_dirty;
volatile uint32_t z7_iso_menu_toggles;
static const char iso_label[] = "Auto ISO double-press";
static uint32_t iso_seed(void)
{
    uint32_t record = SLV_LABELS + ISO_SLOT * 12u, buffer = W(record + 4), length = sizeof(iso_label) - 1u;
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t same = W(record) == length && W(record + 8) == NRS_FONT;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)iso_label[j]) { same = 0; break; }
    if (!same) { F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(iso_label, ISO_SLOT, NRS_FONT); iso_dirty = 1; }
    return 1;
}
/* After Nikon's paint, as for a14: label in Nikon's row look, OFF/ON value
 * image, and the f8 code in group f's color. */
static __attribute__((noinline)) void iso_paint(uint32_t object, uint32_t pool)
{
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    if (iso_seed() && pointers && reserved + ISO_INDEX < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + (reserved + ISO_INDEX) * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == ISO_SLOT) {
            if (row != iso_label_widget || iso_dirty) { slv_bind_text(row, ISO_SLOT); iso_label_widget = row; iso_dirty = 0; }
            nrs_style(row, ISO_SLOT);
        }
    }
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(ISO_COLOR, theme);
    uint32_t on = z7_iso_on & 1u;
    slv_image(slv_widget(pool, ISO_INDEX, 0), on ? 0xd2u : 0xd1u);
    uint32_t prefix = slv_widget(pool, ISO_INDEX, 3);
    if (!prefix || !ram(prefix, 0x68)) return;
    slv_image(prefix, on ? ISO_CODE_ON : ISO_CODE);
    W(prefix + 0x38) = color;
    /* Duplicate group identities make Nikon's refresh blank the real f7
     * widgets (seen in QEMU by the first f8 port). Restore them with Nikon's
     * own decision at 0x104EE1AE (fingerprinted): property 0x106E, default 1
     * draws plain f7 and 0x2E2, 0 draws *f7 and 0x2E3. Other values: leave
     * f7 to Nikon. */
    uint32_t reverse=F(0x104065a5u,uint32_t,uint32_t)(0x106e);
    if (reverse>1u) return;
    slv_image(slv_widget(pool, ISO_INDEX-1u, 0), reverse?0x2e2u:0x2e3u);
    prefix=slv_widget(pool, ISO_INDEX-1u, 3);
    if (prefix && ram(prefix,0x68)) {
        slv_image(prefix, reverse?0x76du:0x7afu); W(prefix+0x38)=color;
    }
}
static void iso_enter(void) { iso_seed(); iso_label_widget = 0; iso_dirty = 1; }
static uint32_t iso_toggle(void)
{
    slv_unpress();   /* Nikon's pressed look landed on the group's native row */
    __atomic_store_n(&z7_iso_on, z7_iso_on ? 0u : 1u, __ATOMIC_RELEASE); ++z7_iso_menu_toggles;
    z7_iso_gesture.phase = 0;   /* a pair never spans a menu change */
    if (W(SLV_OBJECT + 40) == (uint32_t)(uintptr_t)slv_meta && W(SLV_OBJECT + 36)) {
        slv_paint(SLV_OBJECT);
        uint32_t pool = W(SLV_OBJECT + 36);
        for (uint32_t row=ISO_INDEX-1u;row<=ISO_INDEX;++row) {
            slv_dirty_chain(slv_widget(pool,row,0));
            slv_dirty_chain(slv_widget(pool,row,3));
            if (SLV_H(pool+4)+row<SLV_H(pool) && ram(W(pool+8),SLV_H(pool)*4u))
                slv_dirty_chain(W(W(pool+8)+(SLV_H(pool+4)+row)*4u));
        }
        uint32_t component = W(SLV_OBJECT + 12);
        if (ram(component, 256)) F(0x103faec7u, uint32_t, uint32_t, uint32_t)(component, 0);
        F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
    }
    return 0;
}
/* f7's record (group f), label from slot ISO_SLOT, d9's events with OK
 * toggling f8. Call after slv_events is built. Status 22: an ISO window
 * differs from stock C 3.80 (a15 uses 20 and 21). */
static __attribute__((noinline)) uint32_t iso_prepare(const uint32_t *c)
{
    if (!iso_matches()) return 22;
    if (c[ISO_F7 * 7 + 6] != ISO_GROUP_ID || c[(ISO_F7 + 1) * 7 + 6] != ISO_NEXT_ID) return 18;
    if (W(SLV_LABELS + ISO_SLOT * 12u)) return 19;
    for (uint32_t i = 0; i < SLV_EVENTS; ++i) for (uint32_t j = 0; j < 4; ++j) {
        uint32_t v = slv_events[i][j];
        iso_events[i][j] = j == 1 && v == (uint32_t)(uintptr_t)slv_toggle ? (uint32_t)(uintptr_t)iso_toggle : v;
    }
    for (uint32_t j = 0; j < 7; ++j) slv_controls[ISO_INDEX][j] = c[ISO_F7 * 7 + j];
    slv_controls[ISO_INDEX][0] = ISO_SLOT; slv_controls[ISO_INDEX][1] = 0xffff; slv_controls[ISO_INDEX][2] = 0xffff;
    slv_controls[ISO_INDEX][4] = 0x1a01; slv_controls[ISO_INDEX][5] = 0; slv_controls[ISO_INDEX][6] = ISO_GROUP_ID;
    slv_maps[ISO_INDEX] = (uint32_t)(uintptr_t)iso_events;
    return 0;
}
