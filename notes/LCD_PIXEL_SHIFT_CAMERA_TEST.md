# Pixel shift shooting: camera test candidate

Status: **seventh build `d7efbd21` works on the camera.** Verified there: the
full-press trigger, 4, 8 and 16 shots, AE bracketing, new folder, OK (J)
cancel, and the temporary setup and restore. Still open: the Photo shooting
row label is blank on the camera, and 32 shots has not been run there. Earlier builds:
`ede43437` stopped before moving or firing, `8e1da6c8` froze the camera after
the shutter press, `13e0ce7d` took one frame and showed Reboot, and `7a536ea7`
took one frame and stopped cleanly. All four are explained below. It passes every offline and emulator
check. It is your everyday module (`8dcee0e0`:
display features, shutter sound, upside-down EXIF and playback) plus the full
pixel-shift menu. This continues
[LCD_PIXEL_NATIVE_TEST.md](LCD_PIXEL_NATIVE_TEST.md), which was frozen before
AE bracketing, the automatic setup and J-cancel were finished.

| Candidate | Value |
| --- | --- |
| Source | `z7-native-modules/plugins/lcd_pixel_nikon_checkpoint.c` (`--pixel-nikon-menu`) |
| Module | 61,100 bytes, SHA-256 `fb8a27168a29ca5ce25bc2dcb50a063fe6d51c158a67b048a0a4c912c4397c83` |
| Host | Existing installed host; no firmware update |
| Settings file | `A:\Z7PXL.DAT` (count, delay, interval, folder options, AE choices) |
| Log | `A:\Z7PIX.DAT` (decode with `tools/decode_z7_pixel_menu_log.py`) |

## Where it is and what it does

**MENU → Photo shooting → Pixel shift shooting.** It is also still under
Custom settings → h → Extras.

| Setting | What it does |
| --- | --- |
| Pixel shift shooting mode | Off, On (single photo) or On (series). Every power-on starts Off. Single turns itself Off after one group. |
| Number of shots | 4, 8, 16 or 32. |
| Delay | Off, 1, 2, 3, 5 or 10 s after the full press. The camera always waits at least the measured 7 s settle after release. |
| Interval until next shot | 0–30 s, edited with up/down and J. |
| Options → AE bracketing | 2F, 3F, 5F, 7F or 9F groups, from 0.3 to 3.0 EV. Each group of 4/8/16/32 shots keeps **one** exposure; the exposure only changes between groups. |
| Starting storage folder | New folder (and Reset file numbering) before each group. |

**Mode dial on M.** The Z7's exposure mode comes from the dial, which the
module cannot change. In P, S or A it refuses before touching anything, and
the mode row shows **Use M**. Other status values: **Failed** means a setting
was refused and the run stopped safely. **Reboot** means something could not
be put back, so power-cycle the camera.

**Trigger:** a full press of the shutter while the mode is On. A half-press
alone does nothing. **Cancel:** press J, touch the shutter, or set the mode to
Off. The sensor is then recentred and stabilisation restored.

**What it changes for you during a group, then puts back:**
- image quality → NEF (RAW) only;
- release mode → single frame, with in-camera bracketing off;
- Silent photography → On;
- AF-C → AF-S, and Dynamic-area → Single-point;
- exposure: your M shutter speed and aperture are kept. If Auto ISO is on,
  it is fixed at the metered ISO for the group.

Each change is checked before the shutter fires. If anything doesn't stick,
or you change a setting yourself mid-group, it stops without firing and keeps
your change. If the battery dies mid-group, the automatic restore can't run,
and you may need to set image quality and the other settings back yourself
after restart.

## Camera test, in order

Use a sturdy tripod, a still subject with fine detail, steady light, manual
focus, FX image area, and the **mode dial on M**. Stop after any step that misbehaves and bring the
card back.

1. **4 shots, single, no bracketing, no new folder.** Mode On (single photo),
   4 shots, Delay Off, interval 0. Leave the menu and **fully press** the
   shutter once, then step back. Expect a 7-second wait, then 4 clicks. After
   it's done, the mode should read Off. Image quality, release mode, Silent,
   AF and exposure should all be back to what you had.
2. **Cancel.** Start another 4-shot group and press **J** after the first
   click. Expect it to stop, with no more clicks, and settings restored.
3. **AE bracketing.** Options → AE bracketing 3F, 1.0 EV, 4 shots. Expect 12
   clicks: three groups of four, darker/normal/brighter.
4. **New folder.** Turn on Starting storage folder → New folder, 4 shots.
   Expect the four photos in a new DCIM folder.
5. **8, then 16 shots.** Only if 1–4 went well.

Keep every photo and bring the card back after each session. I'll check the
log, the raw alignment and the merge.

