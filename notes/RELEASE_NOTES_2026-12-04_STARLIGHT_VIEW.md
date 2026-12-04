# Starlight view on the original Nikon Z7

**December 4, 2026. Source update; no firmware or module binary is
distributed.** Read the [risk notice](../RISK_NOTICE.md) before trying anything.

Newer Nikon bodies have a Custom Setting called **Starlight view (photo Lv)**
that brightens live view in the dark. The original Z7 never got it. It now
has one, in the same menu group and under the same name, and it looks and
works like one of Nikon's own settings.

\* *Verified on the project owner's original Z7 (C 3.80). It is still
experimental, source-only research firmware. See [Limits](#limits).*

This is also the first GitHub release since pixel shift became a menu
feature, so it includes the in-camera merge and the other camera-verified
work since then. See [Also in this release](#also-in-this-release).

## Starlight view (photo Lv)

**MENU → Custom Settings → d Shooting/display → d9 Starlight view (photo
Lv)**, OFF or ON. It starts OFF.

| Check | Camera result |
| --- | --- |
| Menu | d9 comes right after d8 Apply settings to live view. Framing grid display, Peaking highlights and View all in continuous mode move down to d10–d12, in the list and on their own pages. Nikon numbered rows the same way when it added a setting to the Z7 II. |
| Name | Drawn the way Nikon draws its own rows: the same typeface, size and spacing. |
| ON | Photo live view is brighter. It stays bright on a dark subject; the Z7's live-view exposure doesn't undo it. |
| Taking a photo | The view stays bright, with no blink after the shot. |
| Photos | Unchanged. Only the live-view display is brightened. |
| Movie mode | Unchanged. |
| Power off and on | The setting comes back (saved as `Z7SLV.DAT` on the card). |

Nikon's Starlight view can make the display slightly jerky. This one doesn't
change the frame rate or gain. It brightens the live-view tone curve by about
2 EV, so the display stays smooth, but very dark scenes look noisy.

Build it with `--starlight`. [STARLIGHT_VIEW_TEST.md](STARLIGHT_VIEW_TEST.md)
has the build, the checks and the camera steps. The same build includes
pixel shift with the in-camera merge.

### How it got there

1. **A probe** (`--lv-boost`) brightened live view and showed that the
   Z7's live-view exposure leaves it alone and photos are unaffected. See
   [LV_BOOST_PROBE_TEST.md](LV_BOOST_PROBE_TEST.md).
2. **The menu row** came next. It worked on the first camera run.
3. **The name** took two more tries. Nikon draws its row names in a typeface
   that none of the fonts available to module labels has. The module now
   builds the d9 text through Nikon's own text layout code with Nikon's row
   settings. In the emulator, d9 showing another row's name matched that row
   pixel for pixel. On the camera it looks the same as the rows around it.

## Also in this release

**Verified on the camera since the last release (v0.2.0):**

- **Pixel shift in Nikon's Photo shooting menu** (November 28): 4, 8 or 16
  shots, AE bracketing, a new folder per group, OK to cancel, and your
  settings put back afterwards. See the
  [hardware-verified note](RELEASE_NOTES_2026-11-28_PIXEL_SHIFT_HARDWARE_VERIFIED.md).
- **In-camera merge** (Photo shooting → Pixel shift shooting → In-camera
  merge): a 4-shot group becomes `PS_nnnn.TIF` on the card, with alignment
  and brightness matching, byte-for-byte equal to the computer merge. It
  survives standby and restarts. See
  [LCD_PIXEL_SHIFT_CAMERA_TEST.md](LCD_PIXEL_SHIFT_CAMERA_TEST.md).
- **DNG output** next to the TIF, also byte-for-byte equal to the computer
  (December 3). See [LCD_PIXEL_MERGE2_TEST.md](LCD_PIXEL_MERGE2_TEST.md).
- **8-shot merge**: averages the two sets of four, with about 0.71 of the
  4-shot noise. It took 240 seconds on the camera (December 3). See
  [LCD_PIXEL_MERGE8_TEST.md](LCD_PIXEL_MERGE8_TEST.md).
- **Calibration step 1** (`--pixel-cal-measure`): 16- and 32-shot groups
  write a measurement file for each frame. The measurements so far aren't
  good enough to calibrate with. See
  [LCD_PIXEL_CAL_MEASURE_TEST.md](LCD_PIXEL_CAL_MEASURE_TEST.md).
- **Picture Control color experiments** (`--color-log`, `--color-tint`,
  `--color-style`): the color-table logger and a tint test work. A Portra 800
  tone preset loads, but doesn't look like Portra yet.

**In the source, not yet run on the camera:**

- JPEG and NEFX merge outputs (`--pixel-merge-jpeg`, `--pixel-merge-nefx`),
  checked on the computer and in NX Studio.
- Composition reference (`--comp-ref`): shows one of your photos at 50%
  over live view, for lining up a shot again.
- Video rotation (`--video-rotation`).
- Read-only loggers for research: AF (`--trap-log`), playback
  (`--playback-log`, `--playback-shadow-log`), network state (`--net-log`)
  and movie shutter (`--movie-shutter-log`).
- AF-area buttons and Wide-L size, on the pre-capture line.

**Shelved:** JPEG pre-capture worked once on the camera, then stopped
working. It is set aside for now.

## Limits

- **One camera.** Verified only on the owner's original Z7 at C 3.80. Other
  bodies, other firmware versions and the Z7 II aren't supported by these
  modules.
- **Starlight view:**
  - The EVF hasn't been checked; the tests used the rear monitor.
  - My Menu and Recent settings still show the old codes (d9, d10, d11)
    for the three rows that moved.
  - Reset custom settings doesn't reset d9.
  - d9 has no help text.
  - The first time you open group d, the remembered cursor may be one row
    off.
  - Very dark scenes look noisy.
- **No binaries.** No stock or modified Nikon firmware and no module files
  are distributed. Running a module needs the module host on the camera. A
  failed or incorrect flash can brick a camera. Read the
  [risk notice](../RISK_NOTICE.md).

The module framework and pixel shift idea come from
[JKWTCN's Z7 II extensions](https://github.com/JKWTCN/z7ii-extensions)
(MIT). Starlight view is Nikon's name for the feature on its newer bodies;
this is an independent version for the original Z7. See
[CREDITS.md](../CREDITS.md).
