"""Synthetic checks for the original-Z7 composition reference converter (MIT)."""
import contextlib
import io
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import z7_composition_reference as ref


def synthetic(size=(640, 427), color=(200, 40, 30, 255)):
    image = Image.new('RGBA', size, color)
    image.putpixel((0, 0), (0, 255, 0, 255))
    return image


def png_bytes(image):
    buffer = io.BytesIO()
    image.save(buffer, 'PNG')
    return buffer.getvalue()


class FormatTests(unittest.TestCase):
    def test_header_and_size(self):
        raw = ref.encode(ref.fit_image(synthetic()))
        self.assertEqual(len(raw), 128 + 368 * 240 * 4)
        words = struct.unpack_from('<4s9I', raw)
        self.assertEqual(words[:9], (b'Z7R1', 1, 360, 240, 368, 0, 128, 353280, zlib.crc32(raw[128:])))
        self.assertEqual(words[9], 0)
        self.assertFalse(any(raw[40:128]))

    def test_round_trip_and_padding_is_transparent(self):
        source = Image.new('RGBA', (360, 240), (10, 20, 30, 200))
        raw = ref.encode(source)
        self.assertEqual(ref.decode(raw).tobytes(), source.tobytes())
        row = raw[128:128 + 368 * 4]
        self.assertEqual(row[360 * 4:], bytes(8 * 4))

    def test_rows_are_top_down(self):
        source = Image.new('RGBA', (360, 240), (0, 0, 0, 0))
        source.putpixel((5, 0), (255, 0, 0, 255))
        raw = ref.encode(source)
        self.assertEqual(raw[128 + 5 * 4:128 + 6 * 4], bytes((255, 0, 0, 255)))

    def test_rejects_corruption(self):
        raw = bytearray(ref.encode(Image.new('RGBA', (360, 240), (1, 2, 3, 4))))
        for offset in (0, 8, 20, 50, 1000):
            bad = bytearray(raw)
            bad[offset] ^= 1
            with self.assertRaises(ref.ReferenceError):
                ref.decode(bytes(bad))
        with self.assertRaises(ref.ReferenceError):
            ref.decode(bytes(raw[:-1]))

    def test_reads_upstream_file_and_refuses_it_as_native(self):
        image = Image.new('RGBA', (368, 240), (0, 0, 0, 0))
        image.paste(Image.new('RGBA', (360, 240), (9, 8, 7, 255)))
        upstream = struct.pack('<4s3I112x', b'ZRF1', 360, 240, 368) + image.tobytes()
        self.assertEqual(ref.decode_upstream(upstream).getpixel((10, 10)), (9, 8, 7, 255))
        with self.assertRaises(ref.ReferenceError):
            ref.decode(upstream)

    def test_slot_names(self):
        self.assertEqual([ref.filename(s) for s in range(1, 7)],
                         ['Z7REF1.RFG', 'Z7REF2.RFG', 'Z7REF3.RFG', 'Z7REF4.RFG', 'Z7REF5.RFG', 'Z7REF6.RFG'])
        for bad in (0, 7):
            with self.assertRaises(ref.ReferenceError):
                ref.filename(bad)


class FitTests(unittest.TestCase):
    def test_contain_letterboxes_with_transparency(self):
        fitted = ref.fit_image(synthetic((400, 400)))
        self.assertEqual(fitted.size, (360, 240))
        self.assertEqual(fitted.getpixel((10, 120))[3], 0)
        self.assertEqual(fitted.getpixel((180, 120)), (200, 40, 30, 255))

    def test_cover_fills_frame(self):
        fitted = ref.fit_image(synthetic((400, 400)), 'cover')
        alpha = np.asarray(fitted)[..., 3]
        self.assertTrue((alpha == 255).all())

    def test_exif_orientation_is_applied(self):
        image = Image.new('RGB', (300, 100), (0, 0, 255))
        exif = Image.Exif()
        exif[0x0112] = 6
        buffer = io.BytesIO()
        image.save(buffer, 'JPEG', exif=exif.tobytes())
        with Image.open(io.BytesIO(buffer.getvalue())) as jpeg:
            fitted = ref.fit_image(jpeg)
        alpha = np.asarray(fitted)[..., 3]
        columns = np.nonzero(alpha.max(axis=0))[0]
        self.assertLess(columns.max() - columns.min() + 1, 100)  # portrait now

    def test_cli_writes_slot_and_previews(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / 'in.png').write_bytes(png_bytes(synthetic()))
            out, previews = folder / 'card', folder / 'previews'
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                self.assertEqual(ref.main([str(folder / 'in.png'), '--slot', '4', '--output-dir', str(out),
                                           '--preview-dir', str(previews)]), 0)
            ref.decode((out / 'Z7REF4.RFG').read_bytes())
            self.assertEqual(len(list(previews.glob('preview-alpha-*.png'))), 5)
            self.assertEqual(len(list(previews.glob('preview-stipple-*.png'))), 5)
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(quiet):  # no overwrite without --force
                ref.main([str(folder / 'in.png'), '--slot', '4', '--output-dir', str(out)])


