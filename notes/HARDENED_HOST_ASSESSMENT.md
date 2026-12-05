# Hardened API44 host assessment

Round 2, December 4, 2026. Original Nikon Z7 C 3.80.
This candidate is **not cleared for flashing**.
No camera or card was accessed. No update package or flash bundle was made.

Build with `tools/build_z7_module_host.py --display-hooks --hardened`.
Round 2 is in `.private/builds/20261204-host-hardened-02`.
Its MAIN SHA-256 starts with `5001d4ab`. Round 1 was `15da10e2`, commit `e294762`.
The ABI stays API44. State stays within 256 bytes with a 64-byte reservation
alignment. The same 14 patch sites and original expected bytes remain.

## Round 2 changes

The updater has 23 distinct filename patterns across tables `0x115221C0` and
`0x11522260`. The guard now uses native directory listing `0x102D87DA` and the
updater's matcher `0x101B7C50`. It covers other body versions, lens, accessory
and sub-MCU names. It checks both the root and `firmware` folder on A, plus B
when the updater selects B. A matching file stops loading with status 12.
Hardware-specific update predicates are not used to weaken this guard.

The updater matches the short 8.3 alias, ignoring ASCII case. Each question
mark matches one nonzero byte. It may then open a long name through helper
`0x101B6C12`. The guard checks the same alias, including entries with long names.
It excludes directories, as the updater does. No update file is opened or read.

Only exact listing success permits loading. An uncertain result retries the
whole check without opening the module. The updater tolerates one additional
status that merges several native errors; this guard refuses it. An absent or
unreadable `firmware` folder may therefore prevent module loading. Real card
error behavior must be checked before any installation clearance.

The loader starts at priority 40. Native wrapper `0x101707FA` restores priority
28 before the resident worker loop. Pixel-shift waits and cleanup, merge ticks,
playback work, settings saves and log savers retain their previous priority.
The worker survey and starvation analysis are in the private A/B research.
Loading still yields at 64 KiB boundaries. The host memory cap stays 2 MiB.

Each display bridge now has its own recursion byte. A nested scalar read falls
back to native, while another bridge can still use the scalar override.
Plain uncached loads and stores are used. These flags are not SMP locks.
Round-1 clean/invalidate reads, the workspace-cursor check and zero return on
information skip remain. The builder records Zig and Keystone identity and
validates both MAIN and EG artifacts.

## Checks and boot evidence

Results: 186 hardening checks, 99 host checks and 316 display checks passed.
Two native name-resolver checks also passed. All 16 legacy builds matched.
The final QEMU coverage is 52 passing cases across both hosts. One case needed
a serial retry after two host image-pool allocation failures; those failures
remain in the evidence. No guest failure was hidden by that retry.

The scoped audit covers all 23 patterns in uppercase and lowercase, near-miss
extensions, long-name aliases, folders, directories, uncertain scans, retries,
priority transition, nested bridges, state guards, yields and the memory cap.
Firmware pages are read/execute only. The existing host and display audits run
against the final candidate. Frozen modules `99f8c313`, `f733cefa` and `8dcee0e0`
load and run matching idle workers on the installed and hardened hosts.

All 16 old build combinations are checked against their audited hashes.
The default display build also gets a full byte comparison with `24b20745`.
Independent hardened rebuilds must match.

The assisted-QEMU matrix compares the installed and hardened hosts with no
module, the frozen everyday module, update-only, and one representative name
from each of the 23 patterns with that module present. It records status,
attempts, load observations, resident priority, menus and screenshots.
Evidence stays in `.private/research/20261204-hardened-host/round2/` and `qemu/`.

QEMU runs the native kernel, loader, module and GUI. File service and directory
outcomes are supplied. For update-presence boot cases the fixture supplies the
callback's found result; the actual callback and native matcher run separately
in Unicorn. This is not a physical card or end-to-end filesystem test. Timing
is host elapsed time to the observed checkpoint, not camera load latency.
Screenshots prove menu entry, not full display parity or render completion.
Full NEFX timing and shooting are not established by this menu boot fixture.

## Review and remaining limits

The independent review's filename, error-race, shared-guard and worker-priority
findings were addressed. The audit label was corrected. Private
`round2/REVIEW_RESPONSE.md` records evidence and remaining questions.

Returning zero on information skip remains the owner's requested policy.
The native dispatcher is identified, but every return-value consumer is not
proved. Held-key bypass remains omitted: its boot-time word is unproved.
A file added after loading cannot disable an already running module.
Initialization and callbacks still have no timeout.

Real card timing, scheduling under capture/movie/network load, cache coherence,
memory pressure, update behavior and recovery remain unproved on a camera.
This work grants no staging or flash approval.
