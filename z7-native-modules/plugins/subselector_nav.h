/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80: sub-selector navigation,
 * Custom Setting f10 (notes/SUBSELECTOR_NAVIGATION.md).
 *
 * Port of WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604,
 * src/z7_extensions/features/menu_joystick_z7.py: while f10 is ON, in MENU and
 * in photo playback the sub-selector's four directions act as the
 * multi-selector's and its center press acts as OK, so in playback the center
 * follows Nikon's f3 OK button > Playback mode. Their rule is kept: MENU when
 * the GUI page list's first page is 0x00010002, playback only when that page's
 * type is 3 and the playback task's phase byte is 1. Shooting is never touched.
 *
 * WonderLantern patches the input service's report copy (0x101B493E) in body
 * ROM. This card module changes no firmware; it uses a RAM word instead.
 * Nikon's input task handles every input event in 0x101B483E: it turns the
 * report into one 0x14-byte group per switch word in the switch object
 * 0xA1F90AA0 (+0 current, +4 previous, +8 changed, +0xC pressed,
 * +0x10 released; edge routine 0x101AE622), then tail-calls the input
 * service's only callback, the RAM word 0xA1815A74 (+4 holds its argument,
 * copied to switch +0), with r0 = the switch object. The stock callback
 * 0x10058AF9 hands it to the GUI (0x1005D30E). The module puts its own
 * function in that word and calls Nikon's from it, so it sees the groups after
 * Nikon's edges and before Nikon's consumer, the same point in the data flow
 * as WonderLantern's report edit.
 *
 * Bits (Nikon's AutoOperation table 0x10634144): multi-selector SW0 right 0x80,
 * left 0x40, up 0x20, down 0x10 (entries 34..37); sub-selector SW2 the same
 * four (43..46) plus diagonals 0x0F, center SW2 0x8000 (51); OK SW1 0x1 (74).
 * Mapped as WonderLantern does: cardinals onto SW0, center onto SW1 0x1, and
 * all sub-selector direction and center bits cleared. The module then writes
 * the three groups' fields itself with Nikon's edge rule, using what it
 * delivered last time as "previous", so the consumer sees clean press and
 * release edges, also across a MENU or playback change while the sub-selector
 * is held (as WonderLantern's remapped report copy gives). With no mapping now
 * and none last time, Nikon's groups are left exactly as they are.
 *
 * Install: once, over the stock callback and argument only, when every binding
 * below matches; otherwise the word is never written and f10 does nothing.
 */
#ifndef Z7_SUBSELECTOR_NAV_H
#define Z7_SUBSELECTOR_NAV_H
#include <stdint.h>

enum {
    SSN_SERVICE=0xa1815a74u,       /* +0 callback, +4 argument */
    SSN_NATIVE=0x10058af9u,        /* stock callback (Thumb) */
    SSN_APP=0xa1819748u,           /* stock argument */
    SSN_SWITCH=0xa1f90aa0u,        /* switch object; groups at +4, 0x14 bytes each */
    SSN_PAGES=0xa181f91cu,         /* GUI page list: {stride 4, capacity 40, count, data} */
    SSN_MENU_ROOT=0x00010002u,     /* page 1, type 2: MENU */
    SSN_PLAYBACK_TYPE=3u,
    SSN_PLAYBACK_TASK=0xa183dd90u, /* GuiPlEv1 task: +0x74 phase, +0x78 0x105017C9 */
    SSN_PLAYBACK_PHASE=SSN_PLAYBACK_TASK+0x74u,
    SSN_CARDINAL=0xf0u, SSN_DIRECTIONS=0xffu, SSN_CENTER=0x8000u, SSN_OK=1u,
    SSN_MODE_MENU=1u, SSN_MODE_PLAYBACK=2u,
};
/* Nikon's .data image in ROM: the initial value of RAM word `a`. */
#define SSN_ROM_DATA(a) (0x11e9c214u+((a)-0xa1800000u))
#define SSN_G(i,f) (*(volatile uint32_t *)(uintptr_t)(SSN_SWITCH+4u+(i)*0x14u+(f)*4u))

volatile uint32_t z7_ssn_on;                   /* f10: 0 OFF (default), 1 ON */
volatile uint32_t z7_ssn_menu=0xffffffffu;     /* 0 once the f10 row is published */
volatile uint32_t z7_ssn_installed;            /* 0 not yet, 1 hooked, 2 refused */
volatile uint32_t z7_ssn_refused;              /* first mismatching fingerprint + 1 */
volatile uint32_t z7_ssn_events, z7_ssn_menu_maps, z7_ssn_playback_maps, z7_ssn_last;
volatile uint32_t z7_ssn_native;               /* Nikon's callback, once hooked */
static uint32_t z7_ssn_sent[3], z7_ssn_sent_valid, z7_ssn_sent_mapped;

/* Every binding this relies on, as stock C 3.80 has it. */
static const uint32_t z7_ssn_bindings[][2]={
    /* 0x101B48D8: r1 = [service]; if r1: switch+0 = [service+4]; bx r1 (r0 = switch). */
    {0x101b48d8u,0x29006821u},{0x101b48dcu,0x4a43d007u},{0x101b48e0u,0x3a8c6860u},
    {0x101b48e4u,0x46106010u},{0x101b48e8u,0x4070e8bdu},{0x101b48ecu,0xbd704708u},
    {0x101b49e8u,SSN_SERVICE},{0x101b49ecu,SSN_SWITCH+0x8cu},
    /* Event handler 0x101B483E: steady groups (0x101B4732), then edges on a report (0x101B4670). */
    {0x101b483cu,0xb570bf02u},{0x101b4840u,0xf7ff4605u},{0x101b4844u,0x07e8ff76u},{0x101b4848u,0xf7ffd001u},
    /* Edge routine 0x101AE622: {cur, prev, cur^prev, cur&changed, prev&changed}. */
    {0x101ae620u,0xe9c04770u},{0x101ae624u,0x460b1200u},{0x101ae628u,0x400b4051u},
    {0x101ae62cu,0x6102400au},{0x101ae630u,0x1302e9c0u},
    /* Report words 0..3 to groups SW0..SW3. */
    {0x101b4670u,0x4edcb570u},{0x101b4674u,0xf1a63e68u},{0x101b4678u,0xf5a40430u},{0x101b467cu,0x683275a8u},
    {0x101b4680u,0x68211d28u},{0x101b4684u,0xffcdf7f9u},{0x101b4688u,0xf5a46872u},{0x101b468cu,0x6861709cu},
    {0x101b4690u,0xffc7f7f9u},{0x101b4694u,0xf5a468b2u},{0x101b4698u,0x68a17092u},{0x101b469cu,0xffc1f7f9u},
    /* Steady groups (no edges) from the previous report copy. */
    {0x101b4730u,0xb570b973u},{0x101b4734u,0x3d684dabu},{0x101b4738u,0x74c0f5a5u},{0x101b473cu,0x68291d20u},
    {0x101b4740u,0xf7f9460au},{0x101b4744u,0x6869ff6eu},{0x101b4748u,0x0018f104u},
    /* Registration 0x101B490E: service+0, +4 = r0, r1. Stock callback head. */
    {0x101b490cu,0x4a36bfbcu},{0x101b4910u,0x0100e9c2u},
    {0x10058af8u,0x4601b510u},{0x10058afcu,0x46046800u},{0x10058b00u,0xfc05f004u},
    /* AutoOperation rows (0x10634144 + 16 * n: +8 switch word, +0xC mask):
     * multi-selector 34..37, sub-selector 43..46, its center 51, OK 74. */
    {0x1063436cu,0},{0x10634370u,0x80u},{0x1063437cu,0},{0x10634380u,0x40u},
    {0x1063438cu,0},{0x10634390u,0x20u},{0x1063439cu,0},{0x106343a0u,0x10u},
    {0x106343fcu,2},{0x10634400u,0x80u},{0x1063440cu,2},{0x10634410u,0x40u},
    {0x1063441cu,2},{0x10634420u,0x20u},{0x1063442cu,2},{0x10634430u,0x10u},
    {0x1063447cu,2},{0x10634480u,SSN_CENTER},{0x106345ecu,1},{0x106345f0u,SSN_OK},
    /* Sub-selector center row {mask 0x8000, 1, f2 property 0x1054}, as WonderLantern checks. */
    {SSN_ROM_DATA(0xa1816264u),SSN_CENTER},{SSN_ROM_DATA(0xa1816268u),1},{SSN_ROM_DATA(0xa181626cu),0x1054u},
    /* Page list: created with stride 4 and capacity 40 (0x104060F2), pointer word SSN_PAGES. */
    {0x104060f4u,0x68204c52u},{0x104060f8u,0xd1042800u},{0x104060fcu,0x20042128u},{0x10406240u,SSN_PAGES},
    /* Playback task: its code loads SSN_PLAYBACK_TASK; phase starts at 4 beside its entry. */
    {0x10500778u,0x210048d9u},{0x1050077cu,0xfc53f764u},{0x10500ae0u,SSN_PLAYBACK_TASK},
    {SSN_ROM_DATA(SSN_PLAYBACK_PHASE),4},{SSN_ROM_DATA(SSN_PLAYBACK_PHASE+4u),0x105017c9u},
    /* WonderLantern's page dispatcher check. */
    {0x10404c40u,0xb510e406u},{0x10404c44u,0xfe17f7ffu},
};
#define SSN_BINDINGS (sizeof z7_ssn_bindings/sizeof z7_ssn_bindings[0])

static uint32_t z7_ssn_ram(uint32_t p, uint32_t n)
{
    return !(p&3u) && p>=0xa0000000u && p<0xb0000000u && n<=0xb0000000u-p;
}
/* Returns 0 when every binding matches, else the first failing index + 1. */
static uint32_t z7_ssn_mismatch(void)
{
    for (uint32_t i=0;i<SSN_BINDINGS;++i)
        if (*(const volatile uint32_t *)(uintptr_t)z7_ssn_bindings[i][0]!=z7_ssn_bindings[i][1]) return i+1u;
    if (*(const volatile uint32_t *)(uintptr_t)(SSN_PLAYBACK_PHASE+4u)!=0x105017c9u) return SSN_BINDINGS+1u;
    return 0;
}

/* Input task. MENU, playback or neither (WonderLantern's rule), reading only
 * RAM that passes the page list's own shape. */
static uint32_t z7_ssn_mode(void)
{
    uint32_t list=*(const volatile uint32_t *)(uintptr_t)SSN_PAGES;
    if (!z7_ssn_ram(list,16)) return 0;
    const volatile uint32_t *l=(const volatile uint32_t *)(uintptr_t)list;
    uint32_t count=l[2], data=l[3];
    if (l[0]!=4u || l[1]!=40u || !count || count>40u || !z7_ssn_ram(data,4)) return 0;
    uint32_t page=*(const volatile uint32_t *)(uintptr_t)data;
    if (!z7_ssn_ram(page,4)) return 0;
    uint32_t id=*(const volatile uint32_t *)(uintptr_t)page;
    if (id==SSN_MENU_ROOT) return SSN_MODE_MENU;
    if ((id&0xffffu)==SSN_PLAYBACK_TYPE && *(const volatile uint8_t *)(uintptr_t)SSN_PLAYBACK_PHASE==1u) return SSN_MODE_PLAYBACK;
    return 0;
}

/* Input task: map the current switch state for `mode` and rewrite SW0..SW2. */
static void z7_ssn_remap(uint32_t mode)
{
    uint32_t cur[3], i;
    for (i=0;i<3u;++i) cur[i]=SSN_G(i,0);
    if (!z7_ssn_sent_valid) {
        /* First event after install: what Nikon's consumer saw last. */
        for (i=0;i<3u;++i) z7_ssn_sent[i]=SSN_G(i,1);
        z7_ssn_sent_valid=1;
    }
    if (mode) {
        uint32_t sub=cur[2];
        cur[0]|=sub&SSN_CARDINAL;
        if (sub&SSN_CENTER) cur[1]|=SSN_OK;
        cur[2]&=~(SSN_DIRECTIONS|SSN_CENTER);
        if (sub&(SSN_DIRECTIONS|SSN_CENTER)) {
            z7_ssn_last=sub|mode<<24;
            if (mode==SSN_MODE_MENU) ++z7_ssn_menu_maps; else ++z7_ssn_playback_maps;
        }
    }
    if (mode || z7_ssn_sent_mapped)
        for (i=0;i<3u;++i) {
            uint32_t prev=z7_ssn_sent[i], changed=cur[i]^prev;
            SSN_G(i,0)=cur[i]; SSN_G(i,1)=prev; SSN_G(i,2)=changed;
            SSN_G(i,3)=cur[i]&changed; SSN_G(i,4)=prev&changed;
        }
    for (i=0;i<3u;++i) z7_ssn_sent[i]=cur[i];
    z7_ssn_sent_mapped=mode!=0;
}

typedef uint32_t (*z7_ssn_fn)(uint32_t, uint32_t, uint32_t, uint32_t);
/* Nikon's input task, every input event: r0 = the switch object. All four
 * argument registers and the result pass through to Nikon's callback. */
__attribute__((noinline,used)) uint32_t z7_ssn_input(uint32_t object, uint32_t b, uint32_t c, uint32_t d)
{
    ++z7_ssn_events;
    if (object==SSN_SWITCH) {
#ifdef Z7_SCREENSHOT
        z7_shot_input();   /* screenshot.h: Fn1 freezes the screen before Nikon's GUI sees it */
#endif
        uint32_t mode=0;
        if (__atomic_load_n(&z7_ssn_on,__ATOMIC_ACQUIRE)==1u && !__atomic_load_n(&z7_ssn_menu,__ATOMIC_ACQUIRE))
            mode=z7_ssn_mode();
        z7_ssn_remap(mode);
    }
    return ((z7_ssn_fn)(uintptr_t)z7_ssn_native)(object,b,c,d);
}

/* Loader, then worker until decided: hook once over the stock callback.
 * Never fails the module. */
static void z7_ssn_install(void)
{
    if (z7_ssn_installed) return;
    volatile uint32_t *service=(volatile uint32_t *)(uintptr_t)SSN_SERVICE;
    uint32_t now=service[0];
    if (!now) return;                          /* not registered yet: retry */
    uint32_t bad=z7_ssn_mismatch();
    if (!bad && (now!=SSN_NATIVE || service[1]!=SSN_APP)) bad=SSN_BINDINGS+2u;
    if (bad) { z7_ssn_refused=bad; z7_ssn_installed=2u; return; }
    z7_ssn_native=now; z7_ssn_sent_valid=0; z7_ssn_sent_mapped=0;
    __asm__ volatile("dmb sy" ::: "memory");
    service[0]=(uint32_t)(uintptr_t)z7_ssn_input;
    z7_ssn_installed=1u;
#ifdef Z7_SCREENSHOT
    __atomic_store_n(&z7_shot_hooked,1u,__ATOMIC_RELEASE);
#endif
}

/* f10 is saved in its own 16-byte file, A:\Z7SSN.DAT, by the module worker
 * after the value has been stable for two worker ticks. No file or a damaged
 * one: OFF. */
enum { SSN_MAGIC=0x4e53375au /* "Z7SN" */, SSN_VERSION=1u };
volatile uint32_t z7_ssn_loaded, z7_ssn_saves, z7_ssn_errors;
static uint32_t z7_ssn_saved, z7_ssn_observed, z7_ssn_quiet, z7_ssn_retry;
static _Alignas(64) uint32_t z7_ssn_record[16];
static const char z7_ssn_path[]="A:\\Z7SSN.DAT";
static uint32_t z7_ssn_check(uint32_t s) { return SSN_MAGIC^(SSN_VERSION<<8)^s*0x9e3779b1u; }
static void z7_ssn_load(void)
{
    z7_ssn_loaded=2u;
    uint32_t fd=F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_ssn_path,0,0),actual=0;
    if ((int32_t)fd>=0) {
        F(0x101e9f77u,void,void *,uint32_t)(z7_ssn_record,sizeof(z7_ssn_record));
        uint32_t r=F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_ssn_record,sizeof(z7_ssn_record),&actual);
        F(0x101e9f77u,void,void *,uint32_t)(z7_ssn_record,sizeof(z7_ssn_record));
        uint32_t closed=F(0x1027bfcdu,uint32_t,uint32_t)(fd),s=z7_ssn_record[2];
        if (!r && !closed && actual==16u && z7_ssn_record[0]==SSN_MAGIC && z7_ssn_record[1]==SSN_VERSION &&
            s<=1u && z7_ssn_record[3]==z7_ssn_check(s)) { z7_ssn_on=s; z7_ssn_loaded=1u; }
    }
    z7_ssn_saved=z7_ssn_observed=z7_ssn_on;
}
static void z7_ssn_save(void)
{
    uint32_t s=z7_ssn_on;
    if (s==z7_ssn_saved) return;
    if (s!=z7_ssn_observed) { z7_ssn_observed=s; z7_ssn_quiet=0; return; }
    if (z7_ssn_quiet<2u) { ++z7_ssn_quiet; return; }
    if (z7_ssn_retry) { --z7_ssn_retry; return; }
    z7_ssn_record[0]=SSN_MAGIC; z7_ssn_record[1]=SSN_VERSION; z7_ssn_record[2]=s; z7_ssn_record[3]=z7_ssn_check(s);
    F(0x101e9f39u,void,const void *,uint32_t)(z7_ssn_record,sizeof(z7_ssn_record));
    uint32_t fd=F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_ssn_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_ssn_record,16u,&actual);
        uint32_t closed=F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=16u)) r=1u;
    }
    if (!r) { z7_ssn_saved=s; ++z7_ssn_saves; } else { ++z7_ssn_errors; z7_ssn_retry=5u; }
}
/* Module worker: load once, hook if the loader could not yet, save changes. */
static void z7_ssn_worker(void)
{
    if (!z7_ssn_loaded) z7_ssn_load();
    z7_ssn_install();
    z7_ssn_save();
}
#endif
