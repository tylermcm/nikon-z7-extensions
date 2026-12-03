# Pixel-shift merge groundwork: DNG output and file-call probe

December 3, 2026. Items 0 and 1 of the merge catch-up order in the roadmap.

| | |
| --- | --- |
| Build | `--pixel-merge2`, `.private/builds/20261203-pixel-merge2-02` |
| Module | 64,296 bytes, SHA-256 `9174c2bcc529d9c86f8ba6e285d81142fb724689912aae1957452ac8d253c410` |
| Source | `lcd_pixel_merge2_checkpoint.c`, `pixel_merge_dng.h`, `pixel_file_probe.h` |
| Base | Calibration step 1 ([LCD_PIXEL_CAL_MEASURE_TEST.md](LCD_PIXEL_CAL_MEASURE_TEST.md)) with its CSV buffer aligned to 64 bytes like every other card write. |

## What it adds

- The 4-shot In-camera merge writes `PS_nnnn.DNG` next to `PS_nnnn.TIF`. The
  DNG is linear RGB (three samples per pixel, 16-bit), so Lightroom, Camera
  Raw, RawTherapee and darktable apply their own Z 7 color and white balance.
  It is the same size as the TIF (about 273 MB), so a merge now writes about
  546 MB and takes longer.
- The first In-camera merge after power-on first runs a file-call probe and
  writes `Z7FOP.LOG` to the card root: seek (end, absolute, relative) on a
  256 KB scratch file, a seek 30 MB into the group's first NEF (read only),
  how many files can be open at once (up to 40), rename and delete of the
  scratch file. The scratch file is deleted at the end. The merge's own
  measure and write times are added to the log when it finishes.
- Calibration step 1 is unchanged apart from the buffer alignment.

16 and 32 shots need seek or enough open files; the probe answers both
before that work starts.

## Checks run

- Emulator, `audit_z7_pixel_nikon.py --only merge2`, 13 checks: the TIF band
  is unchanged, the DNG header and first band match the PC writer byte for
  byte, every probe step lands where expected and leaves no scratch files,
  memory and files are returned, and the probe runs once per power-on.
- Rebuilds: the pre-capture build d4966745 and the camera-verified merge build
  de08429d are byte-identical.
- PC: `z7_pixel_merge_host --dng` on the Nov 28 NEFs; LibRaw opens the DNG and
  its developed output matches the TIF within 0.2%.

## Camera steps

1. Calibration step 1 as in its own test notes (32 shots, On (single photo)).
2. Then a 4-shot group on the same target, open Photo shooting menu → In-camera
   merge and start the merge. Wait for OK or an E number before turning the
   camera off. The first merge also runs the probe, which takes a few seconds.

Copy `PSC_nnnn.CSV`, `PS_nnnn.TIF`, `PS_nnnn.DNG` and `Z7FOP.LOG` from the
card root, plus the NEFs.

## What the log answers

- `seek_*_r` and `pos`: whether seek works and what it returns.
- `data_ok=1` twice: reads after a seek return the right bytes.
- `seek_ms` against `skip_ms`: how much faster seeking into a NEF is than
  reading up to the same point.
- `handles`: how many files can be open at once.
- `rename_r`, `old_open`, `new_open`, `delete_r`, `after_open`: whether rename
  and delete work, which the merge needs for write-then-rename output.
