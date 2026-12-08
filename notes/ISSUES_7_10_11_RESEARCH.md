# Issues #7, #10 and #11: ordered initial investigation

Date: December 7, 2026 (America/Denver). Baseline: `9bea53f`.
Scope is the original Z7 C 3.80. Bird AF work is owned separately by Claude;
this investigation makes no subject-detector changes. No issue comments were
posted, firmware built, card written, or camera settings changed.

The requested order is **#7 → #10 → #11**. Issues #8/#9 were the previously
handled pixel-shift PRs; they are outside this task.

## 1. Issue #7 — composition assist

[Issue and existing discussion](https://github.com/tylermcm/nikon-z7-extensions/issues/7).
The requested features are phi/spiral/triangle/dynamic-symmetry/perspective and
subject-placement guides, temporary Fn preview, transforms, opacity, and sharing
designs with Z7II.

### What actually exists

| Capability | Current evidence | Gap |
| --- | --- | --- |
| 4×4, 3×3, phi, center cross, 6×6, Off | Native-grid menu/geometry work; selected layouts owner tested | Native full-length horizontal/vertical primitives cannot draw general diagonals/curves |
| Fibonacci spiral | Owner reports it works on LCD and EVF | Owner reports electronic-level lag, especially EVF; lag remains unresolved |
| Spiral mirroring | Generator supports X/Y mirroring; host tests exercise transforms | No general in-camera guide/transform selection UI established |
| Composition photo reference | Separate LCD-only raw texture candidate, CRC checked, fixed 50% stipple; instruction/QEMU tests recorded | Not a guide-family renderer; no EVF/menu/Fn workflow, real alpha or hardware draw-cost validation |
| Triangle, dynamic symmetry, perspective guides | Can share geometric representation conceptually | No corresponding installed implementation found |
| Headroom/lead-room/AF-position guidance | Design idea, intended display-only | No coordinate/frame mapping or installed behavior established |

The existing issue response predates the recorded spiral camera trial. The next
step is no longer merely “try the spiral”: it is **resolve renderer cost before
adding more guide types**.

### Leading performance explanation

`GRID_SPIRAL_RESEARCH.md` records every eligible dirty-widget completion invoking
a PNG helper while holding the native graphics mutex. The uncached resource
path allocates, decodes, draws, synchronizes and frees the image each time.
Decoded RGBA is 1,382,400 bytes for LCD and 4,915,200 bytes for EVF, although only
4,195 / 7,589 pixels belong to the sparse curve. UI completion waits for this
helper. This explains a plausible contention mechanism, not a measured hardware
profile or proof that PNG decoding is the sole cause.

Do not compensate by reducing electronic-level update frequency. Drawing only
once also fails when Nikon erases/repaints overlay regions. Invalidation, output
switching, menu/playback transitions and shared graphics state must remain correct.

### First implementation experiment

1. Trace the native path/paint lifecycle starting at original-Z7 `0x1042F066`
   and helpers named in `GRID_SPIRAL_RESEARCH.md` (`0x10450852`, `0x10450A3E`,
   `0x104508A6`). Verify argument/state/cleanup contracts against the stock binary.
2. Reuse ownership/dispatch research in `PORTRAIT_RESEARCH.md` and
   `tools/audit_z7_portrait_draw.py`. Important limitation: those fixtures supply
   the rectangle GPU backend; they do **not** prove a working native path renderer.
3. Build a source-fingerprinted emulator-only sparse-stroke prototype, generating
   geometry when the selected guide/output/transform changes and avoiding per-paint
   PNG decode/allocation. A predecoded owned raw texture is an alternative control,
   not automatically a performant final renderer or EVF port of `comp_ref.h`.
4. Check native-state restoration, allocation failures, paint invalidation,
   repeated-draw behavior, LCD/EVF geometry, menu/playback/movie/output changes,
   and coexistence with the horizon. Measure the original-Z7 draw cost later.
5. After the renderer contract is established, add shared normalized geometry for
   diagonal/triangle/dynamic-symmetry guides and transform options. Add Fn/UI and
   read-only native-AF placement as subsequent isolated work. Do not make this
   depend on the bird model Claude is modifying.

Primary local sources: [spiral research](GRID_SPIRAL_RESEARCH.md),
[composition-reference candidate](COMPOSITION_REFERENCE_TEST.md),
[portrait renderer contracts](../z7-native-modules/PORTRAIT_RESEARCH.md),
`tools/spiral_geometry.py`, `z7-native-modules/plugins/comp_ref.h`.

### Checks rerun in this investigation

- `tests/test_spiral_geometry.py`: **5 passed** (arc continuity, bounds,
  mirroring, sparse/transparency properties and gray variant).
- `tests/test_z7_composition_reference.py`: **19 passed** (converter/format and
  associated host policies).

These 24 checks exercise existing software. They do not clear the hardware lag,
validate native vector contracts, or constitute a new camera-ready build.

## 2. Issue #10 — manual-lens EXIF without FTZ

[Issue](https://github.com/tylermcm/nikon-z7-extensions/issues/10). The reported
problem is that focal length/aperture recording is gated on FTZ. That gate has
**not been independently reproduced or traced** in this investigation.

### Reusable findings and important distinctions

The live focal display and the file metadata writer are separate paths. Existing
`focal_sample.h` intentionally accepts electronically reporting lens types 1/3.
Property `0x1C01` at `0xA24E25A8` is live focal length in tenths of a millimeter;
`0x1C14` at `0xA24E2600` is lens type. The producer is `0x1016342E`. Nonreporting
states can leave an old focal value behind, and same-type reconnect does not
necessarily republish it. Do not make stale live data look like a valid manual
profile by broadening that sampler or spoofing an electronic/FTZ identity.

Our EXIF Orientation feature establishes that a narrowly scoped capture-time
writer override can be integrated with original-Z7 metadata infrastructure. Its
known descriptor is the **IFD0 Orientation** route; it is not evidence that focal
length/aperture use that same table. The EXIF-subIFD lens/aperture entries,
capture-record fields and their FTZ/presence policy remain to be traced.

A manual profile can know **declared focal length and maximum aperture**. It
cannot observe the current aperture on a purely mechanical ring. Distinguish:

- `FocalLength`: actual selected/declared lens focal length.
- `MaxApertureValue`: a maximum-aperture field, with APEX representation.
- `FNumber` / `ApertureValue`: shooting-aperture fields; do not fill these with
  maximum aperture unless that is actually the declared shooting setting.
- Lens specification/ID and MakerNotes: separate records with their own policy.

If users want a manually supplied shooting aperture, that is an explicit input
with provenance, not a measured value. The existing non-CPU pixel-shift handling
correctly reports live aperture as unreported rather than inventing telemetry.

### Investigation/validation sequence

1. Obtain matched baseline photos plus selected-profile/settings records: FTZ
   non-CPU lens, passive/no-contact adapter, no profile, no lens, and electronic
   lens controls. Inspect NEF and JPEG separately, including MakerNotes and
   maximum-versus-shooting aperture fields. A lens swap/stale-profile case matters.
2. Trace setup-profile storage/selection, capture-time lens information, and
   the native focal/max-aperture metadata writer policy. Find the exact branch
   that suppresses manual data; do not assume FTZ is the only condition.
3. Prefer a capture-local metadata fallback sourced from an explicit active
   manual profile. Preserve electronic values and unknown-ring-aperture semantics.
   Keep the change out of AF, exposure control and live lens-controller globals.
4. Check burst/bracket captures, profile changes, zoom/manual changes,
   attach/detach and missing/invalid profiles. Verify extracted NEF/JPEG tags,
   image pixel identity, normal NX Studio/ExifTool parsing and existing
   orientation-writer coexistence.

Initial assessment: a focused metadata fallback is plausible. No exact writer
binding, actual FTZ gate, firmware patch or hardware validation is claimed yet.

Sources: [focal source research](FOCAL_LENGTH_RESEARCH.md),
[orientation writer research](EXIF_ORIENTATION_RESEARCH.md),
[manual-lens capture policy](PIXEL_SHIFT_MANUAL_LENS_TEST.md).
The pinned Z7II focal feature also explicitly excludes EXIF/manual nonreporting
lens handling; it is not an already implemented solution to copy.

## 3. Issue #11 — more non-CPU focal lengths / arbitrary entry

[Issue](https://github.com/tylermcm/nikon-z7-extensions/issues/11). Requested examples
are 40, 60, 75 and 90 mm, with arbitrary focal entry as a possible alternative.
The actual table, supported numeric range, persistence layout and number of
profile slots have **not** been bound from the stock binary here.

### Why a menu edit alone is insufficient

Determine whether settings store a table index, focal number, encoded value or
other representation. Changing a displayed label without its stored/decoded
value would silently record or operate at the wrong focal length. Inserting rows
could shift the meaning of saved indices. Extending a ROM table also requires
checking every consumer's count/bounds, not only the visible menu length.

Focal configuration may affect stabilization as well as EXIF. Existing
`vr_survey.h` observes lens/focal changes, and the focal source research identifies
live property use; neither proves the exact non-CPU-profile-to-IBIS conversion.
Preserve Nikon's calibration and control path. Do not write user input directly
into live electronic-lens property `0x1C01` or presume its tenths-of-mm encoding
is also the setup menu's persistent encoding.

### Ordered implementation options

1. Trace the selected non-CPU profile schema, menu descriptor/choices,
   serialization/load validation, and consumers feeding VR/capture metadata.
2. Prefer adding the four requested presets if existing values remain stable
   and all counts/consumers can be checked. Do not replace existing 43/86 mm
   choices merely because they seem unusual.
3. Assess arbitrary numeric entry separately: supported min/max/precision,
   overflow, invalid/empty values, cancel/confirm, profile switching, saved-choice
   migration and power-cycle behavior. UI flexibility does not establish that
   every numeric focal value is supported by the stabilization path.
4. Keep stock-calibration data unchanged. Validate exact encoded value end to
   end for all existing choices and new 40/60/75/90 mm examples, then verify
   display, EXIF and actual stabilization behavior on hardware.

#10 and #11 should share the eventual **declared manual-lens profile** data model,
with a selected source, focal value, maximum aperture and optional explicit
shooting aperture. Their implementation remains separate: #10 chooses metadata
fallback policy; #11 changes entry/representation and potentially VR input.
Do not block a focused #10 fix on building arbitrary-entry UI for #11.

## Firmware supplied and native-contract follow-up

The user supplied a 7z archive after the raw update exceeded the attachment
transfer tool's 32 MiB limit. The 25,608,342-byte archive transferred successfully.
Extracted update size is 34,472,614 bytes, SHA-256
`07cf19513ada5b770caec4cfc3531a6734c48aede28dcec037f0f8374ef441a2`.
Extracted MAIN payload size is 33,052,088 bytes, SHA-256
`e6df1764323fb1c287159dd3ce1c84ac93c72b96ba6eb09c070295c093fecbff`.
Both match the repository's existing stock guards. Firmware and disassembly
remain in ignored `.private/stock/`; no Nikon binary/code dump is added to Git.
[Provenance](../evidence/issues-7-10-11/firmware-provenance.json).

### #7: original path wrappers executed — 12 checks

`tools/audit_z7_path_api.py` executes the actual verified stock wrappers:

| Operation | Original-Z7 entry | Executed observation |
| --- | --- | --- |
| Create path | `0x10450852` | Forwards seven API arguments plus supplied context; returns backend handle |
| Append path data | `0x10450910` | Forwards handle/count/segment pointer/coordinate pointer plus trailing mode 1 |
| Draw path | `0x10450A3E` | Prepare → begin → backend draw → end; forwards handle/mode and native constant `0x1500` |
| Destroy path | `0x104508A6` | Forwards handle to destruction backend |

Absent-context branches skip backend calls; create returns zero. Calls preserve
the fixture's stack and callee-saved register guards. **Context retrieval,
synchronization and GPU/backend services are supplied**. No actual GPU path
storage, painted pixels, original-context ownership, graphics-state restoration,
live hook, allocation-failure policy or physical draw time is validated by this
fixture. This is the first contract layer for a renderer, not a lag fix.
[Executed evidence](../evidence/issues-7-10-11/path-api-contract.json).

### #10: native EXIF descriptors and capture fields identified

Verified native descriptors:

| Field | Descriptor address | Writer target |
| --- | --- | --- |
| FNumber | `0x11533004` | `0x10286EF1` |
| FocalLength | `0x11533124` | `0x102873AB` |
| MaxApertureValue | `0x115330E4` | `0x102871C9` |
| LensSpecification | `0x115332D4` | `0x10287819` |

The executed focal writer copies a rational from **capture+0x2370**, writes its
IFD value offset and advances the output cursor by 8. The executed lens-spec
writer copies four rationals from **capture+0x22FC**, advancing by 32. Synthetic
40/1, 245/10 and 0/1 focal inputs are copied exactly. Varying the metadata selector
byte does not change these copies; **that selector is not identified as FTZ state**.
No FTZ decision occurs in the executed copy helpers, so the reported restriction
is likely in capture-data population or tag-inclusion policy upstream. The actual
FTZ gate remains untraced and no real NEF/JPEG sample has been inspected.

The descriptor named MaxApertureValue points to a **return-only target**: calling
it leaves the synthetic entry, output buffer and output cursor unchanged. This
does not prove whether the tag is omitted, prepopulated, or served by another
capture route. Do not implement maximum aperture by treating this stub as an
already functioning lens-metadata writer. FNumber's rational conversion still
needs its source validity/encoding traced.

### #11: focal-index conversion verified, menu linkage still pending

The candidate table starts at **0x11543020**. Its bound converter is
**0x10205022**. Actual stock instructions admit indices 0..41, return the
corresponding numerator and write denominator 10. Greater unsigned indices fall
back to entry zero. The table includes the reported unusual 43/86 mm values and
lacks **40, 60, 75 and 90 mm**. This verifies a focal-index conversion contract,
not the setup menu or its persistence schema. Direct BL/B.W reference scanning
found no callers of this entry; indirect, aliased or alternative paths remain
possible. No menu link or stabilization consumer is claimed from proximity alone.

`tools/audit_z7_manual_lens_metadata.py` passes **79 stock-instruction checks**
covering descriptor bindings, rational writers/cursors, return-only maximum-
aperture target, all 42 indices, three out-of-range cases and four absent requested
values. GPU/camera/filesystem/VR are not involved.
[Executed evidence](../evidence/issues-7-10-11/manual-lens-contract.json).

A separate synthetic unit test checks the BL/B.W immediate reference decoder;
it passes. `pip check` also passes after installing the archive reader locally.
No firmware patch, camera staging, issue comment or bird-AF source change occurred.

## Next concrete work, in the requested order

1. **#7:** establish the live graphics context/state/ownership and path/paint
   lifecycle, then build a sparse-stroke emulator-only renderer without per-paint
   PNG decode. Test erasure/invalidation and LCD/EVF coexistence before hardware.
2. **#10:** trace capture+0x2370 / +0x22FC producers and native tag inclusion;
   compare actual FTZ/passive-adapter sample files. Keep maximum and shooting
   apertures distinct and preserve electronic-lens behavior.
3. **#11:** bind the setup-menu selection and stored profile representation to
   the verified focal conversion or identify the actual alternative. Check saved
   index compatibility and VR/capture consumers before adding values.

Reproduce the current read-only native checks:

```sh
.venv/bin/python tools/audit_z7_path_api.py --stock .private/stock/z7-main-payload.bin --output .private/NEW-path-contract.json
.venv/bin/python tools/audit_z7_manual_lens_metadata.py --stock .private/stock/z7-main-payload.bin --output .private/NEW-lens-contract.json
.venv/bin/python -m unittest discover -s tests -p 'test_z7_native_reference_scan.py'
```

## Issue #7 implementation started

The [cached sparse-path prototype](COMPOSITION_PATH_PROTOTYPE.md) now compiles
reproducibly and passes 724 compiled/native-wrapper checks under emulated
Cortex-A9. It implements three guide geometries, rotation/mirroring, caller-selected
viewports, context-bound caching and scoped callback handling. Live state/paint
callbacks and GUI lifecycle integration remain unbound. This is not a hardware
lag fix or camera-ready module; normal installation is deliberately refused.
