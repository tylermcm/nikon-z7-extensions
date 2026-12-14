/* SPDX-License-Identifier: MIT. No cross-task lock and no exclusive access.
 * Init queries a ROM marker for a module-owned descriptor; the module owns
 * its extended grid callback table. The existing API44 GUI commit is the only publication. No new host
 * workspace word is used, even at initialization. No hot unload is supported.
 * Native warning/permission windows remain entirely unpatched.
 */
#include "../sdk/serial_zebra.h"
uint32_t z7_serial_menu_marker(uint32_t object,uint32_t a1,uint32_t a2,uint32_t a3)
{
    if (object==0xa1836f8cu) {
        uintptr_t p=*(const volatile uint32_t *)(uintptr_t)(object+16);
        if (!(p&3) && p>=0xa1800000u && p<=0xc0000000u-28) {
            const uint32_t *cb=(const void *)p;
            if (cb[0]==(uint32_t)(uintptr_t)z7_serial_menu_marker)
                return ((uint32_t (*)(uint32_t,uint32_t,uint32_t,uint32_t))(uintptr_t)cb[6])(object,a1,a2,a3);
        }
    }
    return FN(0x104efa6bu,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t)(object,a1,a2,a3);
}
static uint32_t z7_serial_register(const struct z7_highlight_hooks *opaque)
{
    /* A pure ROM capability query: no host-state traffic, even during module
     * init. The trusted module owns/initializes its extended callback table.
     * API44 validates the original table first and publishes only on success. */
    uintptr_t p=(uintptr_t)opaque;
    if ((p&3) || p<0xa1800000u || p>0xc0000000u-sizeof(struct z7_serial_zebra_hooks)) return 0;
    const struct z7_serial_zebra_hooks *h=(const void *)p;
    if (h->magic!=Z7_SERIAL_ZEBRA_MAGIC || h->size!=sizeof(*h)) return 0;
    return (uint32_t)(uintptr_t)z7_serial_menu_marker;
}
static const struct z7_serial_zebra_hooks *z7_serial_published(void)
{
    /* The API44 GUI commit publishes this table only after successful module
     * initialization. Native/MF tables lack the marker and are never read past
     * their original five words. No read or write of host workspace here. */
    const volatile uint32_t *object=(const void *)(uintptr_t)0xa1836f8cu;
    uintptr_t p=object[4];
    if ((p&3) || p<0xa1800000u || p>0xc0000000u-28) return 0;
    const volatile uint32_t *cb=(const void *)p;
    if (cb[0]!=(uint32_t)(uintptr_t)z7_serial_menu_marker) return 0;
    __asm__ volatile("dmb sy" ::: "memory");
    uintptr_t descriptor=cb[5];
    if ((descriptor&3) || descriptor<0xa1800000u || descriptor>0xc0000000u-sizeof(struct z7_serial_zebra_hooks)) return 0;
    const struct z7_serial_zebra_hooks *h=(const void *)descriptor;
    uintptr_t active=(uintptr_t)h->active;
    if ((active&3) || active<0xa1800000u || active>0xc0000000u-4) return 0;
    if (h->magic!=Z7_SERIAL_ZEBRA_MAGIC || h->size!=sizeof(*h) || !__atomic_load_n(h->active,__ATOMIC_ACQUIRE)) return 0;
    __asm__ volatile("dmb sy" ::: "memory");
    return h;
}
uint64_t z7_serial_before(void *packet)
{
    const struct z7_serial_zebra_hooks *h=z7_serial_published();
    return h ? ((uint64_t)(uintptr_t)h<<32)|h->before(packet) : 0;
}
void z7_serial_after(const struct z7_serial_zebra_hooks *h,void *packet,uint32_t token)
{ if (h) h->after(packet,token); }
uint64_t z7_serial_frame(uint32_t output,void *frame)
{
    const struct z7_serial_zebra_hooks *h=z7_serial_published();
    return h ? ((uint64_t)(uintptr_t)h<<32)|h->frame(output,frame) : 0;
}
void z7_serial_frame_done(const struct z7_serial_zebra_hooks *h,uint32_t token)
{ if (h && token) h->frame_done(token); }
/* The old tail functions are init compatibility checks, not runtime fences. */
static uint32_t z7_serial_registered(void) { return 0; }
static uint32_t z7_serial_parameter(void (*callback)(uint32_t,void *))
{ return callback && z7_serial_registered(); }
static uint32_t z7_serial_permission(uint32_t (*callback)(const void *,uint32_t))
{ return callback && z7_serial_registered(); }
static uint32_t z7_serial_available(void)
{
    const struct z7_serial_zebra_hooks *h=z7_serial_published();
    return h ? h->available() : 0;
}
