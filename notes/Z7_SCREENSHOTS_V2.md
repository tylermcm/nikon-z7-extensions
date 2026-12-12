# On-camera screenshots, version 2 (Z7 C 3.80)

Status: **v2 plus playback JPEG built and checked offline. Not run on the camera.**

## Combined test profile (December 11, 2026)

`--wonderlantern` (and its `--native-placement` alias) now includes the
complete screenshot v2 / playback JPEG feature, a16 subject tracking and
d18 composition reference through `lcd_screenshot_checkpoint.c`. The
separate `--screenshot` entry point remains available. Capture stays inert
without `A:\Z7SHOT.ON`; the combined profile does not create that file.
The startup splash remains a separate profile.

f2 AF-area mode and d18 previously reserved the same text slots. When d18
is compiled, f2 now uses slots 215-216, leaving d18 at 212-214. The shared
f10 input wrapper calls the screenshot handler before remapping and always
forwards Nikon's callback. Screenshot capture reads the switch words without
consuming Fn1 or AF-ON; f2 continues polling those words on GUI updates.
The frozen screenshot is a memory copy, not a pause of f2 dispatch. A slow
copy can still affect physical press timing; the combined camera checklist
explicitly checks this interaction. The shared still hook keeps both the
JPEG completion handling and existing pose/pixel-shift handling.

See `Z7_TEST_COMBINED_01.md` for the exact combined artifact, checks and
owner test sequence. Historical results below describe their named builds.

Combined candidate: 172,184 bytes, SHA-256
`8676d00b9b48ded5509702edfc624d4d7c542b07603cc112dd8b8eaff350e357`.
`--wonderlantern` builds `combined-01` and `combined-final` are byte-identical;
each builder run also compiles/packs twice reproducibly. Fast screenshot
audit passes 66/66, f9 passes 149/149 (54 stock fingerprints), and f2 passes
18/18 compiled ARM tests. The two added f2 tests exercise unarmed forwarding
and screenshot confirmation through the real f10 wrapper, retaining Fn1 /
AF-ON switch bits and f2 apply/release behavior. Root units pass 313 tests
(22 skipped) before those two additions; all 18 f2 tests then pass separately.
The offline packet budget check passes (1,871,660 bytes image plus BSS),
which is a format/limit check, not physical memory or installation evidence.

Assisted QEMU loads this exact combined packet with the independently
validated display host (MAIN SHA-256
`24b2074559ca6089432011d98a72193f81e112c2621aee2aa0ed1359febfa7ce`).
One native f2 role-page capture verifies the added row and distinct f2/d18
labels. The final menu freeze check matches all 345,600 pixels to the QEMU
screen with zero channel difference. Its fixture supplies opt-in state and
scratch storage; the actual input hook and pixel-copy code execute from the
packet. Early probes sampled `SHOT_COPYING` before the copy finished and
reported no completed buffer; a bounded wait resolves that harness timing
issue without changing module code. Their reports are retained, not counted
as successful freeze checks. QEMU does not establish physical key timing,
popup behavior, card storage/JPEG acceptance or recovery. Graphify is
refreshed locally; generated graph and all binary/image evidence stay private.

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

## (d) Playback JPEG with DCF registration

**Stage 2 is implemented below.** The stage-1 and Stage A evidence is retained
for review; their earlier stop/blocked status is historical.

### Stage 1 research

**December 11, 2026: allocator entry found; JPEG implementation remains
blocked on the complete native file-object lifecycle.** No screenshot module
code was changed in this stage. The old claim that no allocator twin was
known is superseded below. Two old file-method addresses were incorrect;
do not use the earlier table as a callable API.

### Inputs and method

Worktree `WonderLanternZ7-shotjpeg`, branch `claude/z7-screenshots-jpeg`,
base `151f37f`. Read-only reference: the owner's MIT Z 7II code at
`screenshots-pr` (`458e527de85dc8bf8fa1cb4c3e5f454218ec880c`), particularly
`extensions/plugins/screenshots/playback.h`, plus the existing original-Z7
pre-capture and pixel merge code. No GPL implementation was copied.

