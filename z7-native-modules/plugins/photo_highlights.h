/* SPDX-License-Identifier: MIT
 * Copyright (c) 2026 JKWTCN
 * Copyright (c) 2026 Nikon Z7 Extensions contributors
 * Port of photo_highlights/{display,settings}.c from z7ii-extensions v0.35.0.
 * Z7 C 3.80 bindings, persistence and transaction integration are independent.
 * Native warning plane, not a CPU image overlay. Rear photo LCD scope.
 */
#ifndef Z7_PHOTO_HIGHLIGHTS_H
#define Z7_PHOTO_HIGHLIGHTS_H
#include <stdint.h>
#define PH_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
volatile uint32_t z7_ph_value = 4u; /* Off, threshold index 1 (248). */
volatile uint32_t z7_ph_saves, z7_ph_errors;
static uint32_t ph_saved=4u, ph_observed=4u, ph_quiet, ph_retry;
static _Alignas(64) uint32_t ph_record[16];
static const char ph_path[]="A:\\Z7ZBR.DAT";
static const char *const ph_levels[]={"255","248","235","224","213","202","191","180"};
static uint32_t ph_valid(uint32_t v) { return v<32u && (v&3u)<3u; }
static uint32_t ph_check(uint32_t v) { return 0x425a375au ^ 0x100u ^ v*0x9e3779b1u; }
static void ph_prepare(void)
{
    uint32_t fd=PH_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(ph_path,0,0),n=0;
    if ((int32_t)fd>=0) {
        PH_F(0x101e9f77u,void,void *,uint32_t)(ph_record,sizeof(ph_record));
        uint32_t r=PH_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,ph_record,sizeof(ph_record),&n);
        PH_F(0x101e9f77u,void,void *,uint32_t)(ph_record,sizeof(ph_record));
        uint32_t c=PH_F(0x1027bfcdu,uint32_t,uint32_t)(fd),v=ph_record[2];
        if (!r && !c && n==16u && ph_record[0]==0x425a375au && ph_record[1]==1u && ph_valid(v) && ph_record[3]==ph_check(v)) z7_ph_value=v;
    }
    ph_saved=ph_observed=z7_ph_value;
}
static void ph_worker(void)
{
    uint32_t v=__atomic_load_n(&z7_ph_value,__ATOMIC_ACQUIRE);
    if (v==ph_saved || !ph_valid(v)) return;
    if (v!=ph_observed) { ph_observed=v;ph_quiet=0;return; }
    if (ph_quiet<2u) { ++ph_quiet;return; }
    if (ph_retry) { --ph_retry;return; }
    ph_record[0]=0x425a375au;ph_record[1]=1;ph_record[2]=v;ph_record[3]=ph_check(v);
    PH_F(0x101e9f39u,void,const void *,uint32_t)(ph_record,sizeof(ph_record));
    uint32_t fd=PH_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(ph_path,0),n=0,r=fd;
    if ((int32_t)fd>=0) {
        r=PH_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,ph_record,16u,&n);
        uint32_t c=PH_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (c || n!=16u)) r=1;
    }
    if (!r) { ph_saved=v;++z7_ph_saves; } else { ++z7_ph_errors;ph_retry=5; }
}
#endif
