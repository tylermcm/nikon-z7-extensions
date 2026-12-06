"""Decode the private original-Z7 trap logger file (MIT)."""
import argparse,json,struct
from pathlib import Path

def decode(data):
    if len(data)<41432:raise ValueError('Expected at least 41432 bytes')
    h=struct.unpack_from('<22I',data)
    if h[:4]!=(0x4c54375a,1,88,68):raise ValueError('Unknown trap log layout')
    state_names=('half','full','af_on','sw0','af_mask','body','inhibit','focus_mode','af_area')
    result=dict(version=h[1],guard=bool(h[4]),slot_install=hex(h[5]),slot_write=hex(h[6]),
                counts=dict(zip(('af','input','poll'),h[7:10])),stored=dict(zip(('af','input','poll'),h[10:13])),
                prior_saves=h[13],prior_errors=h[14],subscriber_count=h[15],subscribers=[hex(v) for v in h[16:18]],
                guard_words=[hex(v) for v in h[18:21]],input_slot=hex(h[21]))
    offset=88
    for k,(name,capacity) in enumerate((('af',288),('input',64),('poll',256))):
        count,stored=h[7+k],h[10+k]
        if stored!=min(count,capacity):raise ValueError('Invalid stored count')
        entries=[]
        for i in range(capacity):
            w=struct.unpack_from('<17I',data,offset+68*i)
            if count<capacity and i>=count:continue
            s=dict(zip(state_names,w[6:15]));a,b=w[15:17]
            s.update(input_focus=a&255,last_code=(a>>8)&255,service_phase=(a>>16)&255,capture=a>>24,
                     cached_code=b&255,input_state=(b>>8)&255,candidate=(b>>16)&255)
            entries.append(dict(seq=w[0],ms=w[1],event=hex(w[2]),code=w[3]&255,kind=(w[3]>>8)&255,
                                report_type=(w[3]>>16)&255,af_type=w[3]>>24,unconfirmed=w[4],area_halfword=w[5],state=s))
        result[name]=sorted(entries,key=lambda e:e['seq']);offset+=68*capacity
    if 41432<len(data)<41436:raise ValueError('Truncated trap trailer magic')
    if len(data)>41432 and struct.unpack_from('<I',data,41432)[0]==0x4654375a:
        result['fire']=decode_fire(data[41432:])
    elif len(data)>41432:
        if len(data)!=54264:raise ValueError('Invalid dry trap file size')
        t=struct.unpack_from('<8I',data,41432)
        if t[:4]!=(0x4454375a,1,12832,100) or len(data)!=54264 or t[5]!=min(t[4],128):
            raise ValueError('Unknown dry trap trailer')
        names=('movie','menu','owned_menu','capture','release','focus','pixel_mode',
               'pixel_running','pixel_requested','pixel_job','pixel_pending','precap',
               'body','af','inhibit','half','full','af_on')
        markers=[]
        for i in range(t[5]):
            w=struct.unpack_from('<25I',data,41464+100*i)
            markers.append(dict(seq=w[0],ms=w[1],report_ms=w[2],packed=hex(w[3]),
                code=w[3]&255,unconfirmed=w[4],area_halfword=w[5],gates=dict(zip(names,w[6:24])),
                path_a_busy=bool(w[24])))
        result['dry']=dict(version=1,count=t[4],stored=t[5],dropped=t[6],enabled=bool(t[7]),
                           markers=sorted(markers,key=lambda e:e['seq']))
    return result

FIRE_GATES=('focus','half','full','af_on','inhibit','movie_byte','menu_state','playback_state',
            'owned_menu','SDK_capture','SDK_slot','pixel_flags','release_0x209','prop_0x008',
            'body','AF_mask','native_capture_A','native_capture_B','native_job_proof','properties_verified')
FIRE_GATES_V2=FIRE_GATES[:18]+('native_conditions','properties_verified','shutter_display')
# v5 reads Nikon's release keys: 0x208 single 0 / continuous 1, 0x007 self-timer.
FIRE_GATES_V5=FIRE_GATES_V2[:12]+('release_continuous','self_timer')+FIRE_GATES_V2[14:]
FIRE_RESULTS={0:'down attempted',1:'stale epoch or report',2:'disabled or changed settings',3:'gate refused',4:'binding changed'}
FIRE_UP={0:'none',1:'still finalized',2:'timer',3:'half-up',4:'watchdog',5:'physical takeover',6:'disabled'}
READY_PARTS=('alarm','properties','conditions','logger_guard','AF_slot','input_slot',
             'slot0_half_down','slot1_full_down','slot2_full_up','slot3_half_up','slot14_drain')
