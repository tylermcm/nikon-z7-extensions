# Wide-area AF detection (Custom Setting a15), original Z7 C 3.80

| | |
| --- | --- |
| Status | Not camera-tested; offline audit and QEMU only |
| Build flag | `--wide-af-detect` (= `--raw-menu` + a15), `Z7_WIDE_AF_DETECT` |
| Menu | Custom Settings > a Autofocus > a15 Wide-area AF detection, OFF / ON, default OFF |
| Saved in | `A:\Z7WAD.DAT` (16 bytes, settings persistence) |
| Sideload only | Everything runs from the card module; no body firmware or host change |

Port of WonderLantern's "Wide-area AF detection" (their Custom Setting a14)
from [WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7)
(MIT), commit `2f61604`. Ours is Custom Setting **a15**, because a14 is our
Trap focus. Their sources:

- [`src/z7_extensions/features/wide_area_af_z7.S`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/wide_area_af_z7.S)
  (the six detection adapters and `af_validate_roi` are ported instruction for
  instruction into `z7-native-modules/plugins/wide_af_detect_adapters.S`; the
  AF, display and outline adapters are rewritten as module C, see below)
- [`src/z7_extensions/features/wide_area_af_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/wide_area_af_z7.py)
  (their site list and byte checks)
- [`src/z7_extensions/features/settings_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/settings_z7.py)
- [`docs/SIDELOADING.md`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/docs/SIDELOADING.md)

## What it does

- Default OFF. OFF leaves every Nikon pointer as it is: stock behavior.
- ON: Wide-area AF (L) follows a4 (face and eye, face only, animal, or off).
  Detection runs inside the L box. Nikon's subject box shows when a subject is
  inside the L box, and AF uses that subject. The L box is red until focus and
  turns green when focus is confirmed.
- With a4 off, the subject gone or outside the L box, or an invalid result,
  only the plain L box shows and AF works as Nikon's Wide-area L.
- Other AF-area modes are not touched.

Upstream reports it camera-verified on the Z7 C 3.80 (their 2026-12-04 note).

## Files

| File | What |
| --- | --- |
| `z7-native-modules/plugins/wide_af_detect.h` | runtime: checks, copies, slot install, result filter, display and outline wrappers, `Z7WAD.DAT` |
| `z7-native-modules/plugins/wide_af_detect_menu.h` | the a15 row in Starlight's Custom Settings list copy |
| `z7-native-modules/plugins/wide_af_detect_adapters.S` | WonderLantern's detection adapters (assembled by the generator only) |
| `z7-native-modules/plugins/wide_af_detect_spans.h` | GENERATED: ROM ranges, hashes, escapes, overlays, adapter bytes |
| `z7-native-modules/plugins/lcd_wide_af_detect_checkpoint.c` | build entry (`Z7_WIDE_AF_DETECT` + the raw-menu line) |
| `tools/gen_z7_wide_af_detect.py` | span generator (`--check` compares the committed header) |
| `tools/audit_z7_wide_af_detect.py` | offline audit |

Small marked edits: `starlight_menu.h` (`SLV_WAD_ROWS`, paint/enter calls,
copy-loop skip, `wad_prepare`, `z7_wad_menu` publish),
`combined_display.c` (`z7_wad_prepare()` at module start),
`examples/display_persistence_policy.h` (`z7_wad_worker()`), and the
builder flag in `tools/build_z7_lcd_volatile.py`.

## How upstream hooks it, and what we do instead

Their flashed loader patches 13 sites in Nikon's ROM code. All 13 site byte
patterns match our stock MAIN. We may not patch ROM (sideload only, no host
change), so each site got a module-side route:

