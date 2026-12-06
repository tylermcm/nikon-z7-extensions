# Trap focus on the original Nikon Z7

**December 5, 2026. Source update; no firmware or module binary is
distributed.** Read the [risk notice](../RISK_NOTICE.md) before trying anything.

Trap focus takes the photo for you the moment the subject comes into focus.
The original Z7 never had it. It now does, as Custom Setting **a14 Trap
focus**, drawn with Nikon's own a14 code images. In manual focus, hold the
shutter button halfway and turn the focus ring. When the camera reports the
subject in focus, the module presses the shutter and takes one photo, with
the camera's own sound, review and settings.

This is the first module on the original Z7 that presses the shutter itself
through Nikon's own full-press path, the one the shutter button uses. Pixel
shift takes its photos through a different route, the capture API.

*Verified on the project owner's original Z7 (C 3.80). It is still
experimental, source-only research firmware. See [Limits](#limits).*

This release also fixes how pixel shift selects single frame. See
[Pixel shift: release mode fix](#pixel-shift-release-mode-fix).

## Trap focus (Custom Setting a14)

**MENU → Custom Settings → a Autofocus → a14 Trap focus**, OFF or ON. It
comes after a13 and is **OFF at every power-on**.

1. Set manual focus, single frame and a shutter speed of 1/30 s or faster.
   Set Exposure delay mode to Off.
2. Set a14 to ON and leave the menu.
3. Hold the shutter button halfway and turn the focus ring through focus. The
   camera takes one photo.
4. Let go, press halfway again and turn through focus for the next photo.

How it behaves:

- **One photo per half-press.** Holding near focus takes no more, even though
  the in-focus signal flickers there.
- Turning a14 ON doesn't arm it; it arms on the next half-press.
- If you press the shutter fully yourself during the trap's 200 ms press, your
  press takes over. The camera takes one photo, not two.
- It never changes a camera setting.
- Pixel shift and a14 can't be on at the same time: only one of them can own
  the shutter button.

**Single frame only.** In a continuous release mode or with the self-timer,
a14 takes no photo. That is on purpose: this first version takes one photo per
half-press, and it checks for single frame before every press. It also takes no
photo outside MF, at Bulb or Time, in movie mode, with a menu or playback open,
or while pixel shift or a merge is running. Each refusal is logged.

### Camera results (December 5)

| Build | Result |
| --- | --- |
| `d46a1521` | Six photos, one per half-press, each on the first in-focus report of that half-press. Nikon's own photo-taking path accepted every press and finished each photo about 1.4 s later. Half-presses held for up to 9 s after a trap photo took no more. Once, the owner pressed fully 13 ms after the trap; the owner's press took over and the camera took one photo. |
| `a194c556` (with the pixel shift fix below) | Passed again. The first four tries took no photo, correctly, because release mode was still Continuous L from the pixel shift test. After the owner selected single frame, the next two half-presses each got one trap press, and Nikon's press path came back both times. |

Build it with `--trap-fire`. [TRAP_FIRE_TEST.md](TRAP_FIRE_TEST.md) has the
camera steps, every refusal, the log (`Z7TRAP.DAT`, read with
`tools/decode_z7_trap_log.py`) and the offline checks. The same build includes
pixel shift with the in-camera merge.

### How it got there

1. **The dry trap** in the last release clicked at focus but never took a
   photo. See [TRAP_A14_TEST.md](TRAP_A14_TEST.md).
2. **`3271b623`:** a14 wouldn't stay ON. Nikon fills in its full-press handler
   only after the first full press since power-on, and the trap's safety check
   expected it to be there already.
3. **`6eb9b12b`:** a14 stayed ON and armed, but no photo was taken, and its log
   stopped saving after 16 seconds.
4. **`4fb6f5b0`:** the log showed the trap saw focus and tried five times, but
   one of its own checks refused each time. It read a copy of exposure
   compensation as if it were the self-timer.
5. **`d46a1521`:** reads single frame and the self-timer from the two settings
   Nikon's own release-mode list writes. It works.

## Pixel shift: release mode fix

Pixel shift switches to single frame for each group and puts your release mode
back afterwards. Before this release it changed the wrong two settings, the
same mix-up the trap had: it set the continuous speed instead of selecting
single frame, and it wrote a copy of exposure compensation it took for the
self-timer. Because of that, it refused to start a group with negative exposure
compensation, or with more than +1 2/3 EV.

Now it selects single frame through the same two settings Nikon's release-mode
list writes, and restores them afterwards. If you pick another release mode
during a group, your choice stays. Exposure compensation is never touched.

On the camera (December 5, build `a194c556`), a group started from Continuous L
with -1 EV shot without refusing, and release mode was back on Continuous L
afterwards. The Pixel shift row in the Photo shooting menu shows its name
normally; earlier notes said it was blank on the camera.

Not checked on the camera: starting a group from the self-timer or from
Continuous H. The offline checks cover both (see commit `6945ff5`).

## Also in this release

**Research only, not for everyday use:**

- **Stabilizer chip survey** (`--vr-survey`): the trap focus build plus a
  read-only survey of the stabilizer (VR) chip's memory. It is the first step
  in studying the Z7's stabilization, and it ran once on the camera. The reads
  work, about 5 ms per 128 bytes. The chip's tuning table matches its built-in
  defaults, and its memory starts fresh at every power-on. **With Vibration
  reduction Off, the chip stopped answering** partway through a read, and
  Nikon's VR service stayed busy until the camera was turned off. This build
  doesn't guard against that yet, so don't run it with Vibration reduction
  Off. See [VR_SURVEY_TEST.md](VR_SURVEY_TEST.md).

## Limits

- **One camera.** Verified only on the owner's original Z7 at C 3.80. Other
  bodies, other firmware versions and the Z7 II aren't supported by these
  modules.
- **Trap focus:**
  - Single frame and MF only. Continuous release modes, the self-timer, Bulb
    and Time are refused.
  - Tested with one lens at 1/30 s or faster. Long exposures, other lenses and
    Exposure delay mode haven't been tested; keep Exposure delay mode Off.
  - What happens when the buffer or the card is full isn't tested.
  - Avoid the interval timer, time-lapse movie and focus shift shooting. The
    trap checks Nikon's four "busy" conditions, but which condition is which
    isn't proved.
  - OFF at every power-on. My Menu and Recent settings can't list a14, and
    Reset custom settings leaves it alone.
  - Use a card with nothing important on it. If anything sticks, turn the
    camera off and on.
- **No binaries.** No stock or modified Nikon firmware and no module files
  are distributed. Running a module needs the module host on the camera. A
  failed or incorrect flash can brick a camera. Read the
  [risk notice](../RISK_NOTICE.md).

The module framework and pixel shift idea come from
[JKWTCN's Z7 II extensions](https://github.com/JKWTCN/z7ii-extensions)
(MIT). See [CREDITS.md](../CREDITS.md).
