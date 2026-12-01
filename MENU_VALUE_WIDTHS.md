# Menu value widths (original Z7)

The value box at the right of the module's settings pages clips anything
wider than **"Card"**, the widest value that fits on the camera. "Card"
occupies x 615-689 on the 720x480 frame (75 px) in Nikon's menu font. The
rule for every module value: its ink stays inside those columns, not one
pixel more.

`tools/measure_z7_menu_value_width.py STRING...` checks strings in the
camera's own font. It builds measurement-only modules (never staged) whose
Extras page shows "Card" and the test strings, renders them in the
assisted-QEMU emulator, and measures each string's ink. It exits non-zero if
any string is too wide.

The font is monospaced: every string of up to three characters fits, and a
four-character string fits only when its first glyph starts no further left
than "C" and its last glyph ends no further right than "d".

| Measured | Ink (x) | Width | Fits |
| --- | --- | --- | --- |
| Card | 615-689 | 75 | reference |
| Rbt!, Fail, Mem!, JPG!, RAM! | 615-684 | 70 | yes |
| 0.3s, Mem?, JPG?, None, Done, Err9, UseM | 615-690 | 76 | no |
| Wait | 614-688 | 75 | no (one pixel left of "C") |
| Busy | 615-691 | 77 | no |
| 10 s | 616-690 | 75 | no |
| 0.3, 1.0, 3.0, N/A, 10s, 05s, 1 s, OFF, Rdy, E12, 99%, 2F-, 3F+ | 625-681 | 55-57 | yes |
| T1, T2, OK, ON, M?, E9, 0F, 9F | 634-671 | 32-37 | yes |
| Type 1, Reboot, Failed, 2F (-), 1.0 EV | 600-699 | 100 | no |
| Use M, Saved, Ready, Err 9 | 605-699 | 95 | no |

Builds with `Z7_VALUES_FIT_CARD` (the pre-capture checkpoint) use only
values that fit:

| Page | Before | Now |
| --- | --- | --- |
| Extras > JPEG pre-capture | 0.3 s ... 1 s, No mem, JPEG? | 0.3 0.5 0.7 1.0, Mem!, JPG! |
| Extras > Shutter sound (no WAV files) | None | N/A |
| Pixel shift shooting mode | Wait, Reboot, Use M, Failed | ..., Rbt!, M?, Fail |
| Delay / Interval | 10 s, 05 s | 10s, 05s |
| AE bracketing | 2F (-), 2F (+), 3F (-), 3F (+); 0.3 EV ... 3.0 EV | 2F-, 2F+, 3F-, 3F+; 0.3 ... 3.0 |
| In-camera merge | Saved, Ready, Err 9 | OK, Rdy, E9 |
| Photo highlights pattern | Type 1, Type 2 | T1, T2 |

Earlier frozen builds keep their old strings, so they still rebuild byte for
byte.
