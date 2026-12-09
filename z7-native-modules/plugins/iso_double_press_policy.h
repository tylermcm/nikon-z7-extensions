/* SPDX-License-Identifier: MIT.
 * Independent module port of WonderLantern/wonder-lantern-z7 (MIT), 2f61604.
 * Timing/gesture semantics: src/z7_extensions/features/iso_double_click_z7.py.
 */
#ifndef Z7_ISO_DOUBLE_PRESS_POLICY_H
#define Z7_ISO_DOUBLE_PRESS_POLICY_H
#include <stdint.h>
struct z7_iso_gesture { uint32_t phase, pressed_at, released_at, mode, held, sampled, last; };
/* Read-only sampled input: never swallows/delays a Nikon press or release.
 * A gap >100 ms discards the pair; unseen edges cannot be reconstructed. */
static uint32_t z7_iso_gesture_step(struct z7_iso_gesture *s, uint32_t now,
    uint32_t held, uint32_t allowed, uint32_t cancel, uint32_t mode)
{
    uint32_t edge = held != s->held;
    if (!s->sampled || now - s->last > 100u) {
        s->phase = 0; s->held = held; s->sampled = 1; s->last = now; return 0;
    }
    s->last = now; s->held = held;
    if (!allowed || cancel || (s->phase && s->mode != mode)) { s->phase = 0; return 0; }
    if (!edge) return 0;
    if (held) {
        s->phase = s->phase == 2 && now - s->released_at <= 350u ? 3 : 1;
        s->pressed_at = now; s->mode = mode; return 0;
    }
    if ((s->phase != 1 && s->phase != 3) || now - s->pressed_at > 250u) { s->phase = 0; return 0; }
    if (s->phase == 3 && now - s->released_at <= 350u) { s->phase = 0; return 1; }
    s->phase = 2; s->released_at = now; return 0;
}
#endif
