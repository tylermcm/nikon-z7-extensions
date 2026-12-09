# Subject tracking as Custom Setting a16

Status: **built, offline audit only. Not run on the camera.**

Design from JKWTCN's MIT z7ii-extensions
[Subject tracking](https://github.com/JKWTCN/z7ii-extensions/blob/126a292edb015ed420073633398d06a8177190df/docs/subject-tracking.md):
no tracker of our own, only Nikon's Auto-area tracking. The Z7 bindings are
independent work; see [SUBJECT_TRACKING_RESEARCH.md](SUBJECT_TRACKING_RESEARCH.md)
for every address.

| | |
| --- | --- |
| Module | `Z7APP.BIN`, 142,340 bytes, SHA-256 `87990101b3f3faf15fa66f4890c4fa7ff20ebbf4bd9971bd2a6d38cdefce1b92` |
| Build | `tools/build_z7_lcd_volatile.py --subject-track --output .private/builds/NEW` |
| Base | the native-placement WonderLantern build (`--native-placement`, `57264e90`), plus a16 |
| Source | `lcd_subject_track_checkpoint.c`, `subject_track.h`, `subject_track_menu.h` |
| Host | Installed host, no host change |
| Card file | `Z7STK.DAT` (16 bytes), created when a16 is first changed |

## What it does

- **Where:** Custom Settings > a16 **Subject tracking**, right after a15, OFF
  or ON. OFF is the default.
- **With a16 ON:** in photo mode, **AF-C** and **Auto-area AF**, on the
  shooting screen, the module raises Nikon's tracking reticle whenever it is
  not up. This is what pressing OK in Auto-area does on the Z7. So Auto-area
  in AF-C behaves like a subject-tracking mode:
  - half-press (or AF-ON) tracks the subject under the reticle;
  - releasing it returns the reticle to its start, ready again;
  - if the reticle goes away (standby, a menu, OK), it comes back.
- **Not touched:** every other AF-area mode, AF-S, MF and movie. To leave
  tracking, pick another AF-area mode or turn a16 OFF.
- **Never:** it does not raise the reticle while half-press or AF-ON is held,
  during a pixel-shift series, while a menu or playback page is open, or
  while Nikon is itself in the middle of a tracking change.
- **Pace:** at most one try every 0.5 s; after three failures in a row, one
  every 3 s.
- **Firmware check:** every Nikon word it relies on is checked at start-up
  (whole tracking-state and enter functions, the GUI setter, page, mode,
  property and clock functions). On any mismatch, or if the Custom Settings
  list could not be built, a16 stays off.

## How it differs from upstream

Upstream (Z 7II) adds "Subject tracking" as an extra AF-area choice in the
Photo shooting menu, i menu and buttons, swallows OK and exits through Nikon's
exit routine. On the Z7 the native AF-area list is not extended; a16 turns
Auto-area into the tracking mode instead. That keeps every native list and
control unchanged.

## Steps (about 10 minutes)

1. Photo mode, **AF-C**, **Auto-area AF**. Custom Settings > a16 Subject
   tracking: set **ON**. Back to the shooting screen.
2. Within a second the tracking reticle should appear, as after pressing OK.
3. Point it at a subject, half-press: does it track? Release: the reticle
   returns to its start. Repeat a few times.
4. Press OK while the reticle is up, and let the camera go to standby and wake
   it: the reticle should come back each time.
5. Switch to Single-point AF, then AF-S, then movie: no reticle, nothing
   changes. Back to AF-C Auto-area: the reticle is back.
6. Power off and on: a16 is still ON and the reticle comes back.
7. Set a16 **OFF**: Auto-area behaves as stock (OK raises the reticle as
   usual, nothing raises it by itself).

Tell me if the reticle flickers, comes back too fast or too slowly, appears in
a menu, or if focus behaves differently from Nikon's own OK tracking.

## Verified before the camera

Cloud session, December 9, 2026, stock C 3.80:

- Every other build (native-placement/WonderLantern `57264e90`, a15, f9, f10,
  RAW menu, Starlight, a14, the pre-capture AF builds and the everyday AF
  build) rebuilds byte for byte with the a16 sources present.
- `tools/audit_z7_subject_track.py`: **53 checks** on this module in the
  installed host loader (Unicorn, stock C 3.80):
  - every stock word matches and a16 is ready once the list is published; one
    changed word in the tracking-state function, the enter function, the GUI
    setter or its literal, or an unpublished row, leaves a16 not ready;
  - Nikon's 51 rows kept in order; a14, a15, a16 at rows 13-15 with a13's
    group, b1 after them, d9 moved to row 31; a16's events are d9's with OK
    calling its toggle; OK flips the value;
  - with Nikon's functions answered by recorders: enter is called once with a
    zero byte in states 0 and 1, and Nikon's GUI byte set to 2 only after a
    success; nothing in states 2-5, with a16 OFF or not ready, a page open,
    movie, AF-S, MF, half-press or AF-ON held, a pixel-shift job, or Nikon's
    GUI byte set; tries at least 500 ms apart, 3 s after three failures, a
    success resets that, and the clock may wrap;
  - `Z7STK.DAT`: loads ON/OFF, six kinds of damaged file mean OFF, a change is
    saved once after two quiet worker ticks, nothing else is written.
- QEMU (`tools/probe_z7_subject_track.py`, native keys, fresh host build):
  **22 checks**. The firmware checks pass in a real boot image; the list has
  59 rows; MENU > Custom Settings > a shows a16 **Subject tracking** after
  a15, OFF, code `a16`; OK turns it ON (value image ON, code `*a16`) and OFF
  again, the cursor stays, and a13, a14, a15 and b1 are untouched. The
  emulator runs no AF, so the reticle is not exercised there.
- Not done here: the reticle and focus behaviour, which only the camera shows.
