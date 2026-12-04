# Movie slow shutter, step 1: read-only movie shutter log

December 4, 2026. Independent original Nikon Z7 C 3.80 work.
The study follows JKWTCN's MIT z7ii-extensions (movie_slow_shutter). Only
original-Z7 addresses are used. The private map is the binding authority.

| | |
| --- | --- |
| Build | `--movie-shutter-log` implies `--pixel-merge-nefx`, installed API44 host |
| Output | `.private/builds/20261204-movie-shutter-log-02` |
| Module | 71,720 bytes, SHA-256 `6a9a8b85b55cc7fcbe837664333214d09c1e8e8bb10f39d2383c9222315b740c` |
| Source commit | `e28e00f` (flag `e92223e`) |
| Review | `.private/review/20261204-movie-shutter-log-01` |
| Log | `A:\Z7MSS.DAT`, 75,744 bytes |

## What it does

This step changes no setting and no shutter range. It writes no firmware RAM and
calls no movie, sensor or property code. It runs on the existing module worker.
The NEFX features keep their own behavior.

Each poll reads, from C 3.80 RAM:

- the movie Tv value (property `0x20B`), and the photo and nearby group values;
- the movie Tv range row in the property range table and its first 16 values,
  which hold the slowest allowed speed;
- the sensor state block, the sensor timing request and its event object;
- the recorder phase bytes, its event object and two recorder windows that hold
  the recorded-time and frame-rate candidates.

Six ROM words must match C 3.80 first. If one differs, the logger reads no RAM
window and saves the header once.

While the recorder is running, every poll adds a record. While idle, a record is
added only when a Tv, rate, range or recorder key changes. The ring keeps the
latest 96 records. The file is saved only when the recorder and the movie mux are
idle, after three quiet seconds, at most once per ten seconds and at most 40 times
per boot. There is no shutdown flush, so wait before power-off. Polling is about
once per second, so it shows states, not single frames.

Decode privately with
`tools/decode_z7_movie_shutter_log.py INPUT --output PRIVATE_JSON`.

## Checks

- Scoped Unicorn audit, `tools/audit_z7_movie_shutter_log.py`: 87 checks pass.
  It covers the six real ROM guard words, every window copy, the range row and
  values, idle change detection for 19 key words, per-poll records while
  recording, no save while the recorder or any mux word is busy, the quiet save,
  serialization and decoder, the 10-second and 40-save limits, the 96-record
  ring, a bad or empty values pointer, each guard refusal, file open and short
  write errors, no firmware RAM stores, and no firmware calls beyond the clock,
  cache-clean and file services. RAM contents and services are supplied.
- Rebuilds: `f733cefa`, `2d8722a8`, `d16a3ef0`, `542dcd85`, `2f9a79af`,
  `202aae14`, `8a7982ca`, `c90d5d67` and `6c91d608` rebuild byte-identically from
  the checkout; `fcdc6e46` from `7b1c69d` and `0a541ae7` from `6c04cc1`. The
  candidate rebuilds byte-identically from a clean archive of `e28e00f`.
- No QEMU run and no long gate. Real sensor and recorder behavior is untested.

## Camera steps

These follow separate owner staging approval. Use a charged battery and the
card this module is staged on. Leave pixel shift Off. Set the photo/movie
selector to movie. Set movie exposure mode M. Use FX image area. Leave
Extended or slow-motion options Off. Record about 8 seconds per clip.
After each clip, wait at least 15 seconds before changing settings.

1. FX 1920x1080 24p. Turn the main command dial to the slowest speed the camera
   allows (expected 1/25 s). Record one clip.
2. Same size and rate, one step faster (expected 1/30 s). Record one clip.
3. FX 3840x2160 24p, slowest allowed speed. Record one clip.
4. Same, one step faster. Record one clip.
5. FX 3840x2160 30p, slowest allowed speed (expected 1/30 s). Record one clip.
6. Same, one step faster. Record one clip.
7. Leave the camera on and quiet for at least 15 seconds. Power off. Wait for
   the card lamp. Bring the card. Report the speed shown before each clip and
   anything odd.

Pass: the log has records for all six clips with the recorder phase and the
sensor Tv changing as expected, the movie Tv range row's slowest value is on
record for each mode, and the clips play normally. Keep the log and clips private.

## Staging and restore

The stage script accepts the composition-reference priors (merge8, NEFX,
trap log, LV boost, video rotation, Starlight `fcdc6e46`, and Starlight
`0a541ae7` while its review stays frozen) plus playback log `8a7982ca`,
playback shadow log `c90d5d67` and composition reference `6c91d608`. Each needs
its complete staging record and keeps its own `.disabled` name. Everyday
`8dcee0e0` must be parked on the card. The restore script copies `Z7MSS.DAT`
and the other logs first, parks this trial and restores everyday.
Both scripts require a separate owner approval quote.

Neither script was run. No card access, staging, firmware flash or push occurred.
A hang may require a power cycle and module removal with a card reader.

## Run 1 result

The owner ran the six clips with module `6a9a8b85`; the log and notes stay
private. All six clips matched the map predictions: 24p list first 112 (1/25)
with 26 values, 30p first 120 (1/30) with 25 values, the same at 1080p and 4K.
The recorder phase went 0, 1 while recording, 3 for about a second at stop,
then 0. `--expect` now judges only settled samples (recording, or the same
rate code and list as the previous poll); the list and the sensor rate update
about a second apart, so samples taken while frame rates were scrolled are
reported as unsettled. On this log it prints EXPECT PASS.
