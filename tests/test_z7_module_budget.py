"""Host header/relocation mirror and budget report (tools/check_z7_module_budget.py).
Synthetic modules only."""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import check_z7_module_budget as B


def module(image=128, bss=64, relocs=(8, 16), values=None, entry=4):
    body = bytearray(image)
    for i, off in enumerate(relocs):
        struct.pack_into('<I', body, off, (values or [12, 40])[i])
    size = B.HEADER + image + 4 * len(relocs)
    head = bytearray(B.HEADER)
    struct.pack_into('<8I', head, 0, B.MAGIC, B.ABI, B.TARGET, size, image, bss, entry, len(relocs))
    raw = bytearray(head + body + b''.join(struct.pack('<I', r) for r in relocs))
    struct.pack_into('<I', raw, 32, B.checksum(raw))
    return bytes(raw)


def resign(raw):
    raw = bytearray(raw)
    struct.pack_into('<I', raw, 32, B.checksum(raw))
    return bytes(raw)


class Budget(unittest.TestCase):
    def test_valid_module(self):
        ok, reason, info = B.validate(module())
        self.assertTrue(ok, reason)
        self.assertEqual((info['image'], info['bss'], info['relocations']), (128, 64, 2))

    def test_crc_mismatch(self):
        raw = bytearray(module())
        raw[B.HEADER + 3] ^= 1
        self.assertEqual(B.validate(bytes(raw))[1], 'crc')

    def test_crc_ignores_its_own_field(self):
        raw = module()
        self.assertEqual(B.checksum(raw), struct.unpack_from('<I', raw, 32)[0])

    def test_header_fields(self):
        raw = bytearray(module())
        struct.pack_into('<I', raw, 8, 0x03800008)          # other firmware
        self.assertEqual(B.validate(resign(raw))[1], 'header')
        self.assertEqual(B.validate(module(image=100))[1], 'header')  # image not 64-aligned
        self.assertEqual(B.validate(module(entry=3))[1], 'header')    # odd entry
        raw = bytearray(module())
        struct.pack_into('<I', raw, 40, 1)                   # reserved word
        self.assertEqual(B.validate(resign(raw))[1], 'header-reserved')

    def test_memory_limit(self):
        self.assertEqual(B.validate(module(bss=B.MAX_MEMORY))[1], 'header')

    def test_relocations(self):
        self.assertEqual(B.validate(module(relocs=(16, 8)))[1], 'relocation')               # not ascending
        self.assertEqual(B.validate(module(relocs=(8, 10)))[1], 'relocation')               # unaligned
        self.assertEqual(B.validate(module(values=[12, 128 + 64]))[1], 'relocation')        # points past image+bss

    def test_budget_growth(self):
        with tempfile.TemporaryDirectory() as t:
            dirs = []
            for name, bss in (('base', 64), ('small', 128), ('big', 64 + 40000)):
                d = Path(t) / name
                d.mkdir()
                raw = module(bss=bss)
                (d / 'Z7APP.BIN').write_bytes(raw)
                (d / 'module.json').write_text(json.dumps(dict(image_bytes=128, bss_bytes=bss, file_bytes=len(raw))))
                dirs.append(d)
            argv = ['--baseline', str(dirs[0])]
            self.assertEqual(B.main(argv + [str(dirs[1])]), 0)
            self.assertEqual(B.main(argv + [str(dirs[2])]), 1)
            self.assertEqual(B.main(argv + ['--max-growth', '50000', str(dirs[2])]), 0)


if __name__ == '__main__':
    unittest.main()
