/* SPDX-License-Identifier: MIT. Independent original-Z7 Custom Setting f8.
 * WonderLantern/wonder-lantern-z7 (MIT), 2f61604: f8 placement and stock badge.
 * Append at the end of group f; RAM metadata/callback copies only. OFF/ON
 * uses Nikon images, no submenu arrow. Labels use nikon_row_style.h.
 */
#include "nikon_row_style.h"
#define ISO_MENU_OBJECT 0xa18367fcu
#define ISO_MENU_INDEX 45u
#define ISO_MENU_SLOT 50u
static uint32_t iso_menu_meta[7], iso_menu_callbacks[10], iso_menu_controls[52][7], iso_menu_maps[52];
static uint32_t iso_menu_events[40][4];
volatile uint32_t z7_iso_menu_status;
static const char iso_menu_label[] = "Auto ISO double-press";
static uint32_t iso_menu_seed(void)
{
    uint32_t record=0xa2019e78u+ISO_MENU_SLOT*12u, buffer=W(record+4);
    if (!ram(buffer & ~3u,56)) return 0;
    uint32_t same=W(record)==sizeof(iso_menu_label)-1u;
    if (same) for (uint32_t i=0;i<sizeof(iso_menu_label);++i)
        if (B(buffer+i)!=(uint8_t)iso_menu_label[i]) { same=0; break; }
    if (!same) nrs_register(iso_menu_label,ISO_MENU_SLOT);
    return 1;
}
static uint32_t iso_menu_child(uint32_t pool,uint32_t row,uint32_t column)
{
    if (!F(0x103fcf3bu,uint32_t,uint32_t,uint32_t,uint32_t)(pool,row,column)) return 0;
    return F(0x103fcf5du,uint32_t,uint32_t,uint32_t,uint32_t)(pool,row,column);
}
static uint32_t iso_menu_widget(uint32_t pool,uint32_t column)
{
    return iso_menu_child(pool,ISO_MENU_INDEX,column);
}
static void iso_menu_image(uint32_t w,uint32_t id)
{
    if (w && ram(w,0x68) && W(w+12)!=2 && W(w+8)!=id)
        F(0x103fb345u,void,uint32_t,uint32_t)(w,id);
}
static uint32_t iso_menu_paint(uint32_t object)
{
    if (object==ISO_MENU_OBJECT) iso_menu_seed();
    uint32_t result=F(0x104ecf15u,uint32_t,uint32_t)(object);
    uint32_t pool=object==ISO_MENU_OBJECT ? W(object+36) : 0;
    if (!pool || !ram(pool,16)) return result;
    uint32_t count=*(volatile uint16_t *)(uintptr_t)pool;
    uint32_t reserved=*(volatile uint16_t *)(uintptr_t)(pool+4), pointers=W(pool+8);
    if (reserved+ISO_MENU_INDEX<count && ram(pointers,count*4u)) {
        uint32_t label=W(pointers+(reserved+ISO_MENU_INDEX)*4u);
        if (label && ram(label,0x68) && W(label+8)==ISO_MENU_SLOT) nrs_style(label,ISO_MENU_SLOT);
    }
    iso_menu_image(iso_menu_widget(pool,0),iso_enabled()?0xd2u:0xd1u);
    uint32_t prefix=iso_menu_widget(pool,3);
    /* Nikon's duplicate-control lookup can leave the real f7 widgets blank
     * after refresh. Reproduce its measured 104EE1AE..104EE24E decision for
     * property 106E: default 1 uses plain f7, otherwise starred f7. */
    uint32_t reverse=F(0x104065a5u,uint32_t,uint32_t)(0x106e);
    uint32_t f7=0;
    if (F(0x103fcf3bu,uint32_t,uint32_t,uint32_t,uint32_t)(pool,44,0)) {
        f7=F(0x103fcf5du,uint32_t,uint32_t,uint32_t,uint32_t)(pool,44,0);
        iso_menu_image(f7,reverse==0?0x2e3u:reverse==1?0x2e2u:0);
    }
    if (F(0x103fcf3bu,uint32_t,uint32_t,uint32_t,uint32_t)(pool,44,3)) {
        f7=F(0x103fcf5du,uint32_t,uint32_t,uint32_t,uint32_t)(pool,44,3);
        iso_menu_image(f7,reverse==1?0x76du:0x7afu);
        if (f7 && ram(f7,0x68)) {
            uint32_t theme=F(0x103fb315u,uint32_t,uint32_t)(W(object+12))?0:1;
            W(f7+0x38)=F(0x104f9531u,uint32_t,uint32_t,uint32_t)(0x22,theme);
        }
    }
    iso_menu_image(prefix,iso_enabled()?0x7b0u:0x76eu);
    if (prefix && ram(prefix,0x68)) {
        uint32_t theme=F(0x103fb315u,uint32_t,uint32_t)(W(object+12))?0:1;
        W(prefix+0x38)=F(0x104f9531u,uint32_t,uint32_t,uint32_t)(0x22,theme);
    }
    return result;
}
static uint32_t iso_menu_enter(uint32_t object)
{
    if (object==ISO_MENU_OBJECT) iso_menu_seed();
    return F(0x104eca65u,uint32_t,uint32_t)(object);
}
static uint32_t iso_menu_toggle(void)
{
    struct z7_display_settings staged=z7_menu_settings;
    staged.flags ^= ISO_SETTING_FLAG;
    persistence_commit(&staged);
    z7_iso_gesture.phase=0;
    uint32_t pool=W(ISO_MENU_OBJECT+36);
    if (W(ISO_MENU_OBJECT+40)==(uint32_t)(uintptr_t)iso_menu_meta && pool && ram(pool,16)) {
        iso_menu_paint(ISO_MENU_OBJECT);
        uint32_t widgets[4]={iso_menu_widget(pool,0),iso_menu_widget(pool,3),
            iso_menu_child(pool,44,0),iso_menu_child(pool,44,3)};
        for (uint32_t i=0;i<4;++i) for(uint32_t w=widgets[i],j=0;j<6 && w && ram(w,0x4c);++j) {
            W(w+0x44)=1;w=W(w+0x48);
        }
        uint32_t count=*(volatile uint16_t *)(uintptr_t)pool;
        uint32_t reserved=*(volatile uint16_t *)(uintptr_t)(pool+4), pointers=W(pool+8);
        if (reserved+ISO_MENU_INDEX<count && ram(pointers,count*4u)) {
            for(uint32_t row=44;row<=ISO_MENU_INDEX;++row) {
                uint32_t w=W(pointers+(reserved+row)*4u);
                for(uint32_t j=0;j<6 && w && ram(w,0x4c);++j) { W(w+0x44)=1;w=W(w+0x48); }
            }
        }
        uint32_t component=W(ISO_MENU_OBJECT+12);
        if (ram(component,256)) F(0x103faec7u,uint32_t,uint32_t,uint32_t)(component,0);
        F(0x103fac5bu,void,uint32_t,uint32_t,uint32_t)(0x103fa771u,3,7);
    }
    return 0;
}
static uint32_t iso_menu_prepare(void)
{
    if (!iso_matches()) return 1;
    const uint32_t *o=(const uint32_t *)(uintptr_t)ISO_MENU_OBJECT;
    if (o[0]!=0x01270002u || o[1]!=0xa1833574u || o[3] || o[9] ||
        o[4]!=0x1066cb0cu || o[10]!=0xa18719e8u) return 2;
    const uint32_t *m=(const uint32_t *)(uintptr_t)o[10];
    if(m[0]!=0x1200u || m[3]!=0x112d6ae8u || m[4]!=0x11307af4u || m[5]!=0x00080033u) return 3;
    if (iso_fnv(m[3],51*28)!=0xca3e4e52u || iso_fnv(m[4],51*4)!=0x3f455097u ||
        iso_fnv(o[4],40)!=0xbdfa5470u || W(0xa2019e78u+ISO_MENU_SLOT*12u)) return 4;
    const uint32_t *c=(const uint32_t *)(uintptr_t)m[3], *maps=(const uint32_t *)(uintptr_t)m[4];
    uint32_t source=maps[29], activations=0, ended=0;
    for(uint32_t i=0;i<40 && !ended;++i) {
        if(!readable(source+i*16u,16)) return 5;
        for(uint32_t j=0;j<4;++j) iso_menu_events[i][j]=W(source+i*16+j*4);
        uint32_t event=iso_menu_events[i][0];
        if(event==0x2f2u) {ended=1;continue;}
        if(event==0x261u) return 6;
        if(event==0x239u || event==0x252u || event==0x25fu) {
            if(iso_menu_events[i][1]!=0x10404f89u || iso_menu_events[i][3]!=0x154u) return 7;
            iso_menu_events[i][1]=(uint32_t)(uintptr_t)iso_menu_toggle;
            iso_menu_events[i][3]=0x3a0u;++activations;
        }
    }
    if(activations!=3 || !ended) return 8;
    for(uint32_t i=0,k=0;i<52;++i) {
        if(i==ISO_MENU_INDEX) continue;
        for(uint32_t j=0;j<7;++j) iso_menu_controls[i][j]=c[k*7+j];
        iso_menu_maps[i]=maps[k++];
    }
    for(uint32_t j=0;j<7;++j) iso_menu_controls[ISO_MENU_INDEX][j]=c[44*7+j];
    uint32_t *row=iso_menu_controls[ISO_MENU_INDEX];
    row[0]=ISO_MENU_SLOT;row[1]=row[2]=0xffff;row[4]=0x1a01;row[5]=0;row[6]=0x1979;
    iso_menu_maps[ISO_MENU_INDEX]=(uint32_t)(uintptr_t)iso_menu_events;
    for(uint32_t i=0;i<7;++i) iso_menu_meta[i]=m[i];
    for(uint32_t i=0;i<10;++i) iso_menu_callbacks[i]=W(o[4]+i*4);
    iso_menu_meta[3]=(uint32_t)(uintptr_t)iso_menu_controls;
    iso_menu_meta[4]=(uint32_t)(uintptr_t)iso_menu_maps;iso_menu_meta[5]=0x00080034;
    iso_menu_callbacks[0]=(uint32_t)(uintptr_t)iso_menu_enter;
    iso_menu_callbacks[4]=(uint32_t)(uintptr_t)iso_menu_paint;
    return 0;
}
static void z7_iso_menu_publish(void)
{
    z7_iso_menu_status=iso_menu_prepare();
    if(z7_iso_menu_status) return;
    W(ISO_MENU_OBJECT+40)=(uint32_t)(uintptr_t)iso_menu_meta;
    __asm__ volatile("dmb sy" ::: "memory");
    W(ISO_MENU_OBJECT+16)=(uint32_t)(uintptr_t)iso_menu_callbacks;
    z7_iso_ready=1;
}
