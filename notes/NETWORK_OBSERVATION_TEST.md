# Network observation test

December 4, 2026. Independent original Z7 C 3.80 work. Offline checks only.

Build with `--net-observe` (also accepts `--net-log --net-observe`).
Module SHA-256: `b042bb10e289899ec256995a665307300f83adfefad8af247c330b3a29f20317`.
Review: `.private/review/20261204-net-observe-01`.
The frozen six-field logger `41109505` stays available as the fallback.

The existing worker reads twelve main-CPU fields. They cover phone radio and
listener requests, PC connection and AP/STA requests, last published IPv4,
owner lifecycle/activity/phase/service/request states, and the core terminal
notification latch. The file includes their addresses and widths. Raw owner
states have no assumed physical-event meaning. The latch is not a restart count.

The logger adds no callback, timer, property access, network call, auxiliary
read, cache operation, keep-awake call or shutdown save. Existing NEFX features
keep their behavior. Do not start a pixel series or merge during this test.

Polls are at least 100 ms apart. Records include both read times and the actual
poll gap. Unchanged one-second heartbeats stay in RAM until a state-change save.
Gaps over 250 ms get a record. The first 32 changes and latest 224 observations
are retained. Duplicate records are removed by the decoder.

Four files, `Z7N2001.DAT` through `Z7N2004.DAT`, preserve separate module
sessions. Existing slots are never selected for a new session. An unreadable
or invalid header, ambiguous open error or full set stops slot selection.
Only the native not-found result permits creation. Saves are at least ten
seconds apart, with at most 40 attempts per session. Header and record CRCs
detect partial writes. They do not guarantee survival of sudden power loss.
The trial tag is bound to the exact module hash by the frozen review.

The worker audit passes 92 scoped checks with supplied clock and file services.
All twelve fields have native writer checks. Decoder tests pass 18 cases.
Twenty prior builds rebuild byte-identically, including the fallback logger,
keep-awake, 16-shot merge and everyday. These are not radio or camera tests.

## Owner steps

Staging and camera use need the owner's separate typed approval. The scripts
have not been run. The stage script requires all four session names to be free;
it never clears old logs. Record the action order and elapsed times. Note the
stock timeout settings. Keep the camera awake with normal controls except in
step 5. Do not enable a module keep-awake feature.

1. **Required.** Power on with Wi-Fi off. Wait 15 seconds.
2. Connect with SnapBridge and transfer one existing photo. Note connection,
   transfer start and completion. Wait 15 seconds. **May skip:** phone-path
   correlation then remains unknown.
3. With the phone connection active, enable airplane mode. Wait 15 seconds,
   disable it, and end the phone connection normally. **May skip:** airplane
   and phone disconnect transitions then remain unknown.
4. **Required.** Use Connect to PC with the camera's own Wi-Fi. Note direct/AP
   or router/STA. Transfer one existing original JPEG. Keep the received file
   privately and note its size. Wait 15 seconds. A later approved comparison
   with the original can check that stock transfer's integrity.
5. Close PC Wi-Fi normally, reconnect, and leave the camera until genuine
   standby. Wake with half-press, release, and wait 15 seconds. If stock Wi-Fi
   prevents standby, report that. **May skip:** standby/wake correlation and
   module-session behavior then remain unknown.
6. Reconnect to PC. During a stock transfer of an existing JPEG, switch Off.
   Note when the peer stops and the camera shuts down. Power on normally and
   wait 15 seconds. Do not remove the battery. **May skip:** active-transfer
   power-off behavior then remains unknown. If the transfer finishes first,
   mark that case not exercised.
7. **Required.** Close connections, wait at least 15 quiet seconds, then switch
   Off normally. Report the action order and all saved session files.

Stop on unusual behavior. Pass means normal stock behavior and saved state
changes consistent with the actions actually exercised. A missed transition
or absent shutdown tail is unknown, not a pass or zero cancellation time.
Four occupied slots stop further file logging; restore copies all four first.

Decode each file with `tools/decode_z7_net_log.py INPUT --output PRIVATE_JSON`.
Do not subtract timestamps across sessions. A new file proves module
reinitialization, not auxiliary reset. Polling does not prove socket drain,
runtime mapping stability or general cache/bus visibility. A matching stock
JPEG proves integrity of that transfer only. File activity may affect sleep.
The unrun restore script copies logs and restores everyday `8dcee0e0`.
No FTP or new network probe is cleared by this test.
