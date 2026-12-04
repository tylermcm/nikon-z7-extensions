"""Generate address-only C3.80 runtime relocation bindings (MIT).

Uses the corrected original-Z7 walker. Runtime-copy design credits JKWTCN's
MIT z7ii-extensions. Output contains addresses, sizes and hashes, no ROM bytes.
"""
import argparse,hashlib,json
from pathlib import Path
import z7_filtered_playback_analysis as fp
from prepare_flash_review import require_private_output

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);out.mkdir(parents=True)
    image=fp.Image(fp.Z7_IMAGE);spans,roots,w=fp.find_spans(image)
    assert not fp.check_sites(image,w) and not w['crossing'] and not w['tb_unknown']
    assert (len(w['native']),len(w['cross']),len(w['pools']))==(1179,1844,10)
    place,stubs=fp.layout(spans,0);table=stubs+8*(len(w['native'])+64)
    hooks=sorted((site,callee,kind) for kind,_,sites,callee in fp.SITES for site in sites)
    assert len(hooks)==28
    kinds={'seek':1,'count':2,'normalise':3,'rating_filter':4,'plain_ordinal':5,'workspace':6,'view_state':7,'directory_ordinal':8}
    lines=['/* SPDX-License-Identifier: MIT. Generated address-only original-Z7 C3.80 bindings.',
           ' * JKWTCN MIT shadow design; tools/generate_z7_playback_shadow_log.py. */',
           '#ifndef Z7_PLAYBACK_SHADOW_LOG_BINDINGS_H','#define Z7_PLAYBACK_SHADOW_LOG_BINDINGS_H',
           f'#define PBS_BYTES 0x{table+0xb4:x}u',f'#define PBS_STUBS 0x{stubs:x}u',f'#define PBS_TABLE 0x{table:x}u',
           f'#define PBS_TABLE_HASH 0x{fp.fnv1a(image.B(0x11545dc4,0xb4)):08x}u',
           'static const struct {uint32_t start,bytes,hash,offset;} pbs_spans[]={']
    for lo,hi,offset in place:lines.append(f'{{0x{lo:08x}u,0x{hi-lo:x}u,0x{fp.fnv1a(image.B(lo,hi-lo)):08x}u,0x{offset:x}u}},')
    lines+=['};']
    for name,rows in [('native',sorted(w['native'])),('cross',sorted(w['cross']))]:
        lines.append('static const struct {uint32_t site,target,link;} pbs_'+name+'[]={')
        lines += [f'{{0x{s:08x}u,0x{t:08x}u,{l}u}},' for s,t,l in rows];lines+=['};']
    lines+=['static const uint32_t pbs_pools[]={'+','.join(f'0x{x:08x}u' for x in sorted(w['pools']))+'};',
            'static const struct {uint32_t address,native;} pbs_handlers[]={']
    lines += [f'{{0x{a:08x}u,0x{v:08x}u}},' for a,v in fp.ram_redirects(image,spans)];lines+=['};']
    lines+=['static const struct {uint32_t site,target,kind;} pbs_sites[]={']
    lines += [f'{{0x{s:08x}u,0x{t:08x}u,{kinds[k]}u}},' for s,t,k in hooks];lines+=['};']
    lines+=['#define PBS_HOOKS(X) \\']
    lines += [f'X({i})'+(' \\' if i!=27 else '') for i in range(28)]
    lines+=['#endif',''];text='\n'.join(lines)
    (out/'playback_shadow_log_bindings.h').write_text(text,encoding='utf-8',newline='\n')
    (out/'bindings.json').write_text(json.dumps(dict(bytes=table+0xb4,spans=8,native=1179,cross=1844,pools=10,handlers=133,hooks=28,
        header_sha256=hashlib.sha256(text.encode()).hexdigest(),image_sha256=hashlib.sha256(image.data).hexdigest()),indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(bytes=table+0xb4,hooks=28)))
if __name__=='__main__':main()
