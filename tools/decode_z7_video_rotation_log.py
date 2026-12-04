"""Decode the private original-Z7 video rotation log (MIT)."""
import argparse,json,struct
from pathlib import Path
from prepare_flash_review import require_private_output

REASONS={1:'foreign slot',2:'foreign control',4:'mux state not idle',8:'open files',16:'pending open',32:'pending close',
         64:'native fingerprint',128:'state changed during install',256:'no saved pose/context',512:'ambiguous context',
         1024:'invalid file',2048:'open/split failed',4096:'unknown pose',8192:'track builder failed'}
def reasons(value):return [name for bit,name in REASONS.items() if value&bit]
def decode(data):
    if len(data)!=8752:raise ValueError('Expected 8752 bytes')
    h=struct.unpack_from('<12I',data)
    if h[:3]!=(0x5256375a,1,68) or h[4]!=min(h[3],128):raise ValueError('Unknown or invalid video rotation log')
    result=dict(version=1,events=h[3],stored=h[4],attempted=bool(h[5]),installed=bool(h[6]),
                install_reasons=reasons(h[7]),slot_install=hex(h[8]),slot_write=hex(h[9]),prior_saves=h[10],prior_errors=h[11],entries=[])
    for i in range(h[4]):
        offset=48+68*i;w=struct.unpack_from('<8I',data,offset)
        result['entries'].append(dict(seq=w[0],ms=w[1],kind={1:'open',2:'split',3:'track',4:'skipped'}.get(w[2],str(w[2])),
            file=w[3],context=hex(w[4]),pose=w[5] if w[5]<=3 else None,result=w[6],reasons=reasons(w[7]),
            matrix=struct.unpack_from('>9i',data,offset+32) if w[2]==3 and not w[6] else None))
    result['entries'].sort(key=lambda e:e['seq']);return result
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output)
    out.write_text(json.dumps(decode(a.input.read_bytes()),indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