**If anything seems wrong** (a noise, an error, a frozen screen, shots that
don't stop), power off. Take the battery out if needed. Then check your image
quality, release mode, Silent photography, AF and exposure settings.

## First camera run (`ede43437`, Nov 27)

Both attempts showed **Stopped** on the mode row, which was also clipped. The
log (`Z7PIX.DAT`, job error 1) shows the module tried to switch the exposure
mode from A (the dial) to Manual. The camera refused, because the mode
follows the physical dial. The module then did what it should on a refusal:
it stopped before moving the sensor or firing, and restored the settings.
The simulator had modelled the mode as writable. It now models the dial, and
the build requires M instead. The labels are now at most six characters
(**Use M**, **Failed**, **Reboot**).

## Second camera run (`8e1da6c8`, Nov 27): the full-press trigger froze the camera

The owner's report: after the full press, no photo was taken, Play and Menu
stopped responding, and a second press blanked the display. A power cycle
cleared it. The log (`Z7PIX.DAT`) shows what happened:
1. The module took the full press and armed: dial on M, exposure untouched,
   no setup error.
2. It saw the button released and began the 7 s settle.
3. It saw the button pressed again during the settle, the second press, and
   cancelled before any sensor move or release (0 moves, 0 frames).
4. Stabilisation stayed normal throughout.

**Cause, found in the firmware.** Nikon's shutter-switch handler
(`10060A38`) registers four callbacks: half down, full down, full up and half
up. The module had two of their addresses swapped. It took Nikon's **half-up**
for the full press and swallowed it, so Nikon believed the shutter was still
half-pressed. That is why Menu and Play stopped working. The module then armed
on the release, and it ate the next real full press. The simulator used the
same wrong table, so it could not see the problem.

**Fix (`13e0ce7d`).** The module now owns only the real full-down and
full-up. Half down and half up always reach Nikon. Before it hooks anything,
it checks Nikon's own registration code for the addresses. The simulator now
reads the table from the firmware instead of a hand-written list. It sends the
real press order (half down, full down, full up, half up) and fails if Nikon
is left half-pressed. Run against `8e1da6c8`, it fails with exactly that.

## Third camera run (`13e0ce7d`, Nov 27): one frame, then Reboot

The full press worked: no freeze, the group armed, and it waited the 7 s
settle. The first frame was taken with the sensor held at its position. The
log (`Z7PIX.DAT`, job error 2) then shows two problems:
1. **After the shot, Nikon gave stabilisation back to its normal mode.** It
   does this after every capture. This build checked the hold again *after*
   each photo and stopped when it found Nikon's normal mode. The proven v2
   series, which took 4 good frames, never made that check; it just sent the
   next position. The hold is still checked immediately before every release.
2. **The centring check never passed.** Tripod noise put each reading up to
   19 units off, and this build allowed only 8. Stabilisation was confirmed
   back in Nikon's normal mode, but the cleanup still waited for a centring
   check that never passed. So it left image quality and the other temporary
   settings unrestored and showed **Reboot**.

**Fix (`7a536ea7`).** After a photo, the module only logs the stabilisation
state. Cleanup, the next AE group and a new group now wait only for Nikon's
normal stabilisation to be confirmed, so settings are restored even when
centring is noisy. The simulator now does what the camera does: it hands VR
back after every capture, and centring reads up to 19 units off. Run against
`13e0ce7d`, it stops after the first frame, as the camera did. The older
builds still rebuild byte for byte.

## In-camera merge, step 1: uncompressed NEFs (`a873f93a`, works on the camera)

The in-camera merge (ported from JKWTCN's Z7 II design) reads 14-bit
**uncompressed** NEFs. The Z7 has been writing lossless-compressed ones
(compression 34713). Each group now also switches, temporarily:
- RAW bit depth `0x507` to 1 (14-bit);
- RAW compression `0x506` to 0 (uncompressed).

Both are restored afterwards, like the other temporary settings. On the Z7,
`0x506` and `0x507` are the NEF compression and bit-depth rows of the Photo
shooting menu (controls `0x12EC` and `0x12F0`, rendered by `104966BA`). The
compression row handles three values; Nikon's menu offers only lossless (1)
and compressed (2). If the camera refuses value 0, the group stops before any
shot and everything is restored.

The real Z7 NEF geometry matches what the merge expects: 8288 x 5520, 14-bit,
RGGB, with a 160 x 120 RGB thumbnail. Only the model string differs from the
Z7 II.

**Camera result (Nov 28):** one 4-shot group; the log is clean. The four NEFs
(DSC_8678-8681) are about 88 MB each, against about 57 MB before. Their raw
strip is exactly 80,106,240 bytes: packed 14-bit, 14,512 bytes per row,
the layout the merge reads. The Z7 stores the raw format in MakerNote `0x51`
at offset 10: 10 for uncompressed and 3 for lossless, the same codes the Z7 II
keeps in `0x93`. The sensor-position tag `0x54` is present. The camera's NEF
compression and bit depth came back afterwards.

## In-camera merge, step 2: first merge to TIF (`5d64a963`, works on the camera)

**MENU → Photo shooting → Pixel shift shooting → In-camera merge.** After a
4-shot group, the row reads **Ready**. Opening it names the group's exact files
(for example `DSC_8678-8681`); choose it to merge. The row then counts up
(`37%`) and ends **Saved** or **Err n**. The result is
`A:\PS_8678.TIF`, an 8256 x 5504 16-bit sRGB TIF of about 273 MB.

- The module records the group's own files when the group finishes, using
  each file key (`((folder<<14)|number)<<5`). Nothing searches the card, so
  later shots don't confuse it. Version 1 offers 4-shot groups only (with AE
  bracketing, the last group).
- It uses only file calls already proven on the camera (open, read, create,
  write, close). It reads each NEF straight through with no seek, in 256 KB
  pieces, so Nikon's cache helpers never switch to whole-cache maintenance
  (they do above `0x45000` bytes). It needs about 1.4 MB of the native heap,
  only while merging.
- The merge core (`pixel_merge_core.h`) is bit-exact with an independent
  numpy/LibRaw reference on four camera NEFs. In the simulator, the camera
  build's first output band equals the PC core's byte for byte.
- Not in version 1: alignment (expect faint colour fringes on sharp edges),
  EXIF, 8/16/32 shots, NEFX, cancel, and the automatic "Merge?" prompt.

Error codes: 1-5 NEF header (5 = colour data), 3 = not uncompressed, 10 = file
not found, 11 = read, 12 = create, 13 = write (card full?), 14 = not enough
memory.

**Camera result (Nov 28):** after a 4-shot group (DSC_8682-8685), the merge
wrote `A:\PS_8682.TIF` at the full 272,646,656 bytes. It is **byte-for-byte
identical** to the PC core's output for the same four NEFs (same SHA-256),
which matches the independent reference with 0 differing pixels. Two things to
fix: the percentage only repaints when the menu does, so it stayed at 0% on
screen; and after the screen timed out and woke, the page showed no group,
because the group record lives in module memory and does not survive the
camera's standby or restart. The merge time wasn't measured (the TIF timestamp
is its creation time).

## In-camera merge, step 3: the group survives standby (`31f5407b`, works on the camera)

The merge group is now saved to `A:\Z7PSM.DAT` when a group finishes, with
a check value. After the camera sleeps or restarts, In-camera merge still
offers the group. The file also keeps the last merge's result (Saved or the
error) and its **duration in milliseconds**, so the page shows the outcome
after a restart and the merge time can be read from the card. A corrupt file
is ignored. An 8+-shot group clears it, so the page and the file always
agree.

