STATUS: NO-GO - HELD - DO NOT FLASH

The 5400c20 package below and review-01 at 2d229c7 are rejected. Review-01
contains wrapped out-of-range BLs that can crash the native event loop even
without a card/module. Review-02 is a separate REVIEW PENDING - DO NOT FLASH
bundle; see ISSUE15_EXCLUSIVE_FREE_REVIEW.md.

The 5400c20 package below is rejected. Its first exclusive access to uncached
A97 workspace can freeze the camera; retry caps do not address that failure.
The earlier conditional install verdict is withdrawn. All remaining sections
are historical records, not current instructions or approval.

See [the exclusive-free review redesign](ISSUE15_EXCLUSIVE_FREE_REVIEW.md),
which is REVIEW PENDING - DO NOT FLASH and uses a new private folder.

---

# Z7 API72 zebra host: installation candidate and recovery

**Conditional install candidate for a separately authorized, controlled camera
trial. The exclusive-store retry blocker is fixed; physical installation safety
is not established and no flashing is authorized or performed here.** No card, E: drive, camera,
firmware update, push, PR or issue comment was accessed/performed.

Original Nikon Z7, C 3.80 only. Independent modified work, not a Nikon release.
Private bundle: `.private/install-candidates/issue15-api72-bounded-01/` in this worktree.

## Exact artifacts

| Bundle-relative file | SHA-256 |
| --- | --- |
| `01-host-only/EG161080.BIN` | `779f2b90e2cb7f077763055693522ae443a093e2d40a7dfb4f703eb34538b98e` |
| `02-runtime/Z7APP.BIN` | `6a9a8884aa67d1f7938fbcdfe63773862d549e77a2d4556f2252fd584ac57a3c` |
| `rollback-host/EG161080.BIN` | `f479950ea8188f1de337719bda34dc3765f397c97d79759349ec21566d58f140` |
| `rollback-module/Z7APP.BIN` | `8676d00b9b48ded5509702edfc624d4d7c542b07603cc112dd8b8eaff350e357` |

The candidate MAIN hash is `398104e07795179ed69a7af34f385e77bdc96d1eb20549e77457c13d45ddd06e`.
The bundle also preserves extracted stock EG and the untouched official
`stock-official/Z_7_0380.bin`, SHA-256
`07cf19513ada5b770caec4cfc3531a6734c48aede28dcec037f0f8374ef441a2`.
`manifest.json` and `SHA256SUMS.txt` enumerate exact sizes and every bundled file.
Host and module each have independent byte-identical builds; packaging rebuilds
the host once more and verifies native filename/header/capacity checks and CRCs.

## Current host, compatibility and contents

The last owner-confirmed installed host in `HANDOFF.md` and
`WORKER_GUARD_HOST_ASSESSMENT.md` is API44, EG `f479950e...`, MAIN `24b20745...`.
The later saved 2026-12-10 records show a diagnostic boot-trace host `4579f962...`
was staged, plus an installed-host sanity check and subsequent module-only
staging. They do not establish a later completed flash. There is no physical
installed-image readback; these are saved records, not a fresh camera inspection.

The latest saved full combined module is the December 11 candidate `8676d00b...`
from `claude/z7-test-combined-01` (`3fc01fd`). Its checklist says it was not yet
camera-tested/staged. The last main-checkout staging receipt is a December 10
ASPEC diagnostic, not proof that the combined candidate is active on a card now.
This assessment identifies these separately rather than inventing current card state.
The exact saved combined `8676d00b...`, last-staged diagnostic `4002c06d...`
and new combined module all initialize with status 8 on the rebuilt API72 host
in the compiled-code fixture. These are load checks, not camera boot proofs.

The new host preserves all 14 API44 patch sites and their stock guards, all
legacy display bridges, and the first 44 API bytes. It adds highlight source/
consumer, parameter, primary/cached permission, ownership and native warning
transaction hooks: API72, 336-byte state, 384-byte aligned reservation. The old
worker guard remains task-owned. API44 hardening/retry experiments and the
diagnostic boot-trace overlay are not silently added. All bridges needed by the
saved combined module remain present. That exact old module initialized on the new host in the compiled-code fixture;
the prior host also completed its assisted QEMU load check. The new module loads on API72 and rejects API44 with
status 7 before callback publication; using it with the previous host is unsupported.

