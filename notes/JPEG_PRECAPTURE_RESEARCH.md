# JPEG pre-capture on the original Z7: research, probes and the v1 candidate

Status: **pool candidate `ef82b109` ran on camera: memory works, all seven capture requests refused (`0x1C`). Separate AF-admission candidate `b6283c2c` (`--precap-admission`) was camera-tested Dec 1: still refused (`0x1C`).** Earlier probes: writer log `d5e4167f`, shadow copy `c9730f20`. Target: JKWTCN's MIT [Z7II JPEG pre-capture](https://github.com/JKWTCN/z7ii-extensions/blob/8916ac34ede308aa713fda9d54c790f33749b910/docs/jpeg-pre-capture.md)
(`plugins/pre_capture/`, unchanged between `8b76a65e` and `8916ac34`). Every Z7
address below was derived from the Z7 C 3.80 firmware and checked there; no
Z7II address is reused.

## How the Z7II feature works (summary)

With silent photography and Continuous H (extended), holding the shutter
half-way (or AF-ON) makes a module task drive Nikon's own capture call in
repeated H+ bursts. Each JPEG's card write is caught in Nikon's still-image
writer tasks before the file is opened: the module copies the JPEG into its
own RAM ring (up to 128 MB) and keeps the reserved file number. A full press
freezes the ring; frames inside the chosen window (0.3 / 0.5 / 0.7 / 1 s) are
written through Nikon's file API, unused reservations are rolled back, and
the burst carries on while the button is held.

On the Z7 that needs: the capture call, the shutter input, the file and card
writer tasks, the pipeline notification, the JPEG part readers, a RAM pool,
the file API and a few GUI/review hooks.

## Fixed along the way: the Z7II reference image

The Z7II comparison image used for porting (decoded statistically from
`Z7_2_0170.bin`) was wrong in about 20% of its bytes: whole 64-KB blocks had
the wrong XOR constant, fooled by 0xFF padding and common code bytes. It
failed the module CRC on all five modules, and the writer code this feature
needs was unreadable.

Nikon uses the same key stream on both bodies. The Z7 C 3.80 mask that this
repository's CRC-verified decoder already recovers
(`z30_extensions.container.recover_mask` with the Z7 zero samples) decodes the
Z7II container exactly: all five Z7II modules pass CRC-CCITT and all seven
upstream code fingerprints match. Earlier Z7II-to-Z7 comparisons (pixel
shift, merge, colour) used the old image; their Z7 addresses were confirmed
on the Z7 and on the camera, so they stand.

## Z7 hook slots, confirmed in assisted QEMU

Read-only boot, sampled after boot and after 5 s of live view (identical).
RAM `0xA1800000`-`0xA2C00000` was searched for each handler; each was found
only in the slot listed.

| Hook | Z7 slot | Holds | Identified by |
|---|---|---|---|
| File writer task dispatcher | `0xA2343618` | `0x100AAE57` | line-by-line twin of the Z7II dispatcher |
| Card writer task dispatcher | `0xA23435E4` | `0x100AB0AB` | line-by-line twin |
| Pipeline notify | `0xA188D798` | `0x101F5D3B` | the Z7 file writer calls `[0xA188D78C+0xC](0x041A0002, 1)` |
| Image-saved notice | `0xA18D2750` | `0x104DB211` | still-file trace |
| Review | `0xA1829B10` | `0x1030DD1F` | code match, predicted before the boot |
| GUI capture (two) | `0xA1829B38`, `0xA1829B5C` | `0x102FC277` | code match; table matches the Z7II word for word |
| Shutter input | `0xA238C1B4` | `0x1005F757` | pixel shift |
| Capture call | n/a | `0x101ECFB0(request, callback)` | pixel shift |

Writer state is `0xA188D78C` with different offsets from the Z7II: `+0x1`
busy, `+0xC` notify, `+0x18` card request, `+0x1C` file request. Done events
`0xA2343638` (file) and `0xA234362C` (card), set with `0x10170BE8`; writer lock
`0xA2343644` (`0x101C345C` / `0x101C344C`). Z7 pipeline events are
`0x041Axxxx` where the Z7II uses `0x041Bxxxx`.

