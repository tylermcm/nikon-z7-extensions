/* SPDX-License-Identifier: MIT. Photo colour-table tint test, original Z7 C 3.80.
 * Technique (relocated upload worker, copied ISP root with redirected RGB
 * tables) follows JKWTCN's MIT z7ii-extensions; every Z7 address and
 * fingerprint here was derived from the Z7 firmware and camera logs:
 *   - worker B 0x100D6024 (186 bytes) and its literal pool up to 0x100D6334
 *     are copied as one span (FNV-1a 0xD20BE832), so pc-relative loads stay
 *     valid; its nine calls are re-pointed through absolute stubs;
 *   - its two calls to the uploader 0x100D59C6 go to z7_tint_upload instead;
 *   - camera run 2: photo uploads use matrix selector 0 with all six RGB
 *     pointers (channel c = table 2c, 66 nodes, + table 2c+1, 63 nodes).
 * Nikon's root and tables are never written. When the tint applies, the
 * uploader gets a module copy of the root whose RGB pointer array points at
 * tinted copies; otherwise it gets Nikon's root unchanged. Test window: photo
 * uploads during the first 90 seconds after power-on are tinted warm.
 * With Z7_COLOR_STYLE the warm scale is replaced by a Flexible Color style
 * (color_style_preset.h): Nikon's curve output goes through the style curve
 * and the paired CPXS delta is added to Nikon's colour tables, as
 * z72_style_prepare does on the Z7II.
 */
#ifndef Z7_COLOR_TINT_H
#define Z7_COLOR_TINT_H
#define TINT_SPAN_START 0x100d6024u
#define TINT_SPAN_BYTES 0x310u
#define TINT_SPAN_HASH 0xd20be832u
#define TINT_UPLOADER 0x100d59c7u
#ifndef TINT_WINDOW_MS
#define TINT_WINDOW_MS 90000u
#endif
static const uint32_t tint_calls[][2]={
    {0x2cu,0x100d56edu},{0x34u,0x100d685fu},{0x40u,0u},{0x54u,0x100d5f23u},{0x5au,0x100d685fu},
    {0x62u,0x100d685fu},{0x72u,0x10104d8du},{0x7cu,0x10104d95u},{0x94u,0u}};   /* 0 = uploader -> tint */
enum { TINT_CALLS=sizeof(tint_calls)/sizeof(tint_calls[0]) };
static _Alignas(64) uint8_t tint_code[TINT_SPAN_BYTES+TINT_CALLS*8u];
static _Alignas(64) uint32_t tint_root[2][CLR_ROOT+3u];
static _Alignas(64) uint32_t tint_ptrs[2][8];
static _Alignas(64) uint16_t tint_rgb[2][CLR_RGB][CLR_RGB_BYTES/2u];
#ifdef Z7_COLOR_STYLE
#ifdef Z7_COLOR_PROBE
#include "color_probe_preset.h"
#else
#include "color_style_preset.h"
#endif
#ifndef Z7_STYLE_DELTA
#define Z7_STYLE_DELTA(n,row,node) z7_style_cpxs_delta[row][node]
#endif
/* Style build: also the colour (CPXS) tables. root[26] points at 22
 * pointers; the first 12 are 32 s16 coefficients (6 rows x 2 banks). */
static _Alignas(64) uint32_t tint_cpxs_ptrs[2][22];
static _Alignas(64) int16_t tint_cpxs[2][CLR_CPXS][32];
/* z72_style_div31 / z72_style_rgb from z7ii-extensions (JKWTCN, MIT),
 * unchanged: the style curve is a transfer on Nikon's own curve output. */
static int32_t style_div31(int32_t value)
{
    uint32_t n=value<0 ? (uint32_t)-value : (uint32_t)value;
    n+=15u;
    uint32_t quotient=0;
    for (unsigned bit=17;bit-->0;)
        if ((31u<<bit)<=n) { n-=31u<<bit;quotient|=1u<<bit; }
    return value<0 ? -(int32_t)quotient : (int32_t)quotient;
}
static uint16_t style_rgb(const uint16_t curve[129],uint16_t value)
{
    unsigned index=value>>5,fraction=value&31u;
    if (value>=4095u) return curve[128];
    int32_t difference=(int32_t)curve[index+1u]-curve[index];
    int32_t product=difference*(int32_t)fraction;
    int32_t offset;
    if (index==127u) offset=style_div31(product);
    else offset=product<0 ? -(int32_t)(((uint32_t)-product+16u)>>5) : (int32_t)(((uint32_t)product+16u)>>5);
    return (uint16_t)((int32_t)curve[index]+offset);
}
static int32_t style_cpxs(uint32_t table,uint32_t node)
{
    uint32_t w=CLR_W(table+4u*(node>>1));
    return (int16_t)(node&1u ? w>>16 : w&0xffffu);
}
#endif
volatile uint32_t z7_tint_prepared,z7_tint_applied,z7_tint_passed,z7_tint_ms[8];

