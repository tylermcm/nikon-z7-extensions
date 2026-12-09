/* SPDX-License-Identifier: MIT.
 * Custom AF-ON function, Custom Setting f9 (original Z7, C 3.80), card module only.
 * Ported from WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604:
 * src/z7_extensions/features/af_on_af_c_z7.py and the f9 parts of
 * docs/SIDELOADING.md. WonderLantern hooks body firmware from its flashed
 * loader (the shooting task's switch report at 0x1012C5AC and the focus-point
 * request filter at 0x101674C8). This port changes no body code; it uses
 * routes the module already owns (notes/AF_ON_FUNCTION.md):
 *
 *  - Nikon's button handler 0x10060A38 stores the AF-ON state in 0xA18B89E8
 *    and posts AF-ON down as input slot 4 (handler 0x100609C7) and AF-ON up as
 *    slot 5 (0x100609B7) on the input task's queue. Our dispatcher
 *    (pixel_nikon_input.h) already owns that queue. It calls z7_afo_down() and
 *    z7_afo_up() just before it forwards those two edges, so a change lands
 *    before Nikon's AF starts or stops, as in WonderLantern's hook.
 *  - OFF: nothing.
 *    AF-S to AF-C: while AF-ON is held, AF-S becomes AF-C (photo 0x567,
 *    movie 0xB29); back to AF-S on release.
 *    Center point (photo): while held, AF-S pinpoint or AF-C single point
 *    and Nikon's own "Select center focus point" command (0x103EAE66). Any
 *    other control that changes while held snaps the point back to the center
 *    (WonderLantern blocks the move inside body code; we cannot). On release
 *    the previous AF-area mode comes back, with its own point.
 *  - Precedence: f9 acts only while the AF-ON button keeps Nikon's AF-ON role
 *    (f2 0x1050 == 8 in photo, g2 0x107D == 8 in movie). AF-area buttons
 *    (af_buttons_lcd.h) act on AF-ON only when f2 is None, so the two never
 *    both act on one press. In photo mode f9 also stands aside while the
 *    AF-ON button has an f2 AF-area role (af_area_roles.h): "AF-area mode +
 *    AF-ON" keeps Nikon's AF-ON role, and the role's own mode wins.
 *
 * Every stock word relied on is checked in z7_afo_publish(); any mismatch,
 * or an unpublished f9 row, keeps f9 off. Saved in A:\Z7AFO.DAT; default OFF.
 */
#ifndef Z7_AF_ON_FUNCTION_H
#define Z7_AF_ON_FUNCTION_H
#include <stdint.h>
#define AFO_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define AFO_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))

enum { AFO_OFF=0u, AFO_AF_C=1u, AFO_CENTER=2u, AFO_CHOICES=3u };
enum {
    AFO_GET=0x104065a5u, AFO_SET=0x104065b1u,   /* Nikon's property get/set (af_area_native.h) */
    AFO_PAGES=0x10406239u,       /* GUI pages over the shooting screen (count at 0xA181F91C) */
    AFO_MODE=0x1015ba57u,        /* (0x138D): 0 photo, 1 movie */
    AFO_CENTER_CMD=0x103eae67u,  /* Nikon's "Select center focus point" command */
    AFO_EVENT_SET=0x1017088du,   /* event-flag set Nikon's slot post 0x1005F83C ends in */
    AFO_CALLBACKS=0xa238c140u, AFO_EVENTS=0xa238c188u, AFO_DRAIN=0x1005f78du,
    AFO_DOWN_NATIVE=0x100609c7u, AFO_UP_NATIVE=0x100609b7u,
    AFO_HELD=0xa18b89e8u,        /* 0x10060A38's AF-ON state word (0xA18B89CC + 0x1C) */
    AFO_SW0=0xa1f90aa4u, AFO_SW1=0xa1f90ab8u, AFO_SW2=0xa1f90accu, AFO_SW0_AF_ON=0x200000u,
};
enum {
    AFO_PROP_FOCUS=0x567u, AFO_PROP_MOVIE_FOCUS=0xb29u, AFO_PROP_AREA=0x568u,
    AFO_PROP_F2=0x1050u, AFO_PROP_G2=0x107du, AFO_ROLE_AF_ON=0x08u, AFO_MOVIE_QUERY=0x138du,
    AFO_AF_S=1u, AFO_AF_C_MODE=2u, AFO_PINPOINT=0u, AFO_SINGLE=1u, AFO_DYNAMIC=2u, AFO_AREA_MAX=6u,
};
/* z7_afo_why: what the last AF-ON press did. 0 applied. */
enum { AFO_WHY_OFF=1u, AFO_WHY_NOT_READY=2u, AFO_WHY_OWED=3u, AFO_WHY_SLOT=4u, AFO_WHY_PAGE=5u,
       AFO_WHY_MODE=6u, AFO_WHY_ROLE=7u, AFO_WHY_FOCUS=8u, AFO_WHY_AREA=9u, AFO_WHY_SET=10u,
       AFO_WHY_MOVIE=11u, AFO_WHY_AF_AREA_ROLE=12u };