Still open: the GUI slot (`0xA1829B14` points outside the main image), the
capture-UI slot (empty at idle), the accepted-frame count, a second-processor
JPEG writer (the Z7 has no equivalent of the Z7II's event), and the stream
hook.

## Native calls for the JPEG ring and save (offline map)

A call-graph walk from the confirmed twins (543 Z7II/Z7 function pairs at
alignment ratio 0.7 or better), then nearest-twin offsets with a local search,
places most of what the ring and the full-press save call. Several land on
Z7 functions this repository's modules already use, which confirms them
independently: cache clean `0x101E9F39`, property read `0x104065A5`, file
open/write/close `0x1027C0DB` / `0x1027C049` / `0x1027BFCD`.

| Role | Z7 |
|---|---|
| JPEG part getter / component id | `0x1026F6AF` / `0x1026F701` (the Z7 part descriptor is 3 words, the Z7II one 4) |
| File object by id / path / release | `0x103F7D6D` / `0x103F80CF` / `0x103F7A4D` |
| File object prepare / write / metadata invalidate | `0x103F7E1D` / `0x103F7F07` / `0x103F815B` (the first map said `0x103F8151`, which is inside that function) |
| Reservation rollback / metadata refresh | `0x1031DCD5` / `0x1035FE93` (instruction-for-instruction twins of `0x105070FD` / `0x1055E1A1`) |
| Still-file finalizer (emits `0x041E0002`) | `0x1026FADD` |
| DCF id kind / status | `0x103098CF` / `0x10309939` |
| FS mapping mutex lock / unlock | `0x101641FB` / `0x101641DD` |
| Exposure id reserve | `0x1031E397` |

Not mapped yet: the DMA copy, the foreign-address map, the image pool
(alloc/free/query) and DCF-id validation. The pixel merge already allocates large buffers from the native heap,
which may stand in for the pool.

## Writer request layout (Z7, from the writer code)

Matching the Z7 writers (`0x100AAD54` file, `0x100AAFE0` card) against their
Z7II twins instruction by instruction gives the fields a JPEG copy needs:

| Field | Z7 |
|---|---|
| owner, count (card) | request `+0xC`, `+0x7C` |
| card entry n / its record / result byte | request `+0x90*n-0x10` / entry `+0x30` / entry `+0x8C` |
| file count / entry n / its record | request `+0x2C0` / request `+0x90*n+0x238` / entry `+0x30` |
| owner context / destination byte | owner `+0x3A4` / context `+0x249E` (0 card, 1-2 RAM) |
| card / file lease, released with `0x10129155` | owner `+0x330` / `+0x340` |
| done notify | `[0xA188D78C+0xC](0x041A0002, result)` |

Burst control: start with `0x101ECFB0(request, callback)` (upstream's
pre-capture request is a continuous H+ request with an 8-frame quota); stop
with `0x101ED3DF(&mode)`, the twin of upstream's stop call, which stops only
while the capture state (`0x101EDEF7`) reports a continuous burst. No Z7
equivalent of upstream's DMA chunking routine was found; the camera log will
show whether a CPU copy is enough.

## Step 1: read-only writer log (`d5e4167f`, prepared)

| Candidate | Value |
| --- | --- |
| Source | `z7-native-modules/plugins/lcd_precap_log_checkpoint.c` (`--precap-log`) |
| Module | 58,740 bytes, SHA-256 `d5e4167fed3d9fe3ca8a2cdbe61d09aea6b17b0de24a15f4c06533cc1c2dabbf` |
| Base | pixel-shift Nikon-menu build (everyday features plus pixel shift); no colour changes |
| Log | `A:\Z7PRE.DAT` version 2, fixed 70,696 bytes |

It hooks the file and card writer dispatchers and the pipeline notify, each
only over its stock entry. Each hook records its arguments, a timestamp and
96 words of the writer's request (card: `+0x0`-`+0x17C`; file: `+0x0`-`+0xFC`
and `+0x2A0`-`+0x31C`, where the Z7 keeps the file count and first record) or
of the notify argument, plus the owner, context, destination byte, leases,
id status and both counts, then jumps to Nikon's handler with every register
restored. (Version 1, `8d04120d`, copied only the first 96 words and would
have missed the file writer's record; it was never staged.) It never writes
Nikon's memory. The image-saved notice is not hooked: this build's shutter
sound and inverted playback already wrap it. The module's own worker writes
the file after three quiet seconds (at most every 10 s, 40 times per
power-on); it keeps the first 32 and the latest 128 events.

Decode the camera log with `tools/decode_z7_precap_log.py Z7PRE.DAT out.json`.

Offline: capture audit 160 checks including 7 for the log
(installs only over stock entries, every argument handed on unchanged,
Nikon's requests, owners and writer state untouched, waits for quiet, file
windows and derived fields byte for byte, first-32/latest-128 ring), display suite 277, emulator menus 59 twice,
repository tests 127. The merge (`de08429d`), Portra (`6db2dbbd`) and colour
probe (`fb8a2716`) builds still rebuild byte for byte.

**Camera check:** silent photography on, Continuous H (extended), JPEG (any
size) to one card. Take a single photo, then a burst of about 2 s, then hold
half-press for a few seconds without shooting. Wait 5 s before powering off,
then bring the card back. The log shows which writer path each JPEG takes,
how many events one frame produces, and the request layout needed to copy a
JPEG out before it is written.

## Step 2: shadow copy of three JPEGs (`c9730f20`, prepared, optional)

The hardest part of pre-capture is taking a JPEG out of Nikon's pipeline
before it is written. This build tries exactly that, read-only, on the first
three JPEG card jobs after power-on, and leaves Nikon to write every photo as
usual. It is the step-1 writer log plus the copy, so one camera session gives
both. If it misbehaves, step 1 alone (`d5e4167f`) still gives the log.

| Candidate | Value |
| --- | --- |
| Source | `z7-native-modules/plugins/lcd_precap_copy_checkpoint.c` (`--precap-copy`) |
| Module | 60,352 bytes, SHA-256 `c9730f2026e45ea784602218af5a2be97e50e49be9befa67dbe23d028c25a227` |
| Files | `A:\Z7PRE.DAT` (log), `A:\Z7PC1.JPG`-`Z7PC3.JPG` (copies), `A:\Z7PRC.DAT` (copy records) |

In the card writer hook, before Nikon's handler runs, it reads the job's
record (`request+0x90*n+0x20`), checks the DCF id kind is a JPEG export
(`0x103098CF` 0 or 3), the size word, and that the record is local to this
processor (`+0x34` at most 1). It then asks Nikon's own JPEG part getter
(`0x1026F6AF` with component ids from `0x1026F701`) for each part, cleans
(writes back, never invalidates) Nikon's cache lines for that part, and copies
it with its padding. The copy must add up to the record's size and start with
`FFD8`; otherwise it records why and copies nothing. Buffers come from Nikon's
heap once (three 16 MB buffers, or 8 MB), and are returned after the three
copies are saved or after ten minutes without a JPEG.

Offline: 174 capture checks, including 14 for the copy (allocation and
the 8 MB fallback, runs before Nikon's writer with arguments unchanged, never
writes Nikon's request, record or JPEG, exact JPEG and record file bytes,
three-job limit, heap returned, pass-through after release, skips for
non-JPEG, foreign-CPU, out-of-RAM and size-mismatch records, ten-minute
release).

**Camera check (optional, instead of step 1):** silent photography on,
Continuous H (extended), **JPEG normal or basic, size L** (copies are limited
to 16 MB). Take one photo, wait 5 s, then a burst of about 2 s, wait 5 s,
power off. Then compare `Z7PC1.JPG` with the first photo Nikon wrote: they should
match byte for byte, or differ only where Nikon's finalizer stamps the file
(a few EXIF bytes). The copy runs on Nikon's card task, so the first three
frames of a burst may be written slightly later than usual.

## Step 3: pre-capture v1 (`c24db7d1`, prepared, not camera-tested)

The whole feature in one build, written before the step-1/2 camera logs so
it can be tested whenever the camera is free. Every check that fails falls
back to Nikon's own behaviour for that frame: the photo is written as usual.

| Candidate | Value |
| --- | --- |
| Source | `z7-native-modules/plugins/precap.h`, `lcd_precap_checkpoint.c` (`--precap`) |
| Module | 64,648 bytes, SHA-256 `c24db7d162c1aa7be3d7b4cd05b59a948e0a01a949793dc4a46024777eb1c87f`, module ID `9A963B09` (Display settings > Extras > Version). Earlier: `8c639ffd`, `ae4a681f`, `f9bdb972`, `be6ea8f2` |
| Menu | Display settings > Extras > **JPEG pre-capture**: Off / 0.3 / 0.5 / 0.7 / 1.0 (seconds; not saved, Off after power-on). `Mem!` = not enough memory, `JPG!` = not JPEG-only |
| Files | saved frames under Nikon's own names (`A:\DCIM\...`) or `A:\PC_nnnn.JPG`; logs `A:\Z7PCAP.DAT`, `A:\Z7PRE.DAT` |

**How it works on the Z7.**

1. *Memory.* Turning it on takes up to eight ring slots from Nikon's heap,
   of the largest size that gives at least three (16, 12, 8, 6 or 4 MB), and
   always leaves one more block of that size free. If none does, the row
   shows `Mem!` and the log records how many blocks of each size the heap
   gave. JPEGs larger than the slot are left to Nikon. Turning it Off returns
   the memory.
2. *Burst.* With silent photography on, a half-press starts one continuous
   burst through Nikon's release call `0x101ECFB0`, the call pixel shift
   already uses on the camera. The request is `{mode 0, destination 0, no AF,
   +8 = 1, frames 8}`: the Z7 capture call stores `+8` as its continuous flag
   (`0x101ED28C`, checked against release mode `0x1319`), and Nikon's own
   remote burst (`0x10520ED4`) fills the same layout. Nikon keeps focusing
   from your half-press. Nothing starts while pixel shift is on, a menu is
   open or Nikon is already capturing.
3. *Hold-back.* The card task dispatcher (`0xA23435E4`) does what Nikon's
   dispatcher and card writer do (writer lock `0xA2343644`, the writer's
   checks, result byte, lease release `0x10129155(lease, 0xE)`, count to 0,
   done notify `0x041A0002`, flags `+0x78 |= 2`, aux `0x100AAE78`, unlock,
   done event `0xA234362C`) except the export `0x10324568` that writes the
   file; instead the JPEG is copied into the oldest ring slot through Nikon's
   part getter, 32 bytes per step when source and slot share word alignment
   (byte by byte otherwise). Only single-file JPEG jobs are held. A two-file request
   (NEF+JPEG) or a non-JPEG job is written by Nikon and ends the burst with
   `JPEG?` in the menu.
4. *Full press.* Consumed while the burst runs (Nikon does not start a
   second capture). The ring freezes; frames that arrive while you hold the
   button are written by Nikon as usual.
5. *Release.* The burst stops (`0x101ED3DF`, re-sent every 0.5 s while Nikon
   still reports a continuous burst, abandoned after 10 s). Once the writers
   are quiet, the held frames whose card job arrived within the window before
   the press are written in file-number order to the path Nikon reserved for
   them (file object `0x103F7D6D`, path `0x103F80CF`), or to `A:\PC_nnnn.JPG`
   if Nikon gives no usable path, with the file calls every log module uses.
   For a frame saved under Nikon's name the module then does what upstream
   does after writing: invalidate that id's cached metadata (`0x103F815B`)
   and reload it from the file (`0x1035FE93`). Held frames that were never
   written get their reserved numbers back (`0x1031DCD5`, twin of upstream's
   rollback). Each of the three is called only if its first instructions are
   Nikon's stock ones, and a build with `Z7_PCP_BOOKKEEPING 0` leaves them
   out. A half-press released without a full press saves nothing.

**Known limits of v1.** No DMA copy (a CPU block copy on Nikon's card task,
timed in the log). Saved frames are plain file writes rather than Nikon's
still-file finalizer, so even with the metadata refresh camera playback may
only list them after a power cycle; the log records whether each refresh
succeeded. The window is measured from when each card job arrives, which
trails the exposure by Nikon's pipeline delay; frames from that delay are
written by Nikon anyway, so the saved span is the window plus that delay.
JPEGs over 16 MB are written by Nikon rather than held.

Decode the log with `tools/decode_z7_precap_run.py Z7PCAP.DAT`.

Offline (`8c639ffd`, full gates): 196 capture checks including 36 for pre-capture (off by default with
Nikon's dispatcher unchanged; Extras row and its five values; eight slots
with headroom, five on a smaller heap, `No mem`; no burst without a
half-press, without silent photography, with pixel shift on or while Nikon
captures; one continuous request with the module callback; a held job
follows Nikon's writer order without the writer and is answered byte for
byte; ring holds the exact JPEG and Nikon's memory is untouched; copy failure
and non-JPEG or two-file jobs go to Nikon's writer; full press consumed and
frozen; later jobs go to Nikon; release stops the burst; save waits for
quiet and writes only the window, in number order, to Nikon's path or
`PC_nnnn`; log contents; re-arm only on a new half-press; half release saves
nothing; Off returns all memory; a three-slot ring keeps the newest three;
a burst that will not stop is retried then abandoned; a refused burst waits
for a new half-press). A deliberately wrong window in a throwaway build fails
the save check. Display suite 277, emulator menus 59 twice, repository tests
135. The merge, color probe, writer log and shadow copy builds still
rebuild byte for byte.

Offline (`ae4a681f`, scoped gates, `tools/run_z7_scoped_gates.py`): only
pre-capture functions changed (7 changed, 2 added, 574 unchanged), so the
pre-capture section ran, now 47 checks: the four new ones cover unaligned
parts copied exactly by the byte path, metadata invalidated and refreshed
for a frame saved under Nikon's name (not for `PC_nnnn`), rollback of exactly
the dropped frames' numbers (and of every held number when no full press
follows), and no bookkeeping call when Nikon's code words differ. Unit tests
136; the four frozen builds rebuild byte for byte.

