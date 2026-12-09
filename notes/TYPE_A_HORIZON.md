# Type A horizon and compact histogram (WonderLantern port)

December 8, 2026. Original Nikon Z7 C 3.80, card module only (issue #13). Display
only. No body firmware (EG/MAIN) change and no host change.

| | |
| --- | --- |
| Build | `--type-a-horizon --compact-histogram --settings-row-style` (either style alone also works; both imply `--raw-menu`; the row style is [its own flag](SETTINGS_ROW_STYLE.md)) |
| Output | `.private/builds/20261208-wl-horizon-histogram-05` |
| Module | 114,184 bytes, SHA-256 `6cbb2fbae1f72891294bb45b28cc040f4d659040b867af7cd19de42382e43d4a` |
| Without the row style | `--type-a-horizon --compact-histogram`: build 04, 114,568 bytes, `bc05efae6fb1ba2e154a6a86ee61d46961f26dedad96117f02e6d88c4e5c6c6d` |
| Source | `plugins/type_a_horizon.h`, `plugins/compact_histogram.h`, `plugins/display_styles.h`, `plugins/lcd_display_styles_checkpoint.c` |
| Base | The RAW movie menu build `0e088948`. Built without the two flags, every profile is byte-identical. |
| Host | Installed API44 host, unchanged |
| Upstream | [WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7) (MIT), commit `2f61604` |

## What it does

Two new rows on each Display settings preset page, after Virtual horizon:

| Row | Z7 (default) | Z8 |
| --- | --- | --- |
| Horizon (all pages) | Nikon's round dial | WonderLantern's Type A level (the Z8 C 3.12 look) on the photo LCD and EVF |
| Histogram (all pages) | Nikon's histogram | WonderLantern's compact histogram (Z8 layout) on the photo LCD |

The value applies to every preset page. OK (or right) toggles it. Z7 means
Nikon's own style, which is the default and what a missing or damaged file
gives. "Nikon", "Type A" and "Compact" are 95 to 100 px wide; the row value must
fit inside "Card" (75 px), so the values are Z7 and Z8 (36 px, measured with
`tools/measure_z7_menu_value_width.py`). The labels are short enough that the
highlighted (wider) row text ends before the value cell: build 03 used "Horizon
style (all pages)" and "Histogram style (all pages)", whose highlighted label
ran to within 2 px of the value cell.

The choice is saved in `A:\Z7DSTY.DAT` (16 bytes: magic, version, style bits,
check word), two quiet worker ticks after the last change, never through
Z7MENU.DAT.

**Type A horizon.** On Nikon's virtual-horizon DISP page (page 3), in photo live
view, on the rear LCD (720 x 480) or the EVF (1280 x 960): a long roll line
across the frame, pitch marks, fixed center guides and a reference mark, green
when exactly level, white otherwise. It hides when the camera points nearly
straight up or down (55 degrees from level, with a 5 degree latch so it does not
flicker at the edge), the way the Z8 does. External (HDMI) output and movie
keep Nikon's dial. The geometry and inks are WonderLantern's, unchanged.

**Compact histogram.** On Nikon's histogram, rear LCD only: the frame moves
from 200 x 101 at 475,269 to 162 x 82 at 466,254 (Z8 compact photo layout), 80
two-pixel columns over a black 80 percent background (palette 0x2ED), three
guides and the frame in 0x2D3. Nikon's sampling, scale, visibility and DISP
rules are unchanged. EVF and external output keep Nikon's chart. It shows only
where Nikon's own histogram shows (its DISP page with Custom pages off); a
Display settings custom page never shows the native histogram, so the style has
nothing to change there.

## Why WonderLantern's card version lagged

WonderLantern v2.0 (`10e2142`) ran the new horizon from the card; v2.1 moved it
back into the body firmware "to fix the lag". Two things made v2.0 slow, both
measured here:

1. **Every paint scanned the whole canvas.** With no record of what it drew,
   `paint_horizon` erased the old level by reading all 345,600 LCD pixels and
   then drew the new one, on every paint, even when nothing moved. Its clear
   did the same scan again. The GUI canvas is in an uncached range
   (CPU 0x39F5F200, flag 0 in the cache-range table at 0xA29DBF18), so each of
   those reads goes to DRAM.
2. **Its code ran uncached.** The card code lived at 0xA9700000, which the
   cache-range table maps uncached (QEMU: `0x101E3E2A(0xA9700000)` = 0), so
   every instruction fetch of that scan loop also went to DRAM. Our module
   image (0xA2C01B00 in QEMU) is cached.

v2.1 kept the full scan on the LCD (it added a history only for the EVF) and
fixed the speed by running from the cached body firmware.

## How this port avoids it

- **Redraw only on attitude change.** The painter rounds roll and pitch to whole
  degrees as WonderLantern does. If they equal the level already on this
  canvas, it only checks that the strokes are still there (a read of the
  stroke pixels) and returns without drawing or publishing.
- **Erase from history, not by scanning.** Each canvas (LCD, EVF) has a record
  of the level drawn on it; the old level is erased by redrawing its strokes
  with the erase rule, touching only the pixels it owns. The one full scan is a
  fallback for a history slot reused across canvases; the audit checks it never
  happens on the attitude walk.
- **Nikon's draw and publish path.** The painter sits in the paint slot (+0x4C)
  of Nikon's horizon controller, so Nikon's GUI task calls it at Nikon's paint
  rate, under Nikon's graphics lock, with Nikon's SYNC (0x103FA746) and PUBLISH
  (0x103FCB46). No timer, task or extra repaint is added.
- **Cached code.** The module runs from its heap image, which is cached.
- **Nikon's dial is removed with Nikon's own clear.** Before each redraw (never
  on an unchanged attitude) the painter calls Nikon's horizon clear
  0x10465C34, which returns Nikon's dial square to transparent and publishes,
  exactly as Nikon's painter does at its start.

Nikon's layout 0x102F57AE puts its own painter back into the slot every time
the attitude changes (the display controller calls it through 0x1036DD72). The
module's before-paint hook, at the start of every paint pass and under the
graphics lock, puts Type A back before the controller is painted.

**Race measured in QEMU** (build 02, `qemu-race-01`, breakpoints on the paint
pass 0x103FCC44, the snapshot update 0x1036DD72, the layout's store of Nikon's
painter, Nikon's painter 0x104663A2 and ours): over 24 attitude changes, Nikon's
layout put its painter back 24 times, our painter ran 24 times and Nikon's
painter ran 0 times. All four points ran on the same task (same CPU, same stack
near 0xA4E14000), always in the order snapshot update, layout store, paint
pass (our before-paint swaps Type A back), our painter. Nikon's attitude
update and its paint pass are one task, so nothing can paint between the
layout's store and our swap.

## Cost per paint

Two measurements: what one paint costs, and how often Nikon asks for one.

**Per paint, offline** (`tools/audit_z7_type_a_horizon.py`, build 04, audit-04).
The audit runs on stock C 3.80 code in Unicorn, on an identical 720 x 480 HUD
canvas for each renderer: ours, WonderLantern v2.1 (`2f61604`) and their v2.0
card renderer (`10e2142`). It counts executed instructions and reads of the
uncached GUI canvas. Ours and v2.1 drew identical pixels at every step.

| LCD step | Ours: instructions | Ours: canvas reads | v2.1: instructions | v2.1: canvas reads | v2.0: instructions | v2.0: canvas reads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| level | 609,087 | 4,352 | 5,027,378 | 349,952 | 4,975,015 | 349,952 |
| roll 10, pitch 5 | 1,275,646 | 8,760 | 5,028,484 | 350,008 | 4,976,959 | 350,008 |
| same attitude again | 599,207 (no publish) | 4,408 | 5,027,972 | 350,008 | 4,976,447 | 350,008 |
| roll 45, pitch 20 | 1,283,067 | 8,064 | 5,034,102 | 349,256 | 4,966,841 | 349,256 |
| roll 330, pitch -10 | 1,286,418 | 8,564 | 5,036,839 | 350,508 | 4,978,270 | 350,508 |
| pitch 65 (hides) | 660,673 | 4,378 | 4,489,541 | 345,600 | 4,489,477 | 345,600 |
| pitch 58, still hidden | 289 | 0 | 4,490,509 | 345,600 | 4,490,445 | 345,600 |

A redraw costs 4 to 8 times fewer instructions and 40 to 80 times fewer reads
of the uncached canvas than v2.0. Our code also runs cached, so each
instruction fetch is cheap, while v2.0 fetched every instruction from DRAM.
While the level stays hidden, a paint returns after 289 instructions; v2.0 still
scanned the whole canvas.

On the EVF (1280 x 960) ours and v2.1 read the same number of canvas pixels
per redraw (7,700 to 16,300; both keep a history there), and ours reads half
as many when the attitude has not changed. The instruction counter did not
work on the EVF path in this audit (it reported about 25 instructions for a
full redraw), so EVF instruction counts are not given.

The compact histogram paint costs 25,214 instructions (81 rectangle fills,
Nikon's own fill routine).

**How often, in QEMU** (build 04, `qemu-live-01`). With the camera held still
for 12.8 s of emulated live view, Nikon called our painter 0 times: no paint,
no draw. A sub-degree attitude change also produced 0 draws. Nikon repaints
the horizon only when its attitude snapshot changes, so the cost above is paid
once per visible change of whole degrees, and nothing while the camera is
still.

The race measurement (above) found that Nikon's painter never ran with Type A
selected (0 of 24 changes). Nikon's dial is therefore not drawn and then
overdrawn: each change draws once, through Nikon's clear and our strokes.

## Checks run

| Check | Result |
| --- | --- |
| Offline audit, `tools/audit_z7_type_a_horizon.py`, build 04 (audit-04) | **53/53 passed**, 591 s |
| Offline audit, build 05 (audit-05d) | **54/54 passed**, 384 s. Includes `menu-page-in-nikon-row-font`. Runs 05 to 05c failed on gaps in the audit itself under the row font (GUI font table not set up by the fixture; labels read only at registration), fixed in the audit, not the module |
| QEMU live, build 04 (`qemu-live-01`) | 14/15. The failure is the histogram page search, which QEMU cannot pass (see below) |
| QEMU menu, build 05 (`qemu-menu-01`, `qemu-menu-03`) | 6/6 each |
| QEMU race, build 02 (`qemu-race-01`) | 2/2; Nikon's painter ran 0 times in 24 attitude changes |
| Unit tests (`tests.test_native_modules`, `tests.test_z7_module_budget`) | 19 OK |
| Module budget (`tools/check_z7_module_budget.py`) | passed: +5,568 B memory over the `--raw-menu` baseline (build 05) |
| Byte identity without the flags | `--raw-menu` `0e088948`, `--histogram-presets` `f97ba8b4`, and `--type-a-horizon --compact-histogram` without `--settings-row-style` `bc05efae`, all unchanged |

The audit runs both features on stock C 3.80 code (Unicorn) against
WonderLantern's own v2.1 renderer. The horizon covers 15 attitudes on LCD and
EVF, pixel-identical to WonderLantern's at every step. It also covers: HUD
pixels untouched; Nikon's dial cleared before each redraw and only then; no
full-canvas scan; strokes wiped by another layer redrawn; nothing drawn off
the horizon page; Nikon's dial kept for external output, movie and foreign
widgets; stock painter restored with the Nikon style; no install on a
fingerprint mismatch. The histogram checks cover: the RAM rectangle switched
only after Nikon's own hide; fills equal WonderLantern's layout; frame and
guides only at scale 0; Nikon's hide used when hidden; the EVF keeps Nikon's
chart; Nikon's painter never replaced in the default style; a fingerprint
mismatch changes nothing. The menu checks cover the rows and their Z7
defaults, toggling, the saved `Z7DSTY.DAT` record, no rewrite of an unchanged
value, and damaged, short or missing files loading as Z7.

## QEMU screenshots

Build 04 `qemu-live-01` (horizon; the horizon code is the same in build 05),
build 05 `qemu-menu-01` and `qemu-menu-03` (settings), all under
`.private/builds/20261208-wl-horizon-histogram-0N/`. Each `h-evf-*` shot also
has a `-layer-1280x960.png`, because QEMU's screen shows the LCD output only.

| What | Files |
| --- | --- |
| Nikon's dial, LCD | `h-lcd-00-nikon-level.png`, `h-lcd-01-nikon-roll10-pitch5.png` |
| Type A, LCD | `h-lcd-02-typea-level.png`, `-03-typea-roll10-pitch5`, `-04-typea-roll45-pitch20`, `-05-typea-roll330-pitch-10`, `-06-typea-roll-1.4`, `-07-typea-pitch57` |
| Straight up and down, LCD (hidden) | `h-lcd-08-typea-straight-up.png`, `h-lcd-09-typea-straight-down.png`, back at pitch 50: `h-lcd-10-typea-pitch50-back.png` |
| Nikon's style restored, LCD | `h-lcd-12-nikon-restored.png` |
| EVF | `h-evf-00-nikon-roll10-pitch5`, `h-evf-01-typea-level`, `-02-…roll10-pitch5`, `-03-…roll45-pitch20`, `-04-…roll330-pitch-10`, `-05-…straight-up`, `-06-nikon-restored` (`-layer-1280x960.png`) |
| Settings rows (build 05) | `m-00-custom-settings-h-row`, `m-00b-display-settings-root`, `m-01-preset-page-z7`, `m-02-horizon-z8`, `m-03-both-z8`, `m-04-horizon-back-z7`, `m-05-extras` |
| Compact histogram | `g-lcd-compact-histogram-offline-render.png` in the build 05 folder: an **offline render**, not QEMU |

**The histogram in QEMU.** The emulator never builds Nikon's histogram
(`notes/Z7_DISPLAY_MODULE_RESEARCH.md`): its statistics service waits for a
driver state QEMU never reaches. With the shooting context supplied, Nikon's
histogram control turns visible on DISP page 2 (`qemu-histogram-01`, build 05),
but the histogram widget is never created, so neither Nikon's chart nor the
compact one is painted. The offline render draws the layout the audit proves
equal to the module's fills (`g-fills-equal-wonderlantern-layout`), with
smooth stand-in bins, over a QEMU LCD frame, and outlines Nikon's stock bounds
in yellow. The real chart's look is a camera-test item.

## Camera test

Stage the module from `.private/builds/20261208-wl-horizon-histogram-05` only
after the owner has looked at the QEMU screenshots. The test needs about ten
minutes.

1. **Defaults.** Turn the camera on. MENU > Custom Settings > h Display settings
   > Standard (or any preset). The two new rows read "Horizon (all pages) Z7" and
   "Histogram (all pages) Z7". In live view, DISP to the virtual
   horizon and to the histogram: both look exactly like before.
2. **Type A on the LCD.** Set Horizon (all pages) to Z8. Leave the menu. DISP to the
   virtual horizon page. Nikon's round dial is gone; the Type A level is there.
   Hold the camera level: the roll line turns green.
3. **Lag.** Tilt and roll the camera slowly, then quickly, then hold still. The
   level should follow at least as smoothly as Nikon's dial did, with no
   stutter of live view or the shooting information. Compare against step 1 if
   unsure (set Z7 again).
4. **Straight up and down.** Point the camera at the ceiling, then the floor:
   the level disappears near vertical and comes back when you return toward
   level. At the edge it must not flicker on and off.
5. **Leftovers.** While Type A shows, press DISP through all pages and back, open
   and close MENU, play back an image and return. No piece of Nikon's dial and
   no stray green or white line may remain on any other page, and on the
   horizon page only the Type A level shows (no dial under it).
6. **EVF.** Look through the viewfinder, DISP to its virtual horizon page and
   repeat steps 2 to 5 briefly. The level is centered in the EVF image.
7. **Back to Nikon's.** Set Horizon (all pages) to Z7. Nikon's dial returns on the
   horizon page and the Type A level is gone (LCD and EVF).
8. **Compact histogram.** Set Histogram (all pages) to Z8 (Custom pages off). DISP to
   Nikon's histogram page: a smaller histogram, lower right, black background,
   three thin guides. It moves with the scene. Set Z7: Nikon's larger chart
   returns in its old place, with nothing left of the compact one.
9. **Movie and HDMI.** Switch to movie: Nikon's horizon and histogram. If you
   use HDMI, the external output keeps Nikon's dial.
10. **Saved.** Set both to Z8, wait two seconds, turn the camera off and on: both
    still Z8. Set both back to Z7 if that is how you want to keep it.

Report: smoothness in step 3 compared with Nikon's dial, any leftover in step
5, and the histogram look in step 8.

## Owner choices

1. **Value names Z7/Z8.** "Nikon", "Type A" and "Compact" are wider than
   "Card" (95 to 100 px). Z7 and Z8 fit (36 px). Other names that fit:
   "Std"/"Z8", "Nkn"/"Z8".
2. **Placement.** The rows are on every preset page, after Virtual horizon,
   and each applies to all pages ("all pages" in the label). The alternative is
   one pair of rows on the Display page. Tell me if you prefer that.
3. **The compact histogram applies only to Nikon's own histogram page**
   (Custom pages OFF), on the LCD. A custom page never shows Nikon's histogram.
   The EVF keeps Nikon's chart; WonderLantern's EVF layout is not ported.
4. **The row-style flag** (`--settings-row-style`) changes the look of every
   Display settings page, so it is separate from the two styles. Build 05 has
   all three. Keep them together in the combined build?
5. **Camera check before any release.** None of this has run on the camera.
   The QEMU and offline results cover drawing, cost and menus. Smoothness,
   leftovers and the real histogram can only be judged on the camera.

## Credits

The Type A level (geometry, inks, the straight-up/down rule) and the compact
histogram layout are ported from
[WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7)
(MIT), commit [`2f61604`](https://github.com/WonderLantern/wonder-lantern-z7/tree/2f61604fccf77598248c55c9d4c5424b7e6befc3):

- [`src/z7_extensions/features/display_type_a_z7.c`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604fccf77598248c55c9d4c5424b7e6befc3/src/z7_extensions/features/display_type_a_z7.c)
  (level drawing, ported nearly verbatim into `type_a_horizon.h`)
- [`src/z7_extensions/features/liveview_dual.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604fccf77598248c55c9d4c5424b7e6befc3/src/z7_extensions/features/liveview_dual.py)
  (`install_monitor_layout`, the compact histogram layout, re-implemented in `compact_histogram.h`)

The lag comparison also builds their v2.0 card renderer from commit
[`10e2142`](https://github.com/WonderLantern/wonder-lantern-z7/blob/10e2142b7f3550d84a43355ae792fa9bfcb2e01b/src/z7_extensions/features/display_type_a_z7.c).
What is new here is the card-module delivery: the paint-slot swap, the
per-canvas history, verify-and-skip, Nikon's dial clear, the menu rows and the
saved file.
