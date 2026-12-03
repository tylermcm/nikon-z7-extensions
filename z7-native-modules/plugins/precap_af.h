/* SPDX-License-Identifier: MIT. Experimental original-Z7 C 3.80 relocation.
 * Only module requests enter this copy; Nikon's original entry is untouched.
 * No AF provider state or native capture slots are written by the bypass. */
#include "precap_af_metadata.h"
static _Alignas(64) uint8_t z7_pcp_af_code[2560];
_Static_assert(0x6d0u+8u*(sizeof(z7_pcp_af_calls)/sizeof(z7_pcp_af_calls[0]))<=sizeof(z7_pcp_af_code),"AF veneers fit executable buffer");
static uint32_t z7_pcp_af_prepared,z7_pcp_af_owned;
static uint32_t z7_pcp_af_mask(void)
{
    uint32_t raw=VM_F(0x10061203u,uint32_t,void)();
    struct pcp_gen *g=z7_pcp_cur();g->af_raw=raw;
    if (raw==1u && z7_pcp_af_owned && z7_pcp_state==PCP_RUNNING &&
        z7_pcp_window_index && z7_pcp_slots>=PCP_MIN_SLOTS && z7_pcp_ready() &&
        !(VM_W(PCP_SW0)&0x40000000u)) {
        ++g->af_allowed;return 0;
    }
    return raw;
}
__attribute__((noinline)) static uint32_t z7_pcp_af_prepare(void)
{
    if (z7_pcp_af_prepared) return 0;
    uint32_t hash=2166136261u;
    for (uint32_t i=0;i<PCP_AF_BYTES;++i)
        hash=(hash^*(volatile const uint8_t *)(uintptr_t)(PCP_AF_START+i))*16777619u;
    for (uint32_t i=0;i<sizeof(z7_pcp_af_literals)/sizeof(z7_pcp_af_literals[0]);++i) {
        uint32_t v=VM_W(PCP_AF_START+z7_pcp_af_literals[i][0]);
        if (v!=z7_pcp_af_literals[i][1]) return 1;
        for (uint32_t j=0;j<4u;++j) hash=(hash^((v>>(8u*j))&255u))*16777619u;
    }
    if (hash!=PCP_AF_HASH) return 1;
    for (uint32_t i=0;i<PCP_AF_BYTES;++i)
        z7_pcp_af_code[i]=*(volatile const uint8_t *)(uintptr_t)(PCP_AF_START+i);
    for (uint32_t i=0;i<sizeof(z7_pcp_af_literals)/sizeof(z7_pcp_af_literals[0]);++i)
        *(uint32_t *)(void *)(z7_pcp_af_code+z7_pcp_af_literals[i][0])=z7_pcp_af_literals[i][1];
    for (uint32_t i=0;i<sizeof(z7_pcp_af_calls)/sizeof(z7_pcp_af_calls[0]);++i) {
        uint32_t off=z7_pcp_af_calls[i][0],site=(uint32_t)(uintptr_t)z7_pcp_af_code+off;
        uint32_t stub=(uint32_t)(uintptr_t)z7_pcp_af_code+0x6d0u+8u*i;
        uint32_t target=off==0x64u ? (uint32_t)(uintptr_t)z7_pcp_af_mask : z7_pcp_af_calls[i][1];
        *(uint32_t *)(uintptr_t)stub=0xf000f8dfu;
        *(uint32_t *)(uintptr_t)(stub+4u)=target;
        uint32_t delta=stub-site-4u,s=(delta>>24)&1u;
        uint32_t j1=1u^(((delta>>23)&1u)^s),j2=1u^(((delta>>22)&1u)^s);
        *(uint16_t *)(uintptr_t)site=(uint16_t)(0xf000u|(s<<10)|((delta>>12)&0x3ffu));
        *(uint16_t *)(uintptr_t)(site+2u)=(uint16_t)(0xd000u|(j1<<13)|(j2<<11)|((delta>>1)&0x7ffu));
    }
    /* Same executable-RAM publication sequence as the SD host loader. */
    for (uint32_t p=(uint32_t)(uintptr_t)z7_pcp_af_code;p<(uint32_t)(uintptr_t)z7_pcp_af_code+sizeof(z7_pcp_af_code);p+=32u)
        __asm__ volatile("mcr p15,0,%0,c7,c11,1" :: "r"(p) : "memory");
    uint32_t zero=0;
    __asm__ volatile("dsb sy\n mcr p15,0,%0,c7,c1,0\n dsb sy\n isb sy" :: "r"(zero) : "memory");
    z7_pcp_af_prepared=1;return 0;
}
__attribute__((noinline)) static uint32_t z7_pcp_af_capture(void)
{
    struct pcp_gen *g=z7_pcp_cur();g->prepare=z7_pcp_af_prepare();
    if (g->prepare) return 0x1cu;
    g->checks[0]=VM_F(0x101edef7u,uint32_t,void)();
    g->checks[1]=VM_F(0x10061203u,uint32_t,void)();
    g->checks[2]=VM_F(0x10060e11u,uint32_t,void)();
    g->checks[3]=VM_F(0x10062485u,uint32_t,void)();
    g->checks[4]=VM_F(0x10060357u,uint32_t,void)();
    z7_pcp_af_owned=1;
    uint32_t r=VM_F((uint32_t)(uintptr_t)z7_pcp_af_code|1u,uint32_t,const struct z7_pcp_request *,
        uint32_t (*)(uint32_t,const uint32_t *,uint32_t,uint32_t))(&z7_pcp_request,z7_pcp_callback);
    z7_pcp_af_owned=0;return r;
}
