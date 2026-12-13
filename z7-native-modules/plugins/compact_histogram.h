/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 WonderLantern (layout and chart design);
 * WonderLanternZ7 contributors (card-module painter).
 *
 * Compact live-view histogram for the original Z7 C 3.80 rear LCD: the Z8
 * C 3.12 compact photo layout (resource 0x1E6F), frame 200x101 -> 162x82 at
 * 466,254 to 628,336, 80 two-pixel columns, background palette 0x2ED (black
 * at 80%), three guides and the frame in 0x2D3. The layout and chart rules
 * are ported from WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604,
 * src/z7_extensions/features/liveview_dual.py (install_monitor_layout),
 * which patches the body firmware's painter at 0x102F15A2. This module never
 * touches firmware code: it puts its own painter in the RAM paint slot
 * (+0x4C) of Nikon's histogram widget while Nikon's painter 0x102F1545 is
 * there, and switches the LCD rectangle in RAM (0xA18273DE) that Nikon's
 * painter, hide path and layout read. The EVF and external outputs keep
 * Nikon's chart. Nikon's sampling, visibility and DISP rules are unchanged.
 *
 * Include after z7_ds_histogram_compact() is defined (display_styles.h).
 */
#ifndef Z7_COMPACT_HISTOGRAM_H
#define Z7_COMPACT_HISTOGRAM_H
#include <stdint.h>

#define CH_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define CH_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define CH_F(a, r, ...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))

#define CH_CONTROL 0xa18273d4u   /* histogram control block; +0x24 widget */
#define CH_RECT 0xa18273deu      /* LCD bounds {x0, y0, x1, y1} (CH_CONTROL + 0x0A) */
#define CH_PARENT 0xa201e3b4u    /* histogram widget's parent */
#define CH_OUTPUT 0xa18237c6u    /* layout byte: 0 LCD */
#define CH_BINS 0xa201df88u      /* 256 native counts */
#define CH_STOCK 0x102f1545u     /* Nikon's histogram painter */
#define CH_FILL 0x102f14c3u      /* fill {x, y, w, h} with a palette entry */
#define CH_HIDE 0x102f14f9u      /* clear descriptor rect + publish, as Nikon hides it */
#define CH_SCALE 0x103ea09fu     /* (3): chart scale the native painter uses */
#define CH_PUBLISH 0x103fcb47u
#define CH_SET_PAINTER 0x104bcb3du

enum { CH_LEFT = 466, CH_TOP = 254, CH_RIGHT = 628, CH_BOTTOM = 336,
       CH_WIDTH = CH_RIGHT - CH_LEFT, CH_HEIGHT = CH_BOTTOM - CH_TOP, CH_INNER = CH_HEIGHT - 2,
       CH_COLUMNS = (CH_WIDTH - 2) / 2, CH_GUIDE_STEP = (CH_WIDTH - 2) / 4,
       CH_BACKGROUND = 0x2ed, CH_GUIDES = 0x2d3, CH_FOREGROUND = 1,
       CH_STOCK_LEFT = 475, CH_STOCK_TOP = 269, CH_STOCK_RIGHT = 675, CH_STOCK_BOTTOM = 370 };

/* FNV-1a over the firmware this file calls or relies on (stock MAIN C 3.80;
 * tools/audit_z7_type_a_horizon.py recomputes it). */
#define CH_FIRMWARE_HASH 0x52c05eebu
static const uint32_t ch_spans[][2] = {
    {0x102f14c2u, 0x36u},   /* fill */
    {0x102f14f8u, 0x4cu},   /* hide: descriptor rect, clear, publish */
    {0x102f1544u, 0x274u},  /* Nikon's painter: rect at CONTROL+0x0A, bins, scale(3), +0x28, publish */
    {0x103ea09eu, 0x0au},   /* scale getter entry */
    {0x103ea49cu, 0x04u},   /* scale getter literal: 0xA201D308 */
    {0x103fcb46u, 0x10u},   /* PUBLISH */
    {0x104bcb3cu, 0x06u},   /* painter setter */
    {0x1064d68cu, 0x04u},   /* descriptor 31 -> 0xA1827404 (word 0x1064D610 + 31 * 4) */
};
enum { CH_UNCHECKED, CH_READY, CH_FIRMWARE };
volatile uint32_t z7_ch_status, z7_ch_installs, z7_ch_restores, z7_ch_paints, z7_ch_draws;
volatile uint32_t z7_ch_hides, z7_ch_stock, z7_ch_layouts;

