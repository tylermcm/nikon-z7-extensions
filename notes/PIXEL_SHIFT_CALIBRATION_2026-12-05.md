# Original Z7: copy-stand capture and calibration investigation, Dec 5

The owner reports that the manual-lens candidate captures successfully. Setup:
original Z7 C 3.80 / MA 1.10, fully manual non-CPU 135 mm lens, reproduction/copy
stand, IBIS on. The owner further specifies that the camera points downward,
with its left side east, right side west and top north. These are the owner's
physical orientation descriptions, not a conversion of raw image x/y to compass
directions. With the optical axis downward, gravity is predominantly normal to
the sensor plane; the earlier horizontal-camera gravity explanation must not
be assumed to apply to an in-plane actuator axis here. The camera log identifies lens type/context 0/0 and confirms the
manual-aperture policy was active. This validates sequence capture, not merged
image quality or accurate half-pixel spacing.

Requested groups, identified by original timestamps:

| Group | Files | Exposure | ISO |
| --- | --- | --- | --- |
| Four shots | DZ7_6665–6668 | 2 s | 64 |
| Sixteen shots | DZ7_6669–6684 | 2 s | 64 |

Private originals, hashes, log and analyses are preserved under
`.private/merges/20261205-card/`. No files were written to the card. The owner
selected calibration investigation instead of fallback aligned stacks, so no
TIFF/DNG/NEFX exports were delivered.

## Findings

The portable camera merge core rejected the four-shot group with phase error
21. Its whole-pixel phase classification does not cover all four Bayer phases.
The ordinary raw-plane correlation also rejects the intended grid, but its
subpixel measurements have aliasing bias on this fine PCB subject. A second,
low-frequency phase-slope estimator was therefore used on three separate raw
planes, five image regions and three frequency bands. Fourier-shifted synthetic
controls check sign, full-resolution units and small-shift error below 0.02 px.
The independent bands agree closely (typical regional IQR 0.02–0.05 px).
These are image-registration estimates, not direct physical sensor readings.

Four-shot observed positions (band 0.12, relative to DZ7_6665):

| File | Intended x/y (px) | Measured x/y (px) |
| --- | --- | --- |
| 6665 | 0 / 0 | 0 / 0 |
| 6666 | -1 / 0 | -0.860 / -0.051 |
| 6667 | -1 / +1 | -0.693 / +0.920 |
| 6668 | 0 / +1 | +0.540 / +0.902 |

A command-only affine fit to all sixteen later images leaves horizontal RMS
error 0.281 px. Adding a linear term in the original capture timestamps reduces
horizontal RMS to 0.043 px (vertical 0.029 px). The fitted horizontal drift is
+0.01593 px/s, or +1.109 px over 69.63 s. Vertical drift is -0.080 px over the
same sequence. The fitted scale is approximately 18.3 x-steps/pixel and 17.7
y-steps/pixel, but that is not a validated replacement calibration: drift,
command scale, optical registration bias and possible native VR behaviour are
not independently controlled in this capture.

The sixteen-image sequence's later near-zero x position at command x=10 is
therefore insufficient evidence of an actuator dead zone: command motion and
time-dependent drift can cancel. The earlier four-shot group's final +0.54 px
horizontal offset over about fourteen seconds also suggests changing drift or
settling, rather than a single fixed scale error.

The complete Z7PIX.DAT log reports sixteen unique frames, series complete,
normal state restored, no timeouts/refusals and no pending settings restore.
All sixteen final PRE-release samples show hold state 0x40 with the requested
targets and measured actuator errors within the current 24-count tolerance.
Post-capture samples return to native state 1, which the existing capture path
expects. These sparse reads do not measure sensor position throughout the
2-second exposure and cannot establish whether the support, the body or IBIS
caused the image drift. No mechanical fault is established.

## IBIS requirement versus control captures

The owner reports pixel shift does not operate with IBIS Off and there is no
usual stabiliser-unlock sound. The current module requires active native VR
state `VM_NORMAL` before arming (`pixel_series_test.h`), and a valid native D2
selection before movement (`z7_vm_snapshot` in `vr_move_test.h`). It does not
activate disabled VR itself. This observation is consistent with the current
implementation; sound alone does not establish a fault or mechanical state.

The Off/On experiment below uses **Pixel shift Off for BOTH groups**. These are
ordinary unshifted photographs, not pixel-shift groups with IBIS disabled.
Keep IBIS On when using the current pixel-shift implementation.

## Controlled next capture

Keep the same lens, focus, aperture, stand, lighting, framing, M, FX, 2 s and ISO
64. Turn Pixel shift shooting Off. Use the ordinary interval timer or a remote
to capture sixteen unshifted NEFs about five seconds apart, without touching
the support; allow settling before the sequence. Do one sequence with native
IBIS/VR Off, then an otherwise identical sequence with native IBIS/VR On.
Preserve chronological groups and let the support settle after changing the
setting. Ordinary controls use the camera's native capture path.

