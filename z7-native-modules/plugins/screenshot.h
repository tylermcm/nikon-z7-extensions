/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * On-camera screenshots, version 2 (notes/SCREENSHOTS.md,
 * notes/Z7_SCREENSHOTS_V2.md). Lessons ported from the owner's camera-verified
 * Z 7II version (z7ii-extensions, branch screenshots-pr, MIT, our own code);
 * every address below is the original Z7's, from this repository.
 *
 * Nikon's display registry (0xA180AD84: selected logical id, then a pointer
 * to 33 records of 20 bytes) names the GUI layer the menus, Custom Settings
 * rows and shooting-screen overlays are drawn into. Record +0 is the pixel
 * address, +4 the logical id, +6/+8 width and height, +12 the format (0 =
 * RGBA, straight alpha). In QEMU the rear layer (logical 2, 720x480, stored
 * bottom-up) equals the emulator's screen in 345,574 of 345,600 pixels.
 *
 * Developer tool: nothing happens unless A:\Z7SHOT.ON is on the card at
 * power-on. Then:
 *  - Trigger. Fn1 pressed freezes the screen at once, from Nikon's input task
 *    BEFORE Nikon's GUI sees the press (the input-service callback word
 *    0xA1815A74 that f10 already wraps, subselector_nav.h): a menu is copied
 *    even if Fn1 closes it. AF-ON pressed while Fn1 is still held, within
 *    5 s, confirms; Fn1 released first, or 5 s, discards. AF-ON already held
 *    when Fn1 goes down confirms at once (the old "press both" still works).
 *    Without the hook (any stock word differs) the module worker polls the
 *    pair as version 1 did, about once a second.
 *  - Orientation per source: shooting, menu, playback and other screens each
 *    have their own row order (z7_shot_bottom_up[]); the BMP is written
 *    top-down whatever the source.
 *  - GUI alpha is composited onto opaque black, or onto the live image.
 *  - Live view (photo shooting screen, rear LCD only): one frame of the LCD
 *    controller's scanned-out Y/UV bank (instance 1, 0x20144000) is read at
 *    the trigger, converted BT.601 limited range and scaled to 720x480 under
 *    the GUI. Read-only; any check failing gives the GUI on black. Playback
 *    is GUI only.
 *  - One buffer, allocated once when armed (no allocation per shot or in the
 *    input task). The worker writes A:\Z7SHnnnn.BMP (never overwriting).
 *  - A native text "Screenshot saved" / "Screenshot failed" for ~1.5 s on
 *    the shooting screen (the battery/focal HUD text object kind, label slot
 *    240, object 1197); a press while it shows is refused, so it is never in
 *    a picture.
 *  - One log line per attempt in A:\Z7SLnnnn.LOG (one file per power-on).
 * JPEG: native DCF reservation, 4:2:2 main/thumbnail/MPF previews, using the
 * unused buffer tail. A JPEG failure keeps the exact BMP and is logged.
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
    SHOT_CLOCK=0x101f50cdu,                  /* t[1]: millisecond counter (pixel_nikon_menu.h) */
    SHOT_SW0=0xa1f90aa4u,                    /* switch object group SW0: +0 current */
    SHOT_SW0_PRESSED=0xa1f90ab0u,            /* SW0 +0xC: pressed edges (0x101AE622) */
    SHOT_FN1=0x4000u, SHOT_AF_ON=0x200000u,
    SHOT_PAGES=0xa181f91cu,                  /* GUI page list {4, 40, count, data} */
    SHOT_MENU_ROOT=0x00010002u,
    SHOT_OUTPUT=0xa1821394u,                 /* &7: 1 rear LCD (comp_ref.h gate) */
    SHOT_MOVIE=0xa201d4d0u+0x40u,            /* nonzero: movie mode */
    SHOT_FULL_PRESS=0xa18b89e4u,             /* shutter fully pressed (trap_fire.h) */
    SHOT_L1=0xa2a04000u,                     /* first-level page table (raw_probe.h) */
    SHOT_LCDC=0x20144000u,                   /* LCD controller, instance 1 (QEMU model) */
    SHOT_HEADER=122u, SHOT_LEAD=6u,          /* file at base+6: pixels at base+128 */
    SHOT_MAX_W=1280u, SHOT_MAX_H=1024u,
    SHOT_CONFIRM_MS=5000u, SHOT_SAVE_WAIT_MS=5000u, SHOT_POPUP_MS=1500u,
};
/* Row order per source: 1 = the layer is stored bottom-up (QEMU: menus,
 * DISPLAY_SETTINGS.md: shooting overlays in the same layer). Playback and
 * other screens are assumed the same; the camera run settles each. */
enum { SHOT_KIND_SHOOT, SHOT_KIND_MENU, SHOT_KIND_PLAYBACK, SHOT_KIND_OTHER };
static const uint8_t z7_shot_bottom_up[4]={1u,1u,1u,1u};

/* z7_shot_status: 0 not armed (no Z7SHOT.ON), 1 armed, 2 last shot saved,
 * 3 no layer, 4 no memory, 5 no free name, 6 write error, 7 busy/refused. */
enum { SHOT_ST_OFF, SHOT_ST_ARMED, SHOT_ST_SAVED, SHOT_ST_NO_LAYER, SHOT_ST_NO_MEMORY,
       SHOT_ST_NO_NAME, SHOT_ST_IO, SHOT_ST_BUSY };
enum { SHOT_IDLE, SHOT_COPYING, SHOT_WAIT_CONFIRM, SHOT_QUEUED, SHOT_SAVING };
enum { SR_SAVED, SR_RELEASED, SR_TIMEOUT, SR_POPUP, SR_BUSY, SR_NO_LAYER, SR_NO_MEMORY,
       SR_NO_NAME, SR_IO, SR_SAVE_TIMEOUT };
