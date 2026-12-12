/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * Native placement (Z7_AF_AREA_ROLES, notes/NATIVE_MENU_PLACEMENT.md
 * decision 7): AF-area roles in Nikon's f2 Custom control assignment lists, as on
 * the Z8: "AF-area mode" for Fn1 (page 0x162), Fn2 (0x165), AF-ON (0x168),
 * sub-selector center (0x16C) and movie record (0x16E). The reserved
 * "+ AF-ON" kind is not published; activation evidence is incomplete. The rows sit
 * just before None. Right or OK opens a sub-page with Nikon's six AF-area
 * modes (the rows, labels and icons of Photo shooting menu > AF-area mode,
 * page 0x85); a choice writes the role and goes back to the button list, as
 * Nikon's own role sub-pages do. The button list (0x161) shows the role's
 * name and the chosen mode's icon. State, file and runtime: af_area_roles.h.
 *
 * Built from copies (the method of setup_sound_menu.h): each list's controls,
 * maps and meta are copied with the new rows and published in Nikon's page
 * object. Nikon's enter and up/down handlers index ROM row tables by row (7
 * rows a page), so for rows past Nikon's last the copy gives the page,
 * indicator, header and geometry Nikon's enter would (afr_page), and up/down
 * on the rows around the new ones move the cursor with Nikon's own calls
 * (afr_goto). The sub-page borrows page zero (the module's settings page)
 * while it is open; z7_afr_release() (af_area_roles.h) gives it back.
 * QEMU research and proof: .private/research/20261209-native-placement/f2-roles.
 * Any table or code word different from stock C 3.80 leaves f2 Nikon's and
 * the roles off. Custom Settings > Reset custom settings clears the roles
 * (native_display_menu.h ncr_yes).
 */
#ifndef Z7_AF_AREA_ROLES_MENU_H
#define Z7_AF_AREA_ROLES_MENU_H
#ifndef Z7_STARLIGHT
#error "The f2 roles use Starlight's row helpers (starlight_menu.h)"
#endif
#include "nikon_row_style.h"
#include "af_area_roles.h"
#define AFR_OBJECT(page) (0xa1833548u + (uint32_t)(page) * 44u)
#define AFR_BUTTON_LIST AFR_OBJECT(0x161u)
#define AFR_AREA_PAGE AFR_OBJECT(0x85u)
#ifdef Z7_COMP_REF_ROW
#define AFR_SLOT 215u          /* d18 owns 212-214 in the combined profile. */
#else
#define AFR_SLOT 212u          /* 211 is setup_sound_menu.h's; reserve two role labels. */
#endif
#define AFR_ID 0x7c21u         /* own control ids 0x7C21-0x7C29: AFR_ID + 2 * button + kind - 1 */
#define AFR_EVENTS 20u         /* the stock event lists copied here have 15 or 16 entries */
#define AFR_ROWS 44u           /* Fn1 and Fn2: 42 + 2 */
#define AFR_PAGE_ROWS 7u
#define AFR_GEOMETRY 0x11441588u
#define AFR_HEADER 0x1065b7dcu
#define AFR_BL_ROWS 9u
#define AFR_H(a) (*(volatile uint16_t *)(uintptr_t)(a))
#define AFR_ANY 0xffffffffu
typedef uint32_t (*afr_handler)(uint32_t, uint32_t, uint32_t, uint32_t);
enum { AFR_E_FIRST, AFR_E_AF_ON, AFR_E_LAST, AFR_E_OWN, AFR_E_OWN2, AFR_E_NONE, AFR_E_LISTS };

/* Nikon's five role lists, in AFR_* button order (C 3.80: ROM tables, and
 * QEMU for the RAM objects and metas). index: the button's row in 0x161,
 * which is also Nikon's list number for the page indicator. */
struct afr_list {
    uint16_t page, rows, index, none_id, af_on_row, af_on_id;
    uint32_t callbacks, meta, table;       /* object +16 and +40; ROM row table, 20 bytes a row */
    uint32_t cb[5];                        /* enter, leave, -, -, paint */
    uint32_t m0, m2, m3, m4, m5;           /* meta words; m[1] is the live geometry */
    uint32_t none_handler, af_on_handler, up, down;
};
static const struct afr_list afr_lists[AFR_BUTTONS] = {
    {0x162u, 42u, 0u, 0x1945u, 1u, 0x193bu, 0x1066cfa8u, 0xa1871f70u, 0x10659e00u,
     {0x104f0d17u, 0x104f0eefu, 0x1040525fu, 0x104f0ef1u, 0x104f0ef5u},
     0x1030u, 0x112d2a90u, 0x112d8790u, 0x11307f0cu, 0x0007002au, 0x104f5fa9u, 0x104f5eadu, 0x104f78efu, 0x104f797bu},
    {0x165u, 42u, 1u, 0x19c0u, 1u, 0x19f3u, 0x1066cfe4u, 0xa1871fb8u, 0x1065a148u,
     {0x104f1257u, 0x104f1425u, 0x1040525fu, 0x104f1427u, 0x104f142bu},
     0x1030u, 0x112d4330u, 0x112d8cecu, 0x11307fd0u, 0x0007002au, 0x104f62ddu, 0x104f60b5u, 0x104f79f5u, 0x104f7a73u},
    {0x168u, 10u, 2u, 0x1998u, 2u, 0x1992u, 0x1066d020u, 0xa1872000u, 0x1065a490u,
     {0x104f1725u, 0x104f1821u, 0x1040525fu, 0x104f1823u, 0x104f1827u},
     0x1030u, 0x112d3a10u, 0x112d9248u, 0x11308094u, 0x0007000au, 0x104f6323u, 0x104f62e7u, 0x104f7af1u, 0x104f7b6bu},
    {0x16cu, 23u, 4u, 0x195au, 2u, 0x1952u, 0x1066d070u, 0xa1872060u, 0x1065a558u,
     {0x104f1a13u, 0x104f1b33u, 0x1040525fu, 0x104f1b35u, 0x104f1b39u},
     0x1030u, 0x112d2bf0u, 0x112d9424u, 0x113080d8u, 0x00070017u, 0x104f64e1u, 0x104f640bu, 0x104f7be5u, 0x104f7c65u},
    {0x16eu, 25u, 5u, 0x197eu, 0u, 0u, 0x1066d098u, 0xa1872090u, 0x1065a724u,
     {0x104f1e25u, 0u, 0x1040525fu, 0u, 0u},
     0x1030u, 0x112d33d0u, 0x112d9718u, 0x11308144u, 0x00070019u, 0x104f660bu, 0u, 0x104f7ce5u, 0x104f7d81u},
};
/* {address, word}: stock C 3.80 code the menu calls: Nikon's list calls,
 * and the None / AF-ON row handlers it wraps (each sets the button's
 * property to 0 / 8 and returns). */
static const uint32_t afr_code[][2] = {
    {0x10402bc0u, 0xb570bdf0u}, {0x10402bc4u, 0xf7ff4605u},     /* focus 0x10402BC3 */
    {0x10404cd8u, 0x41f0e92du}, {0x10404cdcu, 0x460f4615u},     /* marker 0x10404CD9 */
    {0x10405f00u, 0x78004863u}, {0x10405f04u, 0x49624770u},     /* focus kept 0x10405F01 */
    {0x10402b94u, 0xb5f0e6bcu}, {0x10402b98u, 0x25186a83u},     /* row of id 0x10402B97 */
    {0x104f01e4u, 0xb570bd10u}, {0x104f01e8u, 0x8ac04604u},     /* select row 0x104F01E7 */
    {0x10403f44u, 0xe92dbd10u}, {0x10403f48u, 0x6a814ff8u},     /* page begin 0x10403F47 */
    {0x10402038u, 0x4ff3e92du}, {0x1040203cu, 0xf04f0005u},     /* page position 0x10402039 */
    {0x104f09acu, 0x460eb570u}, {0x104f09b0u, 0x200668c1u},     /* page indicator 0x104F09AD */
    {0x104f093cu, 0xe92de566u}, {0x104f0940u, 0x240041f0u},     /* header 0x104F093F */
    {0x103e5404u, 0xb570bb46u}, {0x103e5408u, 0x8b004604u},     /* refresh 0x103E5407 */
    {0x103fcd38u, 0x4605b570u}, {0x103fcd3cu, 0xffd0f7ffu},     /* refresh 0x103FCD39 */
    {0x103fac58u, 0xb570e69eu}, {0x103fac5cu, 0x460e4dc7u},     /* redraw 0x103FAC5B */
    {0x10404c40u, 0xb510e406u}, {0x10404c44u, 0xfe17f7ffu},     /* open page 0x10404C43 */
    {0x103fb340u, 0xbc4bf0c1u}, {0x103fb344u, 0xd0012800u}, {0x103fb348u, 0xe7f968c2u},   /* text, image */
    {0x104e9838u, 0xf79d4770u}, {0x104e983cu, 0x4919bfb8u},     /* text 0x104E983B */
    {0x103fbb5cu, 0x41f0e92du}, {0x103fbb60u, 0xeb014fefu},     /* label writer 0x103FBB5D */
    {0x104f5fa8u, 0xf2412100u}, {0x104f5facu, 0xf7100048u},     /* Fn1 None */
    {0x104f62dcu, 0xf2412100u}, {0x104f62e0u, 0xf710004cu},     /* Fn2 None */
    {0x104f6320u, 0x2100b947u}, {0x104f6324u, 0x0050f241u}, {0x104f6328u, 0xb942f710u},   /* AF-ON None */
    {0x104f64e0u, 0xf2412100u}, {0x104f64e4u, 0xf7100054u},     /* sub-selector center None */
    {0x104f6608u, 0x2100bfd3u}, {0x104f660cu, 0x0057f241u}, {0x104f6610u, 0xbfcef70fu},   /* movie record None */
    {0x104f5eacu, 0xf2412108u}, {0x104f5eb0u, 0xf7100048u},     /* Fn1 AF-ON */
    {0x104f60b4u, 0xf2412108u}, {0x104f60b8u, 0xf710004cu},     /* Fn2 AF-ON */
    {0x104f62e4u, 0x2108b965u}, {0x104f62e8u, 0x0050f241u}, {0x104f62ecu, 0xb960f710u},   /* AF-ON AF-ON */
    {0x104f6408u, 0x2108b8d3u}, {0x104f640cu, 0x0054f241u}, {0x104f6410u, 0xb8cef710u},   /* sub-selector center AF-ON */
};
/* AF-area mode page 0x85 (read only): labels Pinpoint, Single-point,
 * Dynamic-area, Wide-area (S), Wide-area (L), Auto-area; ids 0x15B9-0x15BE. */
static const uint16_t afr_area_labels[AFR_AREAS] = {0x6bcu, 0x31fu, 0x6bdu, 0x6beu, 0x6bfu, 0x320u};
static const uint16_t afr_area_images[AFR_AREAS] = {0x12e6u, 0x18cu, 0x12e5u, 0x12e8u, 0x12e7u, 0x18bu};
static const char afr_label_area[] = "AF-area mode", afr_label_area_af_on[] = "AF-area mode + AF-ON";

struct afr_copy {
    uint32_t meta[7], callbacks[8], controls[AFR_ROWS][7], maps[AFR_ROWS];
    uint32_t events[AFR_E_LISTS][AFR_EVENTS][4];
    uint32_t widget[2];                    /* label widgets at the last bind */
    uint32_t count, first, kinds;          /* rows in the copy; first of ours; how many of ours */
};
static struct afr_copy afr_copies[AFR_BUTTONS];
static uint32_t afr_bl_meta[7], afr_bl_callbacks[8], afr_bl_maps[AFR_BL_ROWS], afr_bl_events[AFR_BL_ROWS][AFR_EVENTS][4];
static uint32_t afr_zero_meta[7], afr_zero_callbacks[8], afr_zero_maps[AFR_AREAS], afr_zero_events[AFR_AREAS][AFR_EVENTS][4];
static uint32_t afr_pending;               /* sub-page: button + 1 | kind << 8 */
static uint32_t afr_dirty;                 /* labels written again: bind again */
volatile uint32_t z7_afr_menu = 0xffffffffu;   /* 0 once f2 is published, else the first mismatch */
volatile uint32_t z7_afr_opens, z7_afr_choices, z7_afr_clears, z7_afr_moves, z7_afr_fixes;

/* Labels in Nikon's row look, as setup_sound_menu.h's ssm_seed. */
static uint32_t afr_seed_slot(uint32_t slot, const char *text)
{
    uint32_t record = SLV_LABELS + slot * 12u, buffer = W(record + 4), length = 0;
    while (text[length]) ++length;
    if (!ram(buffer & ~3u, 56)) return 0;
    uint32_t font = nrs_font(), same = W(record) == length && W(record + 8) == font;
    if (same) for (uint32_t j = 0; j <= length; ++j)
        if (B(buffer + j) != (uint8_t)text[j]) { same = 0; break; }
    if (!same) {
        F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(text, slot, NRS_FONT);
        W(record + 8) = font; afr_dirty = 1;
    }
    return 1;
}
static uint32_t afr_seed(void)
{
    return afr_seed_slot(AFR_SLOT, afr_label_area) & afr_seed_slot(AFR_SLOT + 1u, afr_label_area_af_on);
}
static uint32_t afr_own_id(uint32_t b, uint32_t kind) { return AFR_ID + 2u * b + kind - 1u; }
static int32_t afr_list_of(uint32_t object)
{
    for (uint32_t i = 0; i < AFR_BUTTONS; ++i) if (object == AFR_OBJECT(afr_lists[i].page)) return (int32_t)i;
    return -1;
}
/* The role list on top of Nikon's page stack, if it is one of the copies.
 * Event handlers get no object (R0 is not the page), so they look here. */
static int32_t afr_top_list(uint32_t *object)
{
    uint32_t o = afr_top();
    int32_t i = afr_list_of(o);
    if (i < 0 || W(o + 40) != (uint32_t)(uintptr_t)afr_copies[i].meta) return -1;
    *object = o;
    return i;
}
/* The button's kind; one whose Nikon role was changed elsewhere is cleared. */
static uint32_t afr_kept(uint32_t b)
{
    uint32_t s = afr_state(), kind = afr_kind(s, b);
    if (!kind || afr_checked(b)) return kind;
    z7_afr_set(b, AFR_OFF, afr_area(s, b)); ++z7_afr_clears;
    return 0;
}
static void afr_images(uint32_t b)
{
    struct afr_copy *c = &afr_copies[b];
    uint32_t image = afr_area_images[afr_area(afr_state(), b)];
    for (uint32_t k = 0; k < c->kinds; ++k) c->controls[c->first + k][5] = image;
}
/* Nikon's geometry for a page: the row table's, from the page's first row
 * (the last row for a page past Nikon's rows). */
static uint32_t afr_geometry(uint32_t b, uint32_t page)
{
    uint32_t row = page * AFR_PAGE_ROWS, last = afr_lists[b].rows - 1u;
    return AFR_GEOMETRY + 16u * AFR_H(afr_lists[b].table + 20u * (row < last ? row : last) + 0xcu);
}
/* What Nikon's enter does for its own rows, for a row past them. */
static void afr_page(uint32_t object, uint32_t b, uint32_t page)
{
    F(0x103e5407u, uint32_t, uint32_t)(object);
    F(0x104f09adu, uint32_t, uint32_t, uint32_t, uint32_t)(object, page, afr_lists[b].index);
    F(0x104f093fu, uint32_t, uint32_t, uint32_t, uint32_t)(object, AFR_HEADER, 11);
    W(W(object + 40) + 4) = afr_geometry(b, page);
}
/* Cursor to `row`, turning the page as Nikon's move handlers do. */
static void afr_goto(uint32_t object, uint32_t b, uint32_t row, uint32_t from)
{
    uint32_t page = row / AFR_PAGE_ROWS;
    F(0x104f01e7u, uint32_t, uint32_t, uint32_t)(object, row);
    if (page != from / AFR_PAGE_ROWS) {
        uint32_t meta = W(object + 40);
        F(0x10403f47u, uint32_t, uint32_t)(object);
        F(0x10402039u, uint32_t, uint32_t, uint32_t)(object, 1);
        W(meta + 4) = afr_geometry(b, page);
        AFR_H(object + 0x18) = (uint16_t)(page * AFR_PAGE_ROWS);
        AFR_H(object + 0x16) = (uint16_t)(row - page * AFR_PAGE_ROWS);
        AFR_H(meta + 0x16) = AFR_PAGE_ROWS;
        F(0x10402039u, uint32_t, uint32_t, uint32_t)(object, 0);
        F(0x104f09adu, uint32_t, uint32_t, uint32_t, uint32_t)(object, page, afr_lists[b].index);
        F(0x104f093fu, uint32_t, uint32_t, uint32_t, uint32_t)(object, AFR_HEADER, 11);
        afr_copies[b].widget[0] = afr_copies[b].widget[1] = 0;
    }
    F(0x103e5407u, uint32_t, uint32_t)(object);
    F(0x103fcd39u, uint32_t, uint32_t)(object);
    F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
}
/* Up/down on row 1, the last Nikon row before ours, ours and None. */
static uint32_t afr_step(uint32_t down)
{
    uint32_t object = 0;
    int32_t found = afr_top_list(&object);
    if (found < 0) return 0;
    uint32_t b = (uint32_t)found, count = afr_copies[b].count, row = AFR_H(object + 0x16) + AFR_H(object + 0x18), to;
    if (row >= count) return 0;
    if (down) to = row + 1u < count ? row + 1u : 1u;
    else to = row > 1u ? row - 1u : count - 1u;
    ++z7_afr_moves;
    afr_goto(object, b, to, row);
    return 0;
}
static uint32_t afr_up(void) { return afr_step(0); }
static uint32_t afr_down(void) { return afr_step(1); }

/* Bind our row labels after Nikon's paint (flag 0x200 alone draws blank). */
static void afr_bind(uint32_t object, uint32_t b)
{
    struct afr_copy *c = &afr_copies[b];
    uint32_t pool = W(object + 36);
    if (!pool || !ram(pool, 16) || !afr_seed()) return;
    uint32_t count = SLV_H(pool), reserved = SLV_H(pool + 4), pointers = W(pool + 8), dirty = afr_dirty;
    if (!pointers || !ram(pointers, count * 4u)) return;
    for (uint32_t k = 0; k < c->kinds; ++k) {
        int32_t index = F(0x10402b97u, int32_t, uint32_t, uint32_t)(object, afr_own_id(b, k + 1u));
        uint32_t at = reserved + (uint32_t)index, slot = AFR_SLOT + k;
        if (index < 0 || at >= count) continue;
        uint32_t row = W(pointers + at * 4u);
        if (!row || !ram(row, 0x68) || W(row + 8) != slot) continue;
        if (row != c->widget[k] || dirty) { slv_bind_text(row, slot); c->widget[k] = row; }
        nrs_style(row, slot);
    }
    afr_dirty = 0;
}
static uint32_t afr_paint(uint32_t object, uint32_t a1, uint32_t a2, uint32_t a3)
{
    int32_t found = afr_list_of(object);
    if (found < 0) return 0;
    uint32_t b = (uint32_t)found, paint = afr_lists[b].cb[4];
    uint32_t result = paint ? F(paint, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t)(object, a1, a2, a3) : 0;
    if (W(object + 40) == (uint32_t)(uintptr_t)afr_copies[b].meta) afr_bind(object, b);
    return result;
}
/* Nikon's enter, then the marker and cursor on our row when the button has
 * our role, and Nikon's page set-up for a row past Nikon's own. */
static uint32_t afr_enter(uint32_t object, uint32_t a1, uint32_t a2, uint32_t a3)
{
    int32_t found = afr_list_of(object);
    if (found < 0) return 0;
    uint32_t b = (uint32_t)found;
    struct afr_copy *c = &afr_copies[b];
    z7_afr_release();
    afr_seed(); afr_images(b);
    c->widget[0] = c->widget[1] = 0;
    uint32_t result = F(afr_lists[b].cb[0], uint32_t, uint32_t, uint32_t, uint32_t, uint32_t)(object, a1, a2, a3);
    if (W(object + 40) != (uint32_t)(uintptr_t)c->meta) return result;
    uint32_t kind = afr_kept(b);
    if (kind) {
        uint32_t own = afr_own_id(b, kind);
        F(0x10404cd9u, uint32_t, uint32_t, uint32_t, uint32_t)(object, kind == AFR_AREA ? afr_lists[b].none_id : afr_lists[b].af_on_id, 0);
        F(0x10404cd9u, uint32_t, uint32_t, uint32_t, uint32_t)(object, own, 1);
        if (F(0x10405f01u, uint32_t, void)() != 1u) F(0x10402bc3u, uint32_t, uint32_t, uint32_t)(object, own);
    }
    uint32_t row = AFR_H(object + 0x16) + AFR_H(object + 0x18);
    if (row >= c->first && row < c->count) afr_page(object, b, row / AFR_PAGE_ROWS);
    return result;
}
/* Nikon's None and AF-ON rows: the button leaves our role, then Nikon's
 * handler sets its property as before. */
static uint32_t afr_nikon_row(uint32_t b, uint32_t handler, uint32_t a0, uint32_t a1, uint32_t a2, uint32_t a3)
{
    uint32_t s = afr_state();
    if (afr_kind(s, b)) { z7_afr_set(b, AFR_OFF, afr_area(s, b)); ++z7_afr_clears; }
    return F(handler, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t)(a0, a1, a2, a3);
}
#define AFR_NONE_ROW(b) static uint32_t afr_none_##b(uint32_t a0, uint32_t a1, uint32_t a2, uint32_t a3) \
    { return afr_nikon_row(b, afr_lists[b].none_handler, a0, a1, a2, a3); }
#define AFR_AF_ON_ROW(b) static uint32_t afr_af_on_##b(uint32_t a0, uint32_t a1, uint32_t a2, uint32_t a3) \
    { return afr_nikon_row(b, afr_lists[b].af_on_handler, a0, a1, a2, a3); }
AFR_NONE_ROW(0) AFR_NONE_ROW(1) AFR_NONE_ROW(2) AFR_NONE_ROW(3) AFR_NONE_ROW(4)
AFR_AF_ON_ROW(0) AFR_AF_ON_ROW(1) AFR_AF_ON_ROW(2) AFR_AF_ON_ROW(3)
static const afr_handler afr_none_rows[AFR_BUTTONS] = {afr_none_0, afr_none_1, afr_none_2, afr_none_3, afr_none_4};
static const afr_handler afr_af_on_rows[AFR_BUTTONS] = {afr_af_on_0, afr_af_on_1, afr_af_on_2, afr_af_on_3, 0};

/* OK, right or touch on our row: the AF-area sub-page on page zero. */
static uint32_t afr_open(uint32_t kind)
{
    uint32_t object = 0;
    int32_t found = afr_top_list(&object);
    if (found < 0 || kind > afr_copies[found].kinds || afr_on_stack(AFR_ZERO) ||
        W(AFR_ZERO) != 2u || W(AFR_ZERO + 4) != 0xa1833574u) return 0;
    afr_pending = ((uint32_t)found + 1u) | kind << 8;
    uint32_t callbacks = (uint32_t)(uintptr_t)afr_zero_callbacks;
    if (W(AFR_ZERO + 16) != callbacks) {
        afr_zero_saved_callbacks = W(AFR_ZERO + 16); afr_zero_saved_meta = W(AFR_ZERO + 40);
        afr_zero_ours = callbacks;
        W(AFR_ZERO + 40) = (uint32_t)(uintptr_t)afr_zero_meta;
        __asm__ volatile("dmb sy" ::: "memory");
        W(AFR_ZERO + 16) = callbacks;
    }
    ++z7_afr_opens;
    return F(0x10404c43u, uint32_t, uint32_t, uint32_t)(2, 0);
}
static uint32_t afr_open_area(void) { return afr_open(AFR_AREA); }
static uint32_t afr_open_area_af_on(void) { return afr_open(AFR_AREA_AF_ON); }
/* Sub-page enter: the cursor on the button's mode, the marker when the
 * button has this role. */
static uint32_t afr_zero_enter(uint32_t object)
{
    uint32_t b = (afr_pending & 0xffu) - 1u, kind = afr_pending >> 8;
    if (b >= AFR_BUTTONS) return 0;
    uint32_t id = 0x15b9u + afr_area(afr_state(), b);
    if (F(0x10405f01u, uint32_t, void)() != 1u) F(0x10402bc3u, uint32_t, uint32_t, uint32_t)(object, id);
    if (afr_kept(b) == kind) F(0x10404cd9u, uint32_t, uint32_t, uint32_t, uint32_t)(object, id, 1);
    return 0;
}
/* A mode on the sub-page: the role, then Nikon's property (None for "AF-area
 * mode", AF-ON for "+ AF-ON"); the event goes back two pages. */
static uint32_t afr_choose(uint32_t area)
{
    uint32_t b = (afr_pending & 0xffu) - 1u, kind = afr_pending >> 8;
    if (b >= AFR_BUTTONS || !kind || kind > afr_copies[b].kinds || area >= AFR_AREAS) return 0;
    if (F(0x104065b1u, uint32_t, uint32_t, uint32_t)(z7_afr_property[b], afr_role(kind)) != 1u ||
        z7_af_get(z7_afr_property[b]) != afr_role(kind)) return 0;
    z7_afr_set(b, kind, area);
    afr_images(b);
    ++z7_afr_choices;
    return 0;
}
#define AFR_CHOOSE(n) static uint32_t afr_choose_##n(void) { return afr_choose(n); }
AFR_CHOOSE(0) AFR_CHOOSE(1) AFR_CHOOSE(2) AFR_CHOOSE(3) AFR_CHOOSE(4) AFR_CHOOSE(5)
static uint32_t (*const afr_choices[AFR_AREAS])(void) = {afr_choose_0, afr_choose_1, afr_choose_2, afr_choose_3, afr_choose_4, afr_choose_5};

/* Button list 0x161 after Nikon's enter, moves, re-entry and paint: the
 * cell icon of each button with our role, and the role's name for the
 * button under the cursor. */
static void afr_bl_fix(uint32_t redraw)
{
    uint32_t object = AFR_BUTTON_LIST, pool = W(object + 36);
    z7_afr_release();
    if (W(object + 40) != (uint32_t)(uintptr_t)afr_bl_meta || !pool || !ram(pool, 16) || !afr_seed()) return;
    uint32_t cursor = AFR_H(object + 0x16) + AFR_H(object + 0x18), cells = W(pool + 12), names = W(pool + 8), drawn = 0;
    for (uint32_t b = 0; b < AFR_BUTTONS; ++b) {
        uint32_t kind = afr_kept(b), row = afr_lists[b].index;
        if (!kind) continue;
        if (cells && ram(cells + row * 28u, 4)) {
            uint32_t w = W(cells + row * 28u);
            if (w && ram(w, 0x68)) { F(0x103fb345u, uint32_t, uint32_t, uint32_t)(w, afr_area_images[afr_area(afr_state(), b)]); drawn = 1; }
        }
        if (cursor == row && names && ram(names + 16u, 4)) {
            uint32_t w = W(names + 16u);
            if (w && ram(w, 0x68)) { slv_bind_text(w, AFR_SLOT + kind - 1u); drawn = 1; }
        }
    }
    ++z7_afr_fixes;
    if (drawn && redraw) F(0x103fac5bu, void, uint32_t, uint32_t, uint32_t)(0x103fa771u, 3, 7);
}
#define AFR_BL_WRAP(name, nikon, redraw) static uint32_t name(uint32_t a0, uint32_t a1, uint32_t a2, uint32_t a3) \
    { uint32_t r = F(nikon, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t)(a0, a1, a2, a3); afr_bl_fix(redraw); return r; }
AFR_BL_WRAP(afr_bl_enter, 0x104f04d5u, 1u)
AFR_BL_WRAP(afr_bl_back, 0x104f070bu, 1u)
AFR_BL_WRAP(afr_bl_paint, 0x104f070fu, 0u)
AFR_BL_WRAP(afr_bl_up, 0x104f5d39u, 1u)
AFR_BL_WRAP(afr_bl_down, 0x104f5dbfu, 1u)
AFR_BL_WRAP(afr_bl_left, 0x104f5cf3u, 1u)
AFR_BL_WRAP(afr_bl_right, 0x104f5d17u, 1u)

/* Copy an event list up to and with its 0x2F2 end; returns its length. */
static uint32_t afr_events(uint32_t (*e)[4], uint32_t source)
{
    for (uint32_t i = 0; i < AFR_EVENTS; ++i) {
        if (!readable(source + i * 16u, 16u)) return 0;
        for (uint32_t j = 0; j < 4; ++j) e[i][j] = W(source + i * 16u + j * 4u);
        if (e[i][0] == 0x2f2u) return i + 1u;
    }
    return 0;
}
/* Every entry for `event` must have Nikon's `stock` handler (AFR_ANY: any)
 * and `dest` (AFR_ANY: any); it gets `handler` and, unless 0, `to`.
 * Returns how many entries matched, AFR_ANY on a mismatch. */
static uint32_t afr_hook(uint32_t (*e)[4], uint32_t n, uint32_t event, uint32_t stock, uint32_t dest, uint32_t handler, uint32_t to)
{
    uint32_t hits = 0;
    for (uint32_t i = 0; i < n; ++i) {
        if (e[i][0] != event) continue;
        if ((stock != AFR_ANY && e[i][1] != stock) || (dest != AFR_ANY && e[i][3] != dest)) return AFR_ANY;
        e[i][1] = handler; if (to) e[i][3] = to; ++hits;
    }
    return hits;
}
static uint32_t afr_has(uint32_t (*e)[4], uint32_t n, uint32_t event)
{
    for (uint32_t i = 0; i < n; ++i) if (e[i][0] == event) return 1;
    return 0;
}
/* Up/down (and their guarded twins) to our handlers; 1 when all four hit. */
static uint32_t afr_hook_moves(uint32_t (*e)[4], uint32_t n, uint32_t b, uint32_t up, uint32_t down)
{
    const struct afr_list *d = &afr_lists[b];
    uint32_t ok = 1, u = (uint32_t)(uintptr_t)afr_up, w = (uint32_t)(uintptr_t)afr_down;
    if (up) ok &= afr_hook(e, n, 0x236u, d->up, 0x3a0u, u, 0) == 1u && afr_hook(e, n, 0x250u, d->up, 0x3a0u, u, 0) == 1u;
    if (down) ok &= afr_hook(e, n, 0x237u, d->down, 0x3a0u, w, 0) == 1u && afr_hook(e, n, 0x251u, d->down, 0x3a0u, w, 0) == 1u;
    return ok;
}
static uint32_t afr_object(uint32_t page, uint32_t callbacks, uint32_t meta)
{
    const uint32_t *o = (const uint32_t *)(uintptr_t)AFR_OBJECT(page);
    return o[0] == (page << 16 | 2u) && o[1] == 0xa1833574u && !o[3] && !o[9] && o[4] == callbacks && o[10] == meta;
}
/* One role list: fingerprints, then the copy. 0 when ready. */
static uint32_t afr_prepare_list(uint32_t b)
{
    const struct afr_list *d = &afr_lists[b];
    struct afr_copy *c = &afr_copies[b];
    const uint32_t n = d->rows, none = n - 1u, last = n - 2u;
    if (!afr_object(d->page, d->callbacks, d->meta) || !readable(d->callbacks, 20) || !readable(d->meta, 28)) return 1;
    const uint32_t *m = (const uint32_t *)(uintptr_t)d->meta, *cb = (const uint32_t *)(uintptr_t)d->callbacks;
    if (m[0] != d->m0 || m[2] != d->m2 || m[3] != d->m3 || m[4] != d->m4 || m[5] != d->m5) return 2;
    for (uint32_t i = 0; i < 5; ++i) if (cb[i] != d->cb[i]) return 3;
    if (!readable(d->m3, n * 28u) || !readable(d->m4, n * 4u) || !readable(d->table, n * 20u + 20u)) return 4;
    const uint32_t *ctl = (const uint32_t *)(uintptr_t)d->m3, *maps = (const uint32_t *)(uintptr_t)d->m4;
    /* Row 0 a header, row 1 the first choice; None last; ids as the row table. */
    if (!(ctl[4] & 0x10000000u) || (ctl[7 + 4] & 0x10000000u) || ctl[none * 7 + 6] != d->none_id ||
        ctl[none * 7 + 0] != 0x282u || ctl[none * 7 + 4] != 0x1000u) return 5;
    if (d->af_on_row && (ctl[d->af_on_row * 7 + 6] != d->af_on_id || ctl[d->af_on_row * 7 + 0] != 0x284u)) return 6;
    for (uint32_t r = 0; r < n; ++r) {
        uint32_t id = ctl[r * 7 + 6];
        if (id >= AFR_ID && id < AFR_ID + 2u * AFR_BUTTONS) return 7;
        if (AFR_H(d->table + 20u * r) != id || AFR_H(d->table + 20u * r + 0x10u) != r / AFR_PAGE_ROWS ||
            AFR_H(d->table + 20u * r + 0xcu) < 0x13cu || AFR_H(d->table + 20u * r + 0xcu) > 0x140u) return 8;
    }
    c->kinds = 1u; /* + AF-ON is deferred pending native activation evidence. */
    c->first = none; c->count = n + c->kinds;
    const uint32_t own_open[2] = {(uint32_t)(uintptr_t)afr_open_area, (uint32_t)(uintptr_t)afr_open_area_af_on};
    /* Event copies. Our rows: None's list with OK/right/touch opening the
     * sub-page and staying (0x3A0), no help. */
    for (uint32_t k = 0; k < c->kinds; ++k) {
        uint32_t (*e)[4] = c->events[AFR_E_OWN + k], len = afr_events(e, maps[none]);
        if (!len || afr_has(e, len, 0x261u)) return 9;
        if (afr_hook(e, len, 0x239u, d->none_handler, 0x3a1u, own_open[k], 0x3a0u) != 1u ||
            afr_hook(e, len, 0x25fu, d->none_handler, 0x3a1u, own_open[k], 0x3a0u) != 1u ||
            afr_hook(e, len, 0x252u, 0x10404f89u, 0x3a0u, own_open[k], 0x3a0u) != 1u ||
            !afr_hook_moves(e, len, b, 1, 1)) return 10;
    }
    {
        uint32_t (*e)[4] = c->events[AFR_E_NONE], len = afr_events(e, maps[none]);
        uint32_t h = (uint32_t)(uintptr_t)afr_none_rows[b];
        if (!len || afr_hook(e, len, 0x239u, d->none_handler, 0x3a1u, h, 0) != 1u ||
            afr_hook(e, len, 0x25fu, d->none_handler, 0x3a1u, h, 0) != 1u || !afr_hook_moves(e, len, b, 1, 1)) return 11;
    }
    {
        uint32_t (*e)[4] = c->events[AFR_E_FIRST], len = afr_events(e, maps[1]);
        if (!len || !afr_hook_moves(e, len, b, 1, 0)) return 12;
        if (d->af_on_row == 1u) {
            uint32_t h = (uint32_t)(uintptr_t)afr_af_on_rows[b];
            if (afr_hook(e, len, 0x239u, d->af_on_handler, 0x3a1u, h, 0) != 1u ||
                afr_hook(e, len, 0x25fu, d->af_on_handler, 0x3a1u, h, 0) != 1u) return 13;
        }
    }
    if (d->af_on_row > 1u) {
        uint32_t (*e)[4] = c->events[AFR_E_AF_ON], len = afr_events(e, maps[d->af_on_row]);
        uint32_t h = (uint32_t)(uintptr_t)afr_af_on_rows[b];
        if (!len || afr_hook(e, len, 0x239u, d->af_on_handler, 0x3a1u, h, 0) != 1u ||
            afr_hook(e, len, 0x25fu, d->af_on_handler, 0x3a1u, h, 0) != 1u) return 14;
    }
    {
        uint32_t (*e)[4] = c->events[AFR_E_LAST], len = afr_events(e, maps[last]);
        if (!len || last <= d->af_on_row || !afr_hook_moves(e, len, b, 0, 1)) return 15;
    }
    /* Rows: Nikon's up to None, ours, None. */
    for (uint32_t r = 0; r < none; ++r) {
        for (uint32_t j = 0; j < 7; ++j) c->controls[r][j] = ctl[r * 7 + j];
        c->maps[r] = maps[r];
    }
    for (uint32_t k = 0; k < c->kinds; ++k) {
        uint32_t *row = c->controls[c->first + k];
        row[0] = AFR_SLOT + k; row[1] = 0xffffu; row[2] = ctl[7 + 2]; row[3] = 1u;
        row[4] = 0x1241u;      /* 0x1041 a row with a sub-page (arrow), 0x200 label from the slot */
        row[5] = afr_area_images[AFR_DEFAULT_AREA]; row[6] = afr_own_id(b, k + 1u);
        c->maps[c->first + k] = (uint32_t)(uintptr_t)c->events[AFR_E_OWN + k];
    }
    for (uint32_t j = 0; j < 7; ++j) c->controls[c->count - 1u][j] = ctl[none * 7 + j];
    c->maps[c->count - 1u] = (uint32_t)(uintptr_t)c->events[AFR_E_NONE];
    c->maps[1] = (uint32_t)(uintptr_t)c->events[AFR_E_FIRST];
    if (d->af_on_row > 1u) c->maps[d->af_on_row] = (uint32_t)(uintptr_t)c->events[AFR_E_AF_ON];
    c->maps[last] = (uint32_t)(uintptr_t)c->events[AFR_E_LAST];
    for (uint32_t i = 0; i < 7; ++i) c->meta[i] = m[i];
    c->meta[3] = (uint32_t)(uintptr_t)c->controls;
    c->meta[4] = (uint32_t)(uintptr_t)c->maps;
    c->meta[5] = (d->m5 & 0xffff0000u) | c->count;
    for (uint32_t i = 0; i < 5; ++i) c->callbacks[i] = cb[i];
    c->callbacks[0] = (uint32_t)(uintptr_t)afr_enter;
    c->callbacks[4] = (uint32_t)(uintptr_t)afr_paint;
    return 0;
}
/* The button list 0x161: every move handler wrapped, enter, re-entry and
 * paint wrapped. */
static uint32_t afr_prepare_buttons(void)
{
    if (!afr_object(0x161u, 0x1066cf6cu, 0xa1871f58u) || !readable(0xa1871f58u, 28) || !readable(0x1066cf6cu, 20)) return 1;
    const uint32_t *m = (const uint32_t *)(uintptr_t)0xa1871f58u, *cb = (const uint32_t *)(uintptr_t)0x1066cf6cu;
    if (m[0] != 0x2a210u || m[2] != 0x112d38f0u || m[3] != 0x112d8694u || m[4] != 0x11307ee8u || m[5] != 0x00090009u) return 2;
    if (cb[0] != 0x104f04d5u || cb[1] != 0x104f0709u || cb[2] != 0x1040525fu || cb[3] != 0x104f070bu || cb[4] != 0x104f070fu) return 3;
    if (!readable(m[4], AFR_BL_ROWS * 4u)) return 4;
    const uint32_t *maps = (const uint32_t *)(uintptr_t)m[4];
    static const uint32_t stock[4] = {0x104f5d39u, 0x104f5dbfu, 0x104f5cf3u, 0x104f5d17u};
    const uint32_t ours[4] = {(uint32_t)(uintptr_t)afr_bl_up, (uint32_t)(uintptr_t)afr_bl_down,
                              (uint32_t)(uintptr_t)afr_bl_left, (uint32_t)(uintptr_t)afr_bl_right};
    for (uint32_t r = 0; r < AFR_BL_ROWS; ++r) {
        uint32_t (*e)[4] = afr_bl_events[r], len = afr_events(e, maps[r]), moves = 0, opens = 0;
        if (!len) return 5;
        for (uint32_t i = 0; i < len; ++i) {
            for (uint32_t k = 0; k < 4; ++k) if (e[i][1] == stock[k]) { e[i][1] = ours[k]; ++moves; }
            if (e[i][0] == 0x25fu) {
                for (uint32_t b = 0; b < AFR_BUTTONS; ++b)
                    if (afr_lists[b].index == r && (e[i][1] != 0x103e53cbu || e[i][3] != afr_lists[b].page)) return 6;
                ++opens;
            }
        }
        if (moves != 8u || opens != 1u) return 7;
        afr_bl_maps[r] = (uint32_t)(uintptr_t)afr_bl_events[r];
    }
    for (uint32_t i = 0; i < 7; ++i) afr_bl_meta[i] = m[i];
    afr_bl_meta[4] = (uint32_t)(uintptr_t)afr_bl_maps;
    for (uint32_t i = 0; i < 5; ++i) afr_bl_callbacks[i] = cb[i];
    afr_bl_callbacks[0] = (uint32_t)(uintptr_t)afr_bl_enter;
    afr_bl_callbacks[3] = (uint32_t)(uintptr_t)afr_bl_back;
    afr_bl_callbacks[4] = (uint32_t)(uintptr_t)afr_bl_paint;
    return 0;
}
/* The sub-page: page 0x85's controls, layout and callbacks with our enter,
 * and its events with OK/right choosing (back two pages, to the button list). */
static uint32_t afr_prepare_areas(void)
{
    const uint32_t *o = (const uint32_t *)(uintptr_t)AFR_AREA_PAGE;
    if (o[0] != 0x00850002u || o[1] != 0xa1833574u || o[4] != 0x1066bf90u || o[10] != 0xa18767b8u ||
        !readable(o[4], 20) || !readable(o[10], 28)) return 1;
    const uint32_t *m = (const uint32_t *)(uintptr_t)o[10], *cb = (const uint32_t *)(uintptr_t)o[4];
    if (m[0] != 0x1000u || m[1] != 0x114418a8u || m[2] != 0x113e9f90u || m[3] != 0x113f0588u || m[4] != 0x11438db0u ||
        m[5] != 0x00060006u) return 2;
    if (cb[0] != 0x104a2d53u || cb[1] != 0x104a2de9u || cb[2] != 0x1040525fu || cb[3] != 0x104a2debu || cb[4] != 0x104a2dffu) return 3;
    if (!readable(m[3], AFR_AREAS * 28u) || !readable(m[4], AFR_AREAS * 4u)) return 4;
    const uint32_t *ctl = (const uint32_t *)(uintptr_t)m[3], *maps = (const uint32_t *)(uintptr_t)m[4];
    for (uint32_t r = 0; r < AFR_AREAS; ++r) {
        if (ctl[r * 7] != afr_area_labels[r] || ctl[r * 7 + 5] != afr_area_images[r] || ctl[r * 7 + 6] != 0x15b9u + r) return 5;
        uint32_t (*e)[4] = afr_zero_events[r], len = afr_events(e, maps[r]), h = (uint32_t)(uintptr_t)afr_choices[r];
        uint32_t set = 0x104a2e01u + 10u * r;   /* Nikon's row handler: 0x568 = the row's mode */
        if (!len || afr_hook(e, len, 0x239u, set, 0x3a1u, h, 0x3a2u) != 1u || afr_hook(e, len, 0x25fu, set, 0x3a1u, h, 0x3a2u) != 1u) return 6;
        for (uint32_t i = 0; i < len; ++i) if (e[i][1] == set) return 7;
        afr_zero_maps[r] = (uint32_t)(uintptr_t)afr_zero_events[r];
    }
    for (uint32_t i = 0; i < 7; ++i) afr_zero_meta[i] = m[i];
    afr_zero_meta[4] = (uint32_t)(uintptr_t)afr_zero_maps;
    for (uint32_t i = 0; i < 5; ++i) afr_zero_callbacks[i] = cb[i];
    afr_zero_callbacks[0] = (uint32_t)(uintptr_t)afr_zero_enter;
    return 0;
}
__attribute__((noinline,used)) static uint32_t afr_prepare(void)
{
    for (uint32_t i = 0; i < sizeof(afr_code) / sizeof(afr_code[0]); ++i)
        if (W(afr_code[i][0]) != afr_code[i][1]) return 0x100u + i;
    uint32_t r = z7_afr_matches();
    if (r) return 0x200u + r;
    if (W(SLV_LABELS + AFR_SLOT * 12u) || W(SLV_LABELS + (AFR_SLOT + 1u) * 12u)) return 0x300u;
    if ((r = afr_prepare_areas()) != 0) return 0x400u + r;
    if ((r = afr_prepare_buttons()) != 0) return 0x500u + r;
    for (uint32_t b = 0; b < AFR_BUTTONS; ++b) if ((r = afr_prepare_list(b)) != 0) return 0x1000u * (b + 1u) + r;
    return 0;
}
/* Runs in z7_main with the other menu publications (z7_pn_photo_publish)
 * and cannot fail the module: a mismatch leaves f2 Nikon's and the roles
 * off. The state file was read before (z7_afr_prepare). */
static void z7_afr_menu_publish(void)
{
    uint32_t status = afr_prepare();
    z7_afr_menu = status;
    if (status) return;
    afr_seed();
    for (uint32_t b = 0; b < AFR_BUTTONS; ++b) {
        afr_images(b);
        W(AFR_OBJECT(afr_lists[b].page) + 40) = (uint32_t)(uintptr_t)afr_copies[b].meta;
        __asm__ volatile("dmb sy" ::: "memory");
        W(AFR_OBJECT(afr_lists[b].page) + 16) = (uint32_t)(uintptr_t)afr_copies[b].callbacks;
    }
    W(AFR_BUTTON_LIST + 40) = (uint32_t)(uintptr_t)afr_bl_meta;
    __asm__ volatile("dmb sy" ::: "memory");
    W(AFR_BUTTON_LIST + 16) = (uint32_t)(uintptr_t)afr_bl_callbacks;
    afr_previous = afr_buttons_now(); /* A button held at load needs a fresh press. */
    __atomic_store_n(&z7_afr_ready, 1u, __ATOMIC_RELEASE);
}
#endif
