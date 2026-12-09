# Original-Z7 roadmap

This project builds its own feature set for the original Nikon Z7 (C 3.80).
Earlier work aimed at feature parity with
[JKWTCN's Z7II extensions](https://github.com/JKWTCN/z7ii-extensions). That
goal is retired as of December 2, 2026: tracking a second, fast-moving
codebase meant reverse engineering two firmwares instead of one.

Going forward:

- Features are chosen, designed and named for the original Z7. Each is
  researched against Z7 C 3.80 directly.
- The Z7II project remains credited prior art ([CREDITS.md](CREDITS.md),
  [UPSTREAMS.json](UPSTREAMS.json)). It is a place to look for ideas or help
  with a similar feature. Its releases are no longer tracked or matched, and
  no Z7II bindings are substituted for Z7 bindings.
- Vendored upstream source pins and component licenses are unchanged.

[The feature inventory](ROADMAP.json) records each feature's state and
remaining work. `partial` means some implementation exists; `research` means
native foundations or a separate prototype exist; `idea` means nothing is
built and nothing is committed. A `reference_doc` link points at similar
prior art where one exists. Older research notes that mention parity describe
the earlier goal and are kept as historical records.

The current API44 LCD checkpoints include saved grids, four custom DISP presets,
conditional focal display and battery percentage. Newer candidates add LCD
histogram/horizon composition, movie LCD battery admission and the native full
Information display. Their camera gates remain recorded in the exact reviews.
Center cross already supplies one internal horizontal and vertical line, the
2x2 layout.

The combined LCD integration includes [photo highlight stripes](notes/LCD_HIGHLIGHTS_INTEGRATION.md).
Its native warning renderer requires the experimental API72 host, so it cannot
be loaded on the installed API44 host. The combined version-4 settings keep grid,
page and highlight choices together in separate `Z7EXT` journals; existing
`Z7DSP` and `Z7CFG` files remain read-only migration inputs.

The [cumulative movie orientation checkpoint](notes/LCD_MOVIE_ORIENTATION_INTEGRATION.md)
adds guarded offline callback publication after display initialization. It passes
startup integration checks but still lacks task-quiescence and playable-video
verification. It is not cleared for camera use.

Priorities are set by what is useful on the original Z7 and what its native
services can support, checked against this firmware directly. Dual-card UI,
sensor-shift calibration and other capabilities of later bodies are not assumed.

The owner requested deferring the brief startup grid transition. Feature work
continues without making that cosmetic issue a prerequisite. Camera updates
still require an exact installation/recovery assessment and explicit approval.
Offline checks do not establish camera appearance, recording behavior, AF/IBIS
behavior, card durability or recovery.

Starlight view (photo Lv) is camera-verified on the original Z7 (December 4):
Custom Setting d9, after d8, with Nikon's d9-d11 shown as d10-d12. ON
brightens photo live view by about 2 EV; photos and movie mode are
unchanged. Remaining: the EVF, My Menu and Recent settings codes, and Reset
custom settings. See [STARLIGHT_VIEW_TEST.md](notes/STARLIGHT_VIEW_TEST.md).

Trap focus is Custom Setting a14, drawn with Nikon's own a14 code images, and
since December 5 it takes the photo. In MF with a half-press, the trap presses
the shutter through Nikon's own full-press path on the first in-focus report:
one photo per half-press, single frame only, OFF at every power-on. On the camera, build `d46a1521` took six photos, one per half-press,
and the combined build `a194c556` passed again (released December 5). Remaining:
long exposures, other lenses, Exposure delay mode, buffer and card full, the
names of Nikon's busy conditions, and My Menu, Recent settings and Reset custom
settings. See [TRAP_FIRE_TEST.md](notes/TRAP_FIRE_TEST.md).

[`tools/extract_z7_menu_images.py`](tools/extract_z7_menu_images.py) extracts
all 5,381 menu images from the owner's own C 3.80 update and names the Custom
Setting codes (released December 5; no Nikon image is distributed). See
[Z7_MENU_IMAGES.md](notes/Z7_MENU_IMAGES.md).

Pixel shift is camera-verified on the original Z7 for four shots: the Photo
shooting menu entry, one-press capture of uncompressed 14-bit NEFs, and an
in-camera merge to TIF with alignment and brightness matching (November 28,
byte-for-byte equal to the [computer merge](notes/PIXEL_SHIFT_MERGE.md)). DNG output
from the same merge is camera-verified too (December 3, byte-for-byte equal to
the computer). 8-shot groups are camera-verified too (December 3): the merge
averages the two sets of four, byte-for-byte equal to the computer, with
about 0.71 of the 4-shot noise. JPEG and NEFX merge outputs are built and checked on
the PC (NX Studio develops the NEFX as a merged raw), awaiting a camera run.
16-shot groups merge in the camera into a 2x TIF and DNG (about 10 minutes;
[LCD_MERGE16_TEST.md](notes/LCD_MERGE16_TEST.md)). Automatic placement measures
where each frame landed and merges it there: on a printed page at f/8 it used
12 of 15 frames, and the camera's DNG equals a PC re-run byte for byte. Text
pages show no visible gain yet
([LCD_MERGE16_LK2_TEST.md](notes/LCD_MERGE16_LK2_TEST.md)). Since December 5 a
group selects single frame through Nikon's own release-mode settings and
restores them afterwards; a group started from Continuous L at -1 EV passed on
the camera. Next: a quality
test on finer detail, 32-shot merges, then calibration for each shot count. No
model-specific native setters are copied from the Z7 II.

Subject detection (December 7): head detectors for birds, people and
animals, trained on a PC in the exact format of the Z7 II project's bird AF
detector. In a replay of that project's search-and-lock logic, at 10% false
locks, the bird model finds 30.6% of bird frames against 12.3% for the
original weights; people reach 26.9% and animals 13.6%. Nothing runs on the
camera yet. Next: port the detector's plumbing to the original Z7, record
real face frames to set the gates, and time it on the Z7. See
[SUBJECT_DETECTOR.md](notes/SUBJECT_DETECTOR.md).

RAW video (December 6): a probe build measured the card at about 208 MB/s
sustained, enough for 1080p at 30p, and found the sensor's raw frames while
recording. The first recorder build wrote clean 1080p RAW frames next to
Nikon's MP4 but stopped each file after 8 frames; the fix and a Movie
shooting menu OFF/ON row await a camera run. See
[RAW_VIDEO_REC_TEST.md](notes/RAW_VIDEO_REC_TEST.md).

WonderLantern features and Nikon's menu places (December 9): seven
features from WonderLantern's Z7 project are ported to the card module, each
behind its own build flag: a15 Wide-area AF detection, d13 Focal length
display, f8 Auto ISO double-press, f9 Custom AF-ON function, f10 Sub-selector
navigation, the Type A horizon and compact histogram, a 2x2 grid name and
low-battery red. The display settings move to Nikon's places: d14 Virtual
horizon type, d15 Histogram size, d16 Battery percentage, d17 Custom monitor
shooting display with Display 1-5, and a Setup menu Shutter sound row; the h
group is gone. `--wonderlantern` builds everything into one module
(57264e90), which passes its emulator walks and audits. Nothing has run on the
camera yet. Next: the camera test, then the AF-area roles in Nikon's f2. See
[RELEASE_NOTES_2026-12-09_WONDERLANTERN_PORTS.md](notes/RELEASE_NOTES_2026-12-09_WONDERLANTERN_PORTS.md)
and [NATIVE_MENU_PLACEMENT.md](notes/NATIVE_MENU_PLACEMENT.md).
