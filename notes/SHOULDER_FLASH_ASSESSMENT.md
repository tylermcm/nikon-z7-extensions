# Top display picture splash: flash assessment (December 9, 2026)

**Status: research only. Nothing has been flashed and no card file has been
built.** This note traces how a modified top-display firmware (ex1610) would
be installed, and every way that could go wrong. The emulator bench is
`tools/shoulder_splash_lab.py`; background is in
[SPLASH_RESEARCH_2026-12-09.md](SPLASH_RESEARCH_2026-12-09.md).

Confidence labels: **[C]** confirmed in disassembly, **[I]** inferred.

## The lightest possible flash

- **Component-only update.** Only an `EX1610??.BIN` file goes on the card
  (for example `EX161037.BIN`). There is no EG, VR or `Z_7_` file and no
  `Z7APP.BIN`, so MAIN is not touched. MAIN's updater supports an EX-only
  card: the type-1 file has its own enable callback, acceptance check, detect
  bit and install stage. **[C]**
- **Changed content is confined to two application sectors.** The patch
  touches flash sector 5 (6 bytes at `0x080289F8`) and sector 6 (54-byte hook
  plus 1536-byte bitmap at `0x08050000`, in an unused zero area that nothing
  references). Sectors 0-4 hold the startup code, the RAM flasher and the
  version strings; they are byte-identical to stock. Sector 7 holds the
  commit marker and footer; it is also byte-identical to stock. The cave was
  moved out of sector 7 for this.
- **Same version.** `03.70.00` is unchanged in all three places: `0x08003700`
  (read by MAIN), `0x080037F0` and `0x0807FFF0` (the MCU boot gate).
- **What we cannot make lighter:** how much Nikon's updater writes. It sends
  a full 512 KiB image. The MCU flasher takes 128-byte blocks at any index,
  and we have not extracted which blocks MAIN's driver sends (see the open
  items). A partial flash, sending only sectors 5 and 6, would need our own
  transfer code talking to Nikon's flasher. That would be untested custom
  code on the riskiest step, so it is **not recommended**.

## Install path, step by step

1. **Accept (MAIN, `0x101B5ECC`)** **[C]**
   - The file size must be exactly `0x80002`.
   - MAIN reads 14 bytes at file offset `0x3700`, the version string, for
     display only. It compares no version, so a same-version reflash is
     allowed.
2. **Power gate (`0x101F3EDC`)** **[C]** The battery state must be valid,
   otherwise the update is refused before anything is written.
3. **Commit (`0x101B6E4E`)** **[C]**
   - MAIN reads the whole file into RAM.
   - The CRC-16/XMODEM over all `0x80002` bytes must be 0. If not, the update
     returns error 3 ("FW update failed.") **before any MCU I/O**.
   - The trailer is then dropped and `0x80000` bytes are staged.
   - **The lab checks that the patched file passes this gate (trailer
     `0x055C`).**
4. **Execute (`0x101F4140` → `0x101F3EF6` → EX stage `0x101B7294`)** **[C]**
   - It suspends and resumes the module loader.
   - It starts the EX MCU driver group (tasks EXMCUSRV and EXMCUFUP;
     ExMcuService, ExMcuProtocolSer). The SYSC pass-through command is
     `BSSendExMcuCommand`.
   - The result is waited on with a 300-unit timeout per step. On failure or
     timeout MAIN reports "FW update failed." and does not loop.
5. **MCU flasher (ex1610 itself)**
   - **[C]** The flasher lives in sector 0 at `0x08001000`. It is copied to
     RAM at `0x2003C000` at every boot.
   - **[C]** Command 5 programs a 128-byte block at `0x08000000 + index*128`.
     It erases a sector when the index reaches a sector start (indices 0,
     0x80, 0x100, 0x180, 0x200, 0x400, 0x800 and 0xC00 = sectors 0-7).
   - **[C]** Writes are **not** range-checked, compared, skipped or read
     back.
   - **[C]** The commit step rewrites the footer block at `0x0807FF80`,
     which holds the marker `0x0807FFF0`.
   - **[C]** Status goes back to MAIN through the RTC backup registers.
6. **Boot gate (ex1610, `0x08000D3C`)** **[C]**
   - The reset handler always runs the app startup code. That code compares 9
     bytes at `0x080037F0` with `0x0807FFF0`.
   - If they match, the app runs. If they differ, the MCU stays in the RAM
     flasher (recovery mode).
   - There is **no image CRC or signature anywhere in ex1610**, so the
     modification itself is not detected.

