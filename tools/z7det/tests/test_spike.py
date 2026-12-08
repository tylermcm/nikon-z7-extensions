"""Decision/calibration checks; synthetic scores are not accuracy evidence."""
from pathlib import Path
import sys
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from spike import decisions_direct,decisions_cascade,hybrid_decisions,calibrate,score


def row(body=0,head=0,small=0):
    return dict(body=[100,100,body,0,0,1,32],head=[100,100,16,head],
                small=[120,120,8,small],gates=[-768,-425,320])


class SpikeTests(unittest.TestCase):
    def test_direct_uses_first_passing_tile_not_largest_score(self):
        scan=np.array([[[1,2,8,10],[3,4,8,100]],[[1,2,0,500],[3,4,8,5]]])
        self.assertEqual(decisions_direct(scan,10),[[1,2,8,10],None])

    def test_cascade_body_gate_head_precedence_and_fallback(self):
        rows=[row(body=-769),row(head=-425,small=900),row(head=-426,small=320),row(head=-426,small=319)]
        self.assertEqual(decisions_cascade(rows),[None,rows[1]['head'],rows[2]['small'],None])
        self.assertIsNone(decisions_cascade([rows[2]],1)[0])

    def test_hybrid_cannot_bypass_body_gate(self):
        data=dict(cascade=[row(body=-769),row(body=-768)],hybrid=np.array([[1,2,8,900],[3,4,8,10]]))
        self.assertEqual(hybrid_decisions(data,10),[None,[3,4,8,10]])

    def test_selection_gates_respect_tied_negative_budget(self):
        data=dict(heads=np.full((5,1,3),np.nan),ign=np.full((5,1,4),np.nan),
                  scan=np.array([[[10,10,8,s]] for s in [100,100,0,-5,-10]]),
                  cascade=[row(head=s,small=-1000) for s in [100,100,0,-5,-10]],
                  hybrid=np.array([[10,10,8,s] for s in [100,100,0,-5,-10]]))
        gates=calibrate(data,.2)
        for predictions in (decisions_direct(data['scan'],gates[0]),decisions_cascade(data['cascade'],gates[1]),hybrid_decisions(data,gates[2])):
            self.assertLessEqual(sum(p is not None for p in predictions),1)
        with self.assertRaises(ValueError):calibrate(data,float('nan'))
        data['heads'][:]=[10,10,8]
        with self.assertRaises(ValueError):calibrate(data,.2)

    def test_unlabeled_frames_never_become_negative_ground_truth(self):
        heads=np.full((2,1,3),np.nan);ign=np.full((2,1,4),np.nan)
        metrics,outcomes=score([[10,10,8,100],None],heads,ign,[False,False])
        self.assertEqual(metrics['false_lock']['samples'],0)
        self.assertIsNone(metrics['false_lock']['rate'])
        self.assertTrue(outcomes[0]['accepted'])
        self.assertFalse(outcomes[0]['wrong'])
        with self.assertRaises(ValueError):score([None],heads[:1],ign[:1],[])

    def test_scoring_positive_wrong_ignore_and_negative(self):
        heads=np.full((4,1,3),np.nan);heads[:2,0]=[10,10,8]
        ignores=np.full((4,1,4),np.nan);ignores[2,0]=[0,0,20,20]
        metrics,outcomes=score([[10,10,8,1],[50,50,8,1],[10,10,8,1],None],heads,ignores)
        self.assertEqual(metrics['correct_lock']['rate'],.5)
        self.assertEqual(metrics['wrong_lock']['rate'],.5)
        self.assertEqual(metrics['false_lock']['samples'],1)
        self.assertFalse(outcomes[2]['wrong'])


if __name__=='__main__':unittest.main()
