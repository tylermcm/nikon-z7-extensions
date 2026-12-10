# Rear-monitor start-up splash (`--splash`)

Status: **built; offline audit and emulator runs only. Not run on a camera.** Picture, or a clip of up to 3 s with sound.

With `Z7SPLASH.RFG` at the root of the card, the module shows that picture full
screen on the rear monitor when the camera starts. It stays for 2 seconds, or
until a button is pressed, then Nikon's screen comes back exactly as it would
have been. Without the file nothing changes and nothing is allocated. Nothing
is written to the card or to any setting, and no firmware is changed.

## Making the file

```bash
python3 tools/z7_splash_image.py photo.jpg
```

- `--fill` fills the frame and crops, instead of fitting inside it with bars;
- `--text 'Z7\nEXTENSIONS'` makes a plain text card;
- `--background`, `--colour` set the colours; `--preview p.png` writes a
  720x480 preview.

Copy the resulting `Z7SPLASH.RFG` next to `Z7APP.BIN`; delete it to turn the
splash off. The format is the composition reference's (`Z7R1`, 360x240 RGBA,
CRC-32), shown 2x. The splash is always opaque.

## A clip with sound

```bash
python3 tools/z7_splash_clip.py clip.mp4 --preview
```

This writes two files, `Z7SPLASH.CLP` (the picture) and `Z7SPLASH.WAV` (the
sound), taken from the start of the video. Put both next to `Z7APP.BIN`.
While a clip is on the card, a `Z7SPLASH.RFG` picture is ignored.

Options:
- `--start` and `--length` pick which part of the video to use, at most 3 s;
- `--detail` gives a sharper 360x240 picture at 12 frames a second;
- `--fill` fills the screen and crops instead of fitting it with bars;
- `--audio voice.wav` takes the sound from another file;
- `--no-audio` makes a clip without sound;
- `--sound-seconds 1` shortens the sound to one second;
- `--preview` also writes `preview.gif`, showing the monitor as it will look.

On the camera:
- **Sound and picture start together.** The sound starts at the moment the
  first frame is drawn, and each later frame is chosen by the camera's clock
  from that same moment, so they stay in step.
- **When it ends.** The clip ends at its own length, or the picture ends at the
  first button change. The sound has no stop, so it plays to its end (at most
  3 s).

The clip format is `Z7C1`:
- a 64-byte header with a CRC-32;
- one 256-colour palette shared by every frame;
- the frames, run-length coded, each checked when the file loads.

The limits are 3 s, 90 frames and 2 MiB; the frame size must scale evenly to
720x480. The sound must be 48 kHz 16-bit PCM, at most 3 s. It plays at full
level through the shutter-sound engine, which the splash installs if no
shutter sound did. A synthetic 3 s test video came to 649 KB of clip and
576 KB of sound.

**Before the first camera try, shorten the sound: `--sound-seconds 1`.** The
camera has played one-second sounds; three seconds in one buffer is new to
Nikon's audio driver. Once one second plays cleanly, try the full length.

## How it works

Nikon repaints only what changes, and it draws its soft-edged text and icons
blended over whatever its GUI layer holds. So the splash must never be in the
layer while Nikon paints. Around each Nikon paint walk (the host's
`before_paint` / `after_paint` hooks, GUI task):

- **show** (first suitable walk): copy the layer (720x480 RGBA, bottom-up)
  into a saved copy, then draw the splash through Nikon's image path (lock,
  target 2, producer `0x10430257`, `vgFinish` `0x1042EB0F`, unlock);
- **before each walk**: Nikon's transparent clear (command `0x42010017`,
  poster `0x1042F5F7`: clear colour 0, `vgClear`) and the saved copy drawn back
  1:1, then `vgFinish`. Over a transparent layer Nikon's blend writes every
  saved pixel exactly, transparent and half-transparent ones included;
