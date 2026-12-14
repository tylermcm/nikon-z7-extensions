Current status: the old warning-transaction host/package is NO-GO and held.
The exclusive-free redesign is [review pending, do not flash](ISSUE15_EXCLUSIVE_FREE_REVIEW.md).
The older mechanism and validation records below are historical.

# Photo highlights port: original Z7 C 3.80

Independent original-Z7 work for issue 15. This is a rear-monitor photo-live-view
feature, default Off, requiring the paired API72 display host. It is not a
drop-in module for the owner's API44 host. No installation, card access, push,
PR or issue comment was performed. EVF and external outputs are excluded in
this first feature profile. Physical camera behavior remains unverified.

## Upstream and the rendering mechanism

Source: JKWTCN/z7ii-extensions, MIT, **Copyright (c) 2026 JKWTCN**, the supplied
read-only `z7ii-upstream-0340` checkout at
`7e30eb6be111b24ab62139b251d4ef990cb9f239`. The supplied task identifies it as
v0.35.0; its actual `git describe` is `v0.34.0-76-g7e30eb6`. The exact commit,
rather than a guessed release tag, pins this port. Upstream remained unchanged.

Studied `extensions/plugins/photo_highlights/{display.c,highlights.h,menu.c,settings.c}`
and `docs/photo-highlights.md`, plus SDK `display/display_packets.c`,
`display/frame_producers.c`, `core/features.h` and the feature settings API.

The Z 7II implementation does not read a CPU-accessible live image or draw a
software stripe mask. It programs Nikon's native highlight-warning plane using
a 36-byte request converted to 100-byte parameters. It intercepts secondary
display packets, uses resident 104-byte payload storage including acknowledgement,
and raises the native frame permission in producer, queued and cached paths.
Its SDK wraps frame producers and secondary packet dispatch/completion. The
first two request groups choose colors, threshold and pattern; the hardware
compares the live image and generates stripes. The image/JPEG/RAW is unchanged.

Ported semantics: patterns 1/2/Off, threshold levels
255/248/235/224/213/202/191/180, default Off/248, the request shape, palette-based
native conversion, asynchronous resident requests, output/mode admission and
restoration. The Z7 port uses the existing serialized native consumer/gate
bridges instead of transplanting the Z 7II's 18 producer slots, `image+0x468`,
or `descriptor+0x30`. Deferred and cached Z7 frames receive policy at consumption.
The existing lease/request machinery retains request storage until both submit
return and bracketed native completion, and saves/restores the native baseline.

## Z7 bindings and verification

These are original-Z7 addresses, not translated Z 7II constants. The paired host
builder verifies the original instructions before installing its bridges; all
firmware, extracted instructions, binaries and screenshots remain private.

| Z7 C 3.80 binding | Evidence |
| --- | --- |
| `0x1034FE22` converter; palette getter `0x10435ACA`, pointer `0xA1F18FAC` | `audit_z7_highlight_converter.py`: 198 checks executing original conversion, enumeration tables and palette lookup, with supplied palette contents. Request size/field offsets have compile-time assertions. |
| Builder `0x1034EFB0`, asynchronous submit `0x10348494`; commands `0x42060007`/`0x42062007` | Existing submission/request audits and `PHOTO_HIGHLIGHTS.md`. The new native audit executes builder, submit wrappers, resident descriptor claim, consumer, acknowledgement and completion. The infinite-wait wrapper is not used. |
| Decoder `0x102396E2`, dispatcher `0x10239840`, parameter receiver `0x1023E214` | `audit_z7_display_parameters.py`: 37 checks executing original decoder/table/100-byte copy and acknowledgement at payload+100. |
| Source apply `0x1034866E`, primary frame apply `0x1023B9D0`, permission at frame+`0x34`; cached apply `0x1023D794` | `audit_z7_highlight_frame_gate.py`: 66 checks executing original permission selection, transformation and deferred copy. The new feature audit exercises primary and cached permission with native incoming permission zero. |
| Warning gate `0x1023B76E`, transformation `0x1023B578`, driver `0x10241A0E`, validator `0x10258EF8`, register bank `0x20140000` | New feature audit executes the original code and checks enable at bank+`0x430`. Kernel, colors/surfaces, engine and MMIO storage are supplied; this proves register programming, not physical raster behavior. |
| Mode `0xA24E1E00`, output kind `0xA181C764`, selector `0xA180A568`, state pointer `0xA180A588`, service `0xA1D68E54`; ready state+`0x228`, selected source state+8/+12 and tags `0x1062A5B8`/`0x1062A5C8` | `audit_z7_highlight_context.py`: 28 checks covering native routing, source tags, invalid/changing state and stable context reads. |
| GUI page list `0xA181F91C` (+8 count), LCD layout `0xA18237C6`, photo/movie byte `0xA201D510`; native menu/playback states `0xA182ED2C`/`0xA183DE04`, information app `0xA1829AF4` | Existing display/portrait/sub-selector bindings; `audit_z7_portrait_takeover.py` executes the native constructors/state accessor. New feature checks inhibit the plane in menu/playback states 1/2/3 and while the information app owns the screen. |

