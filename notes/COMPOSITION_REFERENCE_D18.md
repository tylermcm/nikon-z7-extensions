# Composition reference as Custom Setting d18

Status: **built, offline audit and emulator menu walk only. Not run on the
camera.** This takes the first composition-reference build
([COMPOSITION_REFERENCE_TEST.md](COMPOSITION_REFERENCE_TEST.md), fixed 50%,
on whenever the file is on the card) onto the current line, with a Custom
Setting instead of "file present means on".

| | |
| --- | --- |
| Module | `Z7APP.BIN`, 146,196 bytes, SHA-256 `f2e77b84d9a4257b2c16ab1dedf78160f8c7b503c148a00e115381e1b4ce9bee` |
| Build | `tools/build_z7_lcd_volatile.py --comp-ref-d18 --output .private/builds/NEW` |
| Base | the subject-tracking build (`--subject-track`: native placement plus a16), plus d18 |
| Source | `lcd_comp_ref_row_checkpoint.c`, `comp_ref.h` (`Z7_COMP_REF_ROW`), `comp_ref_menu.h` |
| Host | Installed host, no host change |
| Card files | `Z7REF1.RFG` (your picture, from `tools/z7_composition_reference.py`); `Z7CRM.DAT` (16 bytes, the d18 value) |

Design credit: JKWTCN's MIT
[composition reference](https://github.com/JKWTCN/z7ii-extensions/blob/03c670129733340ec24400d7bccae9f2ae64b18e/docs/composition-reference.md)
for the Z7 II. The Z7 bindings are independent.

## What it does

- **Where:** Custom Settings > d18 **Composition reference**, right after
  d17. OK steps **OFF**, **25%**, **50%**, **75%**, OFF.
- **The picture:** as in the first build, `Z7REF1.RFG` is drawn over photo
  live view on the rear screen, as a 4x4 dot pattern at the chosen coverage.
  Not in the EVF, menus, playback or movie mode.
- **OFF really is off:** nothing is read or allocated while d18 is OFF. The
  file is read the first time d18 is set above OFF after power-on (one 353 KB
  buffer plus 88 KB for the original alpha). A new level re-runs the dot
  pattern from that kept alpha, with drawing paused for that moment; the
  file is not read again.
- **Saved:** the level is saved in `Z7CRM.DAT` and comes back at power-on.
  A missing file means the row can be ON but nothing is drawn.
- **Native look:** OFF is Nikon's own value image (`0xD1`). C 3.80 has no
  "d18" code image (the code images stop at d13) and no percentage images
  (checked with `tools/extract_z7_menu_images.py`), so the code and the
  percentages are text in Nikon's row font, like d14-d17.
- **Limits:** Reset custom settings leaves d18 alone; My Menu and Recent
  settings can't list it (as d14-d17); the picture is drawn over Nikon's icons.

## Steps (about 10 minutes)

Make `Z7REF1.RFG` from one of your photos as in the first build's notes, and
put it at the card root.

1. Power on. Live view looks stock (d18 is OFF).
2. Custom Settings > d > d18: OFF, the code reads "d18". OK: 25%, the code
   reads "*d18". Back to live view: the picture shows faintly. Note how long
   it takes the first time (the file is read then).
3. d18 50%, then 75%: the picture gets stronger each time, with no delay.
4. Live view smoothness, readouts, half-press and one photo: as in steps 2-7
   of the first build's camera steps. The photo must not contain the picture.
5. d18 OFF: the picture is gone at once.
6. Set 50%, power off and on: d18 still reads 50% and the picture is back.
7. Remove `Z7REF1.RFG`, power on with d18 at 50%: nothing drawn, live view
   normal.

Tell me if anything lags or flickers, or if any level looks wrong on the
real screen.

## Verified before the camera

Cloud session, December 9, 2026, stock C 3.80:

- Every other build rebuilds byte for byte, including the first comp-ref
  build, native placement/WonderLantern `57264e90`, a15, f9, RAW menu,
  Starlight, a14 and the everyday AF build.
- `tools/audit_z7_comp_ref_d18.py`: **32 checks** on this module in the
  installed host loader:
  - the host's after-paint hook is the reference's chained hook;
  - d18 sits right after d17 with View all in continuous mode's record,
    group d's id and label slot 212; its events are d9's with OK calling
    its step; OK steps 25%, 50%, 75%, OFF;
  - with d18 OFF the worker opens no file, allocates nothing, and nothing is
    drawn;
  - at 25%, 50% and 75% the dot pattern of a synthetic picture equals the
    converter's formula exactly, RGB is untouched; a level change only re-runs
    the pattern (one file read in total); OFF stops drawing without a re-run;
  - at a level the draw is lock, target, producer (the picture's pixels),
    finish, unlock; in the menu or in movie mode nothing is drawn;
  - with the d18 row not published nothing is read or drawn, whatever the
    level;
  - `Z7CRM.DAT` loads every level, six kinds of damaged file mean OFF, a
    change is saved once after two quiet ticks.
- QEMU (`tools/probe_z7_comp_ref_d18.py`, native keys, fresh host build):
  **20 checks**. The list has 64 rows with d18 at row 40 between d17 and e1;
  MENU > Custom Settings > d shows **Composition reference** with code
  `d18` and Nikon's OFF image; OK steps to 25%, 50%, 75% (text, code `*d18`)
  and back to the OFF image; d17 and e1 are untouched and nothing is read
  from the card. The probe line starts with Nikon's menu pages open, so the
  host's grid-menu commit check of the shared walk is recorded, not required.
