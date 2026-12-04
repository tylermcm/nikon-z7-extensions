# Wide-L size: camera test

Status: **prepared, not staged, not run on the camera.** This is the
pre-capture + AF-area buttons module
([LCD_PRECAP_AF_BUTTONS_TEST.md](LCD_PRECAP_AF_BUTTONS_TEST.md), `7fe303d3`)
plus **Wide-L size**. It resizes Nikon's Wide-area AF (L) box from five
presets. Research: [WIDE_AREA_AF_RESEARCH.md](WIDE_AREA_AF_RESEARCH.md).

| | |
| --- | --- |
| Module | `Z7APP.BIN`, 68,436 bytes, SHA-256 `6bcac49e149bedb14a2a8b20040f4c2878a0b24357a7bcbc71883c188e0b02f0` |
| Source | `z7-native-modules/plugins/lcd_precap_af_wide_checkpoint.c` |
| Build | `tools/build_z7_lcd_volatile.py --precap-af-wide --output .private/builds/NEW` |
| Host | Installed host, MAIN SHA-256 `24b20745…a7ce`; no host change |
| Card files | `Z7APP.BIN`; `Z7WAF.DAT` (16 bytes) is created when the size is first changed |

## What it does

- **Where:** Extras > AF-area buttons gains a row, **Wide-L size**, above Back.
  OK steps through **Nikon**, **Small** (67 %), **Large** (150 %), **Wide**
  (150 % wide, 50 % high) and **Tall** (50 % wide, 150 % high).
- **What changes:** only Nikon's Wide-area AF (L) box, for every image area
  (FX, DX, 16:9, 1:1 and so on). The other AF-area modes are untouched.
- **Movement:** the box still moves across the same part of the frame, with
  Nikon's spacing scaled to the new size. Large in DX and 1:1 fills the
  range, so it stays in the centre.
- **Back to Nikon:** choosing Nikon writes Nikon's own values back. Turning
  the camera off and on also reloads Nikon's table, and the module re-applies
  your choice once it has loaded.
- **Firmware check:** if anything in the firmware doesn't match, the row shows
  "--" and nothing is changed.

## Steps (about 10 minutes)

1. Photo mode, AF-S, AF-area **Wide-area (L)**. Note the box on the screen.
2. Extras > AF-area buttons > **Wide-L size**: set **Large**. Back out to the
   shooting screen. Does the box get bigger? If not, half-press once and
   check again.
3. Try **Wide** and **Tall**, then move the box with the sub-selector to all
   four edges. It should reach the same edges as Nikon's box.
4. Focus test: with **Small**, put the box over a close subject and the
   background outside it, and half-press. Then **Large** over the same scene.
   Does focus pick from the area you see? This is the question the emulator
   can't answer (see below).
5. Switch to DX image area, then back to FX: the size should follow.
6. Power off and on: the row still shows your choice and the box is resized.
7. Movie mode, then back to photo: the size should still be applied (Nikon
   copies bank A, which carries it, back into the live table).
8. Set **Nikon**: the box is Nikon's again.

Tell me whether the box redraws at once or only after a half-press, and
whether focus follows the drawn box. The firmware trace says it should:
Nikon's live-view front end builds the AF rectangle from the same rows the
module writes (see "Who reads the live rows" in the research notes). If the
box changes but focus does not, the rectangle is used further down for
something other than AF evaluation, and the next step is tracing
`0x100731C0`.

## Card bundle

`python tools/prepare_z7_card_bundle.py --output .private/<new folder> precap-af-wide`
rebuilds this module from source, refuses to continue unless its SHA-256
matches the table above, runs the host's own header and relocation checks on
it (`tools/check_z7_module_budget.py`), and writes a folder with `Z7APP.BIN`,
`SHA256SUMS` and a `CHECKLIST.md` (swap, the steps above, what to report,
rollback), plus a zip. Without a candidate name it bundles both AF builds in
test order.

## Verified before the camera

Cloud session, December 2, 2026, stock C 3.80, installed host rebuilt byte
for byte:

- `tools/audit_z7_lcd_wide_area.py`: **47 checks** (43 + every preset row
  passes Nikon's own row check at `0x10164794`). Bank A and the live block
  are filled the way Nikon's loader and live copy fill them, from the host's
  own ROM. Then, through the real menu handlers and worker:
  - for each preset, the nine Wide-L rows equal the Python model
    (`tools/z7_af_geometry.py`) byte for byte and follow Nikon's row rule
    exactly, and every other byte of bank A, the live block and bank B is
    unchanged;
  - Nikon writes the ROM bytes back;
  - nothing is written before Nikon has loaded bank A;
  - the live block is left alone while it holds movie bank B;
  - a row with unknown values is never overwritten;
  - a Nikon re-copy carries the chosen size;
  - the file is saved only after a change, then restored and re-applied at
    power-on;
  - a corrupt file means Nikon;
  - a code-literal or ROM-row mismatch turns the feature off.
- `tools/audit_z7_lcd_af_buttons.py` on this build: 48 checks (AF page now
  ends with Wide-L size, Back).
- `tests/test_z7_af_geometry.py`: 8 model tests on synthetic rows.
- QEMU, settings walk (`probe_z7_display_module.py --view settings-root`):
  63 checks pass. The module boots, the pixel-shift menus walk as before, and
  the AF-area buttons page opens.
- QEMU, shooting screen (`probe_z7_menu_walk.py --profile shooting
  --module-write z7_wa_preset=2`): the firmware check passes on the real host
  (`z7_wa_ready` 1). Nikon's own loader fills bank A at boot. After Large is
  chosen, the module writes the 8 non-empty Wide-L rows (`z7_wa_writes` 8,
  `z7_wa_foreign` 0), the FX row reads `1339 890 6919 4616 3366 2254 … 1107
  736 3 0 3 0`, exactly the model's row, and the camera keeps running. The
  live block is never filled in the emulator, because live view and AF are
  not emulated.
- `7fe303d3`, `c24db7d1`, `e33474d1` and the four frozen builds rebuild byte
  for byte.

Scoped gates in the cloud (`run_z7_scoped_gates.py --flag precap-af-wide
--baseline-ref 7050584 --baseline-flag precap --host <host build>`) passed:

- pre-capture section 49;
- Version section 6;
- unit 144;
- the four frozen rebuilds;
- QEMU 63.

Unavailable here, because the inputs exist only on the owner's PC: the
pixel-line display suite and the full capture audit (sample NEFs). The code
those gates cover is unchanged from `c24db7d1`.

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
