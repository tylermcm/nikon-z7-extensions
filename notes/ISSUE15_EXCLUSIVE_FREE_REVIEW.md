STATUS: REVIEW PENDING - DO NOT FLASH

# Original Z7 C 3.80 zebra host: review-02

Independent modified work on codex/issue15-display. No installation approval.
The 5400c20 package and review-01 at 2d229c7 are NO-GO. Review-01 encoded two
out-of-range Thumb-2 BLs: Keystone silently wrapped their targets below the
image base, risking a first-event native task crash without a card or module.
Its private INSTALL.md and manifest now say NO-GO; binaries remain untouched.

New private bundle: `.private/install-candidates/issue15-exclusive-free-review-02/`.
No card/E: access, flashing, push, PR, or issue comments were performed.

| Artifact inside bundle | SHA-256 |
| --- | --- |
| `host/EG161080.BIN` | `31eaaae3acbfb39d7e8a084324c52d71d469e9c2b291d8106fd8490c5354ebf6` |
| `host/module-host.emulator.main.bin` | `2f79fd681a1c8e6f320a289830ad0d3440ac8b65171eeec8c6018e207c98046a` |
| `module/Z7APP.BIN` | `a70f79f5522b11cb76237072895cec143c0b7a5d932e04172b62c50fa0c68904` |

Host and full combined module reproduce byte for byte, including metadata,
under `repeat-host/` and `repeat-module/`. Builder commands:

```
python tools/build_z7_module_host.py --display-hooks --serial-zebra-hooks --output PRIVATE_NEW_HOST
python tools/build_z7_lcd_volatile.py --photo-zebras --output PRIVATE_NEW_MODULE
```

## Branch correction and validation

Both original native loop BLs remain stock and target 0x1034866E. An absolute
PC-literal entry patch at 0x1034866E reaches the distant bridge. Its displaced
10-byte window includes a CBZ: the replay uses a local CBNZ and absolute native
continuations at 0x10348686 / 0x10348678, preserving flags. Only original return
addresses 0x1023A0C9 / 0x1023A125 admit zebra callbacks. Other callers restore
all saved registers/flags and bypass callbacks through the replay thunk. No
nearby free ROM space, undocumented veneer allocation, or long BL is assumed.

The independently modified shared assembly.py now checks every assembled direct
B/BL/B.W/conditional B/CBZ/CBNZ and PC-literal transfer against its source target.
An independently decoded instruction must match the numeric or resolved label
address. Zero-size assembler labels plus a suffix address table resolve forward
labels; the main byte stream must remain identical. jump() independently checks
its literal target too. Register-indirect BLX/BX calls have no assembled relative
displacement. This validation applies to every host build, including API44,
not just the serial profile. The builder records all checked transfers and its
final patch transfers. Tests reproduce both rejected BLs and other wrapped
B/CBZ cases. Legacy unsafe host profiles remain blocked with NO-GO.

Every patched branch/literal transfer decoded from the final EG, plus both
unchanged native calls:

```
0x101e3da0 ldr.w -> 0x11fa6948 PASS
0x10376e90 ldr.w -> 0x11fa69e8 PASS
0x10376f7a ldr.w -> 0x11fa6a68 PASS
0x10070234 ldr.w -> 0x11fa6b68 PASS
0x103ebb6c ldr.w -> 0x11fa6c48 PASS
0x1036d58c ldr.w -> 0x11fa6d08 PASS
0x103fcc44 ldr.w -> 0x11fa6da8 PASS
0x103fcc54 ldr.w -> 0x11fa6e68 PASS
0x1036ae44 ldr.w -> 0x11fa6f28 PASS
0x1037061c ldr.w -> 0x11fa6fe8 PASS
0x102fd7da ldr.w -> 0x11fa70c8 PASS
0x10239840 ldr.w -> 0x11fa7208 PASS
0x1034866e ldr.w -> 0x11fa7408 PASS
0x1023a0c4 bl -> 0x1034866e PASS (unchanged native call)
0x1023a120 bl -> 0x1034866e PASS (unchanged native call)
```

Unicorn starts at each actual loop callsite, executes its BL, the entry patch,
the bridge, the replay thunk, and original native source body, then stops at
the loop's next instruction. It never substitutes a call target. For both
no-module and loaded/Off cases the traces are:

```
1023A0C4 -> 1034866E -> 11FA7408 -> 11FA7608 -> 10348686 -> 1023A0C8
1023A120 -> 1034866E -> 11FA7408 -> 11FA7608 -> 10348686 -> 1023A124
```

All four cases show zero A97 traffic. Native service/MMIO/GUI/queue boundaries
remain fixtures; this is not a hardware scheduling or raster proof.

## Coordination, inactive behavior, and lower findings

