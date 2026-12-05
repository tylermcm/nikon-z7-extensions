"""Raw-plane registration visits every channel with the requested row region."""
import sys,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import measure_z7_raw_shift as module

class RawShiftTests(unittest.TestCase):
    def test_channels_preserve_requested_row_region(self):
        data=np.arange(128*128,dtype=np.float32).reshape(128,128)
        planes={key:data.copy() for key in ('R','G','G2','B')}
        with patch.object(module,'planes',return_value=planes), \
             patch.object(module,'phase_shift',return_value=(0,0,1)), \
             patch.object(module,'refine_shift',return_value=(.25,-.5)):
            for region in (None,(16,112)):
                result=module.measure([Path('ref.NEF'),Path('one.NEF'),Path('two.NEF'),Path('three.NEF')],tile=32,grid=(2,2),rows=region)
                self.assertEqual(list(result),['R','G','G2','B'])
                for channel in result.values():
                    self.assertEqual([r['photo'] for r in channel],['one.NEF','two.NEF','three.NEF'])
                    self.assertTrue(all((r['dx'],r['dy'],r['tiles'])==(.5,-1.,4) for r in channel))

if __name__=='__main__':unittest.main()
