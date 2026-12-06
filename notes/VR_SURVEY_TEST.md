# VR survey (read-only): camera test

Status: **camera-run once on December 5** (results below). Staged with the owner's
"stage the card for this survey".

Module `fb373957…` (97,608 bytes). It is your current combined build
(trap focus a14 plus pixel shift with the release-key fix, `a194c556`) with
one addition: a read-only survey of the stabilizer (VR) chip's memory. This is
step 1 of the IBIS study.

## What it does

- It asks the VR chip to send back its memory (chip addresses `0x0000` to
  `0x2FFF`), 128 bytes at a time, through Nikon's own VR command service.
- Reads only. It never sends a write or a move, and it never changes a
  setting.
- When it reads:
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
| `Z7APP.BIN` | combined build plus VR survey, SHA-256 `fb373957…`, 97,608 bytes |
| `Z7VRMAP.DAT`, `Z7VRMAP1.DAT`, … | survey logs, one per power-on, up to about 257 KB each |

## Before you start

- Delete any old `Z7VRMAP*.DAT` files from the card.
- Attach a zoom lens if you have one (for example the 24-70).
- Pixel shift off, trap focus off, photo mode (not movie).
- Vibration reduction: Normal.

## Steps (about 5 minutes)

1. Power on. Set the camera on a table in live view. Leave it for 15 seconds.
2. Pick it up and hand-hold it. Half-press and hold for 4 seconds, then let
   go. Wait 5 seconds. Do this 3 times.
3. Set Photo shooting menu > Vibration reduction > **Sport**. Leave the menu
   and wait 10 seconds. Half-press and hold for 4 seconds, then let go.
4. Set Vibration reduction to **Off**. Wait 10 seconds. Half-press and hold for
   4 seconds, then let go.
5. Set it back to **Normal**. Wait 10 seconds.
6. Zoom to the other end of the range and leave it there. Wait 10 seconds.
   (Skip this with a prime lens.)
7. Leave the camera alone for 15 seconds so it can save. Power off.
8. Power on again. Leave it alone for 20 seconds. Power off.
9. Bring the card back.

Please keep the waits. They keep the survey's reads apart from your setting
changes, and they give it time to save.

## What I will look for

- Whether the 128-byte reads work, and how long each one takes.
- Which parts of the chip's memory change between Normal, Sport and Off,
  during a half-press, and when you zoom.
- The chip's two parameter blocks, compared with its built-in defaults.
- Whether turning the camera off and on resets the chip's memory (step 8).

## If something looks wrong

- If live view shakes or the camera buzzes: power off and on. The survey only
  reads. A power cycle brought back normal stabilization after the earlier VR
  move test (build `5fe15dcc`).
- To go back, use your current module (`a194c556`). The staging step keeps it
  on the card.

## Checked before the camera

- Without the survey, the build is byte-for-byte your current `a194c556`. With
  it, only the survey's own code and one line in the background task differ
  (function fingerprints).
- In the emulator, on the real C 3.80 firmware:
  - 108 survey checks: only reads are sent, inside the chip range and
    at most 128 bytes, one at a time, and only while Nikon's VR service is
    idle; it stops on a timeout or error; it stays quiet during pixel shift,
    trap focus and capture; file names and layout are right;
  - the 153 trap-focus checks and 22 pixel-shift placement checks pass
    unchanged;
  - 187 unit tests pass.
- The camera already ran this kind of read on Nov 26 (48 small reads, no
  errors).
- Not known yet: how fast the chip answers 128-byte reads, and whether a read
  in progress makes Nikon's own VR commands wait. The log records both.

## Camera result (December 5)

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
  have waited too until the camera was turned off. The next survey build
  must not read with Vibration reduction Off and must stop after the first
  unanswered read.
- The last step (power on again for 20 seconds) left no file.

