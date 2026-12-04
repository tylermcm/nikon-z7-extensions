# NEFX output from the in-camera merge

December 3, 2026. Merge item 3, after [LCD_PIXEL_MERGE_JPEG_TEST.md](LCD_PIXEL_MERGE_JPEG_TEST.md).

| | |
| --- | --- |
| Build | `--pixel-merge-nefx`, `.private/builds/20261203-pixel-merge-nefx-02` |
| Module | 70,312 bytes, SHA-256 `f733cefaff7ca814f8390360c828c1dc0ee283182a34e60e09c211b94db27531` |
| Source | `lcd_pixel_merge_nefx_checkpoint.c`, `pixel_merge_nefx.h`, `pixel_merge_job.h` |
| Base | The JPEG build (`2d8722a8`, not yet run on the camera), which is the camera-verified merge8 build plus `PS_nnnn.JPG`. |

## What changes

The merge writes a fourth file, `PS_nnnn.NEFX`. NEFX is the merged-raw
format NX Studio makes from pixel-shift groups. NX Studio opens it as a raw,
so Picture Controls, white balance and the rest of its raw tools work on the
merged picture. Like the other outputs, it is written as `PS_nnnnN.TMP`
while the merge runs, renamed when the merge completes, and deleted when it
fails.

The file is the group's first NEF with three changes:

- The raw image becomes 8256 x 5504 linear RGB, 14 bits per sample, packed
  (the DNG rows divided by 4). Black level and white balance stay as shot.
- Two MakerNote entries are added: 0xE2D (merge record: 4 or 8 shots) and
  0xE2E (a 640 x 424 16-bit preview of the merge). The crop entry now covers
  the whole merged picture.
- Frame 0's embedded JPEG previews and thumbnail are blanked.

The MakerNote and the new directories come after the raw data, so the camera
writes the file front to back and never seeks back. The writer
(`pixel_merge_nefx.h`) is our own and portable: the PC harness writes the
identical file. Format idea from JKWTCN's MIT z7ii-extensions NEFX writer.
State is about 1.9 MB from the native heap while merging.

## NX Studio on the PC (before any camera build)

Prototype files from the camera-verified 4-shot group DSC_8966-8969 were
opened in NX Studio:

- It lists them with its PIXEL badge and develops the merged raw. A copy
  whose raw was flat green in the top half showed green there.
- With frame 0's full-size JPEG left in, NX Studio's viewer keeps showing that
  JPEG for an unedited picture, even at 100%. A merge would then look like a
  single frame. With the previews blanked, NX Studio shows its own rendering
  of the merged raw. That is why they are blanked.
- Putting the MakerNote after the raw (instead of before it) made no
  difference to NX Studio.

The 8-shot group DSC_9085-9092 as NEFX opens the same way.

## Checks run

- PC harness (`z7_pixel_merge_host --nefx`) on DSC_8966-8969: the NEFX is
  byte-for-byte the file NX Studio developed, and its DNG still equals the
  camera's PS_8966.DNG. LibRaw reads it as 8256 x 5504 RGB equal to the DNG
  / 4, black 1008. The 8-shot NEFX records 8 shots (0xE2D mode 2).
- Emulator, `audit_z7_pixel_nikon.py --only merge-tmp`, now 12
  checks: the four temporary names only; the NEFX temporary held exactly the
  PC file's first bytes (frame 0's part and the first packed band) when the
  merge failed, and was deleted; a complete merge renames all four.
- Rebuilds: 2d8722a8, d16a3ef0, 0948df9e, 9174c2bc, 56151c72, de08429d and
  d4966745 are byte-identical.
- Stack: the merge's frame grows from 208 to 232 bytes; the NEFX setup adds
  152. The deepest path is 472 bytes before Nikon's write, below the 616 the
  camera-verified merge3 build ran with.

## Camera steps

1. Custom Setting c3 Power off delay, Menus: 10 minutes. Each merge now
   writes about 810 MB (TIF, DNG, NEFX, JPG). Expect it to take longer than
   the 4 minutes an 8-shot merge took.
2. In-camera merge on the 8-shot group already on the card (DSC_9085-9092),
   or shoot a new group (tripod, 1/8 s or slower).
3. It should end with OK. On the card root: `PS_nnnn.TIF`, `.DNG`, `.JPG`
   and `.NEFX`, and no `.TMP` files.
4. If it shows E16, the card kept `PS_nnnnN.TMP`: the camera may not accept
   the four-letter extension. That file is still the complete NEFX and can
   be renamed on the PC.
5. Bring the card back. The NEFX and JPG get compared byte for byte with the
   PC harness, and the NEFX gets opened in NX Studio.

Error E22: frame 0's NEF layout is not one this writer knows. Nothing is
written for that merge.