The host still contains no exclusive instructions, coordination lock, or new
writable workspace fields. The native gate at 0x1023B76E (entire 0x88-byte body),
permission stores 0x1023BAB0 / 0x1023D82A, null handling 0x1023D88A, and completion
0x102396C0 remain stock. The loader and steady-Off gate do no additional A97
work: cold/missing-file loader traces match API44 exactly (77 A97 accesses).
The pure ROM capability query performs no A97 reads/writes. The existing API44
GUI commit publishes the resident module's extended callback table after init.

The startup reservation remains API44-sized. The audit now executes the patched
cold initializer and measures the cursor delta (256 bytes) and maximum state
write extent (256 bytes); it prints these measured values, not a fixed string.

GUI sequence publication has one writer; readers try three times, then give up.
The worker submits one immutable resident SPSC request. DisplayService alone
claims/completes/retires it. Missing completion parks storage without waiting
or reuse. Two singleton native-task roles use nonwaiting Peterson admission
with load/store-only atomic words and DMB barriers. A loser withdraws; foreign
native transactions continue unchanged and a collision parks future zebras.
No delay(1), busy wait, exclusive, native lock, or interrupt masking is added.
Singleton role ownership and coherent aligned words remain review assumptions.

frame+0x34 is an input word borrowed only during the original source call; the
original metadata pointer is passed unchanged. Release now checks for null and
restores the saved word unconditionally. A concurrent Nikon write, including a
write of 1, would be overwritten: exclusive ownership of this metadata for the
call duration remains an explicit unresolved contract, not established by
restoration tests. Saved invocation tokens release the original descriptor.

The menu marker now declares and forwards four integer argument registers to
both module and stock fallback callbacks. Compiled tests capture the callback
boundary and verify r0-r3 exactly; it no longer assumes r1-r3 are disposable.

## Legacy module exclusive operands

The host/loader appended region has zero exclusives/SWP. The new zebra code
has zero as well. The full combined module still has inherited exclusives.
The module builder now retains ARM ELF $t/$d mapping symbols so an audit does
not confuse literal-pool bytes with instructions. Exact review-01 and old
8676d00b binaries were reconstructed from their source snapshots to obtain
those maps without modifying other checkouts or branches.

Real review-01 and review-02 totals are 48 LDREX, 36 STREX, and 12 CLREX in 24
functions. Review-01's two extra raw-sweep STREX hits at module offsets 0x223C8
and 0x2900C are data/overlap decodes, not instructions. The exact 8676d00b code
map has 50 LDREX, 38 STREX, and 12 CLREX: three GUI style-toggle inlinings in
sm_action/ndm_horizon/ndm_histogram become one z7_ds_menu_next helper here.
The underlying legacy objects remain inherited; common-function counts match.
CLREX has no memory operand. No real exclusive operand is stack-based.

The table below lists every real exclusive-bearing function and its source
lvalue(s), checked against compiled address producers by hand. Module globals
live in the native heap allocation, not host A97 state. The assisted-QEMU
allocation begins at 0xA2C25380; the entire allocation and all fixed native
slots lie in the native cache directory's cached 0xA1800000..0xA9200000 range.
The inventory checks those addresses against the live parsed directory used
by native 0x101E3E2A. None target A97 or another uncached range in that boot.
This is an exact-build source/operand inventory plus a native cache-table
check, not a general dataflow analyzer or physical MMU proof.

| Function | LDREX / STREX / CLREX | Operand objects |
| --- | --- | --- |
| `z7_sound_enqueue` | 2 / 1 / 1 | z7_sound_playback |
| `z7_shot_input` | 2 / 1 / 1 | z7_shot_job |
| `z7_shot_discard` | 2 / 1 / 1 | z7_shot_job |
| `z7_shot_trigger` | 3 / 2 / 1 | z7_shot_attempts, z7_shot_job |
| `z7_shot_jpeg_defer` | 2 / 1 / 1 | z7_shot_jpeg_pending |
| `z7_ip_still` | 1 / 1 / 0 | z7_vm_log+12 |
| `z7_afo_service` | 1 / 1 / 0 | z7_afo_recenter |
| `persistence_worker` | 7 / 5 / 2 | z7_sf_preview, z7_pn_full_pending, z7_pm_lock, z7_pmg_request |
| `z7_shot_worker` | 2 / 1 / 1 | z7_shot_job |
| `z7_tf_edge` | 1 / 1 / 0 | z7_tf_released |
| `z7_tf_still` | 1 / 1 / 0 | z7_tf_observed |
| `z7_tf_input` | 4 / 4 / 0 | z7_tf_alarm_due, z7_tf_pending, z7_tf_still_pending, z7_tf_watchdog |
| `z7_td_set` | 1 / 1 / 0 | z7_td_generation |
| `z7_sound_release` | 2 / 1 / 1 | z7_sound_playback |
| `z7_shot_push` | 2 / 1 / 1 | z7_shot_ring_head |
| `z7_wad_apply` | 4 / 2 / 2 | 18 native callback slots (listed below) |
| `z7_ip_handler` | 2 / 2 / 0 | z7_ip_requests, z7_ip_rotated |
| `z7_vr_touched` | 1 / 1 / 0 | z7_pm_cancel |
| `z7_vr_callback` | 1 / 1 / 0 | z7_vr_events |
| `z7_vr_count_click` | 1 / 1 / 0 | z7_vr_clicks |
| `z7_sl_menu_next` | 1 / 1 / 0 | z7_sl_previews |
| `z7_ds_menu_next` | 1 / 1 / 0 | z7_ds_style |
| `z7_sl_controller` | 2 / 2 / 0 | z7_sl_seen, z7_sl_queued, z7_sl_busy |
| `z7_pn_input_dispatch` | 2 / 2 / 0 | z7_pn_full_owned |

