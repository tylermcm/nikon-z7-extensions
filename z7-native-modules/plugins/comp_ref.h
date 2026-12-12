/* SPDX-License-Identifier: MIT.
 * Independent original-Z7 C 3.80 composition reference, display only.
 * Design follows JKWTCN/z7ii-extensions composition reference (MIT,
 * sdk/composition_reference*.h at 03c670129733340ec24400d7bccae9f2ae64b18e,
 * copyright (c) 2026 JKWTCN). Original-Z7 bindings are independent work.
 *
 * If A:\Z7REF1.RFG (tools/z7_composition_reference.py) is on the card, the
 * resident worker loads it once, checks the header and CRC, turns the alpha
 * into a fixed 50% 4x4 stipple and publishes it. After each native paint walk
 * (API44 after_paint) the 360x240 texture is drawn 2x into the rear-LCD GUI
 * layer (registry logical 2), only in photo live view. Binary alpha makes a
 * repeated draw idempotent. No menu, button, file write or property write.
 * Status is RAM only (z7_cr_status / z7_cr_detail).
 */
#ifndef Z7_COMP_REF_H
#define Z7_COMP_REF_H
#include <stdint.h>
#include "display.h"
#include "portrait_takeover.h"

#define CR_W32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define CR_B8(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define CR_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
enum { CR_W=360u, CR_H=240u, CR_STRIDE=368u, CR_HEADER=128u, CR_DATA=CR_STRIDE*CR_H*4u,
       CR_FILE=CR_HEADER+CR_DATA, CR_MAGIC=0x3152375au /* "Z7R1" */, CR_ALPHA=128u /* 50% */ };
enum { CR_OPEN=0x1027bfa3u, CR_READ=0x1027c019u, CR_CLOSE=0x1027bfcdu,
       CR_CLEAN=0x101e9f39u, CR_INVALIDATE=0x101e9f77u, CR_ALLOC=0x1016fe39u, CR_FREE=0x1016fe4bu,
       CR_CLOCK=0x101f50cdu, CR_LOCK=0x10413ff5u, CR_UNLOCK=0x10413ffbu,
       CR_TARGET=0x10414757u, CR_PRODUCER=0x10430257u, CR_FINISH=0x1042eb0fu,
       CR_FIRMWARE_HASH=0x4e6a270bu };
/* Status values. 1 is the only state that draws. */
enum { CR_NOT_TRIED=0u, CR_READY=1u, CR_MISSING=2u, CR_READ_ERROR=3u, CR_SIZE=4u, CR_HEADER_BAD=5u,
       CR_CRC=6u, CR_NO_MEMORY=7u, CR_FIRMWARE=8u, CR_LOADING=9u, CR_CLOSE_ERROR=10u };
/* Gate bits recorded on each skipped paint (z7_cr_gate). */
enum { CRG_NOT_READY=1u, CRG_OUTPUT=2u, CRG_MENU=4u, CRG_MOVIE=8u, CRG_APP=16u, CRG_TARGET=32u, CRG_LOCKED_TARGET=64u, CRG_OFF=128u };
#ifdef Z7_COMP_REF_ROW
/* Custom Setting d18 (comp_ref_menu.h): 0 OFF, 1 25%, 2 50%, 3 75%. The file
 * is read only once d18 is first set above OFF; the original alpha is kept so
 * a new level only re-runs the stipple. */
enum { CR_LEVELS=4u, CR_RESTIPPLE=11u, CR_ALPHA_BYTES=CR_STRIDE*CR_H };
static const uint8_t z7_cr_level_alpha[CR_LEVELS]={0u,64u,128u,192u};
volatile uint32_t z7_cr_level;                  /* d18 value: menu (GUI), file (worker) */
volatile uint32_t z7_crm_menu=0xffffffffu;      /* 0 once the d18 row is published */
/* The level in effect: OFF unless the d18 row is published. */
static uint32_t z7_cr_want(void)
{
    return z7_crm_menu ? 0u : __atomic_load_n(&z7_cr_level,__ATOMIC_ACQUIRE)%CR_LEVELS;
}
volatile uint32_t z7_cr_applied, z7_cr_restipples;
static uint8_t *z7_cr_alpha;                    /* original alpha, one byte per pixel */
static void z7_crm_worker(void);                /* comp_ref_menu.h: d18 file */
#endif

