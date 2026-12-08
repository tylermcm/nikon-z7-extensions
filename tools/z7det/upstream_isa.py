"""Probe upstream division on emulated Cortex-A9/A15; never executes camera hooks."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UcError
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_LR,UC_ARM_REG_SP,UC_CPU_ARM_CORTEX_A9,UC_CPU_ARM_CORTEX_A15
from upstream import snapshot,PIN


def probe(repo,zig,out,revision=PIN):
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='subject-isa-') as tmp:
        root=Path(tmp);snapshot(repo,root,revision);ext=root/'extensions'
        source=root/'probe.c';source.write_text('#include "subject_af.h"\nunsigned probe(unsigned n,unsigned d){return z72_subject_af_div(n,d);}\n')
        env=os.environ.copy();env['ZIG_GLOBAL_CACHE_DIR']=str(root/'cache')
        subprocess.run([str(Path(zig).resolve()),'cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9','-O2',
            '-I',str(ext/'sdk/core'),'-I',str(ext/'sdk/abi'),'-c',str(source),'-o',str(root/'probe.o')],check=True,env=env)
        data=(root/'probe.o').read_bytes()
        if data[:5]!=b'\x7fELF\x01' or data[5]!=1:raise ValueError('expected little-endian ELF32')
        off=struct.unpack_from('<I',data,32)[0];size,n,strings_index=struct.unpack_from('<HHH',data,46)
        sections=[struct.unpack_from('<10I',data,off+i*size) for i in range(n)]
        strings=sections[strings_index];names=data[strings[4]:strings[4]+strings[5]]
        section=next(s for s in sections if names[s[0]:].split(b'\0',1)[0]==b'.text')
        code=data[section[4]:section[4]+section[5]]
        result=dict(upstream_revision=revision,header_sha256=hashlib.sha256((ext/'sdk/core/subject_af.h').read_bytes()).hexdigest(),
            instructions=[i.mnemonic+' '+i.op_str for i in Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(code,0x1000)],models={},
            limitation='CPU-emulator compatibility check of one helper, not physical-camera or full-module validation.')
        for name,model in [('Cortex-A9',UC_CPU_ARM_CORTEX_A9),('Cortex-A15',UC_CPU_ARM_CORTEX_A15)]:
            u=Uc(UC_ARCH_ARM,UC_MODE_THUMB);u.ctl_set_cpu_model(model);u.mem_map(0x1000,0x3000);u.mem_write(0x1000,code)
            for reg,value in [(UC_ARM_REG_SP,0x3ff0),(UC_ARM_REG_R0,9),(UC_ARM_REG_R1,3),(UC_ARM_REG_LR,0x2001)]:u.reg_write(reg,value)
            try:
                u.emu_start(0x1001,0x2000,count=20);result['models'][name]=dict(result=u.reg_read(UC_ARM_REG_R0))
            except UcError as error:result['models'][name]=dict(error=str(error))
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','zig','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--revision',default=PIN);a=p.parse_args()
    print(json.dumps(probe(a.repo,a.zig,a.out,a.revision),indent=2))
