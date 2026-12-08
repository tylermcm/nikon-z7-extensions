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

## Current boundary and next concrete work

The workspace has source/evidence but no located stock C3.80 update/extracted
MAIN or sample NEFs. The existing instruction fixtures require a fingerprinted
stock image. Without it, native call contracts, new writer bindings and the
non-CPU table cannot be verified honestly. A request for its existing location
is pending; do not substitute Z7II addresses or manufacture successful emulation.

When available, start with #7's native graphics contract and renderer experiment,
then trace #10's capture metadata policy, then #11's profile/menu storage. Keep
changes on this isolated research branch and preserve Claude's bird-AF work.
