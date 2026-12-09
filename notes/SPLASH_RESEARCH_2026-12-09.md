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

## Top (shoulder) display

(Answered below under "Top display: answered"; the bullets here are the
earlier dead ends.)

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

## Top display: answered (December 9, later)

Lead from the user: ExMiku's shoulder-display replay, merged into
WonderLantern/z7-qemu as PR #5 (merge `03c06c1`). Its harness runs the
original companion-MCU renderer in Unicorn. Our own QEMU already logs SPI0
words, so no new emulator build was needed.

- **Hardware path.** The top display is a 128x96, 1-bit panel driven by the
  companion MCU firmware **ex1610** (`ex1610_037000.bi` inside
  `Z_7_0380.bin`, offset 176, 512 KiB, SHA-256 `be901882...d42e`). MAIN never
  sends pixels. It sends a **112-byte state snapshot** over SPI0 (256-byte
  frame: channel 8, length 112, tag 4; byte sum 255 mod 256).
- **Captured live.** Booting stock MAIN in our QEMU with the EX MCU test peer
  (`exmcu_test_device=True`) produces the frames; without the peer, MAIN sends
  none. Replaying them through ex1610 draws the battery, the mode box and the
  `[- E -]` card indicator, matching the stock no-card, no-lens state.
- **The MCU accepts only two tags:** 1 (20 bytes) and 4 (112 bytes). See its
  receive function `0x080274BC`. There is no bitmap, text or test-pattern
  command.
- **The MCU validates every field.** The checker at `0x08027538` walks 65
  fields:
  - **flags and enums:** less than 2, 4, 5, 6 or 9;
  - **digit slots:** 0-9 or `0xFF` (blank), with some also allowing 11 (`-`)
    or 12;
  - **hex slots:** 0-15 or `0xFF`.

  An invalid field raises MCU error `0x426A`. Anything we send must stay
  inside these ranges.
- **What it can show:** digit slots, as Nikon's segment-style numerals, and
  icon flags. Confirmed slots:
  - big 4-digit group: bytes `0x10`-`0x13` (top left, shutter area);
  - 6 digits: `0x4C`-`0x51` (middle right);
  - 3 digits: `0x5B`-`0x5D` (bottom, frame count);
  - other digit slots exist (`0x1D`-`0x1F`, `0x30`-`0x31`, `0x67`-`0x69`,
    hex `0x21`-`0x22`), but their page flags have not been mapped yet.

  A replay with `0x10..0x13 = FF 03 08 00` draws a large **380** in the
  shutter area. Rendered mockups (`.private/research/shoulder/`) are Nikon
  renderer output: kept private, not committed.
- **Where MAIN builds it.**
  - **Model:** Nikon's top-display state is a 67-byte (`0x43`) record at
    **`0xA18FB0E2`**. The code that updates it is at `0x10536xxx`-`0x10537xxx`
    (literal pool refs `0x1053741C`, `0x105378A0` and `0x10537DE0`).
  - **Packer:** **`0x102330F0`** (descriptor table entry `0x11F6D210`,
    24-byte entries) copies the record field by field into the 112-byte
    snapshot at `0xA2554252`, sets tag 4, and queues the frame. It is called
    through the generic dispatcher (return `0x10058FE3`).
  - **Message:** in QEMU it is `{3, 0xA18FB0E2, 0x0400, 0xA18D087C}`.
- **What a splash could be:**
  1. **Glyph splash from the card module (feasible, no flash).** For the
     first few seconds after module start, write valid values into the model
     record at `0xA18FB0E2` (for example **380**, or the module version, in
     the big digit slot, with the other icons blank). Then let Nikon's own
     packer send it, and stop writing so Nikon's updater takes over.
     - Open: what triggers a resend (change detection or a timer), and which
       record bytes gate each digit page (the bytes before the packer's
       mapping).
     - Risk is low as long as every field stays within the validator's
       ranges. The worst case is a stale top display until Nikon's next
       update.
  2. **Picture splash (not recommended).** This needs a modified ex1610
     companion firmware: a new tag or a hook in the compositor
     `0x080289F8`. That means reflashing the companion MCU through a Nikon
     update container. It is a separate, much riskier flash target than MAIN
     (no proven recovery path), and outside what the card module can do.

## Top display picture splash: emulator test (December 9, later)

Tool: `tools/shoulder_splash_lab.py` (tests: `tools/test_shoulder_splash_lab.py`).
It builds a modified ex1610 **in memory**, checks it in Unicorn and writes
the patched image only under `.private/`. It writes no update container and
flashes nothing.

- **Patch.**
  - The compositor entry `0x080289F8` (6 bytes: `push.w {r4-r8,lr}`,
    `ldr r6,[pc,#0xd0]`) becomes `b.w 0x08070000` plus a nop.
  - The hook, 54 bytes, and a 1536-byte bitmap sit in the zero gap
    `0x08049658`-`0x0807FFE0` (now at `0x08050000`, sector 6; see
    [SHOULDER_FLASH_ASSESSMENT.md](SHOULDER_FLASH_ASSESSMENT.md)). When snapshot byte 4 is `0x5A`, the hook
    copies the bitmap into the framebuffer and returns. Otherwise it replays
    the two displaced instructions (literal `0x2000EA3C`) and jumps back to
    `0x080289FE`.
  - 479 bytes change in total.
- **Trigger from MAIN.** MAIN's packer copies model record byte 0
  (`0xA18FB0E2`) to snapshot byte 4. The MCU neither validates nor draws that
  byte; stock ex1610 renders identically with it set.

  In QEMU:
  - writing `0x5A` there before the packer ran put `0x5A` in byte 4 of the
    packed snapshot;
  - a later SPI0 frame carried it;
  - writing `0x00` cleared it.

  A card module can therefore turn the splash on and off with a one-byte
  write.
- **Results (9/9):**
  - **Startup:** the initialized data is identical to stock, and the changes
    are confined to the entry point and the cave.
  - **Trigger off:** output matches stock across 353 frames (53 captured
    from MAIN plus 300 random valid states). The 14 random states that fault
    stock code fault the patched code the same way.
  - **Frame MAIN sent with the trigger:** draws exactly the splash bitmap.
    The trigger state still passes the MCU's field validator.
  - **After the splash:** the next normal frame renders exactly as stock.
  - **Checksum:** the stock module trailer `0x79AC` is CRC-16/XMODEM. The
    patched module would need `0x171C` (for the default bitmap).
- **Not covered by the emulator (the risks of a real flash):**
  - **When it redraws.** The MCU's display task only recomposes when one of
    the 65 validated fields changes (compare at `0x08027BAC`). Byte 4 alone
    does not cause a redraw, so the splash appears or clears on the next real
    change. A boot splash would need the hook placed earlier, or MAIN to send
    a field change together with the trigger.
  - **Whether ex1610's bootloader accepts a modified application.** A quick
    look found a 9-byte version-string compare at `0x08000D3C` (footer
    `03.70.00`) but no application CRC. This is not exhaustive.
  - **How MAIN's updater sends the module to the MCU,** and whether it
    rewrites the bootloader region too: the module is the full 512 KiB,
    from `0x08000000`. A failed write there could leave the top display
    and MCU unbootable, with no known recovery path.
  - **Panel timing and the full MCU RTOS:** not emulated.
