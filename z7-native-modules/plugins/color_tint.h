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
 */
#ifndef Z7_COLOR_TINT_H
#define Z7_COLOR_TINT_H
#define TINT_SPAN_START 0x100d6024u
#define TINT_SPAN_BYTES 0x310u
#define TINT_SPAN_HASH 0xd20be832u
#define TINT_UPLOADER 0x100d59c7u
#define TINT_WINDOW_MS 90000u
static const uint32_t tint_calls[][2]={
    {0x2cu,0x100d56edu},{0x34u,0x100d685fu},{0x40u,0u},{0x54u,0x100d5f23u},{0x5au,0x100d685fu},
    {0x62u,0x100d685fu},{0x72u,0x10104d8du},{0x7cu,0x10104d95u},{0x94u,0u}};   /* 0 = uploader -> tint */
enum { TINT_CALLS=sizeof(tint_calls)/sizeof(tint_calls[0]) };
static _Alignas(64) uint8_t tint_code[TINT_SPAN_BYTES+TINT_CALLS*8u];
static _Alignas(64) uint32_t tint_root[2][CLR_ROOT+3u];
static _Alignas(64) uint32_t tint_ptrs[2][8];
static _Alignas(64) uint16_t tint_rgb[2][CLR_RGB][CLR_RGB_BYTES/2u];
volatile uint32_t z7_tint_prepared,z7_tint_applied,z7_tint_passed,z7_tint_ms[8];

static uint32_t tint_scale(uint32_t v,uint32_t channel)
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
    for (uint32_t i=0;i<CLR_ROOT;++i) tint_root[b][i]=CLR_W(root+4u*i);
    for (uint32_t i=0;i<CLR_RGB;++i) {
        uint32_t src=CLR_W(r+4u*i),nodes=i&1u ? 63u : 66u;
        for (uint32_t j=0;j<CLR_RGB_BYTES/2u;j+=2u) {
            uint32_t w=CLR_W(src+2u*j);
            uint32_t lo=w&0xffffu,hi=w>>16;
            tint_rgb[b][i][j]=(uint16_t)(j<nodes ? tint_scale(lo,i>>1) : lo);
            tint_rgb[b][i][j+1u]=(uint16_t)(j+1u<nodes ? tint_scale(hi,i>>1) : hi);
        }
        tint_ptrs[b][i]=(uint32_t)(uintptr_t)tint_rgb[b][i];
    }
    tint_root[b][25]=(uint32_t)(uintptr_t)tint_ptrs[b];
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