Compare drift in both controls with this pixel-shift sequence. Off stable / On
drifting would implicate stabilisation; comparable drift in both would point
toward support/scene/thermal movement; both stable would justify investigating
the custom hold/release path. None of these comparisons alone proves a physical
mechanism. Do not change pixel-shift actuator constants or disable a capture
guard on the basis of the present fit.

The computer raw-plane measurement tool also had an unrelated row-region
variable shadowing bug: after the first colour plane, it reused the list of
measurement rows as the requested image region. This is corrected, with a
regression test covering all four channels and explicit/default image regions.
The original raw NEFs and sensor commands are unchanged.

## Ordinary interval controls returned

The card was read again after the owner captured two native interval sequences.
All 32 NEFs record 2 s, ISO 64, about five seconds between exposure starts:

| Sequence | NEFs | Recorded VR state | Duration | Net x / y shift |
| --- | --- | --- | --- | --- |
| Ordinary, VR Off | DZ7_6685–6700 | Off / Off / In-body, all 16 | 75.01 s | +0.219 / -0.060 px |
| Ordinary, VR On | DZ7_6701–6716 | On / Normal / In-body, all 16 | 75.01 s | +0.245 / -0.085 px |

These MakerNotes confirm the recorded VR setting at every exposure. They do
not provide actuator telemetry between frames or prove continuous activation.
Nikon's [original Z7 interval-timer instructions](https://onlinemanual.nikonimglib.com/z7/en/09_menu_guide_03_30.html)
recommend VR Off on a tripod; they do not establish the actuator's precise
state history for these captures.

The same low-frequency estimator was applied to three separate raw colour
planes in five regions, across three frequency bands. Endpoint x estimates:
Off 0.217–0.228 px; On 0.245–0.246 px. Off's fitted linear drift is 0.00295 px/s,
with horizontal RMS residual 0.0024 px. On's fitted drift is 0.00230 px/s, with
horizontal RMS residual 0.0311 px. The largest adjacent-frame x step is 0.0195
px Off and 0.1284 px On. Thus On has more frame-to-frame variation, but these
controls do not reproduce the earlier approximately 1.1 px pixel-shift drift.

The controls were taken later and sequentially, so they cannot rule out greater
stand/scene settling during the earlier capture. Nor do they reproduce the
custom sensor-hold/native-return transitions of pixel shift. Do not conclude
that ordinary IBIS is the sole cause, or that the custom path is proven faulty.

Hashes, source metadata, measurement code, all regional estimates and summary
statistics are in `.private/merges/20261205-interval-controls/`. No card writes.

## Prepared reference calibration candidate

`--starlight-reference-calibration` inherits the hardware-tried manual-lens
candidate, including its capture guards and restores. It changes only the
position selection to a diagnostic table. Select 16 shots; commands are:

| Frames | Commanded x/y |
| --- | --- |
| 1, 3, 5, 7, 9, 11, 13, 15, 16 | 0 / 0 reference |
| 2 | 20 / 0 |
| 4 | 0 / 18 |
| 6 | 10 / 0 |
| 8 | 0 / 9 |
| 10 | 20 / 18 |
| 12 | 10 / 9 |
| 14 | 20 / 0 repeat |

Each target has reference shots before and after it. Use their actual capture
times to interpolate a local reference and estimate drift separately from the
target displacement. The existing y+36 approach, 7 s initial settle, 0.5 s
frame settle, target confirmation, cancellation and D2 restore remain. Target
and approach magnitudes do not exceed those of the existing 16-shot profile.
The module's release call and exposure settings are unchanged.

These sixteen diagnostic photos do NOT form a pixel-shift merge lattice.
Do not use the in-camera merge or regard their metadata as evidence of a
mergeable group. Four/eight/32 choices in this private candidate also follow
prefixes/repetitions of this table; use exactly 16 for the intended experiment.
The existing manual-lens profile remains the rollback and normal capture build.

Reference candidate offline validation:

- Module 77,612 bytes, SHA-256
  `8b7e1d61f2c14a8b86769f27a7c6a35a12bf865e91dc47cc98d36042a846faad`.
- 173 compiled capture/guard checks and 28 menu-recovery checks passed,
  including exact sixteen held release targets, approach order, cancellation
  after eight exposures, recentring and owned-setting restoration.
- Header, CRC, relocation and memory budget checks pass; two builds identical.
- Current manual-lens profile rebuilds identically to `9773daa6...`.
- Private bundle `.private/install/starlight-reference-calibration-20261205.zip`
  includes rollback. Hardware validation of this diagnostic is pending.

## Reference calibration returned: full and half steps confirmed

The owner returned sixteen new NEFs, DZ7_6717–6732. The module on the card
matches `8b7e1d61...`. The complete capture log confirms the exact sixteen
reference/test targets, all pre-release holds within the current tolerance,
series complete, sixteen unique file keys, and no pending settings restore.
All sixteen NEFs record 2 s, ISO 64 and VR On. No card files were changed.

The measurement method is the same three-plane, five-region, three-band
low-frequency phase-slope estimator. Each test image is compared against a
baseline interpolated in actual exposure-start time between its immediate
zero-command reference neighbours. This assumes baseline drift is locally
smooth over each approximately nine-second bracket. Band agreement and the
repeated x20 target support the result; they are not absolute calibration
uncertainty bounds or proof of the physical drift mechanism.

