"""MIT. Synthetic extractor tests; no firmware or Nikon images."""
import io
import struct
import unittest

from PIL import Image

from extract_z7_menu_images import STAR_BOX, find_tables, pair_starred, png_info, read_codes, read_table

BASE = 0x10020000


def png(image):
    out = io.BytesIO()
    image.save(out, 'PNG')
    return out.getvalue()


def code(star=False, nine_shift=0):
    image = Image.new('L', (36, 36), 0)
    image.paste(255, (2, 14, 12, 35))                 # an "a"-like block below the star rows
    image.paste(200, (20 + nine_shift, 2, 26 + nine_shift, 35))
    if star:
        image.paste(255, (2, 2, 11, 10))              # the star, inside STAR_BOX
    return image


def firmware(images):
    """A fake MAIN: PNGs, then a 4-aligned table, then a code table."""
    body = bytearray(b'\xff' * 64)
    places = []
    for data in images:
        places.append((BASE + len(body), len(data)))
        body += data
    body += b'\0' * (-len(body) % 4)
    table = BASE + len(body)
    for n, (address, size) in enumerate(places):
        body += struct.pack('<5I', 0x100 if n else 0, size, 0, 0, address)
    codes = BASE + len(body)
    body += struct.pack('<4I', 0x19C120B6, 1, 3, 0x1D) + struct.pack('<4I', 0x18B72015, 2, 2, 0x1E)
    body += struct.pack('<4I', 0x12501250, 8, 0, 0x3D)  # group 8: end of the list
    return bytes(body), table, codes


class ExtractorTests(unittest.TestCase):
    def setUp(self):
        self.images = [png(code()), png(code(star=True)), png(Image.new('P', (72, 36))),
                       png(code(nine_shift=1))]
        self.main, self.table, self.codes = firmware(self.images)

    def test_png_info(self):
        info = png_info(self.images[2])
        self.assertEqual((info['width'], info['height'], info['png_type']), (72, 36, 'palette'))
        with self.assertRaises(ValueError):
            png_info(self.images[0][:-4])
        with self.assertRaises(ValueError):
            png_info(self.images[0] + b'\0')

    def test_finds_the_table(self):
        self.assertEqual(find_tables(self.main, BASE)[0], (self.table, 4))

    def test_wrong_size_breaks_the_run(self):
        main = bytearray(self.main)
        struct.pack_into('<I', main, self.table - BASE + 20 + 4, len(self.images[1]) + 1)
        self.assertEqual(sorted(find_tables(bytes(main), BASE)), [(self.table, 1), (self.table + 40, 2)])

    def test_rows(self):
        rows = read_table(self.main, BASE, self.table, 4)
        self.assertEqual([row['flags'] for row in rows], [0, 0x100, 0x100, 0x100])
        self.assertEqual(rows[1]['data'], self.images[1])

    def test_codes_number_per_group(self):
        codes = read_codes(self.main, BASE, self.codes)
        self.assertEqual([(c['code'], c['image'], c['control_id']) for c in codes], [('a1', 3, 0x19C1), ('b1', 2, 0x18B7)])

    def test_starred_pair(self):
        rows = read_table(self.main, BASE, self.table, 4)
        self.assertEqual(pair_starred(rows, [0], star_source=1), {0: 1})
        # A glyph moved by a column is too far from the starred image to pair.
        self.assertEqual(pair_starred(rows, [3], star_source=1), {})

    def test_star_box_matches_firmware_layout(self):
        self.assertEqual(STAR_BOX, (0, 0, 13, 12))


if __name__ == '__main__':
    unittest.main()
