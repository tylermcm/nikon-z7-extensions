# Original Nikon Z7 C 3.80: AF-area mode in f2

Independent MIT work, owner decision 7. The branch merges local main at
`22930b0`, retaining its subject tracking, composition reference, screenshot
and splash source work. `--wonderlantern` remains the combined profile.

December 11 combined test continuation: `--wonderlantern` now actually
includes a16, d18 and screenshot v2 / playback JPEG through the screenshot
include chain. f2 uses text slots 215-216 with d18 present, avoiding its
212-214 slots. The exact combined packet passes 18 f2 ARM tests and the
149-check f9 audit; a native QEMU role-page capture checks both labels.
See `Z7_SCREENSHOTS_V2.md` for validation scope and
`Z7_TEST_COMBINED_01.md` for the single owner checklist and artifact hash.
The historical artifact and results below remain specific to the f2 branch.

## Stage 1: AF-area mode

The five native assignment lists (Fn1, Fn2, AF-ON, sub-selector center,
movie record) have an **AF-area mode** role immediately before None. OK or
right opens Nikon's six area choices. Choosing one assigns Nikon's None
value and saves our role separately in `A:\Z7AFR.DAT`. The f2 button overview
shows the chosen area icon and role name; re-entry selects our role. Choosing
None or a different native role disables the module assignment. Reset custom
settings also clears it. No role is enabled by default.

Only a fresh press on the photo shooting screen acts. The GUI polls the
switch words once per display update, applies the selected area through
Nikon's checked property path, and restores the previous area on release or
loss of context. AF-S excludes Dynamic-area; AF-C excludes Pinpoint; manual
focus and unknown focus modes decline. A different area selected elsewhere
is preserved. Failed or currently unavailable restoration remains pending
and blocks another hold until it can finish or an external change supersedes
it. Pixel-shift activity blocks activation. Very short presses can be missed.

This is five native Z7 buttons, not a port of the Z 7II's additional-button
framework. The read-only Z 7II MIT reference informed the None-assignment
constraint; its addresses were not reused.

### Z7 evidence

Stock C 3.80 was extracted locally from the existing private container.
Stock MAIN SHA-256:
`e6df1764323fb1c287159dd3ce1c84ac93c72b96ba6eb09c070295c093fecbff`.

| Button | f2 property | Role page | None row | Switch word / mask |
|---|---|---|---|---|
| Fn1 | 0x1048 | 0x162 | 41 | 0xA1F90AA4 / 0x4000 |
| Fn2 | 0x104C | 0x165 | 41 | 0xA1F90ACC / 0x4000 |
| AF-ON | 0x1050 | 0x168 | 9 | 0xA1F90AA4 / 0x200000 |
| Sub-selector center | 0x1054 | 0x16C | 22 | 0xA1F90ACC / 0x8000 |
| Movie record | 0x1057 | 0x16E | 24 | 0xA1F90AB8 / 0x2000 |

These are original-Z7 bindings from `AF_SHORTCUT_RESEARCH.md` and private
`20261209-native-placement/f2-roles/` research (stock disassembly,
`fingerprints.json`, native QEMU tables and the 35-check insertion probe).
Every relied-on menu/code fingerprint is checked before publication. A
mismatch leaves the stock lists and runtime inactive. Page zero is borrowed
only for the value page and returned to the other module pages afterward.

### Fast checks

Stage-1 build: `.private/builds/f2-stage1c/Z7APP.BIN`, 150,488 bytes,
SHA-256 `24a72f11eb20f4fc17739eebe67a09c60841b5f6342686e45d2515a1add15fb3`;
two compilations were byte-identical.

- `tools/audit_z7_af_area_roles.py`: 11 compiled ARM/Unicorn tests pass on
  this exact module (five buttons, focus restrictions, context/assignment,
  external changes, reset, restore retry, persistence, reserved-kind refusal).
  Services and switch states are supplied, not physical inputs.
- Existing `tools/audit_z7_af_on_function.py`: 149 checks pass, including
  exact combined-module dispatcher behavior and 54 stock fingerprints.
- Root `unittest discover -s tests -q`: 303 tests, OK, 22 skipped; 62.5 s.
  The 11 new compiled tests ran with `Z7_F2_MODULE` set. This is not the
  complete pixel/capture/display gate suite.
