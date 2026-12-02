# Wide-area AF geometry on the original Z7 (C 3.80)

Status: **geometry decoded and verified against the stock image. A Wide-L
size candidate is built and passes offline and emulator checks. Not run on
the camera.** The November 30 notes behind the roadmap entry were private and
are not in the repository. This page rebuilds them from the firmware, with
every address checked by disassembly on December 2, 2026.

The idea of a user-sized wide area comes from JKWTCN's MIT Z7II
[custom wide-area AF](https://github.com/JKWTCN/z7ii-extensions/blob/f298964fdf6b0d20df0d3c6cad48a74aa5f5c339/docs/custom-wide-area-af.md).
That feature adds C1/C2 AF-area modes with subject detection, i-menu entries
and f2 assignments. None of its bindings are used here. The Z7 version below
is scoped to what this firmware's own tables support.

## Where the geometry lives

| What | Address | Evidence |
| --- | --- | --- |
| ROM source | `0x114B64DC`: 4-byte sensor size (8256, 5504), 0x48-byte header, 72 rows; bank B source at +0x828 | `0x1016D816` reads `[r0]`, `[r0+2]`, copies `r0+4` (0x48) and `r0+0x4C` (0x7E0), then `r0+0x82C` / `r0+0x874` |
| Bank A (photo) | `0xA23685BC` header, rows at +0x48 | literal pool `0x1016DBF8`, `0x1016805C` |
| Bank B | `0xA2368DE4`; header only, all 72 rows zero in C 3.80 | literal pool `0x1016DBFC`, `0x10168060` |
| Live block | `0xA2367D94` header, rows at `0xA2367DDC` | `0x10167FD6`: if context byte +8 == 1 copy bank B, else bank A; literal `0x10168058` |

`0x10170AD4` and `0x10170A1C` are Nikon's copy routines. In the emulator,
bank A holds the ROM rows after boot. The live block stays all zero even
after AF-area changes through Nikon's setter: the emulator does not run live
view or the AF engine, so nothing in this table can be observed there in use.

## Row format

Each row is 28 bytes, 14 little-endian uint16 values, in sensor pixels:

`x0 y0 x1 y1 boxW boxH 16 16 stepX stepY nX 0 nY 0`

- `x0..x1` × `y0..y1` is the range the box travels.
- `nX`/`nY` positions `stepX`/`stepY` apart.
- In all 46 non-empty rows, `x1 − x0 = (nX − 1)·stepX + boxW` within 0–2 px,
  and the same holds for y. The two `16` fields never vary.

The 72 rows are 8 groups of 9. **The group is Nikon's AF-area value**
(property `0x568`, see [AF_SHORTCUT_RESEARCH.md](AF_SHORTCUT_RESEARCH.md)):

| Group | AF-area | FX box (px) | Positions (FX) |
| --- | --- | --- | --- |
| 0 | Pinpoint | 162 × 162 | 51 × 33 |
| 1 | Single-point | 292 × 324 | 29 × 17 |
| 2 | Dynamic-area | 292 × 324 | 29 × 17 |
| 3 | Wide-area (S) | 807 × 857 | 27 × 15 |
| 4 | Wide-area (L) | 2244 × 1503 | 7 × 7 |
| 5 | (none) | empty | |
| 6 | Auto-area | 726 × 484 | 9 × 9 |
| 7 | (none) | empty | |

Within a group the row follows the image area. Row 0 is FX. Row 1 has a
larger box over a smaller range (DX). Rows 4, 6 and 7 narrow y (16:9). Row 8
narrows x (1:1). Row 3 is empty. Wide modes step about a third of the box;
single-point steps the box minus 32 px.

`python tools/z7_af_geometry.py .private/builds/<build>/stock-main.bin`
prints the decoded table from your own stock image.

## The Wide-L size candidate

`z7-native-modules/plugins/af_wide_area.h`, built as
`lcd_precap_af_wide_checkpoint.c` (`--precap-af-wide`). See
[LCD_WIDE_AREA_TEST.md](LCD_WIDE_AREA_TEST.md).

- **Presets:** Nikon, Small (67 %), Large (150 %), Wide (150 % × 50 %) and Tall
  (50 % × 150 %) of Nikon's Wide-L box, for each image-area row.
- **Placement:** the travel range stays centred, the step keeps Nikon's
  step-to-box ratio, and the result satisfies Nikon's row rule with zero
  slack. Boxes are even and at least 64 px.
- **Where it writes:** the resident worker writes bank A. It also writes the
  live block while the live header equals bank A's, so the change shows
  without waiting for Nikon's next copy.
- **What it won't touch:** a row is changed only while it holds the ROM
  values or the module's own last values. Anything else is left alone and
  counted.
- **Undo:** "Nikon" writes the ROM bytes back. Nothing is persistent in the
  camera, because Nikon reloads bank A from ROM at every power-on.
- **Firmware check:** five code literals and an FNV-1a hash of the nine ROM
  Wide-L rows (`0xEF370054`). On any mismatch the feature is off and the row
  reads "--".
- **Limit:** in DX and 1:1, Large covers the whole range, so the box sits in
  the centre and can't move.

## Open questions (camera only)

1. Does the AF engine evaluate the resized box, or does only the frame on
   screen change? The live block is the table Nikon copies for the AF task.
   Whether the phase-detect selection reads it, or a separate table, can't
   be seen offline.
2. When does Nikon run `0x10167FD6`: on AF-area change, image-area change,
   half-press? The module writes the live rows directly, so this only
   matters if the AF task keeps its own copy.
3. Do positions beyond Nikon's own counts (Tall gives 16 columns in FX)
   upset the focus-point joystick? Nikon's Pinpoint already uses 51 × 33, so
   the counts themselves are within what the code handles.
