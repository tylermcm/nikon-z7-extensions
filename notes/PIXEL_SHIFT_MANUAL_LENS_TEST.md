# Original Z7 C 3.80: non-CPU lens candidate

The user's camera (C 3.80, MA 1.10, English) now displays the repaired custom
menus, but the pixel worker finishes with zero frames. The read-only card copy
in `.private/evidence/20261205-pixel-trigger-card-run4` identifies the stop as
`group_exposure_failed`. Configured exposure and setup properties match their
expected values; no capture command was issued. The user reports a fully
manual lens without CPU contacts, M mode, and an `F--` aperture display.
The existing check also requires an effective aperture measurement, which is
inappropriate when the lens cannot report one. The run4 log did not record the
live rational, so its exact value remains unmeasured on hardware.

`--starlight-manual-lens` is an opt-in candidate, layered on the menu repair,
byte-width photo/movie guard and capture diagnostics. It retains all six
configured exposure checks, including the configured aperture property. It
omits only the live aperture read/comparison for these matched native states:

| Published lens type 1C14 | Native context byte 6 | Live aperture policy |
| --- | --- | --- |
| 0 | 0 or 4 | Unreported: skip live aperture only |
| 2 | 2 | Unreported: skip live aperture only |
| Other or inconsistent pair | Any | Require live aperture |

The original property descriptor at `114D68AC` binds 1C14 to `A24E2600`.
The original focal producer at `1016342E` uses context byte `A18D3E96` and
queries electronic types 1/3; contexts 0/2/4 skip those electronic queries.
See `FOCAL_LENGTH_RESEARCH.md` and `tools/audit_z7_focal_source.py` for the
independent native contract research. This does not establish hardware update
ordering or identify individual lenses. The candidate checks the original
descriptor and producer binding before using the exception, samples and
rechecks both published states before the job, and refuses observed state
changes during subsequent exposure checks. A same-type lens swap cannot be
detected through these values. Keep the lens attached and aperture ring fixed.

Effective shutter and ISO reads, conversion, and exact comparisons remain
required for every lens. Configured exposure, movie/UI, RAW, native bracketing,
button cancellation, callback ownership and sensor position checks remain.
Unknown lens states receive no aperture exception. IBIS non-CPU lens settings
are not used as a substitute for an aperture measurement.

The existing v5 Z7PIX.DAT layout is retained. Additional diagnostic phases:

- 45: exposure check and group setup stage, failing index, counts and target.
- 46/47/48: shutter/aperture/ISO raw rational, conversion result and rounded value.
- 49: current and saved lens type/context, manual-aperture policy and binding check.

Aperture trace status 5 explicitly means `manual_unreported`; no measured value
is fabricated. Exposure check stage 6 means `lens_changed`. Diagnostic values
are sequential observations, not an atomic hardware snapshot.

Build locally:

```sh
.private/lab/venv/bin/python tools/build_z7_lcd_volatile.py \
  --starlight-manual-lens --output .private/builds/NEW
```

This is a module-only candidate for the existing API44 host. Hardware validation
is pending. No firmware flash or card write is part of preparing the bundle.

Offline validation on 2026-12-05:

- Module: 77,676 bytes; SHA-256
  `9773daa6ab0d1c46b86e803608a90bc5d9ae38d386f1bdce73dc98b11518c60a`.
- Repeated builds identical; header, CRC, relocations and memory budget pass.
- 160 compiled input/capture/diagnostic checks, including successful four-frame
  groups without aperture telemetry for all three permitted native state pairs;
  electronic/unknown states remain strict. Changed shutter/ISO, configured
  aperture and lens state abort before exposure and restore owned settings.
- 28 compiled menu-recovery checks and 8 decoder unit tests pass.
- The non-diagnostic trigger profile still produces SHA-256
  `52cdd0708cb0282191443d2610703056253d7a041cf4e5d918784833926038dd`.
- Private bundle: `.private/install/starlight-manual-lens-20261205.zip`.
  Rollback contains the camera's current `17d0b816` diagnostic module.

The fixture executes compiled ARM module code but supplies hardware, filesystem
and clock boundaries. It does not validate physical IBIS movement, resulting
photographs or real camera timing. Hardware validation is still pending.