**Camera run 1 (`ae4a681f`, Nov 30): `No mem`.** The row could not get
three 16 MB slots from the camera's heap, and that build logged nothing on
the failure. The value was also clipped: the value box is exactly as wide as
"Card" in Nikon's font (x 615-689 on the emulator frame, 75 px), and "No
mem", "0.3 s" and even "0.3s", "Mem?" and "JPG?" (76 px) are wider.
`f9bdb972` tries smaller slots, writes `Z7PCAP.DAT` (v3, with the heap probe) even
when it refuses, and uses values measured in Nikon's font with
`tools/measure_z7_menu_value_width.py`: Off 55 px, 0.3/0.5/0.7 56, 1.0 55,
`Mem!`/`JPG!` 70. Scoped gates: 49 pre-capture checks (new: 8 MB fallback,
heap probe logged on refusal, every value the row can show), display suite
277 and emulator menus 59 (the values are inlined into the menu renderer),
unit tests 136, frozen builds byte for byte.

`be6ea8f2` (Dec 1, overnight) adds the Version page (FIRMWARE_VERSION.md) and
`Z7_VALUES_FIT_CARD`: every module menu value now fits inside "Card"
(MENU_VALUE_WIDTHS.md). Scoped gates (menus, pixel shift, merge and sound
changed): capture audit 208, display suite 277, emulator menus 59, unit
tests 136, frozen builds byte for byte.

