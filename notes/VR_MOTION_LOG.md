# VR motion log (RAM only): camera test

Status: **built, not staged.** Staging needs the owner's typed OK.

Module `aba07955…` (98,632 bytes). It is your current combined build
(trap focus a14 plus pixel shift with the release-key fix, `a194c556`) with
one addition: a logger that copies the camera's own record of where the
stabilized sensor is (sideways shift, up-down shift and roll, 125 times a
second) and saves it to the card. It is the first step towards Gyroflow
stabilization data from the Z7, and it also gives the IBIS study the real
sensor movement during each shot.

## What it does

- Nikon's body-VR task already keeps the last quarter second of measured
  sensor position in the camera's memory. The logger copies it, every 10 ms
  while it is logging.
- **It sends nothing to the VR chip** and changes no setting. It only reads
  memory and writes its own file. (The survey and the write test talked to
  the chip; this does not.)
- It logs:
  - while you half-press or press the shutter, during a capture, and for half
    a second after (at most 30 seconds per press, counted from the end of a
    recording if there was one);
  - during movie recording, from start to end (until its buffer is full,
    about 3 minutes in total per power-on);
  - once a second at other times, a short line showing whether Nikon is
    updating its record at all. This answers the first open question: in
    which situations Nikon keeps this record.
- It notices a press up to about one second late; Nikon's record reaches a
  quarter second back. So half-press for a second or two before shooting.
  It does not log in the first 5 seconds after power-on.
- It stays out of the way while Pixel shift, trap focus, a merge or the VR
  test features are on.
- It writes a new file each power-on: `Z7VRMOT.DAT` first, then
  `Z7VRMOT1.DAT` up to `Z7VRMOT9.DAT`; never while you press, shoot or
  record, nor in the 3 seconds after recording, and only 15 seconds or more
  after the last logging.
- Everything else in the build works as before.

| Card file | What it is |
| --- | --- |
| `Z7APP.BIN` | combined build plus the motion logger, SHA-256 `aba07955…`, 98,632 bytes |
| `Z7VRMOT.DAT`, `Z7VRMOT1.DAT`, … | motion logs, one per power-on, up to 261,120 bytes (255 KB) each |

## Before you start

- A zoom lens if you have one (for example the 24-70).
- Pixel shift off, trap focus off, photo mode.
- Vibration reduction: Normal.

## Steps (about 8 minutes)

1. Power on. Live view, camera on a table. Leave it for 20 seconds.
2. Pick the camera up. Half-press and hold for 3 seconds, release. Do this
   three times, about 5 seconds apart.
3. Take three single shots hand-held at about 1/15 s. Half-press for a
   second or two before each full press.
4. Set Vibration reduction Off. Half-press for 3 seconds, then take one
   shot. Set Vibration reduction back to Normal.
5. Roll test: hold the camera level, half-press and keep holding, slowly
   turn the camera about 10 degrees clockwise (as seen from behind) and back
   over about 3 seconds. Release.
6. Pan test: half-press and keep holding, slowly move the camera left, then
   right, then up, then down, about 3 seconds in all. Release.
7. Switch to movie mode. Leave the camera still for 15 seconds.
8. Record about 20 seconds hand-held while slowly panning or walking a few
   steps. Stop.
9. Leave the camera on for 30 seconds (the file is saved then).
10. Power off and bring me the card.

Tell me if anything feels different: slower live view, a lag, a freeze, an
error, a recording that stops early. If the camera freezes: battery out,
card out; without the card it starts as stock.

## What I will check

- The log file is there, and Nikon's record was copied without gaps.
- In which situations Nikon updates its record (idle, half-press, shot, VR
  Off, movie, recording).
- Steps 5 and 6 give the signs and the roll scale for Gyroflow.
- The movie clip: a Gyroflow file made from the log, to try in Gyroflow.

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
  sensor moved during each shot.

The first log also calibrates the numbers: the signs (steps 5 and 6), the
roll scale, and the delay between Nikon's time stamp and the sample. Until
then the converter's output is marked uncalibrated.

## Reading the log on the PC

```powershell
.venv\Scripts\python.exe tools\decode_z7_vrmot.py Z7VRMOT.DAT
```

writes `Z7VRMOT-decoded\` with `summary.json` (sessions, gaps, counter
jumps, problems), `ticks.csv` (once-a-second heartbeats), `events.csv`,
`batches.csv`, `samples.csv` (one row per new sample, 125 per second) and
`snaps.csv`. Exit code 0 is clean, 2 means it found problems (the files are
still written), 1 means the file could not be read.

```powershell
.venv\Scripts\python.exe tools\z7_vrmot_to_gyroflow.py Z7VRMOT.DAT --clip 1 --fps 29.97 --out DSC_0001.jsonl
```

makes the Gyroflow file for the first recording in the log (name it like the
video). Options for the frame size, crop, signs, roll scale and time offset
are in `--help`.

## Afterwards

The logger only reads memory, so it can stay on the card for normal
shooting if the run is clean. Otherwise I restore `a194c556` with your
typed OK, as after the survey.
