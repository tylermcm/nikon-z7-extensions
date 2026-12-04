# Composition reference, first camera build

December 4, 2026. Independent original Nikon Z7 C 3.80 work. Display only.
Design credit: JKWTCN's MIT
[composition reference](https://github.com/JKWTCN/z7ii-extensions/blob/03c670129733340ec24400d7bccae9f2ae64b18e/docs/composition-reference.md)
for the Z7 II.

| | |
| --- | --- |
| Build | `--comp-ref` implies `--pixel-merge-nefx` |
| Output | `.private/builds/20261204-comp-ref-03` |
| Module | 71,912 bytes, SHA-256 `6c91d6084a1ad9fbc630c56a73c9e70e439a546e35678388bd0490e7eabf1dcf` |
| Source | `lcd_comp_ref_checkpoint.c`, `comp_ref.h` |
| Base | The NEFX merge build (`f733cefa`). Everything in it is unchanged. |
| Host | Installed API44 host, no host or firmware update |

## What it does

If `Z7REF1.RFG` is at the root of the card, the camera shows it over photo
live view on the rear screen at a fixed 50%. If the file is missing or bad,
nothing is shown. Removing the file turns it off at the next power-on.

There is no menu row, no button, no file write and no property write. Nikon's
grid, histogram and other settings are not touched.

How it works:

- The module worker reads the file once after power-on. It checks the size,
  the header and the CRC-32 of the pixels. The 353 KB buffer comes from
  Nikon's allocator at run time; it is not part of the module.
- The alpha is turned into a fixed 4x4 dot pattern (stipple): half the dots
  of the picture are drawn, the rest let live view through. Each dot is fully
  on or off, so drawing the picture again never makes it darker.
- After each Nikon screen update, the 360x240 picture is drawn 2x into the
  rear-screen layer. It is drawn only in photo mode, rear screen only, with no
  menu or playback open and the normal screen layer selected.
- Why it shows nothing is kept in camera RAM only. There is no log file.

## Make the file

Use one of your own photos. Keep the photo and the `.RFG` file private; do
not add them to the repository.

```powershell
.\.venv\Scripts\python.exe tools/z7_composition_reference.py PATH\TO\photo.jpg --slot 1 --output-dir .private/card-prep/20261204-comp-ref-01 --preview-dir .private/card-prep/20261204-comp-ref-01/previews
```

Check `previews/preview-stipple-050.png`: that is roughly what the camera
should show. A 3:2 photo fills the screen. Other shapes get transparent bars.
The stage script copies `Z7REF1.RFG` from that folder to the card root.

## Checks run

- Emulator, `tools/audit_z7_comp_ref.py`, 51 checks on the exact candidate in
  the installed host loader:
  - **Install.** The final display registration is wrapped. The host holds the
    wrapped after-paint hook, which runs Nikon's original first. The worker is
    composed with the base worker. The firmware span hash matches C 3.80.
  - **Load.** A missing file shows nothing, frees the buffer and is not retried.
    A valid file loads once. The buffer is outside the module. The stipple is
    exact, RGB is unchanged and half the full-alpha pixels are kept. Cache
    calls stay on Nikon's per-line path (no call over 0x45000 bytes).
  - **Refusals.** Short, long and empty files, each header field, reserved
    bytes, the CRC field, pixel damage, a Z7 II file, no memory and a firmware
    mismatch are all refused, with the buffer freed and nothing drawn.
  - **Draw.** Nikon's image producer gets the exact image record: RGBA, 360x240
    scaled to 720x480, stride 368. Lock, target check, producer, finish and
    unlock happen in that order.
  - **Gate.** EVF, LCD plus HDMI, movie mode, the menu or playback app busy,
    another layer selected, not loaded yet, and the layer changing after the
    lock: nothing is drawn.
  - **Side effects.** No property writes. No file create, write, rename or delete.
- QEMU lifecycle, installed API44 host, 24 checks. A test module runs the same
  `comp_ref.h` code with the file embedded, because the QEMU file fixture only
  serves the module file. The picture shows in live view and after MENU (twice),
  DISP (three pages), playback, grid on and off, and a half-press. It is gone in
  the menu and in playback. Two extra draws change no pixel. About 12 draws per
  second in QEMU, 9.4 ms each on average (33 ms at most), in emulator time.
- PC converter: the 19 tests in `tests/test_z7_composition_reference.py`.
- Rebuilds: `f733cefa`, `2d8722a8`, `d16a3ef0`, `542dcd85`, `2f9a79af` and
  `202aae14` are byte-identical. No long full gate was run.

The emulator supplies the file contents, graphics locks, producer, menu app
state and registry. QEMU's GPU and screen blending are models. Neither shows
real camera speed or that the dots look right on the real screen.

## Camera steps

Run these only after separate owner staging approval. Shoot in P or A mode,
photo mode, rear screen.

1. Switch on and wait for live view. Does the picture appear? Note how long it
   takes after live view starts.
2. Move the camera. Is live view as smooth as before? Watch the virtual
   horizon and the exposure readouts for lag.
3. Look at the status icons (shooting mode, shutter speed, aperture, ISO,
   battery). Are they still readable through the dots?
4. Press MENU, then leave the menu. Is the picture gone in the menu and back
   in live view?
5. Press play, then return to shooting. Gone in playback, back after?
6. Press DISP through each page. Note which pages show the picture.
7. Half-press, then take one photo. The photo itself must not contain the
   picture.
8. Put the eye to the EVF. The EVF should not show the picture.
9. Switch off. Remove `Z7REF1.RFG` with a card reader, put the card back,
   switch on. Live view should be normal.
10. Bring the card back. Keep the photo private.

If live view freezes or the camera stops responding, switch it off. If it
won't switch off, take the battery out. Then the restore script puts the
everyday module back.

## Review and restore

Frozen review: `.private/review/20261204-comp-ref-01`.
Stage script: `.private/stage-lcd-comp-ref-01.py`. It accepts exact merge8,
NEFX, trap-log, LV-boost or video-rotation modules, keeps the active module
under its own `.disabled` name and copies the prepared `Z7REF1.RFG` to the card
root. Restore script: `.private/restore-after-lcd-comp-ref-01.py`. It copies the
logs first, parks this build and puts everyday `8dcee0e0` back. It leaves
`Z7REF1.RFG` on the card; the everyday module ignores it. Both scripts need the
owner's own typed approval. Neither was run.

## Known limits

- The picture is drawn over Nikon's icons, not under them.
- Widgets Nikon redraws between two updates can briefly cut holes in it.
- Real draw cost on the camera is unmeasured. The spiral-grid overlay lagged
  because it decoded a 1.38 MB PNG on every update. This build decodes nothing
  and allocates nothing per draw; it reads a 353 KB raw picture.
- The opacity is fixed at 50%. Real alpha, a menu and a button are later steps.
