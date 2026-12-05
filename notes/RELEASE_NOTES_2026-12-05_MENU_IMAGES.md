# Every menu picture in the original Nikon Z7

**December 5, 2026. Source update; no firmware, module binary or Nikon image
is distributed.** Read the [risk notice](../RISK_NOTICE.md) before trying anything.

The Z7 draws every picture in its menus from one table of 5,381 PNGs inside
its C 3.80 firmware. That covers icons, the Custom Setting codes such as a1
and *a13, the OFF and ON values, and badges. This release adds a tool that
extracts all of them from your own copy of Nikon's update. It also documents
the table, so a module can put Nikon's own pictures on new menu rows and
make them look like part of the camera.

This is also the first GitHub release with the 16-shot in-camera merge,
automatic placement and a first, dry trap focus. See
[Also in this release](#also-in-this-release).

## Extract them

You need the official `Z_7_0380.bin` from Nikon and the packages in
`requirements-lab.txt`.

```powershell
.\.venv\Scripts\python.exe tools\extract_z7_menu_images.py --firmware .private\stock\Z_7_0380.bin --output .private\z7-images
```

In about 20 seconds you get:

| Output | Contents |
| --- | --- |
| `png/` | All 5,381 images, byte for byte as Nikon stored them |
| `index.csv`, `index.json` | Size, type, address and SHA-256 for every image, and a name where known |
| `codes.csv` | The Z7's 51 Custom Setting codes, each with its starred ("changed") image |
| `sheets/` | 22 contact sheets with every image labeled by id |

The tool checks the update's SHA-256 and refuses any other file. It finds
the table by scanning for records that point at PNGs, and it names codes from
Nikon's own code table. If the two disagree, it stops.

## What's in there

- **Codes Nikon drew but the Z7 never lists:** a14, b5–b7, c4, c5, d12,
  d13, e8 and f8–f20, each with a starred form. All use the same glyphs as
  the codes the Z7 does list.
- **Native-looking new settings.** Trap focus as Custom Setting a14 now uses
  Nikon's own "a14" and "*a14" images (ids `0xB2E`, `0xB2F`). Before, the
  code was drawn as text, and it looked narrower and lighter than Nikon's.
- [Z7_MENU_IMAGES.md](Z7_MENU_IMAGES.md) covers the table format, how a
  module sets an image on a menu row, and why ids must stay unchanged: the
  GUI caches decoded images by id.

## Why no images are attached

The pictures are Nikon's artwork. This project publishes source only, so it
ships the means to extract them, not the images. The SHA-256 column lets two
people confirm they have the same image without sharing it.

## Also in this release

**Run on the camera since the last release (v0.3.0):**

- **16-shot in-camera merge** (`--merge16`): a 16-shot group becomes a 2x
  image, `PS_nnnn.TIF` and `PS_nnnn.DNG` at 16512 x 11008 pixels. A book
  page merged on the camera in 589 seconds. See
  [LCD_MERGE16_TEST.md](LCD_MERGE16_TEST.md).
- **Automatic placement** (`--merge16-lk2`): the camera measures where each
  frame of a 16-shot group landed and merges it there. On a printed page at
  f/8 it used 12 of 15 frames, and its DNG matched a PC re-run of the same
  merge. On text it shows no visible gain yet. See
  [LCD_MERGE16_LK2_TEST.md](LCD_MERGE16_LK2_TEST.md).
- **Trap focus as Custom Setting a14** (`--trap-a14`, dry): in MF, with the
  shutter button held halfway, the camera clicks when the subject comes into
  focus. It takes no photo yet, and it can click more than once per pass. The
  row uses Nikon's a14 code images. The same build puts Pixel shift shooting
  right after Focus shift shooting, in Nikon's row look. See
  [TRAP_A14_TEST.md](TRAP_A14_TEST.md).

**In the source, not checked on the camera on their own:**

- **Keep awake during merges** (`--merge-awake`): a long merge no longer
  needs c3 Power off delay at 10 minutes. It is part of the 16-shot builds
  above. See [LCD_MERGE_AWAKE_TEST.md](LCD_MERGE_AWAKE_TEST.md).
- **Movie slow shutter, step 2** (`--movie-slow-range`): 1/15, 1/8 and 1/4 s
  in movie M. The camera refuses to record at those speeds for now. See
  [MOVIE_SLOW_RANGE_TEST.md](MOVIE_SLOW_RANGE_TEST.md).
- **Network research:** an observation logger (`--net-observe`) and offline
  checks of network buffer lifetime. See
  [NETWORK_OBSERVATION_TEST.md](NETWORK_OBSERVATION_TEST.md) and
  [NETWORK_ABI_LIFETIME.md](NETWORK_ABI_LIFETIME.md).
- **Hardened module host** (`--hardened`): not cleared for flashing. See
  [HARDENED_HOST_ASSESSMENT.md](HARDENED_HOST_ASSESSMENT.md).
- **Pixel-shift calibration:** a joint position measurement. It is accurate
  on simulated text but gave no usable positions on the two real calibration
  runs. See [IBIS_CALIBRATION.md](IBIS_CALIBRATION.md).

## Limits

- **Menu images:**
  - Original Z7, C 3.80 only. The table scan is a starting point for other
    bodies, but nothing else has been tried.
  - Names come from Nikon's code table, the layout of the code images, and
    images checked in the menus. The other 5,200-odd images are listed by id.
  - The meaning of the `0x100` flag on grayscale images isn't confirmed.
- **Trap focus is dry.** It never releases the shutter. Its click is the
  shutter-sound clip, so it plays even when Silent photography is off. A real
  trap that takes the photo is the next step.
- **16-shot merges** make TIF and DNG only, no JPG or NEFX yet, and take
  about 10 minutes.
- **One camera.** Verified only on the owner's original Z7 at C 3.80.
- **No binaries.** No stock or modified Nikon firmware, no module files and
  no Nikon images are distributed. Running a module needs the module host on
  the camera. A failed or incorrect flash can brick a camera. Read the
  [risk notice](../RISK_NOTICE.md).

The module framework and pixel shift idea come from
[JKWTCN's Z7 II extensions](https://github.com/JKWTCN/z7ii-extensions)
(MIT). See [CREDITS.md](../CREDITS.md).
