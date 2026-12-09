# Native menu placement for the module's settings (decided 2026-12-08)

The owner's rule: every setting sits where Nikon
puts the same setting on its newer Z bodies (Z8, Z9, Zf, Z6III). Where no Nikon body has it, it goes where
Nikon logically would. Nothing is a child of an unrelated page. This retires the module's own Custom
Settings group **h Display settings** and its **Extras** page.

Status: **decided, not built.** Build after the issue #13 ports merge, because most of those branches add
rows to Extras or the settings pages.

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

## Open before building

- Measure "Type A", "Type B" and the histogram-size values against the 75 px value limit
  (`tools/measure_z7_menu_value_width.py`, run from the main checkout).
- Decision 4 needs a hook on Nikon's Reset custom settings (none of the module's rows reset with it today).
- Decision 7 needs Nikon's f2 role tables copied and extended, as the Custom Settings list copy does
  for a14 and d9. Research first; the other port's Extras page stays until it works.
- Decision 6: Nikon's Z6III applies the shutter sound to the electronic shutter only; check what ours does.
- QEMU screenshots of every moved page before any card step.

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