- Local Graphify code extraction refreshed; generated graph stays ignored.

QEMU pictures and exact final artifact are recorded in stage 3 below.
No physical camera/card, update acceptance, flash writer or recovery was tested.

## Stage 2: AF-area mode + AF-ON deferred

The requested evidence threshold is not met, so this role is not in any
published list and kind 2 records are rejected. It cannot activate even if
an old WIP record contains that kind. Internal kind/label space remains
reserved; no camera behavior is claimed for it.

What is established on original-Z7 stock C 3.80:

- Fn1, Fn2, AF-ON and sub-selector center each have a native AF-ON row;
  its handler writes value 8 to 0x1048/0x104C/0x1050/0x1054 respectively.
  Executing those four stock handlers and all five None handlers in Unicorn
  confirms the property writes (nine checks, property service supplied).
  Movie record's native list has no AF-ON row.
- Stock button handler 0x10060A38 posts AF-ON down/up slots 4/5 through
  0x1005F83C for its bound AF input. The native down/up callbacks are
  0x100609C7/0x100609B7. This does not establish the whole per-button
  assignment-to-input binding or the physical AF lifecycle.
- The December 9 QEMU probe set Fn1 to native AF-ON and read it back, but
  its synthetic presses did not reach 0x10060A38. Its property success is
  not evidence of autofocus activation. The Z 7II reference also leaves
  this variant unimplemented; its None-only activation path is insufficient.

Still missing: a traced native activation path for each supported button
that establishes area selection before AF starts, balanced AF start/stop
ownership through release/cancellation, and proof that AF honors the area
change while already running. The WIP changed area on the next GUI tick,
after Nikon could already start AF, so assigning value 8 is not enough.
The existing AF-ON-only dispatcher hook does not prove Fn1/Fn2/sub-selector
timing. New native path research and a separately authorized camera trial
are needed before enabling this variant. No AF-ON input hooks were added.

## Stage 3: final artifact and QEMU pages

Private deliverable directory in the main checkout:
`.private/builds/20261211-z7-f2roles/`.

- `Z7APP.BIN`: 150,488 bytes, SHA-256
  `24a72f11eb20f4fc17739eebe67a09c60841b5f6342686e45d2515a1add15fb3`.
  `SHA256.txt` and `module.json` accompany it. The final `--wonderlantern`
  build reproduces the stage-1 tested packet exactly, including after the
  stage-2 comments and build-metadata clarification.
- `qemu/`: 25 screenshots, the harness source, and `result.json` with all
  **32 checks passed**, bound to the final module's hash. All five role lists,
  value pages, overview assignments, selected-role markers and None clearing
  were exercised through native menu keys. Fn1 exercises all six choices and
  its added seventh page; the other buttons exercise Wide-area (L).
- Final `af-area-roles-audit.json`: **16 compiled ARM tests passed** (adds
  f9 precedence, overlapping-button behavior, pixel-shift blocking, native
  reassignment during a hold and failed apply). The stage-1 root suite and
  149-check f9 audit remain applicable: the module bytes are identical.
- The emulator-only display host was rebuilt from this worktree and verified
  by the repo tooling before boot. Its MAIN SHA-256 is
  `24b2074559ca6089432011d98a72193f81e112c2621aee2aa0ed1359febfa7ce`.
  Assisted QEMU supplies module-file services and synthetic hardware state.
  The first attempted run rejected an older host report; it is not counted.

The 32 checks establish menu behavior. The ARM tests supply property/file
services and switch words; they do not establish physical autofocus or key
timing. No 25-minute gate suites were run.

### Still needs the camera

Verify each of the five physical controls while shooting: fresh press,
short/long hold, release restoration, AF-S/AF-C restrictions, interaction
with shutter AF and f9, and menu/playback/movie transitions. Measure whether
GUI polling misses ordinary short presses or delays release restoration.
Confirm saved assignment reload and Nikon Reset custom settings on hardware,
including sleep/wake. The extra lens controls and multi-selector center have
no verified original-Z7 runtime binding in this feature.

The AF-ON variant additionally needs the stage-2 activation evidence before
any trial. This artifact is an offline candidate, not installation or recovery
clearance. No camera/card access, firmware download, flash, push, or GPL code
incorporation was performed. Existing separately licensed QEMU tooling was used
without changing it.