`c24db7d1` (Dec 1) also fixes a latent crash in the Pixel shift shooting row of
the Photo shooting menu (its event list was copied without Nikon's
terminator; see LCD_PIXEL_SHIFT_CAMERA_TEST.md) and adds the label rebind
for that row's blank name. Scoped gates: capture audit 208, display suite
277, emulator menus 59, unit tests 136, frozen builds byte for byte.

**Camera check** (when convenient; the step-1/2 logs are no longer needed
first, but `Z7PRE.DAT` is written by this build too):

1. Silent photography on, Continuous H (extended), **JPEG normal or basic,
   size L**, one card.
2. Display settings > Extras > JPEG pre-capture: **0.5**.
3. Half-press for about 2 s (the camera should burst silently with nothing
   written yet), then press fully for about 1 s, then let go.
4. Wait 10 s, then half-press for 2 s and let go without a full press.
5. Wait 10 s, power off, bring the card back.

Expected: about 0.5 s worth of frames from before the press plus the frames
taken while it was held, nothing from step 4. If the camera stops responding,
power-cycle it; the build changes nothing that survives a restart (the menu
starts at Off).

## Step 4: ring in Nikon's image pool (`ef82b109`, camera-tested: memory succeeds, capture refused)

**Camera run of `c24db7d1` (Dec 1):** the Version page read `Module 9A963B09`.
Choosing 0.3 showed `Mem!`. `Z7PCAP.DAT` recorded the native heap probe
16 MB x0, 12 MB x1, 8 MB x1, 6 MB x2, 4 MB x3: the heap (`0x1016FE39`) has
only about 12-16 MB free, so no ring of full-size JPEGs fits there. (0.5,
0.7 and 1.0 then also read `Mem!` because the error stayed set until Off.)

