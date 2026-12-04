# Filtered playback: offline copy and read-only camera log

December 4, 2026. Independent original Nikon Z7 C 3.80 work.
Shadow design credits JKWTCN's MIT z7ii-extensions. MAP-2 is the private binding authority.

| | |
| --- | --- |
| Build | `--playback-log` implies `--pixel-merge-nefx`, installed API44 host |
| Output | `.private/builds/20261204-playback-log-01` |
| Module | 71,144 bytes, SHA-256 `8a7982ca75c3791c70ce650aa2d2b7ec97906af36ef6ce2a17dd70c4d82205db` |
| Review | `.private/review/20261204-playback-log-01` |

## Step 0 checks

### Generator

The generator uses slot `0xA288F2F0`. It emits 133 RAM handler redirects for
tables A and B. It copies only table C, as one block from `0x11545DC4`.
It includes the workspace hook at `0x10306746` and all five corrected switch
tables. All 28 hook sites are reached. No branch record overlaps table data.

Z7 II validation reproduces all 1,344 upstream records, all 26 pools and both
hashes. The Z7 copy has eight spans, 1,179 native branch records, 1,844 cross-span
records and 10 pools. All 8,083 branches check with zero failures.
The independent second-pass checker agrees and catches both injected faults.
Generated code, tables and checks stay private. No camera copy is installed.

### QEMU

Three read-only assisted-boot checks pass. The slot holds `0x102B5461`.
RAM table A at `0xA18E4224` matches its ROM image at `0x11F80438` for 996 bytes.
The B struct at `0xA18E4658` matches `0x11F8086C` for 472 bytes.

### Unicorn

The generated no-filter copy and native code run a full-frame seek and a
thumbnail count. Their results, service calls and observed RAM/query state
match exactly. The copy uses all 133 RAM redirects. The full-frame query is
entered through the copied table C. Catalogue services and query inputs are
supplied. This is query-path parity, not a complete playback UI or camera test.

## Step 1 logger

The logger adds no firmware RAM store and calls no playback code. It runs only
on the existing module worker. It reads the slot, 135 A/B function words
(133 non-null handlers and two null words), and five words covering
`0xA18E4C18` through `0xA18E4C2B`. Each sample compares the handler words with
their ROM images. The existing NEFX features keep their own behavior.

The first sample and later changes enter a ring of 64 complete records.
`A:\Z7PBK.DAT` includes addresses, expected values, mode words and mismatch
bits. Its header retains every observed mismatch even after a ring wrap.
The file is 39,028 bytes. The worker saves after three quiet seconds, at most
once per ten seconds and at most 40 attempts per boot. There is no shutdown
flush. Polling can miss a change between worker passes.

All 38 scoped audit checks pass for parity and the compiled logger: no firmware RAM stores,
no playback calls, changed-only records, field coverage, serialization, mismatch
history, ring wrap and bounded saves. Results and exact counts are in the review.
Decode privately with `tools/decode_z7_playback_log.py INPUT --output PRIVATE_JSON`.

### Rebuilds

All six profiles rebuild byte-identically: `f733cefa`, `2d8722a8`, `d16a3ef0`,
`542dcd85`, `2f9a79af` and `202aae14`. The logger builds reproducibly.
No long full gate was run.

## Camera steps

These steps follow separate owner staging approval. Leave pixel shift Off.
Keep each view open for about five seconds so the worker can sample it.

1. Open full-frame playback. Advance through several photos.
2. Open thumbnails. Change the thumbnail size and move the selection.
3. Open one photo and zoom in, move around it, then zoom out.
4. Open a selection screen. Move its cursor. Back out without confirming a change.
5. Start a slideshow. Let several pictures appear, then stop it.
6. Return to full-frame playback. Leave the camera awake and quiet for at least
   13 seconds. Power off and bring the card. Report the view order and anything odd.

Pass: every observed slot and A/B handler word equals the ROM baseline, the
header's mismatch history is clear, and the mode values for all five views are
on record. Keep the log and any camera images private. This step applies no filter.

## Staging and restore

The prepared stage script accepts exact merge8, NEFX, trap-log, LV-boost and
video-rotation candidates. A Starlight candidate is accepted only if its frozen
review is available when this review is sealed. Each active candidate keeps
its own `.disabled` name. The script checks its matching prior staging record,
card identity, source hashes and full readback. Everyday `8dcee0e0` must be parked
on the card. The restore script saves the logs first, parks this trial and
restores everyday. Both scripts require a separate owner approval quote.

Neither script was run. No card access, staging, firmware flash or push occurred.
Exact-candidate camera behavior and recovery remain untested. A hang may require
a power cycle and module removal with a card reader. Next, only after a clean
camera log, review the copied playback code with log-only hooks.
