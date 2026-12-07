# RAW video step 2: 1080p RAW recorder, camera test

Build `7107416d` (`tools/build_z7_lcd_volatile.py --raw-rec`, RAW recorder 2):
the step-1 RAW video probe (`cfd5be9e`, camera-tested twice) plus the RAW
recorder (`z7-native-modules/plugins/raw_probe.h`, part 4). It sits on the
combined trap-fire build (trap focus a14 plus pixel shift), as step 1 did.

The follow-up build `0e088948` (`--raw-menu`) adds an OFF/ON switch for this
recorder in Nikon's Movie shooting menu: [RAW_MOVIE_MENU_TEST.md](RAW_MOVIE_MENU_TEST.md).

While Nikon records a **1920x1080 movie at 30p or 24p**, the module also
writes every sensor frame it catches, uncompressed packed 12-bit RAW, to its
own file `Z7RFnn.RAW` in the card root. Nikon's movie (MP4) is recorded as
normal alongside it. Limits per clip: one RAW file, at most 15 s (450
frames, about 1.6 GB); at most 4 RAW clips per power-on. 1080p 50/60p and
4K make no RAW file (they are measured only, as in step 1). The module stops
writing RAW for the rest of a clip if the card falls behind, so Nikon's
recording keeps priority.

What changed since the first run (`651ae58b`, 2026-12-06): the first RAW
build wrote clean frames that matched the sensor, but stopped each RAW file
after 8 frames. The first write of a new file is slow (74 and 41.5 ms; later
writes 10-19 ms), and the slow-card check counted it. The check now starts
at the third write. This run is the first with RAW running for most of each
clip, so it is also the first real test of RAW and the movie recording
together.

Files in the card root after this test:

- `Z7RVP3.DAT`: the log. `Z7RVP.DAT`, `Z7RVP1.DAT` and `Z7RVP2.DAT` are from
  earlier runs.
- `Z7RF31.RAW` .. `Z7RF33.RAW`: the RAW clips, about 0.8-1.6 GB each and
  about 3.4 GB in all. `Z7RF21.RAW` and `Z7RF22.RAW` are from run 1.
- `Z7RC3n.RAW`: crops.

No benchmark this time.

## Before

- Battery charged. The staging script checks for at least 20 GB free.
- Lens on, cap off. A tripod or a table, pointed at a well-lit scene with
  detail (text, a bookshelf, foliage), as before.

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

Step 2 was not recorded in run 1; please include it this time.

Report anything unusual, with the step number. That means a recording that
stops by itself, a card warning (for example that the card is too slow), a
freeze or slow response, or an error message. If a recording stops by
itself, just carry on with the next step. A recording stopped by Nikon
during steps 2-4 is the main thing this run checks for.

Known and left alone: the silent-photograph shutter sound can play during
4K recording. It was noted in run 1 and is not being investigated.

Like the first run, this build needs about 1.74 MB of module memory. If the
camera cannot give it, the module does not load and the camera runs stock:
no Trap focus (Custom Setting a14) and no Pixel shift shooting menu. If you
see that, power off and report it.

## What comes back

- `Z7RVP3.DAT`: `tools/decode_z7_rawprobe.py` prints per clip:
  - whether RAW armed and why (frame rate, geometry);
  - the frames written and missing;
  - the write times and MB/s while recording;
  - TORN/LATE flags;
  - Nikon's movie chunk queue.
- `Z7RF3n.RAW`: `tools/z7_raw_rec_to_dng.py Z7RF31.RAW --log Z7RVP3.DAT`
  checks the file against the log (BYTES samples) and lists every frame.
  `--dng` / `--png` write DNG and quick-look frames.
- For editing: `tools/z7_raw_video_export.py --card <card copy> --out <folder>`
  writes each RAW file as a CinemaDNG sequence on its MP4's timeline, with
  the MP4's sound ([RAW_VIDEO_EXPORT.md](RAW_VIDEO_EXPORT.md)).
- The MP4 files: their frame counts should match their lengths, and they
  should play normally on the PC.

## Restoring

The restore script (owner OK required) copies the log and crops, parks this
build as `Z7APP.LCD-RAW-REC-02.disabled` and puts the combined trap-fire
build a194c556 back. The RAW files stay on the card until they are copied
off.