**Fix:** the ring now leases its slots from Nikon's image pool, as upstream
does (pool `0xF` on the Z7 II). Z7 twins, matched instruction by instruction:

| Z7 II | Z7 | Role |
|---|---|---|
| `0x10298BEB` | `0x100D85A9` | lease (owner, pool, bytes) -> record {owner, node}, node {address, capacity} |
| `0x10298C61` | `0x100D85F3` | return (record, pool) |
| `0x10298CBD` | `0x100D8655` | free blocks of a size (pool, bytes); Nikon calls it without a lock |

The Z7 numbers pools one higher from pool 7 up: Z7 II pool `0xF` is Z7 pool
`0x10` (Nikon's callers ask both for the same 62/60/4 MB blocks). The pool
table at `0xA1F1D98C` (0x68 bytes per pool) gives pool `0x10` as
`0xB5F00000`, 0x1CDD6000 bytes (462 MB).

Rules in `precap.h` (`Z7_PCP_POOL`): up to eight slots of the largest size
(16/12/8/6/4 MB) while more than three blocks of that size stay free; never
the lease that would take Nikon's last free 87 MB block (Nikon checks for one
at `0x10125A12`); each function is called only if its first two code words
are the stock ones; a lease whose record or node does not look as expected
is returned at once. Choosing another value after `Mem!` tries again. The
CPU block copy writes into the leased block; the file write cleans the cache
per 256 KB chunk as before. Log version 4 adds the pool's free 16 MB blocks
before leasing, free 87 MB blocks before and after, and the pool base.

**Emulator (module worker, not a diagnostic call):** with pre-capture set to
0.3 the worker leased eight 16 MB slots at `0xCA8E2000`-`0xD1C57800`, the
block was writable, the pool had 28 free 16 MB blocks and five 87 MB blocks
before, three after; Off returned every lease. A diagnostic call of the
lease from a paused, arbitrary task stopped the emulator, as expected for a
call that takes a lock from a foreign context.

Scoped gates (changed: pre-capture memory, menus from shared source):
pre-capture audit 53 (8 new pool checks), display suite 277, emulator menus
59, unit tests 137, frozen builds byte for byte.

**Camera check:** as for step 3 above, plus: Version reads `Module E46A1AA8`;
choosing 0.3 must show `0.3`, not `Mem!`. Open questions only the camera
answers: whether the CPU may write into pool memory at full speed, whether
the burst is slowed by eight leased blocks, and where the JPEG parts live
(the copy now also accepts sources inside pool `0x10`).

## Step 5: narrow AF-admission bypass (`--precap-admission`, camera-tested Dec 1: refused)

The saved Dec 1 run log (`.private/camera-runs/20261201-precap-06-run1/`)
confirms eight 16 MB slots, 28 free 16 MB blocks before leasing, five free
87 MB blocks before and three after, seven requests returning `0x1C`, no
release callbacks and no held frames. The owner reports no pre-capture
frames and approximately six ordinary shots per second while fully pressed.
The log does not identify which admission check refused the request.

The original C 3.80 entry `0x101ECFB0..0x101ED3DE` returns `0x1C` when any
of these predicates fails:

| Predicate entry | Required value | Role |
|---|---|---|
| `0x101EDEF7` | 0 | capture state |
| `0x10061203` | 0 | input/AF mask; upstream's corresponding redirected call |
| `0x10060E11` | 0 | input busy word |
| `0x10062485` | 0 | input state byte |
| `0x10060357` | nonzero | release readiness |

The first refusal is not proven to be the AF mask. The Z7II upstream copy
also has other local-control handling; this Z7 experiment ports only the
entry's AF predicate, not that broader bypass.