Not yet: live progress on screen, keeping the camera awake during a merge,
and the automatic prompt. These need a safe way to run code on Nikon's GUI
task. The Z7's `103FAC5B`, which looks like upstream's "schedule GUI job",
actually refreshes synchronously on the calling task, so it is not that.

**Camera result (Nov 28):** DSC_8686-8689 merged into `PS_8686.TIF`, again
byte-for-byte identical to the PC core's output. After a power cycle, the merge
row still showed **Saved**, and the record held the group, state Saved, error
0, and a **merge time of 43.4 s** for 4 shots. Upstream measured about 75 s on
the Z7 II for TIF with alignment and lens correction.

## In-camera merge, step 4: alignment and brightness matching (`de08429d`, works on the camera)

The merge now measures how each frame really moved before merging:
- 36 tiles across the middle of the frame are compared through a green proxy,
  using normalised correlation over every whole-pixel shift within +/-6 px,
  refined to 1/16 px. Each frame's brightness is matched to frame 1.
- In camera group DSC_8686-8689, frames were up to 28% darker, with row
  banding: LED flicker under the electronic shutter. Its unaligned in-camera
  merge shows horizontal stripes; the aligned merge is clean. The measured
  offsets agree with the independent raw-plane tool to about 0.2 px.
- A move of more than 6 px is refused with **Err 20**. A slip that leaves two
  frames on the same colour pattern is refused with **Err 21**, instead of
  writing a bad file. Flat scenes fall back to the nominal offsets.
- It works in two passes, still sequential with no seek. Pass 1 reads each
  frame through the probe band, holding two probes (about 1.6 MB). Pass 2
  reopens the files and merges, with a 2-row halo for the fractional blend.