/* Live-view outcome. */
enum { LV_NONE, LV_OK, LV_NOT_SHOOT, LV_OUTPUT, LV_MOVIE, LV_LAYER, LV_MMIO, LV_FORMAT,
       LV_GEOMETRY, LV_MAPPING, LV_TORN };
struct z7_shot_attempt {
    uint32_t id, source, result, start, confirm_ms, copy_ms, save_ms, kind, selected, w, h,
             order, output, movie, lv, lv_format, lv_w, lv_h, lv_pitch, lv_bank, lv_y, lv_uv,
             lv_retry, number, detail, pages, jpeg, jpeg_id, jpeg_detail, jpeg_bytes, jpeg_notice;
};
volatile uint32_t z7_shot_status, z7_shot_count, z7_shot_detail, z7_shot_last_w, z7_shot_last_h;
volatile uint32_t z7_shot_job, z7_shot_hook_events, z7_shot_attempts, z7_shot_log_written, z7_shot_log_errors;
volatile uint32_t z7_shot_popup_visible, z7_shot_popup_request, z7_shot_popup_shown;
volatile uint32_t z7_shot_buffer_bytes;
volatile uint32_t z7_shot_hooked;              /* 1 once subselector_nav.h wrapped the input word */
static uint32_t z7_shot_checked, z7_shot_held=1u, z7_shot_poll_held=1u, z7_shot_next=1u;
static uint32_t z7_shot_started, z7_shot_confirmed;
static volatile uint32_t z7_shot_popup_hidden;   /* clock when the text was last hidden, |1 */
static uint32_t z7_shot_file_bytes, z7_shot_file_w, z7_shot_file_h;
static uint8_t *z7_shot_file;                  /* header at +0, pixels at +122 (word aligned) */
static uint32_t z7_shot_capacity;              /* pixel bytes the buffer holds */
static struct z7_shot_attempt z7_shot_current;
static char z7_shot_name[]="A:\\Z7SH0000.BMP";
static uint16_t z7_shot_columns[720];

static uint32_t z7_shot_now(void)
{
    uint32_t t[2]={0,0};
    SHOT_F(SHOT_CLOCK,void,uint32_t *)(t);
    return t[1];
}
/* (v+127)/255 for v <= 255*255, without a divide. */
static uint32_t z7_shot_div255(uint32_t v) { v+=128u; return (v+(v>>8))>>8; }

/* Word copy and clear without memcpy/memset calls (no C library here). */
static void z7_shot_words(void *dst, const void *src, uint32_t bytes)
{
    volatile uint32_t *d=(volatile uint32_t *)dst; const uint32_t *s=(const uint32_t *)src;
    for (uint32_t i=0;i<bytes/4u;++i) d[i]=s ? s[i] : 0u;
}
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
/* BITMAPFILEHEADER + BITMAPV4HEADER, 32 bpp, BI_BITFIELDS, TOP-DOWN rows
 * (negative height): the module orients each source itself. */
static void z7_shot_header(uint8_t *h, uint32_t w, uint32_t hgt)
{
    for (uint32_t i=0;i<SHOT_HEADER;++i) h[i]=0;
    uint32_t data=w*hgt*4u;
    h[0]='B'; h[1]='M'; z7_shot_put32(h+2,SHOT_HEADER+data); z7_shot_put32(h+10,SHOT_HEADER);
    z7_shot_put32(h+14,108u); z7_shot_put32(h+18,w); z7_shot_put32(h+22,0u-hgt);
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
        if (!z7_shot_exists(z7_shot_name)) { z7_shot_next=n+1u; return n; }
    }
    return 0;
}

/* ---- Attempt log: metadata ring filled by any task, text and file I/O on
 * the worker only. ---- */
