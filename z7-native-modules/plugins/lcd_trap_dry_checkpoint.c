/* SPDX-License-Identifier: MIT. Independent original-Z7 dry trap on NEFX. */
#define Z7_TRAP_DRY 1
#ifdef Z7_TRAP_FIRE
#include "trap_fire_state.h"
#else
#include "trap_dry_state.h"
#endif
#include "lcd_trap_log_nefx_checkpoint.c"
#ifdef Z7_TRAP_FIRE
#include "trap_fire.h"
#else
#include "trap_dry.h"
#endif
