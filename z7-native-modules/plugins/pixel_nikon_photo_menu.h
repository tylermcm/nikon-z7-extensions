/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 menu binding.
 * Append to the existing Photo shooting menu; preserve every native row/map.
 * Prepared before publication and rejected if a foreign owner is present.
 */
#define PN_PHOTO_OBJECT (0xa1833548u+0x29u*44u)
static uint32_t z7_pn_photo_meta[7],z7_pn_photo_callbacks[8];
/* Each Photo menu row's event list ends with a row whose event is 0x2F2
 * (row 0's first list: 102 rows, terminator at row 101, ROM 0x113F27A8).
 * Copying only 18 rows without the terminator let Nikon's dispatcher scan
 * past the copy into module data: a padding-only variant jumped to 0x22C
 * (prefetch abort in APPMENU, emulator with the flash model, Dec 1). With
 * Z7_PHOTO_MENU_FULL_EVENTS the whole list, terminator included, is copied. */
#ifdef Z7_PHOTO_MENU_FULL_EVENTS
enum { PN_PHOTO_EVENTS=128u, PN_PHOTO_EVENT_END=0x2f2u };
#else
enum { PN_PHOTO_EVENTS=18u };
#endif
static uint32_t z7_pn_photo_controls[34][7],z7_pn_photo_maps[34],z7_pn_photo_events[PN_PHOTO_EVENTS][4];
static uint32_t z7_pn_photo_origin;
static uint32_t z7_pn_photo_open(void)
{
#ifdef Z7_AF_AREA_ROLES
    z7_afr_release();   /* page zero back from the f2 AF-area sub-page */
#endif
    if (!sm_owned(0xa1833548u)) return 0;
    z7_settings_view=7;z7_pn_photo_origin=1;
    return F(0x10404c43u,uint32_t,uint32_t,uint32_t)(2,0);
}
#ifdef Z7_PHOTO_MENU_LABEL_REBIND
/* Z7_PHOTO_MENU_LABEL_REBIND. Camera (cb8cb929..d7efbd21): the appended row's name was blank. As with
 * Display settings (commit 101e67e), the entry callback alone registers label
 * 47; a cold/recreated row can be built without it. Reseed the shared text
 * before Nikon's paint callback (10494F0C) and rebind the row's name widget
 * once per new widget, repair or re-entry. The row is found the way Nikon's
 * own paint code finds its rows: 10402B96(object, control id) -> entry index;
 * the name widget is pool pointer [reserved + index] (pool layout per
 * 103FCF8C: u16 +0 count, u16 +4 reserved, +8 pointers). Nothing allocated. */
#define PN_PHOTO_CONTROL_ID 0x7c01u
#ifdef Z7_PHOTO_MENU_NATIVE_ROW
/* Z7_PHOTO_MENU_NATIVE_ROW: where Nikon's Z8/Z6III put Pixel shift shooting,
 * right after Focus shift shooting (stock row 31, id 0x1572); Silent
 * photography (0x1566) moves down one row. The name is drawn like Nikon's
 * rows (nikon_row_style.h) and the value shows Nikon's OFF/ON images. */