#ifndef Z7_COMP_REF_PATH
#define Z7_COMP_REF_PATH "A:\\Z7REF1.RFG"
#endif
static const char z7_cr_path[] __attribute__((unused))=Z7_COMP_REF_PATH;
volatile uint32_t z7_cr_status, z7_cr_detail, z7_cr_loads, z7_cr_crc, z7_cr_pixels_addr;
volatile uint32_t z7_cr_paints, z7_cr_draws, z7_cr_skips, z7_cr_gate, z7_cr_draw_ms, z7_cr_draw_ms_max;
volatile uint32_t z7_cr_first_draw_ms, z7_cr_last_draw_ms, z7_cr_seen_target, z7_cr_seen_selected;
static uint32_t z7_cr_table[256];
static struct z7_display_hooks z7_cr_hooks_copy;
static void (*z7_cr_chained_after)(void);
#ifdef Z7_SPLASH
static void (*z7_cr_chained_before)(void);
#endif

static uint32_t z7_cr_now(void)
{
    uint32_t time[2]={0,0};
    CR_F(CR_CLOCK,void,uint32_t *)(time);
    return time[1];
}
static uint32_t z7_cr_firmware_matches(void)
{
    static const uint32_t spans[][2]={{0x10413ff4u,12u},{0x10414756u,32u},{0x10430256u,0xd8u},{0x1042eb0eu,0x40u},
                                      {0x101e9f38u,8u},{0x1016fe38u,4u},{0x1016fe4au,4u},{0x101f50ccu,4u}};
    uint32_t hash=2166136261u;
    for (uint32_t s=0;s<sizeof(spans)/sizeof(spans[0]);++s)
        for (uint32_t i=0;i<spans[s][1];++i) hash=(hash^CR_B8(spans[s][0]+i))*16777619u;
    return hash==CR_FIRMWARE_HASH;
}
static uint32_t z7_cr_crc32(const uint8_t *p, uint32_t n)
{
    if (!z7_cr_table[1]) {
        for (uint32_t i=0;i<256u;++i) {
            uint32_t c=i;
            for (uint32_t k=0;k<8u;++k) c=c&1u ? 0xedb88320u^(c>>1) : c>>1;
            z7_cr_table[i]=c;
        }
    }
    uint32_t c=0xffffffffu;
    for (uint32_t i=0;i<n;++i) c=z7_cr_table[(c^p[i])&255u]^(c>>8);
    return c^0xffffffffu;
}
/* Nikon's cache helpers switch to a kernel whole-cache call above 0x45000
 * bytes. Keep each call on the per-line path the WAV loader already uses. */
