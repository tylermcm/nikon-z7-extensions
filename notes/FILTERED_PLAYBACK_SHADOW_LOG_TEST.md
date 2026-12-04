# Playback shadow with log-only hooks: offline step 2

December 4, 2026. Independent original Nikon Z7 C 3.80 work.
Runtime shadow design credits JKWTCN's MIT z7ii-extensions. MAP-2 supplies the
original-Z7 bindings. Step 1 has not passed on the camera. Staging is blocked.

| | |
| --- | --- |
| Build | `--playback-shadow-log` implies `--pixel-merge-nefx`, API44 |
| Output | `.private/builds/20261204-playback-shadow-log-01` |
| Module | 113,224 bytes, SHA-256 `c90d5d67b5128dfb19a9df50c3a8c23270c322081522b9b4a4d359fc6d75a77b` |
| Review | `.private/review/20261204-playback-shadow-log-01` |

## What changes

The worker checks the native slot, all 133 handler words, eight code spans
and table C. It allocates an aligned 89,164-byte runtime buffer. No Nikon code
is embedded in the module. It copies and relocates the guarded spans and table C,
adds the 28 log-only hooks, cleans the code and rechecks the slot and tables.
Only then does it publish the pass-through wrapper at `0xA288F2F0`.

The wrapper runs on the playback task. It redirects the 133 words there, before
calling the copied task entry. The same task restores the stock words when the
mode byte becomes zero, before dispatch or after a native exit event. The worker
never writes those words. Re-entering playback can activate the same copy again.
Initial foreign slots or words are left untouched. A later refusal restores the
set this module already owned. Refusals are logged and are not retried.

The hooks cover seek, count, eight normalizers, seven rating calls, seven plain
ordinals, two requested ordinals, workspace and view state. They record arguments,
44-byte specs where supplied, 20-byte descriptors, the native rating halfword,
return registers and current mode. They return the native results unchanged.
There are no filter settings or synthesized playback decisions.

`A:\Z7PBS.DAT` keeps the latest 256 before/after or install/restore records.
The header keeps all 28 call counts and refusal/restore status. The worker writes
after three quiet seconds, at most once per ten seconds and 40 attempts per boot.
No file call runs from a playback hook. There is no shutdown flush.
Decode privately with `tools/decode_z7_playback_shadow_log.py INPUT --output PRIVATE_JSON`.

## Scoped checks

### Copy and hooks

The scoped audit passed 181 checks. The step-1 gate passed 15 checks.
The audit runs the compiled relocation and hook code against the installed
API44 host. Full-frame seek and thumbnail count are compared with native code.
Each hook is checked for original arguments, return registers, flags and count.
The initial ordinal hook reads the original caller's stack frame.
Catalogue results, heap, clock and files are supplied. These are offline inputs.

### Refusal and off

Checks cover the slot, tables, each source span, table C, allocation failure,
copy corruption and automatic off restoration. The initial slot publication is
audited separately. Table transactions may write only module memory, their stack
and the 133 handler words. The slot is the single bootstrap exception.
Refusal cases compare all mapped memory before and after. This avoids a
reproduced Unicorn 2.1.4 Thumb IT error with its memory-write hook enabled.
Successful install and off transactions also use a store trace.

### Rebuilds

The seven required profiles rebuild byte-identically: `f733cefa`, `2d8722a8`,
`d16a3ef0`, `542dcd85`, `2f9a79af`, `202aae14` and `8a7982ca`.
The review records any comp-ref build frozen before sealing. No long gate was run.

## Step-1 gate

The stage script checks this gate before accessing the card. It requires
`camera-run.json` below `.private/card-staging/*playback-log*`, with:

- Schema 1, `complete`, `camera_run` and `passed` all true; the exact step-1
  module SHA; a card identity and the owner's confirmation of the run.
- Relative `log_path` and `decoded_path`, their SHA-256 values, and original
  step-1 `Z7PBK.DAT` data. The decoded JSON must include `passed: true`.
- `view_observations` for `full-frame`, `thumbnails`, `zoom`, `selection` and
  `slideshow`. Each supplies `sequences`, referencing retained log entries.

The validator re-decodes the DAT. It checks its baseline against the verified
C 3.80 image, requires clear mismatch history and compares every decoded field.
It rejects synthetic and emulator records. A staging record alone does not pass.
No passing camera record was created for this work. The real gate remains blocked.

## Future camera steps

First finish step 1 and collect its complete camera result. Only after the gate
passes and the owner separately approves staging:

1. Open full-frame playback and advance through several photos. Playback should
   look and respond as usual. Keep each view open about five seconds.
2. Open thumbnails, change the grid size and move the cursor.
3. Zoom into a photo, move around it and zoom out.
4. Open a selection screen, move its cursor, then back out without confirming a change.
5. Run a slideshow through several photos, then stop it.
6. Leave playback, re-enter it and repeat a short full-frame/thumbnail pass.
7. Leave playback again. Wait awake and quiet at least 13 seconds, power off
   and bring the card. Report the view order and anything odd.

Pass: playback looks stock; native results and specs in the log are consistent;
expected query hooks run; no refusal appears; install and restore counts cover
the leave/re-enter cycle. Hardware scheduling, cache visibility, mode transitions
and recovery for this exact candidate remain untested. A hang may require a
power cycle and module removal with a card reader.

## Scripts

The unrun stage script preserves each known active candidate under its own
`.disabled` name. Starlight and comp-ref are added only when a frozen review
exists. It checks the card against the passed step-1 run and verifies full readback.
The unrun restore script saves logs, parks this trial and restores everyday
`8dcee0e0`. Both require a separate owner approval quote in their execution session.
No card access, staging, firmware flash or push occurred for this work.