static uint32_t ch_firmware_matches(void)
{
    uint32_t hash = 2166136261u;
    for (uint32_t s = 0; s < sizeof(ch_spans) / sizeof(ch_spans[0]); ++s)
        for (uint32_t i = 0; i < ch_spans[s][1]; ++i)
            hash = (hash ^ *(volatile const uint8_t *)(uintptr_t)(ch_spans[s][0] + i)) * 16777619u;
    return hash == CH_FIRMWARE_HASH && CH_W(0xa1827404u + 0x2c) == CH_CONTROL;
}
static uint32_t ch_ready(void)
{
    if (z7_ch_status == CH_UNCHECKED) z7_ch_status = ch_firmware_matches() ? CH_READY : CH_FIRMWARE;
    return z7_ch_status == CH_READY;
}

static uint32_t ch_bounds_are(int x0, int y0, int x1, int y1)
{
    const volatile int16_t *r = (const volatile int16_t *)(uintptr_t)CH_RECT;
    return r[0] == x0 && r[1] == y0 && r[2] == x1 && r[3] == y1;
}
static void ch_set_bounds(int x0, int y0, int x1, int y1)
{
    volatile int16_t *r = (volatile int16_t *)(uintptr_t)CH_RECT;
    r[0] = (int16_t)x0; r[1] = (int16_t)y0; r[2] = (int16_t)x1; r[3] = (int16_t)y1;
}

