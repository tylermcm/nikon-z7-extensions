# Native menu placement for the module's settings (decided 2026-12-08)

The owner's rule: every setting sits where Nikon
puts the same setting on its newer Z bodies (Z8, Z9, Zf, Z6III). Where no Nikon body has it, it goes where
Nikon logically would. Nothing is a child of an unrelated page. This retires the module's own Custom
Settings group **h Display settings** and its **Extras** page.

Status: **built and QEMU-checked, not staged, not camera-tested** (`--wonderlantern`, module
57264e90, branch `claude/native-menu-placement` from `4ead213`). Decisions 1-6 are in; decision 7 (f2
roles) is researched and half-written on `claude/f2-af-area-roles-wip`, not in this build. See "What
the build does" for what is in it, "Choices made for the owner" for calls taken without asking, and
"Still open" for the rest.

## Decisions

| # | Question | Owner's choice |
|---|---|---|
| 1 | Shooting information: Nikon's two boxes or our eight items | **Keep our eight items**, as a check list inside each Display |
| 2 | Page names | **Nikon's: Display 1 to Display 4**, plus Display 5 (information display) |
| 3 | Custom pages master switch | **No switch.** Displays 1-4 default to the Z7's own four stock screens, so an untouched camera looks stock |
| 4 | Reset preset row | **Drop it**; Nikon's "Reset custom settings" resets our items too |
| 5 | Horizon value names | **Type A** (the WonderLantern/Z8 look) and **Type B** (the Z7's own horizon) |
| 6 | Shutter sound | **Its own Setup menu row** right after Beep options; Nikon's beep page untouched |
| 7 | AF-area buttons | **Inside Nikon's f2** as the roles "AF-area mode" and "AF-area mode + AF-ON" |

## Where each setting goes

Group d on our list ends at d12 (Starlight view took d9). New d items follow in Nikon's order. On the
Z8 that order is d16 Grid type, d17 Virtual horizon type, then d19 Custom monitor shooting display.
Final numbers depend on merge order (the focal-length port claims d13).

| Today (h Display settings / Extras) | Native place | Nikon basis |
|---|---|---|
| Horizon (all pages) | d: **Virtual horizon type**, Type A / Type B | Z8 d17, Z9 d17, Zf d16, Z6III d18 |
| Histogram (all pages) | d: **Histogram size**, next to it (values to measure) | No stills option on any body; the movie "Brightness information display" has Large/Standard |
| Photo highlights (pattern, threshold) | d: **Highlight display**, choices as the Z7's own movie g6 | No stills zebra on any Z body; g6 is the Z7's model |
| Battery percentage | d item next to these | No Nikon setting; Setup > Battery info shows the % only there |
| Custom pages + Standard/Minimal/Composition/Exposure | d: **Custom monitor shooting display** with Display 1-4 | Z8 d19, Zf d17, Z6III d20, Z50II d19 |
| Page enabled | Each Display's check mark (Display 1 cannot be unchecked) | Same on every body |
| Information display (fifth page) | **Display 5**, check only | Nikon's Display 5 is the fixed information screen |
| Framing grid / Histogram / Virtual horizon (per page) | Check boxes inside each Display | Same names as Nikon |
| Shooting information (eight items) | Check list inside each Display (decision 1) | Nikon has only Basic and Detailed shooting info |
| Reset preset | Removed; Reset custom settings covers it (decision 4) | Nikon has no per-Display reset |
| Shutter volume, Shutter sound | Setup: **Shutter sound** after Beep options, with Volume and Type inside | Z8/Z9/Z6III/Zf Setup > Camera sounds |
| Pixel shift | Removed from Extras; stays in the Photo shooting menu after Focus shift | Z8: Focus shift, Pixel shift, Auto capture |
| Version | A module line on Setup > **Firmware version** | Nikon lists firmware there |
| AF-area buttons | f2 **Custom control assignment** roles (decision 7) | Z8 f2 Custom controls (shooting) |
| Wide-area L size | Photo shooting menu > **AF-area mode**, on the Wide-area (L) choice | Z8 sets C1/C2 sizes inside AF-area mode |
| JPEG pre-capture (shelved) | d3 **Pre-release capture options** after d2, later d items renumbered | Z8 d3, release modes C15-C120 |
| Reacquire | Appended a item after a14/a15 | No Nikon equivalent; nearest is a3 Focus tracking with lock-on |

## The Z7's stock screens (decision 3)

In photo mode the Z7's monitor DISP cycle has four live-view screens plus the information display.
Native pages 0-3 are indicators on, simplified display, histogram and virtual horizon; the information
display comes last. So Display 1-4 default to those four and Display 5 is checked. Implementation
idea: a Display left at its stock default hands the screen to Nikon (the module draws nothing), so an
untouched camera is genuinely stock, not our drawing of it.

## What the build does (`--native-placement`)

`tools/build_z7_lcd_volatile.py --wonderlantern` (the combined build; `--native-placement` is the same)
compiles `z7-native-modules/plugins/lcd_native_placement_checkpoint.c`: every #13 port plus
`Z7_NATIVE_PLACEMENT` and the information-display routing (`Z7_INFORMATION_APP_PROBE`). The first
commit of this line kept the other profiles byte for byte; the later menu fixes (pressed look, code
asterisks) are in shared code, so older profiles such as `--raw-menu` change with them.

Checked in QEMU (probe in `.private/research/20261209-native-placement/probe`):
- part `np5`: every row publishes, Setup > Shutter sound opens its page and returns, Volume steps,
  d14-d16 step, d17 opens its Display and item pages, Reset custom settings puts d14-d17 back;
- part `np6`: a15/d14/d17 asterisks on and off, the a13/d8/f7 pressed look gone after OK on a15, d9,
  f8/f9, Display 5 checks out and back in;
- part `np7`: DISP with Display 1 custom runs Display 1-4, the information display, Display 1; with
  Display 5 unchecked, Display 4 wraps to Display 1.

Offline audits on 57264e90: `audit_z7_type_a_horizon.py` 54/54 (its worker ticks map zero pages
where other workers read camera RAM the fixture lacks: a15 reads its AF slots),
`audit_z7_iso_double_press.py` 127/127 (its row layout now knows d14-d17), `audit_z7_af_on_function.py`
149/149. `audit_z7_wide_af_detect.py` and `audit_z7_subselector_nav.py` stop on files their fixture
does not know; they do the same on the pre-placement combined build 452dcffd (single-feature audits).

- **No h group.** The Custom Settings overview ends at g again, and the Extras page is gone.
- **d14-d17** follow d13 in Starlight's copy of Nikon's list (`plugins/native_display_menu.h`):
  d14 Virtual horizon type, d15 Histogram size, d16 Battery percentage, d17 Custom monitor shooting
  display. OK steps d14-d16; d17 opens the Display page and Back returns to d17. The codes are text
  (C 3.80 has code images up to d13 only), condensed like a15's.
- **Values fit the 75 px column** (measured in QEMU on the real rows, Nikon's row font): d14 shows
  **B** (Type B, the Z7's own, default) or **A** (Type A), since "Type B" is 95 px; d15 shows **Full**
  (the Z7's own size, default) or **Small** (73 px), since "Large" is 77 px and "Normal" about 101 px.
- **d17 page: Display 1-5.** OK checks Display 2-5 in or out of the DISP cycle (Display 1 stays
  checked). Display 5 is Nikon's information display, check only: while some Display is custom the
  module's DISP cycle reaches it through Nikon's own information application (the routing of the
  November information-page trial, `display_information_policy.h`, host information-cycle API). In the
  combined build that route's fingerprint of Nikon's GUI key slot now also accepts the pixel-shift J
  cancel pass-through installed there (before, the route always declined, DISP fell to Nikon's own cycle
  and the module never took it back). If Display 5 cannot start, DISP goes on to the next checked
  Display. QEMU (build np-06): Display 1-4, information display, Display 1; unchecked, Display 4 wraps
  to Display 1 (routing counters; QEMU does not draw Nikon's information display). Right opens a
  Display 1-4's items: Framing grid, Virtual horizon, Histogram, and Shooting
  information (the eight items, on two pages, no Back rows). Values are Nikon's own check boxes
  (0xD5 checked, 0xD6 empty, as in the Z7's Playback display options) and "--" for a row that opens a
  page. OK is event 0x25F and right is 0x239/0x252 (QEMU-checked). OK toggles and saves at once.
- **Setup > Shutter sound** (`plugins/setup_sound_menu.h`): a row after Beep options in a copy of
  Nikon's Setup list (35 rows become 36), "--" in the value column like Beep options. OK or right opens
  the Shutter sound page with Volume and Type; Back returns to the row. Nikon's Beep options page is
  untouched.
- **Changed-setting asterisk.** The text codes show "*" when the value is not the default, as Nikon's
  code images do ("*d13"): a15 when ON, d14 at Type A, d15 at Small, d16 when ON, d17 while a Display
  is custom.
- **Pressed look.** OK on a module row used to leave Nikon's pressed colors on the group's last native
  row (a13, d8, d12, f7), whose control id the module rows share. d13's fix now covers all four
  (`slv_unpress`, `starlight_menu.h`).
- **Reset custom settings** (Custom Settings, Yes) also resets d14-d17: Type B, Full, battery OFF,
  Displays 1-4 stock. The Yes row's copy of its event list runs the module's reset, then Nikon's
  handler unchanged (QEMU trace in `.private/research/20261209-native-placement/reset-slots`).
- **Label slots 201-211.** Nikon writes slots up to 200 only (58-61 and 67 are playback Shooting data,
  so the first draft's 58-67 would have collided); the module's others are 39-57, 230-244, 298, 299.
- **Stock by default, per Display.** Display 1-4 default to the Z7's own four screens (indicators on,
  simplified, histogram, virtual horizon). A Display still at its default is drawn by Nikon: the module
  selects Nikon's page N and draws nothing of its own, so an untouched camera is the stock camera. There
  is no master switch: custom pages are on exactly while some Display differs from its default or is
  unchecked (`z7_lcd_release_filter`). A changed Display with Histogram uses Nikon's histogram page.
- **Old settings.** A journal saved by the h-menu module with custom pages off loads as the stock
  Displays; one with custom pages on keeps its four presets as Display 1-4.
- **If d14-d17 cannot be published** (a list table differs from stock C 3.80), the displays stay Nikon's
  in RAM whatever the files say; nothing is rewritten.

### Still open in this line

- Setup > Shutter sound: My Menu and Recent settings can't list it, Reset all settings leaves it alone,
  and Nikon's saved Setup cursor below Beep options lands one row off if the module is not loaded
  (Nikon clamps an out-of-range row, QEMU-checked).
- Reset custom settings resets d14-d17 only. The module's older Custom Settings rows (a14, a15, d9,
  d13, f8-f10) keep their own values, as before. Setup > Reset all settings also resets Nikon's
  Custom Settings but is not hooked: it leaves every module file (the camera restarts in that handler).
- Display 5's routing was audited offline in November and walked in QEMU now, but never on the camera,
  and QEMU does not draw Nikon's information display, so its look there is unchecked.
- Photo highlights are not in the combined build, so there is no d item for them.
- Decision 6: Nikon's Z6III applies the shutter sound to the electronic shutter only; not checked here.
- **Decision 7, f2 roles: not in this build.** Research done
  (`.private/research/20261209-native-placement/f2-roles/FINDINGS.md`: both roles fit Nikon's own
  lists for Fn1, Fn2, AF-ON and sub-selector center, movie record gets "AF-area mode" only, rows go
  before None, 35/35 QEMU checks on copies). The module code (`af_area_roles.h`,
  `af_area_roles_menu.h`, hooks) is on `claude/f2-af-area-roles-wip` (f869ce3), unbuilt: its writer
  stopped at a file-write prompt nobody could answer. Until it lands, the old AF-area buttons stay
  where they were (precap line only, not in `--wonderlantern`).

### Choices made for the owner

Taken without asking (the owner asked for everything at once); each is easy to change.
- d14 values "B"/"A" (Type B / Type A in full is 95 px, over the 75 px value column); d15 "Full"/"Small".
- Display 5 is check-only (Nikon's information display has no items to choose).
- Reset custom settings resets d14-d17 only; a14, a15, d9, d13, f8-f10 keep theirs.
- The changed-setting mark on the module's text codes is a "*" in front of the code (Nikon's own codes
  are images with a raised "*"); a15, d14 at Type A, d15 at Small, d16 ON, d17 while a Display is
  custom.
- If Display 5 cannot start, DISP goes on to the next checked Display rather than to Nikon's cycle.
- Shared menu code changed, so older profiles (`--raw-menu` c0db055c) build differently than before.

## Sources

Nikon online manuals: [Z8 d19 Custom monitor shooting display](https://onlinemanual.nikonimglib.com/z8/en/csmd_custom_monitor_shooting_display_249.html),
[Zf d17](https://onlinemanual.nikonimglib.com/zf/en/csmd_custom_monitor_shooting_display_229.html),
[Z8 Virtual horizon type](https://onlinemanual.nikonimglib.com/z8/en/csmd_virtual_horizon_type_247.html),
[Z8 Brightness information display](https://onlinemanual.nikonimglib.com/z8/en/csmg_brightness_information_display_292.html),
[Z8 Zebra pattern](https://onlinemanual.nikonimglib.com/z8/en/csmg_zebra_pattern_281.html),
[Z6III Battery info](https://onlinemanual.nikonimglib.com/z6III/en/sum_battery_info_351.html),
[Z8 Camera sounds](https://onlinemanual.nikonimglib.com/z8/en/sum_camera_sounds_339.html),
[Z8 d3 Pre-release capture options](https://onlinemanual.nikonimglib.com/z8/en/csmd_pre-release_capture_options_233.html),
[Z8 f2 Custom controls (shooting)](https://onlinemanual.nikonimglib.com/z8/en/csmf_custom_controls_shooting_261.html),
[Z8 AF-area modes](https://onlinemanual.nikonimglib.com/z8/en/focus_31.html),
[Z8 a3 Focus tracking with lock-on](https://onlinemanual.nikonimglib.com/z8/en/csma_focus_tracking_with_lock-on_206.html),
[Z8 Pixel shift shooting](https://onlinemanual.nikonimglib.com/z8/en/psm_pixel_shift_shooting_156.html),
[Z7 Custom Settings](https://onlinemanual.nikonimglib.com/z7_z6/en/09_menu_guide_05.html),
[Z7 Setup menu](https://onlinemanual.nikonimglib.com/z7_z6/en/09_menu_guide_06.html).
Z7 menus as captured in QEMU: `.private/builds/20261208-wl-horizon-histogram-05/qemu-native-menus-01/`.
