# WonderLantern features and Nikon's menu places, in one build

**December 9, 2026. Source update; no firmware or module binary is
distributed.** Read the [risk notice](../RISK_NOTICE.md) before trying anything.

*Not tested on the camera. Nothing in this release has run on a real Z7
yet. Everything below was built and checked on a PC and in the QEMU
emulator only. It is released now to keep the public source current; the
camera test comes next. See [Limits](#limits).*

This release brings seven features from
[WonderLantern's wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7)
(MIT) to this project's card module, and moves the module's settings to
where Nikon puts the same settings on its newer Z bodies (Z8, Z9, Zf,
Z6III). Each feature has its own build flag; `--wonderlantern` builds all
of them into one module. Everything runs from the card module: no body
firmware and no module host change.

## New settings

| Setting | What it does |
| --- | --- |
| **a15 Wide-area AF detection** | OFF / ON, default OFF. ON: Wide-area AF (L) uses a4's face and eye or animal detection inside the L box. The box is red until focus and turns green when focus is confirmed. Other AF-area modes are untouched. [Notes](WIDE_AREA_AF_DETECTION.md) |
| **d13 Focal length display** | OFF / Always display / Detailed view only, default OFF. Shows the CPU lens's live focal length on the rear-LCD photo screens. [Notes](FOCAL_LENGTH_DISPLAY.md) |
| **f8 Auto ISO double-press** | OFF / ON, default OFF. In P, S, A and M, two quick presses of the ISO button turn photo Auto ISO on or off. A single press works as before. [Notes](ISO_DOUBLE_PRESS.md) |
| **f9 Custom AF-ON function** | OFF / AF-C / Center point, default OFF. While AF-ON is held, AF-S becomes AF-C, or (photo only) AF jumps to the center point. Letting go puts it back. [Notes](AF_ON_FUNCTION.md) |
| **f10 Sub-selector navigation** | OFF / ON, default OFF. In menus and photo playback the sub-selector moves like the multi selector and its center press is OK. Shooting is unchanged. [Notes](SUBSELECTOR_NAVIGATION.md) |
| **d14 Virtual horizon type** | B (the Z7's own, default) / A (WonderLantern's Type A level, the Z8 look), on the photo LCD and EVF. [Notes](TYPE_A_HORIZON.md) |
| **d15 Histogram size** | Full (the Z7's own, default) / Small (WonderLantern's compact histogram, Z8 layout), on the photo LCD. |
| **d16 Battery percentage** | The rear-LCD battery percentage, moved here from Display settings. The battery icon and percentage turn red at 20% or below, as in WonderLantern. |
| **d17 Custom monitor shooting display** | Display 1 to Display 5, as on the Z8 (d19). Each of Display 1-4 has check boxes for Framing grid, Virtual horizon, Histogram and eight shooting-information items, and can be left out of the DISP cycle. They start as the Z7's own four screens, so an untouched camera looks stock. Display 5 is Nikon's information display, check only. |
| **Setup > Shutter sound** | A new Setup menu row right after Beep options, with Volume and Type inside. Nikon's Beep options page is untouched. |

Also: the framing-grid choice "Center cross" is now named **2x2 grid**, as
in WonderLantern, and the module's menu pages draw in Nikon's own row font.

## Settings in Nikon's places

The module's own Custom Settings group **h Display settings** and its
**Extras** page are gone. Every setting now sits where Nikon puts the same
setting on its newer bodies, or where Nikon logically would. Pixel shift
stays in the Photo shooting menu. The full table, with the Nikon manual page
behind each choice, is in
[NATIVE_MENU_PLACEMENT.md](NATIVE_MENU_PLACEMENT.md).

- **Reset custom settings** puts d14-d17 back to their defaults too.
- **Changed values are marked** with an asterisk on the code, as Nikon
  does: a15 when ON, d14 at A, d15 at Small, d16 when ON, d17 while a Display
  is changed.
- **Menu fix:** after OK on a module row, the last Nikon row of the group
  (a13, d8, d12 or f7) no longer stays drawn as pressed.

## How it was checked

- **Build.** `python tools/build_z7_lcd_volatile.py --wonderlantern` gives a
  139,460-byte module, SHA-256 `57264e90de32e1a710c4dfe02046585a4152bd51794bd7581d24734ea8b8da85`,
  the same bytes on every build.
- **QEMU walks on that module:** every row, the Setup row and its page, and
  Reset custom settings (13 of 13 checks); asterisks, the pressed-look fix and
  Display 5's check box (14 of 14); the DISP cycle through Display 1-4 and
  the information display, and around it when Display 5 is unchecked (6 of 6).
- **Offline audits on that module:** Type A horizon 54 of 54, Auto ISO
  double-press 127 of 127, AF-ON function 149 of 149. The a15 and f10 audits
  only run on their single-feature builds; they can't read the combined
  module's extra files.
- **Unit tests:** 292 run; the only failures are two card-inspection tests
  that also fail without these changes.

## Limits

- **Not on the camera.** None of this has run on a real Z7.
- **Display 5's look is unchecked.** QEMU does not draw Nikon's information
  display, so only its place in the DISP cycle was checked.
- **AF-area buttons are not in this build.** The plan is to add them to
  Nikon's own f2 Custom control assignment as "AF-area mode" and "AF-area
  mode + AF-ON". That is researched but not built yet; it comes in a later
  release.
- **Setup > Shutter sound** can't be added to My Menu or Recent settings,
  and Setup > Reset all settings doesn't reset any module setting.
- **Reset custom settings** resets d14-d17 only. a14, a15, d9, d13 and
  f8-f10 keep their values.
- **A stray "1/"** (Nikon's shutter-speed label) once showed in blank value
  cells on the camera with an earlier build of the same base. That time,
  custom DISP pages and grid choices also stopped working until a battery
  pull. It could not be repeated and the cause is not known, so this build
  may have it too.
- **Photo highlights** are not in the combined build.
- **No binaries.** No stock or modified Nikon firmware and no module files
  are distributed. Running a module needs the module host on the camera. A
  failed or incorrect flash can brick a camera. Read the
  [risk notice](../RISK_NOTICE.md).

## Also on main since the last release

- Pixel-shift menu, guard, manual-lens and calibration fixes contributed by
  enkore (pull request #9, merged as #12).
- Subject-detector data auditing and evaluation tools, and the
  [bird AF research report](subject-detection/AF_RESEARCH_REPORT.md).

## Credits

The ported features come from
[WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7)
(MIT, Copyright (c) 2026 WonderLantern), commit `2f61604`. Each feature's
notes list the upstream files it follows. Three upstream files under
WonderLantern's community license were read for reference only; no code was
copied from them. This is not an official Wonder Lantern or Nikon release.
See [CREDITS.md](../CREDITS.md).
