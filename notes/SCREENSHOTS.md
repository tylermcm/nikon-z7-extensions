# On-camera screenshots (developer tool)

Status: **built, offline audit only. Not run on the camera.**

Takes a picture of the camera's own screen: the menus, the module's rows in
Nikon's lists and the shooting-screen overlays, exactly as Nikon's code drew
them. Use it for the README and release notes instead of emulator shots.

| | |
| --- | --- |
| Module | `Z7APP.BIN`, 147,092 bytes, SHA-256 `619d1e6fa958078524659e23eed24be782d35f7193662df16e9ff9f0e43fec17` |
| Build | `tools/build_z7_lcd_volatile.py --screenshot --output .private/builds/NEW` |
| Base | the composition-reference build (`--comp-ref-d18`: native placement, a16, d18) |
| Source | `lcd_screenshot_checkpoint.c`, `screenshot.h` |
| Card files | `Z7SHOT.ON` (any content) to arm it; screenshots `Z7SH0001.BMP`, `Z7SH0002.BMP`, ... |

## Use it

1. Put an empty file named `Z7SHOT.ON` at the card root, next to `Z7APP.BIN`.
2. Power on. Go to the screen you want.
3. Hold **Fn1** and **AF-ON** together. One press of the pair saves one
   screenshot; keep them held and nothing more is saved. Release and press
   again for the next one.
4. Copy the `Z7SH*.BMP` files to the PC. They open in any image viewer
   (720x480 for the rear screen). Convert to PNG for the repository, e.g.
   `python -c "from PIL import Image;Image.open('Z7SH0001.BMP').save('shot.png')"`.
5. Remove `Z7SHOT.ON` when done: without it the module never looks at the
   buttons and the feature is off.

If Fn1 or AF-ON has a Nikon function that acts on the screen you want, it
acts as usual; pick a moment where that doesn't matter (in menus neither
button does anything).

## How it works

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

## Verified before the camera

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
