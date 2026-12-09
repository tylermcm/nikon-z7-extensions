/* SPDX-License-Identifier: MIT. Independent original-Z7 LCD release scope. */
#ifndef Z7_LCD_RELEASE_POLICY_H
#define Z7_LCD_RELEASE_POLICY_H
#include "display_settings.h"
/* Keep the existing journal format; remove unsupported choices on load/edit.
 * A legacy information-only configuration falls back to Standard. */
static inline uint32_t z7_lcd_release_filter(struct z7_display_settings *s)
{
    if (!z7_settings_valid(s)) return 0;
#if defined(Z7_LCD_INFORMATION_PAGE) || defined(Z7_NATIVE_PLACEMENT)
    s->enabled_pages &= 31u;
#ifdef Z7_NATIVE_PLACEMENT
    s->enabled_pages &= Z7_NP_STOCK_PAGES;
#endif
#else
    s->enabled_pages &= 15u;
#endif
    if (!s->enabled_pages) s->enabled_pages = 1;
    for (uint32_t i=0;i<4;++i) s->components[i] &= Z7_COMPONENT_GRID | Z7_COMPONENT_HORIZON
#if defined(Z7_LCD_HISTOGRAM_PRESETS) || defined(Z7_NATIVE_PLACEMENT)
        | Z7_COMPONENT_HISTOGRAM   /* native placement: Nikon's histogram page */
#endif
#ifdef Z7_HIGHLIGHT_PREFERENCES
        | Z7_COMPONENT_HIGHLIGHTS
#endif
        ;
#ifdef Z7_NATIVE_PLACEMENT
    /* No master switch: custom pages are on exactly while a Display differs
     * from the Z7's own screen or is unchecked. A journal saved with them
     * off (by an older module) starts from the stock Displays. Menu edits
     * stage the flag set, so this only clears it once all is stock again. */
    if (!(s->flags & Z7_SETTINGS_CUSTOM)) {
        for (uint32_t i=0;i<4;++i) z7_settings_reset(s,i);
        s->enabled_pages = Z7_NP_STOCK_PAGES;
    }
    uint32_t stock = s->enabled_pages == Z7_NP_STOCK_PAGES;
    for (uint32_t i=0;i<4;++i) stock &= z7_settings_stock(s,i);
    s->flags = stock ? s->flags & ~Z7_SETTINGS_CUSTOM : s->flags | Z7_SETTINGS_CUSTOM;
#endif
    return 1;
}
static inline uint32_t z7_lcd_release_rows(uint32_t view)
{
#ifdef Z7_NATIVE_PLACEMENT
    /* d17: Display 1-5; Display N: Framing grid, Virtual horizon, Histogram,
     * Shooting information; Setup Shutter sound: Volume, Type. */
    if (view==0u) return Z7_NP_DISPLAYS;
    if (view==1u) return 4;
    if (view==3u || view==5u) return 2;   /* no Back rows: left goes back, as on Nikon's pages */
#endif
#ifdef Z7_PIXEL_MENU
#ifdef Z7_PIXEL_NIKON_MENU
    if (view==7u || view==10u) return 7;
    if (view==11u) return 1;
    if (view==16u || view==17u) return 1;
#if defined(Z7_TRAP_DRY) && !defined(Z7_TRAP_A14)
    if (view==18u) return 3;
#else
    if (view==18u) return 2;
#endif
    if (view==15u) return 4;
    if (view==8u) return 4;
    if (view==9u) return 5;
    if (view==12u || view==13u || view==14u) return 3;
#endif
#ifdef Z7_REACQUIRE
    if (view==21) return 3;
#endif
#ifdef Z7_WIDE_AF
    if (view==5) return 7;
#endif
#ifdef Z7_AF_BUTTONS_MENU
    /* Extras: ... Version, AF-area buttons (row 5), Back; view 6 is the AF page. */
    if (view==5) return 7;
#ifdef Z7_WIDE_AREA
    if (view==6) return 7;   /* five buttons, Wide-L size, Back */
#endif
    if (view==6) return 6;
#endif
#ifdef Z7_ABOUT
    if (view==5) return 6;
    if (view==20) return 3;
#endif
#ifdef Z7_PRECAP
    if (view==5) return 5;
#endif
    if (view==5 || view==7) return 4;
#endif
#ifdef Z7_AF_BUTTONS_MENU
    if (view==5) return 4;
    if (view==6) return 6;
#endif
#ifdef Z7_SOUND_FOLDER
    if (view==5) return 3;
#endif
#if defined(Z7_TYPE_A_HORIZON) && defined(Z7_COMPACT_HISTOGRAM)
    if (view==1) return 7;   /* display styles: both rows (display_styles.h) */
#elif defined(Z7_TYPE_A_HORIZON) || defined(Z7_COMPACT_HISTOGRAM)
    if (view==1) return 6;
#endif
    static const uint8_t count[]={
#if defined(Z7_LCD_INFORMATION_PAGE) || defined(Z7_SHUTTER_SOUND_MENU)
        7,
#else
        6,
#endif
#ifdef Z7_HIGHLIGHT_PREFERENCES
        7,
#elif defined(Z7_LCD_HISTOGRAM_PRESETS)
        6,
#else
        5,
#endif
        7,3
#ifdef Z7_HIGHLIGHT_PREFERENCES
        ,4
#endif
    };
    return view<sizeof(count)/sizeof(count[0]) ? count[view] : 0;
}
/* Physical compact-menu row -> existing settings action/label index. */
static inline uint32_t z7_lcd_release_row(uint32_t view,uint32_t row)
{
#ifdef Z7_NATIVE_PLACEMENT
    if (view==0u) return row<Z7_NP_DISPLAYS ? row : UINT32_MAX;
    if (view==1u) { static const uint8_t items[4]={2,4,3,1}; return row<4u ? items[row] : UINT32_MAX; }
    if (view==3u || view==5u) return row<2u ? row : UINT32_MAX;
#endif
#ifdef Z7_PIXEL_MENU
#ifdef Z7_PIXEL_NIKON_MENU
    if (view==7u || view==10u) return row<7u ? row : UINT32_MAX;
    if (view==11u) return row==0u ? 0u : UINT32_MAX;
    if (view==16u || view==17u) return row==0u ? 0u : UINT32_MAX;
#if defined(Z7_TRAP_DRY) && !defined(Z7_TRAP_A14)
    if (view==18u) return row<2u ? row : row==2u ? 6u : UINT32_MAX;
#else
    if (view==18u) return row==0u ? 0u : row==1u ? 6u : UINT32_MAX;
#endif
    if (view==15u) return row<3u ? row : row==3u ? 6u : UINT32_MAX;
    if (view>=8u && view<=14u) {
        uint32_t n=view==9u ? 4u : view==8u ? 3u : 2u;
        return row<n ? row : row==n ? 6u : UINT32_MAX;
    }
#endif
#ifdef Z7_REACQUIRE
    if (view==21) return row<2u ? row : row==2u ? 6u : UINT32_MAX;
#endif
#ifdef Z7_WIDE_AF
    if (view==5) return row<7u ? row : UINT32_MAX;
#endif
#ifdef Z7_AF_BUTTONS_MENU
    if (view==5) return row<7u ? row : UINT32_MAX;
#ifdef Z7_WIDE_AREA
    if (view==6) return row<7u ? row : UINT32_MAX;
#endif
    if (view==6) return row<5u ? row : row==5u ? 6u : UINT32_MAX;
#endif
#ifdef Z7_ABOUT
    if (view==5) return row<5u ? row : row==5u ? 6u : UINT32_MAX;
    if (view==20) return row<2u ? row : row==2u ? 6u : UINT32_MAX;
#endif
#ifdef Z7_PRECAP
    if (view==5) return row<4u ? row : row==4u ? 6u : UINT32_MAX;
#endif
    if (view==5 || view==7) return row<3u ? row : row==3u ? 6u : UINT32_MAX;
#endif
#ifdef Z7_AF_BUTTONS_MENU
    if (view==5) return row<3u ? row : row==3u ? 6u : UINT32_MAX;
    if (view==6) return row<5u ? row : row==5u ? 6u : UINT32_MAX;
#endif
#ifdef Z7_SOUND_FOLDER
    if (view==5) return row==0 ? 0u : row==1 ? 1u : row==2 ? 6u : UINT32_MAX;
#endif
#if defined(Z7_TYPE_A_HORIZON) || defined(Z7_COMPACT_HISTOGRAM)
    /* Display styles after Virtual horizon: 7 Horizon style, 8 Histogram style. */
    if (view==1) {
        static const uint8_t styles[7]={0,1,2,4,
#if defined(Z7_TYPE_A_HORIZON) && defined(Z7_COMPACT_HISTOGRAM)
                                        7,8,6};
#elif defined(Z7_TYPE_A_HORIZON)
                                        7,6,255};
#else
                                        8,6,255};
#endif
        return row<z7_lcd_release_rows(view) ? styles[row] : UINT32_MAX;
    }
#endif
    static const uint8_t map[][7]={
#ifdef Z7_LCD_INFORMATION_PAGE
                                 {0,1,2,3,4,5,6},
#elif defined(Z7_SHUTTER_SOUND_MENU)
                                 {0,1,2,3,4,6,7},  /* 7: Shutter sound */
#else
                                 {0,1,2,3,4,6,255},
#endif
#ifdef Z7_HIGHLIGHT_PREFERENCES
                                 {0,1,2,3,4,5,6},
#elif defined(Z7_LCD_HISTOGRAM_PRESETS)
                                 {0,1,2,3,4,6,255},
#else
                                 {0,1,2,4,6,255,255},
#endif
                                 {0,1,2,3,4,5,6},{0,1,6,255,255,255,255}
#ifdef Z7_HIGHLIGHT_PREFERENCES
                                 ,{0,1,2,6,255,255,255}
#endif
    };
    return view<sizeof(map)/sizeof(map[0]) && row<z7_lcd_release_rows(view) ? map[view][row] : UINT32_MAX;
}
#endif
