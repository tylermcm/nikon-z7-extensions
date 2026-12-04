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

Pixel shift is camera-verified on the original Z7 for four shots: the Photo
shooting menu entry, one-press capture of uncompressed 14-bit NEFs, and an
in-camera merge to TIF with alignment and brightness matching (November 28,
byte-for-byte equal to the [computer merge](notes/PIXEL_SHIFT_MERGE.md)). DNG output
from the same merge is camera-verified too (December 3, byte-for-byte equal to
the computer). 8-shot groups are camera-verified too (December 3): the merge
averages the two sets of four, byte-for-byte equal to the computer, with
about 0.71 of the 4-shot noise. JPEG and NEFX merge outputs are built and checked on
the PC (NX Studio develops the NEFX as a merged raw), awaiting a camera run.
Next, in order: 16- and 32-shot
half-pixel series with Z7 sensor-move steps, then automatic calibration for each
shot count. No model-specific native setters are copied from the Z7 II.
