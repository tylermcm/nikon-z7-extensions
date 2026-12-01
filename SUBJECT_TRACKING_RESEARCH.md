# Subject tracking and focus improvements (original Z7)

Status: **research**, offline only.
- Reacquire after occlusion has a prototype build (see below). It has never
  run on a camera and is not a card candidate.
- Subject tracking is not built yet.

Upstream: JKWTCN's MIT z7ii-extensions at `126a292`. The two features are
documented in
[Subject tracking](https://github.com/JKWTCN/z7ii-extensions/blob/126a292edb015ed420073633398d06a8177190df/docs/subject-tracking.md)
and
[Focus improvements](https://github.com/JKWTCN/z7ii-extensions/blob/126a292edb015ed420073633398d06a8177190df/docs/focus-improvements.md).
Both are implemented in `sdk/subject_tracking.h`.

## What upstream does

Neither feature adds a new tracker. Both reuse the Z 7II's own Auto-area AF
subject tracking: the reticle that OK starts in Auto-area, and Nikon's
template matcher and lens drive.

### Subject tracking: a shortcut into Nikon's tracking

- **Where it appears.** "Subject tracking" is an extra AF-area choice (Photo
  shooting menu, i menu, dials, f2 buttons). It is offered only in photo AF-C.
- **Choosing it.**
  - Sets the AF-area property to Auto-area (6).
  - Calls Nikon's own "enter tracking" GUI function (`0x10633291`). That is
    the same path as pressing OK in Auto-area, so the tracking reticle
    appears.
- **While it is selected.**
  - Half-press or AF-ON tracks from the reticle; releasing returns it to
    the start.
  - Every 100 ms the module re-arms the reticle if Nikon dismissed it (for
    example after standby), using Nikon's tracking-state getter.
  - OK is swallowed so that it cannot latch a target. W (Q) or another AF
    area exits through Nikon's exit routine.
- **Startup.** The choice is saved and restored at startup when the photo
  AF-C settings still match.

### Focus improvements: "Reacquire after occlusion"

- **Where the hook sits.** Nikon's tracker task dispatches messages through
  a handler table in RAM. Upstream replaces the 0x202 and 0x205 step
  handlers (both point at Nikon's step `0x102711ED`) with its own step.
- **What the step does.** It runs Nikon's matcher (`0x10367403`) exactly as
  the stock step does, with one change. During a streak of weak matches,
  the matcher's search seed is set to the last reliable position.
- **Limits.**
  - A position counts as reliable only after two clean matches in a row.
  - It expires after 400 ms.
  - Assisted matches are at least 80 ms apart.
  - When Nikon reports status 1 it uses its own recovery, and the module
    stays out.
- **Setting.** A switch in the Setup menu, off by default. When it is off,
  the module calls Nikon's step unchanged.

## Z7 C 3.80 counterparts found

Code twins were found by aligning instructions against the Z 7II's C 1.70
ROM (`falign.py`). The RAM slots were found by an assisted QEMU boot.

| Role | Z 7II C 1.70 | Z7 C 3.80 | Evidence |
| --- | --- | --- | --- |
| Tracker step (0x202/0x205 handler) | `0x102711ED` | `0x100B85F7` | 49 of 54 instructions; same calls and work block |
| Template matcher | `0x10367403` | `0x10100ED3` | 421 instructions, 24 differ (one block) |
| Tracker work block | `0xB23FB970` | `0xA238FD6C` | step literal |
| Match status | `0xB18A6D60` | `0xA18F226C` | literal pools at the same spacing |
| Template initialized | `0xB18A6DB0` | `0xA18F22BC` | matcher literal |
| Weak-match count | `0xB18A6E50` | `0xA18F235C` | literal pools at the same spacing |
| Handler table in ROM | `0x1240657C`, `0x1240777C` | `0x11F57920`, `0x11F58B20` | same 16-word layout, step in word 8 |
| Step slots in RAM | `0xB186C5E8`, `0xB186D7E8` | `0xA18BB70C`, `0xA18BC90C` | QEMU RAM search, 0x1200 apart on both |
| Step helpers | `0x10271115`, `0x102CB8CB`, `0x102ED9D3`, `0x102EDC29`, `0x102EDC5B` | `0x100B851D`, `0x100B6E73`, `0x100F922F`, `0x100F9485`, `0x100F94B7` | step alignment |
| Enter tracking (GUI) | `0x10633291` | `0x10296FC1` | 23 of 25 instructions; GUI event 0x38 instead of 0x3B |
| Enter tracking (core) | `0x103F2A8B` | `0x102033D3` | called from the enter function |
| Next GUI function (stop/latch) | `0x106332C9` | `0x10296FF9` | same shape, event 0x39 |
| AF property get / set | `0x1063C7D5` / `0x1063C7E1` | `0x104065A5` / `0x104065B1` | existing twin map |
| Millisecond clock | `0x1062E59D` | `0x103FFA2D` | existing twin map (0.76 match) |

So the original Z7 has the same tracker:
- the same Auto-area OK path into tracking;
- the same matcher with the same state;
- the same RAM handler slots that upstream hooks.

The two AF properties are the photo AF-area value `0x568` and focus mode
`0x567`; see [AF_SHORTCUT_RESEARCH.md](AF_SHORTCUT_RESEARCH.md). They are the
Z7 counterparts of upstream's `0x56C` / `0x56B`.

## Reacquire prototype (`z7-native-modules/plugins/track_reacquire.h`)

- **Build.** `tools/build_z7_lcd_volatile.py --reacquire` (define
  `Z7_REACQUIRE`). It is the `--wide-af` build plus a **Focus** page:
  Display settings > Extras > Focus holds Wide-area L size, **Reacquire**
  (Off / On) and Back. Extras had no free row, so Focus takes the Wide-area L
  size row. The `--wide-af` and `--precap` builds are unchanged byte for byte.
- **Switch.**
  - On puts the module's step in both RAM handler slots; Off puts Nikon's step
    back. So Off is the stock tracker, not a pass-through.
  - Either way it refuses, changing nothing and showing N/A, unless:
    - both slots hold one of the two steps;
    - Nikon's step and matcher prologues and their work-block and template
      literals are still the expected values.
  - The setting is volatile, so every power-on starts Off.
- **Step.**
  - Upstream's step, ported with the Z7 addresses. The Z7 step matches the
    Z 7II's instruction for instruction, with the same job and work-block
    offsets:
    - work-block extent `+0x10`, match state `+0x18` to `+0x44`, model
      `+0x2A4`;
    - job `+0x180` and `+0x184` (the two tracking sources Nikon's setup
      loads).
  - Evidence for each:
    - The step's own offsets are identical.
    - `+0x10` is read at the same offset in both matchers.
    - `+0x180` and `+0x184` are loaded at the same offsets by the twin setup
      code.
    - No instruction reading `+0x2A4` was found on either camera. Its offset
      is inferred: the neighboring fields from `+0x290` to `+0x2C8` sit at
      the same offsets at all six twin sites.
- **Gates not ported.** Upstream also gates on:
  - its Subject tracking selection;
  - the Auto-area byte in the job;
  - a standby word;
  - a subject-type check;
  - the live-view state bytes.

  The Z7 job has no Auto-area byte: Nikon's Z7 setup never stores one, and the
  Z 7II's `+0x17C` word sits at `+0x178`. The other gates have no Z7 twins
  yet. So on the Z7, the module's step runs for any native tracking that uses
  the first source, and only assists during weak-match streaks.

### Checks

Offline (`--only reacquire` in `tools/audit_z7_pixel_nikon.py`, 20 checks).
The module's step runs in the Unicorn harness, with Nikon's step, matcher,
helpers and clock answered by stubs. The checks cover:

1. ROM guard words.
2. The switch fills or restores both slots, refuses an unknown slot, and
   completes a half-installed pair.
3. Off and every gated case call Nikon's step.
4. Clean matches deliver both outputs as Nikon's step does.
5. During a weak streak the matcher is seeded with the last clean position.
6. Assists are at least 80 ms apart, and the anchor expires after 400 ms.
7. A failed assisted match restores Nikon's position.
8. Status 1 is left to Nikon's recovery.
9. Positions outside the image never become the anchor.

`--only wide-af` (16 checks) covers Wide-area L size on the Focus page.

### What only the camera can show

- That Nikon's tracker reaches the slots: the slot addresses come from an
  assisted QEMU boot that ran no AF.
- Whether the tracker task rebuilds its handler table (dropping the module's
  step). The row then shows Off again.
- Whether assisted matches actually hold a subject through an occlusion.

## Still to find before a full port

- **Tracking helpers.** The Z7 twins of Nikon's tracking-state getter
  (`0x1061DCBF`) and of the exit (`0x10553EED`) and cancel (`0x106332FF`)
  routines. The Z7 GUI code differs more here, so these need caller-based
  search.
- **Work-block fields.** `+0x10` is confirmed. `+0x2A4` is inferred from its
  neighbors (see above); a camera run with the diagnostic counter would
  settle it.
- **Live-view and menu gates.** Upstream's `tracking_live` test reads the
  output, scene, menu and playback state bytes. The pre-capture and AF-area
  shortcut work already has some Z7 counterparts.
- **Emulator coverage.** The emulator runs no AF, so it cannot exercise
  tracking. Offline checks can call the step and matcher in the Unicorn
  harness with a prepared work block, as for pre-capture. Behavior needs
  camera runs.

## Suggested order

1. **Reacquire after occlusion.** It is the smaller and more self-contained
   change: one handler swap in two RAM slots, with Nikon's step as the
   fallback. Everything it calls has a Z7 twin except the two work-block
   fields above.
2. **Subject tracking.** It needs the remaining GUI helpers, menu entries in
   the Photo shooting menu or i menu (the same native-row work as Pixel
   shift), and AF-C gating.
