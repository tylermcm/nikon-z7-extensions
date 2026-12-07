"""Optional headless interaction check: python tools/z7det/tests/browser_review_smoke.py."""
from functools import partial
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
from PIL import Image
from playwright.sync_api import sync_playwright
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from review_ui import build

with tempfile.TemporaryDirectory() as directory:
    root=Path(directory)
    Image.new('RGB',(160,120),'gray').save(root/'fixture.png')
    rows=[dict(source=f'fixture:{n}',image='fixture.png',source_url='https://example.org/photo',regions=[dict(kind='head',box=[10,10,30,30])]) for n in range(2)]
    manifest=root/'rows.jsonl';manifest.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    build(manifest,root,root/'annotator.html')
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=directory))
    Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
            page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{server.server_port}/annotator.html')
            page.wait_for_function('loaded === true')
            assert page.locator('#identity').inner_text().startswith('1/2')
            box=page.locator('#canvas').bounding_box()
            page.mouse.move(box['x']+40,box['y']+40);page.mouse.down();page.mouse.move(box['x']+70,box['y']+70);page.mouse.up()
            assert page.locator('#regions').inner_text().startswith('2 regions')
            page.locator('#undo').click();assert page.locator('#regions').inner_text().startswith('1 regions')
            page.locator('#notes').fill('smoke-test note')
            with page.expect_download() as event:page.locator('#download').click()
            path=root/'export.jsonl';event.value.save_as(path)
            exported=[json.loads(line) for line in path.read_text().splitlines()]
            assert exported[0]['notes']=='smoke-test note'
            assert len(exported[0]['regions'])==1
            page.locator('#next').click();page.wait_for_function('loaded === true')
            assert page.locator('#identity').inner_text().startswith('2/2')
            assert not errors,errors
            browser.close()
    finally:
        server.shutdown();server.server_close()
print('PASS: image load, rectangle drawing, undo, notes, navigation and JSONL download')