| Test command | Intended image shift x/y | Locally corrected image shift x/y |
| --- | --- | --- |
| x20/y0, early | -1 / 0 px | -1.034 / -0.001 px |
| x0/y18 | 0 / +1 px | +0.006 / +0.986 px |
| x10/y0 | -0.5 / 0 px | -0.509 / -0.012 px |
| x0/y9 | 0 / +0.5 px | +0.013 / +0.496 px |
| x20/y18 | -1 / +1 px | -1.028 / +0.987 px |
| x10/y9 | -0.5 / +0.5 px | -0.497 / +0.490 px |
| x20/y0, repeat | -1 / 0 px | -1.024 / +0.005 px |

All full/half-step targets are within approximately 0.035 px of the intended
position after local baseline correction. In particular x10/y0 does NOT
collapse to zero, and y9 gives the expected half-pixel move. The earlier
scale+linear-drift estimate of x18.3/y17.7 steps per pixel must not be used as
a replacement calibration; the directly bracketed measurements support the
current x20/y18 full-step and x10/y9 half-step commands.

The zero-command images themselves move from (0,0) to (+0.432,-0.190) px over
69.94 s. Initial horizontal reference drift is +0.130 px in 9.48 s; the final
two identical reference targets differ by +0.018 px in 4.66 s. Drift slows
through the run, consistent with settling, but these observations do not
separate support, scene, native VR transitions or sensor baseline changes.
The ordinary Off control already establishes that some drift exists without
IBIS. A firmware step-scale correction is not supported by this evidence.

Private source copies/hashes, measurements, capture metadata, local-reference
calculations and CSV are in `.private/merges/20261205-reference-calibration/`.
The very first 1/8 s group DZ7_6660–6663 was also inspected as a possible shorter
exposure comparison. It is an essentially featureless dark image; its regional
registration spread is large, so it supplies no reliable displacement control.
Do not interpret its near-zero correlation estimates as evidence of no motion.

## Next ordinary pixel-shift capture

Restore the normal manual-lens module `9773daa6...` before a merge trial. The
reference-calibration module remains diagnostic and must not be used for a
mergeable group. Its bundle's `rollback/Z7APP.BIN` is the normal working module.
No host firmware update is needed.

Keep the copy stand/lens/framing/focus/aperture unchanged. Let the stand settle
before starting. Use the existing longest Pixel shift delay, **10 s** (the menu
does not offer 30/60 s), and begin with a four-shot group. If illumination and
aperture remain the same, **1/8 s at ISO 1000** approximately matches 2 s at ISO
64 while shortening the exposure part of the sequence. IBIS On, native interval
timer Off, M, FX, Pixel shift On (single photo), four shots, interval 0, AE
bracketing Off. One press/release and leave the setup untouched.

This is a way to reduce the drift opportunity, not a proven cure or a guarantee
of pixel-perfect registration. Inspect/measure the new four-shot group before
attempting another sixteen-shot high-resolution merge. No calibration constant,
capture guard or firmware profile was changed after these measurements.

## Wireless-release capture and delivered merges

The owner returned a normal-module wireless-release trial: DZ7_6733–6736
(four shots) and DZ7_6737–6752 (sixteen shots). All NEFs record 2 s, ISO 64,
VR On; the card's active module matches the normal `9773daa6...` build.

The four-shot group now passes the existing portable camera merge core's
alignment/phase checks. The measured positions are approximately (0,0),
(-1.000,-0.040), (-0.950,+0.917), (+0.116,+0.891) px. It was exported through
the existing core to PS_6733.TIF, .DNG and .NEFX at 8256 x 5504.

The sixteen-shot group retains smooth baseline drift relative to its calibrated
commanded order: maximum residual 0.311 px, maximum adjacent residual change
0.182 px. Nearest-grid classification yields only fourteen unique bins. The
computer merger's explicit commanded-phase option keeps the calibrated phase
order while registering with actual measured shifts; see PIXEL_SHIFT_MERGE.md
for assumptions, bounds, tests and interpolation limitations. It was exported
to PS_6737.TIF, .DNG and .NEFX at 16512 x 11008. This is a registered raw-plane
interlace, not a demosaiced-image average or proof of 182 MP resolved detail.

Fourteen synthetic geometry/photometry/export tests pass. Both TIFFs/previews
were inspected, and independent TIFF traversal verifies dimensions, strip
lengths and geometry. EVERY DNG sample was independently compared with the
packed NEFX after conversion to its 14-bit scale. LibRaw fully decodes all four
raw exports at the intended dimensions with correct black/white levels.
NX Studio has not been used to check this new high-resolution NEFX.

All SIX files were copied to the card root, with preflight checks against the
original source captures and active module, no replacements, fsync and SHA-256
readback verification. Total 3,942,963,282 bytes. No originals, settings or
firmware files were changed. Evidence, input/output hashes, measurements,
previews and the card-write report are under `.private/merges/20261205-wireless/`.
The original question of native VR state DURING exposure remains unresolved;
these successful exports do not prove a particular physical drift mechanism.