volatile uint32_t z7_afo_mode;                  /* f9 value: menu (GUI), file (worker) */
volatile uint32_t z7_afo_ready;                 /* 1 once every binding matched */
volatile uint32_t z7_afo_menu=0xffffffffu;      /* 0 once the f9 row is published */
volatile uint32_t z7_afo_lock, z7_afo_recenter; /* center hold; GUI -> input request */
volatile uint32_t z7_afo_downs, z7_afo_ups, z7_afo_applied, z7_afo_restored, z7_afo_centers,
    z7_afo_recenters, z7_afo_why, z7_afo_wakes, z7_afo_saves, z7_afo_errors, z7_afo_status;
/* Written by the input task only; the GUI poll reads them. */
volatile uint32_t z7_afo_focus_prop;            /* 0x567/0xB29 while we hold AF-C */
volatile uint32_t z7_afo_area_saved, z7_afo_area_applied;   /* applied = area + 1 */

/* {address, word}: stock C 3.80 code and literals f9 calls or relies on. */
static const uint32_t z7_afo_stock[][2] = {
    {0x104065a4u,0xbf03f5ceu}, {0x104065b0u,0xbe1df5cfu},                        /* get, set */
    {0x10406238u,0x68004801u}, {0x1040623cu,0xbe93f6deu}, {0x10406240u,0xa181f91cu}, /* page count */
    {0x1015ba54u,0xa128bbe0u}, {0x1015ba58u,0x32f9f640u}, {0x1015ba5cu,0xba49f014u}, /* photo/movie */
    {0x103eae64u,0xb530bd10u}, {0x103eae68u,0x2150b095u}, {0x103eae6cu,0xf5854668u}, /* center */
    {0x103eae70u,0xf6acfe07u}, {0x103eae74u,0x2800fc93u}, {0x103eae78u,0xf6acd112u},
    {0x103eae7cu,0x2802fdfcu}, {0x103eae80u,0xf7ffd00eu}, {0x103eae84u,0x2800ffceu},
    {0x103eae88u,0x4668d10au}, {0x103eae8cu,0xf98cf04cu}, {0x103eae90u,0x20044c41u},
    {0x103eae94u,0x0038f88du}, {0x103eae98u,0xb1186920u}, {0x103eae9cu,0xfb92f74eu},
    {0x103eaea0u,0xbd30b015u}, {0x103eaf98u,0xa1822f4cu},
    /* 0x10060A38's third switch: state word +0x1C, slot 4 on press, 5 on release */
    {0x10060a94u,0x429068e2u}, {0x10060a98u,0x61e1d1f2u}, {0x10060a9cu,0x498bb111u},
    {0x10060aa0u,0xe0012004u}, {0x10060aa4u,0x2005498au}, {0x10060aa8u,0x4070e8bdu},
    {0x10060aacu,0xbec6f7feu}, {0x10060cb8u,0xa18b89ccu},
    {0x10060cccu,AFO_DOWN_NATIVE}, {0x10060cd0u,AFO_UP_NATIVE},
    /* AF-ON down/up handlers: Nikon's event 0x1E to its subscribers */
    {0x100609b4u,0xb508bf43u}, {0x100609b8u,0x46692000u}, {0x100609bcu,0x201e9000u},
    {0x100609c0u,0xffe8f001u}, {0x100609c4u,0x48bbbd08u}, {0x100609c8u,0x4669b508u},
    {0x100609ccu,0x90006800u}, {0x100609d0u,0xf001201eu}, {0x100609d4u,0xbd08ffdfu},
    /* slot post 0x1005F83C (store handler, set bit) and the event set it ends in */
    {0x1005f83cu,0x460a280eu}, {0x1005f840u,0x4b1bd20bu}, {0x1005f844u,0x330c2101u},
    {0x1005f848u,0x2020f843u}, {0x1005f84cu,0x60114a1au}, {0x1005f850u,0xf1034081u},
    {0x1005f854u,0xf1110048u}, {0x1005f858u,0x4770b819u},
    {0x1017088cu,0xf0003020u}, {0x10170890u,0x3020b9abu},
};
/* RAM .data tables: the AF-ON button (SW0 0x200000) takes its role from f2
 * 0x1050 in photo and g2 0x107D in movie. Same check as WonderLantern's. */
