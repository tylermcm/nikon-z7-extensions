"""Actual C 3.80 capture entry/copy execution with supplied service boundaries (MIT).

The normal writer/ring audit supplies capture results. These cases instead execute
the entry itself, verifying that all five busy gates and AF ownership are retained.
This does not emulate physical capture, cache coherency or camera recovery.
"""
import re,struct
from pathlib import Path
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB

START,END=0x101ecfb0,0x101ed3de
CHECKS=(0x101edef6,0x10061202,0x10060e10,0x10062484,0x10060356)

def af_checks(run,half,check,tick,word,put,symbols):
    text=(Path(__file__).resolve().parents[1]/'z7-native-modules/plugins/precap_af_metadata.h').read_text()
    calls=[(int(a,16),int(b,16)) for a,b in re.findall(r'\{(0x[0-9a-f]+)u,(0x[0-9a-f]+)u\}',text)]
    calls=[x for x in calls if x[0]<END-START]
    def native():
        f=run(None);half(f);f.af_native=True
        f.af_stubs={target&~1:0 for off,target in calls}
        f.af_stubs[CHECKS[4]]=1
        f.af_stubs[0x101edfbc]=1
        return f
    f=native();before=bytes(f.u.mem_read(START,END-START))
    check('AF-copy-prepare-accepts-stock-ROM',f.call(f.base+symbols['z7_pcp_af_prepare'])==0)
    code=f.base+symbols['z7_pcp_af_code'];copy=bytes(f.u.mem_read(code,END-START))
    d=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    original_calls=[]
    for lo,hi in ((START,0x101ed130),(0x101ed136,0x101ed16a),(0x101ed172,0x101ed1e8),(0x101ed1fc,END)):
        for ins in d.disasm(before[lo-START:hi-START],lo):
            if ins.mnemonic in ('bl','blx'):
                original_calls.append((ins.address-START,int(ins.op_str[1:],16)|(ins.mnemonic=='bl')))
    check('AF-metadata-covers-every-native-call',calls==original_calls)
    rewritten=set()
    for n,(off,target) in enumerate(calls):
        ins=next(d.disasm(copy[off:off+4],code+off))
        stub=code+0x6d0+8*n
        expected=(f.base+symbols['z7_pcp_af_mask'])|1 if off==0x64 else target
        check('AF-relocated-call-%03x-preserves-target-and-state'%off,ins.mnemonic=='bl' and int(ins.op_str[1:],16)==stub and
              bytes(f.u.mem_read(stub,8))==struct.pack('<2I',0xf000f8df,expected))
        rewritten.update(range(off,off+4))
    check('AF-internal-code-tables-and-literals-unchanged',all(a==b for n,(a,b) in enumerate(zip(before,copy)) if n not in rewritten))
    check('AF-original-entry-unmodified',before==bytes(f.u.mem_read(START,END-START)))
    for offset in (0,0x64,0x180,0x42d,0x6c8):
        f=native();f.u.mem_write(START+offset,bytes([bytes(f.u.mem_read(START+offset,1))[0]^1]))
        check('AF-prepare-rejects-ROM-corruption-%03x'%offset,f.call(f.base+symbols['z7_pcp_af_prepare'])==1 and not word(f,'z7_pcp_af_prepared'))
    f=native();f.u.mem_write(START,b'\0');tick(f)
    check('AF-guard-failure-refuses-worker-capture-without-fallback',word(f,'z7_pcp_state')==1 and word(f,'z7_pcp_rearm_block')==1 and not word(f,'z7_pcp_af_owned'))
    # Exercise real original and copied entry control flow. All subordinate
    # services are supplied; only the entry/copy and compiled bypass execute.
    for gate in range(5):
        f=native();f.af_stubs[CHECKS[gate]]=0 if gate==4 else 1
        original=f.call(START,f.base+symbols['z7_pcp_request'],(f.base+symbols['z7_pcp_callback'])|1)
        put(f,'z7_pcp_state',2)
        result=f.call(f.base+symbols['z7_pcp_af_capture'])
        check('AF-busy-gate-%d-original-refuses'%gate,original==0x1c)
        check('AF-busy-gate-%d-copy-%s'%(gate,'allows-owned-mask' if gate==1 else 'still-refuses'),result==(0 if gate==1 else 0x1c))
        check('AF-ownership-cleared-after-gate-%d'%gate,word(f,'z7_pcp_af_owned')==0)
    f=native();put(f,'z7_pcp_state',2)
    check('AF-clear-entry-success-preserved',f.call(f.base+symbols['z7_pcp_af_capture'])==0)
    def menu(f):
        f.u.mem_write(0xa181f91c,struct.pack('<I',0xa3e0e000))
        f.u.mem_write(0xa3e0e000,struct.pack('<5I',4,1,1,0xa3e0e010,0xa1833548))
    for raw in (0,1,2,3,0x80000001):
        f=native();f.af_stubs[CHECKS[1]]=raw;put(f,'z7_pcp_state',2)
        check('AF-only-mask-one-is-bypassed-%08x'%raw,f.call(f.base+symbols['z7_pcp_af_capture'])==(0 if raw in (0,1) else 0x1c))
    for name,change in (
        ('not-owned',lambda f:put(f,'z7_pcp_af_owned',0)),
        ('Off',lambda f:put(f,'z7_pcp_window_index',0)),
        ('no-half',lambda f:half(f,False)),
        ('full-down',lambda f:f.u.mem_write(0xa1f90aa4,struct.pack('<I',0xc0000000))),
        ('movie',lambda f:f.u.mem_write(0xa201d510,struct.pack('<I',1))),
        ('playback',lambda f:f.u.mem_write(0xa18237c6,b'\x01')),
        ('menu',menu),
        ('silent-Off',lambda f:setattr(f,'silent',0)),
        ('foreign-release-slot',lambda f:f.u.mem_write(0xa238bb28,struct.pack('<I',1))),
        ('rearm-blocked',lambda f:put(f,'z7_pcp_rearm_block',1)),
        ('pixel',lambda f:put(f,'z7_pn_mode',1)),
        ('foreign-capture',lambda f:f.u.mem_write(0xa18b83c0,b'\x02')),
        ('no-ring',lambda f:put(f,'z7_pcp_slots',0)),
        ('idle',lambda f:put(f,'z7_pcp_state',1))):
        f=native();f.af_stubs[CHECKS[1]]=1;put(f,'z7_pcp_state',2);put(f,'z7_pcp_af_owned',1);change(f)
        check('AF-ownership-refuses-'+name,f.call(f.base+symbols['z7_pcp_af_mask'])==1)
    f=native();f.af_stubs[CHECKS[1]]=1;tick(f)
    check('AF-worker-start-runs-real-copy-and-records-five-checks',word(f,'z7_pcp_state')==2 and not f.fires)
    f.call(f.base+symbols['z7_pcp_save_log'])
    from decode_z7_precap_run import decode
    g=decode(f.sound_files['A:\\Z7PCAP.DAT'])['generations'][0]
    check('AF-v5-log-records-checks-raw-mask-and-admission',list(g['admission'].values())==[0,1,0,0,1] and g['af_raw']==1 and g['af_allowed']==1 and g['prepare']==0 and g['result']==0)
