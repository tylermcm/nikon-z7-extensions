/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * On-camera screenshots of Nikon's own screen layer (notes/SCREENSHOTS.md).
 *
 * Nikon's display registry (0xA180AD84: selected logical id, then a pointer
 * to 33 records of 20 bytes) names the GUI layer the menus, Custom Settings
 * rows and shooting-screen overlays are drawn into. Record +0 is the pixel
 * address, +4 the logical id, +6/+8 width and height, +12 the format (0 =
 * RGBA, 4 bytes per pixel). The rows are stored bottom-up, as a BMP stores
 * them, so the module writes the layer behind a BITMAPV4 header with RGBA
 * masks and any PC shows it as is. In QEMU the rear layer (logical 2,
 * 720x480) equals the emulator's own screen in 345,574 of 345,600 pixels.
 *
 * Developer tool: nothing happens unless A:\Z7SHOT.ON is on the card at
 * power-on. Then holding Fn1 and AF-ON together takes one screenshot per
 * press of the pair, saved as A:\Z7SHnnnn.BMP (0001-9999, next free number).
 * The module worker copies the selected layer into a buffer from Nikon's
 * allocator (invalidated first, per line), then writes and frees it. No
 * property, setting or Nikon file is touched. The live image under the GUI
 * layer is a separate layer and is not in the picture.
 */
#ifndef Z7_SCREENSHOT_H
#define Z7_SCREENSHOT_H
#include <stdint.h>
#define SHOT_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define SHOT_H(a) (*(volatile uint16_t *)(uintptr_t)(a))
#define SHOT_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define SHOT_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
enum {
    SHOT_REGISTRY=0xa180ad84u, SHOT_RECORDS=33u, SHOT_RECORD=20u,
    SHOT_OPEN=0x1027bfa3u, SHOT_CREATE=0x1027c0dbu, SHOT_WRITE=0x1027c049u, SHOT_CLOSE=0x1027bfcdu,
    SHOT_CLEAN=0x101e9f39u, SHOT_INVALIDATE=0x101e9f77u, SHOT_ALLOC=0x1016fe39u, SHOT_FREE=0x1016fe4bu,
    SHOT_SW0=0xa1f90aa4u, SHOT_FN1=0x4000u, SHOT_AF_ON=0x200000u,
    SHOT_HEADER=122u, SHOT_MAX_W=1280u, SHOT_MAX_H=1024u,
};
/* z7_shot_status: 0 not armed (no Z7SHOT.ON), 1 armed, 2 last shot saved,
 * 3 no layer, 4 no memory, 5 no free name, 6 write error. */
volatile uint32_t z7_shot_status, z7_shot_count, z7_shot_detail, z7_shot_last_w, z7_shot_last_h;
static uint32_t z7_shot_checked, z7_shot_held, z7_shot_next=1u;
static char z7_shot_name[]="A:\\Z7SH0000.BMP";

