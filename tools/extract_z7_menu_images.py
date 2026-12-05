#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Extract the original Z7's GUI images from your own official C 3.80 update.

Every menu icon, Custom Setting code (a1 ... g6 and the starred "changed"
forms), value picture (OFF, ON, 1 s ...) and badge the Z7 draws comes from
one image table in the MAIN firmware module. This reads that table from the
Z_7_0380.bin you download from Nikon and writes, under --output:

  png/XXXX.png    every image, byte for byte as stored (XXXX = image id, hex)
  index.json      table address, count, and per image: flags, size, address,
                  width, height, PNG type, SHA-256 and a name where known
  index.csv       the same rows as a spreadsheet
  codes.csv       Custom Setting codes from Nikon's code table, with the
                  starred image for each code
  sheets/*.png    contact sheets, 256 ids each (--no-sheets skips them)

No Nikon image is stored in this repository; you extract your own copy from
the official update. notes/Z7_MENU_IMAGES.md explains the table and how a
module shows one of these images in a menu.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import struct
import sys
from array import array
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'z7-firmware-extensions' / 'src'))

BASE = 0x10020000         # MAIN load address
TABLE = 0x10D0B7C0        # C 3.80 image table; the GUI reads it through 0xA180F1D4
COUNT = 0x1505            # 5,381 records of 20 bytes
CODE_TABLE = 0x10658F00   # Custom Setting codes: {ids, group, image id, color}
STAR_SOURCE = 0x077F      # "*a1": the star is rows 0-11, columns 0-12
STAR_BOX = (0, 0, 13, 12)
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
PNG_TYPES = {0: 'gray', 2: 'rgb', 3: 'palette', 4: 'gray+alpha', 6: 'rgba'}
GROUPS = 'abcdefg'
# Checked in the menus (QEMU and camera) or by eye on the extracted image.
KNOWN = {
    0x00D1: 'value OFF', 0x00D2: 'value ON', 0x0190: 'value ON (series)',
    0x0103: 'value 1 s', 0x0116: 'value 2 s', 0x0120: 'value 3 s',
    0x012F: 'value 5 s', 0x00EF: 'value 10 s',
}
# Every Custom Setting code image in C 3.80, checked by eye on the extracted
# images: (first id, group, first number, count, starred). The Z7's own list
# uses 51 of them (codes.csv); the rest are codes no Z7 menu lists.
CODE_RANGES = [
    (0x073D, 'a', 1, 13, False), (0x074A, 'b', 1, 7, False), (0x0751, 'c', 1, 4, False),
    (0x0755, 'd', 1, 10, False), (0x075F, 'e', 1, 8, False), (0x0767, 'f', 1, 20, False),
    (0x077B, 'g', 1, 4, False),
    (0x077F, 'a', 1, 13, True), (0x078C, 'b', 1, 7, True), (0x0793, 'c', 1, 4, True),
    (0x0797, 'd', 1, 10, True), (0x07A1, 'e', 1, 8, True), (0x07A9, 'f', 1, 20, True),
    (0x07BD, 'g', 1, 4, True),
    (0x0B2E, 'a', 14, 1, False), (0x0B2F, 'a', 14, 1, True),
    (0x0ECB, 'c', 5, 1, False), (0x0ECC, 'd', 11, 3, False),
    (0x0ECF, 'c', 5, 1, True), (0x0ED0, 'd', 11, 3, True),
    (0x1342, 'g', 5, 2, False), (0x1344, 'g', 5, 2, True),
]


def code_names() -> dict[int, str]:
    names = {}
    for first, group, number, count, star in CODE_RANGES:
        for n in range(count):
            names[first + n] = ('*' if star else '') + f'{group}{number + n}'
    return names


def png_info(data: bytes) -> dict:
    """Width, height, bit depth and type from a PNG's IHDR; checks the chunks end at IEND."""
    if data[:8] != PNG_MAGIC or data[12:16] != b'IHDR':
        raise ValueError('not a PNG')
    width, height, depth, kind = struct.unpack('>IIBB', data[16:26])
    at = 8
    while True:
        if at + 12 > len(data):
            raise ValueError('PNG chunks run past the record size')
        length, = struct.unpack('>I', data[at:at + 4])
        name = data[at + 4:at + 8]
        at += 12 + length
        if name == b'IEND':
            break
    if at != len(data):
        raise ValueError('record size is not the PNG length')
    return {'width': width, 'height': height, 'bit_depth': depth, 'png_type': PNG_TYPES.get(kind, str(kind))}


def find_tables(main: bytes, base: int) -> list[tuple[int, int]]:
    """Runs of 20-byte records {flags, size, 0, 0, address} whose address holds a
    PNG of exactly that size. Returns (table address, record count), longest first."""
    words = array('I')
    words.frombytes(main[:len(main) // 4 * 4])
    if sys.byteorder != 'little':
        words.byteswap()
    pngs = set()
    at = main.find(PNG_MAGIC)
    while at >= 0:
        pngs.add(base + at)
        at = main.find(PNG_MAGIC, at + 1)
    starts = []
    for i in range(4, len(words)):
        address = words[i]
        if address in pngs and words[i - 2] == 0 and words[i - 1] == 0:
            size = words[i - 3]
            offset = address - base
            if 0 < size <= len(main) - offset:
                try:
                    png_info(main[offset:offset + size])
                except ValueError:
                    continue
                starts.append((i - 4) * 4)
    runs = []
    for offset in starts:
        if runs and offset == runs[-1][0] + runs[-1][1] * 20:
            runs[-1][1] += 1
        else:
            runs.append([offset, 1])
    return sorted(((base + offset, count) for offset, count in runs), key=lambda run: -run[1])


def read_table(main: bytes, base: int, table: int, count: int) -> list[dict]:
    rows = []
    for image in range(count):
        flags, size, zero0, zero1, address = struct.unpack_from('<5I', main, table - base + image * 20)
        data = main[address - base:address - base + size]
        row = {'id': image, 'flags': flags, 'size': size, 'address': address}
        row.update(png_info(data))
        row['sha256'] = hashlib.sha256(data).hexdigest()
        row['data'] = data
        rows.append(row)
    return rows


def read_codes(main: bytes, base: int, table: int = CODE_TABLE) -> list[dict]:
    """Nikon's Custom Setting code list: 16-byte records, numbered in order per group."""
    codes, numbers, at = [], {}, table - base
    while True:
        ids, group, image, color = struct.unpack_from('<4I', main, at)
        if not 1 <= group <= len(GROUPS) or not 0 < image < 0x10000:
            break
        numbers[group] = numbers.get(group, 0) + 1
        codes.append({'code': f'{GROUPS[group - 1]}{numbers[group]}', 'group': group,
                      'control_id': ids >> 16, 'second_id': ids & 0xFFFF,
                      'image': image, 'color': color, 'record': base + at})
        at += 16
    return codes


def pair_starred(rows: list[dict], codes: list[int], star_source: int = STAR_SOURCE) -> dict[int, int]:
    """For each code image, the 36 x 36 image that is the same code with the star.

    Starred images carry the star in rows 0-11, columns 0-12, where the plain
    codes are blank. Nikon re-rendered a few glyphs (the 9 of a9 and d9) and
    antialiasing differs by a level here and there, so a pair is the closest
    starred image: mean difference outside the star under 4 while every other
    candidate is over 10 (C 3.80: at most 1.4 against at least 19.4)."""
    from PIL import Image
    x0, y0, x1, y1 = STAR_BOX
    def pixels(image_id):
        return Image.open(io.BytesIO(rows[image_id]['data'])).convert('L')
    star = pixels(star_source).crop(STAR_BOX).tobytes()
    starred = []
    for row in rows:
        if (row['width'], row['height'], row['png_type']) != (36, 36, 'gray'):
            continue
        image = pixels(row['id'])
        if image.crop(STAR_BOX).tobytes() == star:
            image.paste(0, (x0, y0, x1, y1))
            starred.append((row['id'], image.tobytes()))
    pairs = {}
    for code in codes:
        plain = pixels(code)
        if plain.size != (36, 36) or any(plain.crop(STAR_BOX).tobytes()):
            continue
        plain = plain.tobytes()
        scores = sorted((sum(abs(a - b) for a, b in zip(plain, other)) / len(plain), image_id)
                        for image_id, other in starred if image_id != code)
        if scores and scores[0][0] < 4 and (len(scores) == 1 or scores[1][0] > 10):
            pairs[code] = scores[0][1]
    return pairs


def contact_sheets(rows: list[dict], folder: Path, per_sheet: int = 256) -> None:
    from PIL import Image, ImageDraw
    cell_w, cell_h, box_w, box_h, columns = 88, 66, 80, 48, 16
    folder.mkdir(parents=True, exist_ok=True)
    for first in range(0, len(rows), per_sheet):
        chunk = rows[first:first + per_sheet]
        sheet = Image.new('RGB', (columns * cell_w, (len(chunk) + columns - 1) // columns * cell_h), (24, 24, 24))
        draw = ImageDraw.Draw(sheet)
        for n, row in enumerate(chunk):
            image = Image.open(io.BytesIO(row['data']))
            if image.mode == 'L':   # coverage masks: the GUI tints them, drawn white here
                mask = image
                image = Image.new('RGBA', image.size, (255, 255, 255, 255))
                image.putalpha(mask)
            else:
                image = image.convert('RGBA')
            image.thumbnail((box_w, box_h), Image.LANCZOS)
            x, y = n % columns * cell_w, n // columns * cell_h
            sheet.paste(image, (x + (cell_w - image.width) // 2, y + 2 + (box_h - image.height) // 2), image)
            draw.text((x + 4, y + box_h + 4), f"{row['id']:04X}", fill=(170, 170, 170))
        sheet.save(folder / f"ids-{first:04X}-{first + len(chunk) - 1:04X}.png")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--firmware', type=Path, required=True, help='official Z_7_0380.bin from Nikon')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--no-sheets', action='store_true')
    args = parser.parse_args()
    from z30_extensions.container import detect_model, extract_eg   # SHA-256 checked
    encoded = args.firmware.read_bytes()
    if detect_model(encoded) != 'z7':
        raise SystemExit('Only the original Z7 C 3.80 update (Z_7_0380.bin) is supported')
    main_image = extract_eg(encoded)
    tables = find_tables(main_image, BASE)
    if not tables or tables[0] != (TABLE, COUNT):
        raise SystemExit(f'image table not where C 3.80 keeps it: {tables[:3]}')
    rows = read_table(main_image, BASE, TABLE, COUNT)
    codes = read_codes(main_image, BASE)
    starred = pair_starred(rows, [code['image'] for code in codes])
    layout = code_names()
    listed = set()
    for code in codes:
        code['starred_image'] = starred.get(code['image'])
        if layout.get(code['image']) != code['code'] or layout.get(code['starred_image']) != '*' + code['code']:
            raise SystemExit(f"code table and image layout disagree at {code['code']}")
        listed |= {code['image'], code['starred_image']}
    names = dict(KNOWN)
    for image, name in layout.items():
        names[image] = f'code {name}' + ('' if image in listed else " (not in Nikon's Z7 list)")
    out = args.output
    (out / 'png').mkdir(parents=True, exist_ok=True)
    for row in rows:
        (out / 'png' / f"{row['id']:04X}.png").write_bytes(row['data'])
        row['name'] = names.get(row['id'], '')
    fields = ['id', 'name', 'flags', 'size', 'address', 'width', 'height', 'bit_depth', 'png_type', 'sha256']
    def hexed(row):
        return {**{k: row[k] for k in fields}, 'id': f"0x{row['id']:04X}", 'flags': f"0x{row['flags']:X}",
                'address': f"0x{row['address']:08X}"}
    index = {'firmware': 'Nikon Z7 C 3.80 (Z_7_0380.bin)', 'main_base': f'0x{BASE:08X}',
             'table': f'0x{TABLE:08X}', 'record_bytes': 20, 'count': COUNT,
             'images': [hexed(row) for row in rows]}
    (out / 'index.json').write_text(json.dumps(index, indent=1) + '\n', encoding='utf-8')
    with open(out / 'index.csv', 'w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(hexed(row) for row in rows)
    with open(out / 'codes.csv', 'w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(['code', 'image', 'starred_image', 'color', 'control_id', 'second_id', 'record'])
        for code in codes:
            star = code['starred_image']
            writer.writerow([code['code'], f"0x{code['image']:04X}", '' if star is None else f'0x{star:04X}',
                             f"0x{code['color']:X}", f"0x{code['control_id']:04X}", f"0x{code['second_id']:04X}",
                             f"0x{code['record']:08X}"])
    if not args.no_sheets:
        contact_sheets(rows, out / 'sheets')
    named = sum(1 for row in rows if row['name'])
    print(f'{len(rows)} images from table 0x{TABLE:08X}; {len(codes)} codes, '
          f'{sum(1 for c in codes if c["starred_image"] is not None)} with a starred image; {named} named; written to {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