- **after each walk**: `vgFinish` (Nikon's walk is queued on the GPU), copy the
  layer into the saved copy, draw the splash again, `vgFinish`;
- **end** (2 s, or switch word SW0 `0xA1F90AA4` changes): after a walk the
  layer already holds Nikon's screen, so nothing is drawn. If no walk comes
  within 0.4 s of the end, the worker puts the saved copy back itself.

The monitor shows a separate 1024x682 overlay that Nikon builds from the GUI
layer after its walk, not the GUI layer itself. In emulated live view, Nikon's
frame finishes always fall between an after-paint and the next before-paint
(80 of 80), so Nikon's own screen under the splash is never shown.

It shows only at the first walk within 3 s of Nikon's first walk, on the rear
monitor, and not over a menu or playback. Otherwise it gives up (status
`NO_SCREEN`) and frees its buffers; it also gives up 30 s after loading if
Nikon never paints. If Nikon moves to another target (for example the EVF)
while it is up, it simply stops.

## Evidence

- `tools/audit_z7_splash.py`: **29/29**. It runs offline in the installed
  host loader, with the GPU calls carried out on a synthetic layer by
  straight-alpha blending. It covers:
  - missing, short, bad-header and bad-CRC files, and a changed Nikon
    function: each refused, nothing kept;
  - showing: exactly the splash at 2x, with Nikon's screen kept;
  - before each walk: exactly Nikon's screen back;
  - after a button press, after the time-out, or when the worker ends it:
    the layer is **byte-identical** to the same Nikon paints with no splash,
    half-transparent edges included;
  - another target, a menu, or no paints: never shown, buffers freed;
  - clock edge: an even millisecond once made the time-out fire at once.
    Fixed; all time stamps are odd.
- `tools/probe_z7_splash.py` (emulated photo live view, real host, modeled
  card):
  - **held variant:** the layer is exactly the splash; 37 screen samples
    during 33 Nikon repaints all show the splash; a button change ends it,
    and no splash pixels are left;
  - **2 s build:** shown for 2,120 ms of guest time, ended by the time-out,
    buffers freed.

  After the splash, the GUI layer matches a run with no splash file except
  Nikon's blinking "ISO AUTO" label: 1,084 pixels in its blink phase.

Clip (`tools/probe_z7_splash.py --clip-file`, emulated live view): a 3 s,
20 fps clip ran for 3,074 ms and ended by itself. It drew 23 of its 60 frames
(10 different screens sampled), because a frame can only reach the monitor
when Nikon updates it, about 7-8 times a second in the emulator. Nikon's
screen came back and the buffers were freed.

The sound cannot run in the emulator: it stops at the first write to the
audio hardware it does not model. The sound has to be tried on the camera.

## Limits

- **Frame rate depends on the camera.** Frames reach the monitor only when
  Nikon updates the screen. The emulator managed about 7-8 a second; the
  camera's rate is not measured yet. Frames in between are skipped, so the
  sound is never delayed.
- **The sound is untested on the camera.** See above: start with
  `--sound-seconds 1`. It is not stopped by a button.

- **Rear monitor only.** The EVF uses its own 1024x688 layers; when the EVF is
  the target the splash is not shown.
- **It comes after Nikon's first screen.** The module starts once Nikon's UI
  is up, so Nikon's first frame can appear briefly before the splash. A
  first-frame splash needs a firmware hook (`SPLASH_SCREEN_FEASIBILITY.md`).
- **Memory.** While the splash is up it allocates:
  - a 1.38 MB copy of the screen;
  - the picture (353 KB), or the clip file (up to 2 MiB) and one decoded
    frame;
  - the sound (up to 576 KB).

  All of it is freed when the splash ends; the sound is freed once it has
  finished. If the
  camera refuses, the status is `NO_MEMORY` and nothing is shown.
- **Button.** Any change of SW0 counts; on the camera another bit there could
  end it early (harmless).
- The overlay timing is the emulator's model of Nikon's display path, not a
  measurement on the camera.

Module (`--splash`), 151,700 bytes:
SHA-256 `74b374bf14f207577e66d53e6a91a7517d68bbabd04d5a6bc3e0e31d4ef583d0`.
