"""Decode the private read-only original-Z7 playback log (MIT)."""
import argparse,json,struct
from pathlib import Path
from prepare_flash_review import require_private_output

def decode(data):
    if len(data)!=39028:raise ValueError('Expected 39028 bytes')
    h=struct.unpack_from('<15I',data)
    if h[:3]!=(0x4250375a,1,592) or h[4]!=min(h[3],64):raise ValueError('Unknown playback log layout')
    addresses=struct.unpack_from('<135I',data,60);expected=struct.unpack_from('<135I',data,600)
    result=dict(events=h[3],stored=h[4],prior_saves=h[5],prior_errors=h[6],polls=h[7],handler_slots=h[8],non_null_handlers=h[9],
                all_observed_slots_and_handlers_match_ROM=not any(h[10:15]),entries=[])
    for i in range(h[4]):
        w=struct.unpack_from('<148I',data,1140+592*i);mode=w[3:8];handlers=w[8:143]
        result['entries'].append(dict(seq=w[0],ms=w[1],slot=hex(w[2]),mode_words=[hex(v) for v in mode],
            mode_byte=(mode[1]>>8)&255,select_word=mode[2],other_word=mode[4],
            mismatches=([dict(address='0xa288f2f0',actual=hex(w[2]),expected='0x102b5461')] if w[2]!=0x102b5461 else [])+
                [dict(address=hex(a),actual=hex(actual),expected=hex(want)) for a,actual,want in zip(addresses,handlers,expected) if actual!=want]))
    result['entries'].sort(key=lambda e:e['seq']);return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);out.write_text(json.dumps(decode(a.input.read_bytes()),indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