The stock input is the existing private Z7 C 3.80 container, SHA-256
`07cf19513ada5b770caec4cfc3531a6734c48aede28dcec037f0f8374ef441a2`.
The repository's `extract_eg` decoder gives MAIN without its CRC, SHA-256
`e6df1764323fb1c287159dd3ce1c84ac93c72b96ba6eb09c070295c093fecbff`.
Private stock and toolchain access uses directory junctions in this worktree.
Disassembly and decoded input remain in `.private/research/` here.
The preexisting Graphify graph was consulted for `z7_pcp_path` and
`z7_pcp_save`; source and the original instructions were checked directly.

Existing writers are not an allocation precedent for screenshots:

- `pixel_merge_job.h` reconstructs paths from the already captured NEFs'
  DCF keys and uses the camera-tested plain file API. Its merged outputs
  are not freshly reserved, registered playback JPEGs.
- `precap.h` retains identities reserved by Nikon's capture pipeline. Its
  save uses ordinary create/write/close, then optional invalidate/refresh;
  it explicitly does not use the still-file finalizer. It cannot establish
  the standalone screenshot writer's complete lifecycle.
- `raw_probe.h` uses its own recorder file numbering. That numbering does
  not reserve an ordinary still-photo DCF identity.

Addresses below are Thumb entry pointers (odd), except call sites, which
are instruction addresses (even). Confidence applies to the stated role
and argument shape, not hardware behavior.

### Card-specific allocator: high confidence at the entry boundary

Z 7II `0x10507991` twins to **Z7 `0x1031E547`**, immediately after the
current-card allocator at `0x1031E429`. Both entry variants lead to the
same Z7 core `0x1031D4A7`. The card-specific entry is:

```c
uint32_t reserve(uint32_t card, uint32_t operation,
                 void *flags, const void *date,
                 const void *spec, void *result);
/* r0..r3, then spec/result at caller SP+0 / SP+4. */
```

For a single JPEG, the reference shape is operation 2, `spec[0]=1`,
format byte `spec+8=0`, and 64-bit byte count at `spec+16`. The Z7 size
reader `0x10253C8B` confirms a 16-byte specification stride, format at
`+8`, and size pair at `+16`. `flags` and `date` must both be nonnull even
though operation-specific use of date still needs full-path validation.
Success is **`0x04390080`**, not the Z 7II `0x043A0080`.

The entry calls card context lookup `0x1031FCB1`, then takes the native
DCF mutex with `0x10262FB3` at `0x1031E578`. It initializes result count,
per-entry count and placeholder identity, snapshots the card context with
`0x10251DBF`, calls the allocation core at `0x1031E5C8`, unlocks with
`0x10262FFB` at `0x1031E5D0`, and invokes reservation publication
`0x1031D639` only on success, at `0x1031E5E6`.

**Result layout differs:** Z7's repeated result entries have a 16-byte
stride (`0x1031D508`, `0x1031D652`), versus 12 bytes on Z 7II. The single
result begins `{count, entry_count, id, ..., extra}` with the ID at `+8`;
the Z7 wrapper also initializes `+16` to zero. A Z 7II result struct must
not be copied unchanged.

Cross-checking stock callers found direct card-specific calls at
`0x1013C728` (operation 6), `0x10270734` (operation 5), `0x10310936`
(operations 3/4), and `0x104118E4` (operation supplied by caller).
The ordinary-photo path at `0x103108F8..0x10310902` supplies operation 2
to the current-card entry `0x1031E429`, rather than directly calling the
card-specific entry. This independently ties operation 2 to ordinary
capture while preserving the distinction between the two wrappers.

### Finalization and completion: corrected signatures

