Current status: the old warning-transaction host/package is NO-GO and held.
The exclusive-free redesign is [review pending, do not flash](ISSUE15_EXCLUSIVE_FREE_REVIEW.md).
The older mechanism and validation records below are historical.

# Issue 15: photo live-view display

Follow-up: a rear-LCD photo-highlights port now exists as `--photo-zebras`,
requiring the paired API72 warning-transaction host. See
[the port and its validation limits](PHOTO_HIGHLIGHTS_PORT.md). The assessment
below records the earlier histogram stage; it is not the latest zebra status.

Independent original Nikon Z7 C 3.80 work, based on local `main` at `22930b0`.
Issue: https://github.com/tylermcm/nikon-z7-extensions/issues/15.
No camera, card, E: drive, installation, push or issue activity is involved.

## Feasibility

| Request | Assessment and reusable code |
| --- | --- |
| Photo zebras for ETTR | Technically plausible through Nikon's native warning plane, but not a finished feature on the current host. `PHOTO_HIGHLIGHTS.md`, `highlight_request.h`, `highlight_context.h`, `highlight_epoch.h` and `highlight_lease.h` provide extensive API72 research. It needs a different paired host, complete caller/writer and task-ordering qualification, and physical raster validation. `Z7_HIGHLIGHT_CACHE_RESEARCH.md` records additional native cache constraints. The current API44 overlay hooks do not supply a verified, coherent, CPU-readable live-image surface. `screenshot.h` exposes the GUI layer, explicitly excluding the live image; `comp_ref.h` draws an owned texture there. `lv_boost.h` changes live color tables, rather than reading image pixels. Neither is a sufficient input for per-pixel zebras. No zebra implementation was added. |
| Smaller/transparent histogram | Feasible with the current host. The existing guarded `compact_histogram.h` already replaces the LCD histogram widget's RAM painter and bounds, using Nikon's 256 bins and scale. Custom Setting d15 already offers Full (200 x 101) and Small (162 x 82). This change adds Clr: the same small chart with a transparent background, using Nikon's existing transparent clear palette entry. No frame acquisition or host changes are needed. |
| Clean display, exposure only during half-press | Feasible in principle, with further integration work. `examples/clean_display_policy.h` saves/restores 61 native descriptor masks and hides four card-bracket objects on the GUI task; `audit_z7_clean_display.py` covers that diagnostic. It applies to the simplified DISP page, not every overlay and lifecycle state. `subject_track.h` and `trap_fire.h` already read the held half-press state at `0xA18B89E0`. `information_transition.h`, `lcd_release.c` and the before/after-paint hooks provide transition and redraw mechanisms. A finished feature must combine these into an opt-in Custom Setting, restore normal exposure on half-press, invalidate both transitions, and preserve menus, playback, capture, warnings, wake and output changes. Mask writes alone do not remove all independently repainted objects. No clean-half-press feature was added. See `CLEAN_DISPLAY_RESEARCH.md`. |

## Implemented behavior

Build with `tools/build_z7_lcd_volatile.py --issue15-display --output .private/builds/NEW`.
This is the existing native-placement module plus the opt-in
`Z7_HISTOGRAM_CLEAR` definition. No new host is needed for the feature.

Custom Settings > d Shooting/display > **d15 Histogram size** cycles with OK:
**Full > Small > Clr > Full**. It is a peer Custom Setting, with no submenu
under another feature. The default remains Full. Clr keeps the compact bars,
frame and guides, clearing the chart's rectangle to transparent each repaint,
including when counts fall or vanish. It does not alter histogram sampling,
DISP visibility, the live image, JPEGs or RAW files. As with the existing
histogram, this is a rendered-preview brightness aid, not a RAW clipping meter.
Clr abbreviates Clear in the narrow value column.

Clr's transparent background is limited to rear-monitor photo mode. Movie mode
retains the existing Small appearance for that choice; EVF and external output
delegate to Nikon's painter. Selecting Full restores the stock rectangle and
painter. Foreign widget painters remain untouched. A firmware fingerprint
mismatch inhibits the custom painter. Style changes invalidate the widget.

