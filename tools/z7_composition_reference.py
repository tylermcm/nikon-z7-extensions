#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 WonderLanternZ7 contributors.
# Format and workflow follow JKWTCN/z7ii-extensions (MIT), composition
# reference: tools/composition_reference.py, releases/composition_reference.html
# and sdk/composition_reference_format.h at commit
# 03c670129733340ec24400d7bccae9f2ae64b18e, copyright (c) 2026 JKWTCN.
# The original-Z7 file header, previews and layer model are independent work.
"""Make an original-Z7 composition reference file (Z7REF1.RFG .. Z7REF6.RFG).

The file holds one 360x240 RGBA image with straight (not premultiplied) alpha,
rows top-down, padded to a 368-pixel stride. The camera would scale it 2x into
its 720x480 RGBA8888 GUI layer and set opacity at load time, like upstream.

Header (128 bytes, little-endian u32 words, unused words zero):
  0 magic 'Z7R1'   1 version 1   2 width 360   3 height 240   4 stride 368
  5 pixel format 0 (RGBA8888, straight alpha, top-down)   6 data offset 128
  7 data bytes 353280   8 CRC-32 of the data bytes   9 flags 0

Previews model the layer chain described in
.private/research/20261204-composition-reference/COMPOSITION_REFERENCE_MAP.md:
  texture 360x240 -> nearest 2x -> GUI layer 720x480 RGBA8888 (bottom-up rows in
  memory) -> scaled to the 1024x682 LCD overlay, stored as YUV 4:2:2 plus an
  8-bit (or optional 4-bit) alpha plane -> blended over live view.
The 720x480 -> 1024x682 scale and the BT.601 matrix are approximations.
"""
import argparse
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

WIDTH, HEIGHT, STRIDE = 360, 240, 368
MAGIC = b'Z7R1'
VERSION = 1
FORMAT_RGBA8888 = 0
HEADER_BYTES = 128
DATA_BYTES = STRIDE * HEIGHT * 4
FILE_BYTES = HEADER_BYTES + DATA_BYTES
SLOTS = range(1, 7)
LAYER = (720, 480)          # native GUI layer, registry logical target 2
SCANOUT = (1024, 682)       # LCD overlay plane (visible rows)
OPACITIES = (10, 25, 50, 75, 100)
# Same 8-bit alpha scale as upstream composition_alpha[].
ALPHA = {10: 26, 25: 64, 50: 128, 75: 191, 100: 255}
BAYER4 = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.uint16)
UPSTREAM_MAGIC = b'ZRF1'


class ReferenceError(ValueError):
    pass


def filename(slot):
    if slot not in SLOTS:
        raise ReferenceError(f'slot must be 1..6, not {slot}')
    return f'Z7REF{slot}.RFG'


