# Custom AF-ON function (Custom Setting f9)

December 8, 2026. Original Nikon Z7, firmware C 3.80. Card module only.

Status: **built, audited offline, menu checked in QEMU. Not staged, not
camera-tested.**

| | |
| --- | --- |
| Build | `--af-on-function`, `.private/builds/20261208-wl-af-on-function-02/af-on-function` |
| Module | `Z7APP.BIN`, 112,136 bytes, SHA-256 `eacbde0d1113c06be19f5911323fb50d643c519b360c1d0943851f7bbc5d15e5` |
| Base | the RAW movie menu line (`--raw-menu`, `0e088948`) |
| Source | `lcd_af_on_function_checkpoint.c`, `af_on_function.h`, `af_on_function_menu.h` |

Ported from [WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7)
(MIT), commit `2f61604`:
[`af_on_af_c_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604fccf77598248c55c9d4c5424b7e6befc3/src/z7_extensions/features/af_on_af_c_z7.py),
[`settings_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604fccf77598248c55c9d4c5424b7e6befc3/src/z7_extensions/features/settings_z7.py)
and the f9 parts of
[`docs/SIDELOADING.md`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604fccf77598248c55c9d4c5424b7e6befc3/docs/SIDELOADING.md).
WonderLantern reports its f9 as accepted on a Z7 (v2.1, December 4). Their
version hooks body firmware from a flashed loader. This port changes no body
code and no module host: everything is in `Z7APP.BIN`.

## What it does

**Custom Settings > f Controls > f9 Custom AF-ON function**, after f7 Reverse
indicators. OK steps through three values:

| Value | Shown as | While AF-ON is held |
| --- | --- | --- |
| OFF (default) | Nikon's "OFF" | Nothing changes. |
| AF-S to AF-C | Nikon's "AF-C" image | AF-S becomes AF-C. Back to AF-S on release. Photo and movie. |
| Center point | Nikon's frame-with-center-dot image | Photo only. AF-S moves to pinpoint, AF-C to single point, and Nikon's own "Select center focus point" command runs. The point snaps back to the center if moved. On release the previous AF-area mode comes back, with its own point. |

- The code column shows Nikon's own "f9" image (`0x076F`), or "*f9"
  (`0x07B1`) when the value is not OFF, in group f's color.
- The value is saved in its own file, `A:\Z7AFO.DAT` (16 bytes: magic,
  version, value, check), after it has been stable for two worker ticks. No
  file, or a bad one, means OFF. Nikon's settings and the other module files
  are untouched.
- Value widths, measured in the QEMU screenshots: OFF 56 px, AF-C 69 px,
  center point 36 px. All fit inside "Card" (75 px). Nikon's own f7 value
  ("−0+") is 72 px. All three are Nikon's 72 × 36 value images, so none can
  be wider than 72 px.

## How it works without body changes

- **Press and release.** Nikon's button handler (`0x10060A38`) stores the AF-ON
  state at `0xA18B89E8` and posts AF-ON down as input slot 4 (handler
  `0x100609C7`) and AF-ON up as slot 5 (`0x100609B7`). Our input dispatcher
  (`pixel_nikon_input.h`) already owns that queue. It calls `z7_afo_down()` /
  `z7_afo_up()` just before it forwards those two edges to Nikon, so the focus
  mode or AF-area change lands before Nikon starts or stops AF. That is the same
  order as WonderLantern's hook in the shooting task.
- **Center point.** WonderLantern blocks focus-point moves inside body code
  (`0x101674C8`, reached only by a direct call, so there is no pointer a module
  can swap). Instead, while the center is held, the GUI poll watches the switch
  words (`0xA1F90AA4`, `0xA1F90AB8`, `0xA1F90ACC`, AF-ON bit masked). Any
  change asks the input task to run Nikon's center command again, through the
  queue-drain wake trap fire already uses (event bit 14). The point can move
  for one frame before it snaps back.
- **Restore.** Only our own change is undone. If the focus mode is no longer
  AF-C on release, or the AF-area mode is no longer the one we set, it is left
  alone. If the earlier AF-area mode is not allowed in the current focus mode
  (dynamic-area after a switch to AF-S, pinpoint in AF-C), it is left alone. A
  refused write stays owed: it is retried after the next input, and the GUI
  poll wakes the input task after three quiet updates with AF-ON up.
