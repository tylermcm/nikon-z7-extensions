/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 WIDE-AREA (L) SIZE.
 * Independent work; the idea of a custom wide-area box comes from JKWTCN's
 * MIT Z7II "custom wide-area AF", but no Z7II bindings or geometry are used.
 *
 * Nikon keeps AF-area geometry as 72 rows of 28 bytes: 8 groups of 9, the
 * group being the AF-area value (4 = Wide-area L), the row the image area.
 * Row: x0 y0 x1 y1 boxW boxH 16 16 stepX stepY nX 0 nY 0 (uint16, sensor px).
 * 0x1016D816 copies the ROM rows (0x114B6528) into bank A 0xA23685BC+0x48 at
 * start-up; 0x10167FD6 copies bank A (or movie bank B) into the live block
 * 0xA2367D94 (rows at +0x48). See WIDE_AREA_AF_RESEARCH.md.
 *
 *  - Preset: Nikon / Small (67%) / Large (150%) / Wide (150% x 50%) /
 *    Tall (50% x 150%) of Nikon's Wide-L box, per image-area row. The travel
 *    range stays centred, the step keeps Nikon's step/box ratio, and
 *    x1-x0 == (nX-1)*stepX + boxW, as in every Nikon row. z7_wa_row() is the
 *    integer twin of tools/z7_af_geometry.py custom_row().
 *  - Applied by the resident worker to bank A, and to the live rows while
 *    the live header is bank A's. A row is written only while it holds
 *    Nikon's ROM values or this module's last values: anything else (a
 *    firmware path we do not know) is left alone and counted.
 *  - Nikon restores the ROM bytes exactly. Nothing is written to flash:
 *    power-on reloads Nikon's table before the module re-applies its choice.
 *  - Saved in its own 16-byte file A:\Z7WAF.DAT, only after a change.
 *  - Any firmware mismatch (code literals, ROM row hash) leaves it off.
 * Unverified: whether Nikon's AF engine evaluates the resized box or only
 * draws it. That needs the camera.
 */
#ifndef Z7_AF_WIDE_AREA_H
#define Z7_AF_WIDE_AREA_H
#ifndef Z7_SHUTTER_SOUND_LCD_H
#error Wide-area size reuses the shutter-sound page's file helpers
#endif

enum { WA_MAGIC=0x46415737u /* "7WAF" */, WA_VERSION=1u, WA_PRESETS=5u, WA_GROUP=9u, WA_ROW_HALFS=14u,
       WA_MIN_BOX=64u };
enum { WA_ROM_ROWS=0x114b6528u, WA_BANK_A=0xa23685bcu, WA_LIVE=0xa2367d94u, WA_HEADER=0x48u,
       WA_WIDE_L_ROW0=4u*WA_GROUP, WA_ROM_FNV=0xef370054u };
static const char z7_wa_path[]="A:\\Z7WAF.DAT";
static const uint8_t z7_wa_percent[WA_PRESETS][2]={{100,100},{67,67},{150,150},{150,50},{50,150}};
static const char *const z7_wa_text[WA_PRESETS]={"Nikon","Small","Large","Wide","Tall"};
volatile uint32_t z7_wa_preset, z7_wa_saved, z7_wa_loaded, z7_wa_ready;
volatile uint32_t z7_wa_writes, z7_wa_foreign, z7_wa_saves, z7_wa_errors, z7_wa_result, z7_wa_applied_preset;
static uint32_t z7_wa_observed, z7_wa_quiet, z7_wa_retry;
static _Alignas(64) uint32_t z7_wa_record[16];
static uint16_t z7_wa_last[WA_GROUP][WA_ROW_HALFS];   /* last rows this module wrote */

static uint32_t z7_wa_check(uint32_t p) { return WA_MAGIC ^ (WA_VERSION<<8) ^ (p*0x9e3779b1u) ^ 0x3c3c3c3cu; }
static const volatile uint16_t *z7_wa_rom(uint32_t k)
{
    return (const volatile uint16_t *)(uintptr_t)(WA_ROM_ROWS+(WA_WIDE_L_ROW0+k)*28u);
}
static uint32_t z7_wa_matches(void)
{
#define WA_W(a) (*(const volatile uint32_t *)(uintptr_t)(a))
    /* Literal pools of the bank loader (0x1016D816) and live copy (0x10167FD6). */
    if (WA_W(0x1016dbf8u)!=WA_BANK_A || WA_W(0x1016dbfcu)!=0xa2368de4u ||
        WA_W(0x1016805cu)!=WA_BANK_A || WA_W(0x10168058u)!=WA_LIVE+WA_HEADER ||
        WA_W(0x10168060u)!=0xa2368de4u) return 0;
#undef WA_W
    uint32_t h=0x811c9dc5u;
    const volatile uint8_t *b=(const volatile uint8_t *)(uintptr_t)(WA_ROM_ROWS+WA_WIDE_L_ROW0*28u);
    for (uint32_t i=0;i<WA_GROUP*28u;++i) h=(h^b[i])*0x01000193u;
    return h==WA_ROM_FNV;
}

