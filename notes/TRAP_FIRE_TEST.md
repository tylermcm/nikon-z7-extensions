# Trap focus: first real trap build

Build `--trap-fire`. Four camera tries so far; see
[Camera results](#camera-results-december-5). The first (`3271b623`) couldn't
turn a14 ON. The second (`6eb9b12b`) turned ON and armed but never took a photo,
and its log stopped saving partway through the test. The third (`4fb6f5b0`)
logged every step: the trap saw focus and tried to press five times, but one of
its own checks refused every time. That check read a copy of exposure
compensation as if it were the self-timer. The fourth (`d46a1521`, the current
build) reads single frame and the self-timer from the settings Nikon's own
release-mode list writes, and it works: in its first test it took six photos,
one per half-press. Build `a194c556` is `d46a1521` plus the pixel-shift fix
that selects single frame through the same settings (commit `6945ff5`). Its
trap code is unchanged.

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
- Release mode is not single frame, or the self-timer is on. Nikon stores these
  as two settings (single or continuous, and a self-timer flag); the trap reads
  both.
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
- Bulb and Time. They are refused. Any ordinary shutter speed of 1/30 s or
  faster is fine; set the ISO to suit the light.
- Exposure delay mode: set it to Off. It isn't checked. With it on, the photo
  should simply come later, as with the button.
- Continuous release modes and the self-timer. They are refused.
- Pixel shift. While it is set, a14 won't turn ON, and the other way round:
  only one of them can own the shutter button.

## Camera steps

1. Card with nothing important on it. MF, single frame, shutter speed 1/30 s
   or faster, Exposure delay mode Off. Start with a14 OFF.
2. Take one normal photo with the shutter button, so the card has a photo from
   this power-on to compare against.
3. Set a14 ON. Half-press and turn the focus ring through focus. Expect one
   photo with the normal sound and review.
4. Keep the half-press and rock the focus ring around focus. Expect no more
   photos.
5. Let go, half-press again and turn through focus. Expect one more photo.
6. Press the shutter button fully yourself and note whether that photo is
   taken and shows in playback. This tells whether the shutter button still
   works after the trap's press.
7. Set a14 OFF. Normal shooting must work.
8. Leave the camera idle for 30 s so the log is saved, then power off.

If input sticks or the camera stops responding, note what still works (live
view, menus, playback), wait 30 s, then power-cycle. Don't keep pressing buttons
or repeat the test. Report what happened.

## Log

`Z7TRAP.DAT` keeps the old logger prefix and adds a fire trailer, version 5
(59,032 bytes in all). Its header says which readiness checks pass, one bit
each, so a refused a14 ON shows its reason. Each attempt records the focus
report and input times, the half-press epoch, a snapshot of every check, the
result or refusal reason, down and up times, the up reason (timer, half-up,
watchdog, takeover, a14 OFF) and the inhibit state. A still-file event is also
logged, but it isn't proved to belong to the press and doesn't shorten the
200 ms hold.

Since version 4 a 32-word diagnostic block follows the attempts. Version 5
keeps the same layout; its two release fields hold single or continuous and the
self-timer flag. The block holds:

- The trap's last step on the input task: report taken, checks read, calling
  Nikon's full press, back from it, hold timer set, calling Nikon's release,
  back from it. Each Nikon call is counted going in and coming back, so a call
  that never returns shows as one more "in" than "back".
- When the input task, the module worker and the alarm last ran, and how often.
- How many in-focus reports arrived, how many were used, and why the last one
  wasn't (not armed, a14 OFF, settings changed, no half-press yet, already used
  this half-press). Also why the last half-press didn't arm.
- What held saves back since the last save, and how many saves were forced.
- A few Nikon words sampled at each save: shutter button state, inhibit,
  capture state and the two full-press handlers.

Saves happen on the module worker after 3 s of quiet, at least 10 s apart, at
most 40 per power-on. Since version 4 it also saves when a log stream is never
quiet for 3 s, 20 s after the last save, and retries a save that a half-written
attempt record refused. There is no save at power-off, so keep the camera idle
for 30 s first. `tools/decode_z7_trap_log.py` reads version 1 to 5 trailers.

## Camera results (December 5)

### Build `3271b623`: a14 wouldn't stay ON

The a14 row showed, but it wouldn't stay ON. Pixel shift and the other features
worked. The log said why: the trap's code-layout check failed, so the module
switched a14 back to OFF each time.

Nikon's shutter-button task fills in the camera's half-press and full-press
handlers only when that button event first happens after power-on. Until the
first full press, the full-press handlers are empty. The trap expected them to
be filled at all times, so it refused. That check also kept the trap from
pressing an empty handler.

Build `6eb9b12b` accepts an empty handler or Nikon's own one. Before it presses
the shutter, it stores Nikon's handler, the same one the button task would
store. The emulator now starts from empty handlers and shows a14 staying ON and
firing; on `3271b623` the same check shows a14 switching itself off.

### Build `6eb9b12b`: armed, never took a photo, log stopped

The owner turned a14 ON, half-pressed in MF and turned through focus several
times over a minute or two. The focus square flashed green at focus. No photo
was taken, and the camera didn't freeze. The card has no photo at all from that
power-on.

The log covers only the first 16 s: a14 ON, every readiness check passing, the
release alarm created, and three half-presses. The last half-press started at
11.1 s and was still held when the log last saved. No in-focus report had
arrived yet; in the earlier dry-trap test the first one came 4 s into a
half-press. Nothing after 16 s was ever saved, although the camera stayed on
and idle for more than a minute.

