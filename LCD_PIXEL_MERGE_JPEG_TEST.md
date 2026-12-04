# JPEG output from the in-camera merge

December 3, 2026. Merge item 2, after [LCD_PIXEL_MERGE8_TEST.md](LCD_PIXEL_MERGE8_TEST.md).

| | |
| --- | --- |
| Build | `--pixel-merge-jpeg`, `.private/builds/20261203-pixel-merge-jpeg-01` |
| Module | 66,344 bytes, SHA-256 `2d8722a828334a26709b9cfa5bae9041bf648ceec529a0f3dc63576be49a5401` |
| Source | `lcd_pixel_merge_jpeg_checkpoint.c`, `pixel_merge_jpeg.h`, `pixel_merge_job.h` |
| Base | The merge8 build (camera-verified 4- and 8-shot merge to TIF and DNG). |

## What changes

The merge writes a third file, `PS_nnnn.JPG`, next to the TIF and DNG: a
baseline JPEG of the same image (8256 x 5504, sRGB, 4:2:0, quality 92) with a
small Exif block (Make, Model, Orientation, Software). It goes through the
same temporary-file path as the others: `PS_nnnnJ.TMP` while the merge runs,
renamed when the merge completes and deleted when it fails.

The encoder (`pixel_merge_jpeg.h`) is our own and portable, so the PC harness
writes the identical file. It takes the TIF's 16-bit rows, rounds them to 8
bits, and encodes 16 rows at a time with the standard T.81 Annex K tables.
Its 430 KB of state comes from the native heap while merging, and it writes
32 KB pieces. Design follows JKWTCN's MIT z7ii-extensions JPEG writer.

## Checks run

- PC harness on the camera-verified 8-shot group DSC_9085-9092: the JPEG
  decodes (Pillow) at 8256 x 5504 with its Exif tags; PSNR against the TIF
  rounded to 8 bits is 41.57 dB, the same as libjpeg at quality 92 and 4:2:0
  (41.57 dB, 3.4 MB vs our 3.3 MB). The TIF and DNG from the same run are
  still byte-for-byte equal to the camera's PS_9085 files.
- Emulator, `audit_z7_pixel_nikon.py --only merge-tmp`, now 10 checks: only
  the three temporary names are created; a failed merge deletes all three
  (the JPEG one before any JPEG data reached it) and keeps earlier outputs; a
  complete one renames all three; refused or missing files give E16.
- Rebuilds: d16a3ef0, 0948df9e, 9174c2bc, 56151c72, de08429d and d4966745
  are byte-identical.
- Stack: the merge's frame grows from 168 to 208 bytes. The encoder's
  deepest path is about 380 bytes and calls no camera functions; JPEG
  writes reach the card through the same write path as the TIF.

## Camera steps

1. Custom Setting c3 Power off delay, Menus: 10 minutes. Encoding the JPEG
   adds time on top of the 4 minutes an 8-shot merge took.
2. In-camera merge on the 8-shot group already on the card (DSC_9085-9092),
   or shoot a new group (tripod, 1/8 s or slower).
3. It should end with OK and `PS_nnnn.TIF`, `PS_nnnn.DNG` and `PS_nnnn.JPG`
   on the card root, and no `.TMP` files.
