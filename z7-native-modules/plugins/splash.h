/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * Rear-monitor start-up splash from the card module (notes/SPLASH.md).
 *
 * If A:\Z7SPLASH.RFG is on the card (tools/z7_splash_image.py; the same
 * 'Z7R1' 360x240 RGBA format as the composition reference), the module shows
 * it full screen on the rear monitor right after it starts, for Z7_SPLASH_MS
 * or until a button changes, then puts Nikon's screen back exactly.
 *
 * How the screen comes back. Nikon only repaints what changes, and it draws
 * soft-edged text and icons blended over whatever the layer holds, so the
 * splash must never be in the layer while Nikon paints. Around each Nikon
 * paint walk (before_paint / after_paint, GUI task):
 *   before: Nikon's transparent clear (command 0x42010017, poster 0x1042F5F7:
 *           clear colour 0,0,0,0, vgClear) and Nikon's own screen (`saved`)
 *           drawn back 1:1 through its image path, so Nikon paints over its
 *           own pixels exactly as without the splash;
 *   after:  the whole layer copied into `saved` (bottom-up rows flipped), then
 *           the splash drawn on top again (lock, target 2, producer
 *           0x10430257, finish, unlock).
 * Over a transparent layer Nikon's blend writes every saved pixel exactly,
 * transparent and half-transparent ones included. The splash ends after a
 * walk: the layer then already holds Nikon's own screen. Cost: the rear
 * monitor may show Nikon's screen for the length of a paint walk.
 * Show, swap and end run in the paint hooks (GUI task). The worker loads the file and ends the splash itself, under Nikon's
 * draw lock, only if no paint walk comes after it is due. Nothing is
 * written to the card or to any setting. Without the file nothing happens.
 */
#ifndef Z7_SPLASH_H
#define Z7_SPLASH_H
#include <stdint.h>
#include "display.h"

#define SP_W32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define SP_B8(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define SP_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
#ifndef Z7_SPLASH_MS
#define Z7_SPLASH_MS 2000u
#endif
enum { SP_W=360u, SP_H=240u, SP_STRIDE=368u, SP_HEADER=128u, SP_DATA=SP_STRIDE*SP_H*4u,
       SP_FILE=SP_HEADER+SP_DATA, SP_MAGIC=0x3152375au /* "Z7R1" */,
       SP_LW=720u, SP_LH=480u, SP_LAYER=SP_LW*SP_LH*4u };
enum { SP_OPEN=0x1027bfa3u, SP_READ=0x1027c019u, SP_CLOSE=0x1027bfcdu,
       SP_CLEAN=0x101e9f39u, SP_INVALIDATE=0x101e9f77u, SP_ALLOC=0x1016fe39u, SP_FREE=0x1016fe4bu,
       SP_CLOCK=0x101f50cdu, SP_LOCK=0x10413ff5u, SP_UNLOCK=0x10413ffbu, SP_TARGET=0x10414757u,
       SP_PRODUCER=0x10430257u, SP_TCLEAR=0x1042f5f7u,
       SP_FINISH=0x1042eb0fu,   /* command 0x42010011: vgFinish, runs and waits; does not present */
       SP_SW0=0xa1f90aa4u, SP_REGISTRY=0xa180ad84u, SP_FIRMWARE_HASH=0xca713e54u };
/* State. Only SHOWING draws; DONE and the errors are final for this boot. */
enum { SP_NOT_TRIED=0u, SP_READY=1u, SP_SHOWING=2u, SP_DONE=3u, SP_MISSING=4u, SP_READ_ERROR=5u,
       SP_SIZE=6u, SP_HEADER_BAD=7u, SP_CRC=8u, SP_NO_MEMORY=9u, SP_FIRMWARE=10u, SP_NO_SCREEN=11u,
       SP_CLOSE_ERROR=12u };
/* Why the splash ended (z7_sp_end_reason). */
enum { SPE_TIME=1u, SPE_KEY=2u, SPE_WORKER=3u, SPE_SCREEN=4u };
/* Show at the first suitable paint within SP_SHOW_WINDOW_MS of Nikon's first
 * paint walk, and never later than SP_LOAD_LIMIT_MS after loading (the camera
 * started on another screen): a late splash would surprise more than help. */
