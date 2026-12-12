# On-camera screenshots, version 2 (Z7 C 3.80)

Status: **built, offline audit only. Not run on the camera.**

This version brings the lessons from the owner's Z 7II screenshot feature
(z7ii-extensions, branch `screenshots-pr`, MIT, our own code, camera-verified
2026-12-11 over 10 runs) to the original Z7 module (`plugins/screenshot.h`,
build `tools/build_z7_lcd_volatile.py --screenshot`). None of the Z 7II's
addresses are used. Every Z7 address below comes from this repository.

## Survey: version 1 compared with the Z 7II lessons

Version 1 (commit 8933e2d, `notes/SCREENSHOTS.md`) works like this. The
trigger is Fn1 + AF-ON held together. The module worker polls the switch word
`0xA1F90AA4`. It copies the selected registry layer (`0xA180AD84`) into a
buffer it allocates for each shot, writes `A:\Z7SHnnnn.BMP` as a bottom-up
32-bit BMP with the raw alpha, and frees the buffer. It has never run on the
camera.

| Z 7II lesson | Version 1 | Gap and Z7 evidence |
| --- | --- | --- |
| Freeze the GUI from the physical-input path **before** native menu handling | Polls from the module worker | The worker ticks about once a second (`host/z7_380.c:1279-1282` delay(1000); camera: `evidence/20261127-pixel-shift-camera-session-6.json` "worker tick is 1 s", `notes/TRAP_A14_TEST.md`). A pair held for less than about 1 s is missed. A menu that Fn1 closes would be gone by the next tick. **Z7 hook:** the input-service callback word `0xA1815A74` (stock `0x10058AF9`, argument `0xA1819748`). Nikon's input task `0x101B483E` fills the switch object `0xA1F90AA0` (groups of 0x14 bytes: cur, prev, changed, pressed, released; edges from `0x101AE622`) and then tail-calls the word, **before** the GUI consumer `0x1005D30E`. f10 already wraps it (`subselector_nav.h`, 75 fingerprinted words). Fn1 is SW0 `0x4000` and AF-ON is SW0 `0x200000` (AutoOperation table `0x10634144`; `notes/AF_SHORTCUT_RESEARCH.md:124-128`: both bits stay live while a menu is open). |
| Each source plane has its own row order | One rule: the layer is bottom-up | The Z7 uses one selected registry record for every screen. QEMU shows menus stored bottom-up (`notes/SCREENSHOTS.md`). Shooting overlays are drawn into the same layer with bottom-up rectangles (`z7-native-modules/DISPLAY_SETTINGS.md:966`). Playback is not measured. |
| Composite GUI alpha onto opaque black | Raw straight alpha written as is | Easy to add. |
| Live view under the GUI | Not captured | No Z7 module reads display pixels yet. The only lead is the LCD controller (instance 1, `0x20144000`). Native writers `0x10241706` (+0x200 format), `0x10241698`/`0x10243594` (+0x210.. Y and +0x220.. UV, one per bank) and `0x102416CC` (+0x260 bits 8-9, the bank on screen) set it. Formats: `0x300004` is two-plane 4:2:0 (processed live view), `0x300000` is 4:2:2. +0x204 is w\|h<<16 (1024x682 in QEMU) and +0x240/+0x250 are the pitches (1024). All of this is from the QEMU model `z7-qemu/qemu/nikon-z7-lab.c` `z7_lcd_present`; it has never been checked on the camera. Mapping: the 720x480 GUI covers the 1024x682 scanout 1:1 (`DISPLAY_SETTINGS.md:966`). Page-table checks follow `raw_probe.h` (L1 at `0xA2A04000`). |
| Playback: GUI only | n/a | Same here: live view is only read on the shooting screen. |
| BMP + playback JPEG with native DCF numbering | BMP at the card root | **Blocked, see below.** |
| One large allocation, reused | One allocation per shot, freed | Easy to change: allocate once when armed. |
| Native popup "Screenshot saved", never captured | None | No Nikon message-box call is mapped on the Z7. The closest native kind is the HUD text object used by the battery percentage (`battery_percent.c`, owner-tested on camera) and the focal length display (`display_focal_policy.h`). The pool is `W(0xA201E3AC)`, the object comes from `0x103FCF0F`, the label from the registry `0x103FBB5D` (8-bit text, slots 201-214/230-244 are the module's), and the LCD paint list is `0xA201E3B4`. It must run on the GUI task (display after-paint hook). Shooting screen only. |
| One log line per attempt | Status words only | Easy to add. |

## What version 2 does

- **Trigger (a).** Fn1 pressed freezes the screen at once, inside the f10
  input wrapper (`z7_ssn_input` calls `z7_shot_input` first, before any f10
  remap and before Nikon's GUI consumer). AF-ON pressed while Fn1 is held,
  within 5 s, confirms. Releasing Fn1 first, or waiting 5 s, discards. If
  AF-ON is already held when Fn1 goes down, the shot is confirmed at once,
  so "hold both" still works. If the hook is refused (any fingerprint
  differs), the worker falls back to version 1's poll.
  *Choice:* the Fn1 + AF-ON pair is kept, but the freeze moves to the Fn1
  edge. Nothing in the repository shows whether Fn1 closes a Z7 menu. The
  Z 7II's does. Freezing on the Fn1 edge from the input task is correct
  either way, and it also fixes the once-a-second poll.
- **Orientation (b).** `z7_shot_bottom_up[kind]` holds the row order for
  each source: shooting, menu, playback or other, using the f10 page-list
  rule (`0xA181F91C`). The BMP is always written top-down (negative height),
  so the module decides the orientation, not the viewer. All four kinds
  default to bottom-up (QEMU evidence). The log records `kind` and `order`
  so one camera run can settle each kind.
- **Opaque black (b).** Every pixel is `gui*a + background*(1-a)` with alpha
  255. The background is black, or the live image.
- **Live view (c).** Only on the photo shooting screen, on the rear LCD
  (`0xA1821394 & 7 == 1`), not in movie mode, and only for a 720x480 layer.
  The module checks that Nikon's L1 page table maps section 0x201, then
  reads the LCD controller registers. It requires format `0x300004` or
  `0x300000`, sane width, height and pitches, 64-aligned Y and UV, and
  identity-mapped normal-memory spans. It invalidates those lines, then reads
  the bank on screen at nearest-neighbor positions (x*w/720, y*h/480, no
  divides), converted with BT.601 limited range. If the bank changes during
  the copy it reads once more (`lv_retry`). Nothing is written to the
  controller. Any failed check gives the GUI on black, with the reason in
  the log (`lv=mmio|format|geometry|mapping|...`). There is no timeout: the
  copy happens synchronously in the input task.
- **Memory.** When armed, the worker allocates one buffer at the first tick:
  5.2 MB for the largest layer (1280x1024), or 1.38 MB if that fails. It is
  never freed and nothing is allocated in the input task. The header and
  pixels live at base+6 and base+128, so pixel rows are word aligned.
- **Save.** The worker writes `A:\Z7SHnnnn.BMP` at the next free number and
  never overwrites a file. If the shutter is fully pressed it waits (up to
  5 s, then `save_timeout`).
- **Popup (e).** After a save the worker asks for "Screenshot saved", or
  "Screenshot failed" after an error. The GUI after-paint chain
  (`comp_ref.h`) shows it as a native HUD text object (object 1197, label
  slot 240, the battery/focal recipe with the label font
  `B(0xA18237E8+38)`) at 230,226-490,254 for 1.5 s. It shows only on the
  shooting screen on the rear LCD. A request made in a menu, in playback or
  in the EVF is dropped after 3 s. A press while the text is visible is
  refused (`popup_busy`), so the text is never in a screenshot.
- **Log (f).** One line per attempt (including refusals and discards) goes
  into `A:\Z7SLnnnn.LOG`, a new file each power-on and a new one every 16 KB.
  The line holds the source (hook/poll), result, times (`confirm_ms`,
  `copy_ms`, `save_ms`), kind, page count, selected id, size, row order,
  output, movie, every live-view register value read, file number and
  detail. The worker formats and writes it; the input task only fills a
  small ring.

## (d) Playback JPEG with DCF registration: not ported, blocked

The Z 7II reserves a DCF identity with Nikon's card-specific allocator
(operation 2, the same one ordinary photos use). That allocator holds the DCF
mutex and advances native numbering. The Z 7II then writes through the file
object, finalizes and refreshes the metadata. On the Z7 the repository maps
only the back half of that path, by offline twinning
(`notes/JPEG_PRECAPTURE_RESEARCH.md:76-85`): file object by id/path/release
`0x103F7D6D`/`0x103F80CF`/`0x103F7A4D`, metadata invalidate `0x103F815B`,
refresh `0x1035FE93`, rollback `0x1031DCD5`, finalizer `0x1026FADD`. None of
these has run on the camera, because pre-capture never held a frame. **There
is no Z7 equivalent of the allocator that reserves a fresh DCF number without
a capture.** Writing a JPEG into the current DCIM folder under a guessed
number risks a clash with Nikon's next photo or with its DCF database, so it
is not done. Until the allocator is found and checked, version 2 saves only
the exact BMP. Next steps: find the Z7 twin of the Z 7II's operation-2
allocator (its callers sit next to the exposure id reserve `0x1031E397`).
Then adapt `pixel_merge_jpeg.h` (MIT; 4:2:0 only today, 16-bit input) to
8-bit 4:2:2 with a 3x main image, a thumbnail and MPF previews, streaming
into the buffer tail.

## Checks before the camera

See `notes/SCREENSHOTS.md` for the audit results and the camera test steps.
