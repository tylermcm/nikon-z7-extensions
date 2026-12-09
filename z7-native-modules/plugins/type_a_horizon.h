/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 WonderLantern (level geometry and inks);
 * WonderLanternZ7 contributors (card-module painter).
 *
 * Type A virtual horizon (the Z8 C 3.12 look) for the original Z7 C 3.80,
 * drawn by the card module on the photo LCD (720x480) and EVF (1280x960) GUI
 * canvases. The level geometry, tagged inks and HUD-priority rule are ported
 * from WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604,
 * src/z7_extensions/features/display_type_a_z7.c. That release patches the
 * body firmware's horizon painter; this module never touches firmware code.
 * It puts its painter in the RAM paint slot (+0x4C) of Nikon's horizon
 * controller widget, which Nikon itself fills with 0x104663A3 when it lays the
 * horizon out (0x102F57CA), and puts Nikon's painter back whenever the style
 * is Nikon or the firmware does not match.
 *
 * Why WonderLantern's card version (v2.0, 10e2142) lagged, and what differs:
 * - Their card code and data lived at 0xA9700000, which the firmware's
 *   cache-range table (0xA29DBF18) lists as not cached, so every instruction
 *   and literal fetch of the painter went to DRAM. This module runs from the
 *   cached native heap.
 * - Every paint and every clear scanned the whole 720x480 canvas (345,600
 *   pixel reads) to erase the previous level. Here each canvas keeps the last
 *   attitude it was drawn with and only those strokes are erased; each pixel
 *   is still checked against the overlay's own tagged inks.
 * - A paint whose canvas and rounded attitude are unchanged and whose strokes
 *   are intact draws nothing and publishes nothing.
 * Both steps leave exactly one PUBLISH(0) per changed level, like Nikon's own
 * painter.
 *
 * Include after z7_ds_horizon_type_a() is defined (display_styles.h).
 */
#ifndef Z7_TYPE_A_HORIZON_H
#define Z7_TYPE_A_HORIZON_H
#include <stdint.h>

#define TAH_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define TAH_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define TAH_F(a, r, ...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))

#define TAH_MODE 0xa18293e4u        /* horizon output mode: 1 LCD, 2 external, 3 EVF */
#define TAH_OUTPUT 0xa18237c6u      /* layout byte: 0 LCD, 1 external, 2 EVF */
#define TAH_DISP 0xa201d65au        /* photo DISP page (0xA201D4D0 + 0x18A); 3 = horizon */
#define TAH_CONTROLLER 0xa18293e8u  /* horizon controller widget (0x1046537A(0)) */
#define TAH_MOVIE 0xa24e1e00u
#define TAH_LCD_BUFFER 0xa1821374u  /* GUI surface handle shared by LCD and EVF */
#define TAH_STOCK 0x104663a3u       /* Nikon's horizon painter */
#define TAH_SET_PAINTER 0x104bcb3du /* widget +0x4C setter Nikon uses */
#define TAH_SIZE 0x103fa36bu
#define TAH_SYNC 0x103fa747u
#define TAH_PUBLISH 0x103fcb47u
#define TAH_DIRTY 0x103fb303u
#define TAH_READ_POSE 0x104070dfu
#define TAH_READ_DIRECTION 0x104070e3u
#define TAH_CPU_BUFFER 0x101e3ddfu
#define TAH_NIKON_CLEAR 0x10465c35u /* Nikon's dial square back to transparent, then publish */

/* FNV-1a over every firmware span this file calls or relies on (stock MAIN
 * C 3.80; tools/audit_z7_type_a_horizon.py recomputes it). */
