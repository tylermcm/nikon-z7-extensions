# Sub-selector navigation as Custom Setting f10

December 8, 2026. Independent original Nikon Z7 C 3.80 lab build. Issue #13.

| | |
| --- | --- |
| Build | `--subselector-nav`, `.private/builds/20261208-wl-subselector-nav-01` |
| Module | 111,752 bytes, SHA-256 `600df23c246f41f1da110eead2b6735d06a48a45785370bbc8b33c66adf9d22c` |
| Base | the RAW movie switch build `0e088948` (`--raw-menu`), plus f10 |
| Source | `lcd_subselector_nav_checkpoint.c`, `subselector_nav.h`, `subselector_nav_menu.h` |
| Status | Not camera-tested; offline audit and QEMU only |

Ported from [WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7)
(MIT), commit `2f61604`:
[`src/z7_extensions/features/menu_joystick_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/menu_joystick_z7.py)
(the mapping and its MENU/playback rule) and
[`src/z7_extensions/features/settings_z7.py`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/src/z7_extensions/features/settings_z7.py)
(the f10 row). Their sideloading notes:
[`docs/SIDELOADING.md`](https://github.com/WonderLantern/wonder-lantern-z7/blob/2f61604/docs/SIDELOADING.md).

## What it does

- **Custom Settings > f10 Sub-selector navigation**, OFF or ON. It sits at the
  end of group f (Controls), after f7, where WonderLantern puts it. OFF is the
  default.
- While f10 is ON:
  - In MENU, the sub-selector's four directions act as the multi-selector's,
    and its center press acts as OK.
  - In photo playback the same holds, so the center press does whatever
    Nikon's f3 *OK button > Playback mode* is set to.
  - While shooting nothing changes: the sub-selector keeps Nikon's behavior
    (focus point, and its center press as set in f2).
- WonderLantern's rule decides MENU and playback, unchanged: MENU when the
  first page of Nikon's GUI page list is `0x00010002`; playback only when that
  page's type is 3 and the playback task's phase byte is 1.
- Sub-selector diagonals do nothing in MENU and playback, as in WonderLantern.

The row uses Nikon's own row look and images: the code is Nikon's "f10"
image (`0x770`), and "*f10" (`0x7B2`) when ON, in group f's color; the
values are Nikon's OFF/ON images (`0xD1`/`0xD2`). C 3.80 holds the f10 images
although its Custom menu's code table stops at f7.

Known limits, as for a14 and d9:
- My Menu and Recent settings can't list it.
- Reset custom settings leaves it alone.

## How it hooks in

Sideload only: everything is in `Z7APP.BIN` on the installed module host. No
body firmware or host change.

WonderLantern patches the input service's report copy at `0x101B493E` in body
ROM. The module can't do that, so it uses a RAM word at the same point in the
data flow:

1. Nikon's input task handles every input event in `0x101B483E`. It turns the
   switch report (`0xA1F90BF0`) into one group per switch word in the switch
   object `0xA1F90AA0` (+0 current, +4 previous, +8 changed, +0xC pressed,
   +0x10 released; edge routine `0x101AE622`).
2. It then tail-calls the input service's only callback, the RAM word
   `0xA1815A74` (+4 holds its argument), with r0 = the switch object. The stock
   callback `0x10058AF9` hands the groups to the GUI.
3. The module puts its own function in that word and calls Nikon's from it.
   When f10 is ON and the rule says MENU or playback, it moves sub-selector
   right/left/up/down (SW2 `0x80/0x40/0x20/0x10`) onto the multi-selector's
   bits (SW0, same masks) and its center (SW2 `0x8000`) onto OK (SW1 `0x1`),
   and clears the sub-selector bits. It writes the three groups again with
   Nikon's edge rule, using what it delivered last time as "previous", so
   Nikon's GUI sees clean press and release edges, also when the mode changes
   while the sub-selector is held. With no mapping now and none last time it
   leaves Nikon's groups exactly as they are.

Masks come from Nikon's AutoOperation table `0x10634144`.

**Install.** The loader tries once; Nikon registers its callback after that,
so the module worker tries again until it decides. It hooks only when every
fingerprint matches, and only over Nikon's callback `0x10058AF9` with Nikon's
argument `0xA1819748`; it changes only the callback word. Fingerprinted (75
words, all checked against the C 3.80 ROM): the call site and its literals,
the event handler head, the edge routine, the report-to-group and steady
routines, the registration, the stock callback head, the eight AutoOperation
rows used (multi-selector, sub-selector, its center, OK), the sub-selector
center row WonderLantern checks, the page list creator and literal, the
playback task code, literal and initial phase, and WonderLantern's dispatcher
check. The playback task's runtime entry word is checked too. Any mismatch:
the word stays Nikon's and f10 does nothing.

If another port needs this callback word, chain it; don't replace it.

**Row position.** f10 is row 47 of Starlight's list copy (after f7, with a14
and d9 above it). `SSN_INDEX` in `subselector_nav_menu.h` adds one for each
other port that inserts a row above it when its flag is set (d13
`Z7_FOCAL_DISPLAY`, f9 `Z7_AF_ON_FUNCTION`), so f9 then f10 keep Nikon's
order when the ports are merged. Label slot 54 is f10's.

**Saved value.** `A:\Z7SSN.DAT`, a 16-byte record (magic `Z7SN`, version 1,
value, check word), written by the module worker after the value has been
stable for two worker ticks. No file or a damaged one means OFF. Nikon's
`Z7MENU.DAT` is not used.

## Checks

Fast checks only; the camera is the real test.

- **Build.** `--subselector-nav` builds the module above.
- **Other builds unchanged.** Six existing profiles rebuilt before and after
  the change are byte-identical: `--af-buttons` (`e33474d1…`),
  `--histogram-presets` (`f97ba8b4…`), `--inverted-playback` (`9ee04c4a…`),
  `--raw-menu` (`0e088948…`), `--starlight` (`a10bf52a…`) and `--trap-fire`
  (`a194c556…`). Evidence: `.private/builds/20261208-wl-subselector-nav-rebuilds/`.
- **Values fit "Card".** `tools/measure_z7_menu_value_width.py`: Card 75 px,
  OFF 57 px, ON 36 px (`value-width.json`).
- **Offline audit** `tools/audit_z7_subselector_nav.py`: 117 of 117 checks
  pass (`audit-05.json`, 391 s). It loads the built module through the
  original-Z7 host loader in the Unicorn fixture Starlight's audit uses:
  - install (46): all 75 fingerprints match the C 3.80 ROM; the worker waits
    for Nikon's registration, then hooks once; a foreign callback or argument,
    each of 17 changed bindings and a changed playback-task entry each leave
    Nikon's word in place;
  - input (43), through Nikon's own input handler and edge routine: every
    direction and the center press in MENU and playback, held steady, mode
    changes while held, diagonals, untouched cases (OFF, shooting, other
    playback phases, unpublished row, 11 malformed page lists), and 600
    random events against a reference model of WonderLantern's rule;
  - menu (12): 54 rows with Nikon's 51 in order around a14, d9 and f10,
    f10's record, ids, events and label slot, and OK toggling;
  - saved value (16): good, missing and six kinds of damaged `Z7SSN.DAT`,
    save timing, and no rewrite of an unchanged value.

  Worker ticks skip the trap log and RAW probe workers, which need RAM and
  kernel alarms the fixture doesn't supply; their own audits cover them.
- **Unit tests.** 273 run, 271 pass, 4 skipped. The two failures are
  `test_card_inspection` backup tests that fail only inside a worktree, whose
  `.private` is a junction; all 8 of that file pass in the main checkout. No
  test touches this feature.
- **QEMU** (`z7-qemu`, original Z7 C 3.80 host, emulator only). The walk is a
  copy of `tools/probe_z7_display_module.py` with an f10 section
  (`qemu-probe/walk3.py` in the build folder). The walk tool cannot run the
  full module (its NEFX code), so it runs a probe module built from the same
  sources with Starlight, a14, the Nikon menu row look and f10 (65,988 bytes,
  `efdca047…`, `qemu-probe/`). Screenshots are in the build folder:
  - `qemu-05/` (f10 turned ON first), 18 of 19 checks pass:
    - `f10-row-OFF.png`, `f10-row-ON.png`: the row after f7, Nikon's "f10" and
      "*f10" codes, OFF and ON.
    - The hook is installed over Nikon's callback with Nikon's argument.
    - In the f list the sub-selector moves the cursor up (`menu-ss-up-*`) and
      down (`menu-ss-down-*`), left goes back to the group list
      (`menu-ss-left-*`), right opens group f again (`menu-ss-right-*`), and
      the center press acts as OK: it turns f10 OFF (`menu-ss-center-*`). OK
      still works after that.
    - In playback (page `0x2B`, phase 1) right, left and center are mapped
      (`playback-ss-*`). The emulator has no images, so the screen does not
      change; the module's counters and the groups it delivers show the
      mapping.
    - In shooting (phase 4) right and center are left as Nikon has them
      (`shooting-ss-*`).
    - The one failing check, `menu-maps-counted`, expected 6 menu mappings;
      the walk made 5 sub-selector presses in MENU and the module counted 5.
      The check's threshold was wrong.
  - `qemu-04/` (f10 OFF first) shows an emulator limit: with f10 OFF, the
    first raw sub-selector press in MENU leaves the row unchanged (correct)
    but QEMU's menu then stops responding to every key. The same happens with
    no module at all (`qemu-control-stock-01/`: Down moves the cursor, then
    after one sub-selector press Down, Up and OK do nothing). So it is the
    emulator, not the module. With f10 ON the GUI never sees the raw
    sub-selector bits in MENU and keeps working.
  - `qemu-06/` shows a redraw glitch f10 shares with Starlight's d9: right
    after OK on f10, f7's "f7" code is not drawn (`cp-f10-on.png`); after OK
    on d9, d8's code is not drawn the same way (`cp-d9-on.png`). The code
    widget keeps Nikon's image the whole time (f7 `0x76D`, d8 `0x75C`, read
    from the widget table), and the code is back as soon as the cursor moves
    (`cp-f10-refocused.png`). Both rows borrow the row above's control id,
    which is what Nikon's paint looks rows up by. Left as Starlight has it;
    see step 3 of the camera steps.

Not checked anywhere but the camera: key repeat while held, image stepping in
playback, the center press with each f3 setting, pressing MENU while the
sub-selector is held, Nikon's MENU behavior with f10 OFF on a real body, and
saving and loading `Z7SSN.DAT` on a card.

## Camera steps

Staging needs the owner's own approval.

1. Custom Settings > f: f10 Sub-selector navigation comes after f7 and shows
   OFF, with Nikon's "f10" code.
2. With f10 OFF, in the f list push the sub-selector down: the cursor does
   not move.
3. Press OK on f10: it shows ON and the code becomes "*f10". Look at f7
   right then: in QEMU its "f7" code is missing until the cursor moves (d8
   does the same after OK on d9). Note whether the camera shows it.
4. With the sub-selector only:
   - Up and down move the cursor; left goes back to the group list; right
     opens a group.
   - The center press acts as OK (open a page, pick a value).
   - Diagonals do nothing.
   - Hold it in one direction: the cursor repeats like the multi-selector.
5. Leave the menu with the shutter button. In shooting, the sub-selector
   moves the focus point as before and its center does what f2 says.
6. Play back a photo:
   - Left and right step through images; up and down do what the
     multi-selector does.
   - The center press does what f3 *OK button > Playback mode* says (try
     Zoom on/off).
7. Hold the sub-selector right while pressing MENU, then release it: nothing
   repeats or sticks.
8. Set f10 OFF again. Leave the camera on and idle for 15 seconds so
   `Z7SSN.DAT` saves. Power off and on: f10 shows OFF.
9. Set f10 ON, wait 15 seconds, power cycle: f10 shows ON and step 4 still
   works. Set it OFF, wait 15 seconds, power off and bring the card.
