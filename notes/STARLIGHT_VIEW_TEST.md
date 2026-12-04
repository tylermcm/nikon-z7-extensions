# Starlight view (photo Lv)

December 4, 2026. Experimental. Verified on the camera on December 4; see
[Camera run](#camera-run).

| | |
| --- | --- |
| Build | `--starlight`, `.private/builds/20261204-starlight-03` |
| Module | 75,692 bytes, SHA-256 `99f8c3132db72977507824ef366d62402b7560591ce6c45d6eef9db65c052a97` |
| Source | `lcd_starlight_checkpoint.c`, `starlight_menu.h`, `lv_boost.h` |
| Base | The live-view boost probe (`2f9a79af`, run on the camera December 4). The NEFX merge features are unchanged. |
| Setting | `Z7SLV.DAT` on the card |
| Log | `Z7LVB.DAT` on the card |

## What it adds

A new Custom Setting, **d9 Starlight view (photo Lv)**, OFF or ON, default
OFF. Newer Nikon bodies (Z8, Z9, Zf, Z6III and others) have a setting with
this name in group d. On the Z7 it goes right after d8 Apply settings to
live view, so Nikon's d9 to d11 become:

- d10 Framing grid display
- d11 Peaking highlights
- d12 View all in continuous mode

Nikon renumbered rows the same way when it added a setting to the Z7II.

While d9 is ON, photo live view gets the probe's +2 EV tables on every
upload. The probe boosted every second upload; this build boosts all of
them, so the view no longer blinks after a shot. Movie mode and photos are
unchanged. The probe ran on the monitor only; the EVF is untested.

The value is saved in `Z7SLV.DAT` and comes back at power-on. With no file,
or a damaged one, it starts OFF.

If Nikon's Custom Settings tables don't match C 3.80, the build adds no row
and the boost stays off, whatever the file says.

## Known limits

- My Menu and Recent settings still show the old codes for Framing grid,
  Peaking and View all (d9, d10, d11).
- Reset custom settings doesn't reset d9.
- The cursor position Nikon remembers in group d may be one row off the
  first time you open it.
- d9 has no help text (the ? button shows nothing for it).
- Nikon's version can make the display slightly jerky. This one doesn't
  change the frame rate or gain; it only brightens the tone curve, so very
  dark scenes look noisy.

## Checks run

- Emulator, `tools/audit_z7_starlight.py`, 36 checks:
  - **Menu.** The list has 52 rows: Nikon's 51 in order, plus d9 at row 28.
    The new row's events come from Peaking's list, with OK calling the
    toggle. The Framing grid, Peaking and View all page headers show d10,
    d11 and d12.
  - **Boost.** OFF never boosts. ON boosts every live upload in photo mode,
    both uploads of a shot included. Movie mode and an unpublished row
    never boost. Switching OFF takes effect at the next upload.
  - **Saved setting.** ON and OFF files load. A missing file or a damaged
    one (bad check, magic, version, value or size) starts OFF. A change
    saves after two quiet worker ticks; returning to the saved value writes
    nothing.
- QEMU menu walk, 43 frames. The QEMU walk tool can't run full NEFX-line
  modules: the LV boost build that ran on the camera stalls there in the
  same way. So the walk used a small module built from the same
  `starlight_menu.h`. It showed d9 between d8 and d10, OK switching it to
  ON, the d10 Framing grid page header, d8 still working, and groups e and
  g in place. 41 of 43 frames match the prototype walk pixel for pixel. The
  other two are a half-painted bottom row on first entry to a group, which
  stock Nikon shows in QEMU too.
- QEMU font check. Nikon draws its row names in face 16 at 75% width,
  which none of the label fonts has. The module builds the d9 text
  layout with those two values through Nikon's own layout code, then puts
  back the font entry it borrowed. With d10's text shown in d9, the two
  rows match pixel for pixel. The borrowed entry reads back unchanged.
- Rebuilds: NEFX `f733cefa`, JPEG `2d8722a8`, merge8 `d16a3ef0`, trap log
  `542dcd85`, LV boost `2f9a79af`, video rotation `202aae14` and playback
  log `8a7982ca` are byte-identical.

## Camera steps

Shoot in P or A mode, any lens. Start in a normally lit room.

1. Switch on. Live view should look normal (d9 starts OFF).
2. MENU > Custom Settings > d. Check the list: d8 Apply settings to live
   view, d9 Starlight view (photo Lv) OFF, d10 Framing grid display, d11
   Peaking highlights, d12 View all in continuous mode, then e1.
3. Open d10 and check its page header says d10, then back out. Do the same
   for d11 and d12.
4. Highlight d9 and press OK. It should change to ON. Leave the menu: live
   view should be bright.
5. Take a shot. The view should stay bright, with no blink.
6. Change the Picture Control in the i menu twice. The view should stay
   bright each time.
7. Look through the EVF. Note whether it is bright too.
8. Switch to movie mode. The view should be normal. Switch back to photo.
9. Wait 10 seconds, switch off, switch on. d9 should still be ON and the
   view bright.
10. Set d9 OFF, wait 10 seconds, switch off and on. It should be OFF.
11. Optional: try it outside at night or in a dark room with d9 ON.
12. Bring back `Z7SLV.DAT`, `Z7LVB.DAT` and your notes.

If the menu or live view freezes, switch the camera off. If it won't switch
off, take the battery out. Then the restore script puts the everyday module
back.

## Camera run

December 4, 2026. Staged over the LV boost probe.

- **Works as intended.** The owner went through the camera steps and
  everything behaved as described above.
- **Menu.** Group d reads d9 Starlight view (photo Lv) OFF, d10 Framing grid
  display, d11 Peaking highlights, d12 View all in continuous mode, then e1.
- **Font.** The d9 name is drawn in the module's monospaced font, so its
  letter and word spacing doesn't match Nikon's rows. The label is
  registered with font 0; Nikon's rows use its proportional menu font.
  `0a541ae7` switched to font table entry 94. On the camera that was
  still wider and rounder than Nikon's rows, which use a face no label
  font has.
- **Font fixed.** `99f8c313` draws the d9 name the way Nikon draws its own
  rows. On the camera the owner found it looks the same as the rows
  around it.
