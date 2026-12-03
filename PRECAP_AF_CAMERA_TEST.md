# JPEG pre-capture AF-admission candidate: camera trial

Independent original-Z7 C 3.80 experiment, December 1, 2026. Owner authorized
staging in chat: "stage it and tell me exactly what to do". This authorizes an
SD module swap and a bounded camera trial, not a camera firmware update.

## Exact candidate and installation

- Build: `.private/builds/20261201-precap-af-03`, profile `--precap-af`, now `--precap-admission`.
- `Z7APP.BIN`: 66,376 bytes, SHA256
  `b6283c2c8654d061af9009c50f1f8d187561b7a968a4c3aeb7ac5b7309f805dc`.
- Version page: **Module CD080468**, Nikon C 3.80. Pre-capture starts Off.
- No wide-area AF prototype. No host or updater image is installed.
- Same identified Sony QD-G120F card, E:, current active module exact
  `ef82b1092b5f94ee5ce816be05123505d08d8c6d87fc4918876990322a2e2dcd`.
- Preserve that module as `Z7APP.LCD-PRECAP-06.disabled`. Preserve the existing
  `Z7PCAP.DAT` and `Z7PRE.DAT` under `*-BEFORE-AF.DAT` names, with laptop
  backups. Keep all settings, photographs and prior disabled modules.
- Working everyday fallback already on card:
  `Z7APP.LCD-EVERYDAY-8DCE.disabled`, SHA256
  `8dcee0e026017de282288635ef92ea4bf544caa81863125c6c68f0ff995d611a`.
- Guarded scripts: `.private/stage-lcd-precap-af-01.py` and
  `.private/restore-after-lcd-precap-af-01.py`. Freeze candidate, assessment,
  tests and script digests in `.private/review/20261201-precap-af-01/`.
  Back up root files, verify card identity before/after, compare the complete
  file metadata inventory and full readback, then safely eject.

## Why a trial is useful, and its limits

The last log showed eight 16 MB slots but all seven capture requests returned
0x1C. The actual failing predicate is unknown. This build uses a guarded RAM
copy of Nikon's capture entry and bypasses only AF mask 1 during the module's
owned half-press request. Four other busy gates remain native. New v5 logs
record all five predicate snapshots plus the actual AF-mask observation.

Exact candidate: reproducible build; 178 scoped capture checks (125 new AF
checks); 138 repository tests; four frozen profiles and old pre-capture remain
byte-identical. Entry instructions execute with supplied services in the AF
audit. These checks do not prove physical AF/capture concurrency, executable
cache publication, pool writes, burst throughput, stop behavior or recovery.
This profile executes modified Nikon code in module RAM for the first time;
a freeze, lost unsaved frames, or abnormal capture/card behavior remains possible.
No new menu code: visual/QEMU and full pixel/merge audits were not repeated.
See JPEG_PRECAPTURE_RESEARCH.md and evidence/20261201-precap-af-candidate.json.

## One bounded trial

1. With camera off, insert the ejected card. Use a charged battery and only
   this card. Start normally; if startup/menu response is abnormal, stop.
2. Confirm Display settings > Extras > Version reads **Module CD080468**.
   Do not use the Firmware update command.
3. Set photo mode, **Silent photography On**, **Continuous H (extended)**,
   **JPEG normal, size L**, no RAW, and **Pixel shift shooting Off**.
   Use the same focus/AF settings as the refused run; do not switch to MF to
   hide the suspected AF gate. Choose a stationary, well-lit subject.
4. Display settings > Extras > JPEG pre-capture: **0.5**. It must show `0.5`,
   not `Mem!` or `JPG!`. Exit the menus to live view.
5. Half-press and hold about **2 seconds**, then press fully for about
   **1 second**, then release completely. Do this **once**.
6. Wait **15 seconds** in live view without another shutter press. Do not
   test half-press-only cancellation in this first run.
7. If responsive, set JPEG pre-capture **Off**, exit menus, wait another
   **5 seconds**, and inspect playback. Lack of immediate playback does not
   prove the pre-frames are absent: this prototype uses plain file writes.
8. Power off and wait for the card-access lamp to go out before removing the
   card. Bring it back without another power-on, which can overwrite logs.

Expected if it works: silent capture begins during half-press; full press
saves approximately the previous 0.5 seconds plus subsequent frames. Capture
must stop after release. Report responsiveness, half-press activity, visible
frame count and any error; retain the card/logs even if it appears not to work.

## Stop and restore

If capture continues after release, or a menu error appears, do not repeat the
trial. If responsive, set pre-capture Off and let card activity finish. If
unresponsive, release the shutter, try power Off, allow at least 15 seconds
for activity to settle, and remove the battery only if it remains stuck.
Do not remove a powered card or deliberately repeat a freeze to obtain a log.

With power removed, booting without this card excludes this SD module. On the
laptop the guarded restore script first saves new logs, parks this candidate,
and restores the exact everyday 8dcee0e0 module. Verify readback and safely eject
before reinserting. The fallback has prior owner-confirmed camera behavior;
recovery from this new candidate's failure has not been physically demonstrated.
This is a concrete recovery plan, not a guarantee against hardware/card failure.