static const uint32_t z7_afo_role_tables[2][4] = {
    {0xa18160fcu, AFO_SW0_AF_ON, 2u, AFO_PROP_F2},
    {0xa1816354u, AFO_SW0_AF_ON, 2u, AFO_PROP_G2},
};

static uint32_t afo_get(uint32_t key) { return AFO_F(AFO_GET,uint32_t,uint32_t)(key); }
static uint32_t afo_set(uint32_t key, uint32_t v) { return AFO_F(AFO_SET,uint32_t,uint32_t,uint32_t)(key,v); }

/* Returns 0 when every stock word matches, else 1 + the first bad entry. */
static uint32_t z7_afo_matches(void)
{
    for (uint32_t i=0;i<sizeof(z7_afo_stock)/sizeof(z7_afo_stock[0]);++i)
        if (AFO_W(z7_afo_stock[i][0])!=z7_afo_stock[i][1]) return 1u+i;
    for (uint32_t t=0;t<2u;++t)
        for (uint32_t j=1;j<4u;++j)
            if (AFO_W(z7_afo_role_tables[t][0]+(j-1u)*4u)!=z7_afo_role_tables[t][j]) return 0x100u+t;
    return 0;
}
/* z7_main, after the input dispatcher and the f9 row are published. */
static void z7_afo_publish(uint32_t input_ready)
{
    uint32_t status=!input_ready ? 0x200u : z7_afo_menu ? 0x300u : z7_afo_matches();
    z7_afo_status=status;
    __atomic_store_n(&z7_afo_ready,status ? 0u : 1u,__ATOMIC_RELEASE);
}

/* Area values the current focus mode allows, as Nikon's AF-area menu does:
 * no pinpoint in AF-C, no dynamic-area in AF-S, no unknown values. */
static uint32_t afo_area_allowed(uint32_t area)
{
    if (area>AFO_AREA_MAX || area==5u) return 0;
    uint32_t focus=afo_get(AFO_PROP_FOCUS);
    return !(area==AFO_PINPOINT && focus==AFO_AF_C_MODE) && !(area==AFO_DYNAMIC && focus==AFO_AF_S);
}
static uint32_t afo_press_af_c(uint32_t prop)
{
    if (afo_get(prop)!=AFO_AF_S) return AFO_WHY_FOCUS;
    if (afo_set(prop,AFO_AF_C_MODE)!=1u) return AFO_WHY_SET;
    z7_afo_focus_prop=prop;++z7_afo_applied;
    return 0;
}
static uint32_t afo_press_center(void)
{
    uint32_t focus=afo_get(AFO_PROP_FOCUS),target;
    if (focus==AFO_AF_S) target=AFO_PINPOINT;
    else if (focus==AFO_AF_C_MODE) target=AFO_SINGLE;
    else return AFO_WHY_FOCUS;
    uint32_t area=afo_get(AFO_PROP_AREA);
    if (area>AFO_AREA_MAX) return AFO_WHY_AREA;
    if (area!=target && afo_set(AFO_PROP_AREA,target)!=1u) return AFO_WHY_SET;
    z7_afo_area_saved=area;z7_afo_area_applied=target+1u;++z7_afo_applied;
    __atomic_store_n(&z7_afo_recenter,0u,__ATOMIC_RELEASE);
    __atomic_store_n(&z7_afo_lock,1u,__ATOMIC_RELEASE);
    AFO_F(AFO_CENTER_CMD,void,void)();++z7_afo_centers;
    return 0;
}