static void z7_cr_cache(uint32_t function, void *p, uint32_t n)
{
    for (uint32_t done=0;done<n;done+=0x40000u)
        CR_F(function,void,void *,uint32_t)((uint8_t *)p+done,n-done<0x40000u ? n-done : 0x40000u);
}
static uint32_t z7_cr_le32(const uint8_t *p) { return p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24; }
/* Header layout matches tools/z7_composition_reference.py. */
static uint32_t z7_cr_header_ok(const uint8_t *h)
{
    static const uint32_t expect[10]={CR_MAGIC,1u,CR_W,CR_H,CR_STRIDE,0u,CR_HEADER,CR_DATA,0u,0u};
    for (uint32_t i=0;i<10u;++i) if (i!=8u && z7_cr_le32(h+4u*i)!=expect[i]) return 0;
    for (uint32_t i=40u;i<CR_HEADER;++i) if (h[i]) return 0;
    return 1;
}
#ifndef Z7_COMP_REF_ROW
/* Fixed 50% coverage: keep a pixel if (a/255)*(128/255) > (t+0.5)/16. */
static void z7_cr_stipple(uint8_t *pixels)
{
    static const uint8_t bayer[16]={0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5};
    for (uint32_t y=0;y<CR_H;++y)
        for (uint32_t x=0;x<CR_STRIDE;++x) {
            uint8_t *p=pixels+4u*(y*CR_STRIDE+x);
            uint32_t t=bayer[(y&3u)*4u+(x&3u)];
            p[3]=(uint32_t)p[3]*CR_ALPHA*32u>(t*2u+1u)*65025u ? 255u : 0u;
        }
}
#else
/* Coverage `level`: keep a pixel if (a/255)*(level/255) > (t+0.5)/16, from
 * the kept original alpha, so any level can follow any other. */
static void z7_cr_stipple_level(uint8_t *pixels, const uint8_t *alpha, uint32_t level)
{
    static const uint8_t bayer[16]={0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5};
    for (uint32_t y=0;y<CR_H;++y)
        for (uint32_t x=0;x<CR_STRIDE;++x) {
            uint32_t i=y*CR_STRIDE+x;
            uint32_t t=bayer[(y&3u)*4u+(x&3u)];
            pixels[4u*i+3u]=(uint32_t)alpha[i]*level*32u>(t*2u+1u)*65025u ? 255u : 0u;
        }
}
#endif
/* Validate and prepare a complete file image already in memory (128-aligned). */
static uint32_t z7_cr_prepare(uint8_t *file, uint32_t actual)
{
    if (actual!=CR_FILE) return CR_SIZE;
    if (!z7_cr_header_ok(file)) return CR_HEADER_BAD;
    uint32_t crc=z7_cr_crc32(file+CR_HEADER,CR_DATA);
    z7_cr_crc=crc;
    if (crc!=z7_cr_le32(file+32u)) return CR_CRC;
#ifndef Z7_COMP_REF_ROW
    z7_cr_stipple(file+CR_HEADER);
#else
    for (uint32_t i=0;i<CR_ALPHA_BYTES;++i) z7_cr_alpha[i]=file[CR_HEADER+4u*i+3u];
    uint32_t level=z7_cr_want();
    z7_cr_stipple_level(file+CR_HEADER,z7_cr_alpha,z7_cr_level_alpha[level]);
    z7_cr_applied=level;
#endif
    z7_cr_cache(CR_CLEAN,file+CR_HEADER,CR_DATA);
    return CR_READY;
}
#ifndef Z7_COMP_REF_SOURCE
/* Card source: one synchronous read of the file plus one byte. */
static uint32_t z7_cr_fetch(uint8_t *file, uint32_t capacity, uint32_t *actual)
{
    uint32_t fd=CR_F(CR_OPEN,uint32_t,const char *,uint32_t,uint32_t)(z7_cr_path,0,0);
    if ((int32_t)fd<0) { z7_cr_detail=fd; return CR_MISSING; }
    z7_cr_cache(CR_INVALIDATE,file,capacity);
    uint32_t result=CR_F(CR_READ,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,file,capacity,actual);
    z7_cr_cache(CR_INVALIDATE,file,capacity);
    uint32_t closed=CR_F(CR_CLOSE,uint32_t,uint32_t)(fd);
    if (result) { z7_cr_detail=result; return CR_READ_ERROR; }
    if (closed) { z7_cr_detail=closed; return CR_CLOSE_ERROR; }
    return CR_LOADING;
}
#else
#define z7_cr_fetch Z7_COMP_REF_SOURCE
#endif
/* Resident worker only. Runs once per boot; removing the file turns it off. */
__attribute__((noinline,used)) static void z7_cr_worker(void)
{
#ifdef Z7_COMP_REF_ROW
    uint32_t want=z7_cr_want();
    if (z7_cr_loads) {
        /* Loaded: a new non-OFF level re-runs the stipple, with drawing paused. */
        uint32_t s=__atomic_load_n(&z7_cr_status,__ATOMIC_ACQUIRE);
        if ((s!=CR_READY && s!=CR_RESTIPPLE) || !want || want==z7_cr_applied) return;
        __atomic_store_n(&z7_cr_status,CR_RESTIPPLE,__ATOMIC_RELEASE);
        uint8_t *pixels=(uint8_t *)(uintptr_t)z7_cr_pixels_addr;
        z7_cr_stipple_level(pixels,z7_cr_alpha,z7_cr_level_alpha[want]);
        z7_cr_cache(CR_CLEAN,pixels,CR_DATA);
        z7_cr_applied=want;++z7_cr_restipples;
        __asm__ volatile("dmb sy" ::: "memory");
        __atomic_store_n(&z7_cr_status,CR_READY,__ATOMIC_RELEASE);
        return;
    }
    if (!want) return;   /* nothing is read or allocated while d18 is OFF */
#else
    if (z7_cr_loads) return;
#endif
    z7_cr_loads=1;
    if (!z7_cr_firmware_matches()) { z7_cr_status=CR_FIRMWARE; return; }
    uint32_t capacity=CR_FILE+1u;
#ifdef Z7_COMP_REF_ROW
    void *owner=CR_F(CR_ALLOC,void *,uint32_t,uint32_t)(capacity+127u+CR_ALPHA_BYTES,0);
#else
    void *owner=CR_F(CR_ALLOC,void *,uint32_t,uint32_t)(capacity+127u,0);
#endif
    if (!owner) { z7_cr_status=CR_NO_MEMORY; return; }
    uint8_t *file=(uint8_t *)(((uintptr_t)owner+127u)&~(uintptr_t)127u);
#ifdef Z7_COMP_REF_ROW
    z7_cr_alpha=file+capacity;
#endif
    uint32_t actual=0, status=z7_cr_fetch(file,capacity,&actual);
    if (status==CR_LOADING) status=z7_cr_prepare(file,actual);
    if (status!=CR_READY) {
        if (status==CR_SIZE) z7_cr_detail=actual;
        CR_F(CR_FREE,void,void *)(owner);
        z7_cr_status=status;
        return;
    }
    z7_cr_pixels_addr=(uint32_t)(uintptr_t)(file+CR_HEADER);
    __asm__ volatile("dmb sy" ::: "memory");
    __atomic_store_n(&z7_cr_status,CR_READY,__ATOMIC_RELEASE);
}
/* Registry logical 2 is the selected 720x480 RGBA (format 0) layer and the
 * current target. The table pointer is a low DRAM alias in QEMU (0x16E54900),
 * so only alignment and a non-null value are required of it. */