The API72 warning transaction lane coordinates native parameter copies with the
actual gate, including foreign completions. It is required; the module rejects
smaller host APIs. No new host bridge or Z 7II firmware address was added. Existing
engine/context guards remain intact; unknown states park ownership instead of
guessing a buffer, engine or lifetime. This does not close every native allocation,
writer, startup or scheduler path. See `z7-native-modules/PHOTO_HIGHLIGHTS.md` for
the inherited research limitations.

## Build and menus

`tools/build_z7_lcd_volatile.py --photo-zebras --output .private/builds/NEW`

The native-placement feature profile includes the earlier transparent compact
histogram. Custom Settings > d Shooting/display adds two peer rows after d17:

- **d19 Photo highlights:** OFF, 1, 2 (OK cycles patterns).
- **d20 Highlight threshold:** 248 initially; OK cycles the eight levels.

d18 remains reserved for the separate Composition reference feature. These rows
are not children of histogram, framing grid or another feature. All values were
measured using `tools/measure_z7_menu_value_width.py`: 10–57 px versus Card's
75 px. Changing either choice updates the GUI epoch, cancels stale queued work
and reprograms through the native consumer. Eligibility is independent of the
Custom monitor shooting display master switch. Menu/playback/information,
movie and other outputs inhibit ownership. Reset custom settings resets Off/248.

Preferences use a checked 16-byte `Z7ZBR.DAT`, separate from display journals.
Only the worker writes, after quiet ticks; absent, short, invalid or damaged
records leave the default Off/248. This file is not the Z 7II's `ZEBRADEV.CFG`.

## Validation and review artifacts

Candidate: `.private/builds/photo-zebras-final-05/Z7APP.BIN`, 147,152 bytes,
SHA-256 `c99aac190f189acd412fe9e7a92d59608f6ceaecbe751aa8125e0918e6ca3864`.
The builder compiles twice and requires byte equality.

Paired lab host: `.private/builds/photo-zebras-host-01`, main SHA-256
`f5dbf67170a548d9c24156d7a04256edd55a3cc60edec7ea241e8f9d79644c77`.
Built reproducibly with `--display-hooks --highlight-hooks --parameter-hooks
--frame-permission-hooks --cached-frame-permission-hooks
--owned-frame-coordination-hooks --native-warning-transaction-hooks`.
This host is a private emulator build, not an installation candidate.

`tools/audit_z7_photo_highlights.py` executes the exact compiled module and
original converter, consumer, gate and driver: **81 checks pass**. It covers all pattern/threshold
combinations, primary/cached frames, stale queued requests, Off without a new
frame, menu/playback/information exclusion, photo/movie/photo restoration and
every valid saved preference plus damaged/invalid records. Unrelated daily
workers are suppressed and GUI/file/engine/MMIO boundaries supplied; this is
a focused audit rather than a complete camera boot/scheduler test. Reports are
under `.private/evidence/photo-zebras/`. Root unit test output is
`.private/photo-unit-tests-final.log`.
The root suite passes 292 tests with 22 skipped. Native binding audits pass
198 converter, 66 frame-gate, 28 context, 37 parameter-transport and 1,044
menu/playback-state checks. The menu walk passes 22 checks with 13 frames;
the live run's two passing checks concern boot/module retention only.

QEMU captures and state are in `.private/photo-zebras-menu-final/qemu/` and
`.private/photo-zebras-live-final/qemu/`. The menu walk checks all choices and
quiet-worker file output. The current emulator **does not rasterize Nikon's
highlight-warning plane**, and its live run leaves the feature guarded/parked
with zero owned applications. Live captures therefore do not show zebra pixels
or establish live integration success. No stripes were fabricated or painted
over those captures. Native plane programming is established only by the
supplied-state instruction audit; physical rendering still needs a camera.

Modified implementation: `photo_highlights.h`, `lcd_photo_highlights_checkpoint.c`,
the context/owned/persistence policies, `highlight_epoch.h`, `combined_display.c`,
native/starlight menu bindings and the composed daily worker. New audit/QEMU
tools, builder profile, component notice and source manifest accompany the port.
All generated graphs and private artifacts remain ignored. The previous
`--issue15-display` candidate still builds to its original `40800464...` hash.

## Remaining camera work

The subsequent full combined build and API72 host package are documented in
`ISSUE15_HOST_INSTALL_RECOVERY.md`. That candidate preserves the December 11
combined features and moves zebra strings to independent slots 219-224. It is
**not cleared for installation**: the host's exclusive-store failure gate
reproduces an unbounded retry. The earlier standalone hashes above remain
historical evidence, not the current install candidate.

No camera trial is authorized by this work. First prepare and review the exact
host/module installation and recovery assessment. A later authorized test must
establish successful startup/context qualification, visible stripes over real
highlights, both patterns and every threshold while exposure changes, transient
controls/half-press, capture/review, Off cleanup, menus/playback/information,
standby/wake, power-cycle persistence, resets and photo/movie transitions. Verify
that output changes preserve Nikon's EVF/external behavior and returning to the
LCD restores the selected photo preference. Check sustained responsiveness and
that saved photos remain unchanged. Preview thresholds are not RAW clipping
guarantees. Instruction and emulator checks do not prove update acceptance,
hardware scheduling, physical pixels or recovery.

The bounded-host follow-up fixes the retry blocker and supersedes the earlier
blocked installation assessment. See `ISSUE15_HOST_INSTALL_RECOVERY.md` for the
exact new hashes, tested retry bounds and remaining exclusive-load hardware risk.
