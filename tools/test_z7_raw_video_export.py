"""Unit tests for z7_raw_video_export.py (no camera files, no ffmpeg).

  python tools/test_z7_raw_video_export.py
"""
import csv
import json
import math
import struct
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import z7_raw12_to_dng as rd  # noqa: E402
import z7_raw_video_export as ve  # noqa: E402
from test_z7_rawprobe import quiet, raw_log, read_tiff, rf_file  # noqa: E402

P30 = 1e6 * 1001 / 30000          # 29.97p period in us
P24 = 1e6 * 1001 / 24000


def frame_rec(ordinal, seen_us, bank, gap_us=6000):
    return {'ordinal': ordinal, 'seen_us': seen_us & ve.M32, 'bank': bank, 'gap_us': gap_us}


class RateTests(unittest.TestCase):
    def test_snap(self):
        self.assertEqual(ve.snap_rate('29.97'), Fraction(30000, 1001))
        self.assertEqual(ve.snap_rate('23.98'), Fraction(24000, 1001))
        self.assertEqual(ve.snap_rate(25.0), Fraction(25))
        self.assertEqual(ve.snap_rate('30000/1001'), Fraction(30000, 1001))
        self.assertIsNone(ve.snap_rate(12.0))

    def test_log_rate(self):
        self.assertEqual(ve.nearest_log_rate(24.038), Fraction(24000, 1001))     # camera run 1, clip 1
        self.assertEqual(ve.nearest_log_rate(31.222), Fraction(30000, 1001))     # camera run 1, clip 2

    def test_timecode(self):
        f24 = Fraction(24000, 1001)
        self.assertEqual(ve.timecode_bytes(0, f24), bytes(8))
        n = (3600 + 61) * 24 + 5
        self.assertEqual(ve.timecode_bytes(n, f24), bytes([0x05, 0x01, 0x01, 0x01, 0, 0, 0, 0]))
        self.assertEqual(ve.timecode_text(n, f24), '01:01:01:05')
        self.assertEqual(ve.timecode_text(29, Fraction(30000, 1001)), '00:00:00:29')
        self.assertEqual(ve.timecode_text(30, Fraction(30000, 1001)), '00:00:01:00')


class TimelineTests(unittest.TestCase):
    def test_first_position_is_the_next_frame(self):
        # seen 1.107 s after REC_START at 23.976p -> movie frame 27 (camera run 1, clip 1, record 2)
        self.assertEqual(ve.first_position(1107000 + 500, 500, P24), 27)
        self.assertEqual(ve.first_position(int(1.0134e6), 0, P30), 31)
        self.assertEqual(ve.first_position(0, 0, P30), 0)
        # 32-bit wrap of the microsecond clock
        self.assertEqual(ve.first_position(100000, 0xFFFFFFFF - 1000000 + 1, P30), math.ceil(1.1e6 / P30))

    def test_steps_follow_the_banks(self):
        base, fr = 4000000000, []
        # frames 0,1,3 (one missing),4,9 (four missing: bank 1 -> 2 is ambiguous mod 4, time picks 5); time jitter
        for i, (n, jit) in enumerate(((0, 0), (1, 9000), (3, -11000), (4, 4000), (9, 12000))):
            fr.append(frame_rec(i, int(base + n * P30 + jit), n % 4))
        steps, notes = ve.frame_steps(fr, P30)
        self.assertEqual(steps, [1, 2, 1, 5])
        self.assertEqual(notes, [])

    def test_late_poll_does_not_shift_the_count(self):
        # record 1 is 2 frames on but was seen 100 ms late after a 120 ms poll gap: from seen_us alone it would
        # count 6 (4.4 periods, bank step 2 mod 4); the middle of the gap gives 3.0 periods -> 2
        fr = [frame_rec(0, 0, 2, 5000), frame_rec(1, int(2 * P24 + 100000), 0, 120000)]
        self.assertEqual(ve.frame_steps(fr, P24)[0], [2])
        fr[1]['gap_us'] = 0
        self.assertEqual(ve.frame_steps(fr, P24)[0], [6])

    def test_anchor_is_the_shortest_gap(self):
        # record 0 seen late (gap 148 ms); record 2 (gap 5 ms) places the clip: camera run 1, clip 1
        fr = [frame_rec(0, 32977351, 2, 148009), frame_rec(1, 33054064, 0, 76713), frame_rec(2, 33079259, 1, 5680),
              frame_rec(3, 33120784, 2, 5952)]
        pos, notes = ve.positions_from_log(fr, 31972272, P24)
        self.assertEqual(pos, [24, 26, 27, 28])
        self.assertEqual(ve.positions_from_log(fr, None, P24)[0], [0, 2, 3, 4])

    def test_plan_fills_gaps(self):
        pos, use = [10, 11, 13, 14, 15], [True, False, True, True, False]
        self.assertEqual(ve.plan_sequence(pos, use), [(10, 0, 'record'), (11, 0, 'copy'), (12, 0, 'copy'),
                                                      (13, 2, 'record'), (14, 3, 'record')])
        self.assertEqual([x[2] for x in ve.plan_sequence(pos, use, 'black')],
                         ['record', 'black', 'black', 'record', 'record'])
        self.assertEqual(ve.plan_sequence(pos, [False] * 5), [])