- The emulator caught a stack overflow. Inlining the merge into the module's
  worker routine grew its stack frame from 504 to 592 bytes, which every
  tick pays. The worker task's stack then overflowed inside Nikon's open
  wrapper. The merge now runs out of line with static arrays; the worker
  routine's frame is 144 bytes.

Verified on the PC (same source): nominal mode reproduces version 1's TIF;
both camera groups and simulated 2 px and (-4, +2) bumps are bit-exact with
the numpy reference; a 7 px bump and a duplicate frame are refused. In the
simulator, the camera build's aligned first band equals the PC's byte for
byte on real data (pass 1's plans supplied from the PC run), and Err 21
writes nothing.

**Camera result (Nov 28):** re-merging DSC_8686-8689 on the camera produced
`PS_8686.TIF` **byte-for-byte identical** to the PC's aligned merge (same
SHA-256). So the camera's own measuring pass found exactly the PC's offsets
and brightness gains; the simulator does not cover that pass. The flicker
stripes are gone. The merge took **75.2 s**, against 43.4 s unaligned and
upstream's ~75 s on the Z7 II.

## In-camera colour, step 1: read-only colour-table logger (`1e018f04`, prepared)

This build is the pixel-shift build plus a logger for the first step of the
in-camera Flexible Color port. It changes nothing in the pictures.
- The Z7 sends its colour tables (an ISP root of 53 words, a 176-byte matrix
  block, six RGB tone tables and twelve CPXS colour tables) through an upload
  worker, 0x100D6130. Nikon's task calls it once per message through a pointer
  at 0xA1D87FFC (task object 0xA1D87FD0 + 0x2C, read from the Z7's own install
  code). These were found by matching the stock Z7II C 1.70 firmware against
  the Z7 C 3.80, then reading the Z7 code itself.
- The module swaps that pointer, only if it still holds Nikon's worker, for a
  small assembly stub. The stub copies the tables, restores every register and
  jumps to Nikon's worker, with no extra stack while Nikon's code runs.
- The module's own task writes **A:\Z7CLR.BIN** after three quiet seconds:
  the first four and the latest twelve uploads (at most 32 KB), at most every
  ten seconds and forty times per power-on.

Verified offline: the stub hands every argument to Nikon's worker unchanged,
ignores other messages and bad pointers, and the file holds every table byte
for byte. Under the real firmware in QEMU the slot held Nikon's worker, the
hook installed, and the menus ran normally (QEMU does not run the image
pipeline, so no uploads there).

**Camera check:** turn on with live view, take three or four photos (one with
a different Picture Control if convenient), wait five seconds, turn off and
bring the card back. If the camera freezes, remove the battery and run the
restore script.

## In-camera colour, step 1b: logger v2, both upload workers (`510e0738`, prepared)

Camera run 1 (`1e018f04`) worked: 46 uploads, all live view through worker A,
matrix selector 1 with RGB pointer mask 0x2A (one 65-node table per channel,
identity curves) and 12 CPXS tables, the same form the Z7II project rewrites.
No photo tables were seen. v2 also hooks worker B (0x100D6024, slot
0xA1D88168), which uploads to the second publish target, and summarises every
other message (first eight words). Still read-only; the file is a fixed
66,888 bytes. QEMU: both slots held Nikon's workers and both hooks installed.

**Camera check:** live view on, take three or four photos, wait five seconds,
turn off and bring the card back.

## In-camera colour, step 1c: logger v2 writes Z7CLR.DAT (`af175076`, prepared)

`510e0738` was never staged: restoring after run 1 tripped the card guard that
Z7APP.BIN is the only .BIN file, because v1 wrote its log as Z7CLR.BIN. The swap
itself had completed; the v1 log was kept on the card as Z7CLR-RUN1.DAT
(identical to the PC copy). This build is the same logger writing Z7CLR.DAT.
Capture 160, display 277 and QEMU (59, twice, both hooks installed) pass again.

**Camera check:** live view on, take three or four photos, wait five seconds,
turn off and bring the card back.

## In-camera colour, step 2: photo tint test (`2e76de29`, prepared)

Camera run 2 found the photo tables on worker B: matrix selector 0 and all six
RGB pointers, one 129-node curve per channel (66 + 63 nodes), the Z7II's
capture form. The stock Creative control Dream gave per-channel curves there.

This build is the first that changes pictures. Worker B is copied into module
RAM with its literal pool (fingerprinted), and its two uploader calls go to a
stub that gives the uploader a module copy of the ISP root whose RGB pointer
array points at tinted copies: red x1.10, blue x0.88 (warm). Nikon's root and
tables are never written, so live view and every later upload are unchanged.
Only photos taken in the first **90 seconds after power-on** are tinted; the
logger stays on.