## Brick routes

| # | Route | Applies to a stock EX update too? | Our mitigation / status |
|---|-------|---------------------------|-------------------------|
| 1 | Wrong size or bad CRC | n/a | Rejected **before any MCU write**: safe failure. Lab checks size and CRC gate. **[C]** |
| 2 | Low battery | yes | MAIN refuses to start. Use a full battery anyway. **[C]** |
| 3 | Module code running during the update | yes | Card must hold only the EX file: no `Z7APP.BIN` (December 4 audit rule). |
| 4 | **Power loss or transfer error while sector 0 is erased or rewritten** (reset vector + flasher) | **yes, if MAIN's driver sends sector-0 blocks** | Permanent MCU brick with no recovery. Our file cannot make this worse because sectors 0-4 are identical to stock, but **the risk is real for every EX flash**. Whether the driver rewrites sector 0 is still open. |
| 5 | Power loss while sectors 5-7 are written | yes | Recoverable in principle: the marker won't match, so the MCU boots into the flasher. Not verified that MAIN detects this and resends. **[I]** |
| 6 | Marker mismatch after commit | yes | Endless recovery loop (soft brick). Our sector 7 is identical to stock, marker `03.70.00`. **[C]** |
| 7 | **Patched code faults at runtime** | **no, ours only** | The marker matches, so the MCU never enters recovery. If the app crashes on every redraw, reflashing depends on the app's own update path, which could be unreachable. **This is the main route specific to our change.** Mitigation: the hook is 54 bytes, uses no stack or RAM except a fixed 1536-byte framebuffer copy, and runs the stock instructions when off. It was emulator-tested on 353 frames plus a MAIN-sent trigger frame. |
| 8 | ex1610 has other duties | unknown | If this MCU also handles power, buttons or dials, a dead MCU could disable more than the top display. Not mapped. |
| 9 | Rollback | — | Reflash the stock `EX161037.BIN` (CRC `0x79AC`) the same way. This needs routes 4/7 not to have happened. |

Not a brick: **redraw timing.** The MCU only recomposes when one of its 65
validated fields changes. A trigger change alone waits for the next real
change.

## Sector-0 trace (December 9, later)

- **[C]** The MCU flasher will erase and rewrite sectors 0-4 if MAIN sends
  block indices 0-0x3FF. It retries each block and the footer 3 times. On a
  fatal error it hangs inside the RAM flasher, which can be recovered by a
  reflash.
- **[C]** Entry: MAIN sends an SPI command to the running app. The app
  dispatches it through `0x080012A8` to `0x08000DA8` → `0x0800021A`, which
  jumps to the RAM flasher at `0x2003D119`. The boot-gate mismatch is the
  fallback. The footer and marker are written last.
- **[C]** MAIN aborts on a timeout and does not retry the whole image. The EX
  stage poller `0x101F3C16` makes up to 40 waits of 1000 units each.
- **Still open: whether MAIN sends indices 0-0x3FF.** The block loop runs in
  the EXMCUFUP task, reached only through runtime vtables, so static analysis
  can't settle it.
  - **No longer leaning either way.** An earlier reading took the driver's
    `0x20000`/`0x40000`/`0x80000` requests (`0x10058874`/`0x100588C0`/
    `0x10058904`) as "program the boot / 256 KiB / 512 KiB region". On a
    closer read **[C]** those values are **event-flag bit masks**, passed to
    the clear/wait-event helpers (`0x10170BEE`/`0x10170C32`); the three stubs
    are just three commands (opcodes 5/6/7) distinguished by event bit, not
    three region sizes. That pillar of the "rewrites sector 0" guess is
    **withdrawn.** What remains is only that the whole `0x80000` is staged
    from offset 0 and a `0xFFF` count appears near the DMA setup — both
    ambiguous. The question is genuinely open.
  - The real block-send command is **opcode 5**, stub `0x10058875`, held in
    the EX driver vtable at `0x11EAB1B0`. Its caller (the EXMCUFUP block loop)
    is reached only through that vtable, so static analysis cannot read the
    loop bounds. **[C]**

### QEMU dry run (December 9, later)