__attribute__((unused)) static uint32_t tint_scale(uint32_t v,uint32_t channel)
{
    /* Warm: red x1.10, green unchanged, blue x0.88; still monotone, 0 stays 0. */
    uint32_t q=channel==0u ? (v*1126u)>>10 : channel==2u ? (v*901u)>>10 : v;
    return q>4095u ? 4095u : q;
}
/* Returns the root the uploader should receive. Runs on the upload task. */
__attribute__((used,noinline)) uint32_t z7_tint_root(uint32_t root)
{
    if (z7_pn_now()>=TINT_WINDOW_MS || !clr_ram(root,4u*CLR_ROOT)) { ++z7_tint_passed;return root; }
    uint32_t m=CLR_W(root+4u*21u),r=CLR_W(root+4u*25u);
    if (!clr_ram(m,CLR_MATRIX) || (CLR_W(m+0x38u)>>16&0xffu) || !clr_ram(r,4u*CLR_RGB)) { ++z7_tint_passed;return root; }
    for (uint32_t i=0;i<CLR_RGB;++i) if (!clr_ram(CLR_W(r+4u*i),CLR_RGB_BYTES)) { ++z7_tint_passed;return root; }
    uint32_t n=z7_tint_applied,b=n&1u;
#ifdef Z7_PROBE_SHOTS
    if (n>=Z7_PROBE_SHOTS) { ++z7_tint_passed;return root; }
#endif
#ifdef Z7_COLOR_STYLE
    /* All twelve colour tables must be present and inside Nikon's range,
     * as z72_style_prepare requires; otherwise Nikon's root goes through. */
    uint32_t c=CLR_W(root+4u*26u);
    if (!clr_ram(c,22u*4u)) { ++z7_tint_passed;return root; }
    for (uint32_t i=0;i<CLR_CPXS;++i) {
        uint32_t t=CLR_W(c+4u*i);
        if (!clr_ram(t,CLR_CPXS_BYTES)) { ++z7_tint_passed;return root; }
        for (uint32_t node=0;node<32u;++node) {
            int32_t v=style_cpxs(t,node);
            if (v<-512 || v>511) { ++z7_tint_passed;return root; }
        }
    }
    for (uint32_t i=0;i<22u;++i) tint_cpxs_ptrs[b][i]=CLR_W(c+4u*i);
    for (uint32_t i=0;i<CLR_CPXS;++i) {
        uint32_t ta=CLR_W(c+4u*(i&~1u)),tb=CLR_W(c+4u*(i|1u)),t=CLR_W(c+4u*i);
        for (uint32_t node=0;node<32u;++node) {
            /* Paired delta (Z72_STYLE_LIMIT_PAIRED_DELTA): both banks of a row
             * get the same change, limited so both stay in [-512, 511]. */
            int32_t a=style_cpxs(ta,node),bb=style_cpxs(tb,node);
            int32_t low=-512-(a<bb ? a : bb),high=511-(a>bb ? a : bb);
            int32_t d=Z7_STYLE_DELTA(n,i>>1,node);
            d=d<low ? low : d>high ? high : d;
            tint_cpxs[b][i][node]=(int16_t)(i<Z7_STYLE_CLEAR_CPXS ? 0 : style_cpxs(t,node)+d);
        }
        tint_cpxs_ptrs[b][i]=(uint32_t)(uintptr_t)tint_cpxs[b][i];
    }
#endif
    for (uint32_t i=0;i<CLR_ROOT;++i) tint_root[b][i]=CLR_W(root+4u*i);
    for (uint32_t i=0;i<CLR_RGB;++i) {
        uint32_t src=CLR_W(r+4u*i),nodes=i&1u ? 63u : 66u;
        for (uint32_t j=0;j<CLR_RGB_BYTES/2u;j+=2u) {
            uint32_t w=CLR_W(src+2u*j);
            uint32_t lo=w&0xffffu,hi=w>>16;
#ifdef Z7_COLOR_STYLE
            if ((j<nodes && lo>4095u) || (j+1u<nodes && hi>4095u)) { ++z7_tint_passed;return root; }
            tint_rgb[b][i][j]=(uint16_t)(j<nodes ? style_rgb(z7_style_curve[i>>1],(uint16_t)lo) : lo);
            tint_rgb[b][i][j+1u]=(uint16_t)(j+1u<nodes ? style_rgb(z7_style_curve[i>>1],(uint16_t)hi) : hi);
#else
            tint_rgb[b][i][j]=(uint16_t)(j<nodes ? tint_scale(lo,i>>1) : lo);
            tint_rgb[b][i][j+1u]=(uint16_t)(j+1u<nodes ? tint_scale(hi,i>>1) : hi);
#endif
        }
        tint_ptrs[b][i]=(uint32_t)(uintptr_t)tint_rgb[b][i];
    }
    tint_root[b][25]=(uint32_t)(uintptr_t)tint_ptrs[b];
#ifdef Z7_COLOR_STYLE
    tint_root[b][26]=(uint32_t)(uintptr_t)tint_cpxs_ptrs[b];
    VM_F(0x101e9f39u,void,const void *,uint32_t)(tint_cpxs[b],sizeof(tint_cpxs[b]));
    VM_F(0x101e9f39u,void,const void *,uint32_t)(tint_cpxs_ptrs[b],sizeof(tint_cpxs_ptrs[b]));
#endif
    VM_F(0x101e9f39u,void,const void *,uint32_t)(tint_rgb[b],sizeof(tint_rgb[b]));
    VM_F(0x101e9f39u,void,const void *,uint32_t)(tint_ptrs[b],sizeof(tint_ptrs[b]));
    VM_F(0x101e9f39u,void,const void *,uint32_t)(tint_root[b],sizeof(tint_root[b]));
    z7_tint_ms[n&7u]=z7_pn_now();
    z7_tint_applied=n+1u;
    return (uint32_t)(uintptr_t)tint_root[b];
}
/* Called by the relocated worker in place of the uploader:
 * upload(handle, root, a, b). Swaps r1 and jumps on, adding no stack. */
