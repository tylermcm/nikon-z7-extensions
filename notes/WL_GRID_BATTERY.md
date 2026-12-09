# WonderLantern display parity: 2x2 grid and low-battery red

Independent module changes for the original Nikon Z7 C 3.80, without the paid
RAW upgrade. Sideload only: no body image, host change, card staging, camera test,
or push. This is an independent modified release, not an upstream release.

## Origin and source review

Credit: [WonderLantern/wonder-lantern-z7 (MIT), commit 2f61604](https://github.com/WonderLantern/wonder-lantern-z7/tree/2f61604).
The project grew from WonderLantern's earlier repositories; this work preserves
that attribution and the existing per-component licenses.

Reviewed upstream files:

- [grid_z7.py](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/grid_z7.py)
  names the single-line-per-axis layout `2x2`, value 4, count 1.
- [grid_native_z7.py](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/grid_native_z7.py)
  constructs native grid geometry records.
- [display_type_a_z7.c](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/display_type_a_z7.c)
  uses `percent <= 20 ? 0xff3939f5u : 0xfff8f8f8u` for its battery ink.

Read README.en.md and translated docs/SIDELOADING.md. Relevant translation:
the body loader provides Type A horizon, file loading, integrity/ABI validation,
RAM reservation and dispatch; the card module provides battery percentage,
grids, settings and shortcuts. Their 32-byte Z7MENU.DAT contains two records
with CRC32 and sequence numbers. Their grid menu retains Off and 4x4 and adds
3x3 and 2x2. Body and module ABI upgrades must be paired in their design.
We reuse our existing module interfaces and journal instead of that loader or
Z7MENU.DAT. Upstream hardware reports do not validate our candidate.

## Behavior and integration

`--grid-2x2` supplies `Z7_GRID_2X2`. Our six choices already include the identical
geometry under the name **Center cross**. The flag changes that existing d9
choice to **2x2 grid**; it does not add a duplicate seventh layout. Its original
value 4, menu ID 0x7A32, callback and one-line-per-axis geometry are unchanged.
4x4, 3x3, Golden ratio, 6x6 and Off remain available. Existing Center cross
preferences become 2x2 when this flag is present. The flag enables the existing grid-persistence profile when used alone, and
composes with later persistent profiles. The normal
native grid setting stays boolean; module layout 4 uses our existing
Z7_SETTINGS_PERSISTENCE v3 Z7DSP journal and normal worker, with no schema change.
An existing selected shape is retained; the flag does not turn the grid on.
No right-column menu value is added or changed, so the 75-pixel value-width
measurement requirement has no new string to measure. This is a full-width
native grid-choice label, not a right-column setting value.

`--battery-red` supplies `Z7_BATTERY_RED`. When a valid sampled percentage is
20 or below, the existing battery painter selects indexed palette mode 0x1000,
entry 0x31A, for its outline, terminal and percentage text. The clearing and
interior rectangles stay transparent. Above 20, it inherits the current native
icon palette, including any Nikon warning color. Existing eligibility, sample
validation, cadence, ownership checks and retirement to the stock icon remain.
No added persistence toggle or worker I/O is needed for this build option.

Stock MAIN was checked at BASE 0x10020000. Nikon's original battery updater
102F412E loads bar at snapshot+1AA and compares it with 1; its low branch at
102F41A8 loads 0x31A. Native 102F2F9E stores the selected palette to object+38.
The opt-in helper fingerprints these instruction windows before enabling red;
a mismatch leaves that behavior off while preserving the existing native ink.
The existing grid initializer retains its stock menu/geometry/data guards.
No upstream literal color or ROM/body hook is installed.

Both flags default absent. They compose with existing profiles. Builds without
them retain the same module bytes; compilation scratch/cache paths now stay
inside the selected build output. Source and linker hashes are recorded by the
builder. No camera update acceptance or recovery is inferred from these checks.

## Build and checks

Private artifacts and screenshots live under
`C:/Users/Tyler/Documents/WonderLanternZ7/.private/builds/20261208-wl-grid-battery-02/`.
Use the main checkout's absolute `.venv/Scripts/python.exe`, from this worktree:

```powershell
& C:/Users/Tyler/Documents/WonderLanternZ7/.venv/Scripts/python.exe tools/build_z7_lcd_volatile.py --settings-label-refresh --grid-2x2 --battery-red --output C:/Users/Tyler/Documents/WonderLanternZ7/.private/builds/NEW
```

The combined candidate is 22,968 bytes, SHA-256
`17eb1a59448aaa08080c48c35f11c6a740a8a75162eba0f235ded64fc9ba4a06`.
Each builder invocation compiles twice and compares bytes and metadata.
The unflagged `--grid-persistence` before/after builds (01/03) are both 21,560
bytes with SHA-256 `f848e62de232776a27fef9f481452d590901ff5fb95de2c564fe6e46611cc00e`.
The individual grid and red flag builds are 04 and 05. Build 07 also verifies
`--grid-2x2` alone enables persistence and matches 04 exactly.

`tools/audit_z7_grid_battery.py` executes the compiled module under Unicorn.
It checks the stock words, 21/20/19/0/21/100 transitions, outline/terminal/text
ink, labels, transparent interiors, native-warning inheritance, disable,
one-line geometry, boolean native setting, worker save, fresh-CPU reload of
layout 4, and each fingerprint mismatch. Files, font/GUI/pixel services and
telemetry are supplied boundaries; this is not physical durability or scanout.

Full root unit discovery: 273 tests, 267 passed, 4 skipped, 2 failed. Both
failures are unchanged synthetic card-inspection tests:
`test_file_change_during_backup_cannot_report_success` and
`test_named_backups_readback_and_source_access_are_read_only`. Their Path.open
observation did not match the source path. A separate eight-test rerun reproduced
the same two failures. This task changes neither card inspection nor those tests.

QEMU uses an exact copy of the existing 20261124-host-display-current-01 image,
SHA-256 `f479950ea8188f1de337719bda34dc3765f397c97d79759349ec21566d58f140`
(for the full EG; MAIN hash is in the private report). Its report was refreshed
because source-file/toolchain metadata had become stale; the complete image was
independently rebuilt and compared byte-for-byte before reuse. No host behavior
change was made. The older display fixture's state/filesystem model does not
support the separate hardened host; that attempted run is not validation.
A private runner retries slow QEMU startup connections for up to 30 seconds.
The feature audit retains the 10M instruction limit and stack/register checks,
with a 90-second wall allowance for concurrent lab processes.

The compiled feature audit passed **47 checks**. The neutral-bar fixture extension
passed **4 native ARM conversion checks** and **6 unit tests**; the focused
native-module unit suite passed **12 tests**. Bar3 supplies only native kind=1,
level=2 at the typed-cache converter, keeping the original converter and renderer
active. This is a neutral stock palette baseline for the 21/20 comparison.
The older fixture supported only adapter/bar1 (bar1 is red in the native HUD),
so those exploratory attempts are not the final boundary evidence.

The private runner reuses the already completed independent host rebuild and
checks the exact MAIN SHA and EG bytes/CRC on each later invocation. It does not
repeat host compilation or change its bytes. Broad six-layout QEMU walks
captured and passed the 2x2 checks but later lost the QEMU connection on an
unrelated layout. The 2x2 frames and successful feature checks remain valid; later focused
reruns encountered startup connection timeouts. No successful full-menu or
full-layout QEMU sweep is claimed.
The first persistence-only audit also exhausted its older 30-second wall budget;
the scoped 47-check audit includes the required cold reload and guard failures.

Final QEMU frames (paths relative to the private build 02 folder):

- `qemu-menu-06/center.png`: d9 **2x2 grid** selected; native-key confirmation
  and reopened focus passed. That run recorded 15 passing checks, then lost the
  connection while proceeding to 6x6 (not a completed six-choice sweep).
- `qemu-live/center.png`: LCD shooting display, one centered line per axis.
  Count/enable and native grid-pixel probes passed. That run recorded 10 passing
  checks, then lost the connection while proceeding to 6x6.
- `qemu-battery-03/battery-poked-21.png`: white 21%, palette 1.
- `qemu-battery-03/battery-poked-20.png`: red 20%, palette 0x31A.
- `qemu-battery-03/battery-poked-21-restored.png`: white again, palette 1.

The final battery QEMU run passed **14 checks** and saved **8 frames**, including
stock-icon restoration and adapter exclusion. All requested frames were visually inspected. Percentage frames use explicit
module-RAM pokes with the sample countdown held, plus supplied neutral native
bar3 inputs; they do not show real battery telemetry. `battery_boundary` in the
raw result records all three pokes. The older generic metadata's `supplied_bar=1`
is superseded for this experiment by each recorded request and converter event
(bar3); its generic percentage-not-supplied field describes the baseline, not
the explicit later pokes. The probe generator now reports those metadata fields
correctly for future boundary runs; this metadata-only correction does not
change any guest operation or pixels. No pixels were painted or recolored by the test tool.
`validation.json` binds the exact module and all five frames by SHA-256.

Generated Graphify graphs were refreshed locally and remain ignored. All generated
binaries, host copies, logs and frames remain private. Physical persistence,
real percentage transitions, standby/wake, EVF behavior, long use, camera update
acceptance and recovery remain unverified. No owner choice is required to merge
this branch; the coordinator must opt into both flags in the combined module.

## Camera test steps (future, not authorized here)

1. Coordinator first merges the feature branches and reviews the exact combined
   module, installed-host compatibility and rollback to the owner's previous
   Z7APP.BIN. Obtain separate authorization for any card staging or camera test.
2. Enable grid display and select **2x2 grid** in native Framing grid display.
   Confirm one centered horizontal and one centered vertical line on rear LCD.
   Reopen d9, select other layouts, and check Off restores the scene.
3. After a normal worker save, switch off for at least ten seconds, restart,
   and verify 2x2 selection and geometry. Also check standby/wake and native
   menus. EVF geometry and display transitions require their own observation.
4. With real battery telemetry, observe neutral percentage at 21%, red at 20%
   and below, and return to neutral above 20% after a battery change. Nikon's
   independent warnings take precedence. Do not poke physical camera memory.
5. Toggle the existing Battery percentage setting OFF/ON, open/leave menus,
   switch playback and movie/photo, and check stock restoration and redraw.
   Stop on any freeze or display corruption; do not repeat a failed test for a
   missing log. This branch establishes no camera installation/recovery result.
