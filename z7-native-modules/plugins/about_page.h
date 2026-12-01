/* SPDX-License-Identifier: MIT. Firmware version page, original Z7 C 3.80.
 * Idea from JKWTCN's MIT z7ii-extensions "Custom firmware version" (Setup
 * menu page showing the SD module and host versions). On the Z7 it is
 * Display settings > Extras > Version, a page of two lines:
 *   Module XXXXXXXX   the module's own ID, computed on the camera
 *   Firmware C 3.80   the Nikon firmware this build targets
 * The module ID is FNV-1a over the module's code, from its load address to
 * the read-only constant z7_about_mark (the shared linker script places all
 * code before read-only data, and the build checks it), with every word that points into the
 * module taken relative to the load address, so it is the same wherever the
 * host loads it. The load address and memory size come from the frozen
 * host's state block (0xA9700000: magic word 8, image word 12, memory size
 * word 14), checked against this function's own address. The module SDK
 * linker script is shared with the host and stays unchanged.
 * tools/build_z7_lcd_volatile.py computes the same number from Z7APP.BIN
 * (module.json "module_id"), so the ID on the camera names the build.
 */
#ifndef Z7_ABOUT_PAGE_H
#define Z7_ABOUT_PAGE_H
#define Z7_ABOUT_HOST_STATE 0xa9700000u
__attribute__((used)) const uint32_t z7_about_mark=0x4449375au;   /* "Z7ID": end of the hashed code */
enum { Z7_ABOUT_VIEW=20u };
volatile uint32_t z7_about_id, z7_about_ready;
static char z7_about_module_line[20];
__attribute__((noinline)) static uint32_t z7_about_hash(void)
{
    const volatile uint32_t *state=(const volatile uint32_t *)(uintptr_t)Z7_ABOUT_HOST_STATE;
    uintptr_t base=state[12],top=base+state[14],self=(uintptr_t)z7_about_hash&~(uintptr_t)1,
        end=(uintptr_t)&z7_about_mark;
    if (state[8]!=0x5a37484du || !base || self<base || self>=top || end<=self || end>top) return 0;
    uint32_t h=0x811c9dc5u;
    for (uintptr_t p=base;p+4u<=end;p+=4u) {
        uint32_t w=*(const volatile uint32_t *)p;
        if (w>=base && w<top) w-=(uint32_t)base;   /* undo the host's relocation */
        for (uint32_t i=0;i<4u;++i) { h^=(w>>(8u*i))&0xffu;h*=0x01000193u; }
    }
    return h;
}
static const char *z7_about_label(uint32_t row)
{
    if (row==0u) {
        if (!__atomic_load_n(&z7_about_ready,__ATOMIC_ACQUIRE)) {
            z7_about_id=z7_about_hash();
            __atomic_store_n(&z7_about_ready,1u,__ATOMIC_RELEASE);
        }
        if (!z7_about_id) return "Module unknown";
        static const char hex[]="0123456789ABCDEF",head[]="Module ";
        char *p=z7_about_module_line;
        for (uint32_t i=0;head[i];++i) *p++=head[i];
        for (uint32_t i=8u;i--;) *p++=hex[(z7_about_id>>(4u*i))&15u];
        *p=0;
        return z7_about_module_line;
    }
    if (row==1u) return "Firmware C 3.80";
    if (row==6u) return "Back";
    return "";
}
#endif
