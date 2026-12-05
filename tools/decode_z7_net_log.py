"""Decode private original-Z7 network state logs (MIT)."""
import argparse,json,struct
from pathlib import Path
from prepare_flash_review import require_private_output
ADDRESSES=(0xa18e20dd,0xa18e20de,0xa18e2f0b,0xa18e2e0c,0xa18e2e70,0xa286ef49)
NAMES=('phone_radio','phone_listener','pc_connection','pc_ap_request','pc_sta_request','pc_ipv4')
STATES=({0:'inactive',1:'request pending',2:'active'},
        {0:'closed',1:'request pending',2:'open'},
        {0:'request result 0',1:'request result 1',2:'native network status 0/1',3:'native network status 2'},
        {0:'idle',1:'admitted',2:'native work started'}, {0:'idle',1:'admitted',2:'native work started'})
def decode(data):
 if len(data)>=8 and struct.unpack_from('<I',data,4)[0]==2:
  from decode_z7_net_observe import decode as decode_v2
  return decode_v2(data)
 if len(data)!=8304:raise ValueError('Expected 8304 bytes')
 h=struct.unpack_from('<28I',data)
 if h[:5]!=(0x544e375a,1,32,256,32) or h[6]!=min(h[5],256) or h[14]!=6 or h[16:22]!=ADDRESSES or h[22:]!=(1,1,1,1,1,4):raise ValueError('Invalid network log header')
 entries=[]
 for i in range(h[6]):
  w=struct.unpack_from('<8I',data,112+32*i);values=dict(zip(NAMES,w[2:]));ip=w[-1]
  meanings={NAMES[j]:STATES[j].get(w[2+j],'unknown '+str(w[2+j])) for j in range(5)}
  meanings['pc_ipv4']='.'.join(str(ip>>(8*j)&255) for j in range(4))
  entries.append(dict(seq=w[0],ms=w[1],raw=values,decoded=meanings))
 entries.sort(key=lambda x:x['seq'])
 expected=list(range(min(h[5],32)))+list(range(max(32,h[5]-224),h[5]))
 if [x['seq'] for x in entries]!=expected:raise ValueError('Invalid retained record sequences')
 return dict(events=h[5],stored=h[6],polls=h[7],first_ms=h[8],last_change_ms=h[9],last_poll_ms=h[10],prior_saves=h[11],prior_errors=h[12],reason=h[13],dropped=max(0,h[5]-256),entries=entries)
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 result=decode(a.input.read_bytes())
 if a.input.name.upper() in tuple('Z7N200'+str(i)+'.DAT' for i in range(1,5)) and result.get('slot_filename')!=a.input.name.upper():raise ValueError('Session slot filename mismatch')
 out=require_private_output(a.output);out.write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
