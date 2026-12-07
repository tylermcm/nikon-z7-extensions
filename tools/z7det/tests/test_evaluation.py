import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from calibration import gate_for_scores
from provenance import check_disjoint, partition_paths, source_id


class CalibrationTests(unittest.TestCase):
    def test_rates_and_ties_obey_inclusive_camera_gate(self):
        for scores in ([9, 8, 7, 6], [9, 9, 9, -1], [-4, -4, -4]):
            for rate in (0, .02, .25, .5, .75, 1):
                g = gate_for_scores(scores, rate)
                self.assertLessEqual(np.mean(np.array(scores) >= g), rate)
                if rate < 1:
                    self.assertGreater(np.mean(np.array(scores) >= g - 1), rate)

    def test_missing_or_invalid_negatives_fail(self):
        for scores, rate in (([], .1), ([1], -.1), ([1], 1.1), ([1], np.nan), ([np.nan], .1), ([1.5], .1)):
            with self.assertRaises(ValueError):
                gate_for_scores(scores, rate)


class ProvenanceTests(unittest.TestCase):
    def test_partition_disjoint_complete_stable_across_roots_and_order(self):
        paths = [f'/data/coco/val2017/{i}.jpg' for i in range(100)]
        sel = partition_paths(paths, '/data', 'selection')
        test = partition_paths(paths, '/data', 'test')
        self.assertTrue(sel and test)
        self.assertFalse(set(sel) & set(test))
        self.assertEqual(set(sel + test), set(paths))
        other = partition_paths([p.replace('/data/', '/server/') for p in reversed(paths)], '/server', 'selection')
        self.assertEqual({source_id(p, '/data') for p in sel}, {source_id(p, '/server') for p in other})

    def test_overlap_and_missing_manifests_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            sel, test = Path(d)/'sel', Path(d)/'test'
            sel.mkdir(); test.mkdir()
            with self.assertRaises(ValueError):
                check_disjoint(sel, test)
            for directory, sources in ((sel, ['head.jpg', 'background.jpg']), (test, ['other.jpg', 'background.jpg'])):
                (directory/'sources.json').write_text(json.dumps(dict(version=1, sources=sources)))
            with self.assertRaisesRegex(ValueError, 'share 1'):
                check_disjoint(sel, test)
            (test/'sources.json').write_text(json.dumps(dict(version=1, sources=['different.jpg'])))
            check_disjoint(sel, test)


class CPUInferenceTests(unittest.TestCase):
    def test_exported_models_match_numpy_and_roundtrip(self):
        import torch
        import zdet
        from train import picks
        torch.set_num_threads(2)
        rng = np.random.default_rng(42)
        tiles = rng.integers(0, 256, (1, 128, 192), dtype=np.uint8)
        for kind in ('bird', 'person', 'animal'):
            with self.subTest(kind=kind):
                layers, gate = zdet.parse_header(Path(__file__).resolve().parents[1]/'models'/f'{kind}_dropin.h')
                expected = zdet.forward_np(layers, zdet.prep(tiles[0], 0, 0))
                actual = zdet.ExactNet(layers, 'cpu')(zdet.prep_torch(torch.from_numpy(tiles)))
                np.testing.assert_array_equal(actual.permute(0, 2, 3, 1).numpy()[0], expected)
                with patch('train.DEV', 'cpu'):
                    p = picks(layers, torch.from_numpy(tiles)).numpy()[0]
                np.testing.assert_array_equal(p, zdet.select(expected, roi=(0, 0, 192, 128)))
                net = zdet.Net(); net.load_layers(layers)
                for a, b in zip(layers, net.export_layers()):
                    np.testing.assert_array_equal(a['w'], b['w'])
                    np.testing.assert_array_equal(a['b'], b['b'])


class GeneratorIntegrationTests(unittest.TestCase):
    def test_generation_keeps_backgrounds_disjoint_and_preserves_existing_output(self):
        import cv2
        import gen

        class SerialPool:
            def __init__(self, workers, initializer, initargs):
                gen.G.clear()
                initializer(*initargs)
            def __enter__(self):
                return self
            def __exit__(self, *args):
                gen.G.clear()
            def imap_unordered(self, function, tasks, chunksize):
                return map(function, tasks)

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)/'data'; root.mkdir()
            heads, backgrounds = [], []
            for i in range(24):
                p = root/f'head-{i}.jpg'
                cv2.imwrite(str(p), np.full((160, 240), 100 + i, np.uint8))
                heads.append((str(p), [(120, 80, 40)], []))
                p = root/f'bg-{i}.jpg'
                cv2.imwrite(str(p), np.full((160, 240), 50 + i, np.uint8))
                backgrounds.append(str(p))
            for partition in ('selection', 'test'):
                out = Path(d)/partition
                args = ['gen.py', 'bird', 'val', str(out), '--partition', partition,
                        '--per', '1', '--neg', '2', '--negper', '1', '--workers', '1', '--frame']
                with patch.object(gen, 'ROOT', str(root)), patch.object(gen, 'cub_records', return_value=heads), \
                     patch.object(gen, 'negative_paths', return_value=backgrounds), patch.object(gen, 'Pool', SerialPool), \
                     patch.object(sys, 'argv', args):
                    gen.main()
                    tiles = np.load(out/'tiles.npy')
                    self.assertEqual(tiles.shape[1:], (256, 384))
                    manifest = json.loads((out/'sources.json').read_text())
                    expected_bg = partition_paths(backgrounds, root, partition)
                    self.assertTrue({source_id(p, root) for p in expected_bg} <= set(manifest['sources']))
                    before = (out/'tiles.npy').read_bytes()
                    with self.assertRaises(SystemExit):
                        gen.main()
                    self.assertEqual((out/'tiles.npy').read_bytes(), before)
            check_disjoint(Path(d)/'selection', Path(d)/'test')
        gen.TW, gen.TH = 192, 128


class ReplayTests(unittest.TestCase):
    def test_first_lock_inclusive_gate_and_negative_frames_on_cpu(self):
        import torch
        import zdet
        import train
        from replay import run
        torch.set_num_threads(2)
        layers, _ = zdet.parse_header(Path(__file__).resolve().parents[1]/'models/bird_dropin.h')
        frames = torch.full((2, 256, 384), 128, dtype=torch.uint8)
        heads = torch.full((2, 1, 3), float('nan'))
        ignore = torch.full((2, 1, 4), float('nan'))
        with patch('train.DEV', 'cpu'):
            first = train.picks(layers, frames[:, 64:192, 96:288].contiguous(), lim=(288, 192))[0]
            heads[0, 0] = torch.tensor([int(first[0]) + 96, int(first[1]) + 64, 20])
            results, _, negative = run(layers, frames, heads, ignore, [int(first[3]), 8192])
        self.assertEqual(negative.tolist(), [False, True])
        self.assertEqual(results[0]['lock_ok'], 1)
        self.assertEqual(results[0]['false_lock'], 1)
        self.assertEqual(results[1]['lock_ok'], 0)
        self.assertEqual(results[1]['false_lock'], 0)


if __name__ == '__main__':
    unittest.main()
