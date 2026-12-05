/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu text.
 * Nikon's menu rows draw resource strings in face 16 at 75% width. No label
 * font in Nikon's table (0xA182158C) has that, so a module label registered
 * in font NRS_FONT (entry 94: face 20, 36 px, proportional) gets the row
 * look by building its layout through Nikon's layout builder (0x10487500)
 * while entry 94's active copy briefly holds face 16 and 75% width. The copy
 * is put back at once, so no other label changes. Same method as Starlight
 * view's d9 label (starlight_menu.h, QEMU pixel match against d10).
 */
#ifndef Z7_NIKON_ROW_STYLE_H
#define Z7_NIKON_ROW_STYLE_H
#define NRS_FONT 94u
#define NRS_FACE 0x10u
#define NRS_WIDTH 0x4bu
#define NRS_FONT_COPIES 0xa201ac88u   /* active descriptor copies, 16 B per font */
#define NRS_FONT_TABLE 0xa1f13400u    /* GUI's pointer to those copies */
volatile uint32_t z7_nrs_styles;   /* layouts built in Nikon's row look */
/* The widget already holds a layout built with Nikon's row face and width. */
static uint32_t nrs_styled(uint32_t widget)
{
    uint32_t layout = W(widget + 0x60);
    return layout && ram(layout, 0xf4) && W(layout) == widget &&
           B(layout + 0x19) == NRS_FACE && B(layout + 0x12) == NRS_WIDTH;
}
/* A label font of the module's own. Nikon's layout builder (0x10487376)
 * reads a label's descriptor at W(NRS_FONT_TABLE) + font * 16 with no range
 * check, and only the text registration (0x103fbb5c) and the layout code
 * read a label's font number. A font number whose descriptor lands in
 * nrs_desc gives the label Nikon's row look in every layout Nikon builds,
 * including the ones it rebuilds at draw time; nothing shared is written.
 * Descriptor bytes as registration copies them: face, size, width. */
static uint8_t nrs_desc[32];
static uint32_t nrs_font(void)
{
    uint32_t copies = W(NRS_FONT_TABLE);
    if (copies != NRS_FONT_COPIES) return NRS_FONT;
    uint32_t at = (uint32_t)(uintptr_t)nrs_desc;
    at += (copies - at) & 15u;   /* same 16-byte phase as the copies */
    for (uint32_t i = 0; i < 16; ++i) B(at + i) = 0;
    B(at) = NRS_FACE; B(at + 1) = 0x24u; B(at + 2) = NRS_WIDTH;
    return (at - copies) >> 4;
}
/* Registers `text` in label slot `slot` with the row look; returns the font
 * number the record now holds. */
static uint32_t nrs_register(const char *text, uint32_t slot)
{
    uint32_t font = nrs_font();
    F(0x103fbb5du, void, const char *, uint32_t, uint32_t)(text, slot, NRS_FONT);
    W(0xa2019e78u + slot * 12u + 8u) = font;
    return font;
}
/* Text widget bound to label slot `slot` (registered in NRS_FONT or by
 * nrs_register) only. */
static void nrs_style(uint32_t widget, uint32_t slot)
{
    uint32_t copy = NRS_FONT_COPIES + NRS_FONT * 16u;
    if (!widget || !ram(widget, 0x68) || W(NRS_FONT_TABLE) != NRS_FONT_COPIES ||
        W(widget + 12) != 2 || W(widget + 8) != slot || nrs_styled(widget)) return;
    if (B(copy) != 0x14u || B(copy + 1) != 0x24u || B(copy + 2) != 0x64u) return;   /* entry 94 as stock */
    uint32_t keep = W(copy);
    B(copy) = NRS_FACE; B(copy + 2) = NRS_WIDTH;
    F(0x10487501u, uint32_t, uint32_t)(widget);
    W(copy) = keep;
    W(widget + 0x44) = 1; ++z7_nrs_styles;
}
#endif
