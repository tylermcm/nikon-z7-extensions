# Z7 menu images (C 3.80)

Every picture the original Z7 draws in its menus comes from one table in the
MAIN firmware module. That includes icons, the Custom Setting codes (a1 … g6
and their starred "changed" forms), value pictures such as OFF, ON and 1 s,
and badges. This page describes the table and how a module puts one of those
images on a menu row. `tools/extract_z7_menu_images.py` pulls the images out
of your own copy of Nikon's update.

**No Nikon image is stored in this repository or attached to a release.**
The images are Nikon's artwork. You extract them from the official
`Z_7_0380.bin` that Nikon publishes for the Z7. The extractor checks that
file's SHA-256 and refuses anything else.

## Extract them

Requirements: `requirements-lab.txt` (Pillow) and the official
`Z_7_0380.bin`, SHA-256
`07cf19513ada5b770caec4cfc3531a6734c48aede28dcec037f0f8374ef441a2`.

```powershell
.\.venv\Scripts\python.exe tools\extract_z7_menu_images.py --firmware .private\stock\Z_7_0380.bin --output .private\z7-images
```

It takes about 20 seconds and writes:

| Output | Contents |
| --- | --- |
| `png/XXXX.png` | 5,381 PNGs, byte for byte as stored (4.2 MB). `XXXX` is the image id in hex. |
| `index.json`, `index.csv` | Id, name where known, flags, size, address, width, height, PNG type and SHA-256 for every image. |
| `codes.csv` | The 51 Custom Setting codes in Nikon's code table, with each code's starred image, color and control id. |
| `sheets/*.png` | 22 contact sheets of 256 ids each. Grayscale masks are drawn white, since the GUI tints them. `--no-sheets` skips them. |

The SHA-256 column lets two people confirm they have the same image without
sharing it.

## The table

| Item | C 3.80 |
| --- | --- |
| Table | `0x10D0B7C0`, 5,381 records (ids `0x0000`–`0x1504`) |
| Record | 20 bytes, little-endian: `flags, png_size, 0, 0, png_address` |
| PNG data | `0x1090ADB0`–`0x10D0B7BD`, back to back, just before the table |
| Run-time pointer | The GUI reads the table base from `0xA180F1D4` (image header at `0xA180F1AC`, +0x28) |

| Flags | PNG type | Count |
| --- | --- | --- |
| `0x100` | 8-bit grayscale | 3,163 |
| `0x100` | palette or RGB | 36 |
| `0` | palette | 1,890 |
| `0` | RGBA | 185 |
| `0` | RGB | 107 |

The grayscale images are coverage masks: the GUI draws them in the widget's
color. Every one of them has flag `0x100`. The flag's exact meaning has not
been traced. Sizes range from 5 × 5 to 720 × 480. The common ones are
72 × 36 (1,496 images) and 36 × 36 (847).

The extractor does not depend on these addresses. It scans the module for
20-byte records whose address holds a PNG of exactly the recorded size, and
takes the longest run. It then checks that the run is the C 3.80 table above.
The same scan is a starting point for other Nikon bodies.

## Showing an image on a menu row

A menu row is a set of widgets. Field `+0x0C` is the kind (0 image, 2 text),
`+0x08` the image id or label slot, and `+0x38` the color. Nikon's setter
`0x103FB345(widget, id)` keeps the widget's kind and sets the id. A
grayscale image is drawn in the color at `+0x38`; `0x104F9531(color index,
theme)` gives the color for one of Nikon's palette indexes.

Use the ids as they are. The GUI decodes each PNG once and keeps it in a
cache keyed by id. Pointing a record at different pixels, or reusing an id
for other art, can show the wrong image wherever the cached copy is used.

`z7-native-modules/plugins/trap_focus_menu.h` is a short working example. It
sets the code column of the a14 row to `0x0B2E` ("a14"), or `0x0B2F`
("*a14") when the setting is ON, in group a's color, after Nikon's own paint.

## Custom Setting codes

Nikon's code table at `0x10658F00` has 16-byte records:
`control_id << 16 | second_id, group, image id, color index`. Group 1 is a,
2 is b, and so on to 7 (g). Codes are numbered in order within a group. The
C 3.80 list has 51 entries: a1–a13, b1–b4, c1–c3, d1–d11, e1–e7, f1–f7 and
g1–g6. The color indexes run from `0x1D` (a) to `0x23` (g).

A starred code ("*a13") means the setting differs from its default. The
starred image is not at a fixed offset from the plain one, so the extractor
pairs them by pixels: same glyphs, plus the star in rows 0–11, columns 0–12.
All 51 codes pair. Nikon re-rendered the "9" of *a9 and *d9; every other pair
differs by at most two antialiasing levels.

The firmware holds more code images than the Z7 lists, in the same 36 × 36
style:

| Ids | Codes |
| --- | --- |
| `0x073D`–`0x077E` | a1–a13, b1–b7, c1–c4, d1–d10, e1–e8, f1–f20, g1–g4 |
| `0x077F`–`0x07C0` | the same codes, starred |
| `0x0B2E`, `0x0B2F` | a14, *a14 |
| `0x0ECB`, `0x0ECF` | c5, *c5 |
| `0x0ECC`–`0x0ECE`, `0x0ED0`–`0x0ED2` | d11–d13, *d11–*d13 |
| `0x1342`–`0x1345` | g5, g6, *g5, *g6 |

A new setting can therefore use Nikon's own code image when its code exists
here. Two-digit codes keep the "1" tucked over the letter and narrow the
second digit to 13 or 14 pixels. Drawing the code as text cannot match that.

## Other ids checked so far

| Id | Image |
| --- | --- |
| `0x00D1` | OFF |
| `0x00D2` | ON |
| `0x0190` | ON (series), with the repeat arrows |
| `0x0103`, `0x0116`, `0x0120`, `0x012F`, `0x00EF` | 1 s, 2 s, 3 s, 5 s, 10 s |

Names come from the code table, the layout above, and images checked in the
menus. Everything else is listed by id; the contact sheets are the quickest
way to find a picture.

## Limits

- Original Z7, C 3.80 only. Other versions have different addresses and
  hashes.
- The meaning of flag `0x100` is not confirmed.
- An image in the table is not necessarily used by any Z7 screen.
