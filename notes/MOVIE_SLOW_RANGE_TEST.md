# Movie slow shutter, step 2: 1/15, 1/8 and 1/4 s (recording refused)

December 4, 2026. EXPERIMENTAL. Independent original Nikon Z7 C 3.80 work.
The study follows JKWTCN's MIT z7ii-extensions (movie_slow_shutter). Only
original-Z7 addresses are used.

| | |
| --- | --- |
| Build | `--movie-slow-range` implies `--pixel-merge-nefx`, installed API44 host |
| Module | 73,896 bytes, SHA-256 `d6a5f3d36c1b8742faa0f066707ca11ccaab3e178ac3184a63eb63508c7e4aa5` |
| Source commit | `3164239` (flag `84b2687`) |
| Review | `.private/review/20261204-movie-slow-range-01` |
| Log | `A:\Z7MSR.DAT`, 880 bytes |

## What it does

In movie mode M, the shutter speed list also offers 1/15, 1/8 and 1/4 s.
Recording at those speeds isn't supported yet, so the camera refuses the record
press. At 1/25 s or faster, recording works as usual.

- At 1/15, 1/8 or 1/4, a record press may flash REC briefly. Then REC goes off
  and no file is made.
- While one of the three speeds is selected, recording stays blocked in every
  mode until 1/25 or faster is set again in movie M.
- The list goes back to stock while recording, outside movie M, at 50p or 60p,
  and after any error. Nothing is saved in flash: a power cycle restores stock.

## Camera steps

Staging needs the owner's separate approval. Use a charged battery. Set the
selector to movie, exposure mode M, 24p, 25p or 30p.

1. Turn the main command dial toward slower. Check it reaches 1/15, 1/8 and
   1/4, and stops at 1/4.
2. At 1/15, press record once. Wait 3 seconds.
3. Do the same at 1/8 and at 1/4.
4. Set 1/25. Record a 5-second clip and stop.
5. Set 1/15 and press record twice quickly. Wait 3 seconds.
6. Set 1/25. Record another 5-second clip and stop.
7. Switch to photo mode and wait about 10 seconds so the log saves. Power off.

## Please note

- Whether REC showed after each slow press, and for how long (not at all, a
  flash, about a second, longer).
- Whether the camera kept responding (dial, menus, shutter).
- Whether any movie file appeared for the slow presses.
- Whether the later normal recordings worked (length and sound).

If REC stays on or the camera stops responding, turn the camera off. If it
won't turn off, remove the battery. Then send the notes and the card.

## Checks

- Unicorn audit `tools/audit_z7_movie_slow_range.py`: 138 checks pass. The
  real C 3.80 list publish and dial code run in the audit. The real movie
  controller task and start routine run beside the module through the private
  refusal harness. Covered: a refused press from state 1 and state 2 returns to
  idle with no recorder call, the repeat and stuck paths, the lever set and
  cleared only while idle and never during a recording, a normal start after a
  clear, the list restore paths, the 20 ms poll and the log.
- The candidate and 19 earlier builds rebuild byte-identically from `3164239`,
  including keep-awake `973353b4` and 16-shot merge `276f0f00`.
- The QEMU menu walk was tried, but the module didn't load there (the walk tool
  can't run full NEFX modules), so there are no screenshots. The REC lamp, the
  UI and real recorder timing are untested.

## Staging and restore

`.private/stage-lcd-movie-slow-range-01.py` accepts everyday `8dcee0e0`,
Starlight 03 `99f8c313`, keep-awake `973353b4` or 16-shot merge `276f0f00` as
the active module, with its complete staging record, and parks it under its own
`.disabled` name. `.private/restore-after-lcd-movie-slow-range-01.py` copies
`Z7MSR.DAT` and the other logs first, then puts that module back. Both need an
owner approval quote. Neither was run.

Decode the log with `tools/decode_z7_movie_slow_range_log.py Z7MSR.DAT`.
