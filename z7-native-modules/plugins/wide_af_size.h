/* SPDX-License-Identifier: MIT. Wide-area L size, original Z7 C 3.80
 * (EXPERIMENTAL, Z7_WIDE_AF). Idea and scaling from JKWTCN's MIT
 * z7ii-extensions "Custom wide-area AF" (wide_af_geometry.h), which resizes
 * the Z 7II's Wide-area L rows for its C1/C2 presets.
 *
 * Z7 data flow (ROM C 3.80, .private research notes 2026-12-01):
 *   ROM block 0x114B64DC: frame 8256x5504, then two banks of 8 modes x 9
 *   profiles of 28-byte rows (bank A rows 0x114B6528, bank B rows 0x114B6D50).
 *   0x1016D816, called once at boot (0x101831CA), copies both banks to RAM:
 *   bank A rows 0xA2368604, bank B rows 0xA2368E2C. Two copiers
 *   (0x10167FD6 from AF setup 0x101684BE, and 0x1016F190) rebuild the live
 *   block (rows 0xA2367DDC) from a RAM bank whenever AF is set up; readers
 *   index it as live + mode*252 + profile*28, mode = property 0x1400
 *   (4 = Wide-area L: bank A 2244x1503, as on the Z 7II).
 * So unlike the Z 7II (which repoints two bank slots at shadow banks), the
 * Z7 port rewrites the Wide-area L rows of both RAM bank copies, and of the
 * live block when it still holds the previous rows. Std restores the ROM
 * rows; a reboot reloads them from ROM regardless (the setting is volatile).
 */
#ifndef Z7_WIDE_AF_SIZE_H
#define Z7_WIDE_AF_SIZE_H
enum {
    Z7_WAF_MODE=4u, Z7_WAF_PROFILES=9u, Z7_WAF_ROW=28u,
    Z7_WAF_FRAME=0x114b64dcu, Z7_WAF_ROM_A=0x114b6528u, Z7_WAF_ROM_B=0x114b6d50u,
    Z7_WAF_RAM_A=0xa2368604u, Z7_WAF_RAM_B=0xa2368e2cu, Z7_WAF_LIVE=0xa2367ddcu,
    Z7_WAF_BANK_FLAG=0xa18b60d5u,             /* 0xA18B60D0+5: bank last copied to live, 1 = B */
    Z7_WAF_STOCK=20u, Z7_WAF_GRID_MAX=25u, Z7_WAF_MAX=40u   /* upstream steps */
};
struct z7_waf_row {
    uint16_t left,top,right,bottom,width,height,pad_x,pad_y,pitch_x,pitch_y;
    uint32_t columns,rows;
};
_Static_assert(sizeof(struct z7_waf_row)==28,"Z7 C 3.80 AF profile row");

/* Menu choices: steps of 1/20 of the stock size (upstream's scale). Up to 25
 * the grid keeps Nikon's point count; above it the area grows toward the
 * frame edges, reaching them at 40 ("Max"). No value is wider than "Card". */
static const uint8_t z7_waf_steps[5]={20u,10u,15u,30u,40u};
static const char *const z7_waf_text[5]={"Std","1/2","3/4","Big","Max"};
static uint32_t z7_waf_choice,z7_waf_applied,z7_waf_error;   /* applied: steps now in RAM (0 = stock) */

