# VR survey (read-only): camera test

Status: **survey 2 camera-run on December 5** (result below). Staged with
the owner's "stage it when its fready and tell me what to do". Survey 1
(`fb373957`) ran earlier the same day; its result is at the end.

Module `b8245906…` (98,504 bytes). It is your current combined build
(trap focus a14 plus pixel shift with the release-key fix, `a194c556`) with
one addition: a read-only survey of the stabilizer (VR) chip's memory, version
2. This is still step 1 of the IBIS study.

## What changed since survey 1

On December 5 the chip stopped answering after Vibration reduction was set to
Off, and the survey then saw Nikon's VR service busy until power-off. Survey 2:

- never reads while Vibration reduction is Off, for about two seconds after
  any Vibration reduction change, or when it cannot read the setting through
  Nikon's own getter; a read set already running stops before its next read;
- stops for the rest of the power-on after the first unanswered read (survey 1
  allowed two), and then logs the state of Nikon's VR service about once a
  second for half a minute, then every 8 or 9 seconds, so the file shows
  whether the service recovers;
- writes a small marker file about 5 seconds after every power-on, before any
  read, and logs what kept it from reading until the first read. The last
  step on December 5 left no file; this shows why if it happens again.

## What it does

- It asks the VR chip to send back its memory (chip addresses `0x0000` to
  `0x2FFF`), 128 bytes at a time, through Nikon's own VR command service.
- Reads only. It never sends a write or a move, and it never changes a
  setting.
- When it reads (only with Vibration reduction Normal or Sport):
  - once, about 5 seconds after power-on;
  - after you change Vibration reduction;
  - after you zoom or change lenses;
  - a smaller set while you half-press (every half second, up to 6 per press).
- It stays quiet while Pixel shift, trap focus, a full press, a capture or
  movie mode is active.
- It writes a new file each power-on: `Z7VRMAP.DAT` first, then
  `Z7VRMAP1.DAT` up to `Z7VRMAP9.DAT`. If all ten exist, it does nothing.
- Everything else in the build works as before.

| Card file | What it is |
| --- | --- |
| `Z7APP.BIN` | combined build plus VR survey 2, SHA-256 `b8245906…`, 98,504 bytes |
| `Z7VRMAP.DAT`, `Z7VRMAP1.DAT`, … | survey logs, one per power-on, up to about 258 KB each |

## Before you start

- Old `Z7VRMAP*.DAT` files can stay on the card (they are saved on the
  computer); the survey uses the next free name.
- Attach a zoom lens if you have one (for example the 24-70).
- Pixel shift off, trap focus off, photo mode (not movie).
- Vibration reduction: Normal.

## Steps (about 6 minutes)

1. Power on. Set the camera on a table in live view. Leave it for 15 seconds.
2. Pick it up and hand-hold it. Half-press and hold for 4 seconds, then let
   go. Wait 5 seconds. Do this 2 times.
3. Set Photo shooting menu > Vibration reduction > **Sport**. Leave the menu
   and wait 10 seconds. Half-press and hold for 4 seconds, then let go.
4. Set it back to **Normal**. Wait 10 seconds.
5. Zoom to the other end of the range and leave it there. Wait 10 seconds.
   (Skip this with a prime lens.)
6. Leave the camera alone for 15 seconds so it can save.
7. Set Vibration reduction to **Off**. Leave the menu and wait 15 seconds.
   Half-press and hold for 4 seconds, then let go. Wait 15 seconds. Power off.
8. Power on (Vibration reduction is still Off). Leave it alone for 20
   seconds. Power off.
9. Power on. Set Vibration reduction to **Normal**. Leave the menu and wait
   20 seconds. Power off.
10. Bring the card back.

Please keep the waits. They keep the survey's reads apart from your setting
changes, and they give it time to save. You should end with three files, one
per power-on.

## What I will look for

- A new file for every power-on (three), each starting with the marker.
- No reads while Vibration reduction is Off (steps 7 and 8), and normal reads
  again after Normal (step 9).
