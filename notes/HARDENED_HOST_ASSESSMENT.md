# Hardened API44 host assessment

This is an opt-in offline candidate for the original Z7 C 3.80.
It is **not cleared for flashing**. No card or camera was accessed.
No Nikon update package or flash bundle was created.

Build with `tools/build_z7_module_host.py --display-hooks --hardened`.
The candidate is in `.private/builds/20261204-host-hardened-01`.
Its MAIN SHA-256 starts with `15da10e2`. The module ABI stays API44.
The same 14 patch sites and original expected bytes remain.
Host state stays within 256 bytes, reserved on a 64-byte boundary.

## Changes

Before each load attempt, the loader checks the fixed C3.80 names
`EG161080.BIN` and `Z_7_0380.BIN` with native read-only open and close.
A found file stops loading with status 12. A failed close is terminal.
The updater pattern table is at `0x115221C0`; its strings are at
`0x11BABB64` and `0x11BABBF4`. Other accepted wildcard variants are not probed.

The cloned loader task uses priority 40. Surveyed firmware, card and storage
tasks use priorities 28 through 38. CRC, copy, zero and streaming-read loops
yield at 64 KiB boundaries. Module initialization also gets a yield first.
The module memory cap is 2 MiB. The required frozen modules fit below 1 MiB.

Every display callback shares an uncached recursion flag. Nested calls use the
native path. The flag uses plain loads and stores, not exclusive instructions.
The scalar trampoline preserves registers on valid and invalid property IDs.
Skipped information updates return zero. File reads use clean/invalidate.
State validation also checks the workspace cursor at `0xA18FD738`.
The report records the Zig hash and Keystone version. Candidate validation
checks both MAIN and EG files.

## Checks

Final counts: 111 hardening checks, 99 module-host checks and 316 display-host
checks passed. All 16 legacy combinations matched. Independent hardened builds
were byte-identical. The new audit uses read/execute firmware pages. It covers
update-file refusal, later attempts, close errors, priority, yields, the cap,
nested callbacks, a real nested scalar read, information skip and state guards.
It reuses the private auditors' patch-window, AUTOOP and no-module contracts.
The existing module-host and display-host audits also run against this build.

Frozen modules `99f8c313`, `f733cefa` and `8dcee0e0` load on both the installed
and hardened hosts. Their registrations and one idle worker dispatch match.
All 16 old flag combinations are compared with the saved audit hashes.
The installed display default also gets a full byte comparison.
Two hardened builds must match. Exact results stay in
`.private/research/20261204-hardened-host/`.

## Limits

No held-key bypass is included. A reliable boot-time word and a button without
another power-on function were not proved. The update-file guard covers only
the two fixed names above. It does not disable an already loaded module.

Real scheduling, card timing, cache coherence, memory pressure, display behavior,
updater behavior and recovery remain unproved on a camera. File, kernel, heap,
clock and UI boundaries in the fixtures are supplied. Module initialization
and callbacks still have no timeout. A shared recursion flag is not an SMP lock.
Removing the card remains necessary for an untrusted or hanging module.
This work grants no staging or flash approval.