#define TAH_FIRMWARE_HASH 0x98ec6cb4u
static const uint32_t tah_spans[][2] = {
    {0x104663a2u, 0x58u},  /* Nikon's painter: mode/attitude block, SYNC, DIRTY(controller, 0) */
    {0x10465c34u, 0x54u},  /* Nikon's own clear (rect + publish) */
    {0x1046537au, 0x26u},  /* controller getter: 0 -> 0xA18293E8 */
    {0x102f57aeu, 0x32u},  /* layout: mode by output, painter 0x104663A3 into controller */
    {0x104bcb3cu, 0x06u},  /* painter setter */
    {0x103fa36au, 0x30u},  /* SIZE */
    {0x103fa746u, 0x10u},  /* SYNC */
    {0x103fcb46u, 0x10u},  /* PUBLISH */
    {0x103fb302u, 0x10u},  /* DIRTY */
    {0x104070deu, 0x08u},  /* READ_POSE, READ_DIRECTION trampolines */
    {0x101e3ddeu, 0x20u},  /* CPU_BUFFER */
    {0x104665a0u, 0x04u},  /* painter literal: 0xA18293E4 */
    {0x102f5b54u, 0x04u},  /* layout literal: 0x104663A3 */
    {0x10465e3cu, 0x08u},  /* clear literals: 0xA18293E4, 0x1064DD58 */
    {0x1064dd30u, 0x28u},  /* clear's dial squares by mode: LCD 246,126 228x228, EVF 438,278 404x404 */
};
enum { TAH_UNCHECKED, TAH_READY, TAH_FIRMWARE };
volatile uint32_t z7_tah_status, z7_tah_installs, z7_tah_restores, z7_tah_paints, z7_tah_draws;
volatile uint32_t z7_tah_hidden, z7_tah_skips, z7_tah_stock, z7_tah_off_page, z7_tah_erases;
volatile uint32_t z7_tah_full_scans, z7_tah_nikon_clears;

static uint32_t tah_firmware_matches(void)
{
    uint32_t hash = 2166136261u;
    for (uint32_t s = 0; s < sizeof(tah_spans) / sizeof(tah_spans[0]); ++s)
        for (uint32_t i = 0; i < tah_spans[s][1]; ++i)
            hash = (hash ^ *(volatile const uint8_t *)(uintptr_t)(tah_spans[s][0] + i)) * 16777619u;
    return hash == TAH_FIRMWARE_HASH;
}
static uint32_t tah_ready(void)
{
    if (z7_tah_status == TAH_UNCHECKED) z7_tah_status = tah_firmware_matches() ? TAH_READY : TAH_FIRMWARE;
    return z7_tah_status == TAH_READY;
}

enum { TAH_WIDTH = 720, TAH_HEIGHT = 480, TAH_EVF_WIDTH = 1280, TAH_EVF_HEIGHT = 960,
       TAH_CENTER_X = TAH_WIDTH / 2, TAH_CENTER_Y = TAH_HEIGHT / 2,
       TAH_Q16 = 65536, TAH_Q12 = 4096, TAH_ROLL_HALF_LENGTH = 4156,
       TAH_PITCH_INNER = 18, TAH_PITCH_OUTER = 44,
       TAH_MASK_LEFT = 300, TAH_MASK_TOP = 180, TAH_MASK_RIGHT = 420, TAH_MASK_BOTTOM = 300,
       TAH_PITCH_MAX_DEGREES = 30, TAH_PITCH_MAX_OFFSET = 58, TAH_PAGE = 3 };

static uint32_t *tah_canvas(uint32_t handle)
{
    uint32_t *pixels = handle ? TAH_F(TAH_CPU_BUFFER, uint32_t *, uint32_t)(handle) : 0;
    return (uintptr_t)pixels & 3 ? 0 : pixels;
}

/* Canvas the horizon is painted on: 0 LCD, 2 EVF, -1 none (external output,
 * movie EVF, mode/layout disagreeing, or an unexpected surface size). */