static void ch_fill(int x, int y, int w, int h, uint32_t color)
{
    _Alignas(4) int16_t rect[4] = {(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h};
    CH_F(CH_FILL, void, const int16_t *, uint32_t)(rect, color);
}

/* n * CH_INNER / d for n < d, without a runtime divider (one per column). */
static uint32_t ch_height(uint32_t peak, uint32_t scale)
{
    if (peak >= scale) return CH_INNER;
    while (scale > 0x01ffffffu) { scale >>= 1; peak >>= 1; }
    uint32_t n = peak * CH_INNER, q = 0, r = 0;
    for (int bit = 31; bit >= 0; --bit) {
        r = (r << 1) | ((n >> bit) & 1u);
        if (r >= scale) { r -= scale; q |= 1u << bit; }
    }
    return q;
}

static uint32_t ch_stock(uint32_t widget, uint32_t b, uint32_t c, uint32_t d)
{
    ++z7_ch_stock;
    return CH_F(CH_STOCK, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t)(widget, b, c, d);
}

/* The histogram widget's paint callback while Compact is selected; Nikon
 * calls it from the GUI paint walk with the graphics lock held. */
static uint32_t ch_paint(uint32_t widget, uint32_t b, uint32_t c, uint32_t d)
{
    ++z7_ch_paints;
    if (!ch_ready() || !z7_ds_histogram_compact() || CH_B(CH_OUTPUT) != 0 ||
        !ch_bounds_are(CH_LEFT, CH_TOP, CH_RIGHT, CH_BOTTOM))
        return ch_stock(widget, b, c, d);
    uint32_t scale = CH_F(CH_SCALE, uint32_t, uint32_t)(3);
    if (!CH_W(widget + 0x28)) {
        /* Hidden: Nikon's own clear of the (compact) rectangle. */
        CH_F(CH_HIDE, void, uint32_t, uint32_t, uint32_t)(0x1f, 0, 0x2eb);
        ++z7_ch_hides;
        return 1;
    }
    /* Nikon's transparent clear also erases the previous bars each frame. */
    ch_fill(CH_LEFT, CH_TOP, CH_WIDTH, CH_HEIGHT,
            z7_ds_histogram_clear() && !CH_B(0xa201d510u) ? 0x2ebu : CH_BACKGROUND);
    for (int i = 1; i < 4; ++i) ch_fill(CH_LEFT + 1 + CH_GUIDE_STEP * i, CH_TOP, 1, CH_HEIGHT, CH_GUIDES);
    if (scale) {
        const volatile uint32_t *bins = (const volatile uint32_t *)(uintptr_t)CH_BINS;
        uint32_t bin = 0;
        for (int column = 0; column < CH_COLUMNS; ++column) {
            uint32_t end = (uint32_t)(column + 1) * 256u / CH_COLUMNS, peak = 0;
            for (; bin < end; ++bin) if (bins[bin] > peak) peak = bins[bin];
            if (!peak) continue;
            uint32_t height = ch_height(peak, scale);
            if (height < 1) height = 1;
            ch_fill(CH_LEFT + 1 + 2 * column, CH_BOTTOM - 1 - (int)height, 2, (int)height, CH_FOREGROUND);
        }
    }
    ch_fill(CH_LEFT, CH_TOP, CH_WIDTH, 1, CH_GUIDES);
    ch_fill(CH_LEFT, CH_BOTTOM - 1, CH_WIDTH, 1, CH_GUIDES);
    ch_fill(CH_LEFT, CH_TOP + 1, 1, CH_INNER, CH_GUIDES);
    ch_fill(CH_RIGHT - 1, CH_TOP + 1, 1, CH_INNER, CH_GUIDES);
    CH_F(CH_PUBLISH, void, unsigned)(0);
    ++z7_ch_draws;
    return 1;
}

/* GUI task, start of every paint (graphics lock held). Keeps the LCD
 * rectangle and the widget's paint slot on the selected style. Only Nikon's
 * stock rectangle and painter, or ours, are ever replaced. */
static void ch_before_paint(void)
{
    uint32_t want = z7_ds_histogram_compact() && ch_ready();
#ifdef Z7_HISTOGRAM_CLEAR
    static uint32_t last_clear;
    uint32_t clear = z7_ds_histogram_clear() && !CH_B(0xa201d510u);
#endif
    uint32_t widget = CH_W(CH_CONTROL + 0x24);
    uint32_t usable = widget >= 0xa0000000u && widget < 0xb0000000u && !(widget & 3u) &&
                      CH_W(widget + 0x48) == CH_PARENT;
    uint32_t stock = ch_bounds_are(CH_STOCK_LEFT, CH_STOCK_TOP, CH_STOCK_RIGHT, CH_STOCK_BOTTOM);
    uint32_t compact = ch_bounds_are(CH_LEFT, CH_TOP, CH_RIGHT, CH_BOTTOM);
    if ((want && stock) || (!want && compact)) {
        /* A chart on the LCD now is in the old rectangle: clear it the way
         * Nikon hides it, then let the widget repaint in the new one. */
        if (usable && !CH_B(CH_OUTPUT) && CH_W(widget + 0x28))
            CH_F(CH_HIDE, void, uint32_t, uint32_t, uint32_t)(0x1f, 0, 0x2eb);
        if (want) ch_set_bounds(CH_LEFT, CH_TOP, CH_RIGHT, CH_BOTTOM);
        else ch_set_bounds(CH_STOCK_LEFT, CH_STOCK_TOP, CH_STOCK_RIGHT, CH_STOCK_BOTTOM);
        if (usable) { CH_W(widget + 0x44) = 1; CH_W(CH_PARENT + 0x44) = 1; }
        ++z7_ch_layouts;
    }
    if (!usable) return;
#ifdef Z7_HISTOGRAM_CLEAR
    if (want && !CH_B(CH_OUTPUT) && clear != last_clear) {
        CH_W(widget + 0x44) = 1; CH_W(CH_PARENT + 0x44) = 1;
    }
    last_clear = clear;
#endif
    uint32_t slot = CH_W(widget + 0x4c), ours = (uint32_t)(uintptr_t)ch_paint;
    if (want && slot == CH_STOCK) {
        CH_F(CH_SET_PAINTER, uint32_t, uint32_t, uint32_t)(widget, ours);
        ++z7_ch_installs;
    } else if (!want && slot == ours) {
        CH_F(CH_SET_PAINTER, uint32_t, uint32_t, uint32_t)(widget, CH_STOCK);
        ++z7_ch_restores;
    }
}
#endif