- **Precedence with AF-area buttons.** f9 acts only while AF-ON keeps Nikon's
  AF-ON role: f2 (`0x1050`) = AF-ON in photo, g2 (`0x107D`) = AF-ON in movie.
  AF-area buttons (`af_buttons_lcd.h`) act on AF-ON only when f2 is None. So
  one press is never handled by both. The AF-area buttons feature is not in this
  build's line in any case.
- **Never when it should not.** Nothing happens while a menu or playback page is
  open, if slot 4 is not Nikon's AF-ON handler, if the photo/movie query gives
  an unknown answer, in manual focus, or while an earlier restore is still owed.
- **Fingerprints.** 54 stock code and literal words (the property get/set, the
  page count, the photo/movie query, the center command and its literal, the
  button handler's AF-ON branch and handler pointers, the AF-ON handlers, the
  slot post and the event set) plus the two RAM role tables (`0xA18160FC`,
  `0xA1816354`) are checked when the module starts. Any mismatch, an input
  dispatcher that did not install, or an f9 row that was not published keeps
  f9 off.

## Build

`--af-on-function` builds `--raw-menu` plus f9. Other builds do not change
(SHA-256 before and after):

| Build | Before | After |
| --- | --- | --- |
| `--raw-menu` | `0e088948815f…` | identical |
| `--trap-fire` | `a194c5560b8d…` | identical |
| `--af-on-function` | (new) | `eacbde0d1113…`, 112,136 bytes |

All three are in `.private/builds/20261208-wl-af-on-function-02/`.

## Checks

- **Offline audit** (`tools/audit_z7_af_on_function.py`): 149 of 149 checks.
  It runs the compiled code in unicorn on stock C 3.80 MAIN (RAM `.data` copied
  from MAIN's image), against both this build's `Z7APP.BIN` and an audit build
  of the same header (`plugins/af_on_function_module.c`) that exposes the GUI
  poll and the file worker. Nikon's property get/set, the photo/movie query,
  the page count, the center command, the event set, the input forward, the
  clock and the card file calls are supplied and recorded. It covers:
  - every fingerprint word, on stock MAIN and the module host's MAIN, and each
    of the 54 words and 6 role-table words patched one at a time (f9 stays off);
  - the card module's own dispatcher: the AF-C write lands before Nikon's slot-4
    forward and the restore before the slot-5 forward; press and release in
    one queue drain; center press and release; slot 4 serving another handler;
  - AF-S to AF-C in photo and movie, already AF-C, manual focus, the user
    changing the focus mode while held, a refused write, a refused restore
    retried later;
  - center point from Wide-S, Wide-L, auto, single and dynamic, in AF-S and
    AF-C; already in the target mode; re-centering after a move and not after
    the AF-ON bit itself; no re-centering with a page open or after the user
    changed the area; restore refused when not allowed; owed restore wake and
    retry;
  - f2/g2 roles (photo reads f2, movie reads g2), pages open, OFF, unknown
    values;
  - `Z7AFO.DAT`: no file, each value, bad check, magic, version, range, short
    read; save after two quiet ticks, no rewrite, write error backs off five
    ticks and retries.
  A mutation run (restore no longer checks that the focus mode is still AF-C)
  fails the audit, as it should. Output: `20261208-wl-af-on-function-02/audit/`.
- **Unit tests** (`python -m unittest discover tests`): 273 run, 267 pass, 4
  skipped, 2 fail. The 2 failures are card-inspection backup tests
  (`test_card_inspection.py`), which touch no file this branch changes and fail
  the same way on `main`.
- **QEMU menu walk** (`tools/probe_z7_menu_walk.py`, module host
  `20261204-host-default-check-r2`). The walk tool cannot run the full NEFX-line
  module, so a small probe module compiles this branch's `starlight_menu.h` with
  the a14 and f9 rows and the f9 runtime header. In QEMU: all fingerprints
  matched (`z7_afo_matches` = 0), the row published, OK stepped
  OFF → AF-C → center point → OFF, and g1 follows f9. Screenshots:
  `.private/builds/20261208-wl-af-on-function-02/qemu/` (probe module
  `71c0ba19…` in `qemu-probe-module/`, its source `afo_menu_probe.c` beside it):
  `20-down.png` f9 OFF, `21-ok.png` AF-C, `23-down.png` AF-C after the cursor
  moved, `24-ok.png` center point, `26-down.png` the same after a move,
  `27-ok.png` back to OFF, `28-down.png` g1 after f9.

## Camera test (about 10 minutes)

Use a Z lens. Keep the current module file as a backup.

1. MENU > Custom Settings > f. Check **f9 Custom AF-ON function** comes after
   f7 Reverse indicators and shows OFF. Press OK three times: AF-C, the
   center-point frame, OFF. The code shows "*f9" when not OFF. Expected (see
   Known limits): right after each OK, f7's row turns a lighter gray and loses
   its "f7" code; it comes back when the cursor moves. Tell me if it does not
   come back.
2. Set f9 to **AF-C** (AF-S to AF-C). Leave f2 AF-ON at its default (AF-ON).
   Photo mode, **AF-S**. Hold AF-ON on a moving subject: the focus mode in the
   display should show AF-C and AF should track. Release: back to AF-S.
   Half-press still focuses in AF-S. Do quick taps too.
3. Movie mode, AF-S: same as step 2 (it should switch to AF-C while held).
4. Set f9 to **center point**. Photo mode, AF-S, Wide-area AF (S). Move the
   focus point away from the center first if the mode allows. Hold AF-ON: the
   display should switch to pinpoint with the point in the center. While
   holding, push the multi-selector or sub-selector: the point should snap
   back to the center. Release: Wide-area AF (S) again.
5. Same in AF-C with dynamic-area or auto-area: while held it should be
   single-point at the center; on release the earlier mode comes back.
6. Set f2 AF-ON to something else (for example AE/AF lock), then hold AF-ON:
   f9 must do nothing. Put f2 back.
7. Power off and on: f9 keeps its value. Delete `Z7AFO.DAT` on a computer:
   f9 starts OFF.

Tell me if the switch shows late or only after a half-press, if a quick tap
ever leaves the camera in AF-C or pinpoint, if the earlier focus point is not
where it was after release, or if anything acts in a menu or in playback.

## Not verified

- Nothing has run on the camera. The QEMU walk shows the menu only; AF-ON
  presses were checked offline (unicorn), not in QEMU.
- The movie g2 role value 8 is assumed to mean AF-ON, as f2's does (the RAM
  role table names g2 for the same switch; WonderLantern checks the same).
