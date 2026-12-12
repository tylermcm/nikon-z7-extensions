# Nikon Z7 C 3.80: combined camera test 01

Independent original-Z7 work. One `--wonderlantern` module contains f2
AF-area mode roles, screenshot v2 with playback JPEG, a16, d18 and the
existing combined features. The startup splash is still a separate profile.
This checklist records planned owner tests; none has been performed here.

| Artifact | Value |
| --- | --- |
| Branch | `claude/z7-test-combined-01` |
| Starting f2 commit | `3445bce`, including main `22930b0` |
| Screenshot branch merged | `claude/z7-screenshots-jpeg`, `a164759` |
| Build command | `python tools/build_z7_lcd_volatile.py --wonderlantern --output .private/builds/combined-final` |
| File | `Z7APP.BIN`, 172,184 bytes |
| SHA-256 | `8676d00b9b48ded5509702edfc624d4d7c542b07603cc112dd8b8eaff350e357` |
| Private delivery | `C:/Users/Tyler/Documents/WonderLanternZ7/.private/builds/20261211-z7-combined-01/` |

## Preparation and rollback assessment

This is a card-module candidate for the owner's existing compatible Z7
C 3.80 module host. It contains no firmware update container. No camera/card
was accessed, no firmware was flashed, and no push was made. Emulator
results do not establish physical host acceptance or recovery. The only
rollback assessed here is replacing this card module with the owner's
saved working module; recovery from a firmware/host failure is unverified.
Do not run a Nikon firmware update with `Z7APP.BIN` present.

For a future owner-approved module swap, with camera off and card activity
finished, preserve the working `Z7APP.BIN`, its SHA-256 and existing settings
files on the PC. Preserve every photo. Copy this candidate only after those
backups exist and verify the card copy's full hash against the table above.
Do not format the card or change firmware. If a new failure occurs, stop,
record the exact step, and do not repeat it merely to obtain a log. After
power-off and completed card activity, restore the saved working module
and settings on the PC and verify their hashes before another boot.

- [ ] Confirm body is original Z7, firmware C 3.80 and the compatible host
      was already installed. Record lens, focus mode and starting settings.
- [ ] Begin without `Z7SHOT.ON`. Confirm ordinary menu, playback and Fn1/
      AF-ON actions work and no screenshot is attempted.
- [ ] With power off, add an empty `Z7SHOT.ON` at the card root for the
      screenshot tests. Opt-in is checked at startup; reboot after changing
      the file. Do not create `Z7RVB.RUN` for this test.

## Steps: screenshots

Use the rear monitor first. Keep Fn1 held while pressing AF-ON. Release
both after confirmation, wait for card activity to finish, and leave time
for the worker to save. Fn1 freezes a copy of the screen before Nikon's
menu handling; it does not stop the GUI or consume either control.

- [ ] **Menu:** open Photo shooting or Custom Settings, press Fn1, then
      AF-ON while Fn1 remains held. Record whether Nikon closes the menu.
      The BMP must show the menu as it was on the Fn1 edge, upright.
- [ ] **Cancel:** press Fn1 in a menu and release without AF-ON. No BMP/JPEG
      should be saved; the attempt log should report `fn_released`.
- [ ] **Live view:** frame something colorful on the photo shooting screen,
      then Fn1 followed by AF-ON. The BMP should contain the live image
      below the GUI, upright, with opaque output rather than black gaps.
- [ ] **Playback screenshot:** display an existing photograph, then use the
      chord. The current implementation captures playback overlays on black,
      without the displayed photograph. Check orientation and overlay text.
- [ ] **Playback JPEG:** each successful BMP should also have a newly
      allocated Nikon-named JPEG in DCIM. Check immediate playback listing,
      thumbnail, full view and zoom; confirm 2160x1440 for a 720x480 source,
      correct colors/orientation and the same frozen content as the BMP.
      Existing photos must remain unchanged. Record the actual JPEG path.
- [ ] **Popup:** on the shooting screen, expect native `Screenshot saved`
      text for about 1.5 s after BMP success. It must disappear normally.
      An immediate press during the popup or its 300 ms hold-off must not
      capture the text. Retry after it clears. BMP success does not by
      itself establish JPEG success; inspect playback and the log too.
- [ ] **Log:** retain `Z7SL*.LOG`. Match attempts to BMPs/JPEGs and check
      `kind`, `order`, `copy_ms`, `lv`, `jpeg`, `jpeg_id`, `jpeg_detail`,
      `jpeg_bytes`, `jpeg_notice`. `jpeg=1` means saved, reparsed and native
      notice replayed. Report any other code; keep the BMP as reference.
- [ ] Record observed copy/save delay and any missed press. Optional EVF
      screenshot: expect overlays on black; large layers/fallback workspace
      may produce BMP only. Report this separately from the LCD result.

## Steps: f2 AF-area mode roles

Use Custom Settings > f2 Custom control assignment. On each control below,
choose the added **AF-area mode** row immediately before None, then choose
Wide-area (L). Verify the overview icon/name and selected role on re-entry.
Start with Single-point AF on the photo shooting screen and f9 OFF. A fresh
press must select Wide-area (L), holding must retain it, and release must
restore Single-point. Try an ordinary short press and a long hold. Record
missed short presses or delayed restoration; runtime uses GUI polling.

| Verified original-Z7 control binding | Role page | Press / hold / release | Short press / notes |
| --- | --- | --- | --- |
| Fn1 | 0x162 | [ ] / [ ] / [ ] | |
| Fn2 | 0x165 | [ ] / [ ] / [ ] | |
| AF-ON | 0x168 | [ ] / [ ] / [ ] | |
| Sub-selector center | 0x16C | [ ] / [ ] / [ ] | |
| Movie record button, in photo mode | 0x16E | [ ] / [ ] / [ ] | |