enum { SHOT_RING=8u, SHOT_LOG_LIMIT=16384u };
static struct { volatile uint32_t ready; struct z7_shot_attempt record; } z7_shot_ring[SHOT_RING];
static volatile uint32_t z7_shot_ring_head, z7_shot_ring_tail, z7_shot_log_dropped;
static _Alignas(64) char z7_shot_log[SHOT_LOG_LIMIT];
static uint32_t z7_shot_log_size, z7_shot_log_next=1u, z7_shot_log_dirty, z7_shot_log_named;
static char z7_shot_log_path[]="A:\\Z7SL0000.LOG";
/* Several producers (input task, worker): reserve a slot, fill, publish. */
static void z7_shot_push(struct z7_shot_attempt *a, uint32_t result)
{
    a->result=result;
    for (uint32_t retry=0;retry<4u;++retry) {
        uint32_t head=__atomic_load_n(&z7_shot_ring_head,__ATOMIC_RELAXED);
        if (head-__atomic_load_n(&z7_shot_ring_tail,__ATOMIC_ACQUIRE)>=SHOT_RING) break;
        uint32_t expected=head;
        if (__atomic_compare_exchange_n(&z7_shot_ring_head,&expected,head+1u,0,__ATOMIC_ACQ_REL,__ATOMIC_RELAXED)) {
            z7_shot_words(&z7_shot_ring[head&(SHOT_RING-1u)].record,a,sizeof *a);
            __atomic_store_n(&z7_shot_ring[head&(SHOT_RING-1u)].ready,1u,__ATOMIC_RELEASE);
            return;
        }
    }
    ++z7_shot_log_dropped;
}
static void z7_shot_text(const char *s)
{
    while (*s && z7_shot_log_size<SHOT_LOG_LIMIT-2u) z7_shot_log[z7_shot_log_size++]=*s++;
}
static void z7_shot_number(const char *key, uint32_t v, uint32_t hex)
{
    char d[10]; uint32_t n=0;
    z7_shot_text(key);
    if (hex) {
        z7_shot_text("0x");
        do { uint32_t k=v&15u; d[n++]=(char)(k<10u ? '0'+k : 'a'+k-10u); v>>=4; } while (v);
    } else do { d[n++]=(char)('0'+v%10u); v/=10u; } while (v);
    while (n && z7_shot_log_size<SHOT_LOG_LIMIT-2u) z7_shot_log[z7_shot_log_size++]=d[--n];
}
static void z7_shot_format(const struct z7_shot_attempt *a)
{
    static const char *const results[]={"saved","fn_released","confirm_timeout","popup_busy","busy",
        "no_layer","no_memory","no_name","write_error","save_timeout"};
    static const char *const kinds[]={"shoot","menu","playback","other"};
    static const char *const lvs[]={"none","ok","not_shoot","output","movie","layer","mmio","format",
        "geometry","mapping","torn"};
    z7_shot_number("id=",a->id,0);
    z7_shot_text(a->source==1 ? " src=hook" : a->source==2 ? " src=poll" : " src=gui");
    z7_shot_text(" result="); z7_shot_text(results[a->result<10u ? a->result : 4u]);
    z7_shot_number(" t=",a->start,0); z7_shot_number(" confirm_ms=",a->confirm_ms,0);
    z7_shot_number(" copy_ms=",a->copy_ms,0); z7_shot_number(" save_ms=",a->save_ms,0);
    z7_shot_text(" kind="); z7_shot_text(kinds[a->kind&3u]);
    z7_shot_number(" pages=",a->pages,0); z7_shot_number(" sel=",a->selected,0);
    z7_shot_number(" w=",a->w,0); z7_shot_number(" h=",a->h,0);
    z7_shot_text(a->order ? " order=bottom_up" : " order=top_down");
    z7_shot_number(" output=",a->output,0); z7_shot_number(" movie=",a->movie,0);
    z7_shot_text(" lv="); z7_shot_text(lvs[a->lv<11u ? a->lv : 0u]);
    z7_shot_number(" lv_fmt=",a->lv_format,1); z7_shot_number(" lv_w=",a->lv_w,0);
    z7_shot_number(" lv_h=",a->lv_h,0); z7_shot_number(" lv_pitch=",a->lv_pitch,0);
    z7_shot_number(" lv_bank=",a->lv_bank,0); z7_shot_number(" lv_y=",a->lv_y,1);
    z7_shot_number(" lv_uv=",a->lv_uv,1); z7_shot_number(" lv_retry=",a->lv_retry,0);
    z7_shot_number(" number=",a->number,0); z7_shot_number(" detail=",a->detail,1);
    z7_shot_number(" jpeg=",a->jpeg,0); z7_shot_number(" jpeg_id=",a->jpeg_id,1);
    z7_shot_number(" jpeg_detail=",a->jpeg_detail,1); z7_shot_number(" jpeg_bytes=",a->jpeg_bytes,0);
    z7_shot_number(" jpeg_notice=",a->jpeg_notice,0);
    z7_shot_number(" dropped=",z7_shot_log_dropped,0);
    z7_shot_text("\r\n");
}
/* Worker: format queued lines, then rewrite this power-on's log file whole
 * (no append call is needed). A full file starts the next one. */
static void z7_shot_log_flush(void)
{
    while (z7_shot_ring_tail!=__atomic_load_n(&z7_shot_ring_head,__ATOMIC_ACQUIRE)) {
        uint32_t slot=z7_shot_ring_tail&(SHOT_RING-1u);
        if (!__atomic_load_n(&z7_shot_ring[slot].ready,__ATOMIC_ACQUIRE)) break;
        if (z7_shot_log_size>SHOT_LOG_LIMIT-512u) {
            /* This file is full: write it once more, then start the next. */
            if (z7_shot_log_dirty) break;
            z7_shot_log_size=0; z7_shot_log_named=0;
        }
        z7_shot_format(&z7_shot_ring[slot].record);
        __atomic_store_n(&z7_shot_ring[slot].ready,0u,__ATOMIC_RELEASE);
        __atomic_store_n(&z7_shot_ring_tail,z7_shot_ring_tail+1u,__ATOMIC_RELEASE);
        z7_shot_log_dirty=1;
    }
    if (!z7_shot_log_dirty) return;
    if (!z7_shot_log_named) {                /* pick a new file name */
        z7_shot_log_named=1;
        uint32_t found=0;
        for (uint32_t n=z7_shot_log_next;n<=9999u && !found;++n) {
            uint32_t v=n;
            for (int i=10;i>=7;--i) { z7_shot_log_path[i]=(char)('0'+v%10u); v/=10u; }
            if (!z7_shot_exists(z7_shot_log_path)) { z7_shot_log_next=n+1u; found=1; }
        }
        if (!found) { z7_shot_log_dirty=0; ++z7_shot_log_errors; return; }
    }
    z7_shot_cache(SHOT_CLEAN,z7_shot_log,z7_shot_log_size);
    uint32_t fd=SHOT_F(SHOT_CREATE,uint32_t,const char *,uint32_t)(z7_shot_log_path,0),actual=0;
    uint32_t ok=0;
    if ((int32_t)fd>=0) {
        uint32_t wr=SHOT_F(SHOT_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_shot_log,z7_shot_log_size,&actual);
        uint32_t closed=SHOT_F(SHOT_CLOSE,uint32_t,uint32_t)(fd);
        ok=!wr && !closed && actual==z7_shot_log_size;
    }
    if (ok) { ++z7_shot_log_written; z7_shot_log_dirty=0; } else ++z7_shot_log_errors;
}