/* The module links without a runtime library: plain shift-subtract division. */
static uint32_t z7_wa_div(uint32_t n,uint32_t d)
{
    if (!d) return 0;
    uint32_t q=0,r=0;
    for (int32_t i=31;i>=0;--i) { r=r<<1|(n>>i&1u); if (r>=d) { r-=d;q|=1u<<i; } }
    return q;
}
/* One axis: twin of z7_af_geometry._axis(). */
static void z7_wa_axis(uint32_t lo,uint32_t hi,uint32_t box,uint32_t step,uint32_t percent,
                       uint16_t *out_lo,uint16_t *out_hi,uint16_t *out_box,uint16_t *out_step,uint16_t *out_count)
{
    uint32_t span=hi-lo,nb=z7_wa_div(box*percent+50u,100u);
    if (nb<WA_MIN_BOX) nb=WA_MIN_BOX;
    if (nb>span) nb=span;
    nb&=~1u;
    uint32_t ns=z7_wa_div(step*nb+(box>>1),box);
    if (ns<2u) ns=2u;
    uint32_t n=z7_wa_div(span-nb,ns)+1u,used=(n-1u)*ns+nb,nl=lo+((span-used)>>1);
    *out_lo=(uint16_t)nl;*out_hi=(uint16_t)(nl+used);*out_box=(uint16_t)nb;*out_step=(uint16_t)ns;*out_count=(uint16_t)n;
}
/* Row k of Nikon's Wide-L group for a preset; twin of z7_af_geometry.custom_row(). */
static void z7_wa_row(uint32_t k,uint32_t preset,uint16_t *r)
{
    const volatile uint16_t *n=z7_wa_rom(k);
    uint32_t any=0;
    for (uint32_t i=0;i<WA_ROW_HALFS;++i) { r[i]=n[i];any|=n[i]; }
    if (!any || !preset || preset>=WA_PRESETS || !r[4] || !r[5] || r[2]<=r[0] || r[3]<=r[1]) return;
    z7_wa_axis(n[0],n[2],n[4],n[8],z7_wa_percent[preset][0],&r[0],&r[2],&r[4],&r[8],&r[10]);
    z7_wa_axis(n[1],n[3],n[5],n[9],z7_wa_percent[preset][1],&r[1],&r[3],&r[5],&r[9],&r[12]);
}
static uint32_t z7_wa_equal(const volatile uint16_t *a,const uint16_t *b)
{
    for (uint32_t i=0;i<WA_ROW_HALFS;++i) if (a[i]!=b[i]) return 0;
    return 1;
}
static uint32_t z7_wa_is_rom(const volatile uint16_t *a,uint32_t k)
{
    const volatile uint16_t *n=z7_wa_rom(k);
    for (uint32_t i=0;i<WA_ROW_HALFS;++i) if (a[i]!=n[i]) return 0;
    return 1;
}
static uint32_t z7_wa_live_is_bank_a(void)
{
    const volatile uint32_t *l=(const volatile uint32_t *)(uintptr_t)WA_LIVE,*a=(const volatile uint32_t *)(uintptr_t)WA_BANK_A;
    uint32_t any=0;
    for (uint32_t i=0;i<WA_HEADER/4u;++i) { if (l[i]!=a[i]) return 0; any|=l[i]; }
    return any!=0;
}
/* Bring one block's Wide-L rows to the preset; returns rows written. */
static uint32_t z7_wa_apply_block(uintptr_t rows,uint32_t preset)
{
    uint32_t written=0;
    for (uint32_t k=0;k<WA_GROUP;++k) {
        volatile uint16_t *row=(volatile uint16_t *)(rows+(WA_WIDE_L_ROW0+k)*28u);
        uint16_t want[WA_ROW_HALFS];
        z7_wa_row(k,preset,want);
        if (z7_wa_equal(row,want)) continue;
        if (!z7_wa_is_rom(row,k) && !z7_wa_equal(row,z7_wa_last[k])) { ++z7_wa_foreign;continue; }
        /* Same order as Nikon's own copy: size/step/count fields, then the range. */
        for (uint32_t i=4;i<WA_ROW_HALFS;++i) row[i]=want[i];
        for (uint32_t i=0;i<4u;++i) row[i]=want[i];
        ++written;
    }
    return written;
}
static void z7_wa_apply(void)
{
    uint32_t preset=__atomic_load_n(&z7_wa_preset,__ATOMIC_ACQUIRE);
    if (preset>=WA_PRESETS) return;
    /* Bank A is loaded by Nikon at start-up: wait until it holds the ROM group. */
    uint32_t loaded=0;
    for (uint32_t k=0;k<WA_GROUP;++k) loaded|=((const volatile uint16_t *)(uintptr_t)(WA_BANK_A+WA_HEADER+(WA_WIDE_L_ROW0+k)*28u))[4];
    if (!loaded) return;
    uint32_t live=z7_wa_live_is_bank_a();
    uint32_t n=z7_wa_apply_block(WA_BANK_A+WA_HEADER,preset);
    if (live) n+=z7_wa_apply_block(WA_LIVE+WA_HEADER,preset);
    for (uint32_t k=0;k<WA_GROUP;++k) z7_wa_row(k,preset,z7_wa_last[k]);
    z7_wa_writes+=n;
    __atomic_store_n(&z7_wa_applied_preset,preset,__ATOMIC_RELEASE);
}