The full module includes f2 AF-area roles, screenshot v2/playback JPEG, a16
tracking, d18 composition reference, splash, all existing combined flags, the
Small/Clr histogram and d19/d20 zebras. Its merged source preserves the component
MIT notices. Zebra text uses slots 219–224, separate from composition reference
212–214 and f2 roles 215–216; d18 precedes d19/d20. Optional assets/markers and
existing preferences are not fabricated or pre-enabled in this package.

## Bounded synchronization change and verification

This supersedes `da37ebf` and its blocked `ee348654...` host. Do not mix that
host/module package with this one. The API72 ABI, 336-byte state, 384-byte
reservation and all 14 API44 bridge sites remain unchanged.

| Site family | Bound and failure behavior |
| --- | --- |
| Host lane entry/release, ordinary and terminal generations | Three weak CAS attempts per transition; no foreign token overwrite. Failed API72 release parks host hooks; later native calls bypass the stale lane. |
| Host activation and failure cleanup | Three weak CAS attempts; a fault marker cannot be overwritten by late activation or cleanup. |
| Source, owned consumer, foreign parameter, primary and cached permission callback guards | Three weak CAS attempts; native input/permission is retained, or an unclaimable owned packet remains resident and suppressed. |
| GUI epoch, parameter lease, frame-origin publication | Three weak CAS attempts; abandon publication and let the existing caller park/retain the previous coherent record. Snapshot readers already have a three-pass bound. |
| Request submit, consume and cancel | Three weak CAS attempts; no enqueue on failed claim and no unsafe buffer reuse. A missing completion stays resident; each worker visit returns immediately. |
| Cache observation helpers (not enabled in API72) | Three outer attempts, each at most three weak CAS attempts; at most nine per counter, then halt observation. End has at most eighteen across its two counters. |

The same persistent-STREX-failure reproducer still fails on the old host (801
failures in 4,096 instructions). The new gate returns native fallback in 348
instructions after nine injected failures. The expanded gate covers ordinary/
terminal release failure, never-released roles, missing completion, activation
failure, native-copy/ack fallback and actual full-module frame publication.
The host does not contain a wait for a foreign owner to release; its only
intentional forever loop is the resident worker's existing sleep/tick lifecycle.
No new busy wait or forced timeout release was introduced.

Final fast checks: 35 atomic fault checks; 99 loader, 316 display (2,114 native
scalar reads per image), 55 worker, 22 API72 registration/lifetime, 42 native
transaction and 81 zebra checks. Unit suite: 297 tests, 23 skipped, no failures.
Host-only QEMU: seven checks. Full combined QEMU menu: 22 checks, 13 frames;
no native warning-plane raster is emulated. Structured results and exact input
hashes are included in the private bundle. Both final host builds and both full
module builds are byte-identical; packaging independently rebuilds the host.
Private QEMU menu frames are in
`.private/bounded-final-audits/menu-qemu/qemu/`, including `photo-highlights-1.png`.
The host-only menu frame is `.private/bounded-final-audits/host-only-qemu/menu.png`.

## Conditional installation sequence — held, not authorized/executed here

1. **Obtain separate owner authorization before any card access or installation.**
   Review these exact hashes and the remaining exclusive-load risk below. Confirm
   original Z7/C 3.80, normal no-card operation and a fully charged battery.
2. Preserve the current working module, all settings, assets and photos on the
   PC with hashes. Use an owner-approved clean/spare card root, as for previous
   host updates. Do not delete photographs to make it clean. For the host-update
   phase, the **only root file is `EG161080.BIN` from `01-host-only/`**. No
   `Z7APP.BIN`, other BIN, firmware folder, test marker or optional asset. This
   is the raw EG update style used previously, not a renamed encrypted container.
