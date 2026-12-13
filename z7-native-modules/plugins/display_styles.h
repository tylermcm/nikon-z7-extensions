/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 *
 * Display styles: WonderLantern's Type A virtual horizon (type_a_horizon.h,
 * flag Z7_TYPE_A_HORIZON) and compact live-view histogram
 * (compact_histogram.h, flag Z7_COMPACT_HISTOGRAM) as choices on the
 * Display settings preset pages, after "Virtual horizon":
 *
 *   Horizon (all pages)          Z7 | Z8     Z7 = Nikon's, Z8 = Type A
 *   Histogram (all pages)        Z7 | Z8     Z7 = Nikon's, Z8 = compact
 *
 * Both apply to every DISP page and to Nikon's own pages (Custom pages OFF).
 * Default Z7 (Nikon's own). Saved in A:\Z7DSTY.DAT (16-byte record, written by
 * the module worker after two quiet ticks), not in the display journal, so a
 * module without these flags still reads its journal. A firmware mismatch
 * keeps Nikon's style and the row cannot change.
 *
 * Ported from WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604; see
 * notes/TYPE_A_HORIZON.md.
 */
#ifndef Z7_DISPLAY_STYLES_H
#define Z7_DISPLAY_STYLES_H
#include <stdint.h>
#if defined(Z7_LCD_HISTOGRAM_PRESETS) || defined(Z7_HIGHLIGHT_PREFERENCES)
#error Display style rows are laid out for the five-row daily preset page only
#endif

#define DS_HORIZON 1u
#define DS_HISTOGRAM 2u
#ifdef Z7_HISTOGRAM_CLEAR
#define DS_CLEAR 4u
#else
#define DS_CLEAR 0u
#endif
#define DS_ROW_HORIZON 7u    /* logical rows of view 1 (lcd_release_policy.h) */
#define DS_ROW_HISTOGRAM 8u
#if defined(Z7_TYPE_A_HORIZON) && defined(Z7_COMPACT_HISTOGRAM)
#define DS_BUILT (DS_HORIZON | DS_HISTOGRAM | DS_CLEAR)
#elif defined(Z7_TYPE_A_HORIZON)
#define DS_BUILT DS_HORIZON
#else
#define DS_BUILT DS_HISTOGRAM
#endif

volatile uint32_t z7_ds_style;       /* DS_* bits: 0 = Nikon's style everywhere */
volatile uint32_t z7_ds_available;   /* DS_* bits whose firmware fingerprint matched */
volatile uint32_t z7_ds_loaded, z7_ds_saves, z7_ds_errors;
static uint32_t z7_ds_saved, z7_ds_observed, z7_ds_quiet, z7_ds_retry;
static _Alignas(64) uint32_t z7_ds_record[16];
static const char z7_ds_path[] = "A:\\Z7DSTY.DAT";
#define DS_MAGIC 0x5344375au   /* "Z7DS" */
#define DS_F(a, r, ...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))

static inline uint32_t z7_ds_horizon_type_a(void) { return z7_ds_style & z7_ds_available & DS_HORIZON; }
static inline uint32_t z7_ds_histogram_compact(void) { return z7_ds_style & z7_ds_available & DS_HISTOGRAM; }
static inline uint32_t z7_ds_histogram_clear(void)
{
#ifdef Z7_HISTOGRAM_CLEAR
    return z7_ds_histogram_compact() && (z7_ds_style & DS_CLEAR);
#else
    return 0;
#endif
}

#ifdef Z7_TYPE_A_HORIZON
#include "type_a_horizon.h"
#endif
#ifdef Z7_COMPACT_HISTOGRAM
#include "compact_histogram.h"
#endif

static uint32_t z7_ds_check(uint32_t s) { return DS_MAGIC ^ (1u << 8) ^ s * 0x9e3779b1u; }

/* Module init: fingerprints, then the saved choice. No file or a bad record:
 * Nikon's styles. Cannot fail the module. */