__attribute__((naked,used)) void z7_tint_upload(void)
{
    __asm__ volatile(
        "push {r0, r1, r2, r3, r12, lr}\n"
        "mov r0, r1\n"
        "bl z7_tint_root\n"
        "str r0, [sp, #4]\n"
        "pop {r0, r1, r2, r3, r12, lr}\n"
        "ldr r12, =0x100d59c7\n"
        "bx r12\n"
        ".ltorg\n");
}
static void tint_write_call(uint32_t site,uint32_t stub,uint32_t target)
{
    uint32_t offset=stub-(site+4u),s=(offset>>24)&1u,imm10=(offset>>12)&1023u,imm11=(offset>>1)&2047u;
    uint32_t j1=1u^(((offset>>23)&1u)^s),j2=1u^(((offset>>22)&1u)^s);
    *(volatile uint16_t *)(uintptr_t)site=(uint16_t)(0xf000u|(s<<10)|imm10);
    *(volatile uint16_t *)(uintptr_t)(site+2u)=(uint16_t)(0xd000u|(j1<<13)|(j2<<11)|imm11);
    *(volatile uint16_t *)(uintptr_t)stub=0xf8dfu;*(volatile uint16_t *)(uintptr_t)(stub+2u)=0xf000u;   /* ldr.w pc,[pc] */
    *(volatile uint32_t *)(uintptr_t)(stub+4u)=target;
}
/* Module task, before worker B's hook is installed. Returns the entry to use. */
__attribute__((noinline)) static uint32_t z7_tint_prepare(void)
{
    uint32_t hash=2166136261u,code=(uint32_t)(uintptr_t)tint_code;
    for (uint32_t i=0;i<TINT_SPAN_BYTES;++i) hash=(hash^*(volatile uint8_t *)(uintptr_t)(TINT_SPAN_START+i))*16777619u;
    if (hash!=TINT_SPAN_HASH) { z7_tint_prepared=2;return CLR_NATIVE_B; }
    for (uint32_t i=0;i<TINT_SPAN_BYTES;++i) tint_code[i]=*(volatile uint8_t *)(uintptr_t)(TINT_SPAN_START+i);
    for (uint32_t i=0;i<TINT_CALLS;++i)
        tint_write_call(code+tint_calls[i][0],code+TINT_SPAN_BYTES+8u*i,
                        tint_calls[i][1] ? tint_calls[i][1] : (uint32_t)(uintptr_t)z7_tint_upload|1u);
    VM_F(0x101e9f39u,void,const void *,uint32_t)(tint_code,sizeof(tint_code));
    uint32_t zero=0;
    __asm__ volatile("dsb sy\n mcr p15,0,%0,c7,c1,0\n mcr p15,0,%0,c7,c1,6\n dsb sy\n isb sy" :: "r"(zero) : "memory");
    z7_tint_prepared=1;
    return code|1u;
}
#endif