These five bindings are verified offline, not physically verified by this
combined build. Lens controls and multi-selector center are outside scope.
**AF-area mode + AF-ON remains deferred and must not appear as an enabled
role.** The AF-area-only role is assigned over Nikon's None value; it does
not promise to start AF. Use the normal shutter AF path when checking focus.

- [ ] Fn1: exercise all six area choices. AF-S must decline Dynamic-area;
      AF-C must decline Pinpoint; manual focus must not activate the role.
- [ ] Select a different area elsewhere during a hold; release must retain
      that external change. Check menu, playback and movie transitions do
      not leave a temporary mode stuck. Return to photo shooting and retry
      only after the previous hold has ended.
- [ ] Assign roles to two controls and check overlapping holds restore
      cleanly without one hold replacing another's saved starting mode.
- [ ] **Shared input:** leave `Z7SHOT.ON` present. With Fn1 assigned a role,
      test Fn1 alone, then Fn1 + AF-ON. Area changes/restoration must still
      work while the frozen screenshot remains the image from the Fn1 edge.
      Repeat with AF-ON assigned a role. Neither feature may suppress the
      other; record capture delay and missed presses.
- [ ] **f9 precedence:** with AF-ON assigned an f2 role, f9 must stand aside.
      Clear that f2 role, set native AF-ON and verify f9 AF-C/Center point
      hold/release behavior returns. Turn f9 OFF afterward.
- [ ] **f10:** turn navigation ON, navigate menus and playback with the
      sub-selector/center, and repeat a menu screenshot. Shooting-screen
      sub-selector-center f2 operation must still work. Turn f10 OFF.
- [ ] Choose None or another native role and confirm f2 module behavior
      stops. Save a role, power-cycle/sleep-wake and verify persistence in
      `Z7AFR.DAT`. After backing up preferences, Reset custom settings must
      clear the module roles too. Verify d18's label remains correct after
      visiting f2, and f2's label after visiting d18.

## Quick regression of main combined features

Enable one feature at a time, then return it to the starting value. These
are brief camera smoke tests, not new capture/probe campaigns.

- [ ] Normal shutter AF, a still exposure, playback, menus, DISP and
      power-off still work; no stuck button state or unexpected capture.
- [ ] d9 Starlight view; a14 Trap focus in MF (single frame); a15 Wide-area
      AF detection; a16 Subject tracking in photo AF-C Auto-area.
- [ ] d13 focal length display; d14 horizon style; d15 histogram size;
      d16 battery percentage; d17 Display 1-5/DISP; grid selection including
      2x2 and existing low-battery behavior if naturally observable.
- [ ] d18 Composition reference OFF/25%/50%/75% with an existing prepared
      `Z7REF1.RFG`; turning it OFF removes the overlay. Note missing input
      rather than substituting a different file.
- [ ] f8 Auto ISO double-press and ordinary single ISO press; f9 and f10
      checks above; Setup > Shutter sound volume/type with an existing sound.
- [ ] Existing upside-down still orientation/playback option, then restore.
- [ ] Pixel shift menu and count/merge options still appear. If included
      in the owner's normal regression, use one familiar 4-shot group and
      existing merge output; ensure f2 activation is blocked during it.
- [ ] RAW movie row remains OFF by default and ordinary movie recording
      works. The experimental RAW recorder, long pixel series and JPEG
      pre-capture are outside this brief regression; no diagnostic trigger
      files or firmware probes are required.

## Evidence to return

For every item, record pass/fail/not run and the exact control/settings.
Keep all BMPs, new DCIM JPEGs, screenshot logs and `Z7AFR.DAT` private.
Include the module SHA-256, lens, delays, missing popup or missing JPEG,
missed short presses, errors, freezes and the last successful step. Do not
post firmware, binaries, dumps, keys or camera screenshots publicly.

## Offline validation scope

The builder compiles/packs twice reproducibly. The final packet equals the
audited `combined-01` packet byte for byte. Screenshot fast audit: **66/66**;
f9 audit: **149/149**, including 54 stock fingerprints; final f2 audit:
**18/18** compiled ARM tests, including unarmed input forwarding and active
screenshot confirmation preserving both Fn1 and AF-ON f2 press/release.
Root unit suite: **313 tests, OK, 22 skipped** before adding those two
integration tests; the full f2 suite including them then passed separately.
Services/switch words are supplied in ARM tests. Screenshot fast mode skips
the installed loader and three expensive live-view cases. No full capture,
pixel or display gate suites were run. QEMU results are recorded below.

Assisted QEMU loaded the exact packet using independently validated display
host MAIN SHA-256
`24b2074559ca6089432011d98a72193f81e112c2621aee2aa0ed1359febfa7ce`.
The f2 role-page capture verifies its added row plus distinct f2/d18 labels.
The final menu freeze matches all 345,600 pixels with zero channel difference.
The freeze fixture supplies opt-in state and scratch storage, with the
native input wrapper and packet's actual copy code. Earlier probes paused
mid-copy (`SHOT_COPYING`), so their incomplete-buffer checks failed; the
final bounded-wait probe passes without a module change. All reports remain
private. No QEMU popup/storage or physical key-timing claim is made.
The packet budget check passes at 1,871,660 bytes image plus BSS; this is
an offline format/limit check, not camera acceptance.

Private build/audit logs, JSON reports and QEMU harness/frames accompany
the delivery. Graphify was refreshed locally; generated graphs stay ignored.
Existing per-component licenses are preserved; no GPL code was added.
