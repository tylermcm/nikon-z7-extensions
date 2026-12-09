/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * The subject-tracking build (lcd_subject_track_checkpoint.c: native
 * placement plus a16) plus the composition reference (comp_ref.h) with
 * Custom Setting d18 Composition reference: OFF / 25% / 50% / 75%
 * (comp_ref_menu.h; notes/COMPOSITION_REFERENCE_D18.md). The display hooks
 * are composed through their registration call, as in the first comp-ref
 * build (lcd_comp_ref_checkpoint.c); the reference worker runs from the
 * module worker (display_persistence_policy.h), since this line's trap-log
 * layer already composes the worker registration. d18 is OFF by default:
 * nothing is read or allocated until it is set, so the module starts out as
 * the subject-tracking build.
 */
#define Z7_COMP_REF 1
#define Z7_COMP_REF_ROW 1
#include "module.h"
#include "comp_ref.h"
#define register_display(hooks) register_display(z7_cr_wrap_display(hooks))
#include "lcd_subject_track_checkpoint.c"
#undef register_display
