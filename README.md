<div align="center">

# Nikon Z7 Extensions

**New features for the original Nikon Z7, from an SD-card module.**

Starlight view · Pixel shift · Trap focus · Subject tracking · Composition reference · Shutter sound · Custom grids

[![Status](https://img.shields.io/badge/status-experimental-orange)](#current-status)
[![Camera](https://img.shields.io/badge/camera-original%20Nikon%20Z7-black)](#known-limits)
[![Firmware](https://img.shields.io/badge/firmware-C%203.80-blue)](#known-limits)
[![Verified](https://img.shields.io/badge/camera--verified-Starlight%20%C2%B7%20pixel%20shift%20%C2%B7%20trap%20focus-2ea44f)](#features)

[Status](#current-status) · [Features](#features) · [Roadmap](#roadmap) · [How it works](#how-it-works) · [Known limits](#known-limits) · [Install](INSTALL.md) · [Support](#support) · [Related projects](#related-projects)

<sub><b>Latest: d18 Composition reference</b> — one of your photos over live view at 25, 50 or 75%, from Nikon's own Custom Settings menu.</sub>

</div>

---

> [!NOTE]
> **This work is growing into [Aspeculum](https://github.com/Mitsugoshi/Aspeculum)**,
> a shared, MIT-licensed platform for Nikon's EXPEED 6 cameras (Z 7, Z 7II, then
> Z 6, Z 6II, Z 5 and Z 50): one core, a port per camera, and feature modules that
> build for every body. Z7 development continues here until the code moves over.

> [!WARNING]
> **Experimental camera firmware research. Use it entirely at your own risk.**
> Installing the module host means flashing modified firmware. A failed or
> wrong flash can brick a camera, destroy data or need a paid repair, and no
> emergency recovery is verified. No warranty. Read [RISK_NOTICE.md](RISK_NOTICE.md)
> before you build anything.

> [!IMPORTANT]
> **Never run a Nikon firmware update with `Z7APP.BIN` on the card.** A loaded
> module keeps running while the update is written.

## Current status

- **Camera-verified on the owner's original Z7 (C 3.80):** Starlight view,
  pixel shift with in-camera merge, trap focus, shutter sound in Silent
  photography, upside-down photos, grids, battery percentage and LCD presets.
- **Built and checked offline and in the emulator, waiting for the camera:**
  subject tracking (a16), composition reference (d18), the WonderLantern
  ports (a15, d13–d17, f8–f10), AF-area buttons and Wide-L size.
- **New module host (camera-verified boot):** no lock instructions, every
  patched branch checked; zebra stripes (d19/d20) load but don't draw yet.
  Not the one to install: [INSTALL.md](INSTALL.md) uses the earlier display host.
- **Latest release:** [A new module host with no lock instructions](notes/RELEASE_NOTES_2026-12-13_ZEBRA_HOST.md) (December 13, 2026).
  Before that: [WonderLantern features and Nikon's menu places](notes/RELEASE_NOTES_2026-12-09_WONDERLANTERN_PORTS.md) (December 9, 2026).
  Earlier releases: [release history](notes/RELEASE_HISTORY.md).
- **No firmware here.** Neither Nikon firmware nor modified firmware is
  distributed; you make the module host from your own official Nikon update,
  on the [host page](https://mitsugoshi.github.io/nikon-z-custom-builder/z7-host.html)
  or with commands. [INSTALL.md](INSTALL.md) has all the steps.
  Ready-made `Z7APP.BIN` modules with the features you choose are on the
  [custom builder page](https://mitsugoshi.github.io/nikon-z-custom-builder/).

## What this is

A research project that adds features Nikon never gave the original Z7. A
small host installed once in the firmware loads a module, `Z7APP.BIN`, from
the memory card at start-up. The module adds settings to Nikon's own menus,
in the places Nikon uses on its newer bodies, and drives the camera through
Nikon's own code.

It started from [WonderLantern's z7-qemu](https://github.com/WonderLantern/z7-qemu)
emulator and builds on [JKWTCN's Z7 II extensions](https://github.com/JKWTCN/z7ii-extensions).
The original-Z7 bindings are independent work. It was previously named
WonderLanternZ7; old links redirect. This is not an official Nikon or Wonder
Lantern release.

## Features

Every feature is opt-in and OFF by default unless noted.

| | Feature | What you get | Status |
| :-: | --- | --- | --- |
| 🟢 | **[Starlight view](notes/RELEASE_NOTES_2026-12-04_STARLIGHT_VIEW.md)** (d9) | About 2 EV brighter photo live view in the dark, as on the Z8, Z9, Zf and Z6III. | Verified on the camera. EVF not checked. |
| 🟢 | **[Pixel shift](notes/RELEASE_NOTES_2026-11-28_PIXEL_SHIFT_HARDWARE_VERIFIED.md)** | 4/8/16-shot groups from Photo shooting > Pixel shift shooting, moved by the camera's own stabiliser; in-camera merge to TIF and DNG. | Verified on the camera, merge byte-for-byte equal to the PC. 32 shots not run there. |
| 🟢 | **[Trap focus](notes/RELEASE_NOTES_2026-12-05_TRAP_FOCUS.md)** (a14) | In manual focus, half-press and turn the ring: the camera takes the photo when the subject comes into focus. | Verified on the camera. Single frame only. |
| 🟢 | **[Shutter sound](notes/LCD_SOUND_FOLDER_TEST.md)** | A click in Silent photography, volume 1–9, up to ten sounds of your own. | Verified on the camera. |
| 🟢 | **[Upside-down photos](notes/EXIF_ORIENTATION_RESEARCH.md)** | Saved as EXIF Orientation 3 and shown the right way up in playback. | Verified on the camera. |
| 🟢 | **[Grids, battery %, LCD presets](notes/DEVELOPMENT_UPDATE_2026-11-23.md)** | 4x4, 3x3, golden ratio, center cross, 6x6; battery percentage; four DISP presets. | Verified on the rear LCD. |
| 🔧 | **[Subject tracking](notes/SUBJECT_TRACKING.md)** (a16) | Auto-area in AF-C keeps Nikon's tracking reticle up: half-press tracks, release resets. | Built; 53 offline and 22 emulator checks. Camera test next. |
| 🔧 | **[Composition reference](notes/COMPOSITION_REFERENCE_D18.md)** (d18) | One of your photos over live view at 25, 50 or 75%, for repeat framing. | Built; 32 offline and 20 emulator checks. Camera test next. |
| 🔧 | **[WonderLantern ports](notes/RELEASE_NOTES_2026-12-09_WONDERLANTERN_PORTS.md)** | a15 Wide-area AF detection, d13 focal length, d14–d17 display settings, f8 Auto ISO double-press, f9 Custom AF-ON, f10 sub-selector navigation. | Built; emulator checks pass. Not on a camera yet. |
| 🔧 | **[AF-area buttons](notes/LCD_PRECAP_AF_BUTTONS_TEST.md)** and **[Wide-L size](notes/LCD_WIDE_AREA_TEST.md)** | Pick an AF-area mode with one button press; resize Nikon's Wide-area (L) box. | Built; offline and emulator checks pass. |
| 🟡 | **[JPEG pre-capture](notes/JPEG_PRECAPTURE_RESEARCH.md)** | A burst kept while half-pressed, saved on the full press. | Camera runs so far refused it for memory. |
| 🟡 | **[RAW video](notes/RAW_VIDEO_REC_TEST.md)** | 1080p RAW frames written next to Nikon's MP4. | Probe and first recorder runs on the camera; clips still stop early. |
| 🔧 | **[Subject detection](notes/SUBJECT_DETECTOR.md)** | Small head detectors for birds, people and animals. | Trained and tested on a PC; not on the camera yet. |
| 🟢 | **[Menu images](notes/RELEASE_NOTES_2026-12-05_MENU_IMAGES.md)** | Extract all 5,381 menu images from your own Nikon update, so new rows use Nikon's own art. | Tool released. |

🟢 verified on the camera · 🟡 partly working on the camera · 🔧 built, waiting for a camera test

Click a feature for its notes: what it does, the checks, the camera steps and
the results so far.

## Roadmap

<table>
<tr>
<td valign="top" width="50%">

**Autofocus**
- On-camera subject detection (birds, people, animals)
- Reacquire after occlusion (prototype built)
- ~~Subject tracking~~ → [a16](notes/SUBJECT_TRACKING.md)
- ~~Custom Wide-area size~~ → [Wide-L size](notes/LCD_WIDE_AREA_TEST.md)

**Stills**
- 32-shot pixel shift on the camera
- In-camera IBIS calibration
- JPEG pre-capture within the camera's memory
- Flexible Color presets (hue needs a camera probe)

**Monitoring**
- EVF versions of the LCD overlays
- Portrait (rotating) shooting screen
- ~~Composition reference~~ → [d18](notes/COMPOSITION_REFERENCE_D18.md)

</td>
<td valign="top" width="50%">

**Video**
- RAW video recorder: full clips
- Slow shutter speeds in movie M
- Longer recording limit
- Video rotation metadata

**Playback and menus**
- Filtered playback
- ~~Sub-selector navigation~~ → [f10](notes/SUBSELECTOR_NAVIGATION.md)
- ~~Menu images~~ → [extractor](notes/RELEASE_NOTES_2026-12-05_MENU_IMAGES.md)

**Connectivity** *(feasibility)*
- *Wi-Fi settings, FTP upload, browser gallery*
- *Phone offload for heavy processing*

</td>
</tr>
</table>

The full list, with the state of each item, is in [ROADMAP.md](ROADMAP.md).

## How it works

- **A host, installed once.** A small loader goes into Nikon's C 3.80
  firmware. At every start-up it loads `Z7APP.BIN` from the card; no card
  module means a stock camera.
- **Nikon's own menus.** New settings are rows in Nikon's lists (a14–a16,
  d9, d13–d18, f8–f10, Photo shooting, Setup), with Nikon's own row look and
  images wherever the firmware has them.
- **Nikon's own code.** Features call Nikon's functions (the stabiliser for
  pixel shift, the tracker for subject tracking, the shutter path for trap
  focus) rather than replacing them.
- **Checked before it acts.** Each feature compares the firmware words it
  relies on with stock C 3.80 at start-up. On any mismatch it stays off.
- **Tested in stages.** Every build goes through offline audits (Unicorn),
  menu walks in an emulator (QEMU), byte-for-byte rebuild checks of every
  other build, and then a camera test on the owner's camera.

```mermaid
flowchart LR
  A[Firmware research] --> B[Offline audit]
  B --> C[Emulator menu walk]
  C --> D[Camera test]
  D --> E[Release]
  classDef done fill:#2ea44f,color:#fff;
  classDef next fill:#f0b429,color:#000;
  class A,B,C done;
  class D next;
```

## Known limits

- **Original Nikon Z7 on C 3.80 only.** Not the Z7 II, not other firmware
  versions; addresses and modules are model-specific.
- **One camera.** Camera results come from the owner's single Z7, mostly on
  the rear LCD. EVF, HDMI and movie behaviour are mostly unchecked.
- **Module settings are separate.** Reset custom settings leaves most module
  rows alone, and My Menu and Recent settings can't list them.
- **The host needs a flash.** Loading modules requires the one-time
  [host install](INSTALL.md); emergency recovery from a bad flash is not
  verified.

Open issues per feature are in its notes; the
[development update](notes/DEVELOPMENT_UPDATE_2026-11-23.md) has the
hardware scope.

## How to

**[INSTALL.md](INSTALL.md) is the full guide**, one step at a time, with what you
should see after each step and what to do if something goes wrong.

You need an original Z7 on C 3.80 without the paid RAW video upgrade, a computer
with a card reader, a fully charged battery and Nikon's own `Z_7_0380.bin`.

1. Read the [risk notice](RISK_NOTICE.md). A failed update can make the camera
   unusable.
2. Make the host `EG161080.BIN` on the [host page](https://mitsugoshi.github.io/nikon-z-custom-builder/z7-host.html).
   Choose Nikon's file there. The page works in your browser, uploads nothing,
   and only gives you the host if its checksum is the right one. You can also
   [build it yourself](INSTALL.md#build-it-yourself-instead) with commands.
3. Install the host once, with the camera's own Firmware version > Update and
   nothing else on the card. Then start the camera without a card.
4. Choose your features on the
   [custom builder page](https://mitsugoshi.github.io/nikon-z-custom-builder/#z7-tylermcm=)
   and put the module `Z7APP.BIN` on the card. To change features later, only
   this file changes.

The notes and the commands for building often name a folder `.private`. It is not
in this repository. The commands create it on your own PC, for Nikon's file and
what is made from it, and Git skips it (`.gitignore`).

For developers: [build a module yourself](INSTALL.md#optional-build-a-module-yourself),
the [Linux commands](INSTALL.md#linux), and the emulator on
[Windows](notes/WINDOWS_BUILD.md) or
[Linux and WSL](notes/RELEASE_HISTORY.md#linux--wsl-setup).

## Support

- **Questions and ideas:** [Discussions](https://github.com/tylermcm/nikon-z7-extensions/discussions).
- **Bugs and camera results:** [Issues](https://github.com/tylermcm/nikon-z7-extensions/issues).
  For a camera result, say which module (its SHA-256 or Version ID), what you
  did, and what the screen showed; photos of the screen help.
- **Code:** pull requests are welcome. Keep other builds byte-identical and
  include the offline checks.

## Related projects

- [Mitsugoshi/Aspeculum](https://github.com/Mitsugoshi/Aspeculum): the EXPEED 6 platform this project is growing into.
- [JKWTCN/z7ii-extensions](https://github.com/JKWTCN/z7ii-extensions): the Z7 II extensions this project's module framework and many feature designs come from.
- [WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7): original-Z7 features (wide-area detection, Auto ISO double-press, AF-ON, sub-selector navigation and more) ported here.
- [WonderLantern/z7-qemu](https://github.com/WonderLantern/z7-qemu): the Z7 emulator this lab grew from.
- [totwoto02/z7-firmware-extensions](https://github.com/totwoto02/z7-firmware-extensions): the earlier firmware-extension and sound research foundation.
- [RdWing/z63patch](https://github.com/RdWing/z63patch): video features for the Nikon Z6III.

## Credits and legal

- **Credits:** component licenses, credits and notices are preserved in
  [CREDITS.md](CREDITS.md) and [UPSTREAMS.json](UPSTREAMS.json).
- **Not distributed:** Nikon firmware, modified firmware, dumps, keys, module
  binaries and Nikon image files. Build from your own official update.
- **Trademarks:** Nikon and Z7 are trademarks of Nikon Corporation. This is
  an independent project, not affiliated with or endorsed by Nikon.
- **Disclaimer:** no warranty, no liability; see [RISK_NOTICE.md](RISK_NOTICE.md).
