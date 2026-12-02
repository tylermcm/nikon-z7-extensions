"""Module size and memory budget (MIT).

For each built module directory (Z7APP.BIN + module.json):
 - runs the host's own header and relocation checks
   (z7-native-modules/host/module.c, z7_module_validate) on the file bytes,
   so a module the host would refuse fails here first;
 - reports file size, image + BSS (the single Nikon allocation the host
   makes at load), and headroom against the host limits (file 1 MiB,
   memory 4 MiB);
 - with --baseline, reports growth against an earlier build and fails if it
   exceeds --max-growth bytes of memory (default 16 KiB), so a large
   accidental increase is caught before it reaches the card.

The 1 MiB memory line is reported as a note, not a limit: the offline
fixture refuses Nikon allocations over 1 MiB, and how large a single
allocation the camera grants at boot has not been measured.
"""
import argparse,json,struct,sys
from pathlib import Path

HEADER=64
MAX_FILE=1<<20
MAX_MEMORY=4<<20
MAGIC=0x314d375a
ABI=1
TARGET=0x03800007
FIXTURE_HEAP=1<<20


def checksum(data):
    crc=0xffffffff
    for i,b in enumerate(data):
        crc^=0 if 32<=i<36 else b
        for _ in range(8):crc=(crc>>1)^(0xedb88320 if crc&1 else 0)
    return crc^0xffffffff


def validate(raw):
    """Mirror of z7_module_validate: (ok, reason, info)."""
    size=len(raw)
    if size<HEADER or size>MAX_FILE:return False,'size',None
    w=lambda o:struct.unpack_from('<I',raw,o)[0]
    image,bss,entry,count=w(16),w(20),w(24),w(28)
    if (w(0)!=MAGIC or w(4)!=ABI or w(8)!=TARGET or w(12)!=size or not image or image%64 or
            image>MAX_FILE-HEADER or bss>MAX_MEMORY-image or entry%2 or entry>=image or
            count>(MAX_FILE-HEADER-image)//4 or size!=HEADER+image+4*count):
        return False,'header',None
    if any(w(i) for i in range(36,HEADER,4)):return False,'header-reserved',None
    if checksum(raw)!=w(32):return False,'crc',None
    previous=0
    for i in range(count):
        off=w(HEADER+image+4*i)
        if off%4 or off>image-4 or (i and off<=previous) or w(HEADER+off)>=image+bss:return False,'relocation',None
        previous=off
    return True,'ok',dict(image=image,bss=bss,entry=entry,relocations=count)


def measure(directory):
    raw=(directory/'Z7APP.BIN').read_bytes();meta=json.loads((directory/'module.json').read_text())
    ok,reason,info=validate(raw)
    row=dict(directory=str(directory),module_sha256=meta.get('module_sha256'),module_id=meta.get('module_id'),
             host_accepts=ok,reason=reason,file_bytes=len(raw))
    if ok:
        memory=info['image']+info['bss']
        row.update(image_bytes=info['image'],bss_bytes=info['bss'],memory_bytes=memory,
                   file_headroom=MAX_FILE-len(raw),memory_headroom=MAX_MEMORY-memory,
                   under_fixture_heap=memory+63<FIXTURE_HEAP,fixture_heap_margin=FIXTURE_HEAP-(memory+63),
                   metadata_matches=(meta.get('image_bytes'),meta.get('bss_bytes'),meta.get('file_bytes'))==(info['image'],info['bss'],len(raw)))
    return row


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('modules',nargs='+',type=Path,help='build directories holding Z7APP.BIN and module.json')
    p.add_argument('--baseline',type=Path)
    p.add_argument('--max-growth',type=int,default=16384)
    p.add_argument('--json',action='store_true')
    a=p.parse_args(argv)
    base=measure(a.baseline) if a.baseline else None
    rows=[measure(d) for d in a.modules];failed=[]
    for r in rows:
        if not r['host_accepts'] or not r.get('metadata_matches'):failed.append(r['directory'])
        if base and r['host_accepts'] and base['host_accepts']:
            r['memory_growth']=r['memory_bytes']-base['memory_bytes'];r['file_growth']=r['file_bytes']-base['file_bytes']
            if r['memory_growth']>a.max_growth:failed.append(r['directory'])
    if a.json:print(json.dumps(dict(passed=not failed,baseline=base,modules=rows),indent=2))
    else:
        for r in ([base] if base else [])+rows:
            tag='baseline ' if r is base else ''
            if not r['host_accepts']:print(f"{tag}{r['directory']}: HOST REFUSES ({r['reason']})");continue
            growth=f", +{r['memory_growth']} B memory vs baseline" if 'memory_growth' in r else ''
            print(f"{tag}{Path(r['directory']).name} {(r['module_sha256'] or '')[:8]}: file {r['file_bytes']} B "
                  f"(headroom {r['file_headroom']}), memory {r['memory_bytes']} B (headroom {r['memory_headroom']}, "
                  f"fixture-heap margin {r['fixture_heap_margin']}){growth}")
        print('passed' if not failed else 'FAILED: '+', '.join(failed))
    return 1 if failed else 0


if __name__=='__main__':sys.exit(main())
