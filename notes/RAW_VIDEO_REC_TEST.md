# RAW video step 2: first 1080p RAW recorder, camera test

Build `651ae58b` (`tools/build_z7_lcd_volatile.py --raw-rec`): the step-1
RAW video probe (`cfd5be9e`, camera-tested twice) plus the first RAW
recorder (`z7-native-modules/plugins/raw_probe.h`, part 4). It sits on the
combined trap-fire build (trap focus a14 plus pixel shift), as step 1 did.

While Nikon records a **1920x1080 movie at 30p or 24p**, the module also
writes every sensor frame it catches, uncompressed packed 12-bit RAW, to its
own file `Z7RFnn.RAW` in the card root. Nikon's MOV is recorded as normal
alongside it. Limits per clip: one RAW file, at most 15 s (450 frames, about
1.6 GB); at most 4 RAW clips per power-on. 1080p 50/60p and 4K make no RAW
file (they are measured only, as in step 1). The module stops writing RAW
for the rest of a clip if the card falls behind, so Nikon's recording keeps
priority.

Files in the card root after this test: `Z7RVP2.DAT` (log; the step-1 runs
left `Z7RVP.DAT` and `Z7RVP1.DAT`), `Z7RF21.RAW` .. `Z7RF24.RAW` (RAW
clips) and `Z7RC2n.RAW` (crops from clips without RAW). No benchmark this
time (it ran once already).

## Before

- Battery charged. The staging script checks for at least 20 GB free.
- Lens on, cap off. A tripod or a table, pointed at a well-lit scene with
  detail (text, a bookshelf, foliage), as in step 1.

## Steps

1. Power on in **photo mode** and wait **15 s**.
2. Switch to **movie mode**. Frame size/rate **1920x1080 30p**. Wait 5 s.
   Record **10 s** holding still, stop, then wait **15 s** without touching
   anything.
3. Frame size/rate **1920x1080 24p**. Record **10 s** while panning slowly
   across the scene, stop, wait 15 s.
4. Frame size/rate **1920x1080 30p**. Record **20 s**, stop, wait 15 s.
   (The RAW file stops at 15 s by design; the movie goes on.)
5. Frame size/rate **1920x1080 60p**. Record **5 s**, stop, wait 15 s.
   (No RAW expected.)
6. Frame size/rate **3840x2160 30p**. Record **5 s**, stop, wait 15 s.
   (No RAW expected.)
7. Back to photo mode, wait 10 s, power off. Take the card out.

Report anything unusual, with the step number: a recording that stops by
itself, a card warning (for example that the card is too slow), a freeze or
slow response, an error message. If a recording stops by itself, just carry
on with the next step.

Like step 1, this build needs about 1.74 MB of module memory (7 KB more than
step 1). If the camera cannot give it, the module does not load and the
camera runs stock: no Trap focus (Custom Setting a14) and no Pixel shift
shooting menu. If you see that, power off and report it.

## What comes back

- `Z7RVP2.DAT`: `tools/decode_z7_rawprobe.py` prints per clip whether RAW
  armed and why (frame rate, geometry), the frames written and missing, the
  write times and MB/s while recording, TORN/LATE flags, and Nikon's movie
  chunk queue.
- `Z7RF2n.RAW`: `tools/z7_raw_rec_to_dng.py Z7RF21.RAW --log Z7RVP2.DAT`
  checks the file against the log (BYTES samples), lists every frame, and
  with `--dng`/`--png` writes DNG and quick-look frames.
- The MOV files: they should play normally on the PC.

## Restoring

The restore script (owner OK required) copies the log and crops, parks this
build as `Z7APP.LCD-RAW-REC-01.disabled` and puts the combined trap-fire
build a194c556 back. The RAW files stay on the card until they are copied
off.