- No unanswered reads. If one happens, whether Nikon's VR service recovers.
- The same memory results as survey 1 for Normal, Sport, half-press and zoom.

## If something looks wrong

- If live view shakes or the camera buzzes: power off and on. The survey only
  reads. A power cycle brought back normal stabilization after the earlier VR
  move test (build `5fe15dcc`) and after the December 5 survey.
- If stabilization seems missing after step 9's switch back to Normal, power
  off and on and tell me.
- To go back, use your current module (`a194c556`). The staging step keeps it
  on the card.

## Checked before the camera

- Without the survey, the build is byte-for-byte your current `a194c556`. With
  it, only the survey's own code and one line in the background task differ
  (function fingerprints). Against survey 1, only survey functions changed.
- In the emulator, on the real C 3.80 firmware:
  - 146 survey checks (108 in survey 1): only reads are sent, inside the chip
    range and at most 128 bytes, one at a time, and only while Nikon's VR
    service is idle; none while Vibration reduction is Off, just changed or
    unreadable, including at power-on and partway through a read set; the
    first timeout stops the survey and the service log follows it; the marker
    is saved before any read, also while Pixel shift or trap focus holds the
    reads, and waits for presses, captures, merges and busy logs; the gate log
    stops at the first read; file names and layout are right;
  - the survey checks fail on the survey 1 build (no marker), so they test
    the new behavior;
  - the 153 trap-focus checks and 22 pixel-shift placement checks pass
    unchanged;
  - 190 unit tests pass, including 3 new decoder tests; the new decoder reads
    both December 5 files exactly as before.

## Survey 2 camera result (December 5)

Four survey files came back, one per power-on: a short extra power-on before
step 1 (marker only), steps 1 to 7, step 8 and step 9.

- Every power-on left a file, including the short one. The marker works.
- 1,242 reads, all answered: no errors, no timeouts, about 5 ms each. The
  survey never stopped.
- No reads with Vibration reduction Off. The power-on that stayed Off (step 8)
  sent nothing. During the Off part of step 7 the file was not saved again,
  which means nothing was read (a read would have added a record and a save).
  This version does not re-save just for a setting change, so that part is
  shown indirectly.
- After a power-on with Vibration reduction Off, switching to Normal (step 9)
  worked: the chip answered every read.
- The chip's two tables are byte-for-byte the same as in survey 1, and
  nothing you did changed them: Normal, Sport, half-press, zoom, or Off.
- New: zooming from 24 to 70 mm changes about 56 bytes in the chip's live
  values and control area, with no new command in its log. That is a lead
  for where the focal length reaches the stabilizer.
- Confirmed in both directions: the camera tells the chip the mode with one
  command (1 Normal, 4 Sport). With Vibration reduction Off at power-on that
  command is not sent at all; a different one takes its place.

## Survey 1 camera result (December 5)

Two survey files came back: a short first power-on (one memory snapshot at
start) and the test itself (27 snapshots, about 1,100 requests of 128 bytes).

- The 128-byte reads work: no errors, about 5 ms each.
- Nikon's write command for the chip is a plain memory write, not the one
  that saves to the chip's flash.
- The chip's tuning table matches its built-in defaults exactly, so it holds
  no per-camera data. The second, smaller table holds this camera's factory
  calibration, as expected; it is never written.
- Neither table changed between Normal, Sport and half-press. Nikon switches
  modes with a command to the chip; the table values stay the same.
- Turning the camera off resets the chip: its memory starts fresh at every
  power-on. A memory-only change would not survive a power cycle.
- **With Vibration reduction Off, the chip stopped answering** partway
  through a read. The survey then found Nikon's VR service busy for the rest
  of that power-on and recorded nothing more. Nikon's own VR commands may
  have waited too until the camera was turned off. Survey 2 does not read
  with Vibration reduction Off and stops after the first unanswered read.
- The last step (power on again for 20 seconds) left no file.
