# RAW movie recording switch: camera test

Build `0e088948` (`tools/build_z7_lcd_volatile.py --raw-menu`): RAW
recorder 2 (`7107416d`, [RAW_VIDEO_REC_TEST.md](RAW_VIDEO_REC_TEST.md)) plus
an OFF/ON switch for it in Nikon's menu
(`z7-native-modules/plugins/raw_movie_menu.h`).

**MENU > Movie shooting menu > RAW movie recording**, the row right after
Movie file type (where Nikon's newer bodies choose RAW video). OK switches
it between OFF and ON right on the row, with no page of its own, drawn with
Nikon's own OFF/ON images.

- **OFF** (the default): every clip is Nikon's alone. No `Z7RF` RAW file
  and no crop file. The small log `Z7RVPn.DAT` still records, so a run can
  be checked afterwards.
- **ON**: clips that *start* while it is ON get a RAW file, under the same
  rules as RAW recorder 2 (1080p at 30 fps or less, 15 s or 450 frames per
  clip, 4 RAW clips per power-on).
- **Saved on the card** as the file `Z7RAW.ON` in the card root: present
  means ON. The camera writes or deletes it about 1 s after the value
  changes, once the card is idle (never while recording, and not in the 5 s
  after a recording). Deleting `Z7RAW.ON` on the PC turns RAW off for the
  next power-on.
- If the camera's menu tables are not exactly stock C 3.80, the row is not
  added and RAW recording stays off.

Known limits: My Menu and Recent settings can't list the row, and Reset
movie shooting menu leaves it alone. Changing it during a recording does
nothing until the next clip.

## Before

- Battery charged. At least 20 GB free (the staging script checks).
- Lens on, cap off, camera on a tripod or a table, pointed at a well-lit
  scene with detail.

## Steps

1. Power on in **photo mode** and wait **15 s**.
2. **MENU > Movie shooting menu.** Check that **RAW movie recording** sits
   right below Movie file type and shows **OFF**. Open **Movie file type**
   (above the new row) and **High ISO NR** (further down, below it) and
   back out: both should open their own pages as usual. Press **OK** on
   RAW movie recording twice (ON, then OFF again): the highlight bar should
   stay the same bright yellow as on every other row. Leave the menu.
3. Switch to **movie mode**, **1920x1080 30p**. Wait 5 s. Record **5 s**,
   stop, wait **15 s**. (OFF: no RAW expected.)
4. **MENU > Movie shooting menu > RAW movie recording**, press **OK**: ON.
   Leave the menu and wait **10 s** (the camera saves the setting).
5. Record **10 s** holding still at 1080p 30p, stop, wait **15 s**.
6. **1920x1080 24p**: record **10 s** while panning slowly, stop, wait 15 s.
7. **1920x1080 30p**: record **20 s**, stop, wait 15 s. (The RAW file
   stops at 15 s by design; the movie goes on.)
8. Power **off**, wait 5 s, power **on**, wait **15 s**. MENU > Movie
   shooting menu: **RAW movie recording should still be ON**. Record
   **5 s** at 1080p 30p, stop, wait 15 s.
9. Set **RAW movie recording to OFF**, leave the menu, wait **10 s**.
   Back to photo mode, wait 10 s, power off. Take the card out.

Report anything unusual, with the step number: the row missing or drawn
oddly, OK not switching it, the highlight bar going dark after OK, a value
that did not survive step 8, a
recording that stops by itself, a card warning, a freeze or an error.

Known and left alone: the silent-photograph shutter sound can play during
4K recording (not being investigated).

This build needs about 1.74 MB of module memory, as RAW recorder 2. If the
camera cannot give it, the module does not load and the camera runs stock:
no RAW movie recording row, no Trap focus (a14) and no Pixel shift shooting.

## What comes back

- The log `Z7RVPn.DAT` (`tools/decode_z7_rawprobe.py`): RAW_SETTING events
  (setting read at power-on, each save of `Z7RAW.ON`) and, per clip, either
  the RAW file or "RAW movie recording is OFF in the Movie shooting menu".
  Expected: step 2's two presses save nothing if they came within 1 s of
  each other, otherwise an ON save then an OFF save; step 3 OFF; steps 5-8
  a RAW file each (step 8 after the restart, with the setting read back as
  ON); step 9's save deletes `Z7RAW.ON`.
- `Z7RFnn.RAW` for steps 5, 6, 7 and 8, as in RAW recorder 2:
  `tools/z7_raw_rec_to_dng.py` and
  `tools/z7_raw_video_export.py --card <card copy> --out <folder>`
  ([RAW_VIDEO_EXPORT.md](RAW_VIDEO_EXPORT.md)).
- No `Z7RAW.ON` on the card at the end (step 9 turned it off).

## Restoring

The restore script (owner OK required) copies the log, parks this build
and puts the combined trap-fire build a194c556 back. RAW files stay on the
card until they are copied off. `Z7RAW.ON`, if present, does nothing
without this build.