Verified offline: the copy differs from the firmware only at the nine call
sites; photo uploads get the warm copy with every other root word unchanged;
live-view uploads and uploads after 90 s pass Nikon's root through. QEMU:
fingerprint matched and worker B continues into the copy.

**Camera check:** turn on and take two photos of one scene within the first
minute. Wait until two minutes after power-on, take two more of the same
scene, turn off and bring the card back. Expect the first two warmer.

## In-camera colour, step 3: Portra 800 on photos (`5980173f`, prepared)

Tint test (`2e76de29`) worked: the two photos inside the window came out warm
in the camera's own processing (embedded previews B/G 0.80 vs 1.03), the two
after it normal.

This build applies a real Flexible Color recipe, Armitage Portra 800, to
photos. The z7ii-extensions colour model (z72_cloud_prepare) turns the preset
into three 129-node tone curves and colour-table deltas on the PC
(color_style_preset.h). On each photo upload Nikon's own curves go through
those curves and the deltas are added to all twelve colour tables, exactly as
z72_style_prepare does: the emulator compares the result byte for byte on the
real Z7 tables from camera run 2. Nikon's tables are never written. Only
photos in the **first 90 seconds after power-on** get the style. The model was
fitted on the Z7II, so expect the look to be in the right direction but too
strong; calibration against NX Studio comes next.

**Camera check:** Picture Control Standard, fixed white balance, NEF or
NEF+JPEG. Two photos of one scene in the first minute, two more after two
minutes, then bring the card back.

## In-camera colour, step 4: Portra 800 calibrated for the Z7 (`6db2dbbd`, works on the camera)

Step 3 (`5980173f`) worked mechanically: the log counted 3 styled photo
uploads inside the window, and those photos came out restyled. The look was
wrong, though: deeper blacks, brighter whites and stronger reds (darkest 1%
8 vs 19, brightest 1% 232 vs 230, red/green 2.00 vs 1.84), the opposite of
Portra's faded film look.

NX Studio does not offer Flexible Color for Z7 NEFs (relabelling the file as a
Z8 unlocks the recipe but the Z8 decoder then fails). So the reference came
from a genuine Z8 NEF (raw.pixls.us): NX Studio Standard and Portra 800
exports of the same file give Portra's tone change. NX Studio's Standard
export of a Z7 NEF matches the Z7's own rendering, so that change can be
applied to the Z7 scene directly. Portra lifts black (5 -> 11), opens the
shadows (50 -> 61), compresses the highlights (200 -> 183) and stops at 245,
with slightly warmer neutrals.

On the Z7 the Standard photo RGB tables are the identity; the tone comes from
a later stage. Upstream's measured EXPEED 6 neutral response predicts the
step 3 photos from the step 3 curve (green and blue 1/5/50/95/99% levels within
a few codes), so the new curve is the Portra tone pulled back through that
response. Colour tables are left unchanged in this build (tone only); a
colour pass needs a reference scene with more hues. The emulator compares the
result byte for byte with upstream's unchanged z72_style_prepare.

**Camera check:** same as step 3: Picture Control Standard, fixed white
balance, two photos in the first minute, two after two minutes.

**Camera result (Nov 29):** the log counted 3 styled uploads again. The two
photos inside the window came out with the Portra tone, and the two after it
are plain Standard. All four have the same exposure (1/4 s, f/4, ISO 500),
the same white balance and the same raw levels (raw red/green 1.35, blue/green
0.67 in each), so the pairs compare directly. Mapping the Standard pair onto
the styled pair level by level lands on the planned curve within 3.7 output
levels on average (black lift green 10 vs 12, midtones 120 vs 116, red top
end 228 vs 240). The planned curve applied to the Standard pair matches the
styled pair better than Standard does (mean pixel difference 6.1 vs 9.0).

What is still off: green midtones sit 5 to 8 levels above the plan, and
clipped red highlights compress further than planned, so this pink-lit scene
reads peachier than the prediction. Both were measured on a strongly coloured
scene, not on neutral grey, so the next calibration should use a neutral
target (white paper or a grey card) plus a colourful daylight scene.

**Second check (Nov 29): wall and outdoor scene.** Two shots of a plain wall
under the same lamp, then an outdoor golden-hour scene, each as an in-window
pair and an after-window pair. The colour log held no upload entries this
time, so the pairs were told apart by their timestamps and by the lifted
blacks. The light changed between pairs (raw brightness differs by 7 to 15%),
so each photo was mapped from its own raw data to its JPEG and the styled and
Standard curves were compared at equal raw level. On the outdoor scene the
styled tone stays within about 8 output levels of the plan across the range
(for example green 50 -> 58 vs 57 planned, 170 -> 168 vs 166, 200 -> 189 vs
184). The wall covered only a narrow range (green 130 to 190) and its red
channel clipped under the pink lamp; there green 170 -> 174 vs 166 planned,
the same small midtone excess seen on the jar.

