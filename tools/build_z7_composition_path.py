"""Build a reproducible, non-installing sparse composition-path research module."""
import argparse,hashlib,json
from pathlib import Path
from build_z7_module import ROOT,build


def prepare(out,zig):
    out=Path(out).resolve()
    if not out.is_relative_to(ROOT/'.private') or out==ROOT/'.private':raise ValueError('Choose a new private output directory')
    if out.exists():raise FileExistsError(out)
    source=ROOT/'z7-native-modules/research/composition_path_probe.c'
    details,again_details={},{}
    packet,meta=build(source,zig=zig,function_details=details)
    again,second=build(source,zig=zig,function_details=again_details)
    if packet!=again or meta!=second or details!=again_details:raise ValueError('Build is not reproducible')
    inputs=[source,source.with_name('composition_path_assets.h'),ROOT/'tools/composition_paths.py',ROOT/'z7-native-modules/sdk/module.h',ROOT/'z7-native-modules/sdk/module.ld']
    meta.update(kind='composition-path-emulator-probe',reproducible=True,module_sha256=hashlib.sha256(packet).hexdigest(),file_bytes=len(packet),function_details=details,
                inputs_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
                do_not_stage=True,entry_refuses_installation=True,live_state_callbacks_bound=False,hardware_validated=False)
    out.mkdir(parents=True);(out/'composition-path.emulator.mod').write_bytes(packet);(out/'module.json').write_text(json.dumps(meta,indent=2)+'\n')
    return meta

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--zig',type=Path,required=True);a=p.parse_args()
    r=prepare(a.output,a.zig);print(json.dumps({k:r[k] for k in ('file_bytes','image_bytes','bss_bytes','reproducible','module_sha256')},indent=2))