The trap wrote its attempt record and called Nikon's full press inside the same
guarded section. If that Nikon call never returned, the section stayed open and
every later save was refused, which matches the log's symptom. The `4fb6f5b0`
test later showed the trap never reached that call (see below). A stuck call
would likely also leave the shutter button dead for the rest of that power-on, while
live view, focus display and menus kept working. The emulator can't show what
Nikon does next: its model stops at the point where Nikon hands the full press
to its listeners.

The emulator does reproduce the log side. With Nikon's full press made to never
return, `6eb9b12b` never saves again; the current build saves at its next
quiet pass and the file shows the trap waiting on Nikon's full press. With the focus report
stream never quiet for 3 s, `6eb9b12b` never saves in 60 s; the current build
saves three times.

### Build `4fb6f5b0`: tried five times, refused by its own check

The owner took a normal photo, turned a14 ON, half-pressed in MF and turned
through focus on two tries, then pressed the shutter fully, turned a14 OFF and
took another photo. The trap took no photo. All three button photos are on the
card, and their times match the full presses in the log, so the shutter button
kept working after the trap's tries.

The log saved 12 times over 221 s. The focus square's in-focus signal reached
the trap 172 times. Five times it was the first one in a half-press, and each
time the trap read its checks in the same millisecond and refused. Nikon's
shutter code was never called. Every check passed except one: a camera setting
the trap took for the self-timer read 6, with single frame selected and no
self-timer. That setting turned out to be a copy of exposure compensation; 6 is
+1 EV.

So the earlier explanation for `6eb9b12b`, a shutter call that never came back,
doesn't hold: that build had the same check and would have refused the same
way. Why its log stopped at 16 s isn't settled; the current logger's forced and
retried saves cover the causes found.

Nikon's release-mode list stores the mode as two settings: single versus
continuous (with a separate continuous speed), and a self-timer flag. The old
check read the continuous speed, which Nikon keeps while single frame is
selected, so it would also have let the trap fire in continuous low. The
current build checks the two settings the list writes. In the emulator it now
presses in the camera's exact logged state and refuses in continuous low, high,
high extended and the self-timer; build `4fb6f5b0` does the opposite in each
case.

### Build `d46a1521`: works

The owner turned a14 ON, half-pressed in MF and turned the focus ring through
focus several times: "it worked that time". The log has six trap presses, each
in its own half-press and each on the first in-focus report of that half-press.
Nikon's full press came back every time, and Nikon finished a still file 1.40
to 1.46 s after each press. Half-presses held for up to 9 s after a trap photo
took no more photos.

- Five presses were let go by the 200 ms timer. In the sixth the lens was
  already in focus at the half-press, the trap pressed 25 ms later, and the
  owner pressed fully 13 ms after that. The owner's press took over and Nikon
  took one photo, as designed.
- With the three button-only photos that makes nine files, DSC_9184 to 9192.
  DSC_9188 to 9192 are on the card, and their time gaps match the log to within
  0.1 s, so DSC_9189, 9190 and 9191 are trap photos. DSC_9184 to 9187 had been
  removed from the card before it was read; Nikon's file numbers and the log's
  still keys show they were written.
- Every press read single frame and no self-timer, the shooting view's menu and
  playback state 4, and zero in both native capture words.

### Build `a194c556`: works, with pixel shift

The owner ran the pixel-shift test first: Continuous L with -1 EV exposure
compensation. The group shot without refusing, and release mode was back on
Continuous L afterwards. Then the trap: "all pass".

The log has six trap attempts. The first four were refused, correctly, because
release mode was still Continuous L from the pixel-shift test. After the owner
picked single frame, the next two half-presses each got one trap press. Nikon's
full press and full release came back both times. The Pixel shift row in the
Photo shooting menu shows its label normally.

## Offline checks

In an emulator with Nikon's original C 3.80 code and the built module:

- Fire behavior: one press per half-press, 30 Hz flicker, full-up before
  half-up, a14 OFF cleanup, takeover, inhibit, the 200 ms timer and 1.5 s
  watchdog, stale reports, every refusal, and code-layout changes.
- The busy check matches Nikon's own condition test, run unchanged on the same
  bits. Plain MF single-frame shooting fires with no injected state.
- Release checks: the camera's logged state from the `4fb6f5b0` test fires;
  continuous low, high, high extended and the self-timer refuse; a remembered
  continuous speed or any exposure compensation doesn't. Nikon's own property
  lookup, run in the emulator, returns each release setting from the word the
  trap reads.
- Version 4: Nikon's full press and release are entered with the record section
  closed; a press that never returns still gets saved with its step; a refused
  save is retried with no new events; a never-quiet stream still saves after
  20 s; every diagnostic count and reason.
- Static check: the trap reaches only the expected native functions and never
  the capture API.
- Decoder, 16-shot placement, and the existing logger and dry trap audits.
- All 26 earlier builds rebuild byte-identical.

The private report has the counts and hashes. Menus didn't change, so no new
QEMU menu walk was run.

## Still unproved

- The names of Nikon's four busy conditions.
- Exposure timing on other lenses and settings. The 200 ms press was enough
  in the `d46a1521` test (one lens, 1/30 s or faster); long exposures, other
  lenses and Exposure delay mode aren't tested.
- Buffer-full and card-full behavior. Nikon should treat the press like a quick
  button press.
- One camera: the owner's original Z7 at C 3.80.