DIAG=('stage','stage_ms','input_calls','input_ms','worker_ticks','worker_ms','af_focus_reports','af_skip',
      'published','alarm_calls','timer_calls','arms','arm_why','save_why','pack_refused','forced_saves',
      'down_calls','down_returns','up_calls','up_returns','armed','pending','nikon_input_flag','release_forward',
      'capture','half','full','inhibit','now_ms','slot1','slot2','latched')
STAGES={0:'none',1:'report taken',2:'gates read',3:'calling Nikon full-down',4:'full-down returned',
        5:'hold timer set',6:'calling Nikon full-up',7:'full-up returned'}
AF_SKIP=('not armed','a14 OFF','settings changed','no half-press yet','half-press already used')
ARM_WHY=('no half release since last','a14 OFF','not ready','owes full-up','physical press')
SAVE_WHY=('AF mid-write','input mid-write','poll mid-write','AF busy','input busy','poll busy','pack refused')
def bits(v,names):return [n for i,n in enumerate(names) if v>>i&1]
def decode_diag(b):
    w=struct.unpack('<32I',b);d=dict(zip(DIAG,w))
    d.update(stage_name=STAGES.get(w[0],'unknown'),af_skip_reasons=bits(w[7],AF_SKIP),
             arm_why_reasons=bits(w[12],ARM_WHY),save_why_reasons=bits(w[13],SAVE_WHY),
             release_forward=hex(w[23]),slot1=hex(w[29]),slot2=hex(w[30]))
    return d
def decode_fire(data):
    if len(data)<64:raise ValueError('Truncated fire trailer')
    h=struct.unpack_from('<16I',data)
    layouts={1:(16960,132,33,FIRE_GATES),2:(17472,136,34,FIRE_GATES_V2),3:(17472,136,34,FIRE_GATES_V2),
             4:(17600,136,34,FIRE_GATES_V2),5:(17600,136,34,FIRE_GATES_V5)}
    if h[0]!=0x4654375a or h[1] not in layouts:raise ValueError('Unknown fire trailer')
    size,record,words,gate_names=layouts[h[1]]
    if h[2:4]!=(size,record) or len(data)!=size or h[5]!=min(h[4],128):
        raise ValueError('Unknown fire trailer')
    entries=[]
    names=('seq','epoch','report_ms','AF_seq','input_ms','result','down_ms','up_ms','up_reason',
           'acceptance_ms','inhibit_down','inhibit_up','still_key')
    for i in range(h[5]):
        w=struct.unpack_from('<%dI'%words,data,64+i*record);r=dict(zip(names,w[:13]))
        r.update(gates=dict(zip(gate_names,w[13:])),result_name=FIRE_RESULTS.get(w[5],'unknown'),
                 up_reason_name=FIRE_UP.get(w[8],'unknown'),report_age_ms=(w[4]-w[2])&0xffffffff)
        entries.append(r)
    return dict(version=h[1],count=h[4],stored=h[5],enabled=bool(h[6]),epoch=h[7],owe_up=bool(h[8]),
        physical_owner=bool(h[9]),bindings_verified=bool(h[10]),properties_verified=bool(h[11]),
        **({'native_job_proof':bool(h[12])} if h[1]==1 else {'conditions_bound':bool(h[12])}),hold_ms=h[13],
        **({'ready_parts':{n:bool(h[15]>>i&1) for i,n in enumerate(READY_PARTS)},'alarm_id':h[15]>>16} if h[1]>=3 else {}),watchdog_ms=h[14],
        **({'diag':decode_diag(data[17472:17600])} if h[1]>=4 else {}),
        acceptance_kind='candidate still-file finalization; not exposure-start acceptance or proved attribution',
        attempts=sorted(entries,key=lambda x:x['seq']))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    from prepare_flash_review import require_private_output
    output=require_private_output(a.output)
    output.write_text(json.dumps(decode(a.input.read_bytes()),indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':main()
