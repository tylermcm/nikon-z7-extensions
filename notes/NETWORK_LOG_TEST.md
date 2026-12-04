# Network state logger: camera test

December 4, 2026. Independent original Nikon Z7 C 3.80 work.
Build: `--net-log`, on the API44 NEFX line.
Module SHA-256: `41109505751ff5dc433a5eafe9398899ab3295d0fb44ed69a5924fa5b3193a4c`.
Output: `.private/builds/20261204-net-log-01`.
Review: `.private/review/20261204-net-log-01`.

## What it logs

The existing module worker reads six proved main-CPU fields:

- Phone radio and listener request states at `0xA18E20DD/DE`.
- PC native connection notification state at `0xA18E2F0B`.
- PC AP and STA start-request states at `0xA18E2E0C` and `0xA18E2E70`.
- The last published IPv4 bytes at `0xA286EF49`.

The private network map records their native writers and value meanings.
Request state is not proof of a connected peer. IPv4 can be stale.
No unproved link, transfer-busy, Bluetooth pairing or airplane field is read.
The AP/STA request fields identify request paths, not a persistent mode switch.

`A:\Z7NET.DAT` contains an initial record and records of changed values.
Each has a sequence number and a millisecond timestamp. The first 32 records
stay pinned. The remaining space holds the latest 224 records. The header
reports polls, record count, lost middle records and any layout refusal.

Polls are at least 100 ms apart and depend on the existing worker cadence.
A short transient can be missed. Separate reads can straddle a native update.
The worker saves after three quiet seconds or ten busy seconds, at least ten
seconds between attempts. It allows at most 40 attempts per boot, including
file errors. There is no shutdown hook or forced final save.

The logger changes no callback, timer, property, radio setting or socket.
It reads no auxiliary memory and makes no explicit cache call. New logger
stores are confined to its own memory and worker call stack. The existing
NEFX features keep their normal behavior. The logger adds no menu row.

Decode with:

```
.venv/Scripts/python.exe tools/decode_z7_net_log.py PRIVATE_DAT --output PRIVATE_JSON
```

## Scoped checks

### Fields and records

The scoped Unicorn audit passed 56 checks. The AST-only script checks passed
20 cases. The field proof checks six bindings, 16 writer/copy sites, four stock operation
table entries and four context literals. The Unicorn audit executes original
field setters and the exact packaged logger worker. Clock, request callbacks
and file boundaries are supplied. This is not a full host boot or radio test.
It checks decoding, timestamps, unchanged polls, overflow and first/last retention.

### Saves and memory

The audit checks quiet and busy saves, the 40-attempt cap, open/write/short-write/
close failures, retries, clock wrap and four refusal cases. Store and read traces
cover all worker cases. Only whitelisted main fields and guards are read outside
owned memory. Only clock and file entry points are called.

### Prior builds

All eleven requested candidates rebuild byte-identically: `f733cefa`, `2d8722a8`,
`d16a3ef0`, `542dcd85`, `2f9a79af`, `202aae14`, `8a7982ca`, `c90d5d67`,
`6c91d608`, `fcdc6e46` and the frozen font fix `0a541ae7`.
Starlight 01 uses its exact reviewed source snapshot because 02 changed the
same build profile. New outputs are under `.private/builds/`.
No long gate or full NEFX QEMU menu walk was run.

## Owner camera steps

These steps need separate owner approval for staging and a camera run.
The prepared stage and restore scripts have not been run.

1. Power on with Wi-Fi off. Leave the camera awake for about 15 seconds.
2. Pair or connect through SnapBridge using the stock controls. Transfer one
   existing photo to the phone. Note the order and wait about 15 seconds after
   the transfer. A Bluetooth-only pairing may cause no logged Wi-Fi change.
3. Close the phone Wi-Fi connection. Use Connect to PC with the camera's own
   Wi-Fi. Make a short transfer using the normal paired-PC workflow. Note
   whether you used direct/AP or an existing router/STA profile. Wait about
   15 seconds. Do not use the WT-7 for this test.
4. Turn airplane mode on with the stock control. Wait about 15 seconds.
   Turn it off. Wait about 15 seconds. The logger observes resulting service
   changes; it does not log the airplane setting itself.
5. Close the connections. Keep the camera awake and quiet for at least
   15 seconds, then power off. Return the card and report the action order.

Pass: the camera behaves exactly as stock, and the decoded log shows the
observed service-state changes in the reported order. No layout refusal or
unknown value appears. Request completion and IPv4 are consistent with the
chosen workflows. A missed short transient is a polling limit, not proof that
it did not occur. The final record is the last saved observed change; it is
not a power-off marker. Report anything odd and stop the test.

The unrun restore script copies `Z7NET.DAT` and other logs before parking this
module and restoring everyday `8dcee0e0`. The unrun stage script requires a
complete prior staging record, identity match and owner approval quote. It
accepts the same known priors as the updated playback stage scripts, with
`0a541ae7` gated on its frozen review. No card access, staging, flash or push
was performed while preparing this logger.