/* ---- Sources ---- */
static uint32_t z7_shot_ram(uint32_t p, uint32_t n)
{
    return !(p&3u) && p>=0xa0000000u && p<0xb0000000u && n<=0xb0000000u-p;
}
/* Which screen the GUI shows: the page list as f10 reads it. */
static uint32_t z7_shot_kind(uint32_t *pages)
{
    uint32_t list=SHOT_W(SHOT_PAGES);
    *pages=0;
    if (!list) return SHOT_KIND_SHOOT;
    if (!z7_shot_ram(list,16)) return SHOT_KIND_OTHER;
    uint32_t count=SHOT_W(list+8u), data=SHOT_W(list+12u);
    *pages=count;
    if (!count) return SHOT_KIND_SHOOT;
    if (SHOT_W(list)!=4u || SHOT_W(list+4u)!=40u || count>40u || !z7_shot_ram(data,4)) return SHOT_KIND_OTHER;
    uint32_t page=SHOT_W(data);
    if (!z7_shot_ram(page,4)) return SHOT_KIND_OTHER;
    uint32_t id=SHOT_W(page);
    if (id==SHOT_MENU_ROOT) return SHOT_KIND_MENU;
    if ((id&0xffffu)==3u) return SHOT_KIND_PLAYBACK;
    return SHOT_KIND_OTHER;
}
/* One section entry of Nikon's page table must map `a` as itself (or by
 * Nikon's own second-level table) before an MMIO read. */
static uint32_t z7_shot_mmio_ok(uint32_t a)
{
    uint32_t s=a>>20, e=SHOT_W(SHOT_L1+4u*s);
    if ((e&3u)==0u || (e&3u)==3u) return 0;
    if ((e&3u)==2u && (e>>20)!=s) return 0;
    return 1;
}
/* Every section of a frame buffer must be identity-mapped normal memory. */
static uint32_t z7_shot_identity(uint32_t a, uint32_t n)
{
    if (!n || a+n<a) return 0;
    for (uint32_t s=a>>20;s<=(a+n-1u)>>20;++s) {
        uint32_t e=SHOT_W(SHOT_L1+4u*s)^(s<<20);
        if (e!=0x14422u && e!=0x14426u) return 0;
    }
    return 1;
}
struct z7_shot_lv { uint32_t y, uv, w, h, pitch, uv_pitch, nv12, bank; };
/* LCD controller registers as the native writers 0x10241706 (+0x200 format),
 * 0x10241698/0x10243594 (+0x210.. Y, +0x220.. UV per bank) and 0x102416CC
 * (+0x260 bits 8-9: bank on screen) leave them in QEMU (nikon-z7-lab.c
 * z7_lcd_present): 0x300004 two-plane 4:2:0, 0x300000 4:2:2, +0x204 w|h<<16,
 * +0x240/+0x250 pitches. Not yet seen on the camera: every value is checked. */
static uint32_t z7_shot_lv_read(struct z7_shot_lv *v, struct z7_shot_attempt *a)
{
    if (!z7_shot_mmio_ok(SHOT_LCDC)) return LV_MMIO;
    uint32_t format=SHOT_W(SHOT_LCDC+0x200u), size=SHOT_W(SHOT_LCDC+0x204u);
    uint32_t bank=(SHOT_W(SHOT_LCDC+0x260u)>>8)&3u;
    v->w=size&0xffffu; v->h=size>>16; v->pitch=SHOT_W(SHOT_LCDC+0x240u); v->uv_pitch=SHOT_W(SHOT_LCDC+0x250u);
    v->bank=bank; v->y=SHOT_W(SHOT_LCDC+0x210u+4u*bank); v->uv=SHOT_W(SHOT_LCDC+0x220u+4u*bank);
    a->lv_format=format; a->lv_w=v->w; a->lv_h=v->h; a->lv_pitch=v->pitch; a->lv_bank=bank;
    a->lv_y=v->y; a->lv_uv=v->uv;
    if (format!=0x300004u && format!=0x300000u) return LV_FORMAT;
    v->nv12=format==0x300004u;
    if (v->w<640u || v->w>2048u || v->h<400u || v->h>1536u || (v->w&1u) || (v->h&1u) ||
        v->pitch<v->w || v->pitch>4096u || v->uv_pitch<v->w || v->uv_pitch>4096u) return LV_GEOMETRY;
    uint32_t uv_rows=v->nv12 ? v->h>>1 : v->h;
    if ((v->y&63u) || (v->uv&63u) || !z7_shot_identity(v->y,v->pitch*v->h) ||
        !z7_shot_identity(v->uv,v->uv_pitch*uv_rows)) return LV_MAPPING;
    z7_shot_cache(SHOT_INVALIDATE,(void *)(uintptr_t)v->y,v->pitch*v->h);
    z7_shot_cache(SHOT_INVALIDATE,(void *)(uintptr_t)v->uv,v->uv_pitch*uv_rows);
    return LV_OK;
}
static uint8_t z7_shot_clip(int32_t v) { return v<0 ? 0u : v>255 ? 255u : (uint8_t)v; }

/* Freeze the selected layer into the buffer, oriented, composited onto the
 * live image or opaque black. Input task (or the worker without the hook).
 * Read-only on everything Nikon owns. */
