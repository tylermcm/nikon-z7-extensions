import sys
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gen


class CapacityTests(unittest.TestCase):
    def write_fixture(self, capacity):
        with tempfile.TemporaryDirectory() as d:
            for name, shape in [('tiles', (1,128,192)), ('heads',(1,capacity,3)), ('ign',(1,capacity,4))]:
                np.lib.format.open_memmap(Path(d)/(name+'.npy'), 'w+', np.uint8 if name=='tiles' else np.float32, shape)
            gen.init('person','val',d,1,1,['unused'])
            gen.G['bg'] = SimpleNamespace(rng=None)
            heads = [(10+i*10,64,8) for i in range(12)]
            ignores = [(i,0,i+2,3) for i in range(13)]
            try:
                with patch.object(gen,'gray',return_value=np.zeros((128,192),np.uint8)), patch.object(gen,'make_positive',return_value=(np.zeros((128,192),np.uint8),heads,ignores)):
                    gen.work(('pos',[('fixture',heads,ignores)],0,1))
                np.testing.assert_array_equal(gen.G['heads'][0,:12],heads)
                np.testing.assert_array_equal(gen.G['ign'][0,:13],ignores)
            finally:
                gen.G.clear()

    def test_all_heads_and_ignores_retained(self):
        self.write_fixture(25)

    def test_underallocated_legacy_buffer_fails_instead_of_dropping(self):
        with self.assertRaisesRegex(ValueError,'capacity'):
            self.write_fixture(8)


    def test_training_combines_collections_with_different_capacities(self):
        from train import load
        with tempfile.TemporaryDirectory() as d:
            folders=[]
            for capacity in (8,25):
                root=Path(d)/str(capacity); root.mkdir(); folders.append(str(root))
                np.save(root/'tiles.npy',np.zeros((1,128,192),np.uint8))
                h=np.full((1,capacity,3),np.nan,np.float32); h[0,0]=[10,20,8]
                np.save(root/'heads.npy',h)
                np.save(root/'ign.npy',np.full((1,capacity,4),np.nan,np.float32))
            t,h,i=load(','.join(folders))
            self.assertEqual(tuple(h.shape),(2,25,3))
            self.assertEqual(tuple(i.shape),(2,25,4))
            np.testing.assert_array_equal(h[:,0],[[10,20,8],[10,20,8]])
            self.assertTrue(np.isnan(h[:,1:].numpy()).all())


    def test_three_roles_have_disjoint_complete_source_folds(self):
        from provenance import fold_paths
        paths=[f'/data/{i}.jpg' for i in range(100)]
        folds=[set(fold_paths(paths,'/data',i,3)) for i in range(3)]
        self.assertEqual(set.union(*folds),set(paths))
        for i in range(3):
            self.assertTrue(folds[i])
            for j in range(i): self.assertFalse(folds[i]&folds[j])