static uint32_t z7_cr_layer_ok(void)
{
    uint32_t table=CR_W32(0xa180ad84u+4u), selected=CR_B8(0xa180ad84u);
    if (!table || (table&3u) || table>0xc0000000u-33u*20u || selected==255u) return 0;
    uint32_t r=table+2u*20u;
    return CR_W32(r) && CR_B8(r+4u)==selected && (CR_W32(r+4u)>>16)==720u &&
        (CR_W32(r+8u)&65535u)==480u && !CR_W32(r+12u) && CR_F(CR_TARGET,uint32_t,void)()==2u;
}
__attribute__((noinline,used)) static uint32_t z7_cr_gate_bits(void)
{
    uint32_t bits=0;
#ifdef Z7_COMP_REF_ROW
    if (!z7_cr_want()) return CRG_OFF;
#endif
    if (__atomic_load_n(&z7_cr_status,__ATOMIC_ACQUIRE)!=CR_READY) return CRG_NOT_READY;
    if ((CR_W32(0xa1821370u+0x24u)&7u)!=1u) bits|=CRG_OUTPUT;   /* rear LCD only */
    if (CR_B8(0xa18237c6u)) bits|=CRG_MENU;                     /* menu or playback */
    if (CR_B8(0xa201d4d0u+0x40u)) bits|=CRG_MOVIE;              /* photo mode only */
    if (!bits && z7_portrait_native_takeover()) bits|=CRG_APP;  /* menu/play app busy */
    if (!bits) {
        z7_cr_seen_target=CR_F(CR_TARGET,uint32_t,void)();
        z7_cr_seen_selected=CR_B8(0xa180ad84u);
        if (!z7_cr_layer_ok()) bits|=CRG_TARGET;  /* current target is GUI layer */
    }
    return bits;
}
/* GUI paint path, after Nikon's dirty-widget walk. */
__attribute__((noinline,used)) static void z7_cr_after_paint(void)
{
    ++z7_cr_paints;
    uint32_t bits=z7_cr_gate_bits();
    if (bits) { z7_cr_gate=bits; ++z7_cr_skips; return; }
    uint32_t start=z7_cr_now();
    CR_F(CR_LOCK,void,void)();
    if (CR_F(CR_TARGET,uint32_t,void)()==2u) {
        /* 88-byte normalized image, filled like Nikon's own PNG path:
         * format 1 = RGBA8888, 360x240 source scaled to 720x480. */
        uint32_t n[22];
        for (uint32_t i=0;i<22u;++i) ((volatile uint32_t *)n)[i]=0;
        n[1]=1u;
        n[2]=z7_cr_pixels_addr;
        n[5]=CR_W|(CR_H<<16);
        n[7]=720u|(480u<<16);
        n[18]=CR_STRIDE;
        n[19]=CR_H;
        CR_F(CR_PRODUCER,void,uint32_t *)(n);
        CR_F(CR_FINISH,void,void)();
        ++z7_cr_draws;
    } else { z7_cr_gate=CRG_LOCKED_TARGET; ++z7_cr_skips; }
    CR_F(CR_UNLOCK,void,void)();
    uint32_t end=z7_cr_now(), spent=end-start;
    z7_cr_draw_ms+=spent;
    if (spent>z7_cr_draw_ms_max) z7_cr_draw_ms_max=spent;
    if (!z7_cr_first_draw_ms) z7_cr_first_draw_ms=end|1u;
    z7_cr_last_draw_ms=end;
}
#ifdef Z7_SPLASH
static void z7_cr_before_paint_chained(void)
{
    if (z7_cr_chained_before) z7_cr_chained_before();
    z7_sp_before_paint();  /* splash.h: last, right before Nikon paints */
}
#endif
__attribute__((unused)) static void z7_cr_after_paint_chained(void)
{
    if (z7_cr_chained_after) z7_cr_chained_after();
    z7_cr_after_paint();
#ifdef Z7_SCREENSHOT
    z7_shot_after_paint();   /* screenshot.h: "Screenshot saved" text */
#endif
#ifdef Z7_SPLASH
    z7_sp_after_paint();   /* splash.h: last, so it covers everything */
#endif
}
/* Only the final combined registration has both grid and after-paint hooks;
 * component staging registrations pass through unchanged. */
__attribute__((unused)) static const struct z7_display_hooks *z7_cr_wrap_display(const struct z7_display_hooks *h)
{
    if (!h || !h->grid_source || !h->after_paint) return h;
    z7_cr_hooks_copy=*h;
    z7_cr_chained_after=h->after_paint;
    z7_cr_hooks_copy.after_paint=z7_cr_after_paint_chained;
#ifdef Z7_SPLASH
    z7_cr_chained_before=h->before_paint;
    z7_cr_hooks_copy.before_paint=z7_cr_before_paint_chained;
#endif
    return &z7_cr_hooks_copy;
}
#endif
