import json
from pathlib import Path
import sys
import tempfile
import unittest
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from audit import audit
from natural import build
from benchmark import benchmark,summarize
from experiments import plan


class WorkflowTests(unittest.TestCase):
    def fixture(self,root,name):
        rows=[]
        for n in range(2):
            file=f'{name}-{n}.png'
            # Full-aspect frames avoid padding in this controlled smoke test.
            Image.fromarray(np.full((256,384),100+n*20,np.uint8)).save(root/file)
            rows.append(dict(image=file,source=file,heads=[[192,128,24]] if n==0 else [],ignore=[],species='bird' if n==0 else 'empty',pose='front' if n==0 else 'none'))
        manifest=root/f'{name}.jsonl'; manifest.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        build(manifest,root,root/name)
        return root/name

    def test_natural_audit_and_frozen_gate_benchmark(self):
        import torch
        torch.set_num_threads(2)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); selection=self.fixture(root,'selection'); test=self.fixture(root,'test')
            report=audit(test,root/'audit',8)
            self.assertEqual(report['samples'],2)
            with Image.open(root/'audit/review-000.png') as im: im.verify()
            weights=Path(__file__).resolve().parents[1]/'models/bird_dropin.h'
            report=benchmark(selection,test,weights,root/'benchmark',iterations=20)
            self.assertEqual(report['intervals']['false_lock']['samples'],1)
            self.assertEqual(report['intervals']['lock_ok']['samples'],1)
            self.assertIn('species:bird',report['strata'])
            json.loads((root/'benchmark/report.json').read_text())
            self.assertEqual(len((root/'benchmark/predictions.jsonl').read_text().splitlines()),2)
            with self.assertRaises(FileExistsError): build(root/'test.jsonl',root,test)

    def test_audit_detects_conflicting_duplicate_labels_and_invalid_values(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); data=self.fixture(root,'data')
            t=np.load(data/'tiles.npy'); t[1]=t[0]; np.save(data/'tiles.npy',t)
            h=np.load(data/'heads.npy'); h[1,0]=[np.inf,3,5]; np.save(data/'heads.npy',h)
            result=audit(data,root/'audit',4)
            self.assertEqual(result['counts']['identical_pixels_different_labels'],1)
            self.assertEqual(result['counts']['heads_invalid_values'],1)

    def test_source_cluster_intervals_and_empty_stratum(self):
        records=dict(positive=[True,True,False],negative=[False,False,True],lock_ok=[True,True,False],lock_wrong=[False]*3,track_ok=[True,True,False],lock=[True]*3)
        r=summarize(records,[dict(source='a'),dict(source='a'),dict(source='b')],30)
        self.assertEqual(r['lock_ok']['source_groups'],2)
        self.assertEqual(r['lock_ok']['rate'],1)
        self.assertIsNone(r['false_lock']['ci95'])

    def test_plan_has_disjoint_data_hashes_and_rejects_duplicate_runs(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in ('train','validation','selection','test'): self.fixture(root,name)
            for name in ('train','validation'):
                a=np.load(root/name/'tiles.npy'); np.save(root/name/'tiles.npy',a[:,:128,:192])
            config=dict(validation=str(root/'validation'),selection=str(root/'selection'),test=str(root/'test'),variants=[dict(name='baseline',data=[str(root/'train')])],seeds=[0,1])
            path=root/'config.json'; path.write_text(json.dumps(config))
            result=plan(path,root/'runs')
            self.assertEqual(result['status'],'planned'); self.assertEqual(len(result['commands']),2)
            self.assertTrue(result['data_sha256'])
            config['seeds']=[0,0]; path.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError,'duplicate'): plan(path,root/'bad')


    def test_duplicate_groups_reject_cross_split_natural_frames(self):
        from provenance import check_disjoint
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in ('left','right'):
                self.fixture(root,name)
                path=root/f'{name}.jsonl'
                rows=[json.loads(line) for line in path.read_text().splitlines()]
                for row in rows: row['duplicate_group']='same-burst'
                path.write_text(''.join(json.dumps(row)+'\n' for row in rows))
                build(path,root,root/(name+'-grouped'))
            with self.assertRaisesRegex(ValueError,'share'):
                check_disjoint(root/'left-grouped',root/'right-grouped')
