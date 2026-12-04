# Read-only AF logger

December 4, 2026. Independent original Nikon Z7 C 3.80 lab build.

| | |
| --- | --- |
| Build | `--pixel-merge-nefx --trap-log`, `.private/builds/20261204-trap-log-01` |
| Module | 71,656 bytes, SHA-256 `542dcd854b0890c6cc1fa287b46f5a5ce8f64b30a172f759a09dbd0cd1b477de` |
| Base | NEFX merge build `f733cefa` |
| Source | `trap_log.h`, `lcd_trap_log_checkpoint.c`, `lcd_trap_log_nefx_checkpoint.c` |

## What it logs

The worker installs an AF wrapper only when slot `0xA1882A78` holds
`0x10061673` and all three firmware guards match. The wrapper calls Nikon
first with the original arguments. It preserves Nikon's return value.
It then records the report and direct RAM state. It makes no extra post,
wait, property call or file call on the AF task. A failed guard leaves the
slot alone and records its value. Installation is tried once per boot.

AF entries contain the sequence, milliseconds, event, report bytes 0, 1,
`0xB8`, `0xB9`, the word at `0xB4` and the halfword at `0xE`.
Each entry also records half, full and AF-ON held words, SW0, AF mask,
body word, inhibit, focus mode, AF-area, input focus, last AF code,
AF service phase, capture state, cached AF code and two input state bytes.
The first 32 AF entries and the latest 256 later entries are kept.

The shared dispatcher records slots 0 through 5 before its existing
handling. These are half-down, full-down, full-up, half-up, AF-ON down
and AF-ON up. It keeps the latest 64 edges. The logger never consumes an
edge. Existing pixel-shift controls still have their usual behavior.
Leave pixel shift Off for the ordinary-photo steps below.

Each worker pass compares direct RAM state and records changes only.
It keeps the latest 256 samples. Polling runs at the existing worker cadence,
not at a new 10 ms rate. Short transitions between passes can be missed.

The worker writes `A:\Z7TRAP.DAT` after three quiet seconds, at most once
every ten seconds, with a limit of 40 attempts per boot. It copies a stable
snapshot before file I/O. Callbacks keep running during the write. A failed
write can retry after ten seconds. There is no shutdown flush.

The file is 41,432 bytes. Its 88-byte header gives the version, guard result,
install and write slot values, counts, prior save/error counts, subscriber
count and two subscribers, guard words and dispatcher slot. Each entry is
68 bytes. Rings use physical order; the decoder sorts by sequence.
Use `tools/decode_z7_trap_log.py INPUT --output PRIVATE_JSON`.
The log, decoded data and all camera evidence stay private.

## Checks run

All 94 scoped compiled checks passed. Results are recorded with the frozen
review. No full gate or long pixel-merge audit is part of this run.

### Real AF handler

The Unicorn fixture executes Nikon's `0x10061673` with a supplied type-0,
code-2 report. It captures the native input post. Clock, files and RAM state
are supplied. The type-1/2 RTOS notification branch is outside this check.

### Guard refusal

Each of the slot and three guard words is changed on its own. Refusal must
leave the slot alone and serialize the refusal. It must not install later.

### Records and file

Checks cover report fields, state fields, rings, counts, changed-only polls,
quiet time, rate limit, save cap, slot rewrite and serialized bytes. A producer
change during copying discards the snapshot. Open, short-write and close errors
are counted and retry after ten seconds. The decoder keeps sequence order.

### Dispatcher

Checks cover every flag bit, combined edges, high bits and no shot request
with pixel shift Off. Every forwarded flag must match the existing dispatcher.

### QEMU boot

Three checks passed in an assisted boot without a module file fixture.
The AF slot held `0x10061673`. Switch handles at `0xA18B89D0`,
`0xA18B89D4` and `0xA18B89D8` were `0x45`, `0x46` and `0x47`.

### Frozen builds

Four rebuilds are byte-identical: NEFX `f733cefa`, JPEG `2d8722a8`,
merge8 `d16a3ef0` and owned pre-capture `d4966745`.
Both logger configurations build reproducibly.

## Camera steps

These are proposed owner steps after separate staging approval. No card
was accessed for this work. The scripts have not been run.

1. Use photo mode, single frame and an MF-capable lens. Leave pixel shift
   Off. Set MF. Aim the focus point at a contrasty object about 2 m away.
   Hold half-press. Turn the focus ring slowly through focus and back three
   times. Note whether the in-focus indicator lights.
2. Keep MF. Repeat three passes with no button held.
3. Repeat three passes holding AF-ON only.
4. Set AF-S and single-point. Half-press on the object until the focus box
   confirms, then release. Repeat three times, alternating near and far.
   Try once on a blank wall.
5. Set AF-C. Half-press for about five seconds on something moving.
6. Set AF-S. Take two ordinary photos with a full press.
7. Release all buttons. Leave the camera awake and quiet for at least
   13 seconds so the worker can save. Power off and bring the card.
   Report the order, focus indicator behavior and anything odd.

The rings are bounded. Later records replace older ring entries.
The first 32 AF entries remain. This step tests delivery and timing;
it does not fire a trap-focus shot or define a loss-of-focus rule.

## Installation and restore review

The frozen candidate is `.private/review/20261204-trap-log-01/candidate`.
The staging script expects the last locally recorded merge8 module
`d16a3ef0` active, the exact saved card identity, and everyday `8dcee0e0`
parked on the card. It refuses a different baseline. The current card
has not been inspected. A different baseline needs a new reviewed script.
It backs up root files, preserves the prior module, writes only the module
and checks full readback and preservation. It requires an owner approval
quote in `Z7_STAGE_AUTHORIZATION`.

The restore script saves `Z7TRAP.DAT` and the existing pixel logs, parks the
trial module and restores everyday `8dcee0e0`. It requires an owner restore
quote in `Z7_RESTORE_AUTHORIZATION`. Neither script flashes firmware.

Offline checks do not prove camera AF reports, physical timing, card writes,
safe shutdown, module acceptance or recovery. A camera hang may still need
a power cycle and module removal with a card reader. No new firmware update
is needed. Physical recovery for this exact candidate remains untested.

## Open questions

Do reports appear in MF with half-press, AF-ON or no button? Which code
follows code 2? Is the word at `0xB4` ever nonzero? Do held words match
input edges? What is the MF focus-mode value? Which candidate state changes
when a normal full press is accepted? How does code 2 line up with the
AF-S focus box? Those answers require the owner's camera run.
