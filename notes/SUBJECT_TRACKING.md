# Subject tracking as Custom Setting a16

Status: **built, offline audit only. Not run on the camera.**

Design from JKWTCN's MIT z7ii-extensions
[Subject tracking](https://github.com/JKWTCN/z7ii-extensions/blob/126a292edb015ed420073633398d06a8177190df/docs/subject-tracking.md):
no tracker of our own, only Nikon's Auto-area tracking. The Z7 bindings are
independent work; see [SUBJECT_TRACKING_RESEARCH.md](SUBJECT_TRACKING_RESEARCH.md)
for every address.

| | |
| --- | --- |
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
- `tools/audit_z7_subject_track.py` (results below).