def fit_image(image, mode='contain', zoom=1.0, rotate=0.0):
    """Return a WIDTHxHEIGHT RGBA image, centered, transparent outside the photo."""
    image = ImageOps.exif_transpose(image).convert('RGBA')
    if rotate % 360:
        image = image.rotate(-rotate, resample=Image.Resampling.BICUBIC, expand=True)
    if not (0.1 <= zoom <= 10):
        raise ReferenceError('zoom must be between 0.1 and 10')
    pick = min if mode == 'contain' else max
    scale = pick(WIDTH / image.width, HEIGHT / image.height) * zoom
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    fitted = image.resize(size, Image.Resampling.LANCZOS)
    # Center crop anything larger than the frame, then center it.
    left, top = max(0, (size[0] - WIDTH) // 2), max(0, (size[1] - HEIGHT) // 2)
    fitted = fitted.crop((left, top, left + min(WIDTH, size[0]), top + min(HEIGHT, size[1])))
    canvas = Image.new('RGBA', (WIDTH, HEIGHT), (0, 0, 0, 0))
    canvas.paste(fitted, ((WIDTH - fitted.width) // 2, (HEIGHT - fitted.height) // 2))
    return canvas


def encode(rgba):
    """Pack a WIDTHxHEIGHT RGBA image into the Z7 reference file bytes."""
    if rgba.mode != 'RGBA' or rgba.size != (WIDTH, HEIGHT):
        raise ReferenceError(f'expected a {WIDTH}x{HEIGHT} RGBA image')
    padded = Image.new('RGBA', (STRIDE, HEIGHT), (0, 0, 0, 0))
    padded.paste(rgba, (0, 0))
    data = padded.tobytes()
    header = struct.pack('<4s9I', MAGIC, VERSION, WIDTH, HEIGHT, STRIDE, FORMAT_RGBA8888,
                         HEADER_BYTES, DATA_BYTES, zlib.crc32(data), 0)
    return header.ljust(HEADER_BYTES, b'\0') + data


def decode(raw):
    """Validate file bytes and return the WIDTHxHEIGHT straight-alpha RGBA image."""
    if len(raw) != FILE_BYTES:
        raise ReferenceError(f'file is {len(raw)} bytes, expected {FILE_BYTES}')
    if raw[:4] == UPSTREAM_MAGIC:
        raise ReferenceError('this is a Z7II (Z72REF) file; convert it with --from-upstream')
    magic, version, w, h, stride, fmt, offset, size, crc, flags = struct.unpack_from('<4s9I', raw)
    if (magic, version, w, h, stride, fmt, offset, size, flags) != \
            (MAGIC, VERSION, WIDTH, HEIGHT, STRIDE, FORMAT_RGBA8888, HEADER_BYTES, DATA_BYTES, 0):
        raise ReferenceError('bad header')
    if any(raw[40:HEADER_BYTES]):
        raise ReferenceError('reserved header bytes are not zero')
    data = raw[HEADER_BYTES:]
    if zlib.crc32(data) != crc:
        raise ReferenceError('pixel CRC mismatch')
    return Image.frombytes('RGBA', (STRIDE, HEIGHT), data).crop((0, 0, WIDTH, HEIGHT))


def decode_upstream(raw):
    """Read a JKWTCN Z7II Z72REFn.RFG (same geometry, 16-byte header)."""
    if len(raw) != FILE_BYTES or raw[:4] != UPSTREAM_MAGIC or \
            struct.unpack_from('<3I', raw, 4) != (WIDTH, HEIGHT, STRIDE):
        raise ReferenceError('not a Z7II composition reference file')
    return Image.frombytes('RGBA', (STRIDE, HEIGHT), raw[HEADER_BYTES:]).crop((0, 0, WIDTH, HEIGHT))


def load_source(path, mode='contain', zoom=1.0, rotate=0.0, from_upstream=False):
    if from_upstream:
        return decode_upstream(Path(path).read_bytes())
    with Image.open(path) as image:
        if image.format not in ('JPEG', 'PNG'):
            raise ReferenceError('input must be a JPG or PNG')
        return fit_image(image, mode, zoom, rotate)


# ---- layer model ---------------------------------------------------------

def apply_opacity(rgba, percent):
    """Straight-alpha scale as the camera would apply at load (upstream method)."""
    a = np.asarray(rgba, dtype=np.uint32).copy()
    a[..., 3] = (a[..., 3] * ALPHA[percent] + 127) // 255
    return Image.fromarray(a.astype(np.uint8), 'RGBA')


def layer_from_texture(rgba):
    """Nearest 2x scale of the texture into the 720x480 GUI layer."""
    return rgba.resize(LAYER, Image.Resampling.NEAREST)


def stipple(layer, percent):
    """Binary-alpha fallback: 4x4 ordered dither at GUI-layer resolution."""
    a = np.asarray(layer).copy()
    h, w = a.shape[:2]
    threshold = np.tile(BAYER4, (h // 4 + 1, w // 4 + 1))[:h, :w].astype(np.uint32)
    # Keep a pixel if (alpha/255)*(percent/100) > (threshold+0.5)/16.
    keep = a[..., 3].astype(np.uint32) * percent * 32 > (threshold * 2 + 1) * 25500
    a[..., 3] = np.where(keep, 255, 0)
    return Image.fromarray(a, 'RGBA')


def layer_bytes(layer):
    """Native memory image of the GUI layer: RGBA8888, row 0 at the bottom."""
    if layer.size != LAYER or layer.mode != 'RGBA':
        raise ReferenceError('expected a 720x480 RGBA layer')
    return layer.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes()


def _rgb_to_yuv(rgb):
    r, g, b = (rgb[..., i].astype(np.int32) for i in range(3))
    y = np.clip(((66 * r + 129 * g + 25 * b + 128) >> 8) + 16, 0, 255)
    u = np.clip(((-38 * r - 74 * g + 112 * b + 128) >> 8) + 128, 0, 255)
    v = np.clip(((112 * r - 94 * g - 18 * b + 128) >> 8) + 128, 0, 255)
    return y, u, v


def _yuv_to_rgb(y, u, v):
    c, d, e = np.maximum(0, y - 16), u - 128, v - 128
    r = np.clip((298 * c + 409 * e + 128) >> 8, 0, 255)
    g = np.clip((298 * c - 100 * d - 208 * e + 128) >> 8, 0, 255)
    b = np.clip((298 * c + 516 * d + 128) >> 8, 0, 255)
    return np.stack([r, g, b], axis=-1)


def scanout(layer, alpha_bits=8):
    """Model the LCD overlay: scale, then YUV 4:2:2 pairs plus an A8 or A4 plane.

    Returns straight-alpha RGBA as a float array (h, w, 4) in 0..255.
    """
    if alpha_bits not in (4, 8):
        raise ReferenceError('alpha_bits must be 4 or 8')
    # Resize with premultiplied alpha so transparent pixels do not bleed color.
    scaled = layer.convert('RGBa').resize(SCANOUT, Image.Resampling.BILINEAR).convert('RGBA')
    a = np.asarray(scaled).astype(np.int32)
    y, u, v = _rgb_to_yuv(a)
    u = (u[:, 0::2] + u[:, 1::2] + 1) // 2
    v = (v[:, 0::2] + v[:, 1::2] + 1) // 2
    u = np.repeat(u, 2, axis=1)
    v = np.repeat(v, 2, axis=1)
    alpha = a[..., 3]
    if alpha_bits == 4:
        alpha = ((alpha + 8) // 17) * 17
    out = np.zeros(a.shape, dtype=np.float64)
    out[..., :3] = _yuv_to_rgb(y, u, v)
    out[..., 3] = alpha
    return out


def blend(overlay, frame):
    """Straight-alpha source-over of the overlay on a live-view RGB frame."""
    base = np.asarray(frame.convert('RGB').resize(SCANOUT, Image.Resampling.BILINEAR)).astype(np.float64)
    a = overlay[..., 3:4] / 255.0
    out = np.floor(overlay[..., :3] * a + base * (1 - a) + 0.5)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), 'RGB')


def sample_frame():
    """Synthetic live-view stand-in: sky gradient, ground, a few shapes."""
    w, h = SCANOUT
    yy, xx = np.mgrid[0:h, 0:w]
    img = np.zeros((h, w, 3), dtype=np.float64)
    sky = yy < h * 0.55
    img[..., 0] = np.where(sky, 90 + 80 * yy / h, 70 + 40 * xx / w)
    img[..., 1] = np.where(sky, 140 + 70 * yy / h, 110 + 30 * yy / h)
    img[..., 2] = np.where(sky, 220 - 40 * yy / h, 60)
    sun = (xx - w * 0.78) ** 2 + (yy - h * 0.22) ** 2 < (h * 0.07) ** 2
    img[sun] = (250, 230, 150)
    house = (abs(xx - w * 0.3) < w * 0.08) & (yy > h * 0.42) & (yy < h * 0.7)
    img[house] = (150, 70, 60)
    for i in range(0, w, 64):
        post = (abs(xx - i) < 3) & (yy > h * 0.6) & (yy < h * 0.75)
        img[post] = (60, 45, 30)
    return Image.fromarray(img.astype(np.uint8), 'RGB')


def preview(rgba, frame, percent, method='alpha', alpha_bits=8):
    """Return the modeled LCD picture for one opacity level."""
    if method == 'alpha':
        layer = layer_from_texture(apply_opacity(rgba, percent))
    elif method == 'stipple':
        layer = stipple(layer_from_texture(rgba), percent)
    else:
        raise ReferenceError('method must be alpha or stipple')
    return blend(scanout(layer, alpha_bits), frame)


def write_previews(rgba, directory, frame=None, methods=('alpha',), alpha_bits=8):
    directory.mkdir(parents=True, exist_ok=True)
    frame = frame or sample_frame()
    written = []
    for method in methods:
        for percent in OPACITIES:
            path = directory / f'preview-{method}-{percent:03d}.png'
            preview(rgba, frame, percent, method, alpha_bits).save(path)
            written.append(path)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('image', type=Path, help='JPG or PNG (or a Z72REFn.RFG with --from-upstream)')
    parser.add_argument('--slot', type=int, choices=SLOTS, default=1)
    parser.add_argument('--output-dir', type=Path, default=Path.cwd())
    parser.add_argument('--fit', choices=('contain', 'cover'), default='contain',
                        help='contain keeps the whole photo (default); cover fills and crops')
    parser.add_argument('--zoom', type=float, default=1.0)
    parser.add_argument('--rotate', type=float, default=0.0, help='degrees clockwise')
    parser.add_argument('--from-upstream', action='store_true', help='input is a Z7II Z72REFn.RFG')
    parser.add_argument('--preview-dir', type=Path, help='also write preview PNGs here')
    parser.add_argument('--frame', type=Path, help='live-view stand-in for previews (default: synthetic)')
    parser.add_argument('--method', choices=('alpha', 'stipple', 'both'), default='both')
    parser.add_argument('--alpha-bits', type=int, choices=(4, 8), default=8)
    parser.add_argument('--force', action='store_true', help='overwrite an existing RFG')
    args = parser.parse_args(argv)
    try:
        rgba = load_source(args.image, args.fit, args.zoom, args.rotate, args.from_upstream)
        data = encode(rgba)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        output = args.output_dir / filename(args.slot)
        with output.open('wb' if args.force else 'xb') as handle:
            handle.write(data)
        print(output.resolve())
        if args.preview_dir:
            frame = Image.open(args.frame).convert('RGB') if args.frame else None
            methods = ('alpha', 'stipple') if args.method == 'both' else (args.method,)
            for path in write_previews(rgba, args.preview_dir, frame, methods, args.alpha_bits):
                print(path.resolve())
    except (OSError, ReferenceError) as error:
        parser.exit(1, f'{error}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
