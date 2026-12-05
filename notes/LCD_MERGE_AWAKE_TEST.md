# Keep awake during merges: camera test

December 4, 2026. Independent original Nikon Z7 C 3.80 work.
Build: `--merge-awake`, the Starlight view build plus keep-awake.
Module SHA-256: `973353b44535ccb439c182dbd69d29a7ac5ccc2aca21737b990b30d189d37d87`.
Output: `.private/builds/20261204-merge-awake-01`.
Review: `.private/review/20261204-merge-awake-01`.

## What it does

Until now, a long in-camera merge needed Custom Setting c3 Power off delay,
Menus, at 10 minutes. A longer merge could still be cut off.

While a merge runs, the module now makes the same two refreshes a button
press makes:
- display and menu activity, `0x102E3D9A` with flags 1|2;
- the standby restart, `0x101D81A2`.

It makes them at most every 500 ms. The calls happen in the merge's read and
write loops, so no stretch of a merge goes without one.

When the merge ends, the refreshes stop and the camera's own c3 delay
counts down from the last one. Nothing else changes:
- no menu row;
- no stored setting;
- the c3 values stay as you set them.

Upstream's Z7 II uses the same two refreshes during its merges. The Z7
entries were found independently on C 3.80.

The module checks the first two instructions of both entries once per boot.
If either differs from stock C 3.80, it skips the refreshes and the merge
runs as before.

## Scoped checks

- **Emulator.** `tools/audit_z7_merge_awake.py` runs the exact module
  against the stock MAIN image and passes 27 checks:
  - no call while idle, saved or failed;
  - the call order clock, display(3), standby;
  - the 500 ms limit, including clock wraparound;
  - each changed entry instruction refuses;
  - one refresh per 256 KB read or write chunk when chunks are 600 ms apart;
  - reads and writes unchanged when no merge runs;
  - no stores outside module memory.
- **Private research** ran the stock power-task path in Unicorn: standby
  restart message `0x420D0013` becomes power-controller request
  `0x06000000`. The countdown itself is not visible in Unicorn.
- **Rebuilds.** 16 earlier builds rebuild byte-identically, including Starlight
  `99f8c313`, network log `41109505` and NEFX `f733cefa`. No long gate was
  run.

## Owner camera steps

These steps need separate owner approval for staging.
1. Set Custom Setting c3 Power off delay, Menus, to **1 min**. Note your
   usual value so you can set it back.
2. Use a tripod and steady light, at 1/8 s or slower. Set Pixel shift
   shooting, Number of shots, to 8 and shoot one group.
3. Start In-camera merge. Then touch nothing. Note the start time.
4. **Pass:**
   - the screen stays on until the status shows the merge is done, which
     takes well over 1 minute;
   - about 1 minute after the end, the camera goes to standby on its own.
5. Note the merge time, and check the root of the card for `PS_nnnn.TIF`,
   `.DNG`, `.JPG` and `.NEFX`. This is the first camera merge on the NEFX
   line. A left-over `PS_nnnnN.TMP` with E16 means the NEFX rename was
   refused.
6. Set c3 Menus back to your usual value. Check that Starlight view (d9) still
   works.

**Fail:** the camera sleeps or powers off before the merge ends, or
anything else odd. Stop and report it.

## Undo

`.private/restore-after-lcd-merge-awake-01.py` saves the module logs, parks
this build as `Z7APP.LCD-MERGE-AWAKE-01.disabled` and puts everyday
`8dcee0e0` back.
