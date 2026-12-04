# Live-view boost probe

December 4, 2026. Starlight View research, step 1. Experimental. It ran on
the camera on December 4; see [Camera run](#camera-run).

| | |
| --- | --- |
| Build | `--lv-boost`, `.private/builds/20261204-lv-boost-01` |
| Module | 72,684 bytes, SHA-256 `2f9a79af6b3a0470be7faccf3050d2b1f933e0d989d90eb315b0532a47429774` |
| Source | `lcd_lv_boost_checkpoint.c`, `lv_boost.h` |
| Base | The NEFX merge build (`f733cefa`, not yet run on the camera). Everything in it is unchanged. |
| Log | `Z7LVB.DAT` on the card |

## Why

Newer Nikon bodies have Starlight View, which brightens live view in very
dark scenes. The Z7 has no such mode. The simplest way to brighten what you
see is to change the tone tables the camera already sends to the image
processor for live view. Photos use a separate upload and stay as they are.

## What the probe does

The firmware sends live-view color tables through an upload routine
(0x100D6130, entry slot 0xA1D87FFC). The probe copies that routine into
module memory and points its uploader calls at the module. This is the
same method the photo tint test used on the photo routine.

On live-view uploads, every second upload gets a copy of Nikon's tables
with a +2 EV curve: 4x in the shadows, with highlights rolling off and no
hard clip. Nikon's own tables are never written.

The alternation is on purpose. The view should switch between normal and
bright each time the camera sends new live-view tables. That shows which
camera actions cause an upload.

The probe installs nothing in either of these cases, and logs which one
happened:

- the routine's bytes don't match C 3.80;
- the entry slot doesn't hold Nikon's entry.

## Questions the run answers

1. Does live view get brighter on a boosted upload, without a hang or
   artifacts?
2. Does live-view auto exposure pull it back down?
3. Which actions send new live-view tables?
4. Are photos unaffected?

## Checks run

- Emulator, `tools/audit_z7_lv_boost.py`, 45 checks. The relocated routine
  runs end to end through the installed entry. The fixture answers Nikon's
  uploader and callbacks. The checks cover:
  - **Install.** The copy equals the firmware except at the 11 rewritten call
    sites, and each site leads to the right target.
  - **Refusals.** If the entry slot holds something else, the probe waits.
    If a firmware byte has changed, it installs nothing and logs the refusal.
  - **Live path.** The first live upload is unchanged and the second gets the
    boosted copy, with exact table values. A repeat call in the same upload
    gets the same answer, and the two buffers alternate. Nikon's tables are
    never written.
  - **Pass-through.** Photo uploads, other layouts, unexpected pointers and
    table values over 4095 go through unchanged.
  - **Log file.** The header and records match the uploads. The file keeps the
    first 16 records and the last 48.
- Log timing: the first save can come right after the first live upload.
  After that, the log saves after three quiet seconds or ten seconds since the
  last save, at most 40 times. That is the same rule as the color logger that
  already ran on the camera.
- Rebuilds: NEFX `f733cefa`, JPEG `2d8722a8`, merge8 `d16a3ef0` and trap log
  `542dcd85` are byte-identical.
- Stack: 144 bytes at the deepest point, on the upload path. That is the
  hook, the root copy and the log record.

## Camera steps

Shoot in P or A mode, any lens, in a normally lit room. Live view can be on
the monitor or the EVF.

1. Switch on and wait for live view. Note whether it looks normal or
   bright.
2. In the i menu, change the Picture Control to another one, then back.
   Note normal or bright after each change.
3. Change white balance (Auto to Daylight, then back to Auto). Note after
   each change.
4. Open the menu and leave it. Then play back a photo and return. Note
   after each.
5. In a bright state, point at a dark corner and watch for 3 seconds. Does
   the view stay bright, or fade back to normal (auto exposure undoing the
   boost)?
6. Take one photo in a normal state and one in a bright state, of the same
   scene.
7. Leave the camera on for 15 seconds without touching it, so the log
   saves. Then switch off.
8. Bring back `Z7LVB.DAT`, the two photos and your notes.

If live view freezes or the camera stops responding, switch it off. If it
won't switch off, take the battery out. Then the restore script puts the
everyday module back.

## Camera run

December 4, 2026. Staged over the merge8 build. Rear screen, P and A modes,
indoors.

- **Brightening works.** Live view gets brighter on boosted uploads, with no
  hang and no artifacts.
- **Auto exposure leaves it alone.** The view stays bright on a dark corner.
- **What sends new tables:**
  - each Picture Control change sends one live upload, so the view flips
    every time;
  - using a menu flips the pattern as well;
  - each shot sends two uploads about 200 ms apart (0x42170801, then
    0x42170802), so the view flips for a moment after a shot and then flips
    back. With a boost on every upload, this blink goes away.
- **Photos are unaffected.** Two shots of the same scene, one in each state,
  have the same exposure settings. Their brightness is within about 5%, which
  is normal handheld framing change; a +2 EV leak would be about 4x in the
  shadows.
- **Log.** `Z7LVB.DAT` restarts at each power-on, so it covers only the last
  one:
  - 13 live uploads, 6 boosted, none passed through, install OK;
  - four uploads in the first 2 seconds after power-on;
  - every Nikon live table was the identity curve;
  - d8 was On and a11 was Off.

## Log format

`Z7LVB.DAT` starts with the magic `Z7LV`, then:

- the version (1);
- the record size;
- counters: messages, uploads, live, boosted, passed, prepared, installed,
  saves, records.

Then 64 records: the first 16 uploads, then a ring of the last 48. Each
record holds:

- the time;
- the message number and code;
- the handle and root;
- the live count;
- flags: 1 live, 2 boosted, 4 tables ok, 8 repeat call;
- the d8 and a11 settings;
- six nodes from each of Nikon's three live tables.

## Next

If the view brightens and stays bright, step 2 is a menu switch. It would
boost only when the scene is dark, and pair that with a11 Low-light AF On
and d8 Apply settings to live view Off.

If auto exposure undoes the boost, the next place to look is the live-view
exposure target.
