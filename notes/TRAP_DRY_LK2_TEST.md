# Dry trap focus on the 1/8 px placement build

December 5, 2026. Independent original Nikon Z7 C 3.80 lab build.

| | |
| --- | --- |
| Build | `--trap-dry-lk2`, `.private/builds/20261205-trap-dry-lk2-01` |
| Module | 87,468 bytes, SHA-256 `a99d470378756073d312f1ab567cc2192d09adedae23ccd9cf3d4955147c18e4` |
| Base | 1/8 px automatic placement build `aef3ba1d` |
| Source | `lcd_trap_dry_lk2_checkpoint.c` |

## What it is

This is the dry trap from [TRAP_DRY_TEST.md](TRAP_DRY_TEST.md) (`982d826a`),
moved onto the current pixel-shift line. The card keeps the 16-shot merge,
automatic placement, Starlight view and keep-awake.

`lcd_trap_dry_lk2_checkpoint.c` sets `Z7_TRAP_LK2`. The trap logger then wraps
`lcd_merge16_lk2_checkpoint.c` instead of the NEFX base. Behavior, gates and
the `Z7TRAP.DAT` log are unchanged from the dry trap. It never releases the
shutter.

The last Pixel shift shooting row becomes More. More holds In-camera merge
and Trap focus. Trap focus is Off at every power-on.

## Checks

- Dry trap: 65 of 65 (`tools/audit_z7_trap_dry.py`, baseline trap logger `542dcd85`).
- AF logger (`tools/audit_z7_trap_log.py`): the first 64 of its 94 checks pass. It then stops
  at its file-size check, as designed: this build's `Z7TRAP.DAT` carries the dry
  trailer (54,264 bytes, not 41,432). The dry audit shows the logger part of the
  file is identical to the frozen logger `542dcd85`'s for the same input. The
  December 4 dry review covered the logger the same way.
- Static closure: 12 functions, and no shutter entry is reachable from the trap.
  - Shutter references are the trap logger's four plus the merge16 worker's
    one in `persistence_worker`. That one sits at the same offset as in `aef3ba1d`.
  - `tools/audit_z7_trap_dry_static.py` now accepts baseline-line sites at
    unchanged offsets. Re-running it on the NEFX dry build gives its frozen result.
- 16-shot placement: 22 of 22 (`tools/audit_z7_merge16_lk.py` on this build).
- Rebuilds: 24 earlier builds are byte-identical, including `aef3ba1d`,
  `982d826a` and `542dcd85`.
- Menu: the shared menu code is unchanged. The dry trap's QEMU UI probe shows
  the More page with Trap focus Off and On. It was not re-rendered for this build.

## Camera steps

Staging needs the owner's own approval.

1. Turn pixel shift Off and set focus mode to MF.
2. Go to MENU > Pixel shift shooting > More > Trap focus and set it to On.
   Leave the menu.
3. Aim at something with contrast about 2 m away. Hold the shutter button
   halfway and turn the focus ring slowly through focus and back, three times.
   Note whether a click comes when the focus indicator shows in focus.
4. Do the same without holding the button.
5. Set AF-S, focus with a half-press and take two ordinary photos.
6. Set Trap focus Off. Leave the camera on and idle for 15 seconds so
   `Z7TRAP.DAT` saves. Power off and bring the card.

Pass: one click per pass through focus. The trap takes no photo, and ordinary
shooting works.
- A missing click with markers in the log points to the sound path, not the trap.
- No markers at all means MF focusing sends no AF reports on the Z7, and the
  trap needs another signal.

## Review and restore

- Frozen review: `.private/review/20261205-trap-dry-lk2-01`.
- Stage script: `.private/stage-lcd-trap-dry-lk2-01.py`. It accepts the active
  `aef3ba1d` and parks it as `Z7APP.LCD-MERGE16-LK2-01.disabled`.
- Restore script: `.private/restore-after-lcd-trap-dry-lk2-01.py`. It copies
  `Z7TRAP.DAT` and the other logs first, then puts everyday `8dcee0e0` back.
- No firmware update is needed.
