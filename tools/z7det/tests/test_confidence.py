"""Confidence experiment isolation checks."""
from pathlib import Path
import copy
import sys
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import zdet
from confidence_evaluate import verify_score_only


class ConfidenceTests(unittest.TestCase):
    def test_accepts_score_changes_but_rejects_backbone_or_coordinate_changes(self):
        original,_=zdet.parse_header(Path(__file__).resolve().parents[1]/'models/bird_dropin.h')
        trial=copy.deepcopy(original);trial[14]['b'][0]+=1
        verify_score_only(original,trial)
        trial[14]['b'][1]+=1
        with self.assertRaisesRegex(ValueError,'coordinate'):verify_score_only(original,trial)
        trial=copy.deepcopy(original);trial[0]['w'][0]+=1
        with self.assertRaisesRegex(ValueError,'backbone'):verify_score_only(original,trial)


if __name__=='__main__':unittest.main()