enum { SP_SHOW_WINDOW_MS=3000u, SP_LOAD_LIMIT_MS=30000u, SP_PAINT_GRACE_MS=400u };

static const char z7_sp_path[]="A:\\Z7SPLASH.RFG";
volatile uint32_t z7_sp_status, z7_sp_detail, z7_sp_crc, z7_sp_end_reason;
volatile uint32_t z7_sp_loaded_ms, z7_sp_shown_ms, z7_sp_ended_ms, z7_sp_paints, z7_sp_draws;
volatile uint32_t z7_sp_swaps, z7_sp_sw0, z7_sp_hook_calls, z7_sp_first_paint_ms;
static volatile uint32_t z7_sp_swapped;   /* before_paint put Nikon's screen back */
static uint32_t *z7_sp_src;     /* 368x240 splash, alpha forced opaque, top-down */
static uint32_t *z7_sp_saved;   /* 720x480 copy of Nikon's layer, top-down */
static void *z7_sp_src_owner, *z7_sp_saved_owner;
static uint32_t z7_sp_table[256];

/* Milliseconds, always odd: a stored stamp is never 0 (0 means "not set"),
 * and differences of two such values never wrap backwards. */
static uint32_t z7_sp_now(void)
{
    uint32_t time[2]={0,0};
    SP_F(SP_CLOCK,void,uint32_t *)(time);
    return time[1]|1u;
}
static uint32_t z7_sp_firmware_matches(void)
{
    static const uint32_t spans[][2]={{0x10413ff4u,12u},{0x10414756u,32u},{0x10430256u,0xd8u},{0x1042eb0eu,0x40u},
        {0x1042f5a8u,0x4eu},{0x1042f5f6u,0x60u},{0x101e9f38u,8u},{0x101e9f76u,4u},{0x1016fe38u,4u},{0x1016fe4au,4u},
        {0x101f50ccu,4u},{0x1027bfa2u,4u},{0x1027c018u,4u},{0x1027bfccu,4u}};
    uint32_t hash=2166136261u;
    for (uint32_t s=0;s<sizeof(spans)/sizeof(spans[0]);++s)
        for (uint32_t i=0;i<spans[s][1];++i) hash=(hash^SP_B8(spans[s][0]+i))*16777619u;
    return hash==SP_FIRMWARE_HASH;
}
static uint32_t z7_sp_crc32(const uint8_t *p, uint32_t n)
{
    if (!z7_sp_table[1])
        for (uint32_t i=0;i<256u;++i) {
            uint32_t c=i;
            for (uint32_t k=0;k<8u;++k) c=c&1u ? 0xedb88320u^(c>>1) : c>>1;
            z7_sp_table[i]=c;
        }
    uint32_t c=0xffffffffu;
    for (uint32_t i=0;i<n;++i) c=z7_sp_table[(c^p[i])&255u]^(c>>8);
    return c^0xffffffffu;
}
/* Per-line cache maintenance in 256 KiB pieces, as comp_ref.h. */
static void z7_sp_cache(uint32_t function, void *p, uint32_t n)
{
    for (uint32_t done=0;done<n;done+=0x40000u)
        SP_F(function,void,void *,uint32_t)((uint8_t *)p+done,n-done<0x40000u ? n-done : 0x40000u);
}
static uint32_t z7_sp_le32(const uint8_t *p) { return p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24; }
static uint32_t z7_sp_header_ok(const uint8_t *h)
{
    static const uint32_t expect[10]={SP_MAGIC,1u,SP_W,SP_H,SP_STRIDE,0u,SP_HEADER,SP_DATA,0u,0u};
    for (uint32_t i=0;i<10u;++i) if (i!=8u && z7_sp_le32(h+4u*i)!=expect[i]) return 0;
    for (uint32_t i=40u;i<SP_HEADER;++i) if (h[i]) return 0;
    return 1;
}
static void z7_sp_release(void)
{
    if (z7_sp_src_owner) SP_F(SP_FREE,void,void *)(z7_sp_src_owner);
    if (z7_sp_saved_owner) SP_F(SP_FREE,void,void *)(z7_sp_saved_owner);
    z7_sp_src_owner=z7_sp_saved_owner=0; z7_sp_src=z7_sp_saved=0;
}
/* Selected layer is the 720x480 RGBA rear GUI layer and the current target. */
static uint32_t *z7_sp_layer(void)
{
    uint32_t table=SP_W32(SP_REGISTRY+4u), selected=SP_B8(SP_REGISTRY);
    if (!table || (table&3u) || table>0xc0000000u-33u*20u || selected==255u) return 0;
    uint32_t r=table+2u*20u, pixels=SP_W32(r);
    if (!pixels || (pixels&3u) || SP_B8(r+4u)!=selected || (SP_W32(r+4u)>>16)!=SP_LW ||
        (SP_W32(r+8u)&65535u)!=SP_LH || SP_W32(r+12u)) return 0;
    if (SP_F(SP_TARGET,uint32_t,void)()!=2u) return 0;
    return (uint32_t *)(uintptr_t)pixels;
}
/* Screens the splash may cover: rear monitor, not a menu or playback. */
static uint32_t z7_sp_screen_ok(void)
{
    return (SP_W32(0xa1821370u+0x24u)&7u)==1u && !SP_B8(0xa18237c6u);
}
static void z7_sp_draw(uint32_t pixels, uint32_t w, uint32_t h, uint32_t stride)
{
    uint32_t n[22];
    for (uint32_t i=0;i<22u;++i) ((volatile uint32_t *)n)[i]=0;
    n[1]=1u; n[2]=pixels; n[5]=w|(h<<16); n[7]=SP_LW|(SP_LH<<16); n[18]=stride; n[19]=h;
    SP_F(SP_PRODUCER,void,uint32_t *)(n);
}
/* Layer row r (bottom-up) holds screen row 479-r; `saved` is top-down. */
static void z7_sp_copy_layer(const uint32_t *layer)
{
    z7_sp_cache(SP_INVALIDATE,(void *)layer,SP_LAYER);
    for (uint32_t r=0;r<SP_LH;++r) {
        const uint32_t *row=layer+r*SP_LW;
        uint32_t *keep=z7_sp_saved+(SP_LH-1u-r)*SP_LW;
        for (uint32_t x=0;x<SP_LW;++x) keep[x]=row[x];
    }
}
/* Put Nikon's own screen back into the layer: transparent clear, then
 * `saved` 1:1. Caller holds Nikon's draw lock and has checked the layer. */
