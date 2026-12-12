/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * f2 Custom control assignment roles "AF-area mode" and "AF-area mode +
 * AF-ON" (Z8-style, notes/NATIVE_MENU_PLACEMENT.md decision 7): state, file
 * and the hold runtime. The f2 rows are af_area_roles_menu.h.
 *
 * Per button (Fn1, Fn2, AF-ON, sub-selector center, movie record) a kind and
 * an AF-area mode:
 *   kind 1 "AF-area mode": Nikon's role is None (0). While the button is held
 *     on the photo shooting screen the AF-area mode is the chosen one; on
 *     release the earlier mode comes back.
 *   kind 2 is reserved for "AF-area mode + AF-ON" and rejected in this build.
 *     The stock assignment value alone does not prove area-before-AF activation.
 *   Every supported button exposes kind 1 only.
 * The supported kind acts only while Nikon's property is None (0); a
 * different role chosen in f2 clears it (af_area_roles_menu.h).
 *
 * Runtime: GUI task, once per shooting-display update (readouts_before),
 * polling Nikon's switch words as af_shortcut_runtime.h does. A press counts
 * only on the photo shooting screen: no GUI page over it (Nikon's page count
 * 0x10406238, the test f9 uses; not the LCD/EVF layout byte 0xA18237C6) and
 * photo mode (0x138D == 0), and not during a pixel-shift series. The write
 * goes through af_area_native.h (the menu's focus-mode rules, read back).
 * Release puts the earlier mode back if the mode is still ours and allowed.
 * A press shorter than one GUI update can be missed. Kind 2 is disabled:
 * polling cannot establish area-before-AF ordering (notes/F2_AF_AREA_ROLES.md).
 *
 * Saved in its own file A:\Z7AFR.DAT (16 bytes: magic, version, state,
 * check), read once when the module loads and written by the resident worker
 * after a change. No file or a bad record: every button OFF (kind 0).
 */
#ifndef Z7_AF_AREA_ROLES_H
#define Z7_AF_AREA_ROLES_H
#include "af_area_native.h"

enum { AFR_FN1, AFR_FN2, AFR_AF_ON, AFR_SSC, AFR_MOVIE, AFR_BUTTONS };
enum { AFR_OFF = 0u, AFR_AREA = 1u, AFR_AREA_AF_ON = 2u };
#define AFR_AREAS 6u
#define AFR_ROLE_NONE 0u
#define AFR_ROLE_AF_ON 8u
#define AFR_BITS 5u                  /* per button: kind (2 bits), area row (3 bits) */
#define AFR_DEFAULTS 0x00421084u     /* every button kind 0, area row 1 (Single-point AF) */
#define AFR_DEFAULT_AREA 1u
#define AFR_MAGIC 0x5241375au        /* "Z7AR" */
#define AFR_VERSION 1u
#define AFR_F(a, r, ...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
#define AFR_W(a) (*(volatile uint32_t *)(uintptr_t)(a))

/* f2 properties (af_shortcut_runtime.h, measured in Nikon's menu), switch
 * words and bits (assisted QEMU, af_shortcut_runtime.h): Fn1 SW0 0x4000,
 * Fn2 SW2 0x4000, AF-ON SW0 0x200000, sub-selector center SW2 0x8000,
 * movie record SW1 0x2000. */
static const uint16_t z7_afr_property[AFR_BUTTONS] = {0x1048u, 0x104cu, 0x1050u, 0x1054u, 0x1057u};
static const uint32_t z7_afr_word[AFR_BUTTONS] = {0xa1f90aa4u, 0xa1f90accu, 0xa1f90aa4u, 0xa1f90accu, 0xa1f90ab8u};
static const uint32_t z7_afr_mask[AFR_BUTTONS] = {0x4000u, 0x4000u, 0x200000u, 0x8000u, 0x2000u};
/* Rows of Nikon's AF-area mode page (0x85) and the values they write. */
static const uint8_t z7_afr_value[AFR_AREAS] = {AF_AREA_PINPOINT, AF_AREA_SINGLE, AF_AREA_DYNAMIC,
                                                AF_AREA_WIDE_S, AF_AREA_WIDE_L, AF_AREA_AUTO};
/* {address, word}: stock C 3.80 code the runtime calls. */
static const uint32_t z7_afr_stock[][2] = {
    {0x104065a4u, 0xbf03f5ceu}, {0x104065b0u, 0xbe1df5cfu},                                 /* get, set */
    {0x10406238u, 0x68004801u}, {0x1040623cu, 0xbe93f6deu}, {0x10406240u, 0xa181f91cu},     /* page count */
    {0x1015ba54u, 0xa128bbe0u}, {0x1015ba58u, 0x32f9f640u}, {0x1015ba5cu, 0xba49f014u},     /* photo/movie */
};

volatile uint32_t z7_afr_state = AFR_DEFAULTS;
volatile uint32_t z7_afr_ready;                  /* 1 once the f2 rows are published */
volatile uint32_t z7_afr_held;                   /* button + 1 while a hold is the module's */
volatile uint32_t z7_afr_presses, z7_afr_applied, z7_afr_refused, z7_afr_restored, z7_afr_why, z7_afr_resets;
static uint32_t afr_previous, afr_saved_area, afr_applied_area;   /* applied: value + 1, 0 nothing owed */

static uint32_t afr_kind(uint32_t s, uint32_t b) { return s >> (AFR_BITS * b) & 3u; }
static uint32_t afr_area(uint32_t s, uint32_t b) { return s >> (AFR_BITS * b + 2u) & 7u; }
static uint32_t afr_with(uint32_t s, uint32_t b, uint32_t kind, uint32_t area)
{
    return (s & ~(0x1fu << (AFR_BITS * b))) | ((kind | area << 2) << (AFR_BITS * b));
}
static uint32_t afr_valid(uint32_t s)
{
    if (s >> (AFR_BITS * AFR_BUTTONS)) return 0;
    for (uint32_t b = 0; b < AFR_BUTTONS; ++b)
        if (afr_kind(s, b) > AFR_AREA || afr_area(s, b) >= AFR_AREAS) return 0;
    return afr_kind(s, AFR_MOVIE) != AFR_AREA_AF_ON;
}
static uint32_t afr_role(uint32_t kind) { (void)kind; return AFR_ROLE_NONE; }
static uint32_t afr_state(void) { return __atomic_load_n(&z7_afr_state, __ATOMIC_ACQUIRE); }
/* The button's kind while Nikon's property still holds its role, else 0. */
static uint32_t afr_checked(uint32_t b)
{
    uint32_t k = afr_kind(afr_state(), b);
    return k == AFR_AREA && z7_af_get(z7_afr_property[b]) == AFR_ROLE_NONE ? k : 0;
}
/* As afr_checked, once the f2 rows are published (z7_afr_ready). */
static uint32_t z7_afr_active(uint32_t b)
{
    return __atomic_load_n(&z7_afr_ready, __ATOMIC_ACQUIRE) ? afr_checked(b) : 0;
}
/* Menu (GUI task) only: the one writer of the state besides load and reset. */
static void z7_afr_set(uint32_t b, uint32_t kind, uint32_t area)
{
    __atomic_store_n(&z7_afr_state, afr_with(afr_state(), b, kind, area), __ATOMIC_RELEASE);
}
/* f9 (af_on_function.h, input task) stands aside while the AF-ON button
 * has a role here. */
static uint32_t z7_afr_owns_af_on(void) { return z7_afr_active(AFR_AF_ON) != 0; }
__attribute__((noinline,used)) static uint32_t z7_afr_matches(void)
{
    for (uint32_t i = 0; i < sizeof(z7_afr_stock) / sizeof(z7_afr_stock[0]); ++i)
        if (AFR_W(z7_afr_stock[i][0]) != z7_afr_stock[i][1]) return 1u + i;
    return z7_af_area_matches() ? 0u : 0x100u;
}

/* Nikon's GUI page stack (0xA181F91C: stride, capacity, count, data), read
 * as settings_menu_policy.h's sm_before does. */
#define AFR_ZERO 0xa1833548u     /* page zero: the module's own page (settings_menu_policy.h) */
static uint32_t afr_ram(uint32_t p, uint32_t n)
{
    return !(p & 3u) && p >= 0xa1800000u && n <= 0x100000u && p <= 0xc0000000u - n;
}
static uint32_t afr_stack(uint32_t *data, uint32_t *stride)
{
    uint32_t pages = AFR_W(0xa181f91cu);
    if (!afr_ram(pages, 16)) return 0xffffffffu;
    uint32_t s = AFR_W(pages), count = AFR_W(pages + 8), d = AFR_W(pages + 12);
    if (s < 4u || s > 1024u || count > 20u || count > AFR_W(pages + 4) || (count && !afr_ram(d, count * s))) return 0xffffffffu;
    *data = d; *stride = s;
    return count;
}
/* 1 when `object` is on the stack, or when the stack cannot be read. */
static uint32_t afr_on_stack(uint32_t object)
{
    uint32_t data = 0, stride = 0, count = afr_stack(&data, &stride);
    if (count == 0xffffffffu) return 1;
    for (uint32_t i = 0; i < count; ++i) if (AFR_W(data + i * stride) == object) return 1;
    return 0;
}
static uint32_t afr_top(void)
{
    uint32_t data = 0, stride = 0, count = afr_stack(&data, &stride);
    return count && count != 0xffffffffu ? AFR_W(data + (count - 1u) * stride) : 0;
}
/* The AF-area sub-page (af_area_roles_menu.h) borrows page zero while it is
 * open. Every opener of the module's pages (sm_open, np_open_sound,
 * z7_pn_photo_open) calls this first: once page zero is off the stack, the
 * module's callbacks and meta go back. GUI task only. */
static uint32_t afr_zero_ours, afr_zero_saved_callbacks, afr_zero_saved_meta;
volatile uint32_t z7_afr_releases;
static void z7_afr_release(void)
{
    uint32_t ours = afr_zero_ours;
    if (!ours || AFR_W(AFR_ZERO + 16) != ours || afr_on_stack(AFR_ZERO)) return;
    AFR_W(AFR_ZERO + 40) = afr_zero_saved_meta;
    __asm__ volatile("dmb sy" ::: "memory");
    AFR_W(AFR_ZERO + 16) = afr_zero_saved_callbacks;
    ++z7_afr_releases;
}

/* z7_afr_why: what the last press did. 0 applied. */
enum { AFR_WHY_CONTEXT = 1u, AFR_WHY_REFUSED = 2u, AFR_WHY_ALREADY = 3u };
static uint32_t afr_buttons_now(void)
{
    uint32_t now = 0;
    for (uint32_t b = 0; b < AFR_BUTTONS; ++b) if (AFR_W(z7_afr_word[b]) & z7_afr_mask[b]) now |= 1u << b;
    return now;
}
/* The photo shooting screen: no menu, playback or other page over it. */
static uint32_t afr_shooting(void)
{
    if (AFR_F(0x10406239u, uint32_t, void)()) return 0;
    if (AFR_F(0x1015ba57u, uint32_t, uint32_t)(0x138du) != 0) return 0;
#ifdef Z7_PIXEL_NIKON_MENU
    if (z7_pn_busy()) return 0;
#endif
    return 1;
}
/* Give back what the press changed, if the mode is still ours. */
static void afr_restore(void)
{
    uint32_t applied = afr_applied_area, saved = afr_saved_area;
    if (!applied) return;
    if (z7_af_get(AF_PROP_AREA) != applied - 1u || saved == applied - 1u) { afr_applied_area = 0; return; }
    if (z7_af_area_apply(saved) == AF_APPLY_SET) { afr_applied_area = 0; ++z7_afr_restored; }
    /* Keep the debt on a refusal or failed readback; retry before another hold. */
}
/* GUI task, once per shooting-display update. */
__attribute__((noinline,used)) static void z7_afr_tick(void)
{
    if (!__atomic_load_n(&z7_afr_ready, __ATOMIC_ACQUIRE)) return;
    z7_afr_release();
    uint32_t now = afr_buttons_now(), edges = now & ~afr_previous;
    afr_previous = now;
    uint32_t held = z7_afr_held;
    if (held) {
        if ((now & (1u << (held - 1u))) && z7_afr_active(held - 1u) && afr_shooting()) return;
        afr_restore();
        if (afr_applied_area) return;
        __atomic_store_n(&z7_afr_held, 0u, __ATOMIC_RELEASE);
        return;
    }
    for (uint32_t b = 0; b < AFR_BUTTONS && edges; ++b) {
        if (!(edges & (1u << b)) || !z7_afr_active(b)) continue;
        ++z7_afr_presses;
        if (!afr_shooting()) { z7_afr_why = AFR_WHY_CONTEXT; return; }
        uint32_t value = z7_afr_value[afr_area(afr_state(), b)], before = z7_af_get(AF_PROP_AREA);
        uint32_t r = z7_af_area_apply(value);
        if (r == AF_APPLY_SET) { afr_saved_area = before; afr_applied_area = value + 1u; ++z7_afr_applied; z7_afr_why = 0; }
        else if (r == AF_APPLY_ALREADY) { afr_applied_area = 0; z7_afr_why = AFR_WHY_ALREADY; }
        else { ++z7_afr_refused; z7_afr_why = AFR_WHY_REFUSED; return; }
        __atomic_store_n(&z7_afr_held, b + 1u, __ATOMIC_RELEASE);
        return;
    }
}
/* Custom Settings > Reset custom settings (native_display_menu.h ncr_yes):
 * every button back to OFF. Nikon's reset sets the f2 roles itself. */
__attribute__((noinline,used)) static void z7_afr_reset(void)
{
    __atomic_store_n(&z7_afr_state, AFR_DEFAULTS, __ATOMIC_RELEASE);
    ++z7_afr_resets;
}

static const char z7_afr_path[] = "A:\\Z7AFR.DAT";
static _Alignas(64) uint32_t z7_afr_record[16];
static uint32_t afr_saved = AFR_DEFAULTS, afr_observed = AFR_DEFAULTS, afr_quiet, afr_retry;
volatile uint32_t z7_afr_loaded, z7_afr_saves, z7_afr_errors;
static uint32_t afr_check(uint32_t s) { return AFR_MAGIC ^ (AFR_VERSION << 8) ^ s * 0x9e3779b1u ^ 0x5a5a5a5au; }
/* Module init, once (as z7_ds_prepare). Cannot fail the module. */
static void z7_afr_prepare(void)
{
    z7_afr_loaded = 2;
    uint32_t fd = AFR_F(0x1027bfa3u, uint32_t, const char *, uint32_t, uint32_t)(z7_afr_path, 0, 0), actual = 0;
    if ((int32_t)fd >= 0) {
        AFR_F(0x101e9f77u, void, void *, uint32_t)(z7_afr_record, sizeof(z7_afr_record));
        uint32_t r = AFR_F(0x1027c019u, uint32_t, uint32_t, void *, uint32_t, uint32_t *)(fd, z7_afr_record, sizeof(z7_afr_record), &actual);
        AFR_F(0x101e9f77u, void, void *, uint32_t)(z7_afr_record, sizeof(z7_afr_record));
        uint32_t closed = AFR_F(0x1027bfcdu, uint32_t, uint32_t)(fd), s = z7_afr_record[2];
        if (!r && !closed && actual == 16u && z7_afr_record[0] == AFR_MAGIC && z7_afr_record[1] == AFR_VERSION &&
            afr_valid(s) && z7_afr_record[3] == afr_check(s)) {
            __atomic_store_n(&z7_afr_state, s, __ATOMIC_RELEASE);
            z7_afr_loaded = 1;
        }
    }
    afr_saved = afr_observed = afr_state();
}
/* Resident worker: save a changed state once it has been stable for two ticks. */
__attribute__((noinline,used)) static void z7_afr_worker(void)
{
    uint32_t s = afr_state();
    if (!afr_valid(s) || s == afr_saved) return;
    if (s != afr_observed) { afr_observed = s; afr_quiet = 0; return; }
    if (afr_quiet < 2u) { ++afr_quiet; return; }
    if (afr_retry) { --afr_retry; return; }
    z7_afr_record[0] = AFR_MAGIC; z7_afr_record[1] = AFR_VERSION; z7_afr_record[2] = s; z7_afr_record[3] = afr_check(s);
    AFR_F(0x101e9f39u, void, const void *, uint32_t)(z7_afr_record, sizeof(z7_afr_record));
    uint32_t fd = AFR_F(0x1027c0dbu, uint32_t, const char *, uint32_t)(z7_afr_path, 0), actual = 0, r = fd;
    if ((int32_t)fd >= 0) {
        r = AFR_F(0x1027c049u, uint32_t, uint32_t, const void *, uint32_t, uint32_t *)(fd, z7_afr_record, 16u, &actual);
        uint32_t closed = AFR_F(0x1027bfcdu, uint32_t, uint32_t)(fd);
        if (!r && (closed || actual != 16u)) r = 1;
    }
    if (!r) { afr_saved = s; ++z7_afr_saves; } else { ++z7_afr_errors; afr_retry = 5; }
}
#endif
