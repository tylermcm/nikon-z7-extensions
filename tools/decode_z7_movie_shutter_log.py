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

# Predicted slowest movie Tv (range row values[0]) from the C 3.80 range filter
# (private map, section 5). Keys are rate codes; values are (third-stop, half-stop)
# lists. Units are 24 per stop, 1 s = 0, list top 312 (1/8000).
RATE_NAMES={0:'120p',1:'100p',2:'60p',3:'50p',4:'30p',5:'25p',6:'24p'}
SLOWEST={0:(168,168),1:(160,156),2:(144,144),3:(136,132),4:(120,120),5:(112,108),6:(112,108)}
LIST_TOP=312
# 72 MHz ticks per frame (0x2aea5400 / fps*1000 * 100) for the sensor rate codes.
FRAME_TICKS={4:2402400,5:2880000,6:3003000}

def expect(result,rates=None):
    """Check the log against the predictions. Returns (ok, lines). rates: optional set of rate codes that must be seen."""
    lines=[];ok=True;seen={};unsettled=[];prev=None
    for e in result['entries']:
        n=e['named'];before,prev=prev,e
        if n['range_id']!='0x20b' or not n['range_count']:continue
        code=n['sensor_rate'];vals=e['values'][:min(16,n['range_count'])]
        # The range list and the sensor rate update about a second apart: judge a sample
        # only while recording, or when the rate code and list match the previous poll.
        if not n['recording'] and not (before and before['seq']==e['seq']-1 and before['named']['sensor_rate']==code
                                       and before['named']['range_count']==n['range_count'] and before['values'][:1]==e['values'][:1]):
            unsettled.append(e['seq']);continue
        step=vals[1]-vals[0] if len(vals)>1 else 0
        if code not in SLOWEST or step not in (8,12):
            seen.setdefault(code,[]).append('seq %d: rate code %d or step %d not in the prediction table'%(e['seq'],code,step));continue
        first=SLOWEST[code][0 if step==8 else 1]
        want=[first+step*i for i in range(len(vals))]
        count=(LIST_TOP-first)//step+1
        problems=[]
        if vals!=want:problems.append('values[0:%d] %s, expected %s'%(len(vals),vals,want))
        if n['range_count']!=count:problems.append('count %d, expected %d'%(n['range_count'],count))
        if n['movie_tv_value']<first or n['movie_tv_value']>LIST_TOP:problems.append('movie Tv %d outside the list'%n['movie_tv_value'])
        if n['request_rate']!=code and n['recording']:problems.append('request rate %d differs from sensor rate %d'%(n['request_rate'],code))
        seen.setdefault(code,[]).append(problems and 'seq %d: '%e['seq']+'; '.join(problems) or None)
    for code,items in sorted(seen.items()):
        bad=[i for i in items if i];good=len(items)-len(bad)
        lines.append('%s (code %d): %d entries match, %d differ'%(RATE_NAMES.get(code,'?'),code,good,len(bad)))
        lines.extend('  '+b for b in bad[:3]);ok=ok and not bad
    for code in sorted(rates or ()):
        if code not in seen:lines.append('%s (code %d): never seen'%(RATE_NAMES.get(code,'?'),code));ok=False
    for e in result['entries']:
        s=e['sensor'];code=e['named']['sensor_rate']
        if e['named']['recording'] and code in FRAME_TICKS:
            a0=(s[0xa0//4]>>(8*((0xa0)%4)))&0xffff
            lines.append('info seq %d rate %d: sensor+0xa0=%d sensor+0xa4=%d, frame ticks %d (a0 = ticks mod 2*L)'%(e['seq'],code,a0,s[0xa4//4],FRAME_TICKS[code]));break
    if unsettled:lines.append('unsettled samples skipped (seq): %s'%', '.join(map(str,unsettled)))
    if not seen:lines.append('no settled 0x20b range rows in the log');ok=False
    return ok,lines

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--expect',nargs='?',const='',metavar='RATES',help='check the range predictions; optional comma list of rates that must appear, e.g. 24p,30p')
    a=p.parse_args();result=decode(a.input.read_bytes())
    out=require_private_output(a.output);out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    if a.expect is not None:
        names={v:k for k,v in RATE_NAMES.items()}
        try:want={names[x] for x in a.expect.split(',') if x}
        except KeyError as error:p.error('unknown rate %s'%error)
        ok,lines=expect(result,want);print('\n'.join(lines));print('EXPECT '+('PASS' if ok else 'FAIL'))
        raise SystemExit(0 if ok else 1)
if __name__=='__main__':main()