`tools/.../ex_dry_run.py` (scratch) stages the stock EX file in guest RAM,
primes the accept-step state, and calls the commit gate `0x101B6E4E` and the
EX install stage `0x101B7294` directly, with breakpoints on the driver stubs
and read-watchpoints on the staged image. Result:

- Commit gate returned success; EX stage returned success; the driver service
  group started. **[C]**
- **No firmware block was ever sent.** Over the watch window the only EX
  traffic was the ordinary periodic top-display state (the shared packer
  `0x10068D36`), no opcode-5 block writes, and **neither read-watchpoint
  fired** — MAIN never read the staged image at offset 0 or at `+0x20000`.
- Cause: the transfer is gated on the MCU's firmware-update handshake. The
  QEMU test peer (`z7_exmcu_shift`/`z7_exmcu_packet`) is deliberately a
  minimal idle/lens responder and does not model the update protocol, so the
  EXMCUFUP worker waits and never reaches the block loop. The dry run
  therefore **cannot** answer the sector-0 question as built.

- **To settle it without hardware:** add a firmware-update responder to the
  QEMU EX-MCU peer, driven by the MCU flasher's own command loop
  (`0x08001B00`: opcode 5 program-block, status opcodes 0x35/0x36/0x37/0x3A/
  0x3B/0x5D, commit footer), so MAIN's EXMCUFUP worker proceeds and the block
  indices it sends can be logged. This is a real but non-trivial build (a C
  change to the QEMU model, plus imitating the MCU bootloader's status
  replies). It is the only route found that answers the question offline.

## Open items before any real flash

1. **Settle MAIN's EX driver block range** (QEMU dry run, above) (ExMcuProtocolSer / EXMCUFUP):
   which block indices it sends (does it erase sector 0?), in what order, and
   its retries and timeouts. This decides route 4.
2. Confirm what MAIN does when the MCU starts in recovery mode (route 5).
3. Map what else ex1610 controls (route 8).
4. Decide on a boot-time trigger, or accept that the splash shows on the
   next change.

Until item 1 is answered, an EX flash, stock or modified, carries the
unquantified sector-0 risk in route 4.

## Responder attempt (December 10)

Goal: drive MAIN's real update applet in QEMU far enough to log the block
indices it sends, which answers the sector-0 question.

Result: the applet now runs end to end in the emulator, but **MAIN transmits
no firmware blocks**, so the question is still unanswered.

- With three orthogonal gates forced (propriety/battery `0x101B5BE8` → ok;
  the 50 MiB work-buffer alloc `0x101F3B72` → a harness buffer; the card read
  `0x101B6CCE` → copies the staged EX file), the applet `0x101F3EF6` reaches
  its completion poller `0x101F3C16`. **[C]** Forcing those three is
  methodologically clean: none chooses block indices.
- After the EX stage `0x101B7294` ran and started the driver service group,
  the guest ran freely. The **only** EX traffic was the ordinary idle
  state/lens frames. **No flasher-entry command and no opcode-5 block write
  ever appeared.**
- **Why:** QEMU has no real MCU. The `exmcu_test_device` peer is a minimal
  frame-faker, not ex1610, and has no firmware-update agent. The MCU never
  enters its flasher or prompts for blocks, so MAIN's EXMCUFUP worker has
  nothing to talk to and emits nothing. "Observe what MAIN sends before it
  blocks" therefore fails — MAIN sends nothing until the MCU acknowledges
  flasher entry.
- **What a working responder needs:** a faithful MCU-side update agent
  (flasher loop `0x08001B00`, send `0x0800166C`, receive `0x08001574`,
  program `0x08001310`, footer `0x080015F8`). Obstruction: the flasher's wire
  format is set by a SPI/DMA driver it builds in RAM at init (`0x080020E4`),
  and MAIN's side lives in the EXMCUFUP worker, reached only through a runtime
  service vtable (`0x11EAB160`, op5 at `0x11EAB1B0`) and a descriptor-table
  task (ID `0x10109`) with no statically localizable entry. Neither end's
  opening handshake is in the image to copy.

**Conclusion (offline):** the sector-0 question is blocked by a two-sided
runtime-indirection wall, not just effort. Remaining routes: (a) a
logic-analyser capture of a real stock EX update, or (b) a much larger
emulation reconstructing the runtime SPI dispatch on both sides. Forcing the
applet past gates that *do* affect block selection would give an untrustworthy
answer and must not be used for a brick-risk decision.