/* Input task: Nikon's AF-ON down edge, just before it is forwarded. */
__attribute__((noinline,used)) static void z7_afo_down(void)
{
    ++z7_afo_downs;
    uint32_t mode=__atomic_load_n(&z7_afo_mode,__ATOMIC_ACQUIRE),why;
    if (!mode || mode>=AFO_CHOICES) why=AFO_WHY_OFF;
    else if (!__atomic_load_n(&z7_afo_ready,__ATOMIC_ACQUIRE) || z7_afo_menu) why=AFO_WHY_NOT_READY;
    else if (z7_afo_focus_prop || z7_afo_area_applied) why=AFO_WHY_OWED;   /* a restore is still owed */
    else if (AFO_W(AFO_CALLBACKS+16u)!=AFO_DOWN_NATIVE) why=AFO_WHY_SLOT;  /* not Nikon's AF-ON edge */
    else if (AFO_F(AFO_PAGES,uint32_t,void)()) why=AFO_WHY_PAGE;           /* a menu or playback page */
    else {
        uint32_t movie=AFO_F(AFO_MODE,uint32_t,uint32_t)(AFO_MOVIE_QUERY);
        if (movie>1u) why=AFO_WHY_MODE;
#ifdef Z7_AF_AREA_ROLES
        else if (!movie && z7_afr_owns_af_on()) why=AFO_WHY_AF_AREA_ROLE;   /* f2 AF-area role (af_area_roles.h) */
#endif
        else if (afo_get(movie ? AFO_PROP_G2 : AFO_PROP_F2)!=AFO_ROLE_AF_ON) why=AFO_WHY_ROLE;
        else if (mode==AFO_AF_C) why=afo_press_af_c(movie ? AFO_PROP_MOVIE_FOCUS : AFO_PROP_FOCUS);
        else if (movie) why=AFO_WHY_MOVIE;
        else why=afo_press_center();
    }
    z7_afo_why=why;
}
/* Input task: give back what the press changed. Only our own change is
 * undone; a refused write stays owed and is retried on later input. */
__attribute__((noinline,used)) static void z7_afo_restore(void)
{
    __atomic_store_n(&z7_afo_lock,0u,__ATOMIC_RELEASE);
    uint32_t prop=z7_afo_focus_prop;
    if (prop && (afo_get(prop)!=AFO_AF_C_MODE || afo_set(prop,AFO_AF_S)==1u)) { z7_afo_focus_prop=0;++z7_afo_restored; }
    uint32_t applied=z7_afo_area_applied;
    if (applied) {
        uint32_t now=afo_get(AFO_PROP_AREA),saved=z7_afo_area_saved;
        if (now!=applied-1u || now==saved || !afo_area_allowed(saved) || afo_set(AFO_PROP_AREA,saved)==1u) {
            z7_afo_area_applied=0;++z7_afo_restored;
        }
    }
}
__attribute__((noinline,used)) static void z7_afo_up(void) { ++z7_afo_ups;z7_afo_restore(); }
static uint32_t z7_afo_owed(void) { return z7_afo_focus_prop || z7_afo_area_applied; }
/* Input task, after every dispatch: a restore still owed with AF-ON up (a
 * missed or refused release), and a center request from the GUI poll. */
__attribute__((noinline,used)) static void z7_afo_service(void)
{
    if (z7_afo_owed() && !AFO_W(AFO_HELD)) z7_afo_restore();
    uint32_t applied=z7_afo_area_applied;
    if (__atomic_exchange_n(&z7_afo_recenter,0u,__ATOMIC_ACQ_REL) && __atomic_load_n(&z7_afo_lock,__ATOMIC_ACQUIRE) &&
        applied && AFO_W(AFO_HELD) && !AFO_F(AFO_PAGES,uint32_t,void)() && afo_get(AFO_PROP_AREA)==applied-1u) {
        AFO_F(AFO_CENTER_CMD,void,void)();++z7_afo_recenters;
    }
}
/* Runs the input task's dispatcher once, through the queue-drain bit 14 that
 * Nikon's own slot 14 serves (the same wake trap_fire.h uses). */
