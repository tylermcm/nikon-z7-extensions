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

## Camera run, December 3

Light: 1/50 s, f/4, ISO 3200 under artificial light (Nov 28 was 1/3 s, ISO 500).

File-call probe (`Z7FOP.LOG`), all steps completed:

- Seek works and returns 1 on success; end, absolute and relative all land
  on the right byte and the reads after them match.
- Seeking 30 MB into a NEF took 1 ms; reading up to the same point took
  124 ms. Same bytes either way.
- 30 files can be open at once; the 31st open is refused (0x80000901). A
  32-shot merge cannot keep every NEF open; 16 shots can.
- Rename and delete both work and return 0. File handle 0 is valid.

Calibration step 1 wrote `PSC_8930.CSV` (32 frames, 80 s). The camera's
numbers match the PC exactly for the same NEFs.

The 4-shot merge stopped with E21: the four frames did not land on four
different pixel positions, so it refused to write anything. That refusal is
the intended behavior. The frames show horizontal flicker bands that change
from frame to frame (about ±3 to 10% between stripes, against ±0.4% on
Nov 28), and the measured y shifts wander by 1 to 4 px while x stays close
to expected. The DNG was not written, so it is still untested on the camera.

Next run: steady light (daylight or flicker-free lamps), or a shutter speed
of 1/30 s or slower so mains flicker averages out, and a low ISO.

## Second 4-shot run, December 3

1/8 s, f/4, ISO 500, same target. No flicker bands (stripes within ±0.2%).

- Merge result OK. `PS_8966.TIF` and `PS_8966.DNG` are both byte-for-byte
  equal to the PC merge of DSC_8966-8969. LibRaw opens and develops the DNG.
- Measured shifts (1/16 px): (0,0), (-16,4), (-16,16), (0,18), against
  (0,0), (-16,0), (-16,16), (0,16) expected.
- Measure 7.3 s, merge 97.7 s for 545 MB written (TIF and DNG).
- The camera was restarted, so the probe ran again: the same results as the
  first run (seek 1 ms against 122 ms, 30 files, rename and delete work).

The 32-shot calibration run still needs repeating in this light; the first
one was taken under flicker.