Build with `tools/build_z7_lcd_volatile.py --precap-admission --output PRIVATE_DIR` (built as `--precap-af`; renamed `--precap-admission` on December 2 because the cloud branch uses `--precap-af` for pre-capture plus AF-area buttons).
This profile includes `precap_af.h` and relocation metadata, with no Nikon
instruction bytes in the public source. Before its first request, it checks
the complete entry with FNV-1a and verifies the external literal, then copies
the entry into aligned module RAM. This is a fingerprint guard, not a
cryptographic integrity guarantee. All 78 BL/BLX calls go through aligned
absolute veneers with their original target/state, except offset `0x64`,
which calls the owned AF-mask wrapper. Internal branches, TBB tables and
embedded literals retain their bytes and PC alignment. One external literal
is copied to its original relative offset. Cache publication follows the
existing SD host loader's clean/barrier/invalidate sequence.

The wrapper changes only mask **1** to **0**, while the module is synchronously
making its own request, the ring and running state are present, pre-capture
is enabled, the physical half-press is held without full-press, and the
existing readiness checks still pass (no pixel job, movie, playback, menu,
foreign native capture or release slot; silent enabled). Other masks and
all four other busy gates remain native. No native entry, global AF mask,
AF setting or callback slot is patched by this bypass. Ownership clears on
every normal return. Guard failure refuses capture rather than falling back
to an unguarded copy.

Log **v5** extends each generation from 64 to 96 bytes: five predicate
snapshots, raw AF mask at the actual check, allowed-bypass count and prepare
result. Snapshots are diagnostic reads before entry, not an atomic record
of the short-circuiting native checks. Existing v1-v4 decoding is retained.

Candidate `.private/builds/20261201-precap-af-03`: 66,376 bytes, SHA256
`b6283c2c8654d061af9009c50f1f8d187561b7a968a4c3aeb7ac5b7309f805dc`,
Version page **Module CD080468**, reproducible build. Exact binary passed
**178 scoped pre-capture checks**, including **125 new AF checks**: all 78
call veneers, complete call coverage, unchanged internal instructions/tables,
ROM corruption rejection, original/copy busy-gate comparisons, successful
entry completion, other AF masks and ownership exclusions, real worker routing
and v5 diagnostic serialization. Subordinate native services, capture completion,
storage and time are supplied. The older ring/writer checks supply the capture
result; the new AF tests execute both original and copied entry instructions.
Repository tests: **138 pass**. Four frozen profiles rebuild byte-identically;
the existing `--precap` also rebuilds exact `ef82b109`. No menu rendering changes
were made, so new QEMU/visual and full pixel-shift/merge audits were not repeated.
Source-safe summary: `evidence/20261201-precap-af-candidate.json`.

No card write, installation or flash is authorized
by this build task. This is the first pre-capture profile to execute a relocated
Nikon entry; instruction tests cannot establish physical cache publication,
AF/capture concurrency, sustained JPEG throughput or successful recovery.
If a later camera trial is approved, preserve `ef82b109` and the card's logs,
review the exact new module/hash and restoration script first, and test one
half-press request before broader use. Restart loads pre-capture Off; restoring
the previous module requires a powered-off camera and the card on the laptop.
A restart/restoration is a plan, not a physically verified recovery guarantee.

## AF candidate staged December 1

Owner authorized staging: "stage it and tell me exactly what to do".
Exact candidate `b6283c2c` / Module **CD080468** is now active on the identified
Sony card, with full readback and safe eject verified. All 836 existing files
were preserved. Previous pool module is `Z7APP.LCD-PRECAP-06.disabled`;
previous logs are `Z7PCAP-BEFORE-AF.DAT` and `Z7PRE-BEFORE-AF.DAT`.
Everyday fallback remains `Z7APP.LCD-EVERYDAY-8DCE.disabled`.
No firmware update, commit or push was performed. Camera result is pending.
Frozen assessment and one-trial instructions: [PRECAP_AF_CAMERA_TEST.md](PRECAP_AF_CAMERA_TEST.md).
Private staging record: `.private/card-staging/20261201-lcd-precap-af-01/staging.json`.

## Step 6: owned half-press (`--precap-owned`, `aa9ef65c`, camera Dec 2: never owned a half-press)

The AF-admission run showed that bypassing one predicate is not enough: once
Nikon has processed the physical half-press, its input state blocks the
capture entry. `--precap-owned` instead keeps Nikon from seeing that
half-press while pre-capture owns it. The module takes the half-down edge
(both half callbacks are verified against their stock bindings before
input is published), starts the burst through Nikon's **unmodified** entry
`0x101ECFB0` with the upstream normal request (AF selector 2, so Nikon's
SDK runs AF), freezes on the full press, and forwards the matching full-up
and half-up edges to Nikon once native capture has drained, so Nikon never
stays half-pressed (the Nov 27 lock-up came from swallowing only the
half-up). A full press that arrives before the burst runs is consumed and
counted, never turned into an ordinary capture. If Nikon refuses, the
owned half-press is still finished. Log v6 records the five admission
predicates per request and the input balance.

ROM execution (`tools/audit_z7_capture_admission.py`, real getters, setters,
callbacks and capture entry, supplied OS/AF services): 70 checks pass on the
merged tree (Dec 2), including the camera failure reproduced (Nikon's own
half-press makes the stock entry return `0x1C`) and the owned path admitted
by the stock entry, balanced up edges, refusal and disable paths. Capture
audit and unit tests passed for this build; no menu code changed.

