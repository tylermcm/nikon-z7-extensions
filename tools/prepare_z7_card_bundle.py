"""Card bundle for a camera test of an SD module (MIT). Never touches a card.

For each named candidate this rebuilds Z7APP.BIN from the checked-out
source, refuses to continue unless its SHA-256 equals the one in the
candidate's test document, runs the host's own module checks
(check_z7_module_budget), and writes one folder:

  <output>/<candidate>/Z7APP.BIN       the module, byte for byte
  <output>/<candidate>/SHA256SUMS      for checking the copy on the card
  <output>/<candidate>/CHECKLIST.md    swap, test steps, what to report, rollback
  <output>/<candidate>/module.json     build metadata (symbols, sizes, ID)

plus <output>/README.md listing the bundles in the suggested order, and a
zip of the whole thing. This is an SD-module swap on the already installed
host; no firmware is flashed. Whether and when to stage it stays the
owner's decision: see RISK_NOTICE.md.
"""
import argparse,hashlib,json,re,shutil,subprocess,sys,zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import check_z7_module_budget as budget
from prepare_flash_review import require_private_output

HOST_MAIN='24b2074559ca6089432011d98a72193f81e112c2621aee2aa0ed1359febfa7ce'
CANDIDATES={
    'precap-af':dict(title='AF-area buttons on the current module',doc='notes/LCD_PRECAP_AF_BUTTONS_TEST.md',
                     extra_steps_doc='notes/LCD_AF_BUTTONS_TEST.md',files='Z7AFB.DAT',
                     note='Adds AF-area buttons to the pre-capture module line. Run this first.'),
    'precap-af-wide':dict(title='Wide-L size (custom wide-area AF)',doc='notes/LCD_WIDE_AREA_TEST.md',files='Z7AFB.DAT, Z7WAF.DAT',
                          note='Everything in precap-af plus Wide-L size. Run after precap-af passes.'),
    'subject-track':dict(title='Subject tracking (Custom Setting a16)',doc='notes/SUBJECT_TRACKING.md',files='Z7STK.DAT (and the native-placement build\'s own files)',
                         note='The native-placement build plus a16. Independent of the two AF-area builds.'),
    'comp-ref-d18':dict(title='Composition reference (Custom Setting d18)',doc='notes/COMPOSITION_REFERENCE_D18.md',files='Z7CRM.DAT; put your Z7REF1.RFG at the card root',
                        note='The subject-track build plus d18; can replace subject-track on the card (a16 is in it too).'),
    'screenshot':dict(title='On-camera screenshots (developer tool)',doc='notes/SCREENSHOTS.md',files='Z7SH*.BMP, Z7SL*.LOG; put an empty Z7SHOT.ON at the card root to arm it',
                      note='The comp-ref-d18 build plus screenshots: use it to take the README and release screenshots.'),
    'splash':dict(title='Start-up splash: picture, or clip with sound',doc='notes/SPLASH.md',
                  files='Z7SPLASH.RFG (tools/z7_splash_image.py) or Z7SPLASH.CLP + Z7SPLASH.WAV (tools/z7_splash_clip.py)',
                  note='The screenshot build plus the rear-monitor splash. First try a clip with --sound-seconds 1.'),
}


def section(text,heading):
    """Body of the first '## <heading>...' section, without the heading."""
    m=re.search(r'^## '+re.escape(heading)+r'[^\n]*\n(.*?)(?=^## |\Z)',text,re.S|re.M)
    return m.group(1).strip() if m else ''


def expected_sha(text):
    m=re.search(r'SHA-256 `([0-9a-f]{64})`',text)
    if not m:raise SystemExit('test document names no module SHA-256')
    return m.group(1)


