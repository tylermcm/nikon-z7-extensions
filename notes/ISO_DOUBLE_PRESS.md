# Auto ISO double-press - original Nikon Z7 C 3.80

Independent module port of **WonderLantern/wonder-lantern-z7 (MIT), commit
2f61604**. Tyler started this Z7 project from WonderLantern's earlier work.
The gesture timing, native Auto ISO property and f8 placement follow:

- [iso_double_click_z7.py](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/iso_double_click_z7.py)
- [iso_double_click_menu_z7.py](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/iso_double_click_menu_z7.py)
- [test_iso_double_click.py](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/tests/test_iso_double_click.py)
- [SIDELOADING.md](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/docs/SIDELOADING.md)

This is independent C module code, not WonderLantern's release. Existing component
MIT notices/licenses remain intact. WonderLantern's complete copyright and MIT
permission notice is retained in
[`iso_double_press.LICENSE`](../z7-native-modules/plugins/iso_double_press.LICENSE)
for the f8 port and its adapted tests. Nikon firmware and generated artifacts remain
private. No host, EG, MAIN, card or camera was changed.

## Behavior and module route

Build flag: `tools/build_z7_lcd_volatile.py --iso-double-press`; C flag:
`Z7_ISO_DOUBLE_PRESS`. The standalone profile includes the existing persistent
LCD/histogram module. The setting starts **OFF**. Native Custom Settings group f
gets **f8 Auto ISO double-press**, appended after f7. OK/right toggles OFF/ON
in place; there is no submenu arrow. Nikon's own value/code images and
`nikon_row_style.h` provide the native face 16, 75%-width row appearance.

When ON in photo P/S/A/M, two short ISO presses toggle native photo Auto ISO
(property `0x508`) through Nikon's getter/setter `0x104065A4`/`0x104065B0`.
Each hold must be at most 250 ms. Both the second press and its release must be
within 350 ms of the first release. A single press retains Nikon's ordinary ISO
behavior; the module never consumes, delays, replays or writes any native input.
Long holds, other sampled switch changes, command-dial movement, menu/eligibility
exclusions, exposure-mode changes and movie mode cancel a pair. It does not
implement WonderLantern's movie-M shortcut, because this task specifies photos.
An invalid native Auto ISO value is refused, and writes have readback checks.

The module uses the existing after-GUI-update callback and reads Nikon's switch
object at `0xA1F90AA0` (ISO: SW1 current `0xA1F90AB8`, bit `0x20000000`). This is
the read-only polling route already used by `af_shortcut_runtime.h`, not the
upstream ROM hook at `0x1012C5AC`. Every eligible GUI update samples before the histogram
throttle. OFF and the active Nikon menu task return before any native time or
shooting-eligibility query. It needs an observed released baseline and cancels after a sample gap
over 100 ms. **Presses shorter than one GUI update can be missed.** Physical
response time, LCD/EVF scheduling and cancellation between samples require a
camera test; the offline checks do not establish those properties.

Publication verifies 14 stock code/data windows, including ISO switch mapping,
switch layout/getter, native eligibility/time/scalar entrypoints, the group-5
catalogue and the Auto ISO descriptor pointing to `0xA24E3278`. It also checks the
native list object/metadata, complete 51-row controls/maps and callback table.
A mismatch leaves the row unpublished and the gesture inactive. Only RAM page
metadata and callbacks are swapped; all 51 original records/maps remain in order.
The native shooting-key callback at `0xA1829B0C` is untouched.
The copied group identity makes Nikon's refresh clear the original f7 widgets.
The paint callback restores f7 using Nikon's independently verified decision at
`0x104EE1AE..0x104EE24E`: property `0x106E`, default 1, native value images
`0x2E2/0x2E3` and plain/starred f7 images `0x76D/0x7AF`. That code window and the
native scalar-list entry are fingerprinted too. The f8 primary label chain is
invalidated along with its child widgets so OFF/ON and the changed marker redraw.

The row uses the existing f7 group identity (`0x1979`) so Nikon's stock group
classifier admits it without a ROM-table patch. Its displayed f8 badge is set
by the RAM paint callback. My Menu/Recent settings and Nikon's Reset custom
settings do not manage this extension setting. Label slot 50 and settings flag
bit 2 (`4`) are local reservations for the coordinator to reconcile when merging
all seven feature branches. A competing owner of page `0x127` fails closed;
the coordinator must compose the row into the shared list for a combined build.

## Persistence

Uses `Z7_SETTINGS_PERSISTENCE`, `persistence_commit` and the existing quiet-worker,
CRC-protected, two-slot journal with readback verification. This profile stores
its display preferences plus the f8 flag in `Z7ISO0.DAT`/`Z7ISO1.DAT`, preserving
existing Z7DSP/Z7CFG journals. No `Z7MENU.DAT` or Nikon journal padding is used.
Missing slots default OFF. Existing bad records/loading errors keep persistence
blocked according to the existing policy. No write occurs in the key/menu paint
callback. Old builds reject the added flag, so separate paths prevent them from
overwriting this profile's setting. The independent profile starts with its own
display defaults; merging into a combined settings schema remains coordinator work.

Translation of the relevant upstream Chinese SIDELOADING text: f8 supports
successive short ISO presses to switch Auto ISO. The upstream card module loads
a14/d9/d12/f8/f9/f10 into owned RAM from a 32-byte Z7MENU.DAT with two CRC/sequence
records; it writes the older record and reopens it to verify. Missing or two
invalid records use defaults and allow session-only edits. That file transport
is deliberately replaced here by this project's existing persistence system.

## Verification and private evidence