class PixelTests(unittest.TestCase):
    def test_unpack_matches_the_reference(self):
        w, h, stride = 16, 6, 32
        vals = [(x * 37 + y * 101) % 4096 for y in range(h) for x in range(w)]
        packed = rd.pack_raw12(vals, w, h, stride)
        self.assertEqual(ve.unpack(packed, w, h, stride).ravel().tolist(), vals)

    def test_area_resize_keeps_the_mean(self):
        a = np.arange(60 * 40, dtype=float).reshape(40, 60)
        r = ve.area_resize(a, 15, 10)
        self.assertEqual(r.shape, (10, 15))
        self.assertAlmostEqual(r.mean(), a.mean())
        self.assertEqual(ve.area_resize(np.ones((7, 9, 3)), 4, 3).shape, (3, 4, 3))

    def test_gray_develops_gray(self):
        C = ve.cam_to_srgb()
        self.assertTrue(np.allclose(C @ np.ones(3), np.ones(3)))
        cam = np.zeros((2, 2, 3))
        cam[...] = rd.DEFAULT_BLACK + np.array([0.2, 0.1, 0.15]) * (4095 - rd.DEFAULT_BLACK)
        img = ve.develop(cam, rd.DEFAULT_BLACK, 4095, (2.0, 1.0, 1.5), 0.0, C)
        self.assertEqual(len(set(img.reshape(-1, 3)[0].tolist())), 1)

    def test_wb_from_movie_round_trip(self):
        C = ve.cam_to_srgb()
        neutral, ev = (0.47, 1.0, 0.75), 1.3
        cam = np.array([0.02, 0.012, 0.016])
        movie = C @ (cam / np.array(neutral) * 2 ** ev)
        got = ve.wb_from_movie(cam, movie, C)
        self.assertTrue(np.allclose(got[0], neutral))
        self.assertAlmostEqual(got[1], ev)
        self.assertIsNone(ve.wb_from_movie(np.array([0.0, 0.1, 0.1]), movie, C))


class DngTests(unittest.TestCase):
    def test_cinemadng_tags(self):
        px = (np.arange(8 * 4, dtype=np.uint16).reshape(4, 8) * 100)
        fps = Fraction(30000, 1001)
        b = ve.cdng_bytes(px, neutral=(0.5, 1.0, 0.8), ev=1.25, fps=fps, frame=1805, reel='Z7RF31',
                          description='test')
        tags, order, nxt = read_tiff(b)
        self.assertEqual(order, sorted(order))
        self.assertEqual(nxt, 0)
        t = {k: v for k, (_, v) in tags.items()}
        self.assertEqual(t[ve.FRAME_RATE_TAG], ((30000, 1001),))
        self.assertEqual(bytes(t[ve.TIME_CODES_TAG]), ve.timecode_bytes(1805, fps))
        self.assertEqual(ve.timecode_text(1805, fps), '00:01:00:05')
        self.assertEqual(t[ve.REEL_NAME_TAG], 'Z7RF31')
        self.assertEqual(t[ve.BASELINE_EXPOSURE_TAG], ((1250, 1000),))
        self.assertEqual(t[33422], (0, 1, 1, 2))
        self.assertEqual(t[50721], tuple((m, 10000) for m in rd.Z7_MATRIX))
        self.assertEqual(t[50728], ((500000, 1000000), (1000000, 1000000), (800000, 1000000)))
        self.assertEqual((t[256], t[257], t[272]), ((8,), (4,), 'NIKON Z 7'))
        off, n = t[273][0], t[279][0]
        self.assertEqual(off + n, len(b))
        self.assertEqual(list(struct.unpack('<32H', b[off:off + n])), px.ravel().tolist())