| Role | Z7 C 3.80 | Evidence and confidence |
| --- | --- | --- |
| Object by DCF ID | `0x103F7D6D(id)` | Existing map confirmed; native wrapper takes file-object lock, calls lookup `0x103F7151`, unlocks. High. |
| Object path | `0x103F80CF(object)` | Existing mapping retained; not executed in this stage. Medium. |
| Prepare/open object | **candidate `0x103F7E21(object)`** | Structural twin of Z 7II `0x10567CAF`: command `0x301`, tail call `0x103F85B3`. The old `0x103F7E1D` points at `mov r0,r4` in the previous function's epilogue. Entry location high; complete open semantics unverified. |
| Two write methods | **candidates `0x103F7F01`, `0x103F7F1D`** | Both dispatch through `0x103F7387`. Their literals select `0x1027C049` and `0x1027C3A3`, respectively. The old `0x103F7F07` lies inside a 32-bit instruction. Exact method/descriptor pairing and failure ownership still require validation. |
| Release object | `0x103F7A4D(object)` | Existing map; called by the actual finalizer on both success and failure. High for the call relationship; release internals are a supplied probe boundary. |
| Finish object size/state | `0x103F7E33(object, ignored, size_low, size_high)` | Actual finalizer invokes it; stores the 64-bit size at object `+0x18`, invokes the underlying file operation and object-state update. High argument shape; downstream behavior not executed. |
| Still-file finalizer | **`0x1026FADD(object, id, size_low, size_high, status)`** | Five arguments, not Z 7II's three. Only direct caller found at `0x1026F89A`, loads ID from record `+0`, size pair from `+0x10`, and places write result/status at SP+0. High. |
| Completion dispatch | `0x1027F8CD(event, payload)` | Finalizer calls at `0x1026FB58`; dispatcher loads callback word **`0xA18D2750`** and tail-calls it. High. |
| Completion consumer | stock `0x104DB211` | Existing callback mapping; reads ID and flags and calls index path `0x102753D7`. Its full index/metadata ordering was not executed. Medium. |
| Invalidate / reparse | `0x103F815B(object)` / `0x1035FE93(id)` | Existing pre-capture mappings, not revalidated end to end in this stage. Medium. |
| Reservation rollback | `0x1031DCD5(id)` | Existing mapping; rollback under partial open/write/finalize has not been established by this stage. Medium. |

For success (`status=0`), the finalizer passes the supplied 64-bit size to
`0x103F7E33`, releases the object, checks the native card flush policy
(`0x1031F0EF`), flushes via `0x103F7EFD` when required, then emits
**`0x041E0002`**. Its stack payload is **three words / 12 bytes**:
`{id, 1, 0}` for JPEG kind 0, `{id, 0, 0}` for kind 3. There is no
Z 7II capture-context argument or `+0x2864` timestamp conversion here.
Copying the Z 7II five-word deferred-notice buffer would over-read this
Z7 stack payload.

For nonzero status it calls `0x103F7B99(id)`, finishes with a zero size,
releases, and suppresses the completion notice. A failed finish or required
flush changes the return to 3 and also suppresses notification. Return 0
therefore proves only that these native steps accepted their results;
it does not establish successful metadata reparse or playback listing.

### Executed checks and stage gate

`tools/audit_z7_screenshot_dcf.py` executes the **original stock allocator
entry and original stock finalizer**, including ID bitfield helpers, with
supplied service boundaries. Run:

```text
python tools/audit_z7_screenshot_dcf.py --stock-main .private/research/z7-main.bin --output .private/research/dcf-entry-audit.json
```

**17/17 checks pass:** six-argument allocator forwarding; lock/core/unlock/
publication order; initial result fields; ID at `+8`; null flags/date
refusal before locking; core-error propagation without publication;
five-argument finalizer; both halves of size; release before completion;
three-word JPEG/kind-3 payloads; abort and completion suppression on write,
finish and flush errors. The tool checks stock MAIN's SHA-256 first.

**Evidence is not yet solid for enabling the complete writer. Stop after
stage 1, as requested.** The tests supply the allocation core, file-object
operations, flush and notification consumer; they do not demonstrate real
operation-2 number advancement, collision handling, stream descriptor
interpretation, partial-write rollback, or index behavior after metadata
invalidation/reparse. In particular, the invalid old prepare/write entry
addresses mean the old map cannot stand in for that missing evidence.
This is an offline evidence gap, not a requirement to test a camera.

Before stage 2: execute the native allocation core with a synthetic card
context/number map (including rollover, collision and failure); resolve the
`0x103F7387` write dispatch and the Z7 descriptor layout; verify object open,
finish and rollback ownership on every partial-failure path; then trace the
actual 12-byte completion consumer through invalidate/reparse/replay.
Only after that should the MIT encoder be adapted to 4:2:2, streaming 3x
main, thumbnail and MPF previews from the existing single buffer.

Repository unit tests: `python -m unittest discover tests`, **292 run, OK
(22 skipped)**, 74.7 s. `git diff --check` passes. The local Graphify code
graph was regenerated after adding the audit tool (10,539 nodes / 26,672
edges); generated output remains ignored. Extraction reported existing C
parse limitations, so the graph is navigation aid, not validation.

No JPEG candidate, module build or changed-module screenshot audit was
produced in stage 1. The historical build/audit table below belongs to
unchanged version 2 and is not validation of a playback JPEG implementation.