static int tah_target(void)
{
    unsigned output = TAH_B(TAH_OUTPUT);
    if (output > 2 || output == 1 || TAH_B(TAH_MODE) != output + 1 || (output == 2 && TAH_W(TAH_MOVIE)))
        return -1;
    const uint16_t *size = TAH_F(TAH_SIZE, const uint16_t *, unsigned)(0);
    unsigned width = output ? TAH_EVF_WIDTH : TAH_WIDTH, height = output ? TAH_EVF_HEIGHT : TAH_HEIGHT;
    return size && size[0] == width && size[1] == height ? (int)output : -1;
}

/* Reference shooting palette entries 1, 3, 40, 50 and 56. One unit in an
 * alpha or color channel identifies the pixels owned by this overlay. */
static const uint32_t tah_shadow_ink = 0x1a000001u;
static const uint32_t tah_guide_ink = 0x66000001u;
static const uint32_t tah_reference_ink = 0x992b2b2au;
static const uint32_t tah_level_ink = 0xfe00ff00u;
static const uint32_t tah_white_ink = 0xfeffffffu;

static int tah_level_pixel(uint32_t color)
{
    return color == tah_shadow_ink || color == tah_guide_ink || color == tah_reference_ink ||
           color == tah_level_ink || color == tah_white_ink;
}

enum { TAH_DRAW, TAH_ERASE, TAH_VERIFY };
struct tah_surface {
    uint32_t *pixels;
    int width, height, x_offset, y_offset;
    int mode, erased, gaps;
};
struct tah_point { int x, y; };

static int tah_magnitude(int value) { return value < 0 ? -value : value; }

/* Unsigned division without a runtime library (Cortex-A9 has no divider);
 * used once per stroke. */
static uint32_t tah_udiv(uint32_t n, uint32_t d)
{
    uint32_t q = 0, r = 0;
    if (!d) return 0;
    for (int bit = 31; bit >= 0; --bit) {
        r = (r << 1) | ((n >> bit) & 1u);
        if (r >= d) { r -= d; q |= 1u << bit; }
    }
    return q;
}

static uint32_t tah_erase_canvas(uint32_t *pixels, uint32_t count)
{
    uint32_t erased = 0;
    ++z7_tah_full_scans;
    for (uint32_t i = 0; i < count; ++i)
        if (tah_level_pixel(pixels[i])) { pixels[i] = 0; erased = 1; }
    return erased;
}

static void tah_mark(struct tah_surface *s, int x, int y, uint32_t color)
{
    x += s->x_offset;
    y += s->y_offset;
    if ((unsigned)x >= (unsigned)s->width || (unsigned)y >= (unsigned)s->height) return;
    uint32_t *pixel = s->pixels + y * s->width + x;
    if (s->mode == TAH_ERASE) {
        if (tah_level_pixel(*pixel)) { *pixel = 0; s->erased = 1; }
    } else if (s->mode == TAH_VERIFY) {
        if (!(*pixel >> 24)) ++s->gaps;      /* a stroke pixel the HUD did not cover is gone */
    } else if (!(*pixel >> 24)) {
        *pixel = color;                     /* the camera HUD always has priority */
    }
}

static void tah_reference(struct tah_surface *s, uint32_t ink)
{
    /* Subtract the native 120x120 clear rectangle from the two fixed strokes. */
    for (int y = 239; y < 241; ++y) {
        for (int x = 258; x < TAH_MASK_LEFT; ++x) tah_mark(s, x, y, ink);
        for (int x = TAH_MASK_RIGHT; x < 462; ++x) tah_mark(s, x, y, ink);
    }
    for (int x = 359; x < 361; ++x) {
        for (int y = 138; y < TAH_MASK_TOP; ++y) tah_mark(s, x, y, ink);
        for (int y = TAH_MASK_BOTTOM; y < 342; ++y) tah_mark(s, x, y, ink);
    }
}

static int tah_rounded_degrees(int32_t angle)
{
    int result = ((angle + TAH_Q16 / 2) >> 16) % 360;
    return result < 0 ? result + 360 : result;
}