| Upstream adapter | ROM site | Role | Our route |
| --- | --- | --- | --- |
| `cv_wide_animal_stage` | `0x10073CFE` | animal detection job also for Wide-L | RAM copy of the front-end task, overlay → ported adapter |
| `cv_submit_wide_roi` | `0x10073F96` | L-box center on the detection request | same copy, overlay → ported adapter |
| `cv_wide_video_window` | `0x100B734A` | window-size decision includes Wide-L | RAM copy of the window handler, overlay → ported adapter |
| `cv_wide_detection_window` | `0x100B8F12` | center the detection window on the L box | RAM copy of the window code, overlay → ported adapter |
| `cv_keep_wide_subject` | `0x100BB242` | keep subject processing across Wide-L frames | RAM copy of the CV subject task, overlay → ported adapter |
| `cv_route_wide_subject` | `0x100BB310` | route Wide-L candidates as subjects | same copy, overlay → ported adapter |
| `af_select_subject` | `0x10169E56` | AF target = first subject, only if inside the L box | **result filter** (below) |
| `af_preview_job` | `0x1016A0A6` | frame ROI to the target builder (live AF path) | not needed: the filter already applied the L box |
| `af_frame_job` | `0x1016B27C` | frame ROI to the target builder (display path) | not needed, same reason |
| `af_publish_subject` | `0x1016E01A` | AF result getter reports the subject rectangle | **not ported** (no RAM route; see Differences) |
| `af_display_mode` | `0x1036629C` | display classifies an in-box subject like Auto-area | **display notify wrapper** (below) |
| `af_display_position` | `0x10365D74` | display uses the subject position | same wrapper |
| `af_draw_wide_outline` | `0x10436A24` | append the L outline, red/green | **drawer wrapper** (below) |

### Relocated copies (the six detection sites)

The module runs **copies** of four contiguous ROM ranges from its own RAM and
points Nikon's RAM function slots at the copies. Z7APP.BIN carries no Nikon
code: only ROM addresses, lengths, hashes and patch descriptions
(`wide_af_detect_spans.h`, made by `tools/gen_z7_wide_af_detect.py` from
the stock image).

| Copy | ROM entries (RAM slots point here) |
| --- | --- |
| frontend | `0x10074288` (front-end task, slot `0xA2558AF4`) and its callees `0x1007406C`, `0x10073FAE`, `0x10073B2C` |
| video | `0x100B722E` (7 CV handler-table slots) |
| window | `0x100B900C` (4 slots), `0x100B9166` (3 slots), `0x100B8ED6` |
| subject | `0x100BB5DC` (CV subject task, slot `0xA261C75C`) with `0x100BB210`, `0x100BAC7C`, `0x100BAA0E` |

At module start (`z7_wad_prepare`): the four ranges and 26 more ROM/data
regions are checked by FNV-1a; only on a full match are the ranges copied
(same 4-byte alignment as ROM, so PC-relative loads and TBB tables stay
valid), the 155 calls and branches that leave a range re-pointed through
8-byte `ldr.w pc, [pc]` stubs, the seven site overlays written (six `b.w` to
the adapters, one `bl` to the result filter), the adapters copied after the
stubs, and the buffer published (D-cache clean, I-cache and predictor
invalidate, `dsb`/`isb`), as Starlight's camera-verified relocated worker
does. The buffer is 12,224 bytes of module RAM (`wad_code`). Each adapter's
`resume 0xADDR` (WonderLantern's way back into ROM) is a `b.w` to ADDR's
place in the copy.

### Result filter (their `af_select_subject`)

Both AF paths (live preview and display packet) read detection results from
one list whose only writer, `0x1016E18E`, is called once, from `0x100BAC6E`
in the CV publisher. In the copy that call goes to `z7_wad_ring`: in
Wide-area L with a4 on, for a frame that is itself Wide-area L, it copies the
0x610-byte result, keeps the first subject (count 1) when its center is inside
the frame's L box (`frame + 0xE4`, WonderLantern's `af_subject_inside_roi`
test), else reports "no subject" (status, type and count 0), and hands the
copy to Nikon's writer. Nikon's block is never written. Every other case
passes Nikon's block through unchanged.

### Display (their two display patches)