Camera unknowns: whether AF selector 2 focuses as a half-press would, the
burst rate and copy time, and that the deferred up edges leave Nikon idle
in every case. Power-cycling restores Nikon's input (pre-capture starts Off).

**Camera run (Dec 2): no effect.** The owner set Pre-capture to 0.5 s in
JPEG, half-pressed about 2 s, then full-pressed. The camera shot about eight
ordinary JPEGs (`DSC_8758`-`DSC_8765`) and `Z7PCAP.DAT` stayed byte for byte
the pre-staging copy. This build writes its log only after it owns a
half-press or requests a burst, so no half-press passed the ownership checks
in `z7_pcp_owned_half`. Those checks were silent, so the run cannot tell
which one failed. The leading suspect is the requirement that the body-input
word `0xA238C22C` and the input-busy word `0xA238C284` both read zero at the
half-down edge. The Dec 1 logs showed them nonzero once Nikon had the press.

## Step 7: owned half-press with diagnostics (`--precap-owned`, log v7, `28f200dc`, camera Dec 2)

Same behavior as step 6, plus log version 7:
- Each half callback the input hook sees (ring of 16) is logged with its
  kind (half-down / half-up). Each failed ownership check sets one bit of
  `why`, for example bit 15 for the body-input word and bit 16 for the
  input-busy word. The entry also records the raw switch word `0xA1F90AA4`,
  both input words, the ring state, window, error, capture byte and the
  stills-mode query.
- Hook counters: whether the input hook was published, the dispatch count,
  the number of half callbacks seen, and the times the ring became ready.
- A log is written as soon as the ring is allocated, so every enabled run
  leaves one.

A refused half-down is still forwarded to Nikon at once, so the camera
shoots normally. The ROM admission audit now has 73 checks, including a
refused half-down that is forwarded and logged with bits 15 and 16. The log
reader decodes v7 (`tools/decode_z7_precap_run.py`).

**Camera run (Dec 2): cause found.** The input hook was live: 1017
dispatches and 11 half callbacks. No half-press was owned. Every half-down
was refused because the switch word `0xA1F90AA4` still read released (`0x200`)
when the callback ran. Two were also refused for other reasons: one with a
menu visible, and one with input-busy 1. Every half-up saw the switch word
still pressed (`0x80000200`, or `0xC0...` after a full press), body-input 1 and
input-busy 4/5. So the switch word lags the callbacks. The callbacks
themselves are right: holds of about 4 s match the owner's 2 s half plus
1 s full press. Nikon's input words are clear at the down edge, so the
step-6 design holds.

## Step 8: trust the half-press callback (`--precap-owned`, `8c4fa639`, camera Dec 2)

While pre-capture owns a press, the owned flag (set at the half-down
callback, cleared at the half-up callback) is the held state. The switch
word no longer refuses ownership; bit 5 is still logged. It no longer gates
the burst start or ends a running burst. Re-arming needs both the switch
word released and no owned press. Non-owned builds are byte for byte
unchanged (`ef82b109`, `a71f64e6`, `b6283c2c`). The ROM admission audit (77
checks) replays the camera's lagging switch word. A half-down while the
word reads `0x200` is owned and starts the stock capture entry, and a
half-up while it still reads pressed ends the burst and forwards one
half-up. The new checks fail on `28f200dc`.

**Camera run (Dec 2): first accepted bursts; nothing held; buffer stuck.**
The owner reported that pre-capture "finally" started, but only with AF-ON
released, and that afterward the frame buffer never emptied until a power
cycle. This happened twice. The log covers only the last power-on:
- The module owned 8 half-presses. Nikon's unmodified capture entry accepted
  two bursts (result 0): one ran its 8 frames, and the other ran about 5 s
  until the full press. This is the first time the original Z7 ran the
  pre-capture burst.
- No frame was held. All 20 burst JPEGs went to Nikon's writer, and all 56
  new JPEGs on the card are ordinary files.
- The next three requests returned `0x7`. In the ROM, `0x101EC02A` returns
  7 when status bits 1-2 of a capacity query are set.
- With AF-ON held, every half-down was refused and forwarded to Nikon (switch
  bit `0x00200000`, input-busy 1). That matches the owner's AF-ON note.
- The pass-through path matches Nikon's dispatcher `0x100AB0AA` instruction
  for instruction: lock, writer `0x100AAFE0`, aux `0x100AAE78`, unlock `0x32`,
  done event.

Leading suspect for the stuck buffer: the ring kept 8 x 16 MB of image pool
0x10, Nikon's buffer memory, for as long as pre-capture was on. Leasing it
took Nikon's free 87 MB blocks from 5 to 3.

## Step 9: ring leased per burst, hold reasons logged (`--precap-owned`, log v8, `97880129`, camera Dec 3)

- Enabling pre-capture only probes the pool, so Mem! still shows at once,
  and then returns it.
- The ring is leased when an owned half-press is admitted and goes back to
  Nikon's pool as soon as each burst has drained. A refused burst returns it
  at once. Too little pool at the press shows Mem!, starts nothing, and still
  forwards the press's half-up.