static uint32_t z7_waf_div(uint32_t n,uint32_t d)   /* no libgcc divide in modules */
{
    uint32_t q=0;
    if (!d) return 0;
    for (int b=31;b>=0;--b) if ((n>>b)>=d) { n-=d<<b;q|=1u<<b; }
    return q;
}
static uint32_t z7_waf_valid(const struct z7_waf_row *r)
{
    return r->width && r->height && r->pitch_x && r->pitch_y && r->columns && r->rows &&
           r->left<r->right && r->top<r->bottom;
}
static uint32_t z7_waf_same(const volatile struct z7_waf_row *a,const struct z7_waf_row *b)
{
    return a->left==b->left && a->top==b->top && a->right==b->right && a->bottom==b->bottom &&
           a->width==b->width && a->height==b->height && a->pad_x==b->pad_x && a->pad_y==b->pad_y &&
           a->pitch_x==b->pitch_x && a->pitch_y==b->pitch_y && a->columns==b->columns && a->rows==b->rows;
}
static int z7_waf_extent(int stock,int steps,int extent)
{
    if (steps<=(int)Z7_WAF_GRID_MAX) return (int)z7_waf_div((uint32_t)(stock*steps),Z7_WAF_STOCK);
    int base=(int)z7_waf_div((uint32_t)(stock*(int)Z7_WAF_GRID_MAX),Z7_WAF_STOCK);
    if (base>=extent) return extent;
    return base+(int)z7_waf_div((uint32_t)((extent-base)*(steps-(int)Z7_WAF_GRID_MAX)),Z7_WAF_MAX-Z7_WAF_GRID_MAX);
}
static int z7_waf_clamp(int v,int lo,int hi) { return v<lo ? lo : v>hi ? hi : v; }
/* Upstream's wide_geometry_scale_axis, unchanged apart from the divide. */
static void z7_waf_axis(int steps,int extent,uint16_t *low,uint16_t *high,uint16_t *size,uint16_t *pitch,uint32_t *count)
{
    int resized=z7_waf_extent(*size,steps,extent);
    int start=*low+*size/2-resized/2;
    int end=*high+resized-*size+start-*low;
    if (steps>(int)Z7_WAF_GRID_MAX) {
        int available=extent-resized,intervals=(int)*count-1;
        if (available<intervals) { *count=1;*pitch=1;intervals=0; }   /* Nikon's row check needs a pitch */
        else if (intervals && *pitch*intervals>available) *pitch=(uint16_t)z7_waf_div((uint32_t)available,(uint32_t)intervals);
        int travel=*pitch*intervals;
        start=z7_waf_clamp(start,0,available-travel);
        end=start+resized+travel;
    }
    *low=(uint16_t)start;*high=(uint16_t)end;*size=(uint16_t)resized;
}
static void z7_waf_scale(struct z7_waf_row *r,uint32_t steps)
{
    if (!z7_waf_valid(r) || steps==Z7_WAF_STOCK) return;
    const volatile uint16_t *frame=(const volatile uint16_t *)Z7_WAF_FRAME;
    z7_waf_axis((int)steps,frame[0],&r->left,&r->right,&r->width,&r->pitch_x,&r->columns);
    z7_waf_axis((int)steps,frame[1],&r->top,&r->bottom,&r->height,&r->pitch_y,&r->rows);
}
/* Each store leaves a row Nikon's readers accept: shrink sizes and counts
 * first, then the limits, then the final values (upstream's live update). */
static void z7_waf_store(volatile struct z7_waf_row *live,const struct z7_waf_row *next)
{
    if (next->width<live->width) live->width=next->width;
    if (next->height<live->height) live->height=next->height;
    if (next->columns<live->columns) live->columns=next->columns;
    if (next->rows<live->rows) live->rows=next->rows;
    if (next->pitch_x<live->pitch_x) live->pitch_x=next->pitch_x;
    if (next->pitch_y<live->pitch_y) live->pitch_y=next->pitch_y;
    __asm__ volatile("dmb sy" ::: "memory");
    live->left=next->left;live->top=next->top;live->right=next->right;live->bottom=next->bottom;
    live->pad_x=next->pad_x;live->pad_y=next->pad_y;
    __asm__ volatile("dmb sy" ::: "memory");
    live->pitch_x=next->pitch_x;live->pitch_y=next->pitch_y;
    live->columns=next->columns;live->rows=next->rows;
    live->width=next->width;live->height=next->height;
    __asm__ volatile("dmb sy" ::: "memory");
}
/* Nikon's code still loads these exact literals (bank loader, both live
 * copiers, a row reader) and the ROM holds the expected Wide-area L rows. */
