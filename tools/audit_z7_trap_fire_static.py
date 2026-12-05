"""Compiled trap-fire call closure, with explicit native boundaries (MIT).

Addresses only; no firmware bytes. Alarm and still callback roots are included.
This does not expand firmware internals or prove a camera release deadline.
"""
import argparse,json
from pathlib import Path
from audit_z7_trap_dry_static import load
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from capstone.arm import ARM_OP_IMM,ARM_OP_REG,ARM_OP_MEM,ARM_REG_PC
import struct
md=Cs(CS_ARCH_ARM,CS_MODE_THUMB);md.detail=True
from prepare_flash_review import require_private_output
# The native clock stays in a callee-saved register across long input code.
# Use the entire enclosing function when resolving its local constant load.
def instructions(m,b,name):
    d=m['function_details'][name];lo=d['address']&~1;hi=lo+d['bytes'];todo=[lo];seen={};edges=[]
    while todo:
        pc=todo.pop();it_left=0
        while lo<=pc<hi and pc not in seen:
            i=next(md.disasm(b[pc:pc+4],pc,count=1),None);assert i,(name,hex(pc))
            seen[pc]=i;pc+=i.size
            conditional=it_left>0
            if it_left:it_left-=1
            if i.mnemonic.startswith('it'):it_left=len(i.mnemonic)-1
            if i.mnemonic in ('bx','bxns'):
                if not conditional:break
            if i.mnemonic.startswith('pop') and 'pc' in i.op_str and not conditional:break
            if i.mnemonic in ('tbb','tbh'):
                prior=sorted((x for x in seen.values() if x.address<i.address),key=lambda x:x.address)
                assert len(prior)>=2 and prior[-1].mnemonic=='bhi' and prior[-2].mnemonic=='cmp',(name,'unguarded table')
                cmp=prior[-2];assert cmp.operands[1].type==ARM_OP_IMM
                count=cmp.operands[1].imm+1;assert 0<count<=32
                mem=i.operands[0].mem
                assert mem.base==ARM_REG_PC and mem.index==cmp.operands[0].reg
                base=i.address+4;stride=1 if i.mnemonic=='tbb' else 2
                assert base+count*stride<=hi
                for k in range(count):
                    delta=int.from_bytes(b[base+k*stride:base+(k+1)*stride],'little')
                    target=base+2*delta;assert lo<=target<hi;todo.append(target)
                break
            if i.mnemonic.startswith('b') and i.operands and i.operands[-1].type==ARM_OP_IMM:
                target=i.operands[-1].imm&~1
                if i.mnemonic in ('bl','blx'):edges.append((i.address,target))
                elif i.mnemonic in ('b','b.w'):
                    if lo<=target<hi:todo.append(target)
                    else:edges.append((i.address,target))
                    if conditional:todo.append(pc)
                    break
                else:todo.append(target)
            if i.mnemonic in ('cbz','cbnz'):todo.append(i.operands[-1].imm&~1)
    # Every indirect call in this closure must have a literal or movw/movt
    # target built locally. No uncontrolled memory/function pointer is allowed.
    def resolve(reg,pc,depth=0):
        assert depth<8
        low=high=None;value=None
        for prev in sorted((x for x in seen.values() if lo<=x.address<pc),key=lambda x:x.address,reverse=True):
            if not prev.operands or prev.operands[0].type!=ARM_OP_REG or prev.operands[0].reg!=reg:continue
            if prev.mnemonic=='movt' and high is None:high=prev.operands[1].imm
            elif prev.mnemonic=='movw':low=prev.operands[1].imm;break
            elif prev.mnemonic in ('mov','mov.w') and len(prev.operands)==2 and prev.operands[1].type==ARM_OP_REG:
                value=resolve(prev.operands[1].reg,prev.address,depth+1);break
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

ALLOWED={0x1005f756,0x1017088c,0x101f50cc,0x101c3400,0x101c344c,0x101c345c,0x104065a4,
         0x1048b0e4,0x105006e4,0x10465020}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();m,b=load(a.module);names={v['address']&~1:n for n,v in m['function_details'].items()}
    roots=[n for n in m['function_details'] if n.startswith(('z7_tf_','z7_td_'))]
    todo=list(roots);closure={};native=set()
    while todo:
        n=todo.pop()
        if n in closure:continue
        ins,edges=instructions(m,b,n);closure[n]=[]
        for site,t in edges:
            assert t!=0x101ecfb0,(n,'SDK entry')
            closure[n].append(dict(site=hex(site),target=names.get(t,hex(t))))
            if t in names:todo.append(names[t])
            else:native.add(t)
    assert native<=ALLOWED,sorted(hex(x) for x in native-ALLOWED)
    def boundaries(root):
        pending=[root];visited=set();external=set()
        while pending:
            n=pending.pop()
            if n in visited:continue
            visited.add(n)
            for edge in closure[n]:
                t=edge['target']
                if t in closure:pending.append(t)
                else:external.add(int(t,16))
        return external
    assert boundaries('z7_tf_af')=={0x1017088c}
    af_ins,_=instructions(m,b,'z7_tf_af')
    assert not any(i.mnemonic.startswith(('ldrex','strex','clrex')) for i in af_ins.values())
    assert boundaries('z7_tf_alarm_callback')=={0x1017088c}
    assert 0x104065a4 not in boundaries('z7_tf_input')|boundaries('z7_tf_edge')
    # The module owns the only new native alarm function pointer.
    assert 'z7_tf_alarm_callback' in roots and 'z7_tf_still' in roots
    result=dict(passed=True,module_sha256=m['module_sha256'],roots=roots,closure=closure,
        native_boundaries=sorted(hex(x) for x in native),SDK_capture_reachable=False,
        callback_targets=['z7_tf_alarm_callback','z7_tf_still'],
        AF_boundaries=[hex(x) for x in sorted(boundaries('z7_tf_af'))],
        input_boundaries=[hex(x) for x in sorted(boundaries('z7_tf_input')|boundaries('z7_tf_edge'))],scope=__doc__)
    require_private_output(a.output).write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(passed=True,functions=len(closure),native_boundaries=len(native))))
if __name__=='__main__':main()