Nikon notifies the display through RAM callback `0xA18B6108` (stock
`0x1042B19B`, event `0x4370001`, packet `0xA2367974`). `z7_wad_notify` runs
WonderLantern's `af_display_subject` test on the packet and, when it passes,
writes mode 6 (Auto-area) into the packet's mode byte (`+0x44`) before calling
Nikon's handler. Nikon's display code then classifies and places the subject
as upstream's two patched branches do (their resume addresses `0x103662C5`
and `0x10365D91` are the mode-6 targets of Nikon's own tests).

### L outline (their `af_draw_wide_outline`)

Drawer slot `0xA181B998` (stock `0x10523C9D`) gets `z7_wad_draw`: Nikon's
drawer runs first with the same five arguments; when it returns 0, the call
came from `0x1043691C`'s subject draw (return address `0x10436A31`) and the
packet was marked, `z7_wad_outline` appends the L outline with
WonderLantern's steps (geometry `0x10365542`, palette `0x1048895A`, clip
`0x104641F0`, add `0x105245D4`). Palette 1 (red) until focus; 2 (green) when
the packet's focus result is 2 and its valid word is set.

### Install, OFF and fall-back

- 16 RAM slots and the two display slots move **all or none**
  (`z7_wad_apply`, compare-and-swap, from the module worker and from OK on
  the row). ON waits until every slot holds Nikon's value (both AF tasks have
  started); the subject task's slot goes first (its copy holds the filter),
  then the two wrappers, then the detection slots. OFF goes back in reverse.
- Anything else in any slot (another module, or a firmware that moved a
  slot) puts Nikon's values back everywhere and installs nothing.
- Any fingerprint mismatch at start: nothing is copied, nothing is ever
  installed, `z7_wad_refused` names the first failing check (1-4 spans,
  5.. regions). The row still toggles, with no effect.

### Differences from upstream

- **Nikon's own subject branch runs.** With the filtered result, Nikon's
  target builder (`0x10169DC6`) takes its normal subject branch. It sets the
  same count (1), type and rectangle as upstream's Wide-L branch, but it also
  sets the builder's four flags `+0x298..+0x2A4` to 1 where upstream's branch
  leaves them 0, and on "no subject" its no-subject branch also copies the
  count (0) to a global word `+0x30C` that upstream's fall-back skips. Meaning
  unknown; the camera test checks that focus lands on the subject.
- **`af_publish_subject` not ported.** Upstream also makes Nikon's AF result
  getter (`0x1016DFD0`) report the subject rectangle in Wide-L. That function
  has no RAM route from the module, and its caller re-checks mode 6, so with
  the display wrapper the displayed subject is unaffected. What else reads
  that rectangle is unknown.
- **Display mode is a packet write.** The packet is shared by the AF task
  (writer) and the GUI task (reader); the module writes the mode byte right
  before Nikon posts the packet, inside Nikon's own notify call. If Nikon
  rewrites the packet between frames the subject box may flicker: watch for
  it on the camera.

## Menu

a15 is row 14 of Starlight's copy of Nikon's Custom Settings list, right after
a14 (so d9 is row 30, and d13, f9 and f10 move down one when merged; they
count a15 through `SLV_INDEX` / `SLV_WAD_ROWS`). It copies a13's row record
and group id (`0x19C1`), label slot 51 "Wide-area AF detection", Nikon row
look (`nikon_row_style.h`), Nikon's OFF / ON value images, no arrow.

Code column: C 3.80's image table has "a14" (`0xB2E`, `0xB2F`) but no "a15"
image, and Z7APP.BIN ships no Nikon art, so the code shows the **text "a15"**
from label slot 57 in group a's color, laid out in the row face at 54% width
so it fills the code column as Nikon's codes do (35 px; "a14" is 36 px). Its
stroke is lighter than Nikon's code images.

## Checks

Fast checks only; the camera is the real test.

- **Build.** `--wide-af-detect` builds
  `.private/builds/20261208-wl-wide-af-detect-03/Z7APP.BIN`, 115,592 bytes,
  SHA-256 `8859b46effa0378c089083f955e278ec096db8b4e56e9386e8bbc8ecb893401c`.
  `tools/gen_z7_wide_af_detect.py --check`: the committed span table matches
  the stock image.