static int32_t tah_selected_pitch(const int32_t angles[3], unsigned direction)
{
    int32_t raw = angles[direction == 0 || direction == 3 ? 1 : 2];
    /* The reference filter excludes two closed Q16 intervals. */
    if (raw < 0 || raw > 360 * TAH_Q16 ||
        (raw >= 60 * TAH_Q16 + TAH_Q16 / 2 && raw <= 119 * TAH_Q16 + TAH_Q16 / 2) ||
        (raw >= 240 * TAH_Q16 + TAH_Q16 / 2 && raw <= 299 * TAH_Q16 + TAH_Q16 / 2))
        return -1;
    return raw;
}

/* Constant cycles only, so the remainder compiles without a divider. */
#define TAH_DISTANCE_FROM_AXIS(angle, cycle) \
    ((angle) % (cycle) <= (cycle) / 2 ? (angle) % (cycle) : (cycle) - (angle) % (cycle))

static int tah_pitch_offset(int pitch)
{
    int folded = TAH_DISTANCE_FROM_AXIS(pitch, 180);
    if (folded > TAH_PITCH_MAX_DEGREES) folded = TAH_PITCH_MAX_DEGREES;
    int pixels = folded * TAH_PITCH_MAX_OFFSET / TAH_PITCH_MAX_DEGREES;
    return pitch < 180 ? pixels : -pixels;
}

/* Truncated Q12 sine at integer degrees, generated from the sine function. */
static int tah_sine_q12(unsigned degrees)
{
    static const uint16_t quarter[] = {
        0, 71, 142, 214, 285, 356, 428, 499, 570, 640,
        711, 781, 851, 921, 990, 1060, 1129, 1197, 1265, 1333,
        1400, 1467, 1534, 1600, 1665, 1731, 1795, 1859, 1922, 1985,
        2048, 2109, 2170, 2230, 2290, 2349, 2407, 2465, 2521, 2577,
        2632, 2687, 2740, 2793, 2845, 2896, 2946, 2995, 3043, 3091,
        3137, 3183, 3227, 3271, 3313, 3355, 3395, 3435, 3473, 3510,
        3547, 3582, 3616, 3649, 3681, 3712, 3741, 3770, 3797, 3823,
        3848, 3872, 3895, 3917, 3937, 3956, 3974, 3991, 4006, 4020,
        4033, 4045, 4056, 4065, 4073, 4080, 4086, 4090, 4093, 4095,
        4096,
    };
    unsigned index = degrees % 90;
    unsigned quadrant = degrees / 90;
    int value = quarter[quadrant & 1 ? 90 - index : index];
    return quadrant >= 2 ? -value : value;
}

static struct tah_point tah_rotate(int x, int shift, int cosine, int sine)
{
    int bias = shift ? TAH_Q12 / 2 : 0;
    return (struct tah_point){TAH_CENTER_X + ((x * cosine - shift * sine + bias) >> 12),
                              TAH_CENTER_Y + ((x * sine + shift * cosine + bias) >> 12)};
}

