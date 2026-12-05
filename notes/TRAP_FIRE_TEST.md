# Trap focus: first real trap build

Build `--trap-fire`. The first camera try (build `3271b623`) couldn't turn a14
ON; see [Camera result](#camera-result-december-5). The fixed build is ready for
its first shooting test.

This is the first build in which a module on this original Z7 presses the
shutter itself. It uses Nikon's own full-press path, the one the shutter button
uses, not the capture API the pixel-shift builds use. **Use a card with nothing
important on it.** If anything sticks, power-cycle: Trap focus is Off at every
power-on and the module state is cleared.

## What it does

The a14 row is unchanged: Custom Setting a14 Trap focus, OFF or ON, with
Nikon's a14 images. With a14 ON, in MF, hold the shutter button halfway and
turn the focus ring. The first time the camera reports the subject in focus, the
module presses the shutter fully for 200 ms and lets go: one photo, with the
camera's own sound, review and settings.

- One photo per half-press. Holding near focus takes no more, even though the
  in-focus signal flickers about 30 times a second there.
- Let go of the half-press and press halfway again for the next photo.
- ON alone doesn't arm it. It arms on the next half-press after ON.
- If you press the shutter fully yourself during its 200 ms press, your press
  takes over. Nikon sees one press, not two.
- Half-press edges always reach Nikon unchanged. The module sends its full-up
  before Nikon sees the half-press end.
- It never changes a camera setting and no longer plays the dry trap's click.

## When it refuses

At the moment of focus the module checks the camera's state. If any check
fails, it takes no photo, logs the reason, and waits for the next half-press.

- Focus mode isn't MF.
- The shutter button isn't held halfway, is held fully, or AF-ON is the only
  thing holding it.
- Release mode isn't single frame, or the self-timer is on.
- The shutter speed is Bulb or Time.
- Nikon has one of the four "busy" conditions set that its own release
  function refuses on. Their names aren't proved; interval timer, time-lapse,
  focus shift and a capture in progress are the likely ones.
- Movie mode, a menu, playback or one of this module's menus is open.
- Pixel shift or an in-camera merge is armed or running, or a capture is
  already in progress.
- Nikon is holding shutter input off (inhibit).
- The module's checks of Nikon's code layout fail. Then a14 also turns itself
  off.

## Avoid in the first test

- Interval timer, time-lapse movie and focus shift shooting. The busy check is
  meant to cover them, but which condition is which isn't proved.
- Bulb and Time. They are refused, but leave the shutter speed at an ordinary
  value such as 1/125 s.
- Exposure delay mode: set it to Off. It isn't checked. With it on, the photo
  should simply come later, as with the button.
- Continuous release modes and the self-timer. They are refused.
- Pixel shift. While it is set, a14 won't turn ON, and the other way round:
  only one of them can own the shutter button.

## Camera steps

1. Card with nothing important on it. MF, single frame, self-timer off,
   shutter speed about 1/125 s, Exposure delay mode Off. Start with a14 OFF.
2. Set a14 ON. Half-press and turn the focus ring through focus. Expect one
   photo with the normal sound and review.
3. Keep the half-press and rock the focus ring around focus. Expect no more
   photos.
4. Let go, half-press again and turn through focus. Expect one more photo.
5. Set AF-S and take normal shots with the button. The trap must not add a shot
   or delay the release.
6. Set a14 OFF. Normal shooting must work.
7. Leave the camera idle for 15 s so the log is saved, then power off.

If input sticks or the camera stops responding, power-cycle. Don't keep
pressing buttons or repeat the test. Report what happened.

## Log

`Z7TRAP.DAT` keeps the old logger prefix and adds a fire trailer, version 3
(58,904 bytes in all). Its header says which readiness checks pass, one bit
each, so a refused a14 ON shows its reason. Each attempt records the focus report and input times,
the half-press epoch, a snapshot of every check, the result or refusal reason,
down and up times, the up reason (timer, half-up, watchdog, takeover, a14 OFF)
and the inhibit state. A still-file event is also logged, but it isn't proved to
belong to the press and doesn't shorten the 200 ms hold. Saves happen on the
module worker after 3 s of quiet, at least 10 s apart, at most 40 per power-on. There is no save at
power-off, so keep the camera idle for 15 s first.
`tools/decode_z7_trap_log.py` reads version 1, 2 and 3 trailers.

## Camera result (December 5)

Build `3271b623`: the a14 row showed, but it wouldn't stay ON. Pixel shift and
the other features worked. The log said why: the trap's code-layout check
failed, so the module switched a14 back to OFF each time.

Nikon's shutter-button task fills in the camera's half-press and full-press
handlers only when that button event first happens after power-on. Until the
first full press, the full-press handlers are empty. The trap expected them to
be filled at all times, so it refused. That check also kept the trap from
pressing an empty handler.

Build `6eb9b12b` accepts an empty handler or Nikon's own one. Before it presses
the shutter, it stores Nikon's handler, the same one the button task would
store. The emulator now starts from empty handlers and shows a14 staying ON and
firing; on `3271b623` the same check shows a14 switching itself off.

## Offline checks

In an emulator with Nikon's original C 3.80 code and the built module:

- Fire behavior: one press per half-press, 30 Hz flicker, full-up before
  half-up, a14 OFF cleanup, takeover, inhibit, the 200 ms timer and 1.5 s
  watchdog, stale reports, every refusal, and code-layout changes.
- The busy check matches Nikon's own condition test, run unchanged on the same
  bits. Plain MF single-frame shooting fires with no injected state.
- Static check: the trap reaches only the expected native functions and never
  the capture API.
- Decoder, 16-shot placement, and the existing logger and dry trap audits.
- All 26 earlier builds rebuild byte-identical.

The private report has the counts and hashes. Menus didn't change, so no new
QEMU menu walk was run.

## Still unproved

- The names of Nikon's four busy conditions.
- That the shooting view reads menu and playback state 4, and zero in the two
  native capture-state words. These come from reading Nikon's code, not from
  the camera. If either is wrong, the trap refuses every time and the log shows
  which check.
- Exposure timing: when Nikon accepts the press, and whether 200 ms is enough
  on every lens and setting.
- Buffer-full and card-full behavior. Nikon should treat the press like a quick
  button press.
- One camera: the owner's original Z7 at C 3.80.