- **Other builds unchanged.** Six existing profiles rebuilt before and after
  the change are byte-identical: `--af-buttons` (`e33474d1…`),
  `--histogram-presets` (`f97ba8b4…`), `--inverted-playback` (`9ee04c4a…`),
  `--raw-menu` (`0e088948…`), `--starlight` (`a10bf52a…`) and `--trap-fire`
  (`a194c556…`) (`.private/builds/20261208-wl-wide-af-detect-01/identity/`);
  raw-menu and trap-fire again after the last menu change
  (`20261208-wl-wide-af-detect-03/identity-*`).
- **Values fit "Card".** `tools/measure_z7_menu_value_width.py`: Card 75 px,
  OFF 57 px, ON 36 px (`value-width.json`). The tool's built-in emulator host
  now fails the probe's host check, so it ran with
  `20261204-trap-dry-host-01` (same main image) through a wrapper; the tool
  itself is unchanged.
- **Offline audit** `tools/audit_z7_wide_af_detect.py`: 149 of 149 checks
  pass (`audit-01.json`, 529 s). It loads the built module through the
  original-Z7 host loader in the Unicorn fixture f10's audit uses:
  - static (11): the span table, hashes and 26 fingerprints match the stock
    image; the six adapters and `af_validate_roi` are WonderLantern's source
    line for line; in a reference copy built from the table, every
    instruction the copies can reach (1,853) is Nikon's byte for byte, or a
    call or branch (155) that reaches the same ROM target through its stub,
    or one of the 7 overlays; bytes differ from ROM only there; overlays
    reach their adapters; the adapters' 10 exits land on the copies of
    exactly WonderLantern's resume addresses and call only their helpers;
    the module's own buffer after load equals the reference copy;
  - install (18): checked at load, no slot touched at load; OFF moves
    nothing; ON waits while any slot is unregistered; ON installs all 18 in
    order (filter, wrappers, detection) and once; OFF restores all 18 in
    reverse; a foreign value in a video, subject, notify or drawer slot
    installs nothing; a foreign value after install puts Nikon's values back;
    an unpublished row installs nothing;
  - fall-back (32): a changed byte in each of the 4 spans (5 sites) and in
    each of the 26 fingerprinted regions refuses with the right number,
    copies nothing and installs nothing;
  - result filter (22), entered through the copy's own stub with Nikon's
    writer recorded: in-box subject kept as the only one; outside left /
    below, status 1 / 2, type 0 / 4, count 0, invalid and empty L box give
    "no subject"; center on the edge, on the corner and negative coordinates
    kept; animal kept; OFF, Auto-area, Single-point, a4 off, a4 4, a frame
    that is not Wide-L and an unpublished row pass Nikon's block through;
    Nikon's block never written;
  - display (20): marked Auto-area for a4 1, 2, 3; not marked when OFF, for
    packet modes 6 and 1, live area not Wide-L, a4 off or different from the
    packet's, tracking, status 0 or 4, two targets, no subject, zero frame
    size, flat or inverted box; other events and packets forwarded
    untouched; Nikon's handler always called once with the same arguments;
  - outline (21): Nikon's drawer first with the same five arguments, then
    WonderLantern's steps in order with their arguments; red (palette 1)
    before focus, green (2) only with focus result 2 and the valid word;
    no outline for another caller, an unmarked packet, mode 4, record types
    4 and 7, 42 lines, OFF, wrong lines pointer, empty geometry or a failed
    clip; Nikon's non-zero result returned untouched;
  - menu (9): 54 rows with Nikon's 51 in order around a14, a15 and d9; a15's
    record, label slot, group ids, events; OK installs and OFF restores;
  - saved value (16): good, missing and six kinds of damaged `Z7WAD.DAT`,
    install from the saved value, save timing, no rewrite of an unchanged
    value, Starlight's file untouched.
- **Unit tests.** 273 run: 267 pass, 4 skipped, 2 fail: the two
  `test_card_inspection` backup tests that fail only inside a worktree whose
  `.private` is a junction; all 8 of that file pass in the main checkout.
  No test touches this feature.
