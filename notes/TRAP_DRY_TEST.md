# Dry trap focus test

December 4, 2026. Independent original Nikon Z7 C 3.80 lab build.

Build `--trap-dry`, optionally with `--pixel-merge-nefx`.
Module: 73,000 bytes. SHA-256:
`982d826a098aa4fba00907a8033a79f418be3266ea12694f3ed8c3b5befa8d78`.
This is a dry trigger. It does not release the shutter.
The existing NEFX pixel-shift controls still work when the trap is Off.

## Behavior

Open the module's Pixel shift shooting page, then More → Trap focus.
The row is Off after every power-on. It is never saved.
Pixel shift must be Off before arming the trap. Pixel shift cannot arm
while the trap is On. This NEFX line has no pre-capture feature.

A fresh code-2 AF report can make one marker per focus episode.
Repeated code 2 does not make more markers, even after silence.
Re-arming needs an observed code 0 or 1, then at least 150 ms before
the next code 2. A shorter loss does not re-arm.
Reports older than 150 ms, and reports from before arming, are ignored.

At the marker, the worker checks the movie flag, menu/playback state,
module menu visibility, capture state, release slot, MF mode and pixel-shift
activity. MF is value 0 at `0xA24E33F4`, verified from Nikon's menu handlers.
Property `0x576` is Silent photography. It is not a stills-mode gate.
Half-press and AF-ON are recorded. The dry trigger does not own those inputs.

The worker uses the existing sound clip service once per marker.
It does not wait or retry. There is no click if the clip is missing or busy.
The marker still records that event. No extra work runs on the AF service task.

## Log

Everything in [TRAP_LOG_TEST.md](TRAP_LOG_TEST.md) remains.
The original 41,432-byte logger layout is the file prefix.
A 12,832-byte dry trailer makes the complete file 54,264 bytes.
It keeps the first 16 markers and the latest 112 later markers.
Markers contain the worker time, report time and fields, every gate value,
body/AF/inhibit words and half/full/AF-ON state.
`path_a_busy` predicts only the capture/body/AF busy checks. It is not a
capture return code or proof that a real shot would succeed.

The original worker still saves after three quiet seconds, at least ten
seconds apart, with 40 attempts per boot. There is no shutdown flush.
Use `tools/decode_z7_trap_log.py` with a private output path.
Ring loss is counted. After lost AF entries, a new loss episode is required.

## Checks

### Dry trigger

65 scoped compiled Unicorn checks passed. They cover episode boundaries,
stale and pre-arm reports, all gates, actual row actions, mutual exclusion,
clock wrap, guard refusal, a changed slot, producer races, ring loss,
marker retention, serialization, file errors and the existing click service.
Both shutter entries fail the test if reached in every dry scenario.
The real Nikon AF handler runs in one supplied type-0 report case.

### Capture isolation

The compiled dry call closure, including sound callbacks and their job
pointers, has no route to `0x101ECFB0` or `0x1005F757`.
Fixed native clock, audio and queue services are audit boundaries.
27 existing sound-binding checks passed.
The four existing shutter references remain in the same NEFX functions
and semantic sites. Linked addresses move. None belongs to the dry path.

### Existing logger

The frozen logger passes its 94 checks. For an identical supplied stream,
the dry build's legacy prefix matches it after normalizing the relocated
AF wrapper pointer. Its records are unchanged.

### Menus and rebuilds

QEMU shows the shared menu rows with Off and On. This uses a UI-only probe
with a stub toggle, not the full NEFX module or the dry worker.
Full NEFX boot behavior remains outside that menu check.
All 17 requested frozen builds rebuild byte-identically.
Two dry builds are byte-identical. Font measurement is in the private review.
Off measures 55 px and On 35 px. Both fit inside Card's 75 px span.

## Proposed owner steps

Separate staging approval is required. No card was accessed for this work.

1. Leave Trap focus and pixel shift Off. Use photo mode and single frame.
   In MF, aim at a contrasty subject about 2 m away. Hold half-press and
   focus through it three times. Note the in-focus indicator.
2. Repeat with no button held, then with AF-ON only.
3. In AF-S, single-point, confirm focus and release three times. Alternate
   near and far. Try a blank wall. In AF-C, hold half-press for five seconds
   on something moving. In AF-S, take two ordinary photos.
4. Return to MF. Set Trap focus On. Leave the menu. Focus manually through
   the subject with half-press, then without it. Compare each click with
   the viewfinder focus indicator. Hold focus briefly to check for repeats.
5. Set Trap focus Off. Release all buttons. Leave the camera awake and
   quiet for at least 13 seconds. Power off and return the card.
   Report the step order, indicator/click timing and anything unexpected.

Pass: stock input behavior, no trap-made exposure, and one matching marker
per qualifying focus episode. MF report delivery still needs this camera run.
The dry experiment does not prove physical timing or recovery.

## Review and restore

Frozen review: `.private/review/20261204-trap-dry-01`.
Stage and restore scripts are written but have not been run.
They require an owner approval quote and the recorded card identity.
The stage script accepts everyday `8dcee0e0`, Starlight 03 `99f8c313` or
merge-awake `973353b4`, each with a complete staging record.
Restore copies `Z7TRAP.DAT` first, parks the dry build and returns to
everyday `8dcee0e0`. No firmware update is needed or authorized.