static void z7_afo_wake(void)
{
    if (AFO_W(AFO_CALLBACKS+56u)!=AFO_DRAIN) return;
    AFO_F(AFO_EVENT_SET,void,uint32_t,uint32_t)(AFO_EVENTS,0x4000u);++z7_afo_wakes;
}
/* GUI task, once per shooting-display update. While the center is held,
 * any change of a switch word other than AF-ON (multi-selector, sub-selector,
 * buttons) asks the input task to center the point again. A restore still
 * owed three updates after AF-ON came up wakes the input task to retry. */
static uint32_t z7_afo_seen[3], z7_afo_quiet;
static void z7_afo_gui(void)
{
    if (!__atomic_load_n(&z7_afo_ready,__ATOMIC_ACQUIRE)) return;
    uint32_t now[3]={AFO_W(AFO_SW0)&~AFO_SW0_AF_ON,AFO_W(AFO_SW1),AFO_W(AFO_SW2)},changed=0,wake=0;
    for (uint32_t i=0;i<3u;++i) { changed|=now[i]^z7_afo_seen[i];z7_afo_seen[i]=now[i]; }
    if (changed && __atomic_load_n(&z7_afo_lock,__ATOMIC_ACQUIRE)) {
        __atomic_store_n(&z7_afo_recenter,1u,__ATOMIC_RELEASE);wake=1;
    }
    if (z7_afo_owed() && !AFO_W(AFO_HELD)) { if (++z7_afo_quiet>=3u) { z7_afo_quiet=0;wake=1; } }
    else z7_afo_quiet=0;
    if (wake) z7_afo_wake();
}

/* Saved as A:\Z7AFO.DAT (16 bytes: magic, version, value, check), the
 * Starlight file pattern (lv_boost.h). No file or a bad one: OFF. */
static const char z7_afo_path[]="A:\\Z7AFO.DAT";
static _Alignas(64) uint32_t z7_afo_record[16];
static uint32_t z7_afo_loaded, z7_afo_saved, z7_afo_observed, z7_afo_settle, z7_afo_retry;
static uint32_t z7_afo_check(uint32_t s) { return 0x4f41375au^(1u<<8)^s*0x9e3779b1u; }
static void z7_afo_load(void)
{
    z7_afo_loaded=2;
    uint32_t fd=AFO_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_afo_path,0,0),actual=0;
    if ((int32_t)fd>=0) {
        AFO_F(0x101e9f77u,void,void *,uint32_t)(z7_afo_record,sizeof(z7_afo_record));
        uint32_t r=AFO_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_afo_record,sizeof(z7_afo_record),&actual);
        AFO_F(0x101e9f77u,void,void *,uint32_t)(z7_afo_record,sizeof(z7_afo_record));
        uint32_t closed=AFO_F(0x1027bfcdu,uint32_t,uint32_t)(fd),s=z7_afo_record[2];
        if (!r && !closed && actual==16u && z7_afo_record[0]==0x4f41375au && z7_afo_record[1]==1u &&
            s<AFO_CHOICES && z7_afo_record[3]==z7_afo_check(s)) { z7_afo_mode=s;z7_afo_loaded=1; }
    }
    z7_afo_saved=z7_afo_observed=z7_afo_mode;
}
/* Module worker: load once, then save a value stable for two ticks. */
static void z7_afo_worker(void)
{
    if (!z7_afo_loaded) { z7_afo_load();return; }
    uint32_t s=z7_afo_mode;
    if (s>=AFO_CHOICES || s==z7_afo_saved) return;
    if (s!=z7_afo_observed) { z7_afo_observed=s;z7_afo_settle=0;return; }
    if (z7_afo_settle<2u) { ++z7_afo_settle;return; }
    if (z7_afo_retry) { --z7_afo_retry;return; }
    z7_afo_record[0]=0x4f41375au;z7_afo_record[1]=1u;z7_afo_record[2]=s;z7_afo_record[3]=z7_afo_check(s);
    AFO_F(0x101e9f39u,void,const void *,uint32_t)(z7_afo_record,sizeof(z7_afo_record));
    uint32_t fd=AFO_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_afo_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=AFO_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_afo_record,16u,&actual);
        uint32_t closed=AFO_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=16u)) r=1;
    }
    if (!r) { z7_afo_saved=s;++z7_afo_saves; } else { ++z7_afo_errors;z7_afo_retry=5; }
}
#endif
