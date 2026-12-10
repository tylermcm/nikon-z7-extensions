#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Make an animated start-up splash with sound: Z7SPLASH.CLP + Z7SPLASH.WAV.

The module (--splash, notes/SPLASH.md) plays the clip full screen on the rear
monitor when the camera starts and starts the sound with the first frame;
frames follow the camera's clock, so picture and sound stay together. A button
ends the picture early.

  z7_splash_clip.py clip.mp4                    # first 3 s, smooth: 240x160 at 20 fps
  z7_splash_clip.py clip.mp4 --start 1.5 --length 2.5
  z7_splash_clip.py clip.mp4 --detail           # sharper: 360x240 at 12 fps
  z7_splash_clip.py clip.mp4 --audio voice.wav  # sound from another file
  z7_splash_clip.py clip.mp4 --no-audio

Needs ffmpeg. Writes Z7SPLASH.CLP and Z7SPLASH.WAV (and preview.gif with
--preview) in --output-dir. Copy them next to Z7APP.BIN on the card; delete
them to turn the splash off. A Z7SPLASH.RFG picture is ignored while a clip is
present.

Clip file ('Z7C1'): a 64-byte header of little-endian words (magic, version 1,
width, height, fps, frames, palette offset 64, index offset 1088, data offset,
data bytes, CRC-32 of everything after the header, then zeros); 256 RGBA
palette entries shared by all frames; frames+1 data offsets; each frame
top-down as (count 1..255, palette index) pairs. At most 3 s, 90 frames and
2 MiB. Sound: 48 kHz 16-bit PCM, at most 3 s.
"""
import argparse
import io
import struct
import subprocess
import sys
import zlib
from pathlib import Path

from PIL import Image

MAGIC = b'Z7C1'
HEADER, PALETTE, INDEX = 64, 64, 64 + 1024
MAX_FILE, MAX_FRAMES, MAX_SECONDS = 2 << 20, 90, 3.0
MODES = {'smooth': (240, 160, 20), 'detail': (360, 240, 12)}


class ClipError(ValueError):
    pass


def ffmpeg(*args, input_bytes=None):
    try:
        return subprocess.run(['ffmpeg', '-v', 'error', *args], input=input_bytes, capture_output=True, check=True).stdout
    except FileNotFoundError:
        raise ClipError('ffmpeg is needed (https://ffmpeg.org)')
    except subprocess.CalledProcessError as e:
        raise ClipError('ffmpeg failed: ' + e.stderr.decode(errors='replace').strip()[-400:])


def read_frames(path, start, length, width, height, fps, fill, background):
    fit = (f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}' if fill else
           f'scale={width}:{height}:force_original_aspect_ratio=decrease,'
           f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={background}')
    raw = ffmpeg('-ss', str(start), '-t', str(length), '-i', str(path), '-an',
                 '-vf', f'fps={fps},{fit}', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-')
    size = width * height * 3
    frames = [Image.frombytes('RGB', (width, height), raw[i:i + size]) for i in range(0, len(raw) - size + 1, size)]
    if not frames:
        raise ClipError('no video frames in that range')
    return frames[:min(MAX_FRAMES, int(MAX_SECONDS * fps))]


def rle(indices):
    out = bytearray()
    i, n = 0, len(indices)
    while i < n:
        value, run = indices[i], 1
        while i + run < n and run < 255 and indices[i + run] == value:
            run += 1
        out += bytes((run, value))
        i += run
    return bytes(out)


def encode(frames, fps):
    width, height = frames[0].size
    # One palette for the whole clip: quantize a mosaic of every frame.
    mosaic = Image.new('RGB', (width, height * len(frames)))
    for k, frame in enumerate(frames):
        mosaic.paste(frame, (0, k * height))
    palette_image = mosaic.quantize(colors=256, method=Image.Quantize.MEDIANCUT)
    rgb = (palette_image.getpalette() or [])[:768]
    rgb += [0] * (768 - len(rgb))
    palette = b''.join(bytes((rgb[3 * i], rgb[3 * i + 1], rgb[3 * i + 2], 255)) for i in range(256))
    data, offsets, quantized = bytearray(), [0], []
    for frame in frames:
        q = frame.quantize(palette=palette_image, dither=Image.Dither.NONE)
        quantized.append(q)
        data += rle(q.tobytes())
        offsets.append(len(data))
    n = len(frames)
    data_offset = INDEX + 4 * (n + 1)
    body = palette + struct.pack('<%dI' % (n + 1), *offsets) + bytes(data)
    header = struct.pack('<4s10I', MAGIC, 1, width, height, fps, n, PALETTE, INDEX, data_offset, len(data), zlib.crc32(body))
    clip = header.ljust(HEADER, b'\0') + body
    if len(clip) > MAX_FILE:
        raise ClipError(f'clip is {len(clip)} bytes, over {MAX_FILE}: shorten it or use the default (smooth) size')
    return clip, quantized


def decode(clip):
    """Check a clip file and return its frames as RGB images (as the camera reads it)."""
    if len(clip) < INDEX + 8 or clip[:4] != MAGIC:
        raise ClipError('not a Z7C1 clip')
    version, w, h, fps, n, pal, idx, data_offset, size, crc = struct.unpack_from('<10I', clip, 4)
    if (version, pal, idx) != (1, PALETTE, INDEX) or any(clip[44:HEADER]) or data_offset != INDEX + 4 * (n + 1) \
            or size != len(clip) - data_offset or zlib.crc32(clip[HEADER:]) != crc:
        raise ClipError('bad clip header or CRC')
    palette = [tuple(clip[PALETTE + 4 * i:PALETTE + 4 * i + 3]) for i in range(256)]
    offsets = struct.unpack_from('<%dI' % (n + 1), clip, INDEX)
    frames = []
    for k in range(n):
        span = clip[data_offset + offsets[k]:data_offset + offsets[k + 1]]
        pixels = bytearray()
        for j in range(0, len(span), 2):
            if not span[j]:
                raise ClipError('zero-length run')
            pixels += bytes(palette[span[j + 1]]) * span[j]
        if len(pixels) != w * h * 3:
            raise ClipError(f'frame {k} has {len(pixels) // 3} pixels, not {w * h}')
        frames.append(Image.frombytes('RGB', (w, h), bytes(pixels)))
    return dict(width=w, height=h, fps=fps, frames=frames)


def read_audio(path, start, length):
    wav = ffmpeg('-ss', str(start), '-t', str(length), '-i', str(path), '-vn', '-ac', '2', '-ar', '48000',
                 '-c:a', 'pcm_s16le', '-f', 'wav', '-')
    # ffmpeg streams leave the RIFF sizes unset; rewrite a plain header.
    pos = wav.find(b'data')
    if pos < 0:
        raise ClipError('no audio in that range')
    pcm = wav[pos + 8:]
    pcm = pcm[:int(MAX_SECONDS * 48000) * 4]
    pcm = pcm[:len(pcm) // 4 * 4]
    if not pcm:
        raise ClipError('no audio in that range')
    fmt = struct.pack('<HHIIHH', 1, 2, 48000, 48000 * 4, 4, 16)
    return b'RIFF' + struct.pack('<I', 36 + len(pcm)) + b'WAVE' + b'fmt ' + struct.pack('<I', 16) + fmt + \
        b'data' + struct.pack('<I', len(pcm)) + pcm


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('video', type=Path)
    p.add_argument('--start', type=float, default=0.0, help='seconds into the video')
    p.add_argument('--length', type=float, default=MAX_SECONDS, help='seconds, at most 3')
    p.add_argument('--detail', action='store_true', help='360x240 at 12 fps instead of 240x160 at 20 fps')
    p.add_argument('--fill', action='store_true', help='fill the screen and crop, instead of fitting with bars')
    p.add_argument('--background', default='black', help='bar colour when fitting')
    p.add_argument('--audio', type=Path, help='take the sound from this file instead of the video')
    p.add_argument('--no-audio', action='store_true')
    p.add_argument('--sound-seconds', type=float, help='cut the sound shorter than the clip (1 = the length the camera has already played)')
    p.add_argument('--output-dir', type=Path, default=Path('.'))
    p.add_argument('--preview', action='store_true', help='also write preview.gif (720x480, as the monitor shows it)')
    a = p.parse_args(argv)
    if not 0 < a.length <= MAX_SECONDS:
        p.error('--length must be more than 0 and at most 3 seconds')
    width, height, fps = MODES['detail' if a.detail else 'smooth']
    try:
        frames = read_frames(a.video, a.start, a.length, width, height, fps, a.fill, a.background)
        clip, quantized = encode(frames, fps)
        decode(clip)
        a.output_dir.mkdir(parents=True, exist_ok=True)
        (a.output_dir / 'Z7SPLASH.CLP').write_bytes(clip)
        seconds = len(frames) / fps
        print(f'Z7SPLASH.CLP {len(clip)} bytes: {len(frames)} frames, {width}x{height} at {fps} fps, {seconds:.2f} s')
        if not a.no_audio:
            wav = read_audio(a.audio or a.video, 0 if a.audio else a.start,
                             min(seconds, a.sound_seconds) if a.sound_seconds else seconds)
            (a.output_dir / 'Z7SPLASH.WAV').write_bytes(wav)
            print(f'Z7SPLASH.WAV {len(wav)} bytes: {(len(wav) - 44) / 192000:.2f} s, 48 kHz stereo')
        if a.preview:
            shown = [q.convert('RGB').resize((720, 480), Image.Resampling.NEAREST) for q in quantized]
            shown[0].save(a.output_dir / 'preview.gif', save_all=True, append_images=shown[1:],
                          duration=round(1000 / fps), loop=0)
    except ClipError as e:
        sys.exit('error: ' + str(e))


if __name__ == '__main__':
    main()