static void tah_line(struct tah_surface *s, struct tah_point p, struct tah_point q, int width,
                     uint32_t color, int mask_center)
{
    int dx = q.x - p.x, dy = q.y - p.y;
    int horizontal = tah_magnitude(dx) >= tah_magnitude(dy);
    int major = horizontal ? dx : dy;
    int minor = horizontal ? dy : dx;
    int a = horizontal ? p.x : p.y;
    int b = horizontal ? p.y : p.x;
    int first = major > 0 ? a : a + major;
    int last = major > 0 ? a + major : a;
    int axis_offset = horizontal ? s->x_offset : s->y_offset;
    int extent = horizontal ? s->width : s->height;
    if (first < -axis_offset) first = -axis_offset;
    if (last >= extent - axis_offset) last = extent - axis_offset - 1;
    if (first > last || !major) return;

    int length_squared = dx * dx + dy * dy;
    int64_t stroke_squared = (int64_t)width * width * length_squared;
    /* center = b + (axis - a) * minor / major, truncated toward zero as in the
     * reference, kept as |axis - a| * |minor| = q * |major| + r while stepping. */
    uint32_t m = (uint32_t)tah_magnitude(minor), d = (uint32_t)tah_magnitude(major);
    int sign = (minor < 0) != (major < 0) ? -1 : 1;
    int t = first - a;
    uint32_t n = (uint32_t)tah_magnitude(t) * m;
    uint32_t quotient = tah_udiv(n, d), remainder = n - quotient * d;
    for (int axis = first; axis <= last; ++axis) {
        int center = b + (t < 0 ? -sign : sign) * (int)quotient;
        for (int offset = -width; offset <= width; ++offset) {
            int x = horizontal ? axis : center + offset;
            int y = horizontal ? center + offset : axis;
            if (mask_center && x >= TAH_MASK_LEFT && x < TAH_MASK_RIGHT && y >= TAH_MASK_TOP && y < TAH_MASK_BOTTOM)
                continue;
            int rel_x = 2 * (x - p.x) + 1, rel_y = 2 * (y - p.y) + 1;
            int along = rel_x * dx + rel_y * dy;
            int normal = rel_x * dy - rel_y * dx;
            if (along >= 0 && along <= 2 * length_squared && (int64_t)normal * normal <= stroke_squared)
                tah_mark(s, x, y, color);
        }
        /* Next axis: |t| grows when t >= 0, shrinks while t < 0. */
        if (t >= 0) {
            remainder += m;
            if (remainder >= d) { remainder -= d; ++quotient; }
        } else if (remainder >= m) {
            remainder -= m;
        } else {
            remainder += d - m; --quotient;
        }
        ++t;
    }
}

static void tah_pitch(struct tah_surface *s, int shift, int extension, int cosine, int sine,
                      int width, uint32_t color)
{
    int inner = TAH_PITCH_INNER + extension, outer = TAH_PITCH_OUTER + extension;
    tah_line(s, tah_rotate(outer, shift, cosine, sine), tah_rotate(inner, shift, cosine, sine), width, color, 0);
    tah_line(s, tah_rotate(-outer, shift, cosine, sine), tah_rotate(-inner, shift, cosine, sine), width, color, 0);
}

/* s->mode chooses draw, erase (inks ignored) or verify. */
static void tah_level(struct tah_surface *s, int roll, int pitch)
{
    int sine = tah_sine_q12((unsigned)roll);
    int cosine = tah_sine_q12((unsigned)(roll + 90) % 360);
    int shift = tah_pitch_offset(pitch);
    uint32_t roll_color = roll % 90 == 0 ? tah_level_ink : tah_white_ink;
    uint32_t pitch_color = pitch % 90 == 0 ? tah_level_ink : tah_white_ink;
    struct tah_point start = tah_rotate(-TAH_ROLL_HALF_LENGTH, 0, cosine, sine);
    struct tah_point end = tah_rotate(TAH_ROLL_HALF_LENGTH, 0, cosine, sine);

    /* Paint the foreground first; the existing camera HUD always has priority. */
    tah_pitch(s, shift, 0, cosine, sine, 2, pitch_color);
    tah_pitch(s, shift, 1, cosine, sine, 4, tah_shadow_ink);
    tah_pitch(s, 0, 0, cosine, sine, 2, tah_guide_ink);
    tah_line(s, start, end, 2, roll_color, 1);
    tah_line(s, start, end, 4, tah_shadow_ink, 1);
    tah_reference(s, tah_reference_ink);
}

/* Last level drawn on each canvas the GUI used (LCD and EVF). pitch < 0:
 * nothing of ours is known to be on that canvas. */
struct tah_history { uint32_t *pixels; int16_t roll, pitch; };
static struct tah_history tah_history[4];

