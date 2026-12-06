# VR motion log (RAM only): camera test

Status: **run 2 build, not staged.** Staging needs the owner's typed OK.

Module `be40e24f…` (98,952 bytes). It is your current combined build
(trap focus a14 plus pixel shift with the release-key fix, `a194c556`) with
one addition: a logger that copies the camera's own record of where the
stabilized sensor is (sideways shift, up-down shift and roll, 125 times a
second) and saves it to the card. It is the first step towards Gyroflow
stabilization data from the Z7, and it also gives the IBIS study the real
sensor movement around each shot.

## Run 1 (Dec 6, module `aba07955…`)

- The camera behaved normally. The log is clean: every copy of Nikon's
  record was consistent, nothing was lost, 125 samples a second.
- With Vibration reduction Off the sensor did not move at all, so the
  numbers are the real sensor position.
- Nikon updates its record about 30 times a second in live view and 60 times
  during a half-press, and pauses it for about a third of a second during
  each shot: the log shows the movement just before and after the exposure,
  not during it.
- A 10-degree roll is more than IBIS corrects: the roll value hit its limit
  both ways, so the roll scale needs a smaller tilt.
- Two problems, both fixed in this build:
  1. A half-press that started within about a second of the previous
     logging ending was not logged at all (the pan test).
  2. Nothing after the switch to movie mode reached the card, so both clips
     were lost. The logger most likely kept seeing "recording" after the
     clip ended (one of the camera signals it watched staying on), so it
     kept logging and never saved before power-off.

## What changed for run 2

- A new press right after the previous one is logged as its own session.
- Recording is detected only from the signal an earlier logger confirmed on
  this camera (the movie phase byte: on while recording, off about a second
  after). The other recording signal is still written to the log, so this
  run shows whether it stays on.
- In movie mode, the two capture signals stop counting if they stay
  unchanged for a minute, so a stuck signal can no longer stop the saves
  there. The log records it if that happens. In photo mode they count as
  before.

## What it does

- Nikon's body-VR task already keeps the last quarter second of measured
  sensor position in the camera's memory. The logger copies it, every 10 ms
  while it is logging.
- **It sends nothing to the VR chip** and changes no setting. It only reads
  memory and writes its own file.
- It logs:
  - while you half-press or press the shutter, during a capture, and for half
    a second after (at most 30 seconds per press, counted from the end of a
    recording if there was one);
  - during movie recording, from start to end (until its buffer is full,
    about 3 minutes in total per power-on);
  - once a second at other times, a short line showing whether Nikon is
    updating its record and what the camera is doing.
- It notices a press up to about one second late; Nikon's record reaches a
  quarter second back. So half-press for a second or two before shooting.
  It does not log in the first 5 seconds after power-on.
- It stays out of the way while Pixel shift, trap focus, a merge or the VR
  test features are on.
- It writes a new file each power-on: `Z7VRMOT.DAT` first, then
  `Z7VRMOT1.DAT` up to `Z7VRMOT9.DAT`; never while you press, shoot or
  record, nor in the 3 seconds after recording.
- Everything else in the build works as before.

| Card file | What it is |
| --- | --- |
| `Z7APP.BIN` | combined build plus the motion logger, SHA-256 `be40e24f…`, 98,952 bytes |
| `Z7VRMOT.DAT` (run 1) | stays on the card; run 2 writes `Z7VRMOT1.DAT` |
| `Z7VRMOT1.DAT`, … | motion logs, one per power-on, up to 261,120 bytes (255 KB) each |

## Before you start

- The same lens as run 1 if you can.
- Pixel shift off, trap focus off, photo mode.
- Vibration reduction: Normal.

## Steps (about 6 minutes)

1. Power on. Live view, camera on a table. Leave it for 20 seconds.
2. Pick the camera up. Pan test: half-press and keep holding, slowly move the
   camera left, then right, then up, then down, about 3 seconds in all.
   Release. Wait about 5 seconds.
3. Quick re-press: half-press for 2 seconds, release, and half-press again
   straight away (within half a second) for 3 seconds. Release. Wait about 5
   seconds.
4. Small roll: hold the camera level, half-press and keep holding, tilt it
   just slightly clockwise (as seen from behind), about a fifth of last
   time's tilt, and back, over about 2 seconds. Release.
5. Switch to movie mode. Leave the camera still for 15 seconds.
6. Record about 20 seconds hand-held while slowly panning. Stop.
7. Wait 15 seconds, then record a second clip of about 10 seconds. Stop.
8. Leave the camera on in movie mode for 90 seconds.
9. Switch back to photo mode and leave it on for 20 seconds.
10. Power off and bring me the card.

Tell me if anything feels different: slower live view, a lag, a freeze, an
error, a recording that stops early. If the camera freezes: battery out,
card out; without the card it starts as stock.

## What I will check

- Both clips are in the log, and the file was saved after each.
- The quick re-press gave two sessions; the pan test was logged.
- Whether the second recording signal stayed on after recording, and
  whether a capture signal was taken as stuck.
- The small roll stays inside the roll limit: the first roll scale.

## Gyroflow: what to expect

Gyroflow (checked at its current source, commit `f2809fe2`, after 1.7.1)
uses IBIS data only as a correction to gyro data: for each frame it removes
the sensor's own movement from the gyro-based stabilization. A frame that has
IBIS data but no gyro data is read and then skipped. The Z7's raw gyro data
is not reachable from our module (the Dec 6 research found only the sensor
position in main RAM), so:

- A Gyroflow file made from this log alone loads in Gyroflow but does not
  change the result.
- It becomes useful together with an external gyro logger mounted on the
  camera (for example a phone or action-camera gyro log), once the two are
  merged into one file. That merge tool is a later step.
- For the IBIS study the log is useful on its own: it shows how far the
  sensor moved around each shot.

The numbers are not calibrated yet: the signs, the roll scale and the delay
between Nikon's time stamp and the sample. Until then the converter's output
is marked uncalibrated.

## Reading the log on the PC

```powershell
.venv\Scripts\python.exe tools\decode_z7_vrmot.py Z7VRMOT1.DAT
```

writes `Z7VRMOT1-decoded\` with `summary.json` (sessions, gaps, counter
jumps, problems), `ticks.csv` (once-a-second heartbeats), `events.csv`,
`batches.csv`, `samples.csv` (one row per new sample, 125 per second) and
`snaps.csv`. Exit code 0 is clean, 2 means it found problems (the files are
still written), 1 means the file could not be read. It reads run 1's file
(format version 1) and run 2's (version 2).

```powershell
.venv\Scripts\python.exe tools\z7_vrmot_to_gyroflow.py Z7VRMOT1.DAT --clip 1 --fps 29.97 --out DSC_0001.jsonl
```

makes the Gyroflow file for the first recording in the log (name it like the
video). Options for the frame size, crop, signs, roll scale and time offset
are in `--help`.

## Afterwards

The logger only reads memory, so it can stay on the card for normal
shooting if the run is clean. Otherwise I restore `a194c556` with your
typed OK.