static void z7_sp_put_back(void)
{
    z7_sp_cache(SP_CLEAN,z7_sp_saved,SP_LAYER);
    uint32_t d[8]={0,0,SP_LW,SP_LH,0,0,0,0};
    SP_F(SP_TCLEAR,void,uint32_t *)(d);
    z7_sp_draw((uint32_t)(uintptr_t)z7_sp_saved,SP_LW,SP_LH,SP_LW);
}
/* Caller holds Nikon's draw lock. `layer` is 0 when Nikon has moved to
 * another target; `restore` is 0 when the layer already holds Nikon's screen. */
static void z7_sp_end_locked(const uint32_t *layer, uint32_t restore, uint32_t reason)
{
    if (layer && restore) {
        z7_sp_put_back();
        SP_F(SP_FINISH,void,void)();
    }
    z7_sp_end_reason=reason;
    z7_sp_ended_ms=z7_sp_now();
    __atomic_store_n(&z7_sp_status,SP_DONE,__ATOMIC_RELEASE);
}
static uint32_t z7_sp_due(void)
{
    if (SP_W32(SP_SW0)!=z7_sp_sw0) return SPE_KEY;
    if (z7_sp_now()-z7_sp_shown_ms>=Z7_SPLASH_MS) return SPE_TIME;
    return 0;
}
/* Before Nikon's paint walk (GUI task): give Nikon its own screen back. */
__attribute__((noinline,used)) static void z7_sp_before_paint(void)
{
    if (__atomic_load_n(&z7_sp_status,__ATOMIC_ACQUIRE)!=SP_SHOWING) return;
    SP_F(SP_LOCK,void,void)();
    if (__atomic_load_n(&z7_sp_status,__ATOMIC_ACQUIRE)==SP_SHOWING && z7_sp_layer()) {
        z7_sp_put_back();
        SP_F(SP_FINISH,void,void)();   /* landed before any of Nikon's own operations */
        z7_sp_swapped=1; ++z7_sp_swaps;
    }
    SP_F(SP_UNLOCK,void,void)();
}
/* After Nikon's paint walk (GUI task). */
__attribute__((noinline,used)) static void z7_sp_after_paint(void)
{
    ++z7_sp_hook_calls;
    uint32_t s=__atomic_load_n(&z7_sp_status,__ATOMIC_ACQUIRE);
    if (s!=SP_READY && s!=SP_SHOWING) return;
    ++z7_sp_paints;
    if (!z7_sp_first_paint_ms) z7_sp_first_paint_ms=z7_sp_now();
    SP_F(SP_LOCK,void,void)();
    const uint32_t *layer=z7_sp_layer();
    uint32_t swapped=z7_sp_swapped;
    z7_sp_swapped=0;
    /* Nikon's walk is queued on the GPU: run it before the layer is read. */
    if (layer) SP_F(SP_FINISH,void,void)();
    if (s==SP_READY) {
        if (layer && z7_sp_screen_ok() && z7_sp_now()-z7_sp_first_paint_ms<SP_SHOW_WINDOW_MS) {
            z7_sp_copy_layer(layer);
            z7_sp_draw((uint32_t)(uintptr_t)z7_sp_src,SP_W,SP_H,SP_STRIDE);
            SP_F(SP_FINISH,void,void)();
            ++z7_sp_draws;
            z7_sp_sw0=SP_W32(SP_SW0);
            z7_sp_shown_ms=z7_sp_now();
            __atomic_store_n(&z7_sp_status,SP_SHOWING,__ATOMIC_RELEASE);
        }
    } else if (!layer) {
        /* Nikon moved to another target (EVF, a new screen): it draws that
         * itself; nothing of the splash is left to undo there. */
        z7_sp_end_locked(0,0,SPE_SCREEN);
    } else {
        uint32_t reason=z7_sp_due();
        /* Without a swap the layer still holds the splash under Nikon's walk. */
        if (swapped) z7_sp_copy_layer(layer);
        if (reason) z7_sp_end_locked(layer,!swapped,reason);
        else {
            z7_sp_draw((uint32_t)(uintptr_t)z7_sp_src,SP_W,SP_H,SP_STRIDE);
            SP_F(SP_FINISH,void,void)();
            ++z7_sp_draws;
        }
    }
    SP_F(SP_UNLOCK,void,void)();
    if (__atomic_load_n(&z7_sp_status,__ATOMIC_ACQUIRE)==SP_DONE) z7_sp_release();
}
static uint32_t z7_sp_load(void)
{
    if (!z7_sp_firmware_matches()) return SP_FIRMWARE;
    /* Open first: without the file nothing is allocated. */
    uint32_t fd=SP_F(SP_OPEN,uint32_t,const char *,uint32_t,uint32_t)(z7_sp_path,0,0);
    if ((int32_t)fd<0) { z7_sp_detail=fd; return SP_MISSING; }
    uint32_t capacity=SP_FILE+1u;
    z7_sp_src_owner=SP_F(SP_ALLOC,void *,uint32_t,uint32_t)(capacity+127u,0);
    z7_sp_saved_owner=SP_F(SP_ALLOC,void *,uint32_t,uint32_t)(SP_LAYER+127u,0);
    if (!z7_sp_src_owner || !z7_sp_saved_owner) { SP_F(SP_CLOSE,uint32_t,uint32_t)(fd); return SP_NO_MEMORY; }
    uint8_t *file=(uint8_t *)(((uintptr_t)z7_sp_src_owner+127u)&~(uintptr_t)127u);
    z7_sp_saved=(uint32_t *)(((uintptr_t)z7_sp_saved_owner+127u)&~(uintptr_t)127u);
    uint32_t actual=0;
    z7_sp_cache(SP_INVALIDATE,file,capacity);
    uint32_t result=SP_F(SP_READ,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,file,capacity,&actual);
    z7_sp_cache(SP_INVALIDATE,file,capacity);
    uint32_t closed=SP_F(SP_CLOSE,uint32_t,uint32_t)(fd);
    if (result) { z7_sp_detail=result; return SP_READ_ERROR; }
    if (closed) { z7_sp_detail=closed; return SP_CLOSE_ERROR; }
    if (actual!=SP_FILE) { z7_sp_detail=actual; return SP_SIZE; }
    if (!z7_sp_header_ok(file)) return SP_HEADER_BAD;
    z7_sp_crc=z7_sp_crc32(file+SP_HEADER,SP_DATA);
    if (z7_sp_crc!=z7_sp_le32(file+32u)) return SP_CRC;
    /* Opaque: the splash then covers the layer completely. Pixels move to the
     * 128-aligned start of the buffer (each read is ahead of its write). */
    uint32_t *pixels=(uint32_t *)(uintptr_t)file;
    for (uint32_t i=0;i<SP_STRIDE*SP_H;++i) {
        const uint8_t *p=file+SP_HEADER+4u*i;
        pixels[i]=p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|0xff000000u;
    }
    z7_sp_src=pixels;
    z7_sp_cache(SP_CLEAN,z7_sp_src,SP_DATA);
    return SP_READY;
}
/* Module worker. */
__attribute__((noinline,used)) static void z7_sp_worker(void)
{
    uint32_t s=__atomic_load_n(&z7_sp_status,__ATOMIC_ACQUIRE);
    if (s==SP_NOT_TRIED) {
        s=z7_sp_load();
        if (s!=SP_READY) { z7_sp_release(); z7_sp_status=s; return; }
        z7_sp_loaded_ms=z7_sp_now();
        __asm__ volatile("dmb sy" ::: "memory");
        __atomic_store_n(&z7_sp_status,SP_READY,__ATOMIC_RELEASE);
        return;
    }
    uint32_t now=z7_sp_now();
    if (s==SP_READY) {
        uint32_t first=z7_sp_first_paint_ms;
        if (now-z7_sp_loaded_ms<SP_LOAD_LIMIT_MS && (!first || now-first<SP_SHOW_WINDOW_MS)) return;
        /* Never shown (another screen at start): give up without drawing. */
        SP_F(SP_LOCK,void,void)();
        if (__atomic_load_n(&z7_sp_status,__ATOMIC_ACQUIRE)==SP_READY) {
            z7_sp_status=SP_NO_SCREEN;
            SP_F(SP_UNLOCK,void,void)();
            z7_sp_release();
            return;
        }
        SP_F(SP_UNLOCK,void,void)();
        return;
    }
    if (s!=SP_SHOWING) return;
    uint32_t reason=z7_sp_due();
    if (!reason) return;
    /* Normally the hook ends it after Nikon's next walk. */
    if (reason==SPE_TIME && now-z7_sp_shown_ms<Z7_SPLASH_MS+SP_PAINT_GRACE_MS) return;
    if (reason==SPE_KEY && now-z7_sp_shown_ms<Z7_SPLASH_MS) return;
    /* No paint came: end it here, under Nikon's draw lock. */
    SP_F(SP_LOCK,void,void)();
    if (__atomic_load_n(&z7_sp_status,__ATOMIC_ACQUIRE)==SP_SHOWING) {
        z7_sp_end_locked(z7_sp_layer(),1u,SPE_WORKER);
        SP_F(SP_UNLOCK,void,void)();
        z7_sp_release();
        return;
    }
    SP_F(SP_UNLOCK,void,void)();
}
#endif
