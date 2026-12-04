# Video rotation on the NEFX line

December 4, 2026. Independent original Nikon Z7 C 3.80 work.
Design credit: JKWTCN's MIT [per-file video orientation](https://github.com/JKWTCN/z7ii-extensions/blob/f298964fdf6b0d20df0d3c6cad48a74aa5f5c339/docs/video-rotation.md).

| | |
| --- | --- |
| Build | `--video-rotation` implies `--pixel-merge-nefx` |
| Output | `.private/builds/20261204-video-rotation-01` |
| Module | 73,704 bytes, SHA-256 `202aae140b968c301cff5e58cbc1297e75b1875ded94d2ef6c1a3dbf619e2341` |
| Host | Installed API44 control, no host update |

## What changes

Each successful movie open or split saves that file's pose. Later camera turns
do not change it. The native track builder runs first. Only its 36 matrix bytes
at context `+0x109` may change. Pose 0 keeps Nikon's matrix. Poses 1, 2 and 3
write the 90, 270 and 180-degree matrices. Failed opens and unknown poses clear
old state. Missing or ambiguous contexts keep the native matrix.

The old API72 dependency came from `lcd_movie_orientation_checkpoint.c`
including `lcd_highlights_checkpoint.c`. Movie rotation uses native bindings
and module buffers. This checkpoint includes the NEFX line and its API44 worker.
The old API72 build is still separate and must not be staged on this host.

Install is tried once. The three copied native spans and track-builder span
must match C 3.80. Slot `0xA1F53324` must hold `0x1027E797`. The control pointer
must match. Mux state, file count and pending open/close must be idle or zero.
Code is cleaned before publication. The guards are checked again afterward.
A refusal is logged and is not retried. There is no live unload.

`A:\Z7VROT.DAT` records install status and reasons, open/split poses, actual
track matrices, failures and skipped contexts. It keeps the latest 128 entries.
The worker saves an 8,752-byte snapshot only with an idle mux and no files or
pending open/close. It waits three quiet seconds, limits saves to once per ten
seconds and stops after 40 attempts. There is no shutdown flush.
Decode privately with `tools/decode_z7_video_rotation_log.py INPUT --output PRIVATE_JSON`.

## Checks

- Build: two compiler passes are byte-identical; minimum API is 44.
- Emulator: 134 checks passed. The installed host loads the module. Sixteen
  real `0x102A9C2C` track-builder cases cover both supplied container kinds,
  two dimensions and all four poses. Only the matrix differs from native output.
  Native open/split event paths run with supplied file results. Refusal, no retry,
  split pose retention, failed opens, unknown/ambiguous contexts and idle log
  serialization pass. Kernel/cache, pose, file results and context inputs are supplied.
- PC: 26 checks passed on real synthetic MJPEG MOV and MP4 files. Our writer
  changes only the matrix. Our parser reads all four rotations. FFmpeg decodes
  all eight outputs. `ffprobe` is not installed. These are PC media fixtures.
- Five rebuilds are byte-identical: `f733cefa`, `2d8722a8`, `d16a3ef0`,
  `542dcd85` and `2f9a79af`. No long full gate was run.

## Camera steps

Run these only after separate owner staging approval.

1. Record three 5-second clips: level, rotated left and rotated right. Play
   each on the camera, then on a PC. Note the orientation in each player.
   Camera playback may keep its native landscape view. A PC player that honors
   the track matrix should show the recorded orientation.
2. Start another clip level. Turn the camera midway through it. On the PC,
   the whole clip should keep the orientation from its start.
3. Record a short upside-down clip to check 180 degrees. Note MOV or MP4,
   resolution and frame rate. Do not force a long split test yet.
4. Stop recording. Leave the camera awake and idle for at least 13 seconds.
   Power off and bring the card. Keep the clips and `Z7VROT.DAT` private.

## Review and restore

Frozen review: `.private/review/20261204-video-rotation-01`.
The prepared stage script accepts exact merge8, NEFX, trap-log or LV-boost
modules and preserves the active module under its own `.disabled` name.
It requires the matching recorded card identity and everyday `8dcee0e0`
parked on the card. It backs up root files and checks full readback.
The restore script saves the logs, parks this trial and restores everyday.
Both scripts require the owner's separate typed approval. Neither was run.

These guards do not prove physical task quiescence or cache visibility.
Camera startup timing, real encoder output, actual file splits, player behavior
and recovery for this exact candidate remain untested. A hang may require a
power cycle and module removal with a card reader. No card access, firmware
flash, host update or push was performed for this work.