- **QEMU** (`z7-qemu`, original Z7 C 3.80 host, emulator only), 16 of 16
  checks. As for f10, the walk tool cannot run the full module, so it runs a
  probe module built from the same sources with Starlight, a14, the Nikon
  row look and a15 (69,892 bytes, `0b13a32c…`, `qemu-probe/` with the walk
  `walk.py`, a copy of `tools/probe_z7_display_module.py` with an a15
  section). Screenshots in `20261208-wl-wide-af-detect-03/qemu-01/`:
  - `a15-row-OFF.png`, `a15-row-ON.png`: a15 after a14, OFF and ON, label
    "Wide-area AF detection", code "a15" 35 px wide at x 78-112 (Nikon's a14:
    36 px at 78-113).
  - `a15-up-to-a14.png`, `a15-up-to-a13.png`, `a15-refocused.png`,
    `a15-row-OFF-again.png`, `a15-ok-*`: cursor moves and OK both ways.
  - In QEMU both AF tasks register: all 18 slots hold Nikon's values at
    boot, the fingerprints match (state 1, nothing refused), OK ON swaps all
    18 to the module's copies and wrappers, OK OFF puts all 18 back. The
    emulator kept running with them installed through the menu and playback
    (`playback-a15-on.png`, `shooting-a15-on*.png`: the second Play stayed on
    "No memory card.").
  - What QEMU cannot show: no detection or AF runs in the emulator (no lens
    or sensor; the AF-area word reads 0), so the filter, display and outline
    counters stay 0. AF behavior is camera-only.
  - Saves count as errors in QEMU, whose file service is read-only.
  - Nikon's list hides a13 in QEMU (no lens): Down from a12 goes to a14.
  - Build 01's `qemu-01/` shows the first code text, in the label font
    (59 px, runs into the row name); build 02's, at the row look's 75%
    (50 px, still touches it). Build 03 lays it out at 54%.

Not checked anywhere but the camera: everything AF does with a15 ON
(detection inside the L box, the subject box, focus on the subject, the
red/green outline, movie mode, frame rate), whether `0xA24F3D60` and
`0xA24F1784` are the live AF-area and a4 values on the body, the effect of
the differences above, and saving and loading `Z7WAD.DAT` on a card.

## Camera steps

Staging needs the owner's own approval. Use a lens with AF.

1. Custom Settings > a: a15 Wide-area AF detection comes after a14 and shows
   OFF with the code "a15". Press OK: ON. Look at a13's and a14's codes right
   after OK (rows that borrow a13's id can lose the code drawing until the
   cursor moves; QEMU showed this after OK on d9 and f10; in QEMU a13 is
   hidden, so it could not be seen for a15).
2. AF-area mode Wide-area AF (L), a4 Face and eye detection on, AF-C.
   - A face inside the L box: Nikon's face (or eye) box shows; the L box is
     red. Half-press: focus lands on the face and the L box turns green.
   - The face outside the L box: no face box, the plain L box, AF as Nikon's
     Wide-area L.
   - Move the L box onto the face: the face box comes back.
3. Same with a4 Face detection on, and with Animal detection on (a dog or
   cat, or a photo of one).
4. a4 Off: plain Wide-area L.
5. AF-S, and movie mode (Wide-area L there too): same checks; note any
   flicker of the subject box, AF hunting, slower live view or a freeze.
6. Other AF-area modes (Auto-area, Single-point, Wide-area S): unchanged.
7. a15 OFF: Wide-area L is Nikon's again (no subject box).
8. a15 ON, power off and on: still ON (`A:\Z7WAD.DAT`).

## Owner choices

- The code column: condensed text "a15" (no Nikon image exists; compare
  `a15-row-ON.png` with a14 above it), or leave it blank.
- The lost code drawing on the row above after OK is shared with a14, d9 and
  f10; d13's `fdm_look_keep` fix could be applied to those rows in a later
  change (it changes those builds' bytes).
- Whether `af_publish_subject`'s effect is needed, after the camera test.