The existing quiet-worker writer saves the choice in `Z7DSTY.DAT`, adding bit 2
to its checked style word. Old valid records still load; a transparent bit
without the compact bit is rejected. Older modules reject the new record and
fall back to their default display styles. Select Full or Small and allow the
worker to save before returning to an older module if retaining its style
choices matters. Reset custom settings retains its existing all-styles-default
behavior. Other preference file formats are unchanged.

## Validation and private review artifacts

The module is built twice by the builder and compared byte for byte. The private
candidate is `.private/builds/issue15-final/Z7APP.BIN`, 139,588 bytes, SHA-256:
`40800464d0c7cfea1168ddc3ee3e7403007c21dc0d1f32f6e974133b3dd5caac`.

- Root unit suite: 292 tests, 22 skipped, no failures (`.private/unit-tests-final.log`).
- `tools/audit_z7_issue15.py`: 22 compiled-module checks in seconds, including
  original Small fill geometry, Clr clear and falling bins, mode/output
  exclusion, painter ownership, restoration, menu cycling, persistence,
  legacy/invalid records and firmware mismatch. Output:
  `.private/evidence/issue15-candidate-final.json`. GUI objects, drawing services and files are
  supplied fixtures. Host/module instructions execute directly in Unicorn;
  this audit does not observe the loader's cache-maintenance instruction log.
- QEMU uses a locally rebuilt unmodified API44 display host from current source,
  `.private/builds/issue15-host-02`, with assisted services and synthetic input.
  This is a lab host, not an installation candidate.
- Native-key menu walk: 10 checks, `.private/issue15-menu-final/qemu/result.json`;
  screenshots `menu-Full-0.png`, `menu-Small-1.png`, `menu-Clr-2.png`,
  `menu-Full-3.png` in that directory.
- Live rendering: 4 QEMU checks, `.private/issue15-live-final/qemu/result.json`.
  Screenshots `histogram-Full.png`, `histogram-Small.png`, `histogram-Clr.png`
  in that directory show the original/compact rectangles, white bars and
  transparent versus dark background. Bins and normalization scale are explicitly
  supplied; this is raster/layout evidence, not a real sensor histogram test.
  Earlier exploratory captures are retained privately and are not final evidence.
- `tools/measure_z7_menu_value_width.py`: Clr is 55 px, within Card's 75 px
  (`.private/issue15-width-final.json`). The width tool now stops immediately
  after its value sample frame, avoiding unrelated menu walks. The initial
  candidate label was rejected for exceeding Card by one pixel.
- Default native-placement module without the feature: byte-identical to main
  at the same source paths (`.private/default-profile-comparison.json`).
- Graphify's local code graph is regenerated and remains ignored.

## Camera work still required

The full combined module and API72 host installation assessment are now in
`ISSUE15_HOST_INSTALL_RECOVERY.md`. The package includes Small/Clr and zebras,
but a host exclusive-store retry finding blocks installation clearance.

Check photo live view on the rear monitor with changing real scenes and exposure:
Small/Clr/Full, visible moving bars, disappearance of old bars, actual alpha,
contrast of bars/guides, DISP cycling, half/full presses, capture/review, menus,
playback, standby/wake, power-cycle persistence and Reset custom settings.
Confirm movie, EVF and external-output behavior and return to the LCD. Measure
responsiveness over a sustained session. No QEMU result establishes physical
pixels, histogram accuracy, firmware update acceptance, installation safety or
recovery. Any installation or camera trial needs separate owner authorization
and an exact-candidate installation/recovery assessment.

The bounded-host follow-up fixes the retry blocker and supersedes the earlier
blocked installation assessment. See `ISSUE15_HOST_INSTALL_RECOVERY.md` for the
exact new hashes, tested retry bounds and remaining exclusive-load hardware risk.
