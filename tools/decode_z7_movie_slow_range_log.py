"""Decode the movie slow range event log A:\\Z7MSR.DAT (MIT). EXPERIMENTAL.

Usage: python tools/decode_z7_movie_slow_range_log.py Z7MSR.DAT
Prints the header counters and the latest events (at most 64) as JSON.
"""
import json,struct,sys
from pathlib import Path

MAGIC,VERSION,HEADER_BYTES,EVENT_BYTES=0x524d375a,1,112,12
HEADER=('magic','version','header_bytes','capacity','events','saves','errors','polls','fault','guard','sets','clears',
        'refusals','posts','repeats','recoveries','stuck','widens','restores','natives','slow_busy','set_races',
        'publish_errors','readbacks','lost','loops','max_gap_ms','reserved')
KINDS=(None,'start','set','clear','refused','post','recovered','stuck','widen','restore','native','slow_busy','set_race',
       'publish_error','readback','foreign','fight','lost','mode')
FAULTS=('none','guard','foreign','stuck','publish','fight')
FLAGS=('owned','episode','movie','mode_m','recorder','encoder','fault')
# Nominal labels of the 1/3-stop movie Tv codes (Tv x 24; 1 s = 0).
LABELS={48:'1/4',56:'1/5',64:'1/6',72:'1/8',80:'1/10',88:'1/13',96:'1/15',104:'1/20',112:'1/25',120:'1/30',
        128:'1/40',136:'1/50',144:'1/60',152:'1/80',160:'1/100',168:'1/125',176:'1/160',184:'1/200',192:'1/250',
        200:'1/320',208:'1/400',216:'1/500',224:'1/640',232:'1/800',240:'1/1000',248:'1/1250',256:'1/1600',
        264:'1/2000',272:'1/2500',280:'1/3200',288:'1/4000',296:'1/5000',304:'1/6400',312:'1/8000'}


def tv_label(code):return LABELS.get(code,'code %d'%code)


def decode(data):
    if len(data)<HEADER_BYTES:raise ValueError('short file')
    h=dict(zip(HEADER,struct.unpack_from('<28I',data)))
    if h['magic']!=MAGIC or h['version']!=VERSION or h['header_bytes']!=HEADER_BYTES:raise ValueError('not a Z7MSR log')
    cap,n=h['capacity'],h['events']
    if not cap or len(data)!=HEADER_BYTES+EVENT_BYTES*cap:raise ValueError('size does not match capacity')
    entries=[]
    for i in range(max(0,n-cap),n):
        ms,kind,state,aux,flags,tv,floor=struct.unpack_from('<I4B2h',data,HEADER_BYTES+EVENT_BYTES*(i%cap))
        name=KINDS[kind] if 0<kind<len(KINDS) else 'kind %d'%kind
        entries.append(dict(index=i,ms=ms,kind=name,state=state,aux=aux,flags=[x for b,x in enumerate(FLAGS) if flags>>b&1],
                            tv=tv,tv_label=tv_label(tv),floor=floor))
    fault=FAULTS[h['fault']] if h['fault']<len(FAULTS) else str(h['fault'])
    return dict(header=h,fault=fault,dropped=max(0,n-cap),entries=entries)


def main():
    if len(sys.argv)!=2:raise SystemExit(__doc__)
    print(json.dumps(decode(Path(sys.argv[1]).read_bytes()),indent=2))


if __name__=='__main__':main()
