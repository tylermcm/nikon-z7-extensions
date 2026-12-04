"""Check the step-2 staging gate with in-memory fixtures only (MIT).

Never creates camera-run.json or writes under card-staging. A positive in-memory
fixture tests validation logic; it is not a camera result or a staging permit.
"""
import argparse,copy,hashlib,json,struct
from pathlib import Path
from decode_z7_playback_log import decode
from validate_z7_playback_step1 import STEP1_SHA,check_contents,find_passed_run,VIEWS
from prepare_flash_review import require_private_output

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);root=Path(__file__).resolve().parents[1]
    # A detached in-memory sample. Never serialize a fabricated camera result.
    raw=bytearray((root/'.private/builds/20261204-playback-log-01/audit-final.dat').read_bytes())
    struct.pack_into('<5I',raw,40,0,0,0,0,0);raw=bytes(raw);decoded=decode(raw);decoded['passed']=True
    seq=decoded['entries'][0]['seq']
    record=dict(schema=1,complete=True,camera_run=True,module_sha256=STEP1_SHA,passed=True,
        card_identity={'in_memory_unit_fixture':True},owner_confirmation='In-memory unit fixture only',
        log_sha256=hashlib.sha256(raw).hexdigest(),view_observations=[dict(view=view,sequences=[seq]) for view in sorted(VIEWS)])
    checks=[]
    def check(n,ok):assert ok,n;checks.append(n)
    check('in-memory-valid-content',bool(check_contents(record,raw,decoded)))
    for key,value in [('complete',False),('camera_run',False),('module_sha256','0'*64),('passed',False),('owner_confirmation',''),
                      ('synthetic',True),('emulator',True),('card_identity',{}),('log_sha256','0'*64),('view_observations',[])]:
        bad=copy.deepcopy(record);bad[key]=value
        try:check_contents(bad,raw,decoded)
        except (AssertionError,ValueError):check('reject-'+key,True)
        else:raise AssertionError(key)
    bad=copy.deepcopy(decoded);bad['passed']=False
    try:check_contents(record,raw,bad)
    except AssertionError:check('reject-decoded-not-passed',True)
    else:raise AssertionError('decoded pass')
    bad=bytearray(raw);struct.pack_into('<I',bad,40,1);bad_record=copy.deepcopy(record);bad_record['log_sha256']=hashlib.sha256(bad).hexdigest()
    try:check_contents(bad_record,bytes(bad),decoded)
    except AssertionError:check('reject-ever-mismatch',True)
    else:raise AssertionError('mismatch')
    bad=bytearray(raw);struct.pack_into('<I',bad,600,0);bad_record['log_sha256']=hashlib.sha256(bad).hexdigest()
    try:check_contents(bad_record,bytes(bad),decoded)
    except AssertionError:check('reject-forged-ROM-baseline',True)
    else:raise AssertionError('ROM baseline')
    try:find_passed_run(root/'.private/card-staging')
    except ValueError:check('real-stage-blocked-without-camera-proof',True);proof_found=False
    else:proof_found=True
    result=dict(passed=True,count=len(checks),checks=checks,actual_step1_camera_proof_found=proof_found,
                synthetic_camera_record_written=False,card_access=False,scope=__doc__)
    out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':main()