- Log v8 records per burst Nikon's free 87 MB blocks before leasing, after
  leasing and after returning the ring. It also records card jobs seen while
  not holding, hold attempts, a bit per hold-refusal reason (request,
  multi-file, owner, context, destination, kind, no ring, and each copy
  failure), and the first refusal's n, destination, kind and size.
- Non-owned builds are byte for byte unchanged.

**Camera run (Dec 3).** The owner reported that pre-capture worked once,
after several 2 s holds, and then stopped working.
- Two bursts were accepted. Nothing was held: every hold attempt was refused
  at the size check.
- In the card record (`request+0x90*n+0x20`), the JPEG size is at `+0x10`.
  It matched the written files byte for byte (`DSC_8852`-`DSC_8855`), and
  `+0x14` was always 0. The code read `+0x18`/`+0x1C`/`+0x34`, which hold
  other values on the camera.
- Nikon's free 87 MB blocks were 5, 3, 3 across the first burst (before,
  leased, after) and 3, 2, 1 across the second. After that, the pool had no
  free 16 MB block and every press showed Mem!.
- In the ROM, `0x100D85F2` frees a record at once only when the byte at pool
  table `+0x20` is nonzero. Otherwise it queues the record on the list at
  `+0x24`, and the count function adds that queue. So per-burst returns stay
  pending.

## Step 10: camera record layout, one 5-slot ring (`--precap-owned`, log v9, prepared)

- The copy reads the JPEG size at record `+0x10` and requires `+0x14` to be 0.
  Nikon's part getter still supplies the parts, and their sum must equal the
  size and start with FFD8.
- The ring is leased once, when pre-capture is enabled, and returned when it
  is turned off. It is 5 x 16 MB, which covers the 1 s window at about 4.5
  frames/s and is 48 MB less than before.
- Log v9 records per burst Nikon's free 87 MB blocks at start and end, pool
  table words `+0x20..+0x2C` at start and end, hold reasons, and the first
  refused JPEG's size.
- The capture audit's card fixture now uses the camera record layout, and
  its hold-and-save checks pass on it.
- Non-owned builds are byte for byte unchanged.

## Next steps

**AF camera trial result (Dec 1): failed; do not repeat this candidate.**
Owner followed the trial exactly and reports no pre-capture, same visible result
as the prior run. The card's active module hash matches `b6283c2c`; new v5 logs
were copied with readback verification to
`.private/camera-runs/20261201-precap-af-01-run1/`. Both recorded requests
returned `0x1C`, with zero callbacks and zero held/passed frames. Pool allocation
again succeeded: eight 16 MB slots, 28 free before, 87 MB blocks five to three.

| Generation | Capture state | AF mask | Input busy | Input flag | Release ready | AF bypasses | Prepare |
|---|---|---|---|---|---|---|---|
| 1 | 0 | 1 | 4 | 0 | 0 | 1 | 0 |
| 2 | 0 | 1 | 5 | 0 | 1 | 1 | 0 |

The runtime copy passed its fingerprint guard, entered the replacement AF
predicate and admitted mask 1 once on each request. Thus the AF-only bypass
was insufficient. The next native busy predicate `0x10060E11` reads the word
at `0xA238C284`, which was nonzero in both snapshots. The release-ready query
also returned zero in the first snapshot. Snapshots precede the entry and are
not atomic proof of each later predicate value; the actual AF observations
do establish that the entry reached and passed that check.

Do not extend the bypass to arbitrary busy values or force release readiness.
Next offline work: trace the writers/ownership of `0xA238C284` (values 4/5),
derive the Z7 counterpart of upstream's local-control ownership exclusions,
and explain the release-ready difference. The ordinary JPEGs were not held;
a delayed playback refresh cannot account for the missing pre-frames here.
The logs are preserved. Owner subsequently approved restoration with "go ahead".
The guarded restore script saved all five trial logs, parked this failed build
as `Z7APP.LCD-PRECAP-AF-01.disabled`, and restored the exact everyday `8dcee0e0`
module. Active and parked module hashes and card identity were verified;
safe eject was verified. Record:
`.private/card-staging/20261201-lcd-precap-af-01-restore/restore.json`.
No new trial is staged, and no firmware was flashed.

1. **Resolve the additional input-busy ownership offline before another trial.** The existing runs answered memory allocation and AF-copy execution but not accepted capture/writer operation. Future logs must answer
   what the step-1/2 probes would have: the writer path, whether the JPEG
   parts are in this processor's RAM (held frames count up), copy time per
   frame, and whether Nikon accepts the continuous request and the stop.
2. **Fixes from that run**, then the remaining upstream pieces: DMA if the
   block copy still slows the burst, Nikon's still-file finalizer for saved
   frames if playback does not list them, and a window measured from the
   exposure rather than from the card job.
3. **Menu placement.** Move the switch from Display settings > Extras into
   the Photo shooting menu next to Pixel shift shooting, as upstream has it.
   That needs a second custom native row with its own label, the mechanism
   behind the blank Pixel shift label, so that bug is fixed first.
