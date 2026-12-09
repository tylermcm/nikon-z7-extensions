# Focal length display (Custom Setting d13)

December 8, 2026. Port of WonderLantern's Custom Setting d12. Built and
checked offline and in QEMU; **not run on the camera yet.**

| | |
| --- | --- |
| Build | `--focal-display`, `.private/builds/20261208-wl-focal-display-01/module-final/` |
| Module | 111,240 bytes, SHA-256 `e993ad64e838418e632abc6b2dc398b5aca975c604ff0231d4f6827e5308eae2` |
| Base | `--raw-menu` (`0e088948`, RAW movie recording row). Nothing else changes. |
| Source | `focal_display_menu.h`, `lcd_focal_display_checkpoint.c`; small marked edits in `starlight_menu.h`, `display_focal_policy.h`, `display_persistence_policy.h`, `combined_display.c` |
| Setting | `Z7FLD.DAT` on the card |
| Audit | `tools/audit_z7_focal_display.py` |
| Credit | [WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7) (MIT), commit `2f61604` |

## What it adds

A new Custom Setting, **d13 Focal length display**, in group d after d12
View all in continuous mode. Three values, default OFF:

| Value in the list | Meaning | Rear-LCD photo pages that show the readout |
| --- | --- | --- |
| OFF | Off | none |
| ON (Nikon's ON image) | Always display | Nikon's four live-view DISP pages (0 to 3) |
| Full | Detailed view only | the detailed page (0, all indicators on) |

OK on the row steps OFF, Always display, Detailed view only, OFF. The
information display page (no live view) never shows it.

The readout is the focal length of the attached CPU lens, live, as Nikon
reports it: `24mm`, `24.5mm`, 1 mm to 4000 mm. Zoom lenses, power-zoom (PZ)
lenses and primes all report through the same lens property. With no lens,
a non-CPU lens, or a value outside 1 to 4000 mm, nothing is shown (no stale
value).

If **h Display settings** presets are ON, the preset's own Focal switch
decides on which pages it shows, as before; d13 OFF still hides it.

Scope matches WonderLantern's: rear LCD, landscape, photo live view. The
EVF, portrait orientation and movie mode stay as Nikon draws them; see
[EVF and portrait](#evf-and-portrait).

### Why d13 and not d12

Our Custom Settings list already has d9 Starlight view (photo Lv), so
Nikon's d9 to d11 are shown as d10 to d12 and d12 is View all in
continuous mode. The new row goes right after it, as d13. WonderLantern
has no d9 there, so the same setting is d12 on their build.

### Words in the list

Always display uses Nikon's own ON image. Detailed view only has no Nikon
image, so the row shows the text **Full** (the page with the full set of
indicators). Measured in the camera font with
`tools/measure_z7_menu_value_width.py`'s ink rule: Full is 70 px wide, inside
Card's 75 px (615 to 684 against 615 to 689 on the 720x480 frame). Info is
1 px too wide; Dtl fits but reads badly.

## How it works

WonderLantern patches Nikon's own focal-length element (shooting widget 50)
in the body firmware. Our modules don't change the body, so this port
reuses the focal readout we already had (`Z7_FOCAL_OVERLAY_PROBE`, see
`FOCAL_LENGTH_RESEARCH.md`): one module-owned Nikon text object (pool slot
1198, label slot 298) in Nikon's rear-LCD element list, drawn by the
module's painter in its own window (110,194 to 220,218, Nikon's focal
element row). d13 only decides when it is visible:

- Every GUI update, at most every 100 ms, the module reads lens type
  (property 0x1C14, types 1 and 3) and focal length (0x1C01, tenths of mm)
  directly, and shows or hides the object.
- The page check uses Nikon's DISP page byte and only acts once Nikon's
  photo-LCD DISP property (0x2F15) agrees with it, so a page change in
  flight never shows the readout on the wrong page.
- The painter re-checks the live lens value and the d13 gate in memory
  only (no property calls) before drawing, so it never draws a value that
  changed since sampling.
- Menus open, EVF, portrait, movie mode, a busy shooting state (Nikon's
  state byte at 0xA201D4D0 nonzero, as in the original readout), another
  module's GUI key hook, or the d13 row not published: hidden.

One fix to the old readout gate, under the d13 flag only: it required
Nikon's own GUI key callback (0x1030DA57) in the word at 0xA1829B0C. Every
build since the pixel-shift Nikon menu puts `z7_pn_gui_key` there, a
pass-through to the same callback (`pixel_nikon_input.h`), so in this line
the readout could never show. d13 accepts either. The histogram presets
and the information-page transition still have the old check (not
changed here: builds without the flag stay byte-identical).

The row lives in Starlight's copy of Nikon's Custom Settings list (now 54
rows). It copies d12 View all's record, uses label slot 55 for its name and
slot 56 for the Full text, Nikon's d13 code images, and the d9 event list
with OK calling the module. There is no spare Nikon page object for a
choice page, so OK cycles the value like a14 and d9.

OK on a Custom Settings row first gets Nikon's pressed look for 50 ms
(0x10405A92, run by the list dispatcher just before the row's handler):
new colors for the label, value and code of the row that the focused row's
control id finds. Nikon never undoes it in this list, because a normal row
opens its page and the list is built again. d13 has View all's id, so the
look went to d12 and stayed there: d12's code drew blank until the menu was
left (seen in QEMU, traced with a write watchpoint). The module now keeps
d12's widget colors as the list paints and puts them back each time OK on
d13 has run.

At load the module checks that Nikon's d12 (0x19CD) and e1 (0x1904) records
are where C 3.80 has them and that label slots 55 and 56 are free. If not,
d13 is not added and the readout stays off.

The value is saved in `A:\Z7FLD.DAT` (16 bytes: magic, version 1, value,
check) by the module worker, after the value has been stable for two
quiet ticks. A missing or damaged file means OFF.

## EVF and portrait

Not cheap, so not added. Nikon's focal element has three scenes with
different rectangles, fonts and paint arguments (rear LCD 40,194..107,218,
portrait 62,292..129,316, EVF 284,16..360,40 with font 109 and paint
argument 0x2F6) and is a member of three element lists. Our object is in
the rear-LCD list only. The EVF would need membership in list A201E544,
its own placement and font, and Nikon's EVF DISP property (0x2F16), whose
pages differ from the rear LCD's. The display-settings base, histogram and
battery gates this readout shares are rear-LCD only. Portrait needs a
rotation we have not validated (`FOCAL_LENGTH_RESEARCH.md`: snapshot
orientation does not change the text wrapper's selection; rotated pixels
are not validated). WonderLantern's d12 is rear-LCD only too.

## Checks

All in `.private/builds/20261208-wl-focal-display-01/`.

- **Build:** `--focal-display` builds reproducibly (`module-final/`).
  Builds without the flag are byte-identical: `--raw-menu` stays
  `0e088948…`, `--grid-persistence` stays `f848e62d…`, and the a14 trap
  profile stays `61a71da4…`. Rebuilt after every change to shared files.
- **Offline audit** (`tools/audit_z7_focal_display.py`, unicorn, module
  host `20261204-trap-dry-host-01`): **108/108** (`checks/audit-try5.json`).
  It covers the published row and record, the d9 event copy with OK
  stepping OFF > Always > Full > OFF, every DISP page for each value,
  presets ON and OFF, lens types 1 and 3 shown and 0, 2, 4 and 255 hidden,
  value 0, below 1 mm or above 4000 mm, the lens or value changing while
  shown or between sampling and painting, a page change in flight, text
  format (24mm, 1.5mm, 199.9mm, 4000mm),
  menus, EVF, portrait, movie, busy shooting state, a foreign GUI key hook,
  `Z7FLD.DAT` (missing, damaged, saved after two quiet ticks), and the
  Starlight file left alone.
- **Unit tests:** `tests.test_native_modules`, `tests.test_z7_module_budget`
  and `tests.test_scoped_gates`, 24 OK. Budget check against the
  `--raw-menu` base: passed, +2,432 B file and +3,328 B memory. The
  fixture-heap margin is negative for the base too.
- **Value widths:** Full 70 px against Card's 75 px (measured).
- **QEMU** (UI probe with the same d13 and readout code, lens values
  written into memory, real key presses): **43 of 44** walk checks pass (`qemu-03/`,
  30 screenshots). The d13 row and its three values (`d13-row-OFF`,
  `-Always`, `-Detailed`, `-OFF-again`), with every code above d13
  pixel-identical to the frame before the first OK (d12 included). The
  readout `24.5mm` on DISP pages 0 to 3 for Always display
  (`always-page0..3`) and on page 0 only for Full (`detailed-page0..4`),
  with every other pixel matching OFF except Nikon's blinking ISO AUTO
  label. Lens cases: 70 mm and a type 3 lens at 1.5 mm show; no lens, 0 and
  too long are hidden; back to 24.5 mm shows. Final OFF: hidden. The one
  miss, `always-page4-hidden`, checks the object's own visibility flag on
  the information page: Nikon doesn't run the shooting-display update or
  draw that element list there, so the flag keeps its page 3 value while
  nothing is drawn (`always-page4-pixels-match-off` passes, and the painter
  refuses page 4 if it is ever called). A separate menu-only run with
  memory dumps (`qemu-dbg-03/`) shows d12's colors back to Nikon's after
  each OK (3 widgets put back per press), and `qemu-label-01/` shows the
  same after leaving the list and coming back with the cursor on d12
  (Nikon doesn't change these colors for the focused row).

## Camera test

Not staged. When the owner stages it:

1. Copy `Z7APP.BIN` to the card the usual way (no format needed). Power on
   with a CPU zoom lens.
2. MENU > Custom Setting menu > d. Check d9 Starlight view, d10 to d12
   (Framing grid, Peaking, View all) and **d13 Focal length display = OFF**,
   then e1 as before.
3. OK on d13: **ON**. Leave the menu. Photo mode, rear LCD, landscape.
   Press DISP through every page: the focal length shows on the four live
   view pages, not on the information display page.
4. Zoom slowly end to end: the number follows (within about 0.1 s), with
   tenths where the lens reports them. Note any flicker, or any overlap
   with Nikon's indicators. Half-press the shutter: the readout may hide
   while Nikon's shooting state is busy (same rule as the old readout);
   note whether it does and whether that bothers you.
5. MENU > d13, OK: **Full**. Only the detailed page (all indicators) shows
   it now.
6. Remove the lens: the readout goes away at once. Mount a non-CPU lens
   (manual lens on FTZ, if available): nothing shown.
7. Look into the EVF, turn the camera to portrait, switch to movie: no
   readout (expected).
8. Power off and on: d13 is still Full. Set it OFF, power cycle: OFF.
9. Optional: with h Display settings presets ON, the preset's Focal switch
   controls it; d13 OFF hides it.
10. If you have a PZ lens, repeat step 4 with power zoom.

Photos of each DISP page with the readout help; `Z7FLD.DAT` on the card
should be 16 bytes.

## Known limits

- My Menu and Recent settings show the codes of the old numbering, as with
  d9.
- Reset custom settings doesn't reset d13.
- d13 has no help text.
- Detailed view only shows as the text Full, not as a Nikon image.
- OK on d13 still lets Nikon's 50 ms pressed look flash on d12's code before
  the module puts it back.
- Found while testing, not changed here: the same pressed look stays on d8
  after OK on d9 Starlight view, and on a13 after OK on a14 Trap focus,
  until the menu is left (QEMU memory dump: d8's code and value widgets
  keep Nikon's pressed colors). The fix above would apply to them too.
- Rear LCD, landscape, photo mode only (see above).

## Credit

Port of WonderLantern's Custom Setting d12, from
[WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7)
(MIT), commit `2f61604`:

- [`src/z7_extensions/features/focal_length_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/focal_length_z7.py):
  the readout, its pages (Always: every live-view page; Detailed: page 0),
  the 1 to 4000 mm range and the mm text format
- [`src/z7_extensions/features/focal_length_menu_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/focal_length_menu_z7.py):
  the setting's three values
- [`docs/SIDELOADING.md`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/docs/SIDELOADING.md):
  d12 controls where the rear-LCD focal readout shows

Their Always display also covers their own added horizon page (DISP 5),
which our build doesn't have.
