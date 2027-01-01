# A new module host with no lock instructions, camera-verified

**December 13, 2026. Source update; no firmware or module binary is
distributed.** Read the [risk notice](../RISK_NOTICE.md) before trying anything.

**This host is not for installing.** Its review notes still say "do not flash", and
the zebra stripes do not appear yet. To put the features on a camera, follow
[INSTALL.md](../INSTALL.md), which uses the earlier display host.

*Camera status: the new module host is flashed on the owner's original Z7
(C 3.80) and boots and runs normally on its own. With the zebra module loaded,
nothing freezes, but **zebra stripes do not appear yet**. That is being
diagnosed. See [Limits](#limits).*

## What changed

The module host is the small patch to the body firmware that loads `Z7APP.BIN`
from the card. This release brings a new host built for zebra stripes
(d19/d20, ported from
[JKWTCN's z7ii-extensions](https://github.com/JKWTCN/z7ii-extensions) v0.35.0,
MIT; see [tylermcm/nikon-z7-extensions#15](https://github.com/tylermcm/nikon-z7-extensions/issues/15)).

- **No exclusive (lock) instructions.** On November 22 a single LDREX/CLREX
  on the host's uncached work area froze a real camera
  ([review](WORKER_GUARD_FAILURE_REVIEW.md)). Two earlier zebra host
  candidates still used them and were never flashed. The new host and loader
  contain no LDREX, STREX, CLREX or SWP at all. Coordination between Nikon's
  tasks now uses plain loads and stores with barriers, and nothing ever waits.
- **Nikon's own code stays untouched.** The warning gate, permission stores
  and completion code are byte-identical to stock.
- **Boots like the previous host when idle.** With no card, no module or
  zebras off, the loader's traffic to the host work area matches the previous
  (API44) host exactly. The startup reservation is the same 256 bytes.
- **Every patched branch is checked.** The host builder now decodes every
  branch and PC-literal jump it assembles and refuses to build if one lands
  anywhere but its intended target. This applies to every host profile. It
  was added after a review found that an earlier candidate's assembler had
  silently wrapped an out-of-range branch.
  A Unicorn audit also runs Nikon's code from each patched call site through
  the bridge and back.
- **Module compatibility.** Existing API44 modules still load. The older
  unsafe zebra module is refused.

## How it was checked

- **On the camera (owner's Z7, C 3.80):**
  - The host alone boots normally.
  - Live view works on the monitor and in the viewfinder.
  - Menus, shooting, removing and reinserting the card, and power-off all
    work.
  - With the combined zebra module: no freeze, and the other features load.
- **Two independent reviews** were run before flashing. The first found the
  out-of-range branch, which was then fixed. The second was a go, on the
  condition of a host-only boot first.
- **Offline checks:**
  - 99 loader, 316 display, 55 worker and 90 zebra compiled-code checks
  - 306 unit tests
  - QEMU boots of the host alone, the combined module and the menus
- **Builds are byte-identical** on every run. The full review is in
  [ISSUE15_EXCLUSIVE_FREE_REVIEW.md](ISSUE15_EXCLUSIVE_FREE_REVIEW.md), and
  the install and recovery notes are in
  [ISSUE15_HOST_INSTALL_RECOVERY.md](ISSUE15_HOST_INSTALL_RECOVERY.md).

```
python tools/build_z7_module_host.py --display-hooks --serial-zebra-hooks --output NEW_HOST_DIR
python tools/build_z7_lcd_volatile.py --photo-zebras --output NEW_MODULE_DIR
```

From the official C 3.80 update, the host is EG161080.BIN SHA-256
`31eaaae3acbfb39d7e8a084324c52d71d469e9c2b291d8106fd8490c5354ebf6`, and the
module is `a70f79f5522b11cb76237072895cec143c0b7a5d932e04172b62c50fa0c68904`.

## Limits

- **No zebra stripes on the camera yet.** The settings change and nothing
  freezes, but no stripes are drawn. A diagnostic module is being built to
  find out where the path stops. QEMU cannot draw Nikon's zebra layer, so this
  can only be checked on the camera.
- **Still unproven:**
  - whether only one Nikon task runs the hooked source loop;
  - cache ordering of the coordination words on real hardware;
  - recovery by reflashing after a host that fails to boot.
- **Flashing a modified host can brick a camera.** No emergency recovery is
  verified.

## Also in this release

These were built and checked offline. Each note gives its own camera status.

- On-camera screenshots v2 with native JPEG playback copies:
  [Z7_SCREENSHOTS_V2.md](Z7_SCREENSHOTS_V2.md)
- Rear-monitor start-up splash with clip and sound: [SPLASH.md](SPLASH.md)
- f2 AF-area mode role: [F2_AF_AREA_ROLES.md](F2_AF_AREA_ROLES.md)
- Compact transparent photo histogram: [ISSUE15_DISPLAY.md](ISSUE15_DISPLAY.md)
- Top display research only, with nothing flashed:
  [SHOULDER_FLASH_ASSESSMENT.md](SHOULDER_FLASH_ASSESSMENT.md)
