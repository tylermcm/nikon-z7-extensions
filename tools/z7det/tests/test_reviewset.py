import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from reviewset import annotation_hash,validate_row,export,report,write_new,safe_image,fetch
from agreement import compare,assignment
from review_ui import build


class ReviewTests(unittest.TestCase):
    def fixture(self,root):
        Image.new('RGB',(100,80),'gray').save(root/'bird.png')
        row=dict(source='fixture:1',image='bird.png',sha256=hashlib.sha256((root/'bird.png').read_bytes()).hexdigest(),
            license='CC0-1.0',source_url='https://example.org/photo',duplicate_group='group:1',
            regions=[dict(kind='head',box=[10,10,30,30],pose='profile',occlusion='none')],
            presence='positive',guide_version='bird-head-v1',split='test',rights_status='verified',
            rights_evidence_url='https://example.org/rights',rights_checked_by='rights-reviewer',
            overlap_audit='passed',overlap_report_sha256='a'*64,duplicate_review='completed',reviews=[])
        for reviewer in ('independent-a','independent-b'):
            row['reviews'].append(dict(reviewer=reviewer,decision='accept',exhaustive=True,annotation_sha256=annotation_hash(row)))
        return row

    def test_gold_gate_rejects_stale_single_and_disputed_reviews(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); row=self.fixture(root)
            self.assertEqual(validate_row(row,root,True),[])
            changed=copy.deepcopy(row);changed['regions'][0]['box'][0]=11
            self.assertIn('two independent reviews of current labels required',validate_row(changed,root,True))
            single=copy.deepcopy(row);single['reviews'][1]['reviewer']='INDEPENDENT-A'
            self.assertTrue(validate_row(single,root,True))
            row['reviews'].append(dict(reviewer='c',decision='dispute',annotation_sha256=annotation_hash(row)))
            self.assertIn('unresolved dispute',validate_row(row,root,True))
            row['adjudication']=dict(reviewer='d',reason='Checked independent proposals',annotation_sha256=annotation_hash(row))
            self.assertEqual(validate_row(row,root,True),[])

    def test_export_converts_geometry_and_rejects_cross_split_duplicates(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);row=self.fixture(root);manifest=root/'rows.jsonl';write_new(manifest,[row])
            result=export(manifest,root,root/'natural.jsonl')
            self.assertEqual(result[0]['heads'],[[20,20,20]])
            other=copy.deepcopy(row);other['source']='fixture:2';other['split']='selection';other['duplicate_group']='different-name'
            for r in other['reviews']:r['annotation_sha256']=annotation_hash(other)
            manifest2=root/'both.jsonl';write_new(manifest2,[row,other])
            with self.assertRaisesRegex(ValueError,'identical image'):export(manifest2,root,root/'bad.jsonl')
            self.assertFalse((root/'bad.jsonl').exists())

    def test_report_flags_similarity_without_auto_promoting_and_validates_hashes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);r=self.fixture(root);r['split']='review_only';r2=copy.deepcopy(r);r2['source']='two'
            manifest=root/'rows.jsonl';write_new(manifest,[r,r2]);result=report(manifest,root,root/'audit')
            self.assertEqual(result['gold_eligible'],0)
            self.assertEqual(len(result['perceptual_duplicate_candidates']),1)
            with Image.open(root/'audit/contact-000.png') as im:im.verify()
            (root/'bird.png').write_bytes(b'corrupt')
            self.assertTrue(validate_row(r,root,True))

    def test_no_path_escape_overwrite_or_script_injection(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);r=self.fixture(root);r['species']='</script><script>alert(1)</script>'
            manifest=root/'rows.jsonl';write_new(manifest,[r]);build(manifest,root,root/'review.html')
            html=(root/'review.html').read_text();self.assertNotIn(r['species'],html)
            self.assertIn('\\u003c/script',html)
            with self.assertRaises(ValueError):safe_image(root,'../outside.png')
            with self.assertRaises(FileExistsError):write_new(manifest,[])

    def test_matching_is_order_independent_and_reports_missing_heads(self):
        with tempfile.TemporaryDirectory() as d:
            a=self.fixture(Path(d));a['regions'].append(dict(kind='head',box=[60,10,80,30]))
            b=copy.deepcopy(a);b['regions'].reverse()
            r=compare(a,b);self.assertEqual(len(r['matches']),2);self.assertFalse(r['unmatched_a'])
            self.assertTrue(all(m['iou']==1 for m in r['matches']))
            b['regions'].pop();self.assertEqual(len(compare(a,b)['unmatched_a']),1)
            self.assertEqual(sum(np.array([[9,1],[1,9]])[i,j] for i,j in assignment(np.array([[9,1],[1,9]]))),2)

    def test_download_rejects_unapproved_host(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);manifest=root/'rows.jsonl';write_new(manifest,[dict(download_url='http://example.org/a',image='x.png')])
            with self.assertRaises(ValueError):fetch(manifest,root,1)
