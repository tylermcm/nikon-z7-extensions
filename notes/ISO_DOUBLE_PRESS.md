# Auto ISO double-press as Custom Setting f8

December 9, 2026. Independent original Nikon Z7 C 3.80 lab build. Issue #13.

| | |
| --- | --- |
| Builds | `.private/builds/20261209-wl-iso-f8-starlight-05/` |
| `--iso-double-press` | 111,496 bytes, SHA-256 `24e2ac77660117c6499af9be08874bc2236b30165b6d2034da2e85241f183316` |
| `--wonderlantern` | 132,552 bytes, SHA-256 `452dcffdc4be0d4dda37efa0d48a3a706bcfdfb49e1e71a2686f478cf93a407c` |
| Base | the RAW movie switch build `0e088948` (`--raw-menu`), plus f8 |
| Source | `lcd_iso_double_press_checkpoint.c`, `iso_double_press.h`, `iso_double_press_menu.h` |
| Status | Not camera-tested; offline audit and QEMU only |

Ported from [WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7)
(MIT), commit `2f61604`. Tyler started this Z7 project from WonderLantern's
earlier work. The gesture timing, Nikon's Auto ISO property and the f8 spot
follow:

- [iso_double_click_z7.py](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/iso_double_click_z7.py)
- [iso_double_click_menu_z7.py](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/iso_double_click_menu_z7.py)
- [test_iso_double_click.py](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/tests/test_iso_double_click.py)
- [SIDELOADING.md](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/docs/SIDELOADING.md)

This is independent C module code, not WonderLantern's release.
WonderLantern's copyright and MIT notice are kept in
[`iso_double_press.LICENSE`](../z7-native-modules/plugins/iso_double_press.LICENSE)
for the f8 port and its adapted tests. Nikon firmware and built modules stay
private.

## What it does

- **Custom Settings > f8 Auto ISO double-press**, OFF or ON. It sits right
  after Nikon's f7 Reverse indicators and before f9 and f10, where
  WonderLantern puts it. OFF is the default.
- While f8 is ON, in photo P, S, A and M, two short presses of the ISO button
  turn Nikon's photo Auto ISO (property `0x508`) on or off, through Nikon's
  own getter and setter (`0x104065A4`/`0x104065B0`). The write is read back.
- Timing, as in WonderLantern: each press is held at most 250 ms, and the
  second press and its release both come within 350 ms of the first
  release. A single press keeps Nikon's normal ISO behavior: the module never
  consumes, delays, replays or writes any input.
- A long hold, a slow pair, any other switch change, a command dial turn, a
  menu or other ineligible screen, an exposure mode change and movie mode all
  cancel a pair. OK on the f8 row cancels a pending pair too. WonderLantern's
  movie M shortcut is not ported; this is photo only.

The row uses Nikon's own row look and images: the code is Nikon's "f8"
image (`0x76E`), and "*f8" (`0x7B0`) when ON, in group f's color; the values
are Nikon's OFF/ON images (`0xD1`/`0xD2`). OK or right toggles it in place;
there is no submenu.

Known limits, as for a14, d9, f9 and f10:
- My Menu and Recent settings can't list it.
- Reset custom settings leaves it alone.

## How it hooks in

Sideload only: everything is in `Z7APP.BIN` on the installed module host. No
body firmware or host change.

**Input.** The module reads Nikon's switch object `0xA1F90AA0` (ISO is SW1
current `0xA1F90AB8`, bit `0x20000000`) once per GUI update, from the
after-GUI-update callback. It only reads; WonderLantern's ROM hook at
`0x1012C5AC` is not used. With f8 OFF, or in Nikon's menu, it returns before
any time or eligibility query. It needs one released sample first and cancels
after a sampling gap over 100 ms. **A press shorter than one GUI update can be
missed**; only the camera can say how often that happens.

**Fingerprints.** The row is added only when 14 stock code and data windows
match: the ISO switch mapping, the switch layout and getter, the eligibility,
time and scalar entry points, the group 5 catalog, the Auto ISO descriptor
pointing at `0xA24E3278`, and f7's paint decision. Any mismatch makes the row
preparer return status 22, and then Starlight's whole Custom list copy stays
Nikon's (no a14, d9, f8, f9 or f10 row) and the gesture never runs.

**f7.** f8 borrows f7's control id, so Nikon's refresh clears f7's widgets.
The paint callback restores them with Nikon's own rule (`0x104EE1AE` to
`0x104EE24E`): property `0x106E`, default 1, value images `0x2E2`/`0x2E3` and
plain or starred f7 images `0x76D`/`0x7AF`. A value other than 0 or 1 leaves
f7 alone.