static void z7_ds_prepare(void)
{
    uint32_t available = 0;
#ifdef Z7_TYPE_A_HORIZON
    if (tah_ready()) available |= DS_HORIZON;
#endif
#ifdef Z7_COMPACT_HISTOGRAM
    if (ch_ready()) available |= DS_HISTOGRAM;
#endif
    z7_ds_available = available;
    z7_ds_loaded = 2;
    uint32_t fd = DS_F(0x1027bfa3u, uint32_t, const char *, uint32_t, uint32_t)(z7_ds_path, 0, 0), actual = 0;
    if ((int32_t)fd >= 0) {
        DS_F(0x101e9f77u, void, void *, uint32_t)(z7_ds_record, sizeof(z7_ds_record));
        uint32_t r = DS_F(0x1027c019u, uint32_t, uint32_t, void *, uint32_t, uint32_t *)(fd, z7_ds_record, sizeof(z7_ds_record), &actual);
        DS_F(0x101e9f77u, void, void *, uint32_t)(z7_ds_record, sizeof(z7_ds_record));
        uint32_t closed = DS_F(0x1027bfcdu, uint32_t, uint32_t)(fd), s = z7_ds_record[2];
        if (!r && !closed && actual == 16u && z7_ds_record[0] == DS_MAGIC && z7_ds_record[1] == 1u &&
            !(s & ~(DS_HORIZON | DS_HISTOGRAM | DS_CLEAR)) &&
            (!(s & DS_CLEAR) || (s & DS_HISTOGRAM)) && z7_ds_record[3] == z7_ds_check(s)) {
            z7_ds_style = s & DS_BUILT;
            z7_ds_loaded = 1;
        }
    }
    z7_ds_saved = z7_ds_observed = z7_ds_style;
}

/* Module worker: save a changed choice once it has been stable for two ticks. */
static void z7_ds_worker(void)
{
    uint32_t s = z7_ds_style;
    if (s == z7_ds_saved) return;
    if (s != z7_ds_observed) { z7_ds_observed = s; z7_ds_quiet = 0; return; }
    if (z7_ds_quiet < 2u) { ++z7_ds_quiet; return; }
    if (z7_ds_retry) { --z7_ds_retry; return; }
    z7_ds_record[0] = DS_MAGIC; z7_ds_record[1] = 1u; z7_ds_record[2] = s; z7_ds_record[3] = z7_ds_check(s);
    DS_F(0x101e9f39u, void, const void *, uint32_t)(z7_ds_record, sizeof(z7_ds_record));
    uint32_t fd = DS_F(0x1027c0dbu, uint32_t, const char *, uint32_t)(z7_ds_path, 0), actual = 0, r = fd;
    if ((int32_t)fd >= 0) {
        r = DS_F(0x1027c049u, uint32_t, uint32_t, const void *, uint32_t, uint32_t *)(fd, z7_ds_record, 16u, &actual);
        uint32_t closed = DS_F(0x1027bfcdu, uint32_t, uint32_t)(fd);
        if (!r && (closed || actual != 16u)) r = 1;
    }
    if (!r) { z7_ds_saved = s; ++z7_ds_saves; } else { ++z7_ds_errors; z7_ds_retry = 5; }
}

/* Settings menu, view 1 (a preset page): logical rows 7 and 8. */
static uint32_t z7_ds_menu_bit(uint32_t row)
{
    return (row == DS_ROW_HORIZON ? DS_HORIZON : row == DS_ROW_HISTOGRAM ? DS_HISTOGRAM : 0u) & DS_BUILT;
}
static uint32_t z7_ds_menu_row(uint32_t row) { return z7_ds_menu_bit(row) != 0; }
static const char *z7_ds_menu_label(uint32_t row)
{
    return z7_ds_menu_bit(row) == DS_HORIZON ? "Horizon (all pages)" : "Histogram (all pages)";
}
/* Both values measured inside the ink width of "Card" (75 px). */
static const char *z7_ds_menu_value(uint32_t row)
{
    return z7_ds_style & z7_ds_available & z7_ds_menu_bit(row) ? "Z8" : "Z7";
}
static void z7_ds_menu_next(uint32_t row)
{
    uint32_t bit = z7_ds_menu_bit(row) & z7_ds_available;
#ifdef Z7_HISTOGRAM_CLEAR
    if (bit == DS_HISTOGRAM) {
        uint32_t s = z7_ds_style;
        uint32_t next = !(s & DS_HISTOGRAM) ? DS_HISTOGRAM :
                        !(s & DS_CLEAR) ? DS_HISTOGRAM | DS_CLEAR : 0u;
        z7_ds_style = (s & ~(DS_HISTOGRAM | DS_CLEAR)) | next;
        return;
    }
#endif
    if (bit) __atomic_xor_fetch(&z7_ds_style, bit, __ATOMIC_ACQ_REL);
}

/* GUI paint hook, after the combined module's own before-paint work. */
static void z7_ds_before_paint(void)
{
#ifdef Z7_TYPE_A_HORIZON
    tah_before_paint();
#endif
#ifdef Z7_COMPACT_HISTOGRAM
    ch_before_paint();
#endif
}
#endif