__attribute__((noinline)) static uint32_t z7_shot_snapshot(struct z7_shot_attempt *a)
{
    uint32_t t0=z7_shot_now();
    a->kind=z7_shot_kind(&a->pages);
    a->output=SHOT_W(SHOT_OUTPUT)&7u; a->movie=SHOT_B(SHOT_MOVIE);
    uint8_t selected=SHOT_B(SHOT_REGISTRY);
    uint32_t table=SHOT_W(SHOT_REGISTRY+4u);
    a->selected=selected;
    if (selected>=SHOT_RECORDS || !table || (table&3u)) return SR_NO_LAYER;
    uint32_t r=table+selected*SHOT_RECORD;
    uint32_t pixels=SHOT_W(r), w=SHOT_H(r+6u), h=SHOT_H(r+8u);
    a->w=w; a->h=h;
    if (!pixels || (pixels&3u) || SHOT_W(r+12u) || !w || !h || w>SHOT_MAX_W || h>SHOT_MAX_H) { a->detail=r; return SR_NO_LAYER; }
    if (!z7_shot_file) return SR_NO_MEMORY;
    uint32_t data=w*h*4u;
    if (data>z7_shot_capacity) { a->detail=data; return SR_NO_MEMORY; }
    uint32_t bottom_up=z7_shot_bottom_up[a->kind&3u];
    a->order=bottom_up;
    struct z7_shot_lv lv; z7_shot_words(&lv,0,sizeof lv);
    a->lv=a->kind!=SHOT_KIND_SHOOT ? LV_NOT_SHOOT : a->output!=1u ? LV_OUTPUT : a->movie ? LV_MOVIE :
        (w!=720u || h!=480u) ? LV_LAYER : LV_NONE;
    z7_shot_cache(SHOT_INVALIDATE,(void *)(uintptr_t)pixels,data);
    for (uint32_t attempt=0;attempt<2u;++attempt) {
        if (a->lv==LV_NONE || a->lv==LV_TORN) a->lv=z7_shot_lv_read(&lv,a);
        if (a->lv==LV_OK) {
            uint32_t acc=0,lx=0;
            for (uint32_t x=0;x<w;++x) {        /* x*lv.w/720 without a divide */
                z7_shot_columns[x]=(uint16_t)lx;
                acc+=lv.w; while (acc>=w) { acc-=w; ++lx; }
            }
        }
        uint32_t acc_y=0,ly=0;
        for (uint32_t y=0;y<h;++y) {
            const volatile uint32_t *src=(const volatile uint32_t *)(uintptr_t)(pixels+(bottom_up ? h-1u-y : y)*w*4u);
            uint32_t *dst=(uint32_t *)(void *)(z7_shot_file+SHOT_HEADER+y*w*4u);
            const volatile uint8_t *yrow=0,*uvrow=0;
            if (a->lv==LV_OK) {
                yrow=(const volatile uint8_t *)(uintptr_t)(lv.y+ly*lv.pitch);
                uvrow=(const volatile uint8_t *)(uintptr_t)(lv.uv+(lv.nv12 ? ly>>1 : ly)*lv.uv_pitch);
                acc_y+=lv.h; while (acc_y>=h) { acc_y-=h; ++ly; }
            }
            for (uint32_t x=0;x<w;++x) {
                uint32_t v=src[x], alpha=v>>24, br=0, bg=0, bb=0;
                if (yrow && alpha!=255u) {
                    uint32_t lx=z7_shot_columns[x];
                    int32_t Y=(int32_t)yrow[lx]-16, U=(int32_t)uvrow[lx&~1u]-128, V=(int32_t)uvrow[lx|1u]-128;
                    if (Y<0) Y=0;
                    br=z7_shot_clip((298*Y+409*V+128)>>8);
                    bg=z7_shot_clip((298*Y-100*U-208*V+128)>>8);
                    bb=z7_shot_clip((298*Y+516*U+128)>>8);
                }
                uint32_t inv=255u-alpha;
                uint32_t rr=z7_shot_div255((v&255u)*alpha+br*inv);
                uint32_t gg=z7_shot_div255(((v>>8)&255u)*alpha+bg*inv);
                uint32_t bl=z7_shot_div255(((v>>16)&255u)*alpha+bb*inv);
                dst[x]=rr|(gg<<8)|(bl<<16)|0xff000000u;
            }
        }
        if (a->lv!=LV_OK) break;
        /* The bank on screen changed during the copy: read once more. */
        if (((SHOT_W(SHOT_LCDC+0x260u)>>8)&3u)==lv.bank) break;
        a->lv=LV_TORN; a->lv_retry=attempt+1u;
    }
    z7_shot_header(z7_shot_file,w,h);
    z7_shot_file_bytes=SHOT_HEADER+data; z7_shot_file_w=w; z7_shot_file_h=h;
    a->copy_ms=z7_shot_now()-t0;
    return SR_SAVED;
}

static void z7_shot_begin(struct z7_shot_attempt *a, uint32_t source, uint32_t now)
{
    z7_shot_words(a,0,sizeof *a);
    a->id=__atomic_add_fetch(&z7_shot_attempts,1u,__ATOMIC_RELAXED); a->source=source; a->start=now;
    a->kind=z7_shot_kind(&a->pages);
}
/* Take the snapshot for an Fn1 edge (or a polled pair); `confirmed` queues
 * the save at once. */
