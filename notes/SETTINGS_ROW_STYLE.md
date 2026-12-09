# Display settings pages in Nikon's row font

December 8, 2026. Original Nikon Z7 C 3.80, card module only. Menu text only.
No body firmware (EG/MAIN) change and no host change.

| | |
| --- | --- |
| Build | `--settings-row-style` (alone on the RAW-menu line, or with both `--type-a-horizon --compact-histogram`) |
| Output | `.private/builds/20261208-wl-horizon-histogram-05` (with both display styles) |
| Module | 114,184 bytes, SHA-256 `6cbb2fbae1f72891294bb45b28cc040f4d659040b867af7cd19de42382e43d4a` |
| Alone | `--settings-row-style` only: 108,488 bytes, `75a17d352ee2382f7c192db1bdb61724d892548c932a5d0ac4bcab292e81a80c` (built, not QEMU-checked) |
| Source | `examples/settings_menu_policy.h`, `examples/settings_root_entry.h` (`Z7_SETTINGS_ROW_STYLE`), `plugins/nikon_row_style.h` (unchanged) |

## What changes

The module's Display settings pages (the h entry in Custom Settings, the
Display page, each preset page, Information, Extras) registered
every label and value in label font 0, which is fixed-width. Nikon's own rows
draw resource strings in face 16 at 75% width, which is proportional, so the
module's rows looked spaced out next to Nikon's (the owner noticed it on the
QEMU screenshots of the horizon and histogram rows).

With `--settings-row-style`, every one of those labels and values, the page
title, "Display settings" and its red "h" go through the method the Pixel
shift pages and Starlight view's d9 already use (`plugins/nikon_row_style.h`).
That method was camera-checked on d9 (`99f8c313`), where the owner found it
looked the same as the rows around it. The text is registered in the module's
own font descriptor, face 16 at 75% width, which Nikon's layout builder
(0x10487500) reads. The layouts Nikon rebuilds at draw time therefore keep
that look. Nothing shared is written: font table entry 94's active copy is
changed only during one layout build and put back at once.

Without the flag the builds are byte-identical: `--raw-menu` stays `0e088948`
and `--type-a-horizon --compact-histogram` stays `bc05efae`.

## Checks

- QEMU, `qemu-menu-01`, 6/6 checks. Font 813,433 (the module's row descriptor)
  in all 15 page slots (230-244) and in the h entry's two slots (45, 46), on
  every captured page. Screenshots:
  - `m-00-custom-settings-h-row.png` (h entry)
  - `m-00b-display-settings-root.png` (Display page)
  - `m-01-preset-page-z7.png` to `m-04-horizon-back-z7.png` (preset page)
- QEMU, `qemu-menu-03`: the same 6/6 checks plus the Extras page
  (`m-05-extras.png`).
- Offline audit (`tools/audit_z7_type_a_horizon.py`), build 05: **54/54 passed**
  (audit-05d), including `menu-page-in-nikon-row-font` and the OK toggles on
  the row-font page. Builds without the flag keep `menu-page-in-module-label-font`
  (font 0, unchanged). The fixture never starts Nikon's GUI, so the audit supplies
  the GUI font-table pointer and stock entry 94 as start-up leaves them, and reads
  label records directly (unchanged text is not re-registered under the row font).
- Commit split check: the port commit's tree alone builds `--type-a-horizon
  --compact-histogram` byte-identical to build 04 (bc05efae...).
- Module budget passed: +5,568 B memory over the `--raw-menu` baseline,
  together with both display styles.

The value cells were sized for font 0 ("Card": x 615 to 689, 75 px; see
`notes/MENU_VALUE_WIDTHS.md`). In the row face the widest values on screen in
QEMU were "N/A" (x 627 to 681, 55 px) and "OFF" (x 627 to 678), centered
well inside that span. "Card" itself was not on screen. The width tool still
measures font 0, so it remains the limit for new values.

## Camera test

1. MENU > Custom Settings. The h row, "Display settings", is in the same type
   as the a to g rows above it; compare the red "h" with their letters.
2. Open it. The Display page, each preset page (for example Standard),
   Shooting information and Extras: every row label, value and
   page title is in Nikon's menu type, with no wide letter spacing. Compare
   with any of Nikon's own pages, such as a Autofocus.
3. Values must sit fully inside their value cells; none may be cut off.
4. Turn the camera off and on and open the pages again: the same type, and no
   missing names.

Report: any row that still looks fixed-width, any clipped value, and anything
missing after the restart.
