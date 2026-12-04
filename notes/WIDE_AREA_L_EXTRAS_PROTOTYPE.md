# Wide-area L size: Extras-row prototype (original Z7)

This is the local December 1 prototype (`--wide-af`, `wide_af_size.h`; `--reacquire` adds Extras > Focus). It was written in parallel with the cloud work in [WIDE_AREA_AF_RESEARCH.md](WIDE_AREA_AF_RESEARCH.md) (`--precap-af-wide`, `af_wide_area.h`), which is the main line. Both are kept until one is chosen.

Status: **research prototype**, offline only. It is not a card candidate and
has never run on a camera.

Upstream: JKWTCN's MIT
[Custom wide-area AF](https://github.com/JKWTCN/z7ii-extensions/blob/f298964fdf6b0d20df0d3c6cad48a74aa5f5c339/docs/custom-wide-area-af.md)
for the Z 7II. It offers two presets, C1 and C2, each with its own width,
height and subject detection. Both resize Nikon's Wide-area L.

The Z7 prototype is the core of that feature: one setting that changes the
size of Wide-area L. It is Display settings > Extras > **Wide-area L size**,
with these choices:

| Value | Steps (upstream scale, 20 = stock) | FX area (bank A, profile 0) |
| --- | --- | --- |
| Std | 20 | 2244 x 1503, 7 x 7 positions (Nikon's) |
| 1/2 | 10 | 1122 x 751, 7 x 7 |
| 3/4 | 15 | 1683 x 1127, 7 x 7 |
| Big | 30 | 4622 x 3086, 7 x 7 |
| Max | 40 | 8256 x 5504, the whole frame, 1 position |

Sizes are in sensor pixels of the 8256 x 5504 AF frame. At 25 steps or fewer
the area keeps Nikon's grid of positions. Above 25 it grows toward the frame
edges, as upstream does. Every value is no wider than "Card"
([MENU_VALUE_WIDTHS.md](MENU_VALUE_WIDTHS.md)). The setting is volatile, so
every power-on starts at Std.

## How Nikon's Z7 firmware picks an AF area (C 3.80)

All addresses below are ROM C 3.80.

- **ROM table.** `0x114B64DC` holds the AF frame (8256 x 5504) and a header,
  then two banks of 72 rows: 8 AF-area modes x 9 profiles of 28 bytes.
  - Bank A rows start at `0x114B6528`; bank B rows at `0x114B6D50`.
  - The row format and frame header are identical to the Z 7II's (12 modes
    there).
  - Wide-area L is mode 4. In bank A it is 2244 x 1503, the value upstream
    checks on the Z 7II.
- **Mode numbers.** The mode index is the photo AF-area value: 0 pinpoint,
  1 single-point, 2 dynamic, 3 Wide-area S, 4 Wide-area L, 6 auto. This list
  was measured for
  [AF-area shortcuts](AF_SHORTCUT_RESEARCH.md) (property `0x568`).
  - The geometry code reads that value as property `0x1400`.
  - At `0x10164D3C` the selector is built as {`0x1400`, `0x1390`, `0x1325` =
    profile}.
  - The row reader `0x10164AD8` indexes `live + mode*252 + profile*28`.
- **RAM copies.** `0x1016D816` copies both banks into RAM once at boot (called
  only from init `0x101831CA`): bank A rows to `0xA2368604`, bank B rows to
  `0xA2368E2C`.
  - Assisted QEMU confirms that after boot the RAM copies equal ROM. No RAM word
    points into the ROM table, so there are no bank slots to repoint.
- **Live block.** Two copiers rebuild the live rows (`0xA2367DDC`) from a RAM
  bank, never from ROM:
  - `0x10167FD6`, from AF setup `0x101684BE`;
  - the bank switch at `0x1016F190`, which records the bank in `0xA18B60D5`
    (1 = B).
- **Clamp routine.** `0x101647BC` computes the current area rectangle from the
  row's size, grid and limits. A new row size therefore reaches the area the
  next time Nikon positions it.

On the Z 7II, upstream publishes shadow banks and repoints Nikon's two bank
slots. The Z7 has no such slots. Its port instead rewrites the Wide-area L
rows in both RAM bank copies, and in the live block when the live block still
holds the previous rows of the bank last copied. Every later AF setup then
copies the new rows.

## The prototype (`z7-native-modules/plugins/wide_af_size.h`)

- **Guard.** It runs only if the following all still hold; otherwise it
  changes nothing and the row shows N/A:
  - The bank loader, both copiers and a row reader still load the RAM
    addresses above.
  - The frame is 8256 x 5504.
  - ROM Wide-area L is still 2244 x 1503 in bank A and 2486 x 1665 in bank B.
- **Scaling.** Upstream's `wide_geometry_scale_axis`, unchanged except for a
  divide that needs no library routine.
- **Write order.**
  - Every RAM row is checked before anything is written. Each must hold either
    Nikon's ROM row or the row this module wrote last. Anything else is
    refused, and nothing changes.
  - Each row is written in upstream's order: shrink sizes and counts first,
    then limits, then final values. An AF task that copies mid-write still
    sees a valid row.
- **Restore.** Std writes Nikon's ROM rows back. A reboot reloads them from
  ROM in any case.
- **Build.** `tools/build_z7_lcd_volatile.py --wide-af` builds the JPEG
  pre-capture candidate plus this row (define `Z7_WIDE_AF`). The `--precap`
  build is unchanged byte for byte.

## Checks

Offline (`--only wide-af` in `tools/audit_z7_pixel_nikon.py`, 14 checks):

1. The ROM holds Wide-area L as described.
2. The Extras row sits between Version and Back, starting at Std.
3. Each choice rewrites only Wide-area L, in both banks and in the live block.
   The rows match an independent Python model of upstream's scaling and stay
   valid inside the frame.
4. Std restores Nikon's rows byte for byte.
5. The live block follows the bank Nikon copied last.
6. Unexpected bank rows are refused with no change.
7. Back still leaves Extras.

Assisted QEMU (`.private`): the bank copies equal ROM after boot. The emulator
does not run AF setup, since it models no lens, so its live block stays empty.

## What only the camera can show

- That AF uses the new size: the AF area drawn in live view, and where focus
  lands.
- Whether the area drawn on screen follows the new rows. Upstream needed
  separate display work (`wide_af_display.h`).
- Whether resizing while Wide-area L is active needs the area re-centered.
  Upstream re-centers its cached rectangle. On the Z7 the row reader
  `0x10164AD8` rebuilds the rectangle (kept at `0xA23675DC`) from the row's
  size, grid and limits. It runs on AF-area and profile changes, including
  from the bank switch at `0x1016F12C`. So the new size probably takes hold at
  the next such event, with no module-side re-centering. Only a camera run
  can confirm when that event fires after a menu change.

## Toward full C1/C2 parity

- Two saved presets.
- Selecting a preset sets the AF-area value to 4 through the verified setter
  in `af_area_native.h`.
- Subject detection per preset.
- Entries in the Photo shooting menu and i menu.
- Persistence in the settings file.