static void z7_shot_cache(uint32_t function, void *p, uint32_t n)
{
    /* Nikon's cache helpers switch to a whole-cache call above 0x45000 bytes:
     * stay on the per-line path, as comp_ref.h does. */
    for (uint32_t done=0;done<n;done+=0x40000u)
        SHOT_F(function,void,void *,uint32_t)((uint8_t *)p+done,n-done<0x40000u ? n-done : 0x40000u);
}
static uint32_t z7_shot_exists(const char *path)
{
    uint32_t fd=SHOT_F(SHOT_OPEN,uint32_t,const char *,uint32_t,uint32_t)(path,0,0);
    if ((int32_t)fd<0) return 0;
    SHOT_F(SHOT_CLOSE,uint32_t,uint32_t)(fd);
    return 1;
}
static void z7_shot_put16(uint8_t *p, uint32_t v) { p[0]=(uint8_t)v; p[1]=(uint8_t)(v>>8); }
static void z7_shot_put32(uint8_t *p, uint32_t v) { for (uint32_t i=0;i<4u;++i) p[i]=(uint8_t)(v>>(8u*i)); }
/* BITMAPFILEHEADER + BITMAPV4HEADER, 32 bpp, BI_BITFIELDS, bottom-up rows. */
static void z7_shot_header(uint8_t *h, uint32_t w, uint32_t hgt)
{
    for (uint32_t i=0;i<SHOT_HEADER;++i) h[i]=0;
    uint32_t data=w*hgt*4u;
    h[0]='B'; h[1]='M'; z7_shot_put32(h+2,SHOT_HEADER+data); z7_shot_put32(h+10,SHOT_HEADER);
    z7_shot_put32(h+14,108u); z7_shot_put32(h+18,w); z7_shot_put32(h+22,hgt);
    z7_shot_put16(h+26,1u); z7_shot_put16(h+28,32u); z7_shot_put32(h+30,3u); z7_shot_put32(h+34,data);
    z7_shot_put32(h+38,2835u); z7_shot_put32(h+42,2835u);
    z7_shot_put32(h+54,0x000000ffu); z7_shot_put32(h+58,0x0000ff00u);   /* R, G */
    z7_shot_put32(h+62,0x00ff0000u); z7_shot_put32(h+66,0xff000000u);   /* B, A */
    h[70]='B'; h[71]='G'; h[72]='R'; h[73]='s';                          /* LCS_sRGB */
}
static uint32_t z7_shot_free_name(void)
{
    for (uint32_t n=z7_shot_next;n<=9999u;++n) {
        uint32_t v=n;
        for (int i=10;i>=7;--i) { z7_shot_name[i]=(char)('0'+v%10u); v/=10u; }
        if (!z7_shot_exists(z7_shot_name)) { z7_shot_next=n+1u; return 1; }
    }
    return 0;
}
__attribute__((noinline)) static uint32_t z7_shot_take(void)
{
    uint8_t selected=SHOT_B(SHOT_REGISTRY);
    uint32_t table=SHOT_W(SHOT_REGISTRY+4u);
    if (selected>=SHOT_RECORDS || !table || (table&3u)) return 3;
    uint32_t r=table+selected*SHOT_RECORD;
    uint32_t pixels=SHOT_W(r), w=SHOT_H(r+6u), h=SHOT_H(r+8u);
    if (!pixels || (pixels&3u) || SHOT_W(r+12u) || !w || !h || w>SHOT_MAX_W || h>SHOT_MAX_H) { z7_shot_detail=r; return 3; }
    uint32_t data=w*h*4u, total=SHOT_HEADER+data;
    void *owner=SHOT_F(SHOT_ALLOC,void *,uint32_t,uint32_t)(total+63u,0);
    if (!owner) return 4;
    uint8_t *file=(uint8_t *)(((uintptr_t)owner+63u)&~(uintptr_t)63u);
    z7_shot_header(file,w,h);
    z7_shot_cache(SHOT_INVALIDATE,(void *)(uintptr_t)pixels,data);
    const volatile uint32_t *src=(const volatile uint32_t *)(uintptr_t)pixels;
    /* The 122-byte header leaves the pixels 2 bytes off word alignment: store bytes. */
    for (uint32_t i=0;i<data/4u;++i) {
        uint32_t v=src[i];
        uint8_t *p=file+SHOT_HEADER+4u*i;
        p[0]=(uint8_t)v; p[1]=(uint8_t)(v>>8); p[2]=(uint8_t)(v>>16); p[3]=(uint8_t)(v>>24);
    }
    z7_shot_cache(SHOT_CLEAN,file,total);
    uint32_t result=5;
    if (z7_shot_free_name()) {
        uint32_t fd=SHOT_F(SHOT_CREATE,uint32_t,const char *,uint32_t)(z7_shot_name,0),actual=0;
        result=6;
        if ((int32_t)fd>=0) {
            uint32_t wr=SHOT_F(SHOT_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,file,total,&actual);
            uint32_t closed=SHOT_F(SHOT_CLOSE,uint32_t,uint32_t)(fd);
            if (!wr && !closed && actual==total) { result=2; z7_shot_last_w=w; z7_shot_last_h=h; }
            else z7_shot_detail=wr ? wr : closed ? closed : actual;
        } else z7_shot_detail=fd;
    }
    SHOT_F(SHOT_FREE,void,void *)(owner);
    return result;
}
/* Module worker: arm once from the card, then one shot per Fn1+AF-ON press. */
__attribute__((noinline)) static void z7_shot_worker(void)
{
    if (!z7_shot_checked) {
        z7_shot_checked=1;
        z7_shot_status=z7_shot_exists("A:\\Z7SHOT.ON") ? 1u : 0u;
    }
    if (!z7_shot_status) return;
    uint32_t both=(SHOT_W(SHOT_SW0)&(SHOT_FN1|SHOT_AF_ON))==(SHOT_FN1|SHOT_AF_ON);
    if (both && !z7_shot_held) {
        uint32_t r=z7_shot_take();
        z7_shot_status=r;
        if (r==2u) ++z7_shot_count;
    }
    z7_shot_held=both;
}
#endif