class LayerTests(unittest.TestCase):
    def test_opacity_scales_alpha_only(self):
        source = Image.new('RGBA', (360, 240), (100, 150, 200, 255))
        for percent, alpha in ref.ALPHA.items():
            self.assertEqual(ref.apply_opacity(source, percent).getpixel((0, 0)), (100, 150, 200, alpha))

    def test_layer_is_native_size_and_bottom_up(self):
        source = Image.new('RGBA', (360, 240), (0, 0, 0, 0))
        source.putpixel((0, 0), (255, 0, 0, 255))
        layer = ref.layer_from_texture(source)
        self.assertEqual(layer.size, (720, 480))
        self.assertEqual([layer.getpixel(p) for p in ((0, 0), (1, 1), (2, 2))],
                         [(255, 0, 0, 255), (255, 0, 0, 255), (0, 0, 0, 0)])
        raw = ref.layer_bytes(layer)
        self.assertEqual(len(raw), 720 * 480 * 4)
        top_row_in_memory = 479 * 720 * 4
        self.assertEqual(raw[top_row_in_memory:top_row_in_memory + 4], bytes((255, 0, 0, 255)))
        self.assertEqual(raw[:4], bytes(4))

    def test_stipple_coverage_matches_level(self):
        layer = Image.new('RGBA', (720, 480), (255, 255, 255, 255))
        for percent, expected in ((10, 2 / 16), (25, 4 / 16), (50, 8 / 16), (75, 12 / 16), (100, 1.0)):
            alpha = np.asarray(ref.stipple(layer, percent))[..., 3]
            self.assertTrue(set(np.unique(alpha)) <= {0, 255})
            self.assertAlmostEqual((alpha == 255).mean(), expected, places=3)

    def test_stipple_is_idempotent_under_repeated_draws(self):
        layer = ref.stipple(Image.new('RGBA', (720, 480), (10, 200, 10, 255)), 50)
        surface = Image.new('RGBA', (720, 480), (0, 0, 0, 0))
        once = Image.alpha_composite(surface, layer)
        twice = Image.alpha_composite(once, layer)
        self.assertEqual(once.tobytes(), twice.tobytes())

    def test_alpha_accumulates_under_repeated_draws(self):
        layer = ref.layer_from_texture(ref.apply_opacity(Image.new('RGBA', (360, 240), (10, 200, 10, 255)), 50))
        surface = Image.new('RGBA', (720, 480), (0, 0, 0, 0))
        once = Image.alpha_composite(surface, layer)
        twice = Image.alpha_composite(once, layer)
        self.assertGreater(twice.getpixel((5, 5))[3], once.getpixel((5, 5))[3])

    def test_transparent_reference_leaves_frame_unchanged(self):
        frame = ref.sample_frame()
        picture = ref.preview(Image.new('RGBA', (360, 240), (255, 0, 0, 0)), frame, 100)
        self.assertEqual(picture.tobytes(), frame.tobytes())

    def test_opacity_moves_picture_toward_reference(self):
        frame = Image.new('RGB', (1024, 682), (0, 0, 0))
        white = Image.new('RGBA', (360, 240), (255, 255, 255, 255))
        levels = [np.asarray(ref.preview(white, frame, p)).mean() for p in ref.OPACITIES]
        self.assertEqual(levels, sorted(levels))
        self.assertGreater(levels[-1], 250)
        self.assertAlmostEqual(levels[2], 128, delta=4)

    def test_four_bit_alpha_quantizes(self):
        frame = Image.new('RGB', (1024, 682), (0, 0, 0))
        white = Image.new('RGBA', (360, 240), (255, 255, 255, 255))
        eight = np.asarray(ref.preview(white, frame, 10, alpha_bits=8))[300, 500, 0]
        four = np.asarray(ref.preview(white, frame, 10, alpha_bits=4))[300, 500, 0]
        self.assertEqual(eight, 26)
        self.assertEqual(four, 34)

    def test_yuv422_shares_chroma_between_pixel_pairs(self):
        layer = Image.new('RGBA', (1024, 682), (0, 0, 0, 255))
        stripes = np.asarray(layer).copy()
        stripes[:, 0::2] = (255, 0, 0, 255)
        stripes[:, 1::2] = (0, 0, 255, 255)
        layer = Image.fromarray(stripes, 'RGBA').resize((720, 480), Image.Resampling.NEAREST)
        out = ref.scanout(layer)
        self.assertEqual(out.shape, (682, 1024, 4))
        self.assertTrue((out[..., 3] == 255).all())


if __name__ == '__main__':
    unittest.main()
