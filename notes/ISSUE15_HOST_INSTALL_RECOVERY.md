# Z7 API72 zebra host: installation candidate and recovery

**Prepared offline only. NOT CLEARED FOR INSTALLATION. Do not flash this candidate
until the exclusive-store blocker below is resolved.** No card, E: drive, camera,
firmware update, push, PR or issue comment was accessed/performed.

Original Nikon Z7, C 3.80 only. Independent modified work, not a Nikon release.
Private bundle: `.private/install-candidates/issue15-api72-02/` in this worktree.

## Exact artifacts

| Bundle-relative file | SHA-256 |
| --- | --- |
| `01-host-only/EG161080.BIN` | `ee34865433ab39f72e86b32f70f9d5f6d9bc35ffdecd0abca56361855c0828ae` |
| `02-runtime/Z7APP.BIN` | `d9fd5bceb5cfb7a8918784f0dea2c6ad3f5a599b7ba72c5cd22880c6e110b6a2` |
| `rollback-host/EG161080.BIN` | `f479950ea8188f1de337719bda34dc3765f397c97d79759349ec21566d58f140` |
| `rollback-module/Z7APP.BIN` | `8676d00b9b48ded5509702edfc624d4d7c542b07603cc112dd8b8eaff350e357` |

The candidate MAIN hash is `f5dbf67170a548d9c24156d7a04256edd55a3cc60edec7ea241e8f9d79644c77`.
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
The exact last-staged diagnostic `4002c06d...` also reached loaded/callbacks
committed on API72 in assisted QEMU. Its longer live-view probe was stopped after
that checkpoint; this establishes admission, not a completed boot/menu test.

The new host preserves all 14 API44 patch sites and their stock guards, all
legacy display bridges, and the first 44 API bytes. It adds highlight source/
consumer, parameter, primary/cached permission, ownership and native warning
transaction hooks: API72, 336-byte state, 384-byte aligned reservation. The old
worker guard remains task-owned. API44 hardening/retry experiments and the
diagnostic boot-trace overlay are not silently added. All bridges needed by the
saved combined module remain present. That exact old module boots/loads on the
new host in assisted QEMU. The new module loads on API72 and rejects API44 with
status 7 before callback publication; using it with the previous host is unsupported.

The full module includes f2 AF-area roles, screenshot v2/playback JPEG, a16
tracking, d18 composition reference, splash, all existing combined flags, the
Small/Clr histogram and d19/d20 zebras. Its merged source preserves the component
MIT notices. Zebra text uses slots 219–224, separate from composition reference
212–214 and f2 roles 215–216; d18 precedes d19/d20. Optional assets/markers and
existing preferences are not fabricated or pre-enabled in this package.

## Conditional installation sequence — held, not authorized/executed here

1. **Do not perform these steps with the current blocked candidate.** Once fixed,
   rebuild/review exact hashes and obtain separate owner authorization. Confirm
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
- **Blocking safety finding:** the API72 lane uses strong exclusive-store retry
  at host state `0xA9700134`. Supplying continuous STREX failure reproduced 801
  failures without return in 4,096 instructions. This resembles the earlier
  uncached worker-guard failure mechanism; physical behavior of this new lane
  has not been measured. It is an installation blocker, not a passed safety test.
  The resident gate hook can run without a zebra module, so removing the card
  cannot be assumed to recover a faulty host.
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
