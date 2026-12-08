"""Fresh-license behavior with mocked HTTP; no public service in tests."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from collect_inat import run


class CollectionTests(unittest.TestCase):
    def test_current_license_overrides_old_catalog_and_bad_hosts_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);catalog=root/'catalog.jsonl'
            catalog.write_text(''.join(json.dumps(dict(source=f'inat-photo:{n}',photo_id=n,observation_id=n,license='CC0-1.0',family='Test',author=None))+'\n' for n in (1,2,3)))
            observations=[]
            for n in (1,2,3):
                observations.append(dict(id=n,user=dict(name='Observer'),photos=[dict(id=n,license_code='cc-by-nc' if n==2 else 'cc0',
                    url=f'https://'+('example.invalid' if n==3 else 'inaturalist-open-data.s3.amazonaws.com')+f'/photos/{n}/square.jpg')]))
            image=BytesIO();Image.new('RGB',(8,8)).save(image,format='JPEG')
            def fake_fetch(url):
                if '/v1/observations/' in url:return json.dumps(dict(results=observations)).encode()
                self.assertEqual(url,'https://inaturalist-open-data.s3.amazonaws.com/photos/1/large.jpg')
                return image.getvalue()
            with patch('collect_inat.fetch',side_effect=fake_fetch):report=run(catalog,root/'out')
            self.assertEqual((report['downloaded'],report['failed']),(1,2))
            row=json.loads((root/'out/downloaded.jsonl').read_text())
            self.assertIsNone(row['author'])
            self.assertEqual(row['observation_author'],'Observer')
            self.assertEqual(row['api_license_code'],'cc0')
            self.assertTrue((root/'out/evidence/observations-0000.json').is_file())
            self.assertFalse((root/'out/images/inat-2.jpg').exists())


if __name__=='__main__':unittest.main()