## Stage A continuation: native save lifecycle (December 11, 2026)

The three entry-map gaps above are now settled for an offline implementation.
`tools/audit_z7_screenshot_dcf.py` now executes the ordinary stock JPEG saver
`0x1026F79F`, including its real open/write wrappers, finalizer and completion
consumer. **37 checks pass** (`.private/research/dcf-full-audit-02.json`).
Filesystem calls, card/map storage, object-state storage, JPEG metadata parser
and index storage remain supplied boundaries. This is not physical I/O or
camera playback validation. The stage-1 stop decision above is historical.

| Step | Native call-site evidence | Z 7II screenshot reference comparison |
| --- | --- | --- |
| Reserve | Ordinary capture `0x10310902` calls current-card operation-2 entry `0x1031E429`; card-specific `0x1031E547` forwards to the same core `0x1031D4A7`. `0x1031D4BE` chooses unused identity via `0x10253DC3` / `0x10261255`; `0x1031D546` reserves the card entry via `0x10251E27`. Number publication is `0x1031D5D0` / `0x1031D5E4`. Core errors remove previously reserved entries at `0x1031D606` and clear result count at `0x1031D622`. | Same operation 2 and specification; Z7 result stride remains 16 bytes. Use card-specific wrapper, never guess the next name. |
| Get object | Save `0x1026F818` calls `0x103F7D6D(id)`. Lookup `0x103F7151` obtains a referenced object with path, descriptor and state; unavailable objects cause the native abort path. | Same ownership as `0x10567C09`. |
| Create/open | `0x1026F822` calls `0x103F7E21`. Its third internal argument is callback **`0x102D8517`**, not zero. `0x103F733C` invokes that callback; `0x102D8526` calls FS create `0x1027C365(path,0x301)` and stores handle at object `+8`. | Twin of `0x10567CAF`; corrected and executed, no longer a candidate. |
| Get JPEG parts | `0x1026F88C` calls part loop `0x1026FBF3`; `0x1026FC24` gets a **three-word part `{address,bytes,padding}`** from `0x1026F6AF`. | Z 7II has a different part/stream descriptor abstraction. |
| Write | `0x1026FC40` calls `0x1026FCE5`; at `0x1026FD26`, it invokes **`0x103F7F1D(object,raw_address,count,&actual)`**. Wrapper dispatch `0x103F73B8` invokes FS `0x1027C3A3(handle,raw_address,count,&actual)`, operation 0x1E. Object position uses **actual** at `0x103F73DE`. `0x103F7F01` is the sibling plain FS `0x1027C049` wrapper. | `playback.h` passes `{kind,address,capacity}` to `0x10567DAD`; **do not copy that request to Z7**. Both Z7 methods take raw bytes. |
| Finalize/close | `0x1026F89A` calls `0x1026FADD(object,id,size_low,size_high,status)`. `0x1026FB0C` invokes `0x103F7E33`, which calls FS close/finish `0x1027C3DD` (operation 0x1D), stores size and invokes `0x103F7725` object-state publication. Finalizer releases its owned reference at `0x1026FB1A`, then performs policy-dependent flush. | Same role as Z 7II finalizer, different signature; no fake capture context is needed. |
| Notify/index | `0x1026FB58` dispatches `0x041E0002` with three words. Callback `0x104DB211` validates kind/status and calls `0x102753D7` at `0x104DB28C`, which invokes `0x102748E9`. It locks index storage, locates the folder, inserts/updates ID and flags (`0x10274A0A`), publishes folder/list updates (`0x10274A1A`, `0x10274A30`) and unlocks. | Same completion role, 12-byte payload versus 20 bytes on Z 7II. |
| Reparse before replay | `0x103F815B` invalidates cached metadata via `0x10260D93` and sets dirty at `0x103F8172`. `0x1035FE93` checks cached validity at `0x1035FEDC`; when invalid it calls JPEG parse `0x1032475D` at `0x1035FF26`, then releases. Valid metadata skips parse. | Match reference **defer own completion -> invalidate -> reparse -> replay once**. Native finalization notifies before reparse, so intercept only this screenshot ID in the existing still-hook chain. |

The new tests show the native ordinary save reaches raw write, finish,
release, flush and the actual completion consumer/index wrapper in order.
They also demonstrate a useful limitation: the stock part loop accepts a
successful short write. The screenshot writer must check `actual==count`.

Failure ownership is now explicit:

- Open error: native saver invokes abort `0x103F7B99(id)` at
  `0x1026F830`, then releases its object at `0x1026F836`; it never calls the
  finalizer with an unopened object.
- Write error: pass status 3 to the finalizer. It calls abort before
  finishing/releasing, writes zero completed size, and sends no notice.
- Abort `0x103F7B99` takes its own lookup reference. For active states 2/3/8,
  it removes the owned file through `0x103F7A77` at `0x103F7BF8`. Only after
  state becomes 5 does `0x103F7C0E` invoke `0x103F85E1`, which calls
  rollback `0x1031DCD5`. If removal fails and state stays active, there is
  **no rollback**; reusing that identity would risk a collision. Native
  abort releases its separate reference at `0x103F7C18`.
- Before any open attempt, a validated screenshot reservation may be
  released and rolled back without deleting a file. A collision must never
  invoke the native file-removal path.
- Finish/flush failure suppresses completion. Metadata failure after a
  successful finish is already past the native close/registration step:
  retain that JPEG and consumed identity, report the error and keep the BMP.
  Do not blindly remove a finalized file or roll back it a second time.

The abort/rollback wrappers were executed with synthetic states: reserved
state 5 rolls back without removing a file; active state 3 removes then rolls
back; a failed removal does not roll back. Actual card/map mutation is a
supplied boundary. Invalidate/refresh checks execute native control flow and
verify parser-before-return and cached-metadata bypass. The existing
inverted-playback still hook will forward every unrelated notice unchanged;
the screenshot ID will bypass pose/pixel-shift bookkeeping and replay directly
to the original consumer after successful reparse.

**Decision:** proceed to the original stage 2; a camera observation probe is
not needed to choose these argument shapes or lifecycle ordering. Physical
allocation, storage/cache behavior, JPEG acceptance and immediate listing
still require the camera, and no camera run or staging is authorized here.

## Stage 2: playback JPEG implementation

The `--screenshot` build now saves the exact BMP first, then attempts a native
DCF JPEG. There is no second allocation: a workspace in the unused tail of
that same screenshot buffer holds the JPEG codec, one padded eight-row RGB
strip, a column map and bounded compressed streams. Source pixels and BMP
header remain intact. If the small fallback allocation is used, or a large
EVF layer leaves insufficient tail space, the BMP succeeds and the JPEG
reports workspace refusal. No allocation occurs in the input task or JPEG
path. All file I/O stays on the module worker.

For a 720x480 screenshot, the main image is **2160x1440, 3x nearest neighbor**;
thumbnail **160x120**, MPF previews **640x424** and **1620x1080**. All four use
baseline **4:2:2** (SOF0 Y sampling 0x21) at quality 92. Previews preserve the
source aspect ratio with black padding where needed. The main Exif links
IFD1's embedded thumbnail, sRGB/interoperability tags and the native clock's
date. MPF offsets are relative to its TIFF header and point to independently
decodable preview JPEGs. The codec adapts this repository's MIT
`pixel_merge_jpeg.h`; the original merge encoder and other profiles are not
changed by a codec refactor.

Native date bindings are additionally twinned: Z 7II `0x103DBFD7` -> Z7
`0x101E9B25` (year/month/day/hour/minute/second in the same 12-byte result);
Z 7II `0x10509B5B` -> Z7 `0x10331303` (packed DOS date/time; Z7 has no
Z 7II subsecond byte). Stock capture's `0x103108D0` / `0x103108E8` uses the
same date/time primitives `0x1033124F` / `0x1033127B`. Invalid dates refuse
the JPEG before reserving any number.

After encoding all bounded streams, the writer reserves operation 2 on
card A with the exact total byte count, validates the returned folder/number,
gets the native path, and requires the exact native file-not-found result
for both the JPG and same-number NEF. Existing files and other read-open
errors refuse the write. It then uses the verified create/write/finalize
lifecycle. Every write must return native success **and the exact count**.
There is no guessed filename, overwrite, direct deletion or second rollback.

The existing inverted-playback still hook has one `#ifdef Z7_SCREENSHOT`
addition before pose/pixel-shift bookkeeping. Only the currently owned JPEG
ID's original 12-byte completion is held. After close, the writer invalidates
and reparses metadata, then replays that exact notice once directly to
Nikon's native consumer. Unrelated notices follow the existing hook chain.
Absent native completion is an error; no completion is synthesized. On any
post-finish failure the consumed identity and closed JPEG are retained.

