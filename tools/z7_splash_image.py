#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Make A:\\Z7SPLASH.RFG, the rear-monitor start-up splash (notes/SPLASH.md).

Same file format as the composition reference (tools/z7_composition_reference.py,
'Z7R1', one 360x240 RGBA image, CRC-32), so the camera scales it 2x to fill
the 720x480 rear monitor. The splash is always opaque: transparent parts of
the picture are filled with --background (default black), and the module
forces alpha to 255 again when it loads the file.

  z7_splash_image.py photo.jpg                 # fit inside the frame, black bars
  z7_splash_image.py logo.png --fill           # fill the frame, crop the overflow
  z7_splash_image.py --text "Z7  EXTENSIONS"   # plain text card, no picture
  z7_splash_image.py photo.jpg --preview p.png # also write a 720x480 preview

Writes Z7SPLASH.RFG in the current directory unless --output is given. Copy it
to the root of the card next to Z7APP.BIN; delete it to turn the splash off.
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import z7_composition_reference as ref

NAME = 'Z7SPLASH.RFG'


def text_card(text, background, colour):
    image = Image.new('RGBA', (ref.WIDTH, ref.HEIGHT), background)
    draw = ImageDraw.Draw(image)
    lines = text.split('\\n')
    size = 40 if len(lines) == 1 else 30
    font = ImageFont.load_default(size=size)
    total = len(lines) * size * 1.3
    for i, line in enumerate(lines):
        y = ref.HEIGHT / 2 - total / 2 + (i + 0.5) * size * 1.3
        draw.text((ref.WIDTH / 2, y), line, font=font, fill=colour, anchor='mm')
    return image


def opaque(image, background):
    canvas = Image.new('RGBA', image.size, background)
    canvas.alpha_composite(image)
    return canvas


def build(source=None, text=None, fill=False, background='black', colour='white'):
    bg = ImageColor.getrgb(background) + (255,)
    if source:
        with Image.open(source) as image:
            if image.format not in ('JPEG', 'PNG'):
                raise ref.ReferenceError('input must be a JPG or PNG')
            picture = ref.fit_image(image, 'cover' if fill else 'contain')
    else:
        picture = text_card(text or 'Z7  EXTENSIONS', bg, ImageColor.getrgb(colour) + (255,))
    return opaque(picture, bg)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('image', nargs='?', type=Path, help='JPG or PNG; omit with --text')
    p.add_argument('--text', help='text card instead of a picture (use \\n for a new line)')
    p.add_argument('--fill', action='store_true', help='fill the frame and crop, instead of fitting inside it')
    p.add_argument('--background', default='black', help='colour behind the picture (default black)')
    p.add_argument('--colour', default='white', help='text colour for --text')
    p.add_argument('--output', type=Path, default=Path(NAME))
    p.add_argument('--preview', type=Path, help='also write a 720x480 PNG of what the monitor shows')
    a = p.parse_args(argv)
    if bool(a.image) == bool(a.text):
        p.error('give either an image or --text')
    rgba = build(a.image, a.text, a.fill, a.background, a.colour)
    data = ref.encode(rgba)
    if a.output.name.upper() != NAME:
        print(f'note: the camera only looks for {NAME}', file=sys.stderr)
    a.output.write_bytes(data)
    if a.preview:
        rgba.convert('RGB').resize((720, 480), Image.Resampling.NEAREST).save(a.preview)
    print(f'{a.output} {len(data)} bytes')


if __name__ == '__main__':
    main()
