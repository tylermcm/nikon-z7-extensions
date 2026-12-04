"""Decode the private read-only original-Z7 movie shutter log Z7MSS.DAT (MIT).

Window words are raw RAM. The named fields below are the C 3.80 candidates from
the movie slow shutter map; the camera log is what confirms or corrects them.
"""
import argparse,json,struct
from pathlib import Path
from prepare_flash_review import require_private_output

MAGIC,VERSION,RECORD_BYTES,CAPACITY=0x534d375a,1,788,96
HEADER_WORDS=24
SIZE=4*HEADER_WORDS+RECORD_BYTES*CAPACITY
# (name, words) in record order after seq, ms, flags, range_index.
WINDOWS=(('enc',16),('sbase',8),('sensor',48),('events',13),('request',16),
         ('rec',24),('rec_b',16),('fps',8),('props',20),('range',8),('values',16))
ADDRESSES=(0xa18152d0,0xa18fa598,0xa18fa624,0xa2383048,0xa23830d0,0xa1f71118,0xa1f71260,0xa1f71ba0,0xa24e2e00,0xa18bd69c)

def tv_label(tv):
    """Movie Tv property value (1/8-stop units from 1 s, as in the range list) as a fraction label."""
    if tv>=0x80000000:return None
    seconds=2**(-tv/24)
    return '%.3g s'%seconds if seconds>=0.3 else '1/%d'%round(1/seconds)

def record(words):
    r=dict(seq=words[0],ms=words[1],flags=words[2],range_index=words[3]);k=4
    for name,n in WINDOWS:r[name]=list(words[k:k+n]);k+=n
    s=r['sensor'];q=r['request']
    def byte(ws,offset):return (ws[offset//4]>>(8*(offset%4)))&255
    def half(ws,offset):return (ws[offset//4]>>(8*(offset%4)))&0xffff
    r['named']=dict(
        recording=bool(r['flags']&1),values_copied=bool(r['flags']&2),range_row_moved=bool(r['flags']&4),
        encoder_phase=byte(r['enc'],0xc),encoder_phase_1=byte(r['enc'],0xd),
        sensor_mode=byte(s,0),sensor_tv_unit=half(s,0xc),sensor_tv=s[4],sensor_rate=byte(s,0x5e),
        request_tv_unit=half(q,8),request_tv=q[3],request_rate=byte(q,0x1c),
        sensor_events_slot=hex(r['events'][11]),encoder_slot=hex(r['rec'][11]),
        movie_tv_value=r['props'][11],movie_tv=tv_label(r['props'][11]),photo_tv_value=r['props'][4],
        range_id=hex(r['range'][0]),range_flags=r['range'][1]&255,range_count=r['range'][2],
        range_slowest=r['values'][0],range_slowest_label=tv_label(r['values'][0]) if r['range'][2] else None,
        fps_candidate=(r['fps'][6],r['fps'][7]),recorded_ms_candidate=r['rec_b'][11])
    return r

def decode(data):
    if len(data)!=SIZE:raise ValueError('Expected %d bytes'%SIZE)
    h=struct.unpack_from('<%dI'%HEADER_WORDS,data)
    if h[:4]!=(MAGIC,VERSION,RECORD_BYTES,CAPACITY) or h[5]!=min(h[4],CAPACITY):raise ValueError('Unknown movie shutter log layout')
    if tuple(h[14:24])!=ADDRESSES:raise ValueError('Window addresses differ')
    result=dict(events=h[4],stored=h[5],prior_saves=h[6],prior_errors=h[7],polls=h[8],rom_guard_passed=bool(h[9]),
                range_rows=h[10],range_index=h[11],recording_polls=h[12],saves_skipped_while_busy=h[13],
                windows={n:hex(a) for (n,_),a in zip(WINDOWS,ADDRESSES)},entries=[])
    for i in range(h[5]):
        result['entries'].append(record(struct.unpack_from('<197I',data,4*HEADER_WORDS+RECORD_BYTES*i)))
    result['entries'].sort(key=lambda e:e['seq']);return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);out.write_text(json.dumps(decode(a.input.read_bytes()),indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