static struct tah_history *tah_history_for(uint32_t *pixels)
{
    struct tah_history *slot = &tah_history[0];
    for (unsigned i = 0; i < 4; ++i) {
        if (tah_history[i].pixels == pixels) return &tah_history[i];
        if (!tah_history[i].pixels || tah_history[i].pitch < 0) slot = &tah_history[i];
    }
    return slot;
}

static struct tah_surface tah_surface_for(uint32_t *pixels, int target, int mode)
{
    int width = target ? TAH_EVF_WIDTH : TAH_WIDTH, height = target ? TAH_EVF_HEIGHT : TAH_HEIGHT;
    return (struct tah_surface){pixels, width, height, (width - TAH_WIDTH) / 2, (height - TAH_HEIGHT) / 2, mode, 0, 0};
}

/* Erase the level history says is on this canvas. A slot that last held a
 * different canvas (rare: more than four canvases) falls back to WonderLantern's
 * whole-canvas tagged scan once. Returns 1 if a pixel changed. */
static int tah_clear(struct tah_surface *s, struct tah_history *h)
{
    if (h->pixels != s->pixels) {
        if (h->pixels) s->erased = (int)tah_erase_canvas(s->pixels, (uint32_t)(s->width * s->height));
        h->pixels = s->pixels;
    } else if (h->pitch >= 0) {
        s->mode = TAH_ERASE;
        tah_level(s, h->roll, h->pitch);
    }
    h->pitch = -1;
    if (s->erased) ++z7_tah_erases;
    return s->erased;
}

static uint32_t tah_stock(uint32_t widget, uint32_t b, uint32_t c, uint32_t d)
{
    ++z7_tah_stock;
    return TAH_F(TAH_STOCK, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t)(widget, b, c, d);
}

/* The controller's paint callback while Type A is selected. Nikon calls it
 * from the GUI paint walk with the graphics lock held. */
static uint32_t tah_paint(uint32_t widget, uint32_t b, uint32_t c, uint32_t d)
{
    ++z7_tah_paints;
    uint32_t controller = TAH_W(TAH_CONTROLLER);
    if (!tah_ready() || !z7_ds_horizon_type_a() || (TAH_B(TAH_OUTPUT) == 0 && widget != controller))
        return tah_stock(widget, b, c, d);
    int target = tah_target();
    if (target < 0) return tah_stock(widget, b, c, d);
    unsigned page = TAH_B(TAH_DISP);
    if (page != TAH_PAGE) {
        ++z7_tah_off_page;
        TAH_F(TAH_DIRTY, void, uint32_t, unsigned)(controller, 0);
        return 1;
    }

    int32_t angles[3];
    TAH_F(TAH_READ_POSE, void, int32_t *)(angles);
    int32_t pitch = tah_selected_pitch(angles, TAH_F(TAH_READ_DIRECTION, unsigned, void)());
    int32_t roll = angles[0];
    int roll_valid = roll >= -360 * TAH_Q16 && roll <= 360 * TAH_Q16 && roll != -1;
    TAH_F(TAH_SYNC, void, void)();
    if (TAH_B(TAH_MODE) != (unsigned)target + 1 || TAH_B(TAH_OUTPUT) != (unsigned)target || TAH_B(TAH_DISP) != page)
        return 1;
    uint32_t *pixels = tah_canvas(TAH_W(TAH_LCD_BUFFER));
    if (!pixels) return tah_stock(widget, b, c, d);

    struct tah_history *h = tah_history_for(pixels);
    int was_visible = h->pixels == pixels && h->pitch >= 0;
    int visible = 0, roll_degrees = 0, pitch_degrees = -1;
    if (roll_valid && pitch >= 0) {
        int folded = TAH_DISTANCE_FROM_AXIS(pitch, 180 * TAH_Q16);
        /* Hidden pointing (nearly) straight up or down, with a 5 degree latch. */
        if (folded < 55 * TAH_Q16 || (was_visible && folded <= 60 * TAH_Q16)) {
            visible = 1;
            roll_degrees = tah_rounded_degrees(roll);
            pitch_degrees = tah_rounded_degrees(pitch);
        }
    }
    struct tah_surface s = tah_surface_for(pixels, target, TAH_VERIFY);
    if (h->pixels == pixels && (visible ? h->pitch == pitch_degrees && h->roll == roll_degrees : h->pitch < 0)) {
        /* Same level as on the canvas: done unless a repaint took strokes away. */
        if (visible) tah_level(&s, roll_degrees, pitch_degrees);
        if (!s.gaps) {
            ++z7_tah_skips;
            TAH_F(TAH_DIRTY, void, uint32_t, unsigned)(controller, 0);
            return 1;
        }
    }
    /* Nikon's own painter starts with this clear. Run it before every redraw
     * so Nikon's dial never stays under the level: the dial it drew before
     * Type A was picked, or in a paint that slipped in between Nikon's layout
     * putting its painter back (0x102F57AE, on each attitude change) and our
     * before-paint. Our strokes inside the square are redrawn just below; an
     * unchanged attitude never gets here. */
    TAH_F(TAH_NIKON_CLEAR, void, void)();
    ++z7_tah_nikon_clears;
    tah_clear(&s, h);
    if (visible) {
        s.mode = TAH_DRAW;
        tah_level(&s, roll_degrees, pitch_degrees);
        h->roll = (int16_t)roll_degrees;
        h->pitch = (int16_t)pitch_degrees;
        ++z7_tah_draws;
    } else ++z7_tah_hidden;
    TAH_F(TAH_PUBLISH, void, unsigned)(0);
    TAH_F(TAH_DIRTY, void, uint32_t, unsigned)(controller, 0);
    return 1;
}

