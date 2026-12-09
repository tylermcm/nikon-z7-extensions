# Credits and provenance

Nikon Z7 Extensions (`tylermcm/nikon-z7-extensions`, formerly WonderLanternZ7)
is an independent, modified research workspace for the original Nikon Z7. It
started from WonderLantern's z7-qemu emulator and builds on the projects below. Their authors' copyright notices and
licenses remain in the component directories; this repository does not replace
them with a single blanket license or claim endorsement by their maintainers.

## JKWTCN — Z7II extensions

**[JKWTCN/z7ii-extensions](https://github.com/JKWTCN/z7ii-extensions)** is the
foundation for the SD-loaded module architecture and several display-feature
concepts used in this port. The inspected source is pinned at
[`50a22b24c50619cffa646dac386e8334659f475a`](https://github.com/JKWTCN/z7ii-extensions/tree/50a22b24c50619cffa646dac386e8334659f475a).

The original module format, CRC/relocation approach, linker layout and LLVM
build approach derive from that work. Custom-DISP page/component concepts and
specific adapted drawing/geometry approaches are credited in the component's
[NOTICE.md](z7-native-modules/NOTICE.md). Copyright (c) 2026 JKWTCN; the
[MIT license](z7-native-modules/LICENSE) is preserved.

The optional original-Z7 startup read-retry policy also adapts
[`e9879e0`](https://github.com/JKWTCN/z7ii-extensions/commit/e9879e077028b20fc799b9bc13f7e585b71e9f32),
JKWTCN's later MIT first-boot host fix. The [comparison](notes/Z7II_FIRST_BOOT_COMPARISON.md)
records the independent memory-layout assessment and offline validation.

The original-Z7 host bindings, camera addresses, ownership/scheduling changes,
test tooling and incremental hardware trials are independent modifications.
Z7II binaries and native addresses cannot be substituted for the original-Z7
port. Upstream hardware claims describe their own target and are not evidence
that this port is verified on the original Z7.

## WonderLantern — Z7 QEMU lab

[WonderLantern/z7-qemu](https://github.com/WonderLantern/z7-qemu), pinned at
`97abf0b81cd3211f8374a38987a0beaf4549b90f`, supplies the emulator-lab foundation.
Its [GPL-2.0-or-later license and component notices](z7-qemu/COPYING) remain in
place. Local emulator changes and assisted tests do not establish physical
camera behavior.

## WonderLantern — Z7 extensions

[WonderLantern/wonder-lantern-z7](https://github.com/WonderLantern/wonder-lantern-z7),
pinned at [`2f61604fccf77598248c55c9d4c5424b7e6befc3`](https://github.com/WonderLantern/wonder-lantern-z7/tree/2f61604fccf77598248c55c9d4c5424b7e6befc3),
is the sibling original-Z7 project whose features were ported here for
[issue #13](https://github.com/tylermcm/nikon-z7-extensions/issues/13). This
project itself grew out of WonderLantern's earlier repositories. Copyright (c)
2026 WonderLantern; their MIT license covers the ported features:

- a15 Wide-area AF detection (`wide_area_af_z7.S`, `wide_area_af_z7.py`; the six
  detection adapters are ported instruction for instruction)
- d13 Focal length display (`focal_length_z7.py`, `focal_length_menu_z7.py`)
- f8 Auto ISO double-press (`iso_double_click_z7.py`, `iso_double_click_menu_z7.py`)
- f9 Custom AF-ON function (`af_on_af_c_z7.py`)
- f10 Sub-selector navigation (`menu_joystick_z7.py`)
- Type A virtual horizon (`display_type_a_z7.c`, `display_type_a_z7.py`) and the
  compact histogram (`liveview_dual.py`)
- the low-battery red threshold (`display_type_a_z7.c`)

Their design puts several of these in body firmware through a flashed loader.
Here every one is rewritten as an opt-in part of the SD-card module
(`Z7APP.BIN`), with no body or host change. Each feature's note in
[notes/](notes/) names the upstream files it used and what changed.

Three upstream files, `grid_z7.py`, `grid_native_z7.py` and `settings_z7.py`,
carry `LicenseRef-Wonder-Lantern-Community` (the Wonder Lantern Community
License), not MIT. They were read only for which rows, values and grid choices
exist and for Nikon firmware addresses; no code from them is copied here. The
2x2 grid name reuses this project's own Center cross layout.

Upstream hardware reports describe their builds, not these ports. Nothing here
is an official Wonder Lantern release.

## totwoto02 — Z7 firmware extensions

[totwoto02/z7-firmware-extensions](https://github.com/totwoto02/z7-firmware-extensions),
pinned at `96d03002220ecb0da9e387f88361632b9c3daa54`, supplies the earlier
extension/research foundation. Its [LICENSE](z7-firmware-extensions/LICENSE)
covers original project code/documentation under MIT, except four sound
implementation files identified in
[THIRD_PARTY_NOTICES.md](z7-firmware-extensions/THIRD_PARTY_NOTICES.md). Those use
the retained [Wonder Lantern Community License](z7-firmware-extensions/licenses/Wonder-Lantern.txt).
Keep those scopes separate from the MIT native-module and GPL emulator components.

The three source snapshots above are vendored directories, not Git submodules; the WonderLantern Z7 ports live in `z7-native-modules/` and are not a vendored snapshot.
[UPSTREAMS.json](UPSTREAMS.json) records their provenance and local changes.
Nikon firmware and other proprietary camera assets are not redistributed by
these project licenses. This is not an official Nikon, Wonder Lantern or
JKWTCN release.

## Subject-detector training data

The detector weights in [tools/z7det/models/](tools/z7det/models/README.md)
use the format of the bird AF detector in JKWTCN's Z7 II extensions
([`4219f34`](https://github.com/JKWTCN/z7ii-extensions/tree/4219f346ab150dad02ee51d987ccdcd9a607865f), MIT). They
were trained on CUB-200-2011 (Caltech), COCO 2017 (COCO Consortium), AP-10K
(Yu et al.) and Oxford-IIIT Pet (Oxford VGG). The weights contain no images.
Because CUB-200-2011 and AP-10K (as MMPose describes it) carry non-commercial
terms, the weights are offered for non-commercial research and educational
use only. The terms and citations are listed in the
[weights README](tools/z7det/models/README.md#training-data-and-terms).
