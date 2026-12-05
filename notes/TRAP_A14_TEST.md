# Trap focus as Custom Setting a14

December 5, 2026. Independent original Nikon Z7 C 3.80 lab build.

| | |
| --- | --- |
| Build | `--trap-a14`, `.private/builds/20261205-trap-a14-02` |
| Module | 90,184 bytes, SHA-256 `6e1e535fa981cd2b6733413a17d2456e76c8aee7213124f1b8efb37632173e57` |
| Base | dry trap build `a99d4703` on the 1/8 px placement line (`aef3ba1d`) |
| Source | `lcd_trap_a14_checkpoint.c` |

## What it is

This is the dry trap from [TRAP_DRY_LK2_TEST.md](TRAP_DRY_LK2_TEST.md), with the
menus moved to where Nikon puts things. It never releases the shutter. Trap focus
is Off at every power-on.

- **Trap focus** is Custom Setting **a14**, at the end of group a (Autofocus).
  No Nikon body has trap focus, so it goes after a13, the last AF item.
  - OK switches it between OFF and ON, with Nikon's value images.
  - The code is Nikon's own "a14" image. The Z7 firmware holds it (id
    `0xB2E`) but its list stops at a13. ON shows Nikon's "*a14" (`0xB2F`),
    like its changed settings. The first build (`f40100fe`) drew the code as
    text, which looked narrower and lighter than Nikon's codes.
- **Pixel shift shooting** is a row in the Photo shooting menu, right after
  Focus shift shooting, as on the Z8 and Z6III. It shows Nikon's OFF/ON images.
- **The Pixel shift shooting page:**
  - It uses Nikon's row look.
  - Values show Nikon's images, for example ON with the series arrows, and 2s.
  - In-camera merge is its last row again; the More page is gone.

Known limits of a14:
- My Menu and Recent settings can't list it.
- Reset custom settings leaves it alone.

a13 (Manual focus ring in AF mode) is often missing above a14. That is Nikon's
own behavior: on entering the list, the Z7 hides a13 unless three lens
capability properties qualify. Stock firmware, Starlight alone and Starlight
with a14 all hide it the same way in QEMU, and show it with a14 when those
properties are set.

## Checks

- **Dry trap:** 65 of 65 (`tools/audit_z7_trap_dry.py`, baseline trap logger
  `542dcd85`). With `trap_a14`, the audit presses the row through `tfa_toggle`.
- **AF logger** (`tools/audit_z7_trap_log.py`): the first 64 of its 94 checks pass.
  It then stops at its file-size check by design, as for `a99d4703`.
- **Static closure:** 12 functions. No shutter entry is reachable from the
  trap. The 5 shutter sites sit in the same functions, at the same offsets, as
  in `a99d4703`.
- **16-shot placement:** 22 of 22 (`tools/audit_z7_merge16_lk.py` on this build).
- **Rebuilds:** 25 earlier builds are byte-identical, including `a99d4703`,
  `aef3ba1d`, `99f8c313` and `8dcee0e0`.
- **Menus (QEMU UI probes, same menu code without the AF hooks):**
  - The a14 code widget is an image, id `0xB2E` OFF and `0xB2F` ON, in group
    a's color. It matches Nikon's "a12" glyph for glyph.
  - It holds across toggles, a full scroll of the list and re-entry.
  - Earlier probes covered the Photo menu row and the Pixel shift page
    (row look and value images).

## Camera steps

Staging needs the owner's own approval.

1. Check the menus:
   - Photo shooting menu: Pixel shift shooting sits after Focus shift
     shooting, showing OFF.
   - Open it: the rows look like Nikon's, and In-camera merge is the last row.
   - Custom Settings > a: a14 Trap focus comes after a13 (or after a12 when
     the lens hides a13), showing OFF in Nikon's code style.
2. Turn pixel shift Off and set focus mode to MF.
3. Set a14 Trap focus to ON (the code becomes "*a14") and leave the menu.
4. Aim at something with contrast about 2 m away. Hold the shutter button
   halfway and turn the focus ring slowly through focus and back, three times.
   Note whether a click comes when the focus indicator shows in focus.
5. Do the same without holding the button.
6. Set AF-S, focus with a half-press and take two ordinary photos.
7. Set a14 Off. Leave the camera on and idle for 15 seconds so `Z7TRAP.DAT`
   saves. Power off and bring the card.

Pass: one click per pass through focus. The trap takes no photo, and ordinary
shooting works. Decode the log with `tools/decode_z7_trap_log.py`.
- A missing click with markers in the log points to the sound path, not the trap.
- No markers at all means MF focusing sends no AF reports on the Z7, and the
  trap needs another signal.

## Camera result (December 5)

Build `6e1e535f`, Z 24-70 f/4 S, decoded from `Z7TRAP.DAT`:

- a14 switched ON and OFF. a13 stayed hidden with this lens, as in stock
  firmware.
- In MF, with the shutter button held halfway, focusing sends AF reports.
  Near focus the in-focus code flickers on and off about 30 times a second.
- The trap clicked on the first pass through focus. Held there, it clicked
  twice more, a second apart (markers at 27.6, 28.6 and 29.6 s). The dry trap
  decides on a 1 s worker tick and re-arms after a 150 ms loss, and the
  flicker makes such losses.
- Without a half-press there are no AF reports, so the trap can't fire.
- The click is the shutter-sound clip, so it also plays with Silent
  photography off. No photo is taken, by design.

So the trigger signal exists, but one click per pass doesn't hold yet. The
real trap will decide on the AF report itself instead of a 1 s tick, and
fire once per half-press.

## Review and restore

- Frozen review: `.private/review/20261205-trap-a14-02`.
- Stage script: `.private/stage-lcd-trap-a14-02.py`. It accepts the first a14
  build `f40100fe` (staged December 5) and parks it as
  `Z7APP.LCD-TRAP-A14-01.disabled`. It backs up every root file first,
  including `Z7TRAP.DAT`.
- Restore script: `.private/restore-after-lcd-trap-a14-02.py`. It copies
  `Z7TRAP.DAT` and the other logs first, then puts everyday `8dcee0e0` back.
- No firmware update is needed.