#define Z7_WAF_WORD(a) (*(const volatile uint32_t *)(uintptr_t)(a))
static uint32_t z7_waf_ready(void)
{
    const struct z7_waf_row *a=(const struct z7_waf_row *)Z7_WAF_ROM_A+Z7_WAF_MODE*Z7_WAF_PROFILES;
    const struct z7_waf_row *b=(const struct z7_waf_row *)Z7_WAF_ROM_B+Z7_WAF_MODE*Z7_WAF_PROFILES;
    return Z7_WAF_WORD(0x1016dbf8u)==0xa23685bcu && Z7_WAF_WORD(0x1016dbfcu)==0xa2368de4u &&
           Z7_WAF_WORD(0x1016805cu)==0xa23685bcu && Z7_WAF_WORD(0x10168060u)==0xa2368de4u &&
           Z7_WAF_WORD(0x1016f3dcu)==0xa23685bcu && Z7_WAF_WORD(0x1016f3e0u)==0xa2368de4u &&
           Z7_WAF_WORD(0x10168058u)==Z7_WAF_LIVE && Z7_WAF_WORD(0x10164ec8u)==Z7_WAF_LIVE &&
           Z7_WAF_WORD(Z7_WAF_FRAME)==(8256u|(5504u<<16)) &&
           a[0].width==2244u && a[0].height==1503u && b[4].width==2486u && b[4].height==1665u;
}
/* Rewrite Wide-area L in both RAM banks (and the live block if it holds the
 * previous rows of the bank last copied) for `steps` (20 = stock). Refuses,
 * changing nothing, if any bank row is neither the ROM row nor the rows this
 * module wrote last. Returns 0 on success. */
static uint32_t z7_waf_apply(uint32_t steps)
{
    if (!z7_waf_ready()) return 1;
    static const uint32_t rom[2]={Z7_WAF_ROM_A,Z7_WAF_ROM_B},ram[2]={Z7_WAF_RAM_A,Z7_WAF_RAM_B};
    const uint32_t before=z7_waf_applied ? z7_waf_applied : Z7_WAF_STOCK;
    for (uint32_t pass=0;pass<2u;++pass) {
        for (uint32_t bank=0;bank<2u;++bank) {
            const struct z7_waf_row *stock=(const struct z7_waf_row *)rom[bank]+Z7_WAF_MODE*Z7_WAF_PROFILES;
            volatile struct z7_waf_row *row=(volatile struct z7_waf_row *)ram[bank]+Z7_WAF_MODE*Z7_WAF_PROFILES;
            volatile struct z7_waf_row *live=(volatile struct z7_waf_row *)Z7_WAF_LIVE+Z7_WAF_MODE*Z7_WAF_PROFILES;
            const uint32_t live_bank=*(const volatile uint8_t *)Z7_WAF_BANK_FLAG==1u;
            for (uint32_t p=0;p<Z7_WAF_PROFILES;++p) {
                struct z7_waf_row old=stock[p],next=stock[p];
                z7_waf_scale(&old,before);
                z7_waf_scale(&next,steps);
                if (!pass) {   /* check everything before changing anything */
                    if (!z7_waf_same(&row[p],&old) && !z7_waf_same(&row[p],&stock[p])) return 2;
                    continue;
                }
                if (live_bank==bank && z7_waf_same(&live[p],&old)) z7_waf_store(&live[p],&next);
                if (!z7_waf_same(&row[p],&next)) z7_waf_store(&row[p],&next);
            }
        }
    }
    z7_waf_applied=steps==Z7_WAF_STOCK ? 0u : steps;
    return 0;
}
static void z7_waf_menu_next(void)
{
    uint32_t next=(z7_waf_choice+1u)%5u;
    z7_waf_error=z7_waf_apply(z7_waf_steps[next]);
    if (!z7_waf_error) z7_waf_choice=next;
}
static const char *z7_waf_value_text(void)
{
    if (z7_waf_error) return "N/A";
    return z7_waf_text[z7_waf_choice<5u ? z7_waf_choice : 0u];
}
#endif
