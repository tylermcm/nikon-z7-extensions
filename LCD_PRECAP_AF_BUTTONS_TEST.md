# AF-area buttons on the current module: camera test

Status: **prepared, not staged, not run on the camera.** This is the current
module line, JPEG pre-capture v1 (`c24db7d1`: pixel shift, pre-capture,
Version page), plus **AF-area buttons**. Until now the buttons existed only on
the older everyday module ([LCD_AF_BUTTONS_TEST.md](LCD_AF_BUTTONS_TEST.md),
`e33474d1`), which was never staged. This build brings them onto the line that
is actually developed. Research: [AF_SHORTCUT_RESEARCH.md](AF_SHORTCUT_RESEARCH.md).

| | |
| --- | --- |
| Module | `Z7APP.BIN`, 66,752 bytes, SHA-256 `7fe303d3c3dd3ecd2de93b368d5995a80bdbc26431745eea5bf2aabb24c2131f`, module ID `60DA5C20` (Display settings > Extras > Version) |
| Source | `z7-native-modules/plugins/lcd_precap_af_checkpoint.c` |
| Build | `tools/build_z7_lcd_volatile.py --precap-af --output .private/builds/NEW` |
| Host | Installed host, MAIN SHA-256 `24b20745…a7ce` (`--display-hooks`); no host change |
| Card files | `Z7APP.BIN`; `Z7AFB.DAT` is created when a button is first changed |

## What changes compared with `c24db7d1`

- **Extras** gains a sixth row, **AF-area buttons**, between Version and Back.
  Its page is the same as before: Fn1, Fn2, AF-ON, Sub-selector center and
  Movie-record, each OFF / Pinpt / Single / Dynamic / Wide-S / Wide-L / Auto.
- The rules are unchanged: photo mode only, on the shooting screen, only for a
  button whose Nikon **f2** assignment is **None**, and only for an AF-area
  mode the current focus mode allows (Pinpoint in AF-S, Dynamic in AF-C).
- **New: exclusive with pixel shift and pre-capture.** A press while a
  pixel-shift series runs (or is requested), or while a pre-capture burst is
  running, frozen or stopping, is dropped. It is not remembered and applied
  later. The AF-area never changes in the middle of a series or a burst.
- Everything else (pixel shift, pre-capture, Version, shutter sound, display
  pages) is the `c24db7d1` code. That build, `e33474d1` and the four frozen
  builds still rebuild byte for byte.

## Steps (about 10 minutes)

1. Check **Extras > Version** reads `Module 60DA5C20`.
2. Steps 1-7 of [LCD_AF_BUTTONS_TEST.md](LCD_AF_BUTTONS_TEST.md), with
   **AF-area buttons** now on the sixth Extras row.
3. Set **Movie-record button** to **Wide-L**. Turn **JPEG pre-capture** on,
   half-press to start a burst, and press the movie button while holding:
   the AF-area should not change. Release, press it again: it should change.
4. Start a 4-shot pixel-shift series and press the movie button during it:
   the AF-area should stay as it was, and the series should finish normally.
5. Back on the Extras page, check JPEG pre-capture and pixel shift behave as
   in the `c24db7d1` test.

Tell me if a press during a burst or series does anything, if a normal press
is ever missed, or if the AF-area icon only updates after a half-press.

## Card bundle

`python tools/prepare_z7_card_bundle.py --output .private/<new folder> precap-af`
rebuilds this module from source, refuses to continue unless its SHA-256
matches the table above, runs the host's own header and relocation checks on
it (`tools/check_z7_module_budget.py`), and writes a folder with `Z7APP.BIN`,
`SHA256SUMS` and a `CHECKLIST.md` (swap, the steps above, what to report,
rollback), plus a zip. Without a candidate name it bundles both AF builds in
test order.

## Verified before the camera

Run in a cloud session on December 2, 2026, against stock C 3.80 and the
installed host rebuilt byte for byte:

- `tools/audit_z7_lcd_af_buttons.py`: **48 checks**. These are the 40 checks
  of the original build, with the Extras layout taken from the module, plus 8
  new ones. The new checks press a button while `z7_pm_running`,
  `z7_pn_job_active`, pre-capture Running or pre-capture Stopping is set. Each
  press is dropped and is not applied once the state clears, and a press
  afterwards acts. On `e33474d1` the same tool still passes its 40 checks
  plus the 277-check display suite.
- For pre-capture builds the audit fixture allocates from a 4 MB side arena,
  returns NULL for requests over 1 MB and simulates Nikon's millisecond clock.
  It skips the shared 277-check display suite, which does not model the
  pixel-shift natives.
- QEMU (`probe_z7_display_module.py --view settings-root`): **63 checks**,
  35 frames. The module boots, the pixel-shift menus walk as before, Extras
  shows the new row, the AF page opens, Fn1 steps to Pinpt, and Back returns
  to Extras with AF-area buttons focused.
- Unit tests: 136 pass.

**Scoped gates (cloud, Dec 2).** `run_z7_scoped_gates.py` now runs in the
cloud session. Gates whose private inputs are missing are reported as
unavailable, never as passed. On the Wide-L build (`--flag precap-af-wide`,
which contains everything in this build) the following passed:

- the pre-capture section of the capture audit (49 checks, synthetic shutter
  clip);
- the Version section (6);
- unit tests (144);
- the four frozen rebuilds, byte for byte;
- QEMU (63).

The same sections also pass on `7fe303d3` itself.

**Still unavailable here:** the pixel-line display suite
(`.private/tmp/run-pixel-native-display-suite.py`) and the full capture audit,
which needs the pixel-shift sample NEFs and their merge. They only exist on
the owner's PC. If they can't be run there either, the remaining risk is
limited to display and pixel-shift paths, whose code is unchanged from
`c24db7d1`. Every new function (`z7_ab_*`) is covered by the AF audit above.

Credit: the design follows JKWTCN's MIT z7ii-extensions AF-area shortcut. The
original-Z7 bindings are independent work.

**Hardening (cloud, Dec 2).** On the Wide-L build `6bcac49e`, which holds
the AF-buttons code too:

- `tools/audit_z7_settings_fuzz.py`: **138 checks**. 132 damaged or hostile
  `Z7AFB.DAT` / `Z7WAF.DAT` files: missing, empty, every truncation, extra
  bytes, 32 bit flips each, out-of-range values with a matching check word,
  another file's magic, seeded random files. Each one loads either as the
  exact valid record (2 cases) or as the defaults (128 cases), never as a
  partial value. The file is read once and never rewritten on its own, and the
  AF tables hold Nikon's rows or the exact model rows. A walk through every
  AF-button value, with real button presses, and every Wide-L preset finds
  only legal AF-area writes. A write guard checks that the module's own code
  never stores into Nikon RAM outside the nine Wide-L rows and the readout
  words the display presets rewrite by design. A positive control proves
  the guard sees the module's stores.
- `tools/check_z7_module_budget.py`: the host's own header, CRC and relocation
  checks pass on `c24db7d1`, `7fe303d3`, `6bcac49e` and `e33474d1`. This
  build needs 997,372 bytes of memory (host limit 4 MiB), 4,352 more than
  `c24db7d1`.