/* Loader task, once. Never fails the module. */
static void z7_wa_prepare(void)
{
    for (uint32_t k=0;k<WA_GROUP;++k) z7_wa_row(k,0,z7_wa_last[k]);
    if (!z7_wa_matches() || !z7_sl_matches()) return;
    uint32_t fd=SND_F(SND_FILE_OPEN,uint32_t,const char *,uint32_t,uint32_t)(z7_wa_path,0,0);
    if ((int32_t)fd>=0) {
        uint32_t actual=0;
        SND_F(SND_INVALIDATE,void,void *,uint32_t)(z7_wa_record,sizeof(z7_wa_record));
        uint32_t result=SND_F(SND_FILE_READ,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_wa_record,sizeof(z7_wa_record),&actual);
        SND_F(SND_INVALIDATE,void,void *,uint32_t)(z7_wa_record,sizeof(z7_wa_record));
        uint32_t closed=SND_F(SND_FILE_CLOSE,uint32_t,uint32_t)(fd);
        if (!result && !closed && actual==16u && z7_wa_record[0]==WA_MAGIC && z7_wa_record[1]==WA_VERSION &&
            z7_wa_record[2]<WA_PRESETS && z7_wa_record[3]==z7_wa_check(z7_wa_record[2])) {
            z7_wa_preset=z7_wa_saved=z7_wa_observed=z7_wa_record[2];
            z7_wa_loaded=1;
        } else z7_wa_loaded=2;                     /* unreadable: Nikon, rewrite on change */
    }
    __atomic_store_n(&z7_wa_ready,1u,__ATOMIC_RELEASE);
}
static void z7_wa_menu_next(void)
{
    if (!__atomic_load_n(&z7_wa_ready,__ATOMIC_ACQUIRE)) return;
    __atomic_store_n(&z7_wa_preset,(z7_wa_preset+1u)%WA_PRESETS,__ATOMIC_RELEASE);
}
static const char *z7_wa_value_text(void)
{
    if (!__atomic_load_n(&z7_wa_ready,__ATOMIC_ACQUIRE)) return "--";
    uint32_t p=__atomic_load_n(&z7_wa_preset,__ATOMIC_ACQUIRE);
    return p<WA_PRESETS ? z7_wa_text[p] : "--";
}
/* Resident worker: apply every tick (cheap compares); save a choice stable for two ticks. */
static void z7_wa_worker(void)
{
    if (!__atomic_load_n(&z7_wa_ready,__ATOMIC_ACQUIRE)) return;
    z7_wa_apply();
    uint32_t p=__atomic_load_n(&z7_wa_preset,__ATOMIC_ACQUIRE);
    if (p>=WA_PRESETS || p==z7_wa_saved) return;
    if (p!=z7_wa_observed) { z7_wa_observed=p; z7_wa_quiet=0; return; }
    if (z7_wa_quiet<2u) { ++z7_wa_quiet; return; }
    if (z7_wa_retry) { --z7_wa_retry; return; }
    z7_wa_record[0]=WA_MAGIC; z7_wa_record[1]=WA_VERSION; z7_wa_record[2]=p; z7_wa_record[3]=z7_wa_check(p);
    SND_F(SND_CLEAN,void,void *,uint32_t)(z7_wa_record,sizeof(z7_wa_record));
    uint32_t fd=SND_F(SL_CREATE,uint32_t,const char *,uint32_t)(z7_wa_path,0);
    uint32_t result=fd, actual=0;
    if ((int32_t)fd>=0) {
        result=SND_F(SL_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_wa_record,16u,&actual);
        uint32_t closed=SND_F(SND_FILE_CLOSE,uint32_t,uint32_t)(fd);
        if (!result && (closed || actual!=16u)) result=0x5407e000u;
    }
    z7_wa_result=result;
    if (!result) { z7_wa_saved=p; ++z7_wa_saves; }
    else { ++z7_wa_errors; z7_wa_retry=5u; }
}
#endif