- Each AF-area mode keeping its own point (so the old point comes back on
  release) is read statically from Nikon's point table (`0xA2367DDC`, indexed
  by area mode), as WonderLantern relies on. Not seen on the camera.
- Nikon's center command runs from the input task, not the shooting task as in
  WonderLantern. It only builds and posts a request, but this is untested.
- If the camera is already in pinpoint (AF-S) or single point (AF-C), center
  point moves the point to the center and leaves it there after release (as
  WonderLantern does).
- Touch AF moves the point without changing a switch word, so a touch while
  holding is not snapped back.

## Known limits

- **f7's code blinks out after OK on f9.** Right after OK on f9, f7's row is
  drawn a lighter gray (42 instead of 34) without its "f7" code. Moving the
  cursor brings it back. Cause: Nikon's group lookup needs a real group-f
  control id from its code table, and all of them belong to listed rows. So f9
  shares f7's id (`0x1979`), as a14 shares a13's and d9 shares d8's. Nikon
  draws its OK "pressed" look on the first row with the current id, which is
  f7. Found in QEMU. Tried and ruled out: f7's widget color and its second
  color word (the widget ends up identical in style to f6's and still draws
  that way), a dirty mark on f7, and skipping either of the two refresh calls.
  d9 never shows it, because Nikon scrolls group d by page and d9 starts a
  page, so d8 is never on screen with it. a13 is hidden in the QEMU state, so
  a14 could not be compared. Only the look is affected; the value is set.
- As for a14 and d9: My Menu and Recent settings can't list f9, and Reset
  custom settings leaves it alone.
- **Merges.** An f8 row (the Auto ISO port) goes between f7 and f9 when the two
  are merged, and an a15 or d13 row sits above f9: each moves `AFO_INDEX`
  (`starlight_menu.h`) down one. The f10 sub-selector port already counts f9 in
  its own index.

## Owner choices

- **Lock style.** The point snaps back (it may move for a frame). The
  alternative is no lock: the point stays where the user moves it until release.
- **Values.** Nikon images (AF-C and the center frame) instead of
  WonderLantern's "--" for both. "--" would hide which one is chosen.
- **Row merges.** Label slot 53 is claimed for f9 in the shared notes. Slot 50
  is already the RAW movie row, so the a15 claim of slot 50 collides.

## Credit

WonderLantern/wonder-lantern-z7 (MIT), commit `2f61604`: the feature, its three
choices, the AF-ON role check, the center command and the area restore. The
module-side input route, the snap-back lock and the original-Z7 bindings here
are independent work.
