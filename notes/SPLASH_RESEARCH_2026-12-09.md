# Splash screens: rear monitor, EVF and top display (December 9, 2026)

Status: **research only.** Nothing built; no camera run. Builds on the
October firmware splash work in [SPLASH_SCREEN_FEASIBILITY.md](SPLASH_SCREEN_FEASIBILITY.md).

## Rear monitor and EVF: feasible from the card module

**What is already known.**

- October: a firmware-level splash (hooked before Nikon's first full-screen
  clear, drawn with Nikon's own PNG decoder) passes 27 checks per cold boot
  in QEMU. It needs a firmware change, and so a flash.
- The composition reference (`comp_ref.h`, d18) already draws a full 720x480
  picture into the rear GUI layer after every Nikon paint, through Nikon's
  own image producer (`0x10430257`) with Nikon's lock, target check, finish
  and unlock. That path is checked offline.
- The on-camera screenshot work (`screenshot.h`) confirmed in QEMU that
  Nikon's display registry (`0xA180AD84`) names the selected layer, and that
  the rear GUI layer is exactly what the screen shows.

**When the module runs.** The installed host starts the module's task from
Nikon's UI initializer (`0x102697F5`, `z7_autoop_init` in
`host/z7_380.c`), the same initializer the October work found. The module
then loads as soon as the card answers (retries every 100 ms). So the module
is up at about the time Nikon's UI starts drawing.

**A module splash** (no host or firmware change):

- after the module loads, draw the splash picture in the after-paint hook for
  a fixed time (for example 2 s) or until the first key press, then stop;
- the picture comes from the card (`Z7SPLASH.RFG`, the composition-reference
  format) or is built into the module;
- the EVF has its own layer in the same registry; QEMU supports a 1024x682
  screen besides the 720x480 rear one, so the EVF layer can be checked there
  before the camera.

**Limit:** the module splash comes after Nikon's first frame, so Nikon's
first screen can show for a moment before it. A true first-frame splash needs
the October firmware hook, which is a host change.

**Next steps:**

1. Prototype `splash.h` on the composition-reference draw path, with a
   time-out and key dismissal.
2. Measure in QEMU, by frame, how long after Nikon's first frame the splash
   appears.
3. Check the EVF layer in QEMU's 1024x682 mode.

## Top (shoulder) display: open

- **The component:** Nikon's component table names it **SubDisplayService**,
  component `0x0309` (table entry at `0x11F98C5E`, next to SbService `0x0308`
  and LightComponentService `0x0307`). No other firmware string mentions it.
- **QEMU does not model it.** During boot to the shooting screen and a DISP
  press, the message watch (`tools/probe_z7_message_watch.py --component
  0x309`) saw **no** posts to component `0x0309`, while thousands went to
  others.
- **The `movw #0x309` sites are a property.** They read and set camera
  property `0x309`, a three-value menu setting with labels `0x12A6`-`0x12A8`,
  not top-display messages.
- **What it would take:**
  - a static trace from SubDisplayService's task and queue setup to the code
    that builds what the top display shows (characters or a bitmap) and sends
    it to the display;
  - or, on the camera, a read-only logger module (like the network logger)
    that snapshots candidate RAM as the top display changes (turn a dial),
    to find its buffer.
- **Tasks** (December 9, later). Nikon's 277 task descriptors (28 bytes
  each, 8-character names, table from `0x11F99950`) are looked up by ID
  through `0x101F247B`; task ID = `0x10000` + index. The candidates:
  - **`DS`** (index 256, ID `0x10100`), next to **`SBCMDSVC`** (255,
    `0x100FF`);
  - in the component table, SubDisplayService (`0x0309`) likewise sits next
    to SbService (`0x0308`);
  - **`EXMCUSRV`** (264, `0x10108`), an external-MCU service.

  Nothing in the code references the `DS` or `SBCMDSVC` descriptors or IDs
  directly: tasks are started from a table. The likely picture is a small
  sub-board processor that drives the top display, with the main CPU sending
  it commands through SbService. That is to be confirmed.
- **The open question:** whether the top display can show a picture at all,
  or only Nikon's fixed characters and icons. That decides whether a top
  "splash" is a picture or a short text message.