/* GUI task, start of every paint (graphics lock held): keep the controller's
 * paint slot on the selected style, and take the level off a canvas when it
 * is no longer wanted there (style switched to Nikon, other DISP page, other
 * output). Only Nikon's painter or ours is ever replaced. */
static void tah_before_paint(void)
{
    uint32_t controller = TAH_W(TAH_CONTROLLER);
    uint32_t want = z7_ds_horizon_type_a() && tah_ready();
    if (controller >= 0xa0000000u && controller < 0xb0000000u && !(controller & 3u)) {
        uint32_t slot = TAH_W(controller + 0x4c), ours = (uint32_t)(uintptr_t)tah_paint;
        if (want && slot == TAH_STOCK) {
            TAH_F(TAH_SET_PAINTER, uint32_t, uint32_t, uint32_t)(controller, ours);
            ++z7_tah_installs;
        } else if (!want && slot == ours) {
            TAH_F(TAH_SET_PAINTER, uint32_t, uint32_t, uint32_t)(controller, TAH_STOCK);
            ++z7_tah_restores;
        }
    }
    uint32_t drawn = 0;
    for (unsigned i = 0; i < 4; ++i) drawn |= tah_history[i].pixels && tah_history[i].pitch >= 0;
    if (!drawn) return;
    int target = tah_target();
    if (want && target >= 0 && TAH_B(TAH_DISP) == TAH_PAGE) return;
    /* A DISP page or output change also repaints the layer; erasing again is
     * harmless (only the overlay's own inks are cleared). */
    uint32_t *pixels = tah_canvas(TAH_W(TAH_LCD_BUFFER));
    for (unsigned i = 0; i < 4; ++i) {
        struct tah_history *h = &tah_history[i];
        if (!h->pixels || h->pitch < 0) continue;
        if (pixels && h->pixels == pixels && target >= 0) {
            TAH_F(TAH_SYNC, void, void)();
            struct tah_surface s = tah_surface_for(pixels, target, TAH_ERASE);
            if (tah_clear(&s, h)) TAH_F(TAH_PUBLISH, void, unsigned)(0);
        } else h->pitch = -1;
    }
}
#endif