Stock FNV guards cover the allocator/core, object calls, writer, finalizer,
abort/rollback, parser control and completion consumer, including their
external PC-relative literal words. The still slot must belong to this
module's existing hook. Guards or capture/writer-busy checks failing refuse
the JPEG; they never bypass native capture admission. Capture state is
rechecked for each encoder strip and write chunk. The BMP is retained for
every JPEG failure, and the existing saved popup refers to that BMP success.

Attempt logs append `jpeg`, `jpeg_id`, `jpeg_detail`, `jpeg_bytes`,
`jpeg_notice`. `jpeg=1` means saved/reparsed/notice replayed. Other values:
0 not attempted, 2 geometry, 3 workspace, 4 guard/busy, 5 encode/limit,
6 reserve, 7 malformed ID/result, 8 object, 9 path, 10 collision/read-open
error, 11 open, 12 write/short write, 13 finalize/flush, 14 metadata,
15 missing native notice, 16 date. `jpeg_detail` carries the native result
or the failing short count; `jpeg_id` is the complete DCF identity, not just
its printable file number. The JPEG filename comes from Nikon's path object.

Initial reproducible build: `.private/builds/shotjpeg-03/Z7APP.BIN`,
161,220 bytes, SHA-256
`8a5164871813244bc5b607eca807f52aaa15636c7a844d4717da4058a80c4670`.
Five host codec tests pass; 41 compiled JPEG lifecycle checks pass against
that exact packet with supplied native service results. Final stage-3
validation is recorded separately below. No camera staging or access.

## Stage 3: final fast checks and candidate

| Final screenshot build | Value |
| --- | --- |
| Command | `python tools/build_z7_lcd_volatile.py --screenshot --output .private/builds/shotjpeg-final-04` |
| Module | `.private/builds/shotjpeg-final-04/Z7APP.BIN` in this worktree |
| Bytes | 161,220 |
| SHA-256 | `8a5164871813244bc5b607eca807f52aaa15636c7a844d4717da4058a80c4670` |
| Reproducibility | Builder's repeated compile/pack passes; final packet also equals `shotjpeg-03` byte for byte. |

- **Stock lifecycle:** 37/37, `.private/research/dcf-full-audit-02.json`.
  The original C 3.80 normal JPEG saver, wrappers, finalizer, abort/rollback,
  invalidation/refresh control and notification consumer execute; filesystem,
  state/map storage, JPEG parser and index storage are supplied services.
- **Exact compiled packet:** `tools/audit_z7_screenshot.py --fast`,
  **66/66 in 22 s**, `.private/research/shotjpeg-audit-final.json`.
  It checks BMP and input behavior, refusal/logging, the firmware guards,
  fallback-buffer refusal and the compiled JPEG storage lifecycle. JPEG
  streams are supplied to isolate storage/notification cost. It verifies
  collisions and read-open errors never open/remove existing files, open
  failures abort/release, short/error writes use the error finalizer once,
  post-finalizer failures retain the identity, only the owned notice is
  deferred, unrelated notices forward, and replay follows metadata parsing.
- **Standalone compiled lifecycle:** 41/41,
  `.private/research/compiled-jpeg-01.json`, same packet SHA. Directly
  relocated packet with zero BSS and supplied services; no loader claim.
- **Unit tests:** `python -m unittest discover tests`, **297 run, OK
  (22 skipped)** in 103.6 s, `.private/research/shotjpeg-units.log`.
  Five new host codec tests compile the exact MIT C header, decode the
  main/thumbnail/previews with Pillow, check Exif/MPF offsets, 4:2:2,
  orientation/3x mapping, single-buffer workspace bounds and cancellation.
  The five codec tests also pass independently after the final test-harness
  setup change (`.private/research/shotjpeg-codec-final.log`).
- `git diff --check` passes. Graphify was refreshed locally after code
  changes; output is ignored. Its existing extractor limitations remain;
  it is a navigation graph, not correctness evidence.

Fast audit command (the control host supplies the unchanged native image):

```text
python tools/audit_z7_screenshot.py --host C:/Users/Tyler/Documents/WonderLanternZ7/.private/builds/20261204-host-default-check-r2 --module .private/builds/shotjpeg-final-04 --output .private/research/NEW.json --fast
```

