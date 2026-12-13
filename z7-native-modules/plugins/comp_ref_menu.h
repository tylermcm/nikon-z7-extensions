/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 menu binding.
 * Composition reference as Custom Setting d18, right after d17 (group d,
 * Shooting/display), in Starlight's copy of Nikon's list (starlight_menu.h),
 * built as d14-d17 are (native_display_menu.h): a copy of View all in
 * continuous mode's record with that row's id, label, code and value ours.
 * OK steps OFF, 25%, 50%, 75%; the value is z7_cr_level (comp_ref.h), saved
 * in A:\Z7CRM.DAT by the worker, OFF by default.
 *
 * Nikon's own art wherever it exists (tools/extract_z7_menu_images.py):
 * OFF is Nikon's value image 0xD1, drawn as for a14-a16 and d16. C 3.80 has
 * no "d18" code image (codes stop at d13, 0xECE/0xED2) and no percentage
 * value images, so the code ("d18", "*d18" when changed) and 25/50/75% are
 * text in Nikon's row font, condensed like d14-d17's codes.
 * Any table that differs from stock C 3.80 leaves the whole list Nikon's,
 * and d18 then stays OFF whatever the card file says. Known limits as for
 * d14-d17: My Menu and Recent settings can't list it.
 */
#ifndef Z7_NATIVE_PLACEMENT
#error "Composition reference d18 follows d14-d17 (native placement)"
#endif
#include "nikon_row_style.h"
#ifdef Z7_PHOTO_HIGHLIGHTS
#define CRM_INDEX (NDM_INDEX + 4u)
#else
#define CRM_INDEX (NDM_INDEX + NDM_ROWS)
#endif   /* d18, after d17 */
#define CRM_SLOT 212u                      /* name; 213 code, 214 value text (after Setup's 211) */
#define CRM_CODE_SLOT (CRM_SLOT + 1u)
#define CRM_VALUE_SLOT (CRM_SLOT + 2u)
volatile uint32_t z7_crm_steps;
static uint32_t crm_events[SLV_EVENTS][4];
static uint32_t crm_label_widget, crm_code_widget, crm_value_widget, crm_dirty;
static const char crm_label[] = "Composition reference";
static const char crm_code[] = "*d18";
static const char *const crm_values[CR_LEVELS] = {"OFF", "25%", "50%", "75%"};
static uint32_t crm_level(void) { return __atomic_load_n(&z7_cr_level, __ATOMIC_ACQUIRE) % CR_LEVELS; }
static uint32_t crm_seed(void)
{
    uint32_t row = nrs_font(), code = ndm_code_font(), level = crm_level();
    uint32_t a = ndm_seed_slot(CRM_SLOT, crm_label, row), b = ndm_seed_slot(CRM_CODE_SLOT, crm_code + !level, code);
    uint32_t v = level ? ndm_seed_slot(CRM_VALUE_SLOT, crm_values[level], row) : 1u;
    if (a == 2 || b == 2) crm_dirty |= 1u;
    if (v == 2) crm_dirty |= 2u;
    return a && b && v;
}
/* After Nikon's paint, as for d14-d17: name, code text in group d's color,
 * then the value: Nikon's OFF image, or the level as text. */
static void crm_paint(uint32_t object, uint32_t pool)
{
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8);
    if (!crm_seed()) return;
    uint32_t theme = F(0x103fb315u, uint32_t, uint32_t)(W(object + 12)) ? 0 : 1;
    uint32_t color = F(0x104f9531u, uint32_t, uint32_t, uint32_t)(FDM_COLOR, theme);
    if (pointers && reserved + CRM_INDEX < count && ram(pointers, count * 4u)) {
        uint32_t row = W(pointers + (reserved + CRM_INDEX) * 4u);
        if (row && ram(row, 0x68) && W(row + 8) == CRM_SLOT) {
            if (row != crm_label_widget || (crm_dirty & 1u)) { slv_bind_text(row, CRM_SLOT); crm_label_widget = row; }
            ndm_row_style(row, CRM_SLOT);
        }
    }
    uint32_t prefix = slv_widget(pool, CRM_INDEX, 3);
    if (prefix && ram(prefix, 0x68)) {
        if (prefix != crm_code_widget || (crm_dirty & 1u) || W(prefix + 12) != 2 || W(prefix + 8) != CRM_CODE_SLOT) {
            slv_bind_text(prefix, CRM_CODE_SLOT); crm_code_widget = prefix;
        }
        ndm_code_style(prefix, CRM_CODE_SLOT);
        W(prefix + 0x38) = color;
    }
    uint32_t value = slv_widget(pool, CRM_INDEX, 0);
    if (value && ram(value, 0x68)) {
        if (!crm_level()) {
            /* Nikon's OFF image (kind 0), switching back from text if needed. */
            if (W(value + 12) == 2) { F(0x103fb341u, uint32_t, uint32_t, uint32_t, uint32_t)(value, 0xd1u, 0); W(value + 0x44) = 1; }
            else slv_image(value, 0xd1u);
            crm_value_widget = 0;
        } else {
            if (value != crm_value_widget || (crm_dirty & 2u) || W(value + 12) != 2 || W(value + 8) != CRM_VALUE_SLOT) {
                slv_bind_text(value, CRM_VALUE_SLOT); crm_value_widget = value;
            }
            ndm_row_style(value, CRM_VALUE_SLOT);
        }
    }
    crm_dirty = 0;
}
static void crm_enter(void) { crm_seed(); crm_label_widget = crm_code_widget = crm_value_widget = 0; crm_dirty = 3u; }
/* OK: OFF -> 25% -> 50% -> 75% -> OFF. */
static uint32_t crm_step(void)
{
    __atomic_store_n(&z7_cr_level, (crm_level() + 1u) % CR_LEVELS, __ATOMIC_RELEASE);
    ++z7_crm_steps;
    crm_seed();
    crm_value_widget = 0; crm_dirty = 3u;
    ndm_refresh(CRM_INDEX);
    return 0;
}
/* View all's record (group d), name from CRM_SLOT, d9's events with OK
 * stepping d18. Call after slv_events is built. */
