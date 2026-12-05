"""Dry trap compiled call closure and legacy shutter-site inventory (MIT).

Addresses only. Follow reachable instructions, including tail calls; refuse an
unresolved indirect call. Native clock and sound-queue services are boundaries.
Sound dispatch callbacks are included explicitly, not silently treated as data.
"""
import argparse,hashlib,json,struct
from pathlib import Path
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from capstone.arm import ARM_OP_IMM,ARM_OP_REG,ARM_OP_MEM,ARM_REG_PC
from prepare_flash_review import require_private_output

md=Cs(CS_ARCH_ARM,CS_MODE_THUMB);md.detail=True
BAN={0x101ecfb0,0x1005f756}

def load(path):
    m=json.loads((path/'module.json').read_text());p=(path/'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(p).hexdigest()==m['module_sha256']
    return m,p[64:64+m['image_bytes']]

def instructions(m,b,name):
    d=m['function_details'][name];lo=d['address']&~1;hi=lo+d['bytes'];todo=[lo];seen={};edges=[]
    while todo:
        pc=todo.pop()
        while lo<=pc<hi and pc not in seen:
            i=next(md.disasm(b[pc:pc+4],pc,count=1),None);assert i,(name,hex(pc))
            seen[pc]=i;pc+=i.size
            if i.mnemonic in ('bx','bxns'):
                break
            if i.mnemonic.startswith('pop') and 'pc' in i.op_str:break
            if i.mnemonic in ('tbb','tbh'):raise AssertionError((name,'unresolved table'))
            if i.mnemonic.startswith('b') and i.operands and i.operands[-1].type==ARM_OP_IMM:
                target=i.operands[-1].imm&~1
                if i.mnemonic in ('bl','blx'):edges.append((i.address,target))
                elif i.mnemonic in ('b','b.w'):
                    if lo<=target<hi:todo.append(target)
                    else:edges.append((i.address,target))
                    break
                else:todo.append(target)
            if i.mnemonic in ('cbz','cbnz'):todo.append(i.operands[-1].imm&~1)
    # Every indirect call in this closure must have a literal or movw/movt
    # target built locally. No uncontrolled memory/function pointer is allowed.
    def resolve(reg,pc,depth=0):
        assert depth<8
        low=high=None;value=None
        for prev in sorted((x for x in seen.values() if pc-128<=x.address<pc),key=lambda x:x.address,reverse=True):
            if not prev.operands or prev.operands[0].type!=ARM_OP_REG or prev.operands[0].reg!=reg:continue
            if prev.mnemonic=='movt' and high is None:high=prev.operands[1].imm
            elif prev.mnemonic=='movw':low=prev.operands[1].imm;break
            elif prev.mnemonic.startswith(('add','sub')) and len(prev.operands)==3 and prev.operands[1].type==ARM_OP_REG and prev.operands[2].type==ARM_OP_IMM:
                v=resolve(prev.operands[1].reg,prev.address,depth+1)
                if v is not None:value=v+(-1 if prev.mnemonic.startswith('sub') else 1)*prev.operands[2].imm
                break
            elif prev.mnemonic.startswith('ldr') and prev.operands[1].type==ARM_OP_MEM and prev.operands[1].mem.base==ARM_REG_PC:
                a=((prev.address+4)&~3)+prev.operands[1].mem.disp;value=struct.unpack_from('<I',b,a)[0];break
            elif prev.mnemonic.startswith(('mov','ldr','add','sub')):break
        if value is None and low is not None:value=low|((high or 0)<<16)
        return value
    for pc,i in seen.items():
        if i.mnemonic in ('blx','bx','bxns') and i.operands[0].type==ARM_OP_REG and i.op_str!='lr':
            value=resolve(i.operands[0].reg,pc)
            assert value is not None,(name,'unresolved indirect',hex(pc))
            edges.append((pc,value&~1))
    return seen,edges

def inventory(m,b):
    result=[]
    for name,d in m['function_details'].items():
        lo=d['address']&~1;regs={}
        for i in md.disasm(b[lo:lo+d['bytes']],lo):
            ops=i.operands
            if i.mnemonic=='movw':regs[ops[0].reg]=ops[1].imm
            elif i.mnemonic=='movt':
                r=ops[0].reg;v=(regs.get(r,0)&65535)|(ops[1].imm<<16);regs[r]=v
                if (v&~1) in BAN:result.append(dict(function=name,target=hex(v),offset=i.address-lo,site=hex(i.address)))
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('module','baseline','output'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--logger-baseline',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);m,b=load(a.module);old,ob=load(a.baseline)
    names={d['address']&~1:n for n,d in m['function_details'].items()}
    roots=[n for n in names.values() if n.startswith('z7_td_')]
    # These functions are callback targets in the existing sound-job protocol.
    callbacks=[n for n in ('z7_sound_start','z7_sound_release','z7_sound_done') if n in m['function_details']]
    word=lambda n,o=0:struct.unpack_from('<I',b,m['symbols'][n]+o)[0]
    assert word('z7_sound_job_slot')==m['symbols']['z7_sound_pcm_record']
    assert word('z7_sound_job_slot',4)==m['symbols']['z7_sound_release']
    assert word('z7_sound_pcm_record',32)==m['symbols']['z7_sound_done']
    todo=list(roots)+callbacks;closure={};external=set()
    while todo:
        n=todo.pop()
        if n in closure:continue
        ins,edges=instructions(m,b,n);closure[n]=[]
        for site,t in edges:
            assert t not in BAN,(n,hex(site),hex(t))
            closure[n].append(dict(site=hex(site),target=names.get(t,hex(t))))
            if t in names:todo.append(names[t])
            else:external.add(t)
    assert external<={0x101f50cc,0x100a2d78,0x1006bc46,0x100cf90a,0x100cf98c,
        0x1006b794,0x1006b62c,0x1006b94a,0x1006b7dc,0x101e9f38},[hex(x) for x in external]
    current=inventory(m,b);prior=inventory(old,ob)
    # Code and literal locations relocate when the logger is linked. Match
    # the existing enclosing function, target, multiplicity and site order.
    signature=lambda xs:sorted((r['function'],r['target']) for r in xs)
    assert signature(current)==signature(prior),(current,prior)
    logger,lb=load(a.logger_baseline);logger_sites=inventory(logger,lb)
    exact_sites=lambda xs:sorted((r['function'],r['target'],r['offset']) for r in xs)
    # Sites in functions the logger does not have belong to the baseline line
    # (e.g. the merge16 worker); they must sit unchanged at the baseline offsets.
    logged={r['function'] for r in logger_sites}
    base_only=lambda xs:[r for r in xs if r['function'] not in logged]
    assert exact_sites([r for r in current if r['function'] in logged])==exact_sites(logger_sites)
    assert exact_sites(base_only(current))==exact_sites(base_only(prior))
    # Also reject a newly embedded absolute pointer, rather than only calls
    # assembled through movw/movt.
    literals=lambda image:{hex(t):image.count(struct.pack('<I',t)) for t in (0x101ecfb0,0x101ecfb1,0x1005f756,0x1005f757)}
    assert literals(b)==literals(ob) and (base_only(current) or literals(ob)==literals(lb))
    assert not any(r['function'] in closure for r in current)
    result=dict(passed=True,module_sha256=m['module_sha256'],baseline_sha256=old['module_sha256'],
        roots=roots,closure=closure,external_boundaries=[hex(x) for x in sorted(external)],
        sound_dispatch_callbacks=callbacks,legacy_sites=current,baseline_sites=prior,
        logger_baseline_sha256=logger['module_sha256'],logger_sites=logger_sites,literal_counts=literals(b),
        scope=__doc__,camera_access=False)
    out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(passed=True,functions=len(closure),legacy_sites=len(current))))

if __name__=='__main__':main()