3. Through Setup > Firmware version > Update, expect the normal native update
   workflow. The firmware remains C 3.80; an API72 label is not promised on that
   screen. Exact same-version acceptance is unverified. If Update is absent or
   any error appears, stop; do not bypass version/model checks. Never interrupt
   erase/programming or remove the battery/card while an update is in progress.
4. Only after a completed-update message, follow the camera's power-off instruction.
   Check a no-card cold boot, MENU, touch and normal power-off. Then remove the
   update file on the PC before any module boot. No module/update co-presence.
5. The first runtime card contains **only `02-runtime/Z7APP.BIN`** at its root,
   hash-verified. This starts without old opt-in files/assets/settings. Expect
   native-looking shooting, d15 Full/Small/Clr, d18 Composition reference,
   d19 Photo highlights OFF/1/2 and d20 Highlight threshold 248. F2 roles and
   screenshot JPEG support remain available. Without `Z7SHOT.ON` screenshots
   are inert; without splash/reference assets those overlays remain absent.
   Reintroduce saved preferences/assets only under a separately reviewed test.

## Recovery and material risks

- **Module fallback:** after safe power-off/card activity completion, remove the
  module/card and try a normal no-module boot. If the host works, restore the
  saved old module by hash. The bundle's `8676d00b...` is a compatibility reference,
  not a claim that it is the owner's last hardware-proven working module.
- **Host rollback:** only if normal boot and the updater still work, use a clean
  card root containing only `rollback-host/EG161080.BIN`. No module. This restores
  the preserved API44 host through the normal menu, subject to acceptance.
- **Stock path:** the untouched official C 3.80 update is preserved at the path
  above for Nikon's normal procedure. `stock-eg/EG161080.BIN` is the original EG
  component as a separately checked raw-EG fallback input. Never place multiple
  update variants together. Same-version stock/rollback acceptance is not guaranteed.
- **Retry blocker fixed:** `bounded_atomic.h` limits every zebra-path compare/
  exchange to three weak attempts. Gate admission has three attempts (at most
  nine STREX failures); foreign parameter admission has three attempts and at
  most two one-millisecond delays. On exhaustion the host parks owned warning
  processing until cold initialization and delegates native traffic. It does
  not steal foreign tokens, reset a live lane or reuse queued request storage.
- **Exclusive-load hardware risk remains:** an earlier owner diagnostic stalled
  at an exclusive-load sequence in this uncached host-state region. The exact
  instruction/mapping cause was not established. A retry cap bounds failed
  STREX results; it cannot bound a single LDREX that stalls or faults, an OS
  call that never returns, or a hardware/cache fault. This is still a material
  reason for caution about flashing. The package is an offline controlled-test
  candidate, not hardware clearance or a claim of recovery.
- Parking deliberately stops further zebra overrides and lets native execution
  proceed. Existing owned parameters/plane state may remain until a normal
  native update or reboot. An already executing native operation is not
  forcibly cancelled; native synchronization/scheduling still applies.
- Three admission attempts can park zebras during ordinary scheduling
  contention. There is no menu fault indicator; changing Off/On does not clear
  a host fault. A cold boot is required. If this happens before registration,
  the new full module can refuse initialization while the host delegates native
  behavior. The physical frequency of this fallback has not been measured.
- No unbootable-camera recovery, physical flash readback, debugger/programmer
  rescue or rollback from a broken host is verified. If the updater/no-card boot
  is unavailable, stop software trials. Battery removal is not an update recovery
  procedure. A failed flash or resident-host bug can require paid service or brick
  the camera. Missing modules do not remove code already flashed into firmware.

Software checks cover loader, worker, legacy display bridges, API72 registration,
zebra instructions, f2 roles, screenshot/JPEG and assisted boot/menu behavior.
QEMU does not rasterize the warning plane and the zebra feature remains guarded/
parked there. Physical qualification/visible zebras, all-feature interaction,
capture/movie load, real card behavior, update acceptance and recovery remain open.
