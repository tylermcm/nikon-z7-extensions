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
    if len(data)>41432:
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

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    from prepare_flash_review import require_private_output
    output=require_private_output(a.output)
    output.write_text(json.dumps(decode(a.input.read_bytes()),indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':main()