def checklist(name,c,meta,sha,report):
    doc=(ROOT/c['doc']).read_text(encoding='utf-8')
    steps=section(doc,'Steps')
    extra=''
    if c.get('extra_steps_doc'):
        extra='\n\n### Steps 1-7 of '+c['extra_steps_doc']+'\n\n'+section((ROOT/c['extra_steps_doc']).read_text(encoding='utf-8'),'Steps')
    return f'''# Camera test: {c['title']}

Bundle `{name}`. Source document: `{c['doc']}` (read it for the full
background). This is an SD-module swap on the already installed host; no
firmware is flashed. Read `RISK_NOTICE.md` before staging.

| | |
| --- | --- |
| Module | `Z7APP.BIN`, {meta['file_bytes']:,} bytes |
| SHA-256 | `{sha}` |
| Module ID | `{meta.get('module_id','?')}` (Display settings > Extras > Version) |
| Host | Installed host, MAIN SHA-256 `{HOST_MAIN[:8]}…{HOST_MAIN[-4:]}`, unchanged |
| Settings files it may create | {c['files']} (16 bytes per file) |
| Memory | {report['memory_bytes']:,} bytes (host limit 4 MiB), host header and relocation checks pass |

## 1. Swap (camera fully off, card activity finished)

- [ ] Copy the card's current `Z7APP.BIN` to your PC and note its SHA-256.
- [ ] On the card, rename it `Z7APP.<first 8 hex of its SHA-256>.disabled`.
- [ ] Copy this bundle's `Z7APP.BIN` to the card root.
- [ ] Read it back and check the hash. On Windows:
      `Get-FileHash E:\\Z7APP.BIN -Algorithm SHA256` (your card letter),
      which must print `{sha.upper()}`.
- [ ] Leave every other file on the card as it is (photos, sounds, `Z7*.DAT`).

## 2. First power-on

- [ ] Display settings > Extras > Version shows `Module {meta.get('module_id','?')}`.
      If it shows something else, power off and roll back (section 5).

## 3. Test steps

{steps}{extra}

## 4. What to report

- [ ] Each step: worked / did not / something odd (one line is enough).
- [ ] Any freeze, reboot, error message or lost setting, and what you were doing.
- [ ] Photos of the screen where something looked wrong.
- [ ] Copy any `Z7*.DAT` files from the card root to your PC afterwards.

## 5. Roll back

Power off, wait for card activity to stop, remove the card. Rename this
bundle's `Z7APP.BIN` to `Z7APP.{sha[:8]}.disabled` and the preserved
`Z7APP.<…>.disabled` back to `Z7APP.BIN`. Settings files of this module are
ignored by modules that don't use them, so they can stay. Never remove a
card while it is being written.
'''


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--output',type=Path,required=True,help='new directory under .private/')
    p.add_argument('candidates',nargs='*',help='default: '+' '.join(CANDIDATES))
    a=p.parse_args(argv);a.candidates=a.candidates or list(CANDIDATES)
    unknown=[n for n in a.candidates if n not in CANDIDATES]
    if unknown:p.error('unknown candidate: '+', '.join(unknown))
    out=require_private_output(a.output);out.mkdir(parents=True)
    rows=[]
    for name in a.candidates:
        c=CANDIDATES[name];sha=expected_sha((ROOT/c['doc']).read_text(encoding='utf-8'))
        build=out/'.build'/name
        subprocess.run([sys.executable,str(ROOT/'tools/build_z7_lcd_volatile.py'),'--'+name,'--output',str(build)],
                       check=True,cwd=ROOT,stdout=subprocess.DEVNULL)
        raw=(build/'Z7APP.BIN').read_bytes();got=hashlib.sha256(raw).hexdigest()
        if got!=sha:raise SystemExit(f'{name}: rebuilt {got[:8]}, test document expects {sha[:8]}; refusing to bundle')
        report=budget.measure(build)
        if not report['host_accepts'] or not report['metadata_matches']:raise SystemExit(f'{name}: host would refuse the module ({report["reason"]})')
        meta=json.loads((build/'module.json').read_text())
        d=out/name;d.mkdir()
        shutil.copy2(build/'Z7APP.BIN',d/'Z7APP.BIN');shutil.copy2(build/'module.json',d/'module.json')
        (d/'SHA256SUMS').write_text(f'{sha}  Z7APP.BIN\n',encoding='utf-8',newline='\n')
        (d/'CHECKLIST.md').write_text(checklist(name,c,meta,sha,report),encoding='utf-8',newline='\n')
        rows.append((name,c,sha,meta.get('module_id')))
    shutil.rmtree(out/'.build')
    readme=['# Card bundles','','Run in this order; each folder has its own CHECKLIST.md.','']
    for i,(name,c,sha,mid) in enumerate(rows,1):
        readme.append(f'{i}. `{name}/`: {c["title"]}. Module `{sha[:8]}`, ID `{mid}`. {c["note"]}')
    readme+=['','Rebuilt from source and checked against each test document\'s SHA-256, and',
             'against the host\'s own module checks, when this bundle was made. No camera',
             'or card was accessed.','']
    (out/'README.md').write_text('\n'.join(readme),encoding='utf-8',newline='\n')
    archive=out.with_suffix('.zip')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.rglob('*')):
            if f.is_file():z.write(f,f.relative_to(out.parent))
    print(json.dumps(dict(bundle=str(out),zip=str(archive),modules={n:s for n,_,s,_ in rows})))


if __name__=='__main__':main()
