# Issue #7: cached composition-path prototype

Status: **first compiled prototype, emulator-only**. It is not an installed guide
feature, a camera-ready module, or a verified fix for the reported horizon lag.
The module's normal entry point deliberately returns failure and registers no
host hooks. Bird AF code and released camera modules are unchanged.

![Generated guide preview](issue7-composition-path/prototype-guides.png)

These are host rasterizations of the path data captured from the compiled ARM
prototype. They are not QEMU screenshots or native-GPU/camera output. Geometry
and code are independently generated; no Nikon firmware artwork is embedded.

## What was implemented

`z7-native-modules/research/composition_path_probe.c` supplies a caller-admitted
path renderer with:

- Fibonacci spiral: one move plus eleven cubic quarter-circle approximations.
  It approximates the existing Fibonacci construction, not an exact logarithmic
  golden spiral.
- Golden triangle: a diagonal and perpendiculars from the opposite corners.
- Diagonal armature: crossing diagonals and reciprocal perpendicular guides.
- Four quarter-turn orientations and independent horizontal/vertical mirroring.
- A caller-selected viewport inside an explicitly bounded surface, with uniform
  fitting and margins. Viewport/display admission is the caller's responsibility;
  full EVF dimensions do not establish the active sensor-image rectangle.
- An owned-context path cache. A changed guide/output/viewport/transform rebuilds
  geometry; unchanged requests reuse the path. Geometry does not use a PNG.
- Mode/context admission, resource cleanup, scoped error callbacks, and a saved-
  state callback contract. No file I/O, lens/AF/property writes or UI remapping.

Path coordinates use signed 32-bit Q8 data with a native path scale of 1/256.
Integer projection avoids floating-point runtime dependencies, and software
integer division avoids assuming UDIV on the selected Cortex-A9 build target.
The generated assets live in `composition_path_assets.h`; `tools/composition_paths.py`
regenerates them reproducibly.

## How this addresses the earlier renderer cost

The installed spiral trial decodes an explicit PNG on frequent widget updates,
inside the graphics mutex. Its decoded EVF image is about 4.9 MB. The new prototype
uploads at most **12 path segments and 272 bytes of coordinates** when the cache
changes. A 100-draw cache-hit sequence performs zero path creates, appends or
destroys in the executed path; only drawing/state-scope work repeats.

| Prototype resource | Bytes |
| --- | ---: |
| Linked image, including generated geometry | 1,664 |
| Static BSS, including projected-coordinate buffer and cache | 352 |
| Packaged research module | 1,752 |

These are **module-owned** amounts. They exclude stack, driver/GPU path storage,
paint/context allocations, native synchronization and rasterization costs.
The supplied backend can allocate on cache creation; this fixture does not measure
that allocation. No camera speedup or total resident-memory reduction is claimed
from these counts alone. The supported initial style is opaque gray at two pixels;
user-adjustable opacity/color/thickness are deferred.

## Actual native calls and supplied boundaries

The compiled module calls these original-Z7 C 3.80 wrappers:

| Operation | Address |
| --- | --- |
| Create path | `0x10450852` |
| Append path data | `0x10450910` |
| Draw path | `0x10450A3E` |
| Destroy path | `0x104508A6` |

The instruction fixture executes those wrappers from the exact verified stock
MAIN, not replacements for their argument handling. Lower GPU/backend calls,
context retrieval, state/paint/error callbacks and synchronization are supplied.
The scope callbacks model ownership plus saving/restoring the relevant matrix,
stroke and paint state. **The real live implementations of those callbacks are
not bound yet.** Failure-returning scope entry must leave state untouched; a
successful scope must keep its context stable and restore the supplied snapshot.
The live adapter will need an explicit policy for existing native error state,
not merely clearing errors belonging to Nikon.

Context mismatch refuses drawing/reset rather than destroying a foreign handle.
The owner must release a cached path before context teardown, or explicitly tell
the prototype that the old context was already destroyed. That notification
forgets the handle without sending destruction into a different context. Context
address reuse is not automatically detected; integration must deliver that
lifecycle notification. The component is not reentrant and requires the owning
GUI task; the admission flag is not independent evidence of task ownership.

A post-draw error can be reported after backend work has occurred; the prototype
cannot undo pixels already drawn. This is not a transaction/rollback guarantee.
Fingerprint admission is enforced by the research audit; a live adapter will
need its own exact firmware/context binding guards before any callback is exposed.

## Validation

Accepted artifact SHA-256:
`2f7a5c9a2bebf06031a90458d3244ad39882c543d93b111ac31cccff3fd00aa4`.
Two independent builds produced identical packages and symbol/function metadata.
The [build record](../evidence/issue7-composition-path/module-build.json) includes
source-input hashes, sizes, bounds, relocations and explicit non-installation flags.

`tools/audit_z7_composition_path.py` passes **724 checks**:

- Execute the compiled module plus original path wrappers under **emulated
  Cortex-A9**, with the existing stack/callee-saved-register guards.
- 144 combinations: three guides × four rotations × four mirror states × three
  surface/layout sizes (720×480, 1280×960 and 480×720).
- Compare projected control points with an independent high-precision reference;
  maximum difference is **0.0152 pixels**. This measures projection/quantization
  error relative to the same cubic geometry, not the error of a cubic against a
  circle or a Fibonacci spiral against a logarithmic spiral.
- Verify nonzero viewport origin, mode/bounds rejection, cache invalidation,
  and 100 unchanged redraws without repeated geometry uploads.
- Verify supplied saved-state snapshots survive the native calls and are passed
  back unchanged; test denied entry, create/append/style/draw failure paths.
- Refuse foreign-context drawing/deletion, handle owner teardown notifications,
  and rebuild after a modeled destroyed context's address is reused.
- Verify the normal module entry refuses installation and the executed wrapper
  path does not call Nikon's general heap allocator. GPU allocation remains a
  supplied boundary, not proven absent.

[Full accepted audit](../evidence/issue7-composition-path/native-prototype-audit.json).
Three geometry tests additionally check reproducible generated headers, cubic arc
endpoints/radius approximation, and triangle perpendicularity. **All 277 root
unit tests pass.** The prior native wrapper and manual-lens contract audits still
pass (12 and 79 checks). No firmware boot or physical camera test is included.

## Reproduce

The user-supplied stock MAIN stays under ignored `.private/stock/`; no Nikon
binary or disassembly is committed. With Zig 0.15.2 and the lab dependencies:

```sh
.venv/bin/python tools/build_z7_composition_path.py \
  --zig /path/to/zig --output .private/NEW-path-build
.venv/bin/python tools/audit_z7_composition_path.py \
  --stock .private/stock/z7-main-payload.bin \
  --module .private/NEW-path-build/composition-path.emulator.mod \
  --metadata .private/NEW-path-build/module.json --out .private/NEW-path-audit
.venv/bin/python -m unittest discover -s tests -p 'test_composition_paths.py'
```

The generated `.emulator.mod` is deliberately not named `Z7APP.BIN`; its entry
refuses host installation. Do not rename/stage it as a camera module.

## Next milestone

Bind and instruction-test the real context/paint/matrix/error scope and caller
ownership. Then connect a separate emulator-only after-paint adapter and test
widget erasure/repaint, MENU/playback/DISP/output transitions, and LCD/EVF viewport
selection. A full UI lifecycle and real-camera timing comparison must precede any
claim that the horizon lag is fixed. Guide selection, Fn preview, real alpha,
persistence and subject-aware placement follow that renderer validation.
