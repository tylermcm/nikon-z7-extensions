# VR write test 1 (one stabilizer chip value, RAM only): camera test

Status: **camera-run December 6: passed.** The result is at the end.

Module `f143f8a6…` (101,960 bytes). It is survey 2 (`b8245906`, your
combined trap focus and pixel shift build plus the read-only VR chip survey)
with one addition: a single, undone change to one value in the stabilizer
(VR) chip's working memory. This is step 3 of the IBIS study: it tests
whether we can write to the chip safely, not whether a new value helps.

## What it does

- On one power-on, about 20 seconds in, it changes **one 2-byte value** in
  the VR chip's RAM: the drift-filter cutoff of one gyro axis (chip address
  `0x005E`), from Nikon's **100 to 50**.
- It keeps 50 for **30 seconds**, checking it every 2 seconds, then writes
  **100** back.
- Before the change it writes the value that is already there (100) and
  reads back the chip's two settings tables to prove the write lands where
  intended. After each write it reads both tables again and compares them
  with the power-on copy: only that one value may differ, and only while 50
  is in place.
- It uses Nikon's own chip write request, one request at a time, only when
  Nikon's VR service is idle, Vibration reduction is Normal or Sport, and
  nothing is pressed.
- It saves a small result file, `Z7VRWR.DAT`, **before** the first write.
  While that file is on the card the test never runs again, even after a
  power-off partway through.
- The survey keeps running as in survey 2 and records the chip's memory at
  each step.

## What it never does

- It never writes the chip's flash. Turning the camera off brings back
  Nikon's value (the surveys showed the chip's memory starts fresh at every
  power-on).
- It never writes any other address, any other value, or more than 12 times
  in all (the check write, the test value, and up to 10 tries to put 100
  back).
- It never sends Nikon's save or restore commands, or anything new to the
  chip.

| Card file | What it is |
| --- | --- |
| `Z7APP.BIN` | survey 2 plus write test 1, SHA-256 `f143f8a6…`, 101,960 bytes |
| `Z7VRMAP*.DAT` | survey logs, one per power-on, as in survey 2 |
| `Z7VRWR.DAT` | write test result, 1 KB; its presence blocks a second run |

## Before you start

- The staging step parks your current module (`a194c556`) on the card and
  checks that `Z7VRWR.DAT` is not there yet.
- The test runs on the first power-on after staging that lasts longer than
  about 20 seconds, so make step 1 below that first power-on.
- The six old survey files (`Z7VRMAP*.DAT`) can stay; I have copies. They
  leave room for four more power-ons, and the steps need two.
- Lens attached (any lens). Pixel shift off, trap focus off, photo mode.
- Vibration reduction: **Normal**.
- A charged battery.

## Steps (about 3 minutes)

1. Power on. Hold the camera by hand in live view, pointed at something
   with detail, and keep it fairly still.
2. **Press nothing and change nothing for 90 seconds.** The change starts
   about 20 seconds after power-on and is undone about 30 seconds later.
   There is no on-screen sign. Watch the live view.
3. Power off.
4. Power on again. Leave it alone for 20 seconds. Power off. (This shows the
   chip came back with Nikon's value.)
5. Bring the card back.

A press or a menu change does no harm. It only delays the test (and the
undo) until you let go.

## If something looks wrong

- If live view shakes, buzzes or the picture creeps to one side: **power off
  at once.** Turning the camera off restores Nikon's value. Tell me what you
  saw.
- If stabilization seems different after the second power-on, power off and
  on once more and tell me.
- To go back, use your current module (`a194c556`). Staging keeps it on the
  card.

## What I will look for

- `Z7VRWR.DAT`: the check write, the test value read back as 50, the 30
  second hold, and 100 read back after the undo, with the tables otherwise
  unchanged.
- The second power-on's survey file: the value is 100 at start (nothing was
  saved to flash).
- No unanswered requests.

## Checked before the camera

- Without the write test, the build is byte-for-byte survey 2 (`b8245906`).
  With it, only the survey's dump and background task functions change, and
  the write test's own functions are added (function fingerprints).
- In the emulator, on the real C 3.80 firmware, 142 write-test checks over
  17 situations (normal run; ran before; tables not Nikon's; wrong command
  table entries; value changed after power-on; busy service; Vibration
  reduction Off then Normal; a write landing in the wrong place; a device
  error; a timeout; the value rewritten during the hold; half-press, VR Off
  and a full press during the test; the undo refused ten times): only read
  and write requests, every write to `0x005E`, 2 bytes, 100 or 50, at most
  12, one at a time and only while the service is idle; every failure stops
  or undoes the test. Four deliberately broken builds each fail the check
  that targets them.
- The 146 survey checks, 153 trap-focus checks and 22 pixel-shift placement
  checks pass unchanged; 194 unit tests pass; the survey decoder reads all
  December 5 files exactly as before.

## Camera result (December 6)

The test ran on the first power-on, about 24 seconds in, and finished with
every check passed. Three files came back: the result file and one survey
file per power-on.

- Three writes, all answered; no errors and no unanswered requests (282
  survey reads on the test power-on, 96 on the second).
- The check write (100) left both settings tables exactly as at power-on,
  so the write lands where intended and changes nothing else.
- The test write changed exactly one value: `0x005E` read back as 50, and
  the rest of both tables stayed the same.
- 50 stayed in place for about 31 seconds. All 14 checks during that time
  read 50, so neither the chip nor Nikon's firmware rewrote it.
- The undo put 100 back, and both tables matched the power-on copy again.
- A full read of the chip's memory at the end differed from the start only
  in live data that also changes in runs where nothing is written.
- Second power-on: `0x005E` was 100 again and both tables matched Nikon's.
  The value was not saved to the chip's flash.

So a module can change one stabilizer chip setting in RAM through Nikon's own
request, keep it, read it back and undo it, and a power-off always brings
back Nikon's values. This test was not meant to change photos, and it does
not show whether a different value helps.

