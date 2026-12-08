"""Runner protocol tests use a synthetic Git fixture, not real accuracy data."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from upstream import run,frames_at,snapshot,MODELS


class UpstreamRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(); cls.repo=Path(cls.temp.name)/'repo';cls.repo.mkdir()
        for name,(source,provider) in MODELS.items():
            path=cls.repo/'extensions/plugins'/source;path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text('''typedef unsigned int z72_u32;
struct z72_subject_af_roi {unsigned left,top,right,bottom;};
struct z72_subject_af_hit {unsigned short x,y,width,height;};
struct z72_subject_af_task {unsigned unused;};
struct z72_subject_af_detector {int (*detect)(const unsigned char *,const struct z72_subject_af_roi *,z72_u32,struct z72_subject_af_hit *);};
int z72_subject_af_current(z72_u32);
static int detect(const unsigned char *f,const struct z72_subject_af_roi *roi,z72_u32 epoch,struct z72_subject_af_hit *hit){
 (void)roi;if(!f[0] || !z72_subject_af_current(epoch))return 0;
 *hit=(struct z72_subject_af_hit){100,200,300,400};return 1;
}
const struct z72_subject_af_detector '''+provider+'={detect};\n')
        for path in ('LICENSE','extensions/LICENSE','extensions/sdk/core/subject_af.h','extensions/sdk/abi/z72.h'):
            p=cls.repo/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('/* synthetic test fixture */\n')
        subprocess.run(['git','init','-q',str(cls.repo)],check=True)
        subprocess.run(['git','-C',str(cls.repo),'add','.'],check=True)
        subprocess.run(['git','-C',str(cls.repo),'-c','user.name=Test','-c','user.email=test@example.invalid','commit','-qm','fixture'],check=True)
        cls.revision=subprocess.check_output(['git','-C',str(cls.repo),'rev-parse','HEAD'],text=True).strip()

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def test_protocol_retains_fresh_hit_and_rejects_stale_positive(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);frame=root/'frames.npy';np.save(frame,np.stack([np.zeros((256,384),np.uint8),np.ones((256,384),np.uint8)]))
            report=run(self.repo,frame,root/'out',revision=self.revision)
            self.assertEqual(report['status'],'completed');self.assertEqual(report['upstream_revision'],self.revision)
            self.assertTrue(report['source_sha256'])
            for model in MODELS:
                rows=[json.loads(line) for line in (root/'out'/f'{model}.jsonl').read_text().splitlines()]
                self.assertEqual([r['accepted'] for r in rows],[False,True])
                self.assertEqual(rows[1]['box_q16'],[100,200,300,400])
                self.assertFalse(any(r['stale_accepted'] for r in rows))
            with self.assertRaises(FileExistsError):run(self.repo,frame,root/'out',revision=self.revision)

    def test_bad_inputs_and_unpinned_revisions_fail(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);frame=root/'frames.npy';np.save(frame,np.zeros((1,128,192),np.uint8))
            with self.assertRaises(ValueError):frames_at(frame)
            with self.assertRaises(ValueError):snapshot(self.repo,root/'snapshot','HEAD')
            np.save(frame,np.zeros((1,256,384),np.uint8))
            with self.assertRaises(ValueError):run(self.repo,frame,root/'out',roi=(0,0,385,256),revision=self.revision)
            self.assertFalse((root/'out').exists())