class PairTests(unittest.TestCase):
    MOVIES = [('DSC_9214.MP4', 900.0, 6.0), ('DSC_9215.MP4', 1000.0, 10.01), ('DSC_9216.MP4', 1028.0, 20.12),
              ('DSC_9217.MP4', 1067.0, 4.2), ('DSC_9218.MP4', 1091.0, 8.0)]

    def test_camera_run_1(self):
        clips = [(1, 31913, 10.83), (2, 59843, 20.33), (3, 99281, 4.56), (4, 122950, 8.4)]
        pairs, cost, prob = ve.pair_clips(clips, self.MOVIES)
        self.assertIsNone(prob)
        self.assertEqual(pairs, {1: 'DSC_9215.MP4', 2: 'DSC_9216.MP4', 3: 'DSC_9217.MP4', 4: 'DSC_9218.MP4'})

    def test_no_fit_and_ambiguous(self):
        self.assertEqual(ve.pair_clips([(1, 0, 60.0)], self.MOVIES)[0], {})
        same = [('A.MP4', None, 10.0), ('B.MP4', None, 10.1)]
        pairs, _, prob = ve.pair_clips([(1, 0, 10.05)], same)
        self.assertEqual(pairs, {})
        self.assertIn('ambiguous', prob)


class ContentTests(unittest.TestCase):
    def test_offset_found_through_a_shift(self):
        rng = np.random.default_rng(7)
        H, W = ve.THUMB_H, ve.THUMB_W
        scenes = [np.kron(rng.random((H // 6 + 1, W // 6 + 1)), np.ones((6, 6)))[:H, :W] for _ in range(12)]
        positions = [40 + 2 * k for k in range(6)]          # every other movie frame written
        movie = np.zeros((40, H, W, 3), np.uint8)
        for f in range(40):
            movie[f] = (np.roll(np.roll(scenes[f % 12], -5, 0), 3, 1) * 255)[..., None]
        raw = {k: scenes[(positions[k] + 2 - 30) % 12] for k in range(6)}   # the truth is +2
        off, scores, shift, decisive = ve.content_offset(raw, positions, ve.MovieFrames(30, movie))
        self.assertTrue(decisive)
        self.assertEqual(off, 2)
        self.assertEqual(shift, (5, -3))


class CommandLineTests(unittest.TestCase):
    def test_export_without_movie(self):
        w, h, stride, record = 64, 32, 96, 96 * 32 + 64
        frames = [bytes([16 + 20 * k]) * (stride * h) for k in range(6)]
        lw, head, _ = raw_log(frames=6, missing_after=2, late_at=4, bytes_at=())
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'Z7RF01.RAW').write_bytes(rf_file(frames, w=w, h=h, stride=stride, record=record))
            (d / 'Z7RVP.DAT').write_bytes(lw.build(**head))
            code, text = quiet(ve.main, [str(d / 'Z7RF01.RAW'), '--no-preview', '--fps', '30000/1001'])
            self.assertEqual(code, 0, text)
            seq = d / 'Z7RF01_CinemaDNG'
            dngs = sorted(seq.glob('*.dng'))
            # records at frames 0,1,3,4,(5 LATE: not used),6 -> 7 DNGs, frames 2 and 5 are copies
            self.assertEqual(len(dngs), 7)
            with open(seq / 'Z7RF01_frames.csv', encoding='utf-8') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([r['source'] for r in rows], ['record', 'record', 'copy', 'record', 'record', 'copy',
                                                           'record'])
            self.assertEqual([r['record'] for r in rows], ['0', '1', '1', '2', '3', '3', '5'])
            rep = json.loads((d / 'Z7RF01_export.json').read_text(encoding='utf-8'))
            self.assertEqual(rep['unused_records'], [4])
            self.assertEqual(rep['timing'], 'log')
            self.assertIn('no REC_START snapshot', text)

            def pixels(p):
                t = {k: v for k, (_, v) in read_tiff(p.read_bytes())[0].items()}
                b = p.read_bytes()
                return b[t[273][0]:t[273][0] + t[279][0]]
            self.assertEqual(pixels(dngs[2]), pixels(dngs[1]))
            self.assertNotEqual(pixels(dngs[3]), pixels(dngs[1]))
            self.assertEqual(ve.unpack(frames[2], w, h, stride).astype('<u2').tobytes(), pixels(dngs[3]))
            code, text = quiet(ve.main, [str(d / 'Z7RF01.RAW'), '--no-preview'])
            self.assertEqual(code, 2)
            self.assertIn('exists', text)


if __name__ == '__main__':
    unittest.main()