**Scope:** fast mode directly relocates the verified module packet and
supplies the existing still-hook slot. It skips unchanged host-loader and
unrelated display initialization, and three live-view checks using two
full-size captures. The default audit retains its installed-loader path.
The slow loader attempts in this continuation were stopped; there is no
new installed-loader acceptance or full live-view regression claim here.
The initial broader run's only failed fast check was a fixture hook comparing
an odd Thumb symbol against an even instruction PC; masking the Thumb bit
fixed the injected-error check, and the final 66-check run passes. No module
change was needed for that fixture correction.

**Camera checks still needed:** native DCF numbering and folder rollover on
real storage, actual JPEG/Exif/MPF acceptance and immediate playback listing,
zoom/thumbnail behavior, native cache/task behavior, write time, orientation
on each source and EVF/fallback workspace behavior. No camera/card access,
probe profile, staging, firmware download, flashing or push occurred. The
conditional observation probe was unnecessary because Stage A settled the
argument shapes and ownership/order; it was not silently substituted for
an implementation. The existing BMP remains the exact reference if the JPEG
fails. This candidate is an offline build, not installation/recovery clearance.

## Historical v2 checks before playback JPEG (December 11, 2026)

- **Build:** `tools/build_z7_lcd_volatile.py --screenshot`, see the table
  below. It is reproducible. No other profile includes `screenshot.h`. The
  two shared edits (`subselector_nav.h`, `comp_ref.h`) are behind
  `#ifdef Z7_SCREENSHOT`, so other builds compile the same code as before.
- **Audit:** `tools/audit_z7_screenshot.py` (installed host loader, Unicorn,
  synthetic layer): **27/27 checks passed** (883 s; output `.private/audits/shot-v2c.json`). Most checks use a 96x64 layer, because
  every emulated instruction is hooked and a full layer takes minutes. The
  live-view check uses the full 720x480.
- **Unit tests:** `python -m unittest discover tests`: 292 run, OK (22
  skipped).
- **QEMU (assisted, stock host built from this tree):** a small probe module
  (`.private/research/shot-v2-qemu/`, never staged) compiles this
  `screenshot.h` with f10's input-word wrapper. The full NEFX-line build is
  too busy for the walk tool. The f10 hook installed (`z7_ssn_installed` = 1,
  no refused fingerprint). Steps: MENU opened the Playback menu, then the
  original Fn1 key event was pressed. The input hook took the attempt
  (`src=hook kind=menu sel=2 w=720 h=480 order=bottom_up output=1
  lv=not_shoot`). The frozen buffer read back from guest memory **equals the
  emulator's screen in all 345,600 pixels** (no channel differs by more than
  24). In QEMU Fn1 did not close the menu. That is emulator behavior, not
  camera evidence. The walk presses and releases each key, so the attempt
  ended `fn_released`, as designed. Copy time in QEMU was 4.2 s of emulated
  clock; QEMU is not real time.
- **Not checked:** the save on the camera, the popup (QEMU has no HUD pass
  in the probe, Unicorn has no GUI), the live-view registers on the camera,
  the EVF, the playback screen's row order and the real copy time.

| Build | |
| --- | --- |
| Output | `.private/builds/shot-v2c/Z7APP.BIN` (worktree) |
| Size | 153,400 bytes |
| SHA-256 | `6147629741fb2d57779afae87f970880dff84862c57376d56ceb65909b7ec28e` |

## Historical v2 camera plan (not performed)

1. Card: the clean card with `Z7APP.BIN` from the build above and an empty
   `Z7SHOT.ON` at the root.
2. Menu: open MENU (for example Photo shooting), press Fn1, keep holding it,
   press AF-ON. Note whether Fn1 closed the menu. Expect `Z7SH0001.BMP` to
   show the menu upright.
3. Shooting screen, photo mode, rear monitor: frame something colorful, then
   Fn1, then AF-ON. Expect "Screenshot saved" for about 1.5 s and a BMP with
   the live image under the overlays. If the image is black under the
   overlays, the log line says why (`lv=`).
4. Playback: show a photo, then Fn1 + AF-ON. Expect the overlays on black
   with no photo, upright.
5. Optional: the same in the EVF (expect overlays on black), and "hold
   AF-ON, then press Fn1".
6. Bring back every `Z7SH*.BMP` and `Z7SL*.LOG`. The log gives `kind`,
   `order`, `copy_ms` and every live-view register value. If one kind comes
   out upside down, flip its entry in `z7_shot_bottom_up[]` and rebuild.
