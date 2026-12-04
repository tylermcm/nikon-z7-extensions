"""Validate a completed, hash-bound step-1 CAMERA run before step-2 staging (MIT).

This tool creates no passing record. The future camera collection must supply
camera-run.json, the original DAT, a passed decoded JSON and view observations.
Audit fixtures under builds/review are never searched by the real stage script.
"""
import hashlib,json,struct
from functools import lru_cache
from pathlib import Path
from decode_z7_playback_log import decode

STEP1_SHA='8a7982ca75c3791c70ce650aa2d2b7ec97906af36ef6ce2a17dd70c4d82205db'
VIEWS={'full-frame','thumbnails','zoom','selection','slideshow'}
@lru_cache(maxsize=1)
def expected_header():
    root=Path(__file__).resolve().parents[1]
    image=(root/'.private/builds/20261020-laptop-01/stock-main.bin').read_bytes()
    assert hashlib.sha256(image).hexdigest()=='e6df1764323fb1c287159dd3ce1c84ac93c72b96ba6eb09c070295c093fecbff'
    addresses=[];values=[]
    for i in range(135):
        offset=12*i+4 if i<83 else 16*((i-83)//2)+4*((i-83)%2)
        addresses.append((0xa18e4224 if i<83 else 0xa18e4680)+offset)
        values.append(struct.unpack_from('<I',image,(0x11f80438 if i<83 else 0x11f80894)+offset-0x10020000)[0])
    return tuple(addresses),tuple(values)
def check_contents(record,raw,decoded):
    assert record.get('schema')==1 and record.get('complete') is True and record.get('camera_run') is True
    assert record.get('module_sha256')==STEP1_SHA and record.get('passed') is True
    assert not record.get('synthetic') and not record.get('emulator')
    assert isinstance(record.get('card_identity'),dict) and record['card_identity']
    assert isinstance(record.get('owner_confirmation'),str) and record['owner_confirmation'].strip()
    assert hashlib.sha256(raw).hexdigest()==record['log_sha256']
    assert (struct.unpack_from('<135I',raw,60),struct.unpack_from('<135I',raw,600))==expected_header(), 'DAT baseline differs from verified C3.80'
    actual=decode(raw)
    assert actual['events']>0 and actual['polls']>0 and actual['handler_slots']==135 and actual['non_null_handlers']==133
    assert actual['all_observed_slots_and_handlers_match_ROM'] and all(not e['mismatches'] for e in actual['entries'])
    assert decoded.get('passed') is True
    assert all(decoded.get(k)==v for k,v in actual.items()), 'Saved decoded log differs from original DAT'
    entries={e['seq']:e for e in actual['entries']};views=set()
    for observation in record.get('view_observations',[]):
        name=observation['view'];seqs=observation['sequences']
        assert name in VIEWS and isinstance(seqs,list) and seqs
        assert all(isinstance(s,int) and s in entries for s in seqs)
        views.add(name)
    assert views==VIEWS, 'All five owner-observed views must refer to retained samples'
    return actual

def validate_run(path,staging_root):
    root=Path(staging_root).resolve(strict=True);path=Path(path).resolve(strict=True)
    assert path.is_relative_to(root) and path.name=='camera-run.json'
    assert 'playback-log' in path.relative_to(root).parts[0]
    record=json.loads(path.read_text())
    def member(key):
        p=(path.parent/record[key]).resolve(strict=True)
        assert p.is_relative_to(path.parent) and p.is_file()
        return p
    log=member('log_path');decoded_path=member('decoded_path')
    decoded_bytes=decoded_path.read_bytes()
    assert hashlib.sha256(decoded_bytes).hexdigest()==record['decoded_sha256']
    actual=check_contents(record,log.read_bytes(),json.loads(decoded_bytes))
    return dict(record=str(path),record_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),log_sha256=record['log_sha256'],
                decoded_sha256=record['decoded_sha256'],module_sha256=STEP1_SHA,events=actual['events'],views=sorted(VIEWS))

def find_passed_run(staging_root):
    root=Path(staging_root).resolve();valid=[]
    if root.is_dir():
        for folder in sorted(root.glob('*playback-log*')):
            if not folder.is_dir():continue
            for path in sorted(folder.rglob('camera-run.json')):
                try:valid.append(validate_run(path,root))
                except (AssertionError,ValueError,KeyError,OSError,TypeError,struct.error):continue
    if not valid:raise ValueError('Step 2 is blocked: no complete passed step-1 camera run with verified DAT, decoded log and all five views under .private/card-staging/*playback-log*')
    return valid[-1]
