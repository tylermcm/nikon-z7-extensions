STATUS: REVIEW PENDING - DO NOT FLASH

# Original Z7 C 3.80 exclusive-free zebra redesign

Independent modified work, prepared for Claude's independent review. This is
**not an approved installation candidate**. The 5400c20 package (EG 779f2b90,
module 6a9a8884) is NO-GO and remains held. Bounding retries did not address the
first-exclusive-load failure documented in WORKER_GUARD_FAILURE_REVIEW.md.
No card, E: drive, camera, update, push, PR, or issue comment was accessed.

Private review bundle in this worktree:
`.private/install-candidates/issue15-exclusive-free-review-01/`.

| Artifact inside bundle | SHA-256 |
| --- | --- |
| `host/EG161080.BIN` | `7545267e5eb4d4f6bf9b2af50762cb6ad200dbcd0eca87cf1db3d2a39f488e92` |
| `host/module-host.emulator.main.bin` | `9d12b7b77e47bf9bbcdfc124fcd6adfc7c9b14562af11366556ff5b70262685d` |
| `module/Z7APP.BIN` | `a5925b3eeddc487e4fe4e33c9cf5b57e0c9a7f2c7bfc88d59d2d02a89600a7c9` |

Both builds reproduce byte for byte in `repeat-host/` and `repeat-module/`,
including metadata. The host builder itself also double builds. Build commands:

```
python tools/build_z7_module_host.py --display-hooks --serial-zebra-hooks --output PRIVATE_NEW_HOST
python tools/build_z7_lcd_volatile.py --photo-zebras --output PRIVATE_NEW_MODULE
```

## Ownership and ordering

The host contains no coordination lock or new writable workspace fields.
Its 256-byte state and 256-byte startup reservation are identical in size to
API44: the additional 128-byte reservation is removed. The old clear_highlight
and atomic lane code are excluded from this build. Legacy highlight host build
flags now fail with NO-GO rather than silently rebuilding the rejected design.

The first 44 API bytes and all 14 existing API44 patch sites remain available.
The module prepares an extended seven-word grid callback table in its own
allocation; the original five callback slots retain their API44 layout. A pure
ROM capability query supplies its marker without reading/writing A97 workspace.
The existing API44 GUI commit publishes the table only after successful init.
The host checks the marker before reading the two extra words. MF/native tables
are never read past their original five words. Resident modules cannot unload.

The GUI alone writes a sequence-stamped desired setting. The worker alone
builds one resident request, publishes it pending, and submits it through the
native queue wrapper. DisplayService alone claims/consumes/retires it. Metadata
is immutable while pending. The worker reuses storage only after retirement
and submission return. Missing completion therefore parks one resident request
indefinitely without spinning, retrying, freeing, or reusing its memory. Private
command 0x7A375A42 is converted to native 0x42060007 only inside the registered
consumer. An inactive/unregistered host delegates to native rejection, so it
cannot accidentally apply a queued parameter write.

The sole source-loop task and sole DisplayService consumer use a nonwaiting
two-role Peterson admission: each owns its intent word, with ordered aligned
turn stores and DMB barriers. Shared words use load/store-only C atomics, never
read-modify-write operations. A contender withdraws immediately; it never waits
for a peer, completion, interrupt, or scheduler event. The ordered interleavings
ensure both roles cannot admit simultaneously under the singleton-role contract.
Same-task recursion refuses admission without releasing the outer invocation.
Sequence readers try at most three times; sequence exhaustion parks rather than
wrapping. There is no delay(1), busy wait, interrupt masking, or native lock in
the parameter consumer. A stuck peer suppresses owned work and permits native
fallback. Foreign native parameter traffic is never delayed or suppressed; a
collision parks future zebra work rather than taking over Nikon's transaction.

The source hook passes Nikon its exact original metadata pointer. It borrows
only the aligned input word at +0x34 for that call and restores it on return;
it does not replace the pointer with a private/stack frame. Saved invocation
tokens release the original descriptor even if publication disappears mid-call.
The host does not own Nikon's permission writes or completion. The module calls
the unchanged native gate only to clean up a previously enabled warning plane.

This race argument requires one writer per role, resident immutable callback
storage, aligned coherent ordinary word accesses, and the verified return path.
The two source callsites and consumer entry narrow the roles; physical task
affinity, ownership of borrowed metadata, and native pipeline concurrency remain
independent review requirements, not facts established by an emulator.

## Z7 patch and inactive behavior