**Row position.** f8 is `SLV_F8_INDEX` in `starlight_menu.h`, the row right
after f7 in Starlight's list copy (page `0x127`): row 47 of 54 on
`--iso-double-press` (a14 and d9 above it), and row 49 of 58 on
`--wonderlantern` (a14, a15, d9 and d13 above it, then f9 at 50 and f10 at
51). `SLV_ISO_ROWS` (1 when `Z7_ISO_DOUBLE_PRESS` is set) is counted in
`SLV_ROWS`, and f9 and f10 move down by it, so Nikon's order holds when ports
are merged. Label slot 52 is f8's. The record copies f7's (group id `0x1979`,
next group g1 `0x1A69`) with no help text and group f's color `0x22`; the
events are d9's, with OK and right (`0x239`, `0x252`, `0x25F`) sent to f8's
toggle and `0x3A0`.

**Saved value.** `A:\Z7ISO.DAT`, its own 16-byte record (magic `Z7IS`,
version 1, value, check word), written by the module worker after the value
has been stable for two worker ticks, like f10's `Z7SSN.DAT`. No file or a
damaged one means OFF. The worker does nothing until the row is published.
The display settings journals (`Z7DSP0/1.DAT`, `Z7CFG0/1.DAT`) and Nikon's
`Z7MENU.DAT` are not used; `display_settings.c` and
`lcd_grid_persistence_checkpoint.c` are unchanged from main.

**Builds.** `--iso-double-press` is the RAW movie menu line (`--raw-menu`)
plus f8. `--wonderlantern` includes f8 with every other #13 port.

## Checks

Fast checks only; the camera is the real test. Evidence is in the build
folder above.

- **Other builds unchanged.** Nine profiles rebuilt from this branch are
  byte-identical to their frozen modules: `--raw-menu` (`0e088948…`), no
  flags (`8ec66cea…`), `--histogram-presets` (`f97ba8b4…`),
  `--settings-label-refresh` (`5e62ce53…`), `--trap-fire` (`a194c556…`),
  `--wide-af-detect` (`8859b46e…`), `--focal-display` (`e993ad64…`),
  `--af-on-function` (`eacbde0d…`) and `--subselector-nav` (`600df23c…`)
  (`identity.txt`).
- **Values fit "Card".** `tools/measure_z7_menu_value_width.py`: Card 75 px,
  OFF 57 px, ON 36 px (`width/value-width.txt`,
  `width/ui/shutter-sound-page.png`).
- **Module budget.** `tools/check_z7_module_budget.py` against `--raw-menu`:
  `--iso-double-press` +3,520 bytes of memory, passes. `--wonderlantern`
  +42,048 bytes, over the default 16 KiB growth limit, as the combined build
  without f8 already was (+38,592 bytes); against that build (`97396407`,
  `.private/builds/20261209-wl-combined-01`) f8 adds 3,456 bytes and passes
  (`budget.log`, `budget-vs-combined-without-f8.log`).
- **Offline audit** `tools/audit_z7_iso_double_press.py`: 119 of 119 checks
  pass on `--iso-double-press` (93 unit, 26 host loader; `iso-audit.json`,
  1,033 s) and 123 of 123 on `--wonderlantern` (93 unit, 30 host loader;
  `wonderlantern-audit.json`, 1,209 s):
  - unit part (93), on the built module in the stock MAIN fixture: f8's
    record, events and OK toggle with Nikon's real Auto ISO getter; f7 and
    f8 images for both f7 states, and an unknown f7 value left to Nikon; each
    of the 14 windows changed alone gives status 22; f7/g1 id and label slot
    conflicts; WonderLantern's gesture cases (single, double, second pair,
    holds, slow pair, sampling gap, dial, other switch, mode change, movie,
    menu, playback, timer wrap) plus OK cancelling a pending pair and an
    unpublished row doing nothing; `Z7ISO.DAT` missing, OFF, ON and six kinds
    of damage, save timing, write errors, no rewrite of an unchanged value;
    the display settings still refusing flag bit 2; and the four call sites;
  - host part, loading the built module through the original-Z7 host loader
    as Starlight's audit does: the published list with Nikon's 51 rows in
    order, f8's record, ids and events, every other module row's slot and
    events, OK toggling f8 without touching other values or the display
    settings, `Z7ISO.DAT` through the module worker tick, no other file
    written, and one changed stock window (the Auto ISO descriptor) leaving
    the whole list Nikon's with status 22.

  Worker ticks skip the trap log and RAW probe workers, as in f10's audit.
  On `--wonderlantern` the fixture also maps the empty Nikon task slot pages
  that a15's worker reads, as a15's own audit does.
