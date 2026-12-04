"""Synthetic checks for the movie shutter log --expect predictions (MIT)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from decode_z7_movie_shutter_log import expect


def entry(seq, code, first, recording=False, tv=None):
    step = 8
    count = (312 - first) // step + 1
    return dict(seq=seq, sensor=[0] * 48, values=[first + step * i for i in range(16)],
                named=dict(range_id='0x20b', range_count=count, sensor_rate=code, request_rate=code,
                           movie_tv_value=tv or first, recording=recording))


class ExpectTests(unittest.TestCase):
    def test_settled_clips_pass(self):
        entries = [entry(0, 6, 112), entry(1, 6, 112), entry(2, 4, 120), entry(3, 4, 120), entry(4, 4, 120, True, 128)]
        ok, lines = expect(dict(entries=entries), {4, 6})
        self.assertTrue(ok, lines)

    def test_transition_samples_are_unsettled_not_failures(self):
        # list one poll ahead of the rate code, rate code 2 with a 24p list, first sample
        entries = [entry(0, 2, 112), entry(1, 6, 112), entry(2, 6, 112), entry(3, 6, 120),
                   entry(4, 4, 120), entry(5, 4, 120), entry(6, 4, 112), entry(7, 6, 112), entry(8, 6, 112)]
        ok, lines = expect(dict(entries=entries), {4, 6})
        self.assertTrue(ok, lines)
        self.assertIn('unsettled samples skipped (seq): 0, 1, 3, 4, 6, 7', '\n'.join(lines))

    def test_recording_sample_is_always_judged(self):
        ok, lines = expect(dict(entries=[entry(0, 6, 112), entry(1, 6, 120, True)]), {6})
        self.assertFalse(ok)

    def test_wrong_bound_fails_when_settled(self):
        ok, lines = expect(dict(entries=[entry(0, 6, 120), entry(1, 6, 120)]), {6})
        self.assertFalse(ok)

    def test_missing_rate_fails(self):
        ok, lines = expect(dict(entries=[entry(0, 6, 112), entry(1, 6, 112)]), {4})
        self.assertFalse(ok)


if __name__ == '__main__':
    unittest.main()

