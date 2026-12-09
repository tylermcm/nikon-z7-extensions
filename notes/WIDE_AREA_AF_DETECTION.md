# Wide-area AF detection (Custom Setting a15), original Z7 C 3.80

Status: **research in progress (WIP).** Nothing built yet. Not run on a camera.

Port of WonderLantern's "Wide-area AF detection" (their Custom Setting a14)
from [WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7)
(MIT), commit `2f61604`. Ours is Custom Setting **a15**, because a14 is our
Trap focus. Their sources:

- [`src/z7_extensions/features/wide_area_af_z7.S`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/wide_area_af_z7.S)
- [`src/z7_extensions/features/wide_area_af_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/wide_area_af_z7.py)
- [`src/z7_extensions/features/settings_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/settings_z7.py)
- [`docs/SIDELOADING.md`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/docs/SIDELOADING.md) (Chinese; the a14 parts are summarized below)

## What the feature does (upstream behavior)

- Default OFF.
- ON: Wide-area AF (L) follows a4 (face and eye, face only, animal, or off).
  Detection runs inside the L box. Nikon's subject box shows when a subject is
  inside the L box. The L box is red until focus and turns green when focus is
  confirmed.
- With a4 off, the subject gone, or an invalid result, only the plain L box shows.

Upstream reports it camera-verified on the Z7 C 3.80 (their 2026-12-04 note).

## How upstream hooks it

Their flashed loader patches 13 sites in Nikon's ROM code (6 of them 4-byte
windows reached by near trampolines). All 13 site byte patterns match our stock
MAIN (`.private/builds/20261020-laptop-01/stock-main.bin`), checked Dec 8.

| Upstream adapter | ROM site | Role |
| --- | --- | --- |
| `cv_wide_animal_stage` | `0x10073CFE` | animal detection job also for Wide-L |
| `cv_submit_wide_roi` | `0x10073F96` | record the L-box center on the detection request |
| `cv_wide_video_window` | `0x100B734A` | detection window-size decision includes Wide-L |
| `cv_wide_detection_window` | `0x100B8F12` | center the detection window on the L box |
| `cv_keep_wide_subject` | `0x100BB242` | keep subject processing across Wide-L frames |
| `cv_route_wide_subject` | `0x100BB310` | route Wide-L candidates as subjects |
| `af_select_subject` | `0x10169E56` | AF target = first subject, only if inside the L box |
| `af_preview_job` | `0x1016A0A6` | pass the frame ROI to the target builder (live AF path) |
| `af_frame_job` | `0x1016B27C` | pass the frame ROI to the target builder (display packet path) |
| `af_publish_subject` | `0x1016E01A` | AF result getter reports the subject rectangle |
| `af_display_mode` | `0x1036629C` | display classifies an in-box subject like Auto-area |
| `af_display_position` | `0x10365D74` | display uses the subject position |
| `af_draw_wide_outline` | `0x10436A24` | append the L outline (width 2, red/green) |

We may not patch ROM (sideload only, no host change). So each site needs a
module-side route.

## Module-side routes found (Dec 8)

### RAM function-pointer slots that dispatch the code around the sites

| Site(s) | Enclosing ROM function(s) | RAM-dispatched root | Slot(s) |
| --- | --- | --- | --- |
| video window | `0x100B722E` | itself | 7 CV handler-table slots (`.data`): `0xA18BA788`, `0xA18BAEA0`, `0xA18BB5B8`, `0xA18BBBB8`, `0xA18BC0A0`, `0xA18BC7B8`, `0xA18BCDB8` |
| detection window | `0x100B8ED6` (called by the two below) | `0x100B900C`, `0x100B9166` | `0xA18BA2D0`, `0xA18BA7B8`, `0xA18BAED0`, `0xA18BB60C` and `0xA18BBBE8`, `0xA18BC0D0`, `0xA18BC80C` |
| keep / route subject | `0x100BB210` | CV subject task handler `0x100BB5DC` | `0xA261C75C` (object `0xA261C730` + 0x2C, set at task init by `0x1017085E`) |
| CV result publish (see below) | `0x100BAA0E` (tail-called by `0x100BAC7C`, bit 3 of `0x100BB5DC`) | same as above | same |
| animal stage, submit ROI | `0x10073B2C` ← `0x10073FAE` ← `0x1007406C` ← `0x10074288` | front-end task handler `0x10074288` | `0xA2558AF4` (object `0xA2558AC8` + 0x2C) |
| frame job, select subject | `0x10169DC6` ← `0x1016B160` ← `0x10147A1A` | AF message handler `0x10147A1B` (message `0x041A0040`) | `0xA188D724` (set-once table `0xA188D70C` + 0x18) |
| preview job, select subject | `0x10169DC6` ← `0x1016A092` ← `0x1016A1AA` ← `0x1013C1B2` | none near: `0x1013C1B2` has 12 direct callers in the AF module | — |
| publish subject | `0x1016DFD0` ← `0x10061858` ← `0x10061ABA` | `0x10061AF0`, `0x10061B4A`, `0x10061BBA` | `0xA18B8A1C`, `0xA18B8A20`, `0xA18B8A24` |
| display mode / position | `0x1036629C`, `0x10365D74` under `0x10365D00` | AF display task loop `0x10365F26` (never returns) | none |
| draw outline | `0x1043691C` calls `[drawer + 4]` | drawer table at RAM `0xA181B994` (`.data`, returned by `0x10464528`) | `0xA181B998` (stock `0x10523C9D`); the call site's return address is `0x10436A31` |

