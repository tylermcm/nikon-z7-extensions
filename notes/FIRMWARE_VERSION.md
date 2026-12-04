# Firmware version page (original Z7)

Display settings > Extras > **Version** opens a page with two lines:

| Line | Meaning |
| --- | --- |
| `Module XXXXXXXX` | The ID of the module that is running, computed on the camera |
| `Firmware C 3.80` | The Nikon firmware this build targets |

Idea from JKWTCN's MIT [Custom firmware version](https://github.com/JKWTCN/z7ii-extensions/blob/12ffacd63725c7acf6e9edc3bce9a87fd85d37af/docs/firmware-version.md)
for the Z 7II, which shows the SD module version and the host revision. The
Z7 page shows a build ID instead of a version string, so a camera test can
confirm exactly which `Z7APP.BIN` loaded.

## How the ID works

`z7-native-modules/plugins/about_page.h` hashes (FNV-1a, 32 bit) the module's
own code in RAM, from its load address up to the read-only constant
`z7_about_mark`. Every word that points into the module is taken relative to
the load address first, which undoes the host's relocation, so the ID is the
same wherever the host loads the module. The load address and memory size
come from the frozen host's state block (`0xA9700000`: magic word 8, image
word 12, memory size word 14), checked against the hash function's own
address; anything unexpected shows `Module unknown`.

`tools/build_z7_lcd_volatile.py` computes the same number from `Z7APP.BIN`
and records it as `module_id` in `module.json`. It refuses to build if the
mark does not follow all code. The module SDK linker script is shared with
the host and is not changed (changing it changes the host build).

## Checks

Offline (`--only about` in `tools/audit_z7_pixel_nikon.py`): the Extras page
has a Version row above Back; Version opens the page titled Firmware version;
the module ID the module computes in the emulator, after the host's real
relocation, equals the build record; the firmware line and Back; the text
lines do nothing when pressed; Back returns to Extras.

Not yet: the host revision line, and a camera run.
