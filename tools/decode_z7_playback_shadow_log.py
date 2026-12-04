"""Decode the private original-Z7 playback shadow log (MIT)."""
import argparse,json,struct
from pathlib import Path
from prepare_flash_review import require_private_output
import z7_filtered_playback_analysis as fp

def decode(data):
    if len(data)!=31908:raise ValueError('Expected 31908 bytes')
    h=struct.unpack_from('<41I',data)
    if h[:3]!=(0x5350375a,1,124) or h[4]!=min(h[3],256):raise ValueError('Invalid shadow log layout')
    sites=sorted((site,target,kind) for kind,_,xs,target in fp.SITES for site in xs)
    result=dict(events=h[3],stored=h[4],attempted=bool(h[5]),wrapper_published=bool(h[6]),reason=h[7],active=bool(h[8]),
        installs=h[9],restores=h[10],prior_saves=h[11],prior_errors=h[12],
        hooks=[dict(index=i,site=hex(site),target=hex(target),kind=kind,calls=h[13+i]) for i,(site,target,kind) in enumerate(sites)],entries=[])
    for i in range(h[4]):
        offset=164+124*i;w=struct.unpack_from('<14I',data,offset);filter_word=struct.unpack_from('<I',data,offset+120)[0]
        result['entries'].append(dict(seq=w[0],ms=w[1],hook=w[2] if w[2]<28 else None,
            phase={0:'before',1:'after',2:'install tables',3:'restore tables'}.get(w[3],str(w[3])),
            args=[hex(v) for v in w[4:8]],result=[hex(v) for v in w[8:12]],mode=w[12],active=bool(w[13]),
            spec_hex=data[offset+56:offset+100].hex(),descriptor_hex=data[offset+100:offset+120].hex(),
            filter=None if filter_word==0xffffffff else hex(filter_word)))
    result['entries'].sort(key=lambda e:e['seq']);return result
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);out.write_text(json.dumps(decode(a.input.read_bytes()),indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