#include "nikon_row_style.h"
#define PN_PHOTO_FONT NRS_FONT
#else
#define PN_PHOTO_FONT 0u
#endif
static const char z7_pn_photo_text[]="Pixel shift shooting";
static uint32_t z7_pn_photo_widget,z7_pn_photo_dirty;
static void sm_bind_text(uint32_t object,uint32_t label);
static uint32_t z7_pn_photo_seed(void)
{
    uint32_t record=0xa2019e78u+47u*12u,buffer=W(record+4),length=sizeof(z7_pn_photo_text)-1u;
    if (!ram(buffer&~3u,56)) return 0;
    uint32_t same=W(record)==length && W(record+8)==PN_PHOTO_FONT;
    if (same) for (uint32_t j=0;j<=length;++j)
        if (B(buffer+j)!=(uint8_t)z7_pn_photo_text[j]) { same=0;break; }
    if (!same) {
        F(0x103fbb5du,void,const char *,uint32_t,uint32_t)(z7_pn_photo_text,47,PN_PHOTO_FONT);
        z7_pn_photo_dirty=1;
    }
    return 1;
}
static uint32_t z7_pn_photo_decorate(uint32_t object)
{
    uint32_t ready=object==PN_PHOTO_OBJECT && z7_pn_photo_seed();
    uint32_t result=F(0x10494f0du,uint32_t,uint32_t)(object);
    if (!ready) return result;
    uint32_t pool=W(object+36);
    if (!pool || !ram(pool,12)) return result;
    int32_t index=F(0x10402b97u,int32_t,uint32_t,uint32_t)(object,PN_PHOTO_CONTROL_ID);
    uint32_t count=*(volatile uint16_t *)(uintptr_t)pool,reserved=*(volatile uint16_t *)(uintptr_t)(pool+4);
    uint32_t pointers=W(pool+8);
    if (index<0 || !pointers || reserved+(uint32_t)index>=count || !ram(pointers,count*4u)) return result;
    uint32_t row=W(pointers+(reserved+(uint32_t)index)*4u);
    if (!row || !ram(row,0x48) || W(row+8)!=47u) return result;
    if (row!=z7_pn_photo_widget || z7_pn_photo_dirty) {
        sm_bind_text(row,47);z7_pn_photo_widget=row;z7_pn_photo_dirty=0;
    }
#ifdef Z7_PHOTO_MENU_NATIVE_ROW
    nrs_style(row,47);
    /* Value column: Nikon's OFF/ON images (0xD1/0xD2), as Focus shift shooting. */
    if (F(0x103fcf3bu,uint32_t,uint32_t,uint32_t,uint32_t)(pool,(uint32_t)index,0)) {
        uint32_t value=F(0x103fcf5du,uint32_t,uint32_t,uint32_t,uint32_t)(pool,(uint32_t)index,0);
        uint32_t id=__atomic_load_n(&z7_pn_mode,__ATOMIC_ACQUIRE) ? 0xd2u : 0xd1u;
        if (value && ram(value,0x48) && W(value+12)!=2 && W(value+8)!=id) F(0x103fb345u,void,uint32_t,uint32_t)(value,id);
    }
#endif
    return result;
}
#endif
static uint32_t z7_pn_photo_enter(uint32_t object)
{
#ifdef Z7_PHOTO_MENU_LABEL_REBIND
    z7_pn_photo_seed();z7_pn_photo_widget=0;z7_pn_photo_dirty=1;
#else
    F(0x103fbb5du,void,const char *,uint32_t,uint32_t)("Pixel shift shooting",47,0);
#endif
    return F(0x10494eedu,uint32_t,uint32_t)(object);
}
static uint32_t z7_pn_photo_prepare(void)
{
    const uint32_t *o=(const uint32_t *)(uintptr_t)PN_PHOTO_OBJECT;
    if (o[0]!=0x00290002u || o[1]!=0xa1833574u || o[3] || o[9] ||
        o[4]!=0x1066b720u || o[10]!=0xa1875f18u) return 0;
    const uint32_t *m=(const uint32_t *)(uintptr_t)o[10];
    if (m[0]!=0x1003u || m[3]!=0x113ec730u || m[4]!=0x114384c8u || m[5]!=0x00080021u) return 0;
    for (uint32_t i=0;i<7;++i) z7_pn_photo_meta[i]=m[i];
    for (uint32_t i=0;i<8;++i) z7_pn_photo_callbacks[i]=W(o[4]+4*i);
    for (uint32_t i=0;i<33;++i) {
        z7_pn_photo_maps[i]=W(m[4]+4*i);
        for (uint32_t j=0;j<7;++j) z7_pn_photo_controls[i][j]=W(m[3]+(i*7+j)*4);
    }
    uint32_t source=z7_pn_photo_maps[0],activations=0,ended=0;
#ifdef Z7_PHOTO_MENU_FULL_EVENTS
    for (uint32_t i=0;i<PN_PHOTO_EVENTS && !ended;++i) {
        if (!readable(source+i*16u,16u)) return 0;
#else
    if (!readable(source,sizeof(z7_pn_photo_events))) return 0;
    ended=1;
    for (uint32_t i=0;i<18;++i) {
#endif
        for (uint32_t j=0;j<4;++j) z7_pn_photo_events[i][j]=W(source+(i*4+j)*4);
        uint32_t event=z7_pn_photo_events[i][0];
#ifdef Z7_PHOTO_MENU_FULL_EVENTS
        if (event==PN_PHOTO_EVENT_END) { ended=1;continue; }
#endif
        if (event==0x239u || event==0x252u || event==0x25fu) {
            if (z7_pn_photo_events[i][1]!=0x10404f89u || z7_pn_photo_events[i][3]!=0x2au) return 0;
            z7_pn_photo_events[i][1]=(uint32_t)(uintptr_t)z7_pn_photo_open;
            z7_pn_photo_events[i][2]=0;z7_pn_photo_events[i][3]=0x3a0; ++activations;
        }
    }
    if (activations!=3u || !ended) return 0;
    for (uint32_t j=0;j<7;++j) z7_pn_photo_controls[33][j]=z7_pn_photo_controls[0][j];
    z7_pn_photo_controls[33][0]=47;z7_pn_photo_controls[33][1]=0xffff;
    z7_pn_photo_controls[33][2]=0xffff;z7_pn_photo_controls[33][3]=0;
    z7_pn_photo_controls[33][4]=0x1209;z7_pn_photo_controls[33][5]=0;
    z7_pn_photo_controls[33][6]=0x7c01;
    z7_pn_photo_maps[33]=(uint32_t)(uintptr_t)z7_pn_photo_events;
#ifdef Z7_PHOTO_MENU_NATIVE_ROW
    /* Focus shift shooting's flags plus 0x200 (name from slot 47); 0xD1 (OFF)
     * is the value image Nikon draws until the paint hook sets the mode. */
    if (z7_pn_photo_controls[31][6]!=0x1572u || z7_pn_photo_controls[32][6]!=0x1566u ||
        (z7_pn_photo_controls[31][4]&0xfdffu)!=0x1001u) return 0;
    z7_pn_photo_controls[33][4]=z7_pn_photo_controls[31][4]|0x200u;z7_pn_photo_controls[33][5]=0xd1u;
    for (uint32_t j=0;j<7;++j) {
        uint32_t moved=z7_pn_photo_controls[32][j];
        z7_pn_photo_controls[32][j]=z7_pn_photo_controls[33][j];z7_pn_photo_controls[33][j]=moved;
    }
    z7_pn_photo_maps[33]=z7_pn_photo_maps[32];z7_pn_photo_maps[32]=(uint32_t)(uintptr_t)z7_pn_photo_events;
#endif
    z7_pn_photo_meta[3]=(uint32_t)(uintptr_t)z7_pn_photo_controls;
    z7_pn_photo_meta[4]=(uint32_t)(uintptr_t)z7_pn_photo_maps;
    z7_pn_photo_meta[5]=0x00080022u;
    z7_pn_photo_callbacks[0]=(uint32_t)(uintptr_t)z7_pn_photo_enter;
#ifdef Z7_PHOTO_MENU_LABEL_REBIND
    if (z7_pn_photo_callbacks[4]!=0x10494f0du) return 0;  /* paint callback must be Nikon's */
    z7_pn_photo_callbacks[4]=(uint32_t)(uintptr_t)z7_pn_photo_decorate;
#endif
    return 1;
}
#ifdef Z7_STARLIGHT
#include "starlight_menu.h"
#endif
#ifdef Z7_RAW_REC_MENU
#include "raw_movie_menu.h"
#endif
#ifdef Z7_NATIVE_PLACEMENT
#include "setup_sound_menu.h"
#endif
#ifdef Z7_AF_AREA_ROLES
#include "af_area_roles_menu.h"
#endif
static void z7_pn_photo_publish(void)
{
    W(PN_PHOTO_OBJECT+40)=(uint32_t)(uintptr_t)z7_pn_photo_meta;
    __asm__ volatile("dmb sy" ::: "memory");
    W(PN_PHOTO_OBJECT+16)=(uint32_t)(uintptr_t)z7_pn_photo_callbacks;
#ifdef Z7_STARLIGHT
    z7_slv_menu_publish();  /* Custom Setting d9; cannot fail the module */
#endif
#ifdef Z7_RAW_REC_MENU
    z7_rvm_publish();       /* Movie shooting menu row; cannot fail the module */
#endif
#ifdef Z7_NATIVE_PLACEMENT
    z7_ssm_publish();       /* Setup menu Shutter sound row; cannot fail the module */
#endif
#ifdef Z7_AF_AREA_ROLES
    z7_afr_menu_publish();  /* f2 AF-area roles; cannot fail the module */
#endif
}
