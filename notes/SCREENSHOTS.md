# On-camera screenshots (developer tool)

Status: **version 2 plus playback JPEG built and checked offline. Not run on the camera.**
Version 1 (December 9) was never run on the camera either. What changed and
why: [Z7_SCREENSHOTS_V2.md](Z7_SCREENSHOTS_V2.md).

Takes a picture of the camera's own screen: the menus, the module's rows in
Nikon's lists and the shooting-screen overlays, exactly as Nikon's code drew
them, with the live image underneath on the shooting screen. Use it for the
README and release notes instead of emulator shots.

| | |
| --- | --- |
| Module | `Z7APP.BIN`, see the latest build in the v2 notes |
| Build | `tools/build_z7_lcd_volatile.py --screenshot --output .private/builds/NEW` |
| Base | the composition-reference build (`--comp-ref-d18`: native placement, a16, d18) |
| Source | `lcd_screenshot_checkpoint.c`, `screenshot.h` (input hook in `subselector_nav.h`, popup in the `comp_ref.h` paint chain) |
| Card files | `Z7SHOT.ON` (any content) to arm it; screenshots `Z7SH0001.BMP`, ...; native-numbered JPEGs in the current DCIM folder; log `Z7SL0001.LOG`, ... (one per power-on) |

## Use it

1. Put an empty file named `Z7SHOT.ON` at the card root, next to `Z7APP.BIN`.
2. Power on. Go to the screen you want.
3. Press and hold **Fn1**, then press **AF-ON** within 5 seconds. The
   screen is frozen at the moment Fn1 goes down, so a menu is saved even if
   Fn1 closes it. Releasing Fn1 first, or waiting more than 5 s, cancels.
   Holding AF-ON first and then pressing Fn1 also saves.
4. On the shooting screen "Screenshot saved" shows for about 1.5 s after the
   worker finishes saving. JPEG encoding and write time still need to be
   measured on the camera. It is never in a picture: a press while it shows is ignored.
5. Playback should list a native-numbered JPEG immediately after saving
   (not yet verified on the camera). The rear-screen JPEG is 2160x1440 with
   an embedded thumbnail and two MPF previews. A failed JPEG keeps the BMP;
   the attempt log records `jpeg=` and the complete `jpeg_id=`. Large EVF
   layers or the small fallback buffer may leave space for the BMP only.
   Copy the `Z7SH*.BMP` and `Z7SL*.LOG` files to the PC. The BMPs open in any image viewer
   (720x480 for the rear screen, opaque, top row on top). Convert to PNG for
   the repository, e.g.
   `python -c "from PIL import Image;Image.open('Z7SH0001.BMP').convert('RGB').save('shot.png')"`.
6. Remove `Z7SHOT.ON` when done. Without it the module never looks at the
   buttons, allocates nothing and the feature is off.

Fn1 and AF-ON keep their Nikon functions. AF-ON may start focusing on the
shooting screen; that does not disturb the picture, which was frozen at the
Fn1 press.

## How it works (version 1; version 2 changes this, see the v2 notes)

Nikon's display registry (`0xA180AD84`) names the selected screen layer:
its pixel address, size and format. The rear screen's GUI layer is 720x480
RGBA, stored bottom-up. In QEMU, that layer, flipped, equals the emulator's
screen in 345,574 of 345,600 pixels (the rest is inside the Back icon). A BMP
stores rows bottom-up too, so the module writes the layer as it is behind a
BMP header with RGBA masks. The module worker copies it into a buffer from
Nikon's allocator (1.38 MB, freed straight after), writes the file and goes
on. The live image is a separate layer and is not in the picture: shooting
screens show the overlays on black. In the EVF the selected layer is the
EVF's; any size up to 1280x1024 in format 0 is saved.

## Version 1 (December 9): verified before the camera

Cloud session, December 9, 2026:

- `tools/audit_z7_screenshot.py`: **14 checks** in the installed host loader
  with a synthetic layer: nothing without `Z7SHOT.ON`; Fn1 or AF-ON alone
  writes nothing; one pair press writes `Z7SH0001.BMP`, which a PC library
  opens as 720x480 RGBA equal to the screen, top row on top; holding writes
  nothing more; an existing name is skipped; the buffer is freed; a layer of
  another format, without pixels or too large is refused.
- QEMU: the rear GUI layer read from the emulator during the a16 menu walk
  matches the emulator's screen (above).
- Every other build is unchanged byte for byte.

Not checked: the real camera's layer (QEMU models the display), the write
time for 1.38 MB, and the EVF layer.