static void z7_shot_trigger(uint32_t source, uint32_t now, uint32_t confirmed)
{
    struct z7_shot_attempt a;
    z7_shot_begin(&a,source,now);
    uint32_t hidden=z7_shot_popup_hidden;
    if (__atomic_load_n(&z7_shot_popup_visible,__ATOMIC_ACQUIRE) || (hidden && now-hidden<300u)) {
        z7_shot_push(&a,SR_POPUP); return;   /* the text, or its erase, may still be on screen */
    }
    uint32_t idle=SHOT_IDLE;
    if (!__atomic_compare_exchange_n(&z7_shot_job,&idle,SHOT_COPYING,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) {
        z7_shot_push(&a,SR_BUSY); return;
    }
    uint32_t r=z7_shot_snapshot(&a);
    if (r!=SR_SAVED) {
        z7_shot_status=r==SR_NO_MEMORY ? SHOT_ST_NO_MEMORY : SHOT_ST_NO_LAYER;
        z7_shot_detail=a.detail; z7_shot_push(&a,r);
        __atomic_store_n(&z7_shot_popup_request,2u,__ATOMIC_RELEASE);
        __atomic_store_n(&z7_shot_job,SHOT_IDLE,__ATOMIC_RELEASE);
        return;
    }
    z7_shot_words(&z7_shot_current,&a,sizeof a); z7_shot_started=now;
    if (confirmed) {
        z7_shot_current.confirm_ms=0; z7_shot_confirmed=z7_shot_now();
        __atomic_store_n(&z7_shot_job,SHOT_QUEUED,__ATOMIC_RELEASE);
    } else __atomic_store_n(&z7_shot_job,SHOT_WAIT_CONFIRM,__ATOMIC_RELEASE);
}
static void z7_shot_discard(uint32_t result)
{
    uint32_t expected=SHOT_WAIT_CONFIRM;
    if (__atomic_compare_exchange_n(&z7_shot_job,&expected,SHOT_COPYING,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) {
        z7_shot_current.confirm_ms=z7_shot_now()-z7_shot_started;
        z7_shot_push(&z7_shot_current,result);
        __atomic_store_n(&z7_shot_job,SHOT_IDLE,__ATOMIC_RELEASE);
    }
}
/* Nikon's input task, every input event, BEFORE Nikon's GUI consumer and
 * before f10 remaps anything (called from z7_ssn_input). Edges are Nikon's. */
__attribute__((noinline,used)) static void z7_shot_input(void)
{
    if (z7_shot_status==SHOT_ST_OFF || !z7_shot_checked || !z7_shot_file) return;
    ++z7_shot_hook_events;
    uint32_t cur=SHOT_W(SHOT_SW0), pressed=SHOT_W(SHOT_SW0_PRESSED);
    uint32_t fn=(cur&SHOT_FN1)!=0, af=(cur&SHOT_AF_ON)!=0;
    uint32_t fn_down=fn && ((pressed&SHOT_FN1) || !z7_shot_held);
    uint32_t af_down=af && (pressed&SHOT_AF_ON);
    uint32_t now=z7_shot_now();
    if (__atomic_load_n(&z7_shot_job,__ATOMIC_ACQUIRE)==SHOT_WAIT_CONFIRM) {
        if (!fn) z7_shot_discard(SR_RELEASED);
        else if (now-z7_shot_started>SHOT_CONFIRM_MS) z7_shot_discard(SR_TIMEOUT);
        else if (af_down) {
            uint32_t expected=SHOT_WAIT_CONFIRM;
            if (__atomic_compare_exchange_n(&z7_shot_job,&expected,SHOT_COPYING,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) {
                z7_shot_current.confirm_ms=now-z7_shot_started; z7_shot_confirmed=now;
                __atomic_store_n(&z7_shot_job,SHOT_QUEUED,__ATOMIC_RELEASE);
            }
        }
    }
    if (fn_down) z7_shot_trigger(1u,now,af);
    z7_shot_held=fn;
}

/* ---- Popup: a native HUD text object, as battery_percent.c and the focal
 * display (display_focal_policy.h) make theirs (both camera-run kinds), on
 * the GUI paint path. Shooting screen on the rear LCD only. ---- */
enum { SHOT_OBJECT=1197u, SHOT_LABEL=240u };
#define SHOT_POPUP_FIRST (230u | (226u << 16))
#define SHOT_POPUP_LAST (490u | (254u << 16))
static uint32_t z7_shot_popup_object, z7_shot_popup_pool, z7_shot_popup_since, z7_shot_popup_retire;
static uint32_t z7_shot_popup_posted;
static uint32_t z7_shot_hud_ram(uint32_t p, uint32_t n)
{
    return !(p&3u) && p>=0xa1800000u && n<=0x100000u && p<=0xc0000000u-n;
}
static uint32_t z7_shot_hud_pool(void)
{
    if (SHOT_W(0xa18237d0u)!=0xa201e388u) return 0;
    uint32_t p=SHOT_W(0xa201e3acu);
    if (!z7_shot_hud_ram(p,16) || SHOT_H(p)!=1340u || SHOT_H(p+4u)!=1200u || !z7_shot_hud_ram(SHOT_W(p+8u),5360)) return 0;
    return p;
}
static uint32_t z7_shot_popup_painter(uint32_t object, uint32_t next, uint32_t c, uint32_t d);
static uint32_t z7_shot_popup_owned(void)
{
    uint32_t p=z7_shot_hud_pool(), o=z7_shot_popup_object;
    return p && p==z7_shot_popup_pool && z7_shot_hud_ram(o,284) && SHOT_W(SHOT_W(p+8u)+SHOT_OBJECT*4u)==o &&
        SHOT_W(o)==0x7a42u && SHOT_W(o+0x48u)==0xa201e3b4u &&
        SHOT_W(o+0x4cu)==(uint32_t)(uintptr_t)z7_shot_popup_painter;
}
static uint32_t z7_shot_popup_context(void)
{
    uint32_t pages=0;
    if (z7_shot_kind(&pages)!=SHOT_KIND_SHOOT || SHOT_B(0xa18237c6u) || (SHOT_W(SHOT_OUTPUT)&7u)!=1u ||
        !z7_shot_hud_pool()) return 0;
    uint32_t font=SHOT_B(0xa18237e8u+19u*2u);
    return font<=110u && SHOT_B(0xa182158cu+font*16u+1u) && SHOT_B(0xa182158cu+font*16u+1u)<=24u;
}
static uint32_t z7_shot_popup_painter(uint32_t object, uint32_t next, uint32_t c, uint32_t d)
{
    if (!z7_shot_popup_owned() || object!=z7_shot_popup_object) return 0;
    uint32_t shape[24];
    for (uint32_t i=0;i<24u;++i) shape[i]=SHOT_W(object+4u*i);
    shape[1]=shape[3]=6; shape[2]=0;
    shape[4]=SHOT_POPUP_FIRST; shape[5]=SHOT_POPUP_LAST; shape[13]=2; shape[14]=0; shape[17]=1;
    SHOT_F(0x10433913u,uint32_t,uint32_t *,uint32_t,uint32_t,uint32_t)(shape,next,c,d);   /* clear */
    if (z7_shot_popup_retire || !__atomic_load_n(&z7_shot_popup_visible,__ATOMIC_ACQUIRE) || !z7_shot_popup_context()) {
        SHOT_W(object+0x28u)=SHOT_W(object+0x44u)=0; z7_shot_popup_retire=0;
        __atomic_store_n(&z7_shot_popup_visible,0u,__ATOMIC_RELEASE);
        return 1;
    }
    return SHOT_F(0x10384969u,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t)(object,next,c,d);
}
static uint32_t z7_shot_popup_create(uint32_t p)
{
    if (!p || SHOT_W(SHOT_W(p+8u)+SHOT_OBJECT*4u)) return 0;
    uint32_t flags=SHOT_W(0xa181c77cu), free=0;
    if (!z7_shot_hud_ram(flags,4800)) return 0;
    for (uint32_t i=0;i<1200u;++i) if (!SHOT_W(flags+i*4u)) { free=1; break; }
    if (!free) return 0;   /* the native allocator can loop when full */
    uint32_t o=SHOT_F(0x103fcf0fu,uint32_t,uint32_t,uint32_t,uint32_t)(p,0,SHOT_OBJECT);
    if (!z7_shot_hud_ram(o,284)) return 0;
    z7_shot_popup_pool=p; z7_shot_popup_object=o;
    SHOT_W(o)=0x7a42u; SHOT_W(o+4u)=SHOT_W(o+12u)=2; SHOT_W(o+8u)=SHOT_LABEL;
    SHOT_W(o+0x10u)=SHOT_POPUP_FIRST; SHOT_W(o+0x14u)=SHOT_POPUP_LAST;
    SHOT_W(o+0x18u)=SHOT_W(o+0x28u)=0; SHOT_W(o+0x2cu)=1;
    SHOT_W(o+0x34u)=SHOT_W(o+0x3cu)=0x1000u; SHOT_W(o+0x38u)=1;
    SHOT_W(o+0x40u)=0x2edu; SHOT_W(o+0x48u)=0xa201e3b4u;
    SHOT_W(o+0x98u)=SHOT_POPUP_FIRST; SHOT_W(o+0x9cu)=SHOT_POPUP_LAST;
    SHOT_F(0x10384d83u,void,uint32_t)(o);
    SHOT_F(0x10384e03u,uint32_t,uint32_t,uint32_t)(o,1);
    SHOT_W(o+0x4cu)=(uint32_t)(uintptr_t)z7_shot_popup_painter;
    SHOT_F(0x103faebbu,uint32_t,uint32_t,uint32_t)(0xa201e3b4u,o);
    return o;
}
/* GUI paint path (comp_ref.h after-paint chain). */
__attribute__((noinline,used)) static void z7_shot_after_paint(void)
{
    if (z7_shot_status==SHOT_ST_OFF) return;
    uint32_t now=z7_shot_now();
    if (__atomic_load_n(&z7_shot_popup_visible,__ATOMIC_ACQUIRE)) {
        if (now-z7_shot_popup_since>=SHOT_POPUP_MS || !z7_shot_popup_context()) {
            if (z7_shot_popup_owned()) {
                z7_shot_popup_retire=1;
                SHOT_F(0x103fb32fu,uint32_t,uint32_t,uint32_t)(z7_shot_popup_object,0);
                SHOT_W(z7_shot_popup_object+0x44u)=SHOT_W(0xa201e3b4u+0x44u)=1;
            }
            z7_shot_popup_hidden=now|1u;
            __atomic_store_n(&z7_shot_popup_visible,0u,__ATOMIC_RELEASE);
        }
        return;
    }
    uint32_t kind=__atomic_load_n(&z7_shot_popup_request,__ATOMIC_ACQUIRE);
    if (!kind) return;
    if (!z7_shot_popup_posted) z7_shot_popup_posted=now|1u;
    if (!z7_shot_popup_context()) {
        /* Menus, playback and the EVF have no HUD list here: give up after 3 s. */
        if (now-z7_shot_popup_posted>3000u) {
            __atomic_store_n(&z7_shot_popup_request,0u,__ATOMIC_RELEASE); z7_shot_popup_posted=0;
        }
        return;
    }
    __atomic_store_n(&z7_shot_popup_request,0u,__ATOMIC_RELEASE); z7_shot_popup_posted=0;
    uint32_t font=SHOT_B(0xa18237e8u+19u*2u);
    SHOT_F(0x103fbb5du,void,const char *,uint32_t,uint32_t)(kind==1u ? "Screenshot saved" : "Screenshot failed",SHOT_LABEL,font);
    uint32_t o=z7_shot_popup_owned() ? z7_shot_popup_object : z7_shot_popup_create(z7_shot_hud_pool());
    if (!o) return;
    SHOT_F(0x103fb345u,void,uint32_t,uint32_t)(o,SHOT_LABEL);
    z7_shot_popup_retire=0; z7_shot_popup_since=now;
    __atomic_store_n(&z7_shot_popup_visible,1u,__ATOMIC_RELEASE);
    SHOT_F(0x103fb32fu,uint32_t,uint32_t,uint32_t)(o,1);
    SHOT_W(o+0x44u)=SHOT_W(0xa201e3b4u+0x44u)=1;
    ++z7_shot_popup_shown;
}

/* ---- Worker ---- */
#include "screenshot_jpeg.h"
static uint32_t z7_shot_save(void)
{
    if (!z7_shot_free_name()) return SR_NO_NAME;
    z7_shot_current.number=z7_shot_next-1u;
    z7_shot_cache(SHOT_CLEAN,z7_shot_file,z7_shot_file_bytes);
    uint32_t fd=SHOT_F(SHOT_CREATE,uint32_t,const char *,uint32_t)(z7_shot_name,0),actual=0;
    if ((int32_t)fd<0) { z7_shot_current.detail=fd; return SR_IO; }
    uint32_t wr=SHOT_F(SHOT_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_shot_file,z7_shot_file_bytes,&actual);
    uint32_t closed=SHOT_F(SHOT_CLOSE,uint32_t,uint32_t)(fd);
    if (!wr && !closed && actual==z7_shot_file_bytes) {
        z7_shot_current.jpeg=z7_shot_save_jpeg();
        return SR_SAVED; /* BMP success is retained even if JPEG fails. */
    }
    z7_shot_current.detail=wr ? wr : closed ? closed : actual;
    return SR_IO;
}
/* One buffer for the whole power-on, only when armed: the largest layer, or
 * at least the rear screen's. */
static void z7_shot_allocate(void)
{
    static const uint32_t sizes[2]={SHOT_MAX_W*SHOT_MAX_H*4u,720u*480u*4u};
    for (uint32_t i=0;i<2u && !z7_shot_file;++i) {
        void *owner=SHOT_F(SHOT_ALLOC,void *,uint32_t,uint32_t)(sizes[i]+SHOT_LEAD+SHOT_HEADER+63u,0);
        if (!owner) continue;
        z7_shot_file=(uint8_t *)(((uintptr_t)owner+63u)&~(uintptr_t)63u)+SHOT_LEAD;
        z7_shot_capacity=sizes[i]; z7_shot_buffer_bytes=sizes[i];
    }
}
__attribute__((noinline)) static void z7_shot_worker(void)
{
    if (!z7_shot_checked) {
        z7_shot_status=z7_shot_exists("A:\\Z7SHOT.ON") ? SHOT_ST_ARMED : SHOT_ST_OFF;
        if (z7_shot_status) {
            z7_shot_allocate();
            if (!z7_shot_file) z7_shot_status=SHOT_ST_NO_MEMORY;
        }
        __atomic_store_n(&z7_shot_checked,1u,__ATOMIC_RELEASE);
    }
    if (z7_shot_status==SHOT_ST_OFF) return;
    uint32_t now=z7_shot_now();
    uint32_t hooked=__atomic_load_n(&z7_shot_hooked,__ATOMIC_ACQUIRE);
    if (!hooked && z7_shot_file) {
        /* No input hook: version 1's poll of the pair, about once a second. */
        uint32_t both=(SHOT_W(SHOT_SW0)&(SHOT_FN1|SHOT_AF_ON))==(SHOT_FN1|SHOT_AF_ON);
        if (both && !z7_shot_poll_held) z7_shot_trigger(2u,now,1u);
        z7_shot_poll_held=both;
    }
    if (__atomic_load_n(&z7_shot_job,__ATOMIC_ACQUIRE)==SHOT_WAIT_CONFIRM && now-z7_shot_started>SHOT_CONFIRM_MS)
        z7_shot_discard(SR_TIMEOUT);
    uint32_t expected=SHOT_QUEUED;
    if (__atomic_load_n(&z7_shot_job,__ATOMIC_ACQUIRE)==SHOT_QUEUED && SHOT_W(SHOT_FULL_PRESS) &&
        now-z7_shot_confirmed<=SHOT_SAVE_WAIT_MS) expected=0xffffffffu;   /* shutter down: wait */
    if (__atomic_compare_exchange_n(&z7_shot_job,&expected,SHOT_SAVING,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) {
        uint32_t r=SHOT_W(SHOT_FULL_PRESS) ? SR_SAVE_TIMEOUT : z7_shot_save();
        z7_shot_current.save_ms=z7_shot_now()-z7_shot_confirmed;
        z7_shot_status=r==SR_SAVED ? SHOT_ST_SAVED : r==SR_NO_NAME ? SHOT_ST_NO_NAME : r==SR_IO ? SHOT_ST_IO : SHOT_ST_BUSY;
        z7_shot_detail=z7_shot_current.detail;
        if (r==SR_SAVED) { ++z7_shot_count; z7_shot_last_w=z7_shot_file_w; z7_shot_last_h=z7_shot_file_h; }
        z7_shot_push(&z7_shot_current,r);
        __atomic_store_n(&z7_shot_popup_request,r==SR_SAVED ? 1u : 2u,__ATOMIC_RELEASE);
        __atomic_store_n(&z7_shot_job,SHOT_IDLE,__ATOMIC_RELEASE);
    }
    z7_shot_log_flush();
}
#endif
