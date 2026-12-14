/* SPDX-License-Identifier: MIT. Independent original-Z7 review ABI.
 * The first 44 API bytes are unchanged. Old API72 lane modules are rejected.
 */
#ifndef Z7_SERIAL_ZEBRA_H
#define Z7_SERIAL_ZEBRA_H
#include "highlight.h"
#define Z7_SERIAL_ZEBRA_MAGIC 0x32535a37u
struct z7_serial_zebra_hooks {
    uint32_t magic, size;
    uint32_t (*before)(void *packet); /* low byte native/consume/cancel/park */
    void (*after)(void *packet, uint32_t token);
    uint32_t (*frame)(uint32_t output, void *frame); /* invocation token; pointer never replaced */
    void (*frame_done)(uint32_t token);
    uint32_t (*available)(void);
    const volatile uint32_t *active; /* sole writer: module worker */
};
#endif