Tone is therefore close enough for this build. Colour cannot be calibrated
from Z7 photos alone: there is no Portra reference for these scenes, because
NX Studio will not apply Flexible Color to Z7 files. The next colour step
needs a reference rendering first (NX Studio's own engine driven directly, as
upstream does, or a colourful genuine Z8 NEF).

**Colour reference found (Nov 29).** NX Studio does render Flexible Color on
Z7 files. Set the Picture Control processing to "Latest Picture Control"
rather than "Camera compatible", and give the photo a sidecar carrying the
recipe. The sidecar is copied from an NX Studio edit of the Z8 file; only the
Picture Control filter is kept, and no program file is changed. Check: the
same sidecar on a copy of the Z8 NEF reproduces NX Studio's earlier Portra
export (mean difference 0.3 levels, maximum 3).

On the jar (the same exposure as the camera pairs), NX Studio's Portra is
close to Standard (mean colour difference dE 4.8). The calibrated camera build
is further from it (dE 10.2). Real Portra keeps this scene's pink hue, lifts
red shadows (10 -> 27) and adds a little chroma (35 -> 38). The build's
neutral, per-channel curve instead pushes the pink towards peach and lowers
chroma (35 -> 32). So Portra's effect depends on hue, and a tone curve
measured on grey cannot reproduce it. The next build should be fitted to NX
Studio Standard/Portra pairs of the same Z7 photos, covering tone and colour
(CPXS) together.

NX Studio's Standard with "Latest Picture Control" matches the camera's own
JPEG (mean dE 1.75 jar, 0.70 wall, 1.70 outdoor), so its Standard/Portra pairs
are valid targets. Measured against real Portra (mean dE; lower is better):

| Scene | Standard | 6db2dbbd curve | Best per-channel curve | Same, scene held out |
|---|---|---|---|---|
| Jar | 5.15 | 6.02 | 3.17 | 4.42 |
| Wall | 2.87 | 7.19 | 1.39 | 3.25 |
| Outdoor | 6.87 | 7.50 | 4.64 | 6.05 |
| Z8 landscape | 6.47 | 6.00 | 6.51 | 9.66 |

The card build is further from real Portra than plain Standard on every Z7
scene. Even the best per-channel tone curve does not carry over between
scenes: fitted on the warm Z7 scenes it makes the green Z8 landscape worse.
Portra's change depends on hue, so the colour (CPXS) stage has to be used, and
its response on the Z7 has not been measured. Next: a probe build that applies
one known CPXS change per photo to a colourful scene, to measure that response
before fitting.

## In-camera colour, step 5: colour-stage probe (`fb8a2716`, on the card, camera run pending)

Portra's change depends on hue, so a Flexible Color port has to use the
camera's colour (CPXS) tables, and their response on the Z7 has not been
measured. This build measures it. Tone is left alone: Nikon's RGB tables are
copied unchanged. Each photo upload in the first ten minutes after power-on
gets one known colour-table change, in order:

| Photo | Change |
|---|---|
| 1 | none (baseline) |
| 2-7 | +96 on CPXS row A, B, C, D, E, F |
| 8-13 | -96 on row A, B, C, D, E, F |
| 14 | none (baseline) |
| 15 on | none (Nikon's tables pass through) |

Both banks of a row change together, on all 32 nodes, and stay inside
Nikon's range [-512, 511]. Nikon's root and tables are never written. The
emulator checks all fourteen steps byte for byte on two sets of real Z7
tables, the pass-through after fourteen and after ten minutes.

**Camera check:** tripod, one colourful daylight scene that does not change,
Picture Control Standard, Daylight (or another fixed) white balance, fixed
manual exposure, NEF + JPEG or NEF. Power on, take fourteen photos within ten
minutes, one at a time (no bursts). Then take one more as a pass-through
check.

Staged on 2026-11-29 with every earlier card file kept (`6db2dbbd` parked
first). The fourteen-photo run has not been taken yet.

Analysis is ready: `tools/analyze_z7_cpxs_probe.py --photos DIR --log
Z7CLR.DAT --output result.json` checks raw and baseline drift (photos 1, 14
and 15) and the log's probed-upload count, then measures each row's dL, dC and
hue shift per 32 hue bins, split into the linear (+96 minus -96) and
non-linear parts.

What the rows probably are. Upstream's software model of NX Studio's colour
stage (`flexible_kaiji.h`) reads six 32-node tables: a 2x2 matrix on chroma
(u' = m0 u + m1 v, v' = m2 u + m3 v) and two chroma-to-luma terms
(y += m4 u + m5 v), each interpolated over 4 chroma quadrants of 8 steps
(nodes 0 and 8 on the -u and +u axes, 16 and 24 on the -v and +v axes). The
Z7's CPXS has the same shape, six rows of 32 nodes. If the rows are those
tables, each +96 photo moves mainly one coefficient, so the analysis also
fits each photo's change of JPEG Cb, Cr and Y against the baseline chroma,
per quadrant, and names the dominant term (validated on synthetic photos:
a +0.1 change in any one coefficient is recovered exactly). If that holds, no
per-node probe is needed: a preset can be fitted node by node directly from
NX Studio's Standard/Portra pairs.

`tools/fit_z7_cpxs_style.py --response result.json --pair std.jpg portra.jpg
[--pair ...] --holdout N --output deltas.json` does that fit: it blends the
two nodes of each pixel's chroma sector, scales the probe's measured per-row
response, and solves the 6 x 32 node deltas by ridge least squares (limited to
+-400), scoring a held-out pair. On synthetic pairs made from known deltas it
cuts the chroma/luma error from 2.7 to 0.27 levels, held-out pair included.

## Open: blank Photo shooting row label

The row works but shows no name on the camera. The emulator draws it in the
same fallback font it uses for the Display settings row, which renders fine
on the camera. So the camera blank most likely comes from label 47 not being
registered when the row is built, the cold-start problem Display settings
had (commit 101e67e).

A fix modelled on that repair was tried: reseed the text and rebind the row
from Nikon's Photo menu paint callback (`10494F0C`), finding the row with
`10402B96` as Nikon does. Every variant stops the emulator when the
pixel-shift submenu opens. Nikon's RAM-resident code (pc `0xA2A40652`,
outside the module at `0xA2BF67C0`) writes the NOR-flash unlock sequence
(`0xAA` to `0x10000AAA`), which QEMU does not model. These all leave it
unchanged: padding the module by 512 bytes of data or 1.3 KB of code, adding
data words, and adding the prepare-time callback check alone. Variants
where the new paint code never runs still trigger it, so the cause is not
found. No label fix is staged, and the probe now records the module load
address (`module_base`) for this investigation.

**Root cause of the emulator stop (Dec 1).** It was not an emulator gap: it
was a crash. With an opt-in model of the NOR flash's command interface in the
emulator, Nikon's code identifies the flash chip and writes its exception
report there: a prefetch abort in the menu task, jumping to `0x22C`. Our
appended Photo shooting row copies only the first 18 rows of row 0's event
list, but that list has 102 rows and ends with a terminator row (event
`0x2F2`). Without the terminator Nikon's dispatcher reads past our copy into
whatever the module stores next, so the result depends on the module's
layout: the shipped builds happen to survive, the label-fix and padding
variants did not. Copying the whole list including the terminator
(`Z7_PHOTO_MENU_FULL_EVENTS`) removes the crash: the label-fix variant now
passes all 59 emulator menu checks. The label fix itself
(`Z7_PHOTO_MENU_LABEL_REBIND`) is in the pre-capture candidate and needs a
camera run to show whether the row name appears.

## Camera test session 8 (`d7efbd21`, Nov 28): OK cancel works

A 4-shot group was cancelled with OK after the first click. The log shows
one frame, then the sensor centred, stabilisation restored, settings put
back and the mode Off. No refusals or timeouts.

## Camera test session 7 (`860b64f5`, Nov 28)

| Test | Result |
| --- | --- |
| Cancel with OK (J) | **Failed again**: all 4 frames fired (`112NCZ_7`). |
| 8 shots right after a group | **Works**: the count took, and 8 frames landed in `113NCZ_7`. They repeat the 4-position pattern twice, as designed. |
| 16 shots | **Works**: 16 frames in `114NCZ_7` cover the 16 planned positions in order, the four corners at each of four half-pixel offsets. The half steps measure 0.2-0.3 px against 0.5 px planned, the measuring tool's known bias toward whole plane samples. |

**Cause and fix (`d7efbd21`).** Nikon's switch object at `0xA1F90AA0` keeps
one 0x14-byte record per switch word: current, previous, changed, pressed and
released. SW1 current is `0xA1F90AB8`, which is the word the AF shortcut
feature reads. `860b64f5` read `0xA1F90AA8`, which is SW0's *previous* word,
so OK never registered. Both the group cancel and the menu-key hook now read
SW1 current. The simulator now presses OK at `0xA1F90AB8`, and checks that
the SW0 previous word never cancels. Run against `860b64f5`, it fails on OK
cancel.

