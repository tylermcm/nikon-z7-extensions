# Pixel-shift calibration step 1: measure-only camera test

December 3, 2026. Step 1 of [IBIS_CALIBRATION.md](IBIS_CALIBRATION.md).

| | |
| --- | --- |
| Build | `--pixel-cal-measure`, `.private/builds/20261203-pixel-cal-measure-01` |
| Module | 60,136 bytes, SHA-256 `6b1d84fff8667acca8dc5ec565e58d4a5eabe26617f1e83515b6470a05f88b0e` |
| Source | `z7-native-modules/plugins/lcd_pixel_cal_checkpoint.c`, `pixel_cal_measure.h` |
| Base | The camera-verified pixel-shift build with in-camera merge (de08429d), plus the Dec 1 Photo menu fixes. No pre-capture. |

## What it adds

After a complete 16- or 32-shot pixel-shift group, the camera measures every
frame against the first with the merge's alignment pass and writes
`PSC_nnnn.CSV` to the card root (nnnn = the first file number). The
In-camera merge row shows the progress, then OK or E and an error number.
Nothing is corrected and no profile is saved. 4- and 8-shot groups behave as
before.

Each CSV line has the frame, file number, sensor command (x, y counts), the
expected image shift, the measured shift (1/16 px), the difference, whether
the frame could be measured, its brightness gain and an error code.

## Checks run

- Emulator, `audit_z7_pixel_nikon.py --only pixel-cal`, 16 checks: one CSV per
  16- or 32-shot group with every frame and the series' exact commands,
  expected shifts, a clean E10 when a NEF is missing, files closed and memory
  returned; 4- and 8-shot groups are not measured.
- Rebuilds: the pre-capture build d4966745 and the camera-verified merge build
  de08429d are byte-identical, so nothing else changed.
- PC tool: `compare_z7_pixel_cal.py` on the Nov 28 four-shot NEFs.

The measurement itself is the merge's alignment pass, which matched the PC
byte for byte on the camera on Nov 28. Reading 32 NEFs on the camera is new.

## Camera steps

1. Tripod, a flat printed target with fine text and lines in both directions,
   steady light, manual exposure and focus, VR on.
2. Photo shooting menu → Pixel shift shooting: Number of shots **32**, mode
   **On (single photo)**.
3. Fully press and release the shutter once and don't touch the camera.
   32 frames, then the camera measures them for about 4–5 minutes. Wait until
   the In-camera merge row shows OK or an E number before turning it off.

32 shots repeat the 16 positions, so frames 17–32 show drift and how well
each position repeats. A 16-shot run also works and takes half the time.

## Checking it

```powershell
cd tools; ..\.venv\Scripts\python.exe compare_z7_pixel_cal.py PATH\PSC_nnnn.CSV --photos PATH\TO\NEF_FOLDER
```

It measures the same NEFs on the PC and prints camera, PC and expected shifts
per frame. Step 1 passes if the camera agrees with the PC within about
0.1 px. The half-pixel frames (5–16) show how close today's 10/9 half steps
land.