static uint32_t crm_prepare(const uint32_t *c)
{
    if (c[FDM_TEMPLATE * 7 + 6] != FDM_GROUP_ID || c[(FDM_TEMPLATE + 1) * 7 + 6] != FDM_NEXT_ID) return 26;
    for (uint32_t s = 0; s < 3u; ++s) if (W(SLV_LABELS + (CRM_SLOT + s) * 12u)) return 27;
    for (uint32_t i = 0; i < SLV_EVENTS; ++i) for (uint32_t j = 0; j < 4; ++j) {
        uint32_t v = slv_events[i][j];
        crm_events[i][j] = j == 1 && v == (uint32_t)(uintptr_t)slv_toggle ? (uint32_t)(uintptr_t)crm_step : v;
    }
    for (uint32_t j = 0; j < 7; ++j) slv_controls[CRM_INDEX][j] = c[FDM_TEMPLATE * 7 + j];
    slv_controls[CRM_INDEX][0] = CRM_SLOT; slv_controls[CRM_INDEX][1] = 0xffff; slv_controls[CRM_INDEX][2] = 0xffff;
    slv_controls[CRM_INDEX][4] = 0x1a01; slv_controls[CRM_INDEX][5] = 0; slv_controls[CRM_INDEX][6] = FDM_GROUP_ID;
    slv_maps[CRM_INDEX] = (uint32_t)(uintptr_t)crm_events;
    return 0;
}

/* d18 is saved in its own 16-byte file, A:\Z7CRM.DAT, by the module worker
 * after the value has been stable for two worker ticks. No file or a damaged
 * one: OFF. Same format as a16's Z7STK.DAT. */
enum { CRM_MAGIC=0x4d43375au /* "Z7CM" */, CRM_VERSION=1u };
volatile uint32_t z7_crm_loaded, z7_crm_saves, z7_crm_errors;
static uint32_t z7_crm_saved, z7_crm_observed, z7_crm_quiet, z7_crm_retry;
static _Alignas(64) uint32_t z7_crm_record[16];
static const char z7_crm_path[]="A:\\Z7CRM.DAT";
static uint32_t z7_crm_check(uint32_t s) { return CRM_MAGIC^(CRM_VERSION<<8)^s*0x9e3779b1u; }
static void z7_crm_load(void)
{
    z7_crm_loaded=2u;
    uint32_t fd=F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_crm_path,0,0),actual=0;
    if ((int32_t)fd>=0) {
        F(0x101e9f77u,void,void *,uint32_t)(z7_crm_record,sizeof(z7_crm_record));
        uint32_t r=F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_crm_record,sizeof(z7_crm_record),&actual);
        F(0x101e9f77u,void,void *,uint32_t)(z7_crm_record,sizeof(z7_crm_record));
        uint32_t closed=F(0x1027bfcdu,uint32_t,uint32_t)(fd),s=z7_crm_record[2];
        if (!r && !closed && actual==16u && z7_crm_record[0]==CRM_MAGIC && z7_crm_record[1]==CRM_VERSION &&
            s<CR_LEVELS && z7_crm_record[3]==z7_crm_check(s)) { z7_cr_level=s; z7_crm_loaded=1u; }
    }
    z7_crm_saved=z7_crm_observed=z7_cr_level;
}
static void z7_crm_save(void)
{
    uint32_t s=z7_cr_level%CR_LEVELS;
    if (s==z7_crm_saved) return;
    if (s!=z7_crm_observed) { z7_crm_observed=s; z7_crm_quiet=0; return; }
    if (z7_crm_quiet<2u) { ++z7_crm_quiet; return; }
    if (z7_crm_retry) { --z7_crm_retry; return; }
    z7_crm_record[0]=CRM_MAGIC; z7_crm_record[1]=CRM_VERSION; z7_crm_record[2]=s; z7_crm_record[3]=z7_crm_check(s);
    F(0x101e9f39u,void,const void *,uint32_t)(z7_crm_record,sizeof(z7_crm_record));
    uint32_t fd=F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_crm_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_crm_record,16u,&actual);
        uint32_t closed=F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=16u)) r=1u;
    }
    if (!r) { z7_crm_saved=s; ++z7_crm_saves; } else { ++z7_crm_errors; z7_crm_retry=5u; }
}
/* Module worker: load once, save changes. comp_ref.h acts on the level only
 * while the d18 row is published (z7_crm_menu 0). */
__attribute__((noinline)) static void z7_crm_worker(void)
{
    if (!z7_crm_loaded) z7_crm_load();
    z7_crm_save();
}