## Camera test session 6 (`cb8cb929`, Nov 27)

| Test | Result |
| --- | --- |
| Cancel with OK (J) | **Failed**: all 4 frames fired. The GUI key hook is not called while shooting. |
| AE bracketing 3F, 1.0 EV, 4 shots | **Works**: 12 frames, f/4 ISO 500, groups at 1/3 s, 1/6 s and 0.625 s (Nikon order 0, -1, +1 EV). About 10 s between groups (re-settle). |
| New folder | **Works**: each group started a new DCIM folder (`109NCZ_7`, `110NCZ_7`). |
| 8 / 16 shots | **Not reached**: the count stayed on 4. For 30 s after a group the module watched stabilisation and treated the menu as busy, so it ignored the change. |
| Menu row label | Blank on the camera; the emulator draws it in a fallback font. Not fixed yet. |

**Fixes (`860b64f5`).** During a group the module now reads the physical OK
switch directly (SW1 bit 0), the same way it watches the shutter, and the
cancel stays latched. The watch after a group ends as soon as Nikon's normal
stabilisation is confirmed, about a second, so the menu takes changes almost
immediately. The simulator now presses OK during the settle and after the
first frame, and changes the count seconds after a group. Run against
`cb8cb929`, it fails on OK cancel.

## Fifth camera run (`cb8cb929`, Nov 27): 4 shots, working

One full press. After the settle the camera took four frames, finished the
group, centred the sensor, restored stabilisation and the temporary settings,
and showed **Off**. The log has no errors: 4 frames, 48 sends, nothing
refused, nothing timed out.

The raw colour planes moved by the intended one-pixel steps: about (-1, 0),
(-1, +1) and (0, +1) px against frame 1, close to the camera-verified v2
series. Merging the four frames resolves printed halftone with less colour
speckle than a single frame. The photos stay private.

## Fourth camera run (`7a536ea7`, Nov 27): one frame, then a clean stop

No freeze, and the mode row read **Off**: settings and stabilisation were
restored correctly. Frame 1 was taken. The sensor then moved to frame 2's
position and the follow check passed. But the single check right before the
release read 13 to 16 units off the target, and this build allowed only 8, so
it stopped before firing (log flag `hold_lost`, no error). On the tripod the
held sensor reads up to about 19 units off. The v2 series, which took four
good frames, allowed 24, and its frames landed within 0.15 px.

**Fix (`cb8cb929`).** The hold tolerance is now 24, as in v2. The check before
each release takes up to five readings 100 ms apart, so one noisy reading
can't end the group. A real loss (Nikon's normal mode, or another target)
still never passes. The simulator now adds ±19 to every held reading. With
that noise, 4 and 8 shots complete; ±40 never fires and still restores. Run
against `7a536ea7`, it stops as the camera did.

## Verified before the camera

All on this exact module, except the exposure, folder and repository checks,
which test the firmware bindings and tools it uses:

- **Capture and settings: 132 checks.**
  - physical OK cancelling in the settle and mid-group, and menu changes
    accepted seconds after a group;
  - camera-level hold noise (±19) completing 4 and 8 shots, and noise past the
    tolerance never firing;
  - Nikon's normal-VR handback after each capture, and noisy centring, with
    settings still restored and no Reboot;
  - shutter callbacks taken from Nikon's own registration code, half down and
    up always passed to Nikon, and Nikon never left half-pressed;
  - 4/8/16/32 positions, with single and series modes;
  - delay and interval timing, and the folder helper;
  - RAW, release, Silent and AF setup and restore;
  - AE groups holding one exposure each, up to 9 groups × 32 shots (288
    distinct files);
  - P, S and A refused before any write (the dial is read-only), and Auto ISO
    in M fixed and restored;
  - an external change aborting and being preserved;
  - refusals stopping before the shutter;
  - J cancelling;
  - saved, old and corrupt settings files.
- **Emulator: 59 menu checks across 32 screens,** from the Photo shooting
  entry through every picker, including AE bracketing and folder options.
- **Display suite: 277 checks**, unchanged.
- **Original-Z7 exposure conversions: 34 checks. Nikon folder helper: 12
  checks. Repository tests: 119.**
- The everyday module and every earlier camera-run pixel build still rebuild
  byte for byte.

**Not proven until the camera test:**
- that a full press reaches the module;
- real exposure results;
- 8/16/32 geometry on the camera;
- card durability;
- recovery after an interruption.

The emulator cannot take photos or move the sensor.

Credit: menu labels follow Nikon's public Z8/Z6III pixel shift manuals. The
design follows JKWTCN's MIT z7ii-extensions. Original-Z7 bindings are
independent work.
