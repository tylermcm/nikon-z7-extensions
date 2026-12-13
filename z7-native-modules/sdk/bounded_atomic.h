/* SPDX-License-Identifier: MIT. Independent original-Z7 synchronization.
 * A strong ARM compare/exchange may hide an unlimited STREX retry. Use weak
 * attempts with an explicit cap. Failure grants no ownership; callers must
 * retain outstanding storage/tokens rather than forcibly stealing a lane.
 */
#ifndef Z7_BOUNDED_ATOMIC_H
#define Z7_BOUNDED_ATOMIC_H
#include <stdint.h>
#define Z7_ATOMIC_ATTEMPTS 3u
static __attribute__((always_inline)) inline uint32_t z7_bounded_cas(
    uint32_t *word, uint32_t *expected, uint32_t desired, int success, int failure)
{
    uint32_t original = *expected;
    for (uint32_t attempt = 0; attempt < Z7_ATOMIC_ATTEMPTS; ++attempt) {
        if (__atomic_compare_exchange_n(word, expected, desired, 1, success, failure)) return 1;
        if (*expected != original) break;
    }
    return 0;
}
#endif
