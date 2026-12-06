# RAW video probe, step 1: camera test

Build `cfd5be9e` (`tools/build_z7_lcd_volatile.py --raw-probe`): the combined
trap-fire build (trap focus a14 plus pixel shift) with the RAW video probe
(`z7-native-modules/plugins/raw_probe.h`). It is a measurement build: it
records no RAW video yet. It answers three questions before any RAW
recorder is written:

1. How fast can the module write to the card? (once-per-card benchmark)
2. Where and how does the sensor deliver raw frames while recording?
   (read-only probe of the frame source registers)
3. What does a raw frame look like? (one 640 x 360 center crop per clip,
   copied to memory during recording and saved after it)

Nothing is written to the card while recording. Files it makes in the card
root: `Z7RVP.DAT` (log; `Z7RVP1..9.DAT` on later power-ons), `Z7RCnn.RAW`
(crops), and temporary `Z7RVB1..9.DAT` (benchmark, deleted right away). The
staging script puts an empty `Z7RVB.RUN` on the card; the module deletes it
once the benchmark has run, so the benchmark happens only once.

## Before

- Battery charged. At least 2 GB free on the card.
- Movie settings: image area FX, no other changes needed.
- Lens on, cap off. A tripod or a table, pointed at a well-lit scene with
  detail (text, a bookshelf, foliage).

## Steps

1. Power on in **photo mode** and leave the camera untouched for **60 s**:
   no half press, no buttons. The benchmark runs about 12-30 s after power-on
   and takes about 5-10 s; the card light may blink. If you touch the camera
   it waits and tries again.
2. Switch to **movie mode**. Frame size/rate **1920x1080 30p**. Wait 5 s.
   Record **10 s**, stop, then wait **15 s** without touching anything (the
   crop and the log are saved after recording).
3. Frame size/rate **1920x1080 60p**. Record 10 s, stop, wait 15 s.
4. Frame size/rate **3840x2160 30p**. Record 10 s, stop, wait 15 s.
5. Frame size/rate **3840x2160 24p**. Record 10 s, stop, wait 15 s.
6. Back to photo mode, wait 10 s, power off. Take the card out.

Report anything unusual: a recording that stops by itself, a card warning,
a freeze or a slow response, error messages.

This build needs more module memory than any earlier one (1.73 MB). If the
camera cannot give it, the module does not load and the camera runs stock:
no Trap focus (Custom Setting a14) and no Pixel shift shooting menu. If you
see that, power off and report it; nothing else is affected.

## What comes back

- `Z7RVP.DAT`: `tools/decode_z7_rawprobe.py` prints the benchmark speeds and
  GO / MARGINAL / NO-GO verdicts for 1080p and 4K, the frame source registers
  per clip (bank addresses, width, height, stride, frame rate from the bank
  index), and the crop records.
- `Z7RC01.RAW` .. `Z7RC04.RAW`: `tools/z7_raw12_to_dng.py` turns each into a
  DNG and a quick-look PNG.

## Restoring

The restore script (owner OK required) copies the log and crops, removes a
leftover `Z7RVB.RUN`, parks this build and puts the combined trap-fire build
a194c556 back.