Only three zebra sites are patched: parameter consumer entry 0x10239840 and
source-loop calls 0x1023A0C4 / 0x1023A120 to original source 0x1034866E. Each has
a stock-byte guard. Native warning gate 0x1023B76E (the entire 0x88-byte body),
permission stores 0x1023BAB0 and 0x1023D82A, null handling 0x1023D88A, and native
completion 0x102396C0 are byte-identical to stock. The lower queue wrapper
0x1023AAB3 and converter 0x1034FE23 are verified against original Z7 code in the
private fixture; no Z7II addresses or firmware bytes are published here.

With no module/card or steady Off, the native gate and loader do no new work.
The new source/consumer delegates read the existing native callback object to
detect publication but do not touch A97. Cold/missing-file loader traces match
API44 exactly (77 A97 accesses); Off source and native parameter paths add zero
A97 accesses. Off after On must drain prior owned work before disarming.

## Validation and compatibility

`audit_z7_host_no_exclusives.py` disassembles every halfword of the entire
appended EG host/loader/bridge region, including conservative scans of padding
and literals. All compiled function symbols must be Thumb; ARM SWP/SWPB decoding
is also covered by synthetic unit tests. Untouched Nikon ROM/kernel code is
outside this check. Host building invokes the rejection check automatically.
The optional module scan covers the new zebra functions, not unrelated legacy
combined features. Output for this exact pair:

```
PASS: host/loader appended region 8132 bytes; 0 exclusive/SWP instructions; 44 Thumb functions
Stock warning gate / permission stores / completion: PASS
Startup reservation: 256 B (API44 unchanged)
Module zebra code: 12 functions; 0 exclusive/SWP instructions
```

Fast checks: 99 loader, 316 display, 55 worker, and 81 zebra/native-path checks
pass. The zebra checks include stuck peers, missing completion, cancellation,
Off cleanup, original-pointer retention and restoration, both patterns at eight
thresholds, and inactive A97 traces. There are no exclusive fault sites left to
inject; the old fault-injection entry point routes this profile to static
absence checking. Unit suite: 302 tests, 23 skips, zero failures/errors; the new
admission model enumerates 924 sequentially consistent interleavings.

Assisted QEMU: host without module 7 checks; combined menu 22 checks. The native
warning plane is not rasterized, so QEMU does not demonstrate visible zebras.
Private menu captures: `.private/serial-audits/menu-qemu-frozen/qemu/` and its
recorded QEMU session directory. API44 MF probe a1f55889 (exact mf-contrast-09)
loads successfully in the compiled fixture and is separately boot-checked in
QEMU. The exact saved full combined 8676d00b also loads (status 8). All its true
feature flags remain in this build, including Small/Clr histogram and d19/d20
zebras. JKWTCN's MIT notice and upstream source attribution remain preserved.

The old unsafe API72 module 6a9a8884 is intentionally rejected (status 7) by the
new marker contract. The new zebra module rejects API44 (status 7). API72 byte
count alone is insufficient: use this new paired host/module only. API44 MF
compatibility is retained without recompiling that probe.

## Installation hold and recovery planning

Do not copy these files to a card or run an update. `INSTALL.md`, manifest and
this note retain REVIEW PENDING - DO NOT FLASH. Software checks of the native
EG filename/header/capacity/CRC are packaging evidence, not updater acceptance.
The older recovery note below is historical and explicitly superseded.

After independent review, any proposed trial requires a new concrete owner
authorization and recovery assessment. The intended host-only update would use
a clean card root containing only the reviewed `EG161080.BIN`; runtime would
later use only the paired `Z7APP.BIN` plus reviewed optional assets/settings.
Expected display/menu behavior and exact acceptance criteria must be approved
then. Nothing was staged here. Preserve the API44 rollback EG f479950e and its
matching old combined module 8676d00b. Removing the module should return native
behavior on a functioning host. If needed, a separately authorized rollback
would reflash that previous host on a clean root, or use the private untouched
official `Z_7_0380.bin` stock path. Neither same-version update acceptance nor
reflash recovery after a failed host boot is proven; removing a module cannot
repair a host that fails before the loader. No emergency recovery is promised.

Remaining concerns: singleton task/metadata ownership, foreign native work
already in progress, output/menu/reset/capture lifecycle, real cache/MMU
ordering, queue completion/lifetime, native plane cleanup and visible threshold
behavior. A publication reset or missing completion may require reboot to
restore zebras. Physical boot/update/recovery and camera behavior remain untested.