Final build: `.private/builds/20261208-wl-iso-f8-09/candidate/`, 25,656 bytes.
Z7APP.BIN SHA-256:
`27aa6662632256c398daac0ac813fde156e1a2bcb03ce8c8610fc6d0ec45eea9`.
Builder compiles twice and compares bytes, symbols and function records.

- Exact stock MAIN SHA-256:
  `e6df1764323fb1c287159dd3ce1c84ac93c72b96ba6eb09c070295c093fecbff`.
  Address translation uses BASE `0x10020000`, ROM data `0x11E9C214` to RAM
  `0xA1800000`. The stock bytes remain private.
- `audit_z7_iso_double_press.py`: **115 checks** on the exact final compiled,
  relocated module. Real native scalar getter executes; clock, sampled switches,
  mode/eligibility services, setter OS boundary and native drawing/widget APIs
  for isolated menu metadata cases are supplied. Includes all
  51 original rows, f7/f8 values and badges under both native f7 states, fingerprint rejection, native input bytes unchanged,
  OFF/single/double/hold/slow/dial/other-button/context/wrap cases, setter readback,
  compiled menu OFF/ON changes with dirty revision publication, enabled payload
  encoding and two-slot ON/OFF restoration with corrupt-newest
  fallback. These are isolated instruction checks, not physical scheduling proof.
- Root unit suite: **285 tests, OK, 4 existing compiler-dependent skips**;
  all **12 new f8 tests pass**. The complete root suite was rerun on the final build.
- Existing `--settings-label-refresh` profile before and after: byte-identical,
  SHA-256 `5e62ce53def1a8de4cf789bb4f3b03fb51791943501a11da6ca4be44b4e77349`.
- `measure_z7_menu_value_width.py` measurement module/QEMU ink analysis:
  Card x615-689 (75 px), OFF x625-681 (57 px), ON x635-670 (36 px), all pass.
  Private proof: build 02 `value-width.json` and
  `width/render/shutter-sound-page.png`. Its broad settings probe was stopped
  after the measurement frame; unrelated pixel-menu checks were not completed.
- QEMU row/toggle evidence is recorded by `probe_z7_iso_double_press.py`.
  **2 native-key checks + 3 pixel checks pass** on the final module. PNGs in
  build 09: `qemu/f8-off.png`, `qemu/f8-on.png`, `qemu/f8-off-again.png`.
  The pixel checks verify the ON/OFF value ink and preservation of f7's native
  badge foreground. Both OFF/ON captures were also inspected directly.
  It reuses the existing `20261124-host-display-current-01` host bytes, independently
  rebuilt identical. Refreshed proof metadata in build 02 changes only recorded
  source/toolchain identity; no host code change is needed for f8.
- Graphify AST graph refreshed locally and ignored. Extraction warnings about
  existing preprocessor-heavy C and missing optional PDF extraction are not C
  compiler failures.

## Reproduce

Use the main checkout's `.venv/Scripts/python.exe` by absolute path. In this
isolated worktree the build was invoked by importing `build_z7_lcd_volatile`,
pointing `ZIG` at the main checkout's existing Zig, `build_z7_module.ROOT` at the
private build directory for compiler scratch, and `prepare_flash_review.ROOT` at
the main checkout to admit its `.private/builds` output. Source ROOT/SDK stayed
in this worktree. No main-checkout source was edited. The normal coordinator
build from the main root needs no such path binding.

Run the offline audit with `--stock STOCK --module BUILD/candidate --output JSON`.
Set `Z7_ISO_MODULE=BUILD/candidate` and `Z7_ISO_STOCK=STOCK` for the 12 unit tests
(`python -m unittest discover -s tests -p test_iso_double_press.py`). For QEMU:
`probe_z7_iso_double_press.py --host EXISTING_HOST_PROOF --module BUILD/candidate
--lab-root MAIN_CHECKOUT --output NEW_PRIVATE_DIRECTORY`.

## Future camera test steps - only after separate authorization

No camera trial or card staging is authorized by this work. A later exact-candidate
installation/recovery assessment is still required; sideload only, retain the
currently installed host. Emulator success says nothing about update acceptance
or physical recovery.

1. Establish the ordinary ISO-button and ISO+command-dial behavior with f8 OFF;
   check Auto ISO in Photo shooting > ISO sensitivity settings. Confirm f8 is OFF
   on a clean profile, appears last in group f, and values fit on LCD and EVF.
2. Set f8 ON. In photo P/S/A/M, press ISO once and release: Auto ISO must remain
   unchanged and Nikon's ISO display/dials must behave normally.
3. Two approximately 60-100 ms presses, separated by 80-120 ms: inspect Nikon's
   Auto ISO setting, then repeat to toggle it back. Try normal rapid tapping
   on both LCD and EVF; record any missed taps or lag before repeating.
4. Check long holds, slow pairs, ISO+each command dial, an intervening other key,
   menu/playback entry and exposure-mode changes. None should toggle Auto ISO.
   Check movie mode separately; f8 must never change movie Auto ISO.
5. Leave f8 ON, wait for the persistence status to settle, switch off for at least
   ten seconds, restart and inspect f8. Repeat OFF. Test card changes, wake,
   U1/U2/U3 and native reset separately; do not infer them from a rapid restart.
6. Stop on unexpected toggles, lockup or altered Nikon single-press/dial behavior;
   retain the exact module and logs. Do not retry a freeze merely for evidence.

Unverified: physical press timing/GUI sampling, full LCD/EVF lifecycle,
concurrent producer snapshots, real card durability and shutdown, U banks,
reset integration, installation and recovery. No owner decision is needed for
this offline branch; future camera testing needs its own explicit authorization.