The 18 native cached globals used by z7_wad_apply are: 0xa2558af4, 0xa18ba788, 0xa18baea0, 0xa18bb5b8, 0xa18bbbb8, 0xa18bc0a0, 0xa18bc7b8, 0xa18bcdb8, 0xa18ba2d0, 0xa18ba7b8, 0xa18baed0, 0xa18bb60c, 0xa18bbbe8, 0xa18bc0d0, 0xa18bc80c, 0xa261c75c, 0xa18b6108, 0xa181b998.

Existing cached legacy CAS/retry behavior is retained. It is outside the new
exclusive-free zebra coordination design and does not establish whole-module
wait freedom. There are no exclusive instructions in the host/loader to inject.

## Validation, compatibility, and hold

Fast checks pass: 99 loader, 316 display, 55 worker, 90 zebra checks, the static
host/loader scan and branch audit, and the legacy operand inventory. The zebra
checks include actual callsites, Off/no-module, callback argument preservation,
null release, unconditional restore, stuck peers, missing completion, cancellation,
original pointer retention, both patterns/eight thresholds and inactive A97 traces.
Unit suite: 306 tests, 23 skips. Component suite: 16 tests, 2 skips; zero failures/errors in either suite. The
admission model covers 924 SC interleavings, not physical cache/task scheduling.

Assisted QEMU passes: host-only 8 checks, full combined 10 checks, menu 22 checks,
and unchanged API44 MF probe a1f55889 10 checks. The generic probe was corrected
to permit the documented API44 first-paint grid commit and task-owned worker
running flag, while comparing all other state/identity/guard words exactly.
Earlier overstrict probe failures are retained privately. Native zebras are
not rasterized by QEMU. Private screenshots are under
`.private/review02-audits/menu-qemu-frozen/qemu/`.

All API44 bridges and first 44 API bytes remain present. Exact saved combined
8676d00b and MF a1f55889 initialize with status 8. Old unsafe API72 zebra module
6a9a8884 rejects with status 7; the new module rejects API44 with status 7.
Use the new pair only. All old combined true feature flags remain, including
Small/Clr histogram and d19/d20 zebras. JKWTCN MIT credit is preserved.

Review-02 INSTALL.md and manifest must retain REVIEW PENDING - DO NOT FLASH.
No updater acceptance, physical boot, camera behavior or recovery is verified.
After independent review, any proposed trial needs a new concrete owner
approval and recovery assessment. A host-only trial would use a clean card root
with only the reviewed EG161080.BIN; runtime would later use the paired
Z7APP.BIN plus reviewed optional assets/settings. Nothing was staged here.

Preserve the API44 rollback EG at
`.private/builds/issue15-install-rollback-host/module-host.emulator.eg.bin`
(SHA f479950ea8188f1de337719bda34dc3765f397c97d79759349ec21566d58f140)
and matching saved module `.private/install-reference/current-combined/Z7APP.BIN`
(SHA 8676d00b9b48ded5509702edfc624d4d7c542b07603cc112dd8b8eaff350e357).
Removing the module should restore native behavior on a functioning host.
A separately authorized rollback could reflash that previous host on a clean
root; the private official `.private/stock/Z_7_0380.bin` is the stock path.
Same-version updater acceptance and recovery after pre-loader host failure
remain unproven. Removing the module cannot repair a broken host boot.

Remaining concerns: task/metadata ownership, concurrent native work already in
progress, queue completion lifetime, cache/MMU ordering on hardware, output/menu/
reset/capture lifecycle, native cleanup and visible thresholds. Missing completion
or publication reset may park zebras until reboot. This is review material only.