- **Unit tests.** `tests/test_iso_double_press.py`: 18 of 18 pass on each
  build (the WonderLantern gesture cases, the row after f7 in slot 52, OK
  leaving the display settings alone, and `Z7ISO.DAT` restore, damage and
  save timing). Whole suite with the f8 build: 292 run, 286 pass, 4 skipped;
  the two failures are the `test_card_inspection` backup tests that fail
  only inside a worktree (`unittest-full.log`).
- **QEMU** (`z7-qemu`, original Z7 C 3.80 host, emulator only):
  `tools/probe_z7_iso_double_press.py`. The walk tool cannot run a full
  NEFX-line module, so the tool builds a probe module from the same headers
  with the same module rows as `--wonderlantern` (58 rows; f7 48, f8 49, f9
  50, f10 51, g1 52) and walks it with Nikon's keys (probe module 81,220
  bytes, `2795b220…`, never staged). 23 of 23 f8 checks pass (`qemu-tool-01/`):
  - the list is published with 58 rows, f8's record is slot 52 with f7's
    group id, and group f's ids run f7, f8, f9, f10, then g1;
  - `03-f8-OFF.png`: f8 right after f7, OFF, Nikon's "f8" code;
    `04-f8-ON.png`: after OK, ON and "*f8". f7 keeps its "f7" code and value
    (no missing code after OK, unlike the f10 and d9 redraw glitch), and
    the only visible pixel change is inside f8's row;
  - `05-f8-ON-cursor-f9.png`: f9 and f10 still OFF with their own codes
    while f8 is ON; g1 follows. Nikon pages the list eight rows at a time
    from f1, so f1 to f8 share one screen and f9, f10 and g1 to g6 the next;
  - the value and code images of f7, f9, f10 and g1 and the a14, a15, d9,
    d13, f9 and f10 values never change; a second OK turns f8 OFF
    (`07-f8-OFF-again.png`).

  The emulator has no card, so the worker's `Z7ISO.DAT` save attempts fail
  and are only counted; the offline audit covers the file.

Not checked anywhere but the camera: real press timing and how often a GUI
update misses a short press, LCD and EVF, the Auto ISO change showing in
Nikon's displays, movie mode, U1/U2/U3, and saving and loading `Z7ISO.DAT` on
a card.

## Camera steps

Staging needs the owner's own approval.

1. Custom Settings > f: f8 Auto ISO double-press comes right after f7 and
   shows OFF, with Nikon's "f8" code. f9 and f10 follow on the next screen.
   Check that OFF and ON fit on the LCD and in the EVF.
2. Press OK on f8: it shows ON and the code becomes "*f8". f7 keeps its "f7"
   code and its value; f9 and f10 don't change.
3. With f8 OFF, note what one ISO press and ISO plus each command dial do.
   Check Auto ISO in Photo shooting menu > ISO sensitivity settings.
4. Set f8 ON. In P, S, A and M, press ISO once and release: Auto ISO stays as
   it was and Nikon's ISO display and dials work as usual.
5. Press ISO twice quickly (two short taps): Auto ISO changes. Do it again: it
   changes back. Try normal quick taps on the LCD and in the EVF, and note any
   missed pairs or lag.
6. None of these may change Auto ISO: a long hold, a slow pair, ISO plus a
   command dial, another button between the taps, entering the menu or
   playback, changing the exposure mode. In movie mode, f8 must never change
   movie Auto ISO.
7. Leave f8 ON and the camera on and idle for 15 seconds so `Z7ISO.DAT`
   saves. Power off and on: f8 shows ON and step 5 still works.
8. Set f8 OFF, wait 15 seconds, power cycle: f8 shows OFF and two taps do
   nothing to Auto ISO. Power off and bring the card.

Stop on any unexpected Auto ISO change, lockup, or change to Nikon's single
press or dial behavior, and keep the card as it is.

## Reproduce

Use the main checkout's `.venv/Scripts/python.exe`.

- Build: `tools/build_z7_lcd_volatile.py --iso-double-press --output DIR`
  (or `--wonderlantern`).
- Audit: `tools/audit_z7_iso_double_press.py --stock STOCK_MAIN --module DIR
  --host .private/builds/20261124-host-display-current-01 --output JSON`.
  Without `--host` only the unit part runs (a few seconds).
- Unit tests: set `Z7_ISO_MODULE=DIR` and `Z7_ISO_STOCK=STOCK_MAIN`, then
  `python -m unittest discover -s tests -p test_iso_double_press.py`.
- QEMU: `tools/probe_z7_iso_double_press.py --host HOST --output
  .private/builds/NEW_DIR [--lab-root MAIN_CHECKOUT]`. The host report must
  match this checkout's host sources byte for byte (in a worktree:
  `.private/builds/20261208-wl-iso-f8-02/existing-host-proof`).
