"""Original-Z7 C 3.80 AF-area geometry: decoder and custom wide-area model (MIT).

Facts (stock image, verified by disassembly; see WIDE_AREA_AF_RESEARCH.md):
  - 0x1016D816 copies a ROM source at 0x114B64DC into two RAM banks:
    A = 0xA23685BC (photo), B = 0xA2368DE4. Each bank is a 0x48-byte header
    followed by 72 rows of 28 bytes (0x7E0); the source keeps them at
    +0x04/+0x4C (bank A) and +0x82C/+0x874 (bank B).
  - 0x10167FD6 copies bank B (context byte +8 == 1) or bank A into the live
    block 0xA2367D94 (header) / 0xA2367DDC (rows).
  - Rows are 8 groups of 9. The group index is Nikon's AF-area value
    (property 0x568): 0 pinpoint, 1 single, 2 dynamic, 3 wide-S, 4 wide-L,
    6 auto; groups 5 and 7 are empty. The row within a group follows the
    image area (row 0 FX, row 1 DX, ...).
  - Row: x0 y0 x1 y1 boxW boxH 16 16 stepX stepY nX 0 nY 0 (uint16, sensor
    pixels of 8256x5504). x1-x0 == (nX-1)*stepX + boxW (within 2 px), same in y.

custom_row() is the reference for the module's z7_wa_row() (af_wide_area.h):
the same integer arithmetic, checked by tests and the module audit.
"""
import struct

BASE = 0x10020000
SOURCE = 0x114B64DC
ROWS_A = SOURCE + 0x4C
ROWS_B = SOURCE + 0x874
BANK_A, BANK_B = 0xA23685BC, 0xA2368DE4
LIVE, LIVE_ROWS = 0xA2367D94, 0xA2367DDC
HEADER, ROW, ROWS, GROUP = 0x48, 28, 72, 9
AREA_NAMES = {0: 'pinpoint', 1: 'single', 2: 'dynamic', 3: 'wide-s', 4: 'wide-l', 6: 'auto'}
WIDE_L = 4
# Preset index -> (width %, height %) of Nikon's Wide-area (L) box. Index 0 is Nikon's own.
PRESETS = ((100, 100), (67, 67), (150, 150), (150, 50), (50, 150))
PRESET_NAMES = ('Nikon', 'Small', 'Large', 'Wide', 'Tall')
MIN_BOX = 64


def rom_rows(raw, rows_address=ROWS_A, base=BASE):
    data = raw[rows_address - base:rows_address - base + ROWS * ROW]
    return [struct.unpack('<14H', data[i * ROW:(i + 1) * ROW]) for i in range(ROWS)]


def slack(row):
    """Travel range minus covered extent, per axis (Nikon's rows: 0..2)."""
    x0, y0, x1, y1, w, h, _, _, sx, sy, nx, _, ny, _ = row
    return (x1 - x0) - ((nx - 1) * sx + w), (y1 - y0) - ((ny - 1) * sy + h)


def nikon_accepts(row):
    """Nikon's row check at 0x10164794 (C 3.80): x1, y1, boxW, boxH, stepX,
    stepY and the 32-bit nX/nY must all be nonzero, else the box is skipped."""
    x0, y0, x1, y1, w, h, _, _, sx, sy, nx, nx_hi, ny, ny_hi = row
    return all((x1, y1, w, h, sx, sy, nx | nx_hi << 16, ny | ny_hi << 16))


def _axis(lo, hi, box, step, count, percent):
    span = hi - lo
    new_box = (box * percent + 50) // 100
    new_box = max(MIN_BOX, min(span, new_box)) & ~1
    new_step = max(2, (step * new_box + box // 2) // box)
    new_count = (span - new_box) // new_step + 1
    used = (new_count - 1) * new_step + new_box
    new_lo = lo + (span - used) // 2
    return new_lo, new_lo + used, new_box, new_step, new_count


def custom_row(row, width_percent, height_percent):
    """Scale a Nikon row's box, keeping its travel range centred and its step/box ratio."""
    if not any(row) or (width_percent, height_percent) == (100, 100):
        return tuple(row)
    x0, y0, x1, y1, w, h, a, b, sx, sy, nx, c, ny, d = row
    nx0, nx1, nw, nsx, nnx = _axis(x0, x1, w, sx, nx, width_percent)
    ny0, ny1, nh, nsy, nny = _axis(y0, y1, h, sy, ny, height_percent)
    return (nx0, ny0, nx1, ny1, nw, nh, a, b, nsx, nsy, nnx, c, nny, d)


def custom_rows(rows, preset):
    w, h = PRESETS[preset]
    out = list(rows)
    for k in range(GROUP):
        i = WIDE_L * GROUP + k
        out[i] = custom_row(rows[i], w, h)
    return out


def pack(rows):
    return b''.join(struct.pack('<14H', *r) for r in rows)


if __name__ == '__main__':
    import argparse, json
    from pathlib import Path
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('main_payload', type=Path, help='decoded stock MAIN payload (e.g. build_firmware.py stock-main.bin)')
    a = p.parse_args()
    rows = rom_rows(a.main_payload.read_bytes())
    report = {}
    for g in range(8):
        name = AREA_NAMES.get(g, 'empty')
        report[name] = [dict(row=k, values=rows[g * GROUP + k], slack=slack(rows[g * GROUP + k]))
                        for k in range(GROUP) if any(rows[g * GROUP + k])]
    report['wide-l-presets'] = {PRESET_NAMES[i]: [custom_row(rows[WIDE_L * GROUP + k], *PRESETS[i])
                                                  for k in range(GROUP) if any(rows[WIDE_L * GROUP + k])]
                                for i in range(len(PRESETS))}
    print(json.dumps(report, indent=1))