The CV handler tables are the same `.data` area as the tracker step slots the
reacquire prototype uses (`SUBJECT_TRACKING_RESEARCH.md`).

### Data routes that replace three code patches

- **Detection results ring.** Both AF paths (live preview and display packet)
  read detection results through `0x10169D40` from a list at `0xA236F610`/`0xA236F61C`.
  The only writer is `0x1016E18E` (copies 0x610 bytes plus a timestamp),
  called once, from `0x100BAC6E` inside the CV publisher `0x100BAA0E`. That
  publisher sits in the same contiguous ROM block as the subject task handler
  (`0x100BAA0E` .. `0x100BB78C`). Filtering the result there (first subject
  kept only if its center is inside the L box, otherwise "no subject") gives
  Nikon's own target builder the in-box subject on **both** AF paths, so the
  unreachable preview path needs no patch.
  - Known difference from upstream: Nikon's subject path sets the target
    builder's four flags `+0x298..+0x2A4` to 1 (when not in the Auto-area
    special case), upstream's Wide-L path stores 0. Meaning unknown. Camera test
    checks focus on the subject.
- **Display mode.** At the end of `0x1016B160`, Nikon notifies the display
  through RAM callback `0xA18B6108` (`= 0xA18B60D0 + 0x38`, set once by
  `0x10164588`; stock handler `0x1042B19B` posts event `0x4370001` with the
  packet pointer to the GUI task). The packet is at `0xA2367974`, its mode
  byte at `+0x44` is a copy of the frame's AF area. Stock display code treats
  mode 6 (Auto-area) exactly as upstream's two display patches do:
  classification TBB at `0x103662A8` sends mode 6 to `0x103662C4` (upstream's
  `0x103662C5`), and the position check at `0x10365D7A` sends mode 6 to
  `0x10365D90` (upstream's `0x10365D91`). So writing 6 into the packet's mode
  byte, only when upstream's own subject test passes, reproduces both display
  patches without code.
- **L outline.** Wrapping drawer slot `0xA181B998` (call made by
  `0x1043691C`, return address `0x10436A31`) lets the module append the L
  outline after Nikon's subject strokes, as upstream does.

### Code that has to run patched: relocated clones

Where the change is inside a function (a compare in the middle of Nikon's
code), the module can run a **copy** of that ROM code from RAM, patched, and
point the RAM slot at the copy:

- The copy is a contiguous ROM range (function code plus its literal pool), so
  PC-relative loads, `TBB`/`TBH` tables and short branches stay valid.
- Only branches leaving the range are rewritten, to 8-byte veneers
  (`ldr.w pc, [pc]` + target).
- The copy is made **on the camera at startup**, after an FNV-1a check of the
  exact ROM bytes; Z7APP.BIN carries only offsets and patch descriptions, no
  Nikon code.
- The copy is published like the host publishes module code (D-cache clean to
  PoU per line, I-cache invalidate, `dsb`/`isb`; host `z7_380.c`,
  `z7_module_publish`).
- OFF puts every stock pointer back (compare-and-swap, as `track_reacquire.h`).

Contiguous ranges needed (sizes rough, from a linear sweep):

| Range | Holds | Bytes |
| --- | --- | --- |
| `0x100B722E`..`0x100B7428` | video window | ~0x200 |
| `0x100B8ED6`..`0x100B942C` | detection window and its two handlers | ~0x560 |
| `0x100BAA0E`..`0x100BB78C` | CV publisher, bit-3 handler, keep/route, subject task handler | ~0xD80 |
| `0x10073B2C`..`0x1007472C` | front-end request builder chain and its task handler | ~0xC00 |

### What the AF words are

- Upstream reads the AF area from word `0xA24F3D60` and a4 from `0xA24F1784`.
  Both are storage words in Nikon's property descriptor tables (`{flags, 4,
  storage, default}` records at `0x114D5254` and `0x114D2E34`).
- Our measured photo AF-area property `0x568` lives at `0xA24E33F8`
  (`AF_SHORTCUT_RESEARCH.md`). So `0xA24F3D60` is a different property,
  probably the AF engine's own current area (the AF module reads key `0x1400`
  through `0x1016468A`). To confirm in QEMU by changing AF-area in Nikon's menu.
- Inside the detection code the area is read from copies: per-frame AF state
  `F = [frame + 0x130]`, `F + 0x20` (area), `F + 0x38` (a4), `F + 0xE4` (L-box
  rectangle, signed XYXY); the CV state `0xA255B0C4` holds `+0xF70` (area,
  copied from `F + 0x20` by `0x10073C44`) and `+0xF6C` (detection enabled).
- The L-box rectangle is also global at `0xA23675DC` (`0xA2367564 + 0x78`),
  the rectangle `WIDE_AREA_AF_RESEARCH.md` found the row reader writes.

## Menu

a15 goes right after a14 (list index 14) in Starlight's copy of Nikon's list,
label slot **51** (50 is the RAW movie row). Code images: Nikon's image table
has "a14" `0xB2E` / "*a14" `0xB2F`; the a15 images still have to be found.
