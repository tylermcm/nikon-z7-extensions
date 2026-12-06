"""Compiled Nikon-style Z7 pixel controls, simulated capture and storage (MIT).

Native module load/init runs, then independent cases restore the same initialized
Unicorn RAM/CPU and supplied-services snapshot. Also cold-loads saved and corrupt
preference files. No physical camera, card, timing or recovery proof.
"""
import argparse
import copy
import hashlib
import json
import struct
import time
from pathlib import Path
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_PC
from audit_z7_pixel_menu import MenuUnit, CORNERS, LOG
from audit_z7_pixel_release import RELEASE, SW0, RSLOT
from audit_z7_vr_move import SLOT, BUSY, CENTRE, DELAY
from audit_z7_lcd_shutter_sound import WAV, PIXPREF
from audit_z7_lcd_grid_persistence import NEW, OBJECT, v3record
from audit_z7_settings_files import PATHS, NOT_FOUND
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output
from decode_z7_pixel_menu_log import decode


def preference(word,version=4):
    if version==4 and not word&0x7f0000:word|=5<<16|3<<20
    return struct.pack('<4I',0x4e50375a,version,word,(0x4e50375a^(version<<8)^word*0x9e3779b1)&0xffffffff)


HEAP,HEAP_SIZE=0xb4000000,0x400000
NEF_DIR='A:'+chr(92)+'DCIM'+chr(92)+'114NCZ_7'+chr(92)


class NikonUnit(MenuUnit):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.fire_times=[];self.off_after=None;self.input_forwarded=[]
        self.clock_offset=0;self.processing_ms=0;self.processing_per_frame=0
        self.folder_calls=[];self.folder_admission=1;self.folder_code=0x04390080
        self.properties[0x501]=0
        self.properties.update({0x136f:3,0x508:0,0x207:120,0xb08:120,0x205:48,0x204:72,0x20d:0,0x567:0,0x568:1,0x506:1,0x507:1})
        self.property_writes=[];self.exposures=[];self.reject_property=None;self.release_modes=[]
        self.metered_tv=96;self.metered_av=72
        self.effective_bias={}
        self.external_exposure=None;self.reject_property_value=None;self.j_after=None
        self.capture_latency_ms=0;self.remaining_capture_ms=0
        self.extra_prefixes=('A:'+chr(92)+'DCIM'+chr(92),'A:'+chr(92)+'PS_','A:'+chr(92)+'PSC_','A:'+chr(92)+'Z7PSM.DAT','A:'+chr(92)+'Z7CLR.DAT','A:'+chr(92)+'Z7PRE.DAT','A:'+chr(92)+'Z7PRC.DAT','A:'+chr(92)+'Z7PC','A:'+chr(92)+'PC_','A:'+chr(92)+'Z7AFB.DAT','A:'+chr(92)+'Z7WAF.DAT','A:'+chr(92)+'Z7FOP.')
        self.clr_native=[]   # (r0..r3) each time the stock upload worker 0x100D6130 is entered
        self.pre_native=[]   # (address, r0..r3) each time a stock still-image writer handler is entered
        self.tint_stubs=None;self.tint_calls=[]
        # The upload workers' task objects (0xA1D87FD0, 0xA1D8813C) live in RAM the base
        # fixture does not map; zero means "not the stock entry", so nothing installs by default.
        try:self.u.mem_read(0xa1d87ffc,4)
        except Exception:self.u.mem_map(0xa1d80000,0x10000)
        # Still-image writer slots (0xA2343618, 0xA23435E4) and writer state (0xA188D78C):
        # unmapped in the base fixture; zero again means "not the stock entry".
        for page in (0xa2340000,0xa1880000):
            try:self.u.mem_read(page+0xd700,4)
            except Exception:self.u.mem_map(page,0x10000)
        self.heap_next=HEAP;self.heap_live={};self.heap_peak=0
        self.measure=None   # (error, frames[4][7], plans[4][5]) supplied for pass 1
        self.reject_log=False;self.short_log=False;self.centre_noise=False;self.noise_reads=0;self.hold_noise=0;self.hold_reads=0;self.ok_after=None
        self.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
        self.u.mem_map(HEAP,HEAP_SIZE)
        self.u.mem_write(0xa1829b0c,struct.pack('<I',0x1030da57))
        self.u.mem_write(0xa238c140,struct.pack('<4I',*self.shutter_callbacks()))
        self.quality_writes=[];self.quality_reject=None;self.quality_partial=False
    def shutter_callbacks(self):
        # Derive the table from Nikon's own registration code (10060A38), not from a
        # hand-written list: run 8e1da6c8 froze because the list had full down and
        # half up swapped. Each literal is loaded right before "movs r0,#slot".
        table=[]
        for slot,(insn,literal) in enumerate(((0x10060a4c,0x10060cbc),(0x10060a7a,0x10060cc4),(0x10060a84,0x10060cc8),(0x10060a66,0x10060cc0))):
            assert struct.unpack('<H',bytes(self.u.mem_read(insn,2)))[0]==0x2000|slot,(slot,hex(insn))
            table.append(struct.unpack('<I',bytes(self.u.mem_read(literal,4)))[0])
        assert table==[0x10062a53,0x10062a37,0x10060a0d,0x100609d9],[hex(t) for t in table]
        return table
    def ok_press(self,address):
        # Physical OK (SW1 current 0xA1F90AB8, bit0) pressed once this many frames have fired.
        # 860b64f5 read SW0's previous-state word (0xA1F90AA8) instead.
        if self.ok_after is not None and address==DELAY and len(self.fires)>=self.ok_after:
            self.u.mem_write(0xa1f90ab8,struct.pack('<I',1))
    def telemetry(self):
        # Camera run 13e0ce7d: the centre hold read up to 19 units off on the tripod; 30 keeps centring unconfirmed past the tolerance.
        b=bytearray(super().telemetry())
        if self.centre_noise and self.read(self.base+self.symbols['z7_vm_stage'])==2 and b[0x22]==0x40 and self.target==[0,0,0]:
            self.noise_reads+=1
            struct.pack_into('<3h',b,0x24,*([30,-30,30] if self.noise_reads%2 else [-30,30,-30]))
        if self.hold_noise and b[0x22]==0x40:
            # Camera run 7a536ea7: held readings 13-19 units off target on the tripod.
            self.hold_reads+=1;d=self.hold_noise if self.hold_reads%2 else -self.hold_noise
            target=struct.unpack_from('<3h',b,0)
            struct.pack_into('<3h',b,0x24,*(v+d for v in target))
        return bytes(b)
    def nikon_half_pressed(self):
        # Nikon's view of S1 from the events the module let through (bit0 down, bit3 up).
        held=False
        for flags in self.input_forwarded:
            if flags&1:held=True
            if flags&8:held=False
        return held
    def hook(self,u,address,size,context):
        if getattr(self,'trk',None) and address in self.trk:
            self.trk[address](u);return
        if self.tint_stubs and address in self.tint_stubs:
            # Native calls the relocated worker B makes (state, reply, events):
            # answered here so the worker's own flow runs; the uploader records.
            self.tint_calls.append((address,)+tuple(u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)))
            self.ret(0);return
        if hasattr(self,'af_stubs') and address in self.af_stubs:
            self.ret(self.af_stubs[address]);return
        if getattr(self,'af_native',False) and address==RELEASE:
            return   # Execute the original entry, without the parent fixture's release stub.
        af_entry=hasattr(self,'symbols') and 'z7_pcp_af_code' in self.symbols and address==self.base+self.symbols['z7_pcp_af_code']
        if hasattr(self,'pcp') and (address==RELEASE or af_entry) and not getattr(self,'af_native',False):
            # Pre-capture burst request: record it, answer with the fixture's code.
            self.fires.append(dict(request=bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0),0x14)),callback=u.reg_read(UC_ARM_REG_R1)))
            self.ret(self.pcp['release_code']);return
        if hasattr(self,'pcp') and address in PCP_STUBS:
            name=PCP_STUBS[address];r0,r1=u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)
            self.pcp['calls'].append((name,r0,r1))
            if name in ('precheck','refresh'):self.ret(1);return
            if name=='object':self.ret(self.pcp['objects'].get(r0,0));return
            if name=='path':
                text=self.pcp['paths'].get(r0)
                if text is None:self.ret(0);return
                u.mem_write(0xa3e0f000,text.encode()+b'\0');self.ret(0xa3e0f000);return
            self.ret(0);return
        if address==0x1026f6ae and hasattr(self,'prc_parts'):
            # JPEG part getter: answer from the fixture's part list, in call order.
            r,part=self.prc_parts[len(self.prc_calls)%len(self.prc_parts)]
            self.prc_calls.append(tuple(u.reg_read(x) for x in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2)))
            u.mem_write(u.reg_read(UC_ARM_REG_R3),struct.pack('<3I',*part));self.ret(r);return
        if address in (0x100aae56,0x100ab0aa,0x101f5d3a):
            # Stock file/card dispatchers and pipeline notify: record the hand-over.
            self.pre_native.append((address,)+tuple(u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)))
            self.ret(0x5a5a);return
        if address in (0x100d6130,0x100d6024):
            # Stock upload workers: record the hand-over and return a marker.
            self.clr_native.append((address,)+tuple(u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)))
            self.ret(0x5a5a);return
        if self.measure is not None and self.sym and address==(self.base+self.symbols['z7_pmg_measure'])&~1:
            # Pass 1's correlation search is verified on the PC with the same source;
            # here it is supplied so pass 2 runs on real data in reasonable time.
            error,frames,plans=self.measure
            # Pass 1 fills the static z7_pmg_frames/z7_pmg_plans (the compiler may drop the
            # pointer arguments of this internal function).
            for k in range(4):
                u.mem_write(self.base+self.symbols['z7_pmg_frames']+28*k,struct.pack('<7I',*frames[k]))
                u.mem_write(self.base+self.symbols['z7_pmg_plans']+20*k,struct.pack('<4iI',*plans[k]))
            self.measure_calls=getattr(self,'measure_calls',0)+1
            self.ret(error);return
        if getattr(self,'pool',None) is not None and address in (0x100d85a8,0x100d85f2,0x100d8654):
            # Image pool 0x10: contiguous bump model. count = free // size (the 87 MB
            # block count can be pinned with pool['big']); lease returns a record
            # {owner, node} with node {address, capacity}; free gives it back.
            P=self.pool;r0,r1,r2=(u.reg_read(x) for x in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2))
            P['calls'].append((address,r0,r1,r2))
            if address==0x100d8654:
                if r0!=0x10 or not r1:self.ret(0);return
                if r1==PCP_POOL_BIG and P.get('big') is not None:self.ret(P['big']);return
                self.ret(P['free']//r1);return
            if address==0x100d85a8:
                if r1!=0x10 or not r2 or r2>P['free']:self.ret(0);return
                a=P['next'];P['next']+=r2;P['free']-=r2
                rec=P['rec'];P['rec']+=16
                u.mem_write(rec,struct.pack('<4I',r0,rec+8,a,r2));P['live'][rec]=(a,r2);self.ret(rec);return
            if r1==0x10 and r0 in P['live']:
                P['free']+=P['live'].pop(r0)[1]
                if not P['live']:P['next']=P['base'];P['free']=P['total']
            self.ret(1);return
        if address==0x1016fe38:      # native heap: simple bump allocator, 64-aligned
            n=(u.reg_read(UC_ARM_REG_R0)+63)&~63
            if self.heap_next+n>getattr(self,'heap_end',HEAP+HEAP_SIZE):self.ret(0);return
            p=self.heap_next;self.heap_next+=n;self.heap_live[p]=n
            self.heap_peak=max(self.heap_peak,sum(self.heap_live.values()));self.ret(p);return
        if address==0x1016fe4a:
            self.heap_live.pop(u.reg_read(UC_ARM_REG_R0),None)
            if not self.heap_live and hasattr(self,'heap_base'):self.heap_next=self.heap_base
            self.ret(0);return
        self.ok_press(address)
        pending_any=self.pending_frame if address==DELAY and self.sym else None
        pending=self.pending_frame if address==DELAY and self.sym and self.complete not in ('none','fail') else None
        previous_photos=self.r_('z7_vs_photos') if pending else 0
        suppress=False
        if pending_any and self.remaining_capture_ms:
            ms=u.reg_read(UC_ARM_REG_R0)
            self.remaining_capture_ms=max(0,self.remaining_capture_ms-ms)
            suppress=self.remaining_capture_ms>0
        if address==0x1027c0da and self.reject_log and self.cstring(u.reg_read(UC_ARM_REG_R0))==LOG:
            self.ret(0x80000001);return
        if address==0x1027c048 and self.short_log and self.sound_handles.get(u.reg_read(UC_ARM_REG_R0),[None])[0]==LOG:
            length=u.reg_read(UC_ARM_REG_R2)-1
            self.sound_files[LOG]=bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1),length))
            u.mem_write(u.reg_read(UC_ARM_REG_R3),struct.pack('<I',length));self.ret(0);return
        if address==0x1033de5c:
            # Camera run ede43437: the exposure mode follows the physical dial; the PTP
            # mode write (key 0) is refused unless it would not change anything.
            if u.reg_read(UC_ARM_REG_R0)==0 and u.reg_read(UC_ARM_REG_R1)!=self.properties[0x136f]:
                self.mode_write_refusals=getattr(self,'mode_write_refusals',0)+1;self.ret(0x2019);return
            self.ret(0x2001);return
        if address==0x103fe8d8:
            key=u.reg_read(UC_ARM_REG_R0)
            assert key in (0x1308,0x1303,0x1309),hex(key)
            if key==0x1309:value=self.properties[0xb08] if self.properties[0x508] else self.properties[0x207]
            else:value=(self.properties[0x204] if key==0x1308 else self.properties[0x205]) if self.properties[0x136f]==3 else (self.metered_tv if key==0x1308 else self.metered_av)
            value+=self.effective_bias.get(key,0)
            value=((value&0xffffffff)^0x80000000)-0x80000000   # Nikon stores negative Tv/Av as 32-bit two's complement
            u.mem_write(u.reg_read(UC_ARM_REG_R1),struct.pack('<ii',24,value));self.ret(0);return
        if address==0x104065b0 and u.reg_read(UC_ARM_REG_R0)==0x501:
            key=u.reg_read(UC_ARM_REG_R0);value=u.reg_read(UC_ARM_REG_R1)
            self.quality_writes.append(value)
            rejected=value==self.quality_reject
            if not rejected or self.quality_partial:self.properties[key]=value
            self.ret(0 if rejected else 1);return
        if address==0x104065b0 and u.reg_read(UC_ARM_REG_R0) in (1,0x508,0x207,0x205,0x20d,0x204,0x007,0x208,0x209,0x008,0x203,0x576,0x568,0x567,0x506,0x507):
            key=u.reg_read(UC_ARM_REG_R0);value=u.reg_read(UC_ARM_REG_R1)
            self.property_writes.append((key,value))
            if key==self.reject_property or (key,value)==self.reject_property_value:self.ret(0);return
            self.properties[key]=value
            if key==1:self.properties[0x136f]=value
            if key==0x208 and value!=4:self.properties[0x007]=0   # Nikon's 0x208 handler clears the self-timer
            self.ret(1);return
        if address==0x1005f756:
            self.input_forwarded.append(u.reg_read(UC_ARM_REG_R0));self.ret(0);return
        if address==0x101f50cc:
            u.mem_write(u.reg_read(UC_ARM_REG_R0),struct.pack('<2I',0,(self.clock_offset+sum(self.delays)+self.processing_ms)&0xffffffff));self.ret(0);return
        if address==0x10404c42:
            self.ret(1);return
        if address==0x104025ec:
            self.back_request=u.reg_read(UC_ARM_REG_R0);self.ret(0);return
        if address==0x1031fb12:self.ret(self.folder_admission);return
        if address==0x1031fa9c:
            self.folder_calls.append(dict(reset=u.reg_read(UC_ARM_REG_R0),moves=len([r for r in self.requests if r['opcode']==0xf1f1])))
            self.ret(self.folder_code);return
        if address==RELEASE:
            self.fire_times.append(sum(self.delays)+self.processing_ms);self.processing_ms+=self.processing_per_frame
            self.exposures.append(tuple(self.properties[k] for k in (0x136f,0x204,0x205,0x207,0x508)))
            self.release_modes.append((self.properties.get(0x007,0),self.properties.get(0x208,0)))
        if address==DELAY and self.sym and self.off_after and len(self.fires)>=self.off_after:
            for name,value in (('z7_pn_mode',0),('z7_pm_cancel',1),('z7_pm_requested',0)):
                u.mem_write(self.base+self.symbols[name],struct.pack('<I',value))
        if address==DELAY and self.external_exposure and self.fires:
            self.properties.update(self.external_exposure);self.external_exposure=None
        if address==DELAY and self.sym and self.j_after and len(self.fires)>=self.j_after:
            self.j_after=None;u.mem_write(self.base+self.symbols['z7_pm_cancel'],struct.pack('<I',1))
        saved_completion=self.complete
        if suppress:self.complete='none'
        super().hook(u,address,size,context)
        self.complete=saved_completion
        if address==RELEASE and u.reg_read(UC_ARM_REG_R0)==0:
            u.mem_write(RSLOT,struct.pack('<I',self.fires[-1]['callback']))
            self.remaining_capture_ms=self.capture_latency_ms
        if pending_any and self.pending_frame is None:u.mem_write(RSLOT,bytes(4))
        if pending and self.pending_frame is None:
            # Supply the native file notice, then execute the compiled still
            # wrapper/owned hook. Replace the legacy fixture's direct counter
            # increment; return via the original Delay caller (a void boundary).
            self.w('z7_vs_photos',previous_photos)
            # Native file key ((folder<<14)|number)<<5, as on the camera: 114/8678 is
            # A:\\DCIM\\114NCZ_7\\DSC_8678.NEF (low 5 bits are flags).
            u.mem_write(0xa18d8400,struct.pack('<I',((114<<14)|(8677+pending))<<5))
            for reg,value in ((UC_ARM_REG_R0,0x041e0002),(UC_ARM_REG_R1,0xa18d8400),(UC_ARM_REG_R2,0),(UC_ARM_REG_R3,0)):
                u.reg_write(reg,value)
            u.reg_write(UC_ARM_REG_PC,self.base+self.symbols['z7_ip_still'])


def snapshot(f):
    memory=[(lo,bytes(f.u.mem_read(lo,hi-lo+1))) for lo,hi,_ in f.u.mem_regions()]
    attrs={}
    for name,value in vars(f).items():
        if name=='u':continue
        try:attrs[name]=copy.deepcopy(value)
        except (TypeError,ValueError):pass
    context=f.u.context_save()
    def restore():
        for lo,data in memory:f.u.mem_write(lo,data)
        for name,value in attrs.items():setattr(f,name,copy.deepcopy(value))
        f.u.context_restore(context)
        return f
    return restore


CLR_PATH='A:'+chr(92)+'Z7CLR.DAT'
CLR_SLOTS,CLR_NATIVES=(0xa1d87ffc,0xa1d88168),(0x100d6131,0x100d6025)
CLR_HEADER,CLR_ENTRY,CLR_OTHER=1480,2044,44
CLR_FILE=CLR_HEADER+32*CLR_ENTRY


def clr_fixture(f,base=0xa3f00000):
    """A message, a 53-word ISP root and its matrix, 6 RGB and 12 CPXS tables in RAM."""
    try:f.u.mem_write(base,bytes(16))
    except Exception:f.u.mem_map(base,0x100000)
    msg,rootp,matrix,rgbv,cpxsv=base,base+0x100,base+0x400,base+0x500,base+0x600
    rgb=[base+0x1000+0x100*i for i in range(6)];cpxs=[base+0x2000+0x40*i for i in range(12)]
    words=[0x1000+i for i in range(53)];words[21]=matrix;words[25]=rgbv;words[26]=cpxsv;words[51]=0
    f.u.mem_write(rootp,struct.pack('<53I',*words))
    f.u.mem_write(matrix,bytes(range(176)))
    f.u.mem_write(rgbv,struct.pack('<6I',*rgb));f.u.mem_write(cpxsv,struct.pack('<12I',*cpxs)+bytes(40))
    for i,t in enumerate(rgb):f.u.mem_write(t,struct.pack('<66H',*[(32*j+i)&0xfff for j in range(66)]))
    for i,t in enumerate(cpxs):f.u.mem_write(t,struct.pack('<32h',*[i*100-j for j in range(32)]))
    def message(code,root=rootp):
        f.u.mem_write(msg,struct.pack('<8I',0x11,0x22,0x33,0x44,0x42170801+code,root,0x77,0x88))
        return msg
    return message,words,rgb,cpxs


def clr_entry_ok(e,words,rgb,cpxs,seq,code):
    s,ms,c,msg,rootp,flags=struct.unpack_from('<6I',e)
    m0=308;r0=m0+176;c0=r0+6*132
    return ((s,c,flags)==(seq,code,0x0fff3f01) and list(struct.unpack_from('<53I',e,24))==words and
            list(struct.unpack_from('<18I',e,236))==rgb+cpxs and e[m0:m0+176]==bytes(range(176)) and
            all(e[r0+132*i:r0+132*i+132]==struct.pack('<66H',*[(32*j+i)&0xfff for j in range(66)]) for i in range(6)) and
            all(e[c0+64*i:c0+64*i+64]==struct.pack('<32h',*[i*100-j for j in range(32)]) for i in range(12)))


def colour_log_checks(f,restore,check,tick,word,symbols):
    """Read-only colour-table logger v2: both upload workers, other messages, file."""
    hooks=[(f.base+symbols[n])|1 for n in ('z7_clr_hook_a','z7_clr_hook_b')]
    f=restore();f.u.mem_write(CLR_SLOTS[0],struct.pack('<I',0x10123457));f.u.mem_write(CLR_SLOTS[1],struct.pack('<I',CLR_NATIVES[1]));tick(f,2)
    check('colour-log-installs-each-worker-only-over-its-stock-entry',f.read(CLR_SLOTS[0])==0x10123457 and f.read(CLR_SLOTS[1])==hooks[1] and
          word(f,'z7_clr_installed')==2)
    f=restore()
    for slot,native in zip(CLR_SLOTS,CLR_NATIVES):f.u.mem_write(slot,struct.pack('<I',native))
    tick(f)
    check('colour-log-installs-both-upload-workers',[f.read(s) for s in CLR_SLOTS]==hooks and word(f,'z7_clr_installed')==3)
    if 'z7_clr_target_b' in symbols:
        # Tint builds continue worker B in a relocated copy (tint_checks); the
        # logger checks keep the stock hand-over they were written for.
        f.write(f.base+symbols['z7_clr_target_b'],CLR_NATIVES[1])
    message,words,rgb,cpxs=clr_fixture(f)
    ra=f.call(hooks[0],message(1),0x11,0x22,0x33);rb=f.call(hooks[1],message(0),0x44,0x55,0x66)
    check('colour-log-hands-every-argument-to-each-stock-worker-unchanged',
          ra==0x5a5a and rb==0x5a5a and f.clr_native==[(0x100d6130,message(1),0x11,0x22,0x33),(0x100d6024,message(0),0x44,0x55,0x66)])
    r=f.call(hooks[1],message(14),1,2,3);r2=f.call(hooks[0],message(1,root=0x40000000),4,5,6)
    check('colour-log-summarises-other-messages-and-bad-roots-and-passes-them-on',
          r==0x5a5a and r2==0x5a5a and len(f.clr_native)==4 and word(f,'z7_clr_others')==2)
    tick(f)
    check('colour-log-waits-for-quiet-before-writing',CLR_PATH not in f.sound_files)
    f.clock_offset+=4000;tick(f)
    data=f.sound_files.get(CLR_PATH,b'')
    head=struct.unpack_from('<18I',data) if len(data)>=CLR_HEADER else ()
    ok=len(data)==CLR_FILE and head[:4]==(0x4c43375a,2,CLR_ENTRY,CLR_OTHER) and head[4:8]==(1,1,1,1) and \
       head[8:14]==(0,2,0,1,0,1) and head[14:16]==(3,2)
    if ok:
        o0=struct.unpack_from('<11I',data,72);o1=struct.unpack_from('<11I',data,72+CLR_OTHER)
        ok=o0[0]==(1<<31) and o0[3:11]==(0x11,0x22,0x33,0x44,0x42170801+14,0xa3f00100,0x77,0x88) and o1[0]==1
        ok=ok and clr_entry_ok(data[CLR_HEADER:CLR_HEADER+CLR_ENTRY],words,rgb,cpxs,0,1) and \
           clr_entry_ok(data[CLR_HEADER+16*CLR_ENTRY:CLR_HEADER+17*CLR_ENTRY],words,rgb,cpxs,0,0)
    if not ok:
        print('CLR-DEBUG',len(data),head,flush=True)
    check('colour-log-file-holds-both-workers-tables-and-other-messages-byte-for-byte',ok)
    for i in range(30):f.call(hooks[0],message(i&1),0,0,0)
    f.clock_offset+=4000;tick(f)
    data=f.sound_files.get(CLR_PATH,b'')
    seqs=[struct.unpack_from('<I',data,CLR_HEADER+CLR_ENTRY*k)[0] for k in range(16)] if len(data)==CLR_FILE else []
    check('colour-log-keeps-first-four-and-latest-twelve-per-worker',sorted(seqs)==[0,1,2,3]+list(range(19,31)) and
          struct.unpack_from('<I',data,24)[0]==31)


TINT_SPAN,TINT_BYTES=0x100d6024,0x310
TINT_CALLS=((0x2c,0x100d56ec),(0x34,0x100d685e),(0x40,0x100d59c6),(0x54,0x100d5f22),(0x5a,0x100d685e),
            (0x62,0x100d685e),(0x72,0x10104d8c),(0x7c,0x10104d94),(0x94,0x100d59c6))
REPLY=0x10021000   # a code address only used as the message's reply callback here


def tint_fixture(f,capture=True,base=0xa3e00000):
    try:f.u.mem_write(base,bytes(16))
    except Exception:f.u.mem_map(base,0x100000)
    msg,rootp,matrix,rgbv,cpxsv=base,base+0x100,base+0x400,base+0x500,base+0x600
    rgb=[base+0x1000+0x100*i for i in range(6)]
    words=[0x2000+i for i in range(53)];words[21]=matrix;words[25]=rgbv;words[26]=cpxsv
    mat=bytearray(range(176));mat[0x3a]=0 if capture else 1
    f.u.mem_write(rootp,struct.pack('<53I',*words));f.u.mem_write(matrix,bytes(mat))
    ptrs=rgb if capture else [0,rgb[1],0,rgb[3],0,rgb[5]]
    f.u.mem_write(rgbv,struct.pack('<6I',*ptrs))
    tables=[]
    for i,t in enumerate(rgb):
        n=63 if i&1 else 66
        vals=[min(4095,32*(j+(64 if i&1 else 0))) if j<n else 0 for j in range(66)]
        tables.append(vals);f.u.mem_write(t,struct.pack('<66H',*vals))
    def message(code):
        f.u.mem_write(msg,struct.pack('<6I',0,0,0,REPLY|1,0x42170801+code,rootp))
        return msg
    return message,rootp,words,rgb,tables


def tint_expected(tables):
    out=[]
    for i,vals in enumerate(tables):
        n=63 if i&1 else 66;c=i>>1
        scale=lambda v:min(4095,(v*1126)>>10) if c==0 else min(4095,(v*901)>>10) if c==2 else v
        out.append([scale(v) if j<n else v for j,v in enumerate(vals)])
    return out


def tint_checks(f,restore,check,tick,word,symbols):
    """Photo tint test: relocated worker B, copied root, Nikon's tables untouched."""
    hook_b=(f.base+symbols['z7_clr_hook_b'])|1
    f=restore()
    for slot,native in zip(CLR_SLOTS,CLR_NATIVES):f.u.mem_write(slot,struct.pack('<I',native))
    tick(f)
    code=f.base+symbols['tint_code'];image=bytes(f.u.mem_read(code,TINT_BYTES));stock=bytes(f.u.mem_read(TINT_SPAN,TINT_BYTES))
    sites={o for o,_ in TINT_CALLS}
    same=all(image[i]==stock[i] for i in range(TINT_BYTES) if not any(o<=i<o+4 for o in sites))
    def bl_target(site):
        h1,h2=struct.unpack_from('<HH',image,site);s_=(h1>>10)&1;j1=(h2>>13)&1;j2=(h2>>11)&1
        off=(s_<<24)|((1^(j1^s_))<<23)|((1^(j2^s_))<<22)|((h1&0x3ff)<<12)|((h2&0x7ff)<<1)
        if s_:off-=1<<25
        stub=code+site+4+off
        return struct.unpack_from('<HHI',bytes(f.u.mem_read(stub,8)))
    upload=(f.base+symbols['z7_tint_upload'])|1
    stubs=[bl_target(o) for o,_ in TINT_CALLS]
    check('tint-relocates-worker-B-span-and-repoints-all-nine-calls',
          word(f,'z7_tint_prepared')==1 and f.read(CLR_SLOTS[1])==hook_b and word(f,'z7_clr_target_b')==code|1 and same and
          all(st[:2]==(0xf8df,0xf000) and st[2]==(upload if t==0x100d59c6 else t|1) for st,(_,t) in zip(stubs,TINT_CALLS)))
    f.tint_stubs={0x100d56ec,0x100d685e,0x100d5f22,0x10104d8c,0x10104d94,0x100d59c6,REPLY};f.tint_calls=[]
    message,rootp,words,rgb,tables=tint_fixture(f)
    before=[bytes(f.u.mem_read(t,132)) for t in rgb]+[bytes(f.u.mem_read(rootp,212))]
    f.call(hook_b,message(0),0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    # Code 0 finishes through Nikon's completion routine 0x100D5F22 with the message.
    ok=len(ups)==1 and ups[0][3:5]==(1,0) and ups[0][2]!=rootp and any(c[0]==0x100d5f22 and c[2]==message(0) for c in f.tint_calls)
    if ok:
        copy=list(struct.unpack('<53I',bytes(f.u.mem_read(ups[0][2],212))))
        ptrs=struct.unpack('<6I',bytes(f.u.mem_read(copy[25],24)))
        got=[list(struct.unpack('<66H',bytes(f.u.mem_read(p_,132)))) for p_ in ptrs]
        ok=all(copy[i]==words[i] for i in range(53) if i!=25) and got==tint_expected(tables)
    after=[bytes(f.u.mem_read(t,132)) for t in rgb]+[bytes(f.u.mem_read(rootp,212))]
    if not ok and 'z7_style_curve' not in symbols:
        print('TINT-DEBUG',[tuple(hex(x) for x in c) for c in f.tint_calls],'applied',word(f,'z7_tint_applied'),'passed',word(f,'z7_tint_passed'),'root',hex(rootp),flush=True)
        if ups and ups[0][2]!=rootp:
            copy=list(struct.unpack('<53I',bytes(f.u.mem_read(ups[0][2],212))))
            print('TINT-DEBUG words-diff',[i for i in range(53) if copy[i]!=words[i]],flush=True)
            ptrs=struct.unpack('<6I',bytes(f.u.mem_read(copy[25],24)))
            got=[list(struct.unpack('<66H',bytes(f.u.mem_read(p_,132)))) for p_ in ptrs];exp=tint_expected(tables)
            print('TINT-DEBUG tables',[(i,[j for j in range(66) if got[i][j]!=exp[i][j]][:5],got[i][:4],exp[i][:4]) for i in range(6)],flush=True)
    if 'z7_probe_delta' in symbols:
        probe_checks(f,check,word,symbols,hook_b);f.tint_stubs=None;return
    if 'z7_style_curve' in symbols:
        style_checks(f,check,word,symbols,hook_b);f.tint_stubs=None;return
    check('tint-photo-upload-gets-a-warm-copy-and-every-other-root-word-unchanged',ok)
    check('tint-never-writes-Nikon-tables-or-root',before==after)
    check('tint-logger-still-records-Nikon-root-for-the-photo',word(f,'z7_clr_events')==0 and f.read(f.base+symbols['z7_clr_events']+4)==1)
    f.tint_calls=[];message,rootp,words,rgb,tables=tint_fixture(f,capture=False);f.call(hook_b,message(0),0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    check('tint-leaves-live-view-layout-uploads-unchanged',len(ups)==1 and ups[0][2]==rootp)
    f.tint_calls=[];message,rootp,words,rgb,tables=tint_fixture(f);f.call(hook_b,message(1),0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    check('tint-second-upload-call-site-also-tints',len(ups)==1 and ups[0][2]!=rootp and word(f,'z7_tint_applied')==2)
    f.clock_offset+=100000;f.tint_calls=[];message,rootp,words,rgb,tables=tint_fixture(f);f.call(hook_b,message(0),0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    check('tint-stops-after-90-seconds-and-Nikon-root-goes-through',len(ups)==1 and ups[0][2]==rootp and word(f,'z7_tint_applied')==2)
    f.tint_stubs=None


STYLE_FIXTURES=Path(__file__).resolve().parents[1]/'.private/research/20261128-color-port/style-fixtures'


def style_root(f,native,base=0xa3d00000):
    """A photo root over real Z7 tables (camera run 2): 6 RGB, 12 CPXS, 22 CPXS pointers."""
    try:f.u.mem_write(base,bytes(16))
    except Exception:f.u.mem_map(base,0x100000)
    msg,rootp,matrix,rgbv,cpxsv=base,base+0x100,base+0x400,base+0x500,base+0x600
    rgb=[base+0x1000+0x100*i for i in range(6)];cpxs=[base+0x2000+0x40*i for i in range(12)]
    for i,t in enumerate(rgb):f.u.mem_write(t,native[132*i:132*i+132])
    for i,t in enumerate(cpxs):f.u.mem_write(t,native[792+64*i:792+64*i+64])
    tail=[0x1000*i for i in range(12,22)]
    words=[0x3000+i for i in range(53)];words[21]=matrix;words[25]=rgbv;words[26]=cpxsv
    mat=bytearray(176);mat[0x3a]=0
    f.u.mem_write(rootp,struct.pack('<53I',*words));f.u.mem_write(matrix,bytes(mat))
    f.u.mem_write(rgbv,struct.pack('<6I',*rgb));f.u.mem_write(cpxsv,struct.pack('<22I',*cpxs,*tail))
    f.u.mem_write(msg,struct.pack('<6I',0,0,0,REPLY|1,0x42170801,rootp))
    return msg,rootp,words,rgb,cpxs,tail


def style_checks(f,check,word,symbols,hook_b):
    """Style build: the camera code must equal z72_style_prepare on the PC, byte for byte."""
    for name in ('standard','dream'):
        native=(STYLE_FIXTURES/f'native-{name}.bin').read_bytes();expected=(STYLE_FIXTURES/f'expected-{name}.bin').read_bytes()
        assert len(native)==1560 and len(expected)==1564 and struct.unpack_from('<i',expected,1560)[0]==1
        f.tint_calls=[];msg,rootp,words,rgb,cpxs,tail=style_root(f,native)
        before=bytes(f.u.mem_read(0xa3d00100,0x2400))
        f.call(hook_b,msg,0,0,0)
        ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
        ok=len(ups)==1 and ups[0][2]!=rootp
        if ok:
            copy=list(struct.unpack('<53I',bytes(f.u.mem_read(ups[0][2],212))))
            rp=struct.unpack('<6I',bytes(f.u.mem_read(copy[25],24)));cp=struct.unpack('<22I',bytes(f.u.mem_read(copy[26],88)))
            got=b''.join(bytes(f.u.mem_read(x,132)) for x in rp)+b''.join(bytes(f.u.mem_read(x,64)) for x in cp[:12])
            ok=got==expected[:1560] and list(cp[12:])==tail and all(copy[i]==words[i] for i in range(53) if i not in (25,26))
        check(f'style-{name}-photo-tables-equal-z72_style_prepare-byte-for-byte',ok)
        check(f'style-{name}-never-writes-Nikon-tables',bytes(f.u.mem_read(0xa3d00100,0x2400))==before)
    # A colour table outside Nikon's range defers: Nikon's root goes through unchanged.
    native=bytearray((STYLE_FIXTURES/'native-standard.bin').read_bytes());struct.pack_into('<h',native,792+64*3+10,600)
    f.tint_calls=[];msg,rootp,words,rgb,cpxs,tail=style_root(f,bytes(native));f.call(hook_b,msg,0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    check('style-out-of-range-colour-table-passes-Nikon-root-through',len(ups)==1 and ups[0][2]==rootp)
    native=(STYLE_FIXTURES/'native-standard.bin').read_bytes()
    f.tint_calls=[];msg,rootp,words,rgb,cpxs,tail=style_root(f,native)
    f.u.mem_write(msg+16,struct.pack('<I',0x42170802));f.call(hook_b,msg,0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    check('style-second-upload-call-site-also-applies',len(ups)==1 and ups[0][2]!=rootp)
    f.clock_offset+=100000;f.tint_calls=[];msg,rootp,words,rgb,cpxs,tail=style_root(f,native);f.call(hook_b,msg,0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    check('style-stops-after-90-seconds-and-Nikon-root-goes-through',len(ups)==1 and ups[0][2]==rootp)


PROBE_SHOTS,PROBE_STEP,PROBE_WINDOW_MS=14,96,600000


def probe_delta(n,row):
    if 1<=n<=6:return PROBE_STEP if row==n-1 else 0
    if 7<=n<=12:return -PROBE_STEP if row==n-7 else 0
    return 0


def probe_expected(native,n):
    """Probe build: RGB tables copied unchanged; row n's paired CPXS delta, limited to [-512, 511]."""
    cp=[list(struct.unpack_from('<32h',native,792+64*i)) for i in range(12)]
    out=[]
    for i in range(12):
        a_,b_=cp[i&~1],cp[i|1];row=[]
        for node in range(32):
            lo=-512-min(a_[node],b_[node]);hi=511-max(a_[node],b_[node])
            d=max(lo,min(hi,probe_delta(n,i>>1)));row.append(cp[i][node]+d)
        out.append(struct.pack('<32h',*row))
    return native[:792]+b''.join(out)


def probe_checks(f,check,word,symbols,hook_b):
    """CPXS probe: each photo upload in the window gets its scheduled change, byte for byte."""
    applied=f.base+symbols['z7_tint_applied']
    for name in ('standard','dream'):
        native=(STYLE_FIXTURES/f'native-{name}.bin').read_bytes()
        f.u.mem_write(applied,struct.pack('<I',0));seq_ok=True;untouched=True
        for n in range(PROBE_SHOTS):
            f.tint_calls=[];msg,rootp,words,rgb,cpxs,tail=style_root(f,native)
            before=bytes(f.u.mem_read(0xa3d00100,0x2400))
            f.call(hook_b,msg,0,0,0)
            ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
            ok=len(ups)==1 and ups[0][2]!=rootp
            if ok:
                copy=list(struct.unpack('<53I',bytes(f.u.mem_read(ups[0][2],212))))
                rp=struct.unpack('<6I',bytes(f.u.mem_read(copy[25],24)));cp=struct.unpack('<22I',bytes(f.u.mem_read(copy[26],88)))
                got=b''.join(bytes(f.u.mem_read(x,132)) for x in rp)+b''.join(bytes(f.u.mem_read(x,64)) for x in cp[:12])
                ok=got==probe_expected(native,n) and list(cp[12:])==tail and all(copy[i]==words[i] for i in range(53) if i not in (25,26))
            seq_ok=seq_ok and ok and word(f,'z7_tint_applied')==n+1
            untouched=untouched and bytes(f.u.mem_read(0xa3d00100,0x2400))==before
        check(f'probe-{name}-fourteen-uploads-get-their-scheduled-colour-change-byte-for-byte',seq_ok)
        check(f'probe-{name}-never-writes-Nikon-tables',untouched)
        f.tint_calls=[];msg,rootp,words,rgb,cpxs,tail=style_root(f,native);f.call(hook_b,msg,0,0,0)
        ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
        check(f'probe-{name}-fifteenth-upload-passes-Nikon-root-through',len(ups)==1 and ups[0][2]==rootp and word(f,'z7_tint_applied')==PROBE_SHOTS)
    f.u.mem_write(applied,struct.pack('<I',0))
    native=bytearray((STYLE_FIXTURES/'native-standard.bin').read_bytes());struct.pack_into('<h',native,792+64*3+10,600)
    f.tint_calls=[];msg,rootp,words,rgb,cpxs,tail=style_root(f,bytes(native));f.call(hook_b,msg,0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    check('probe-out-of-range-colour-table-passes-Nikon-root-through',len(ups)==1 and ups[0][2]==rootp)
    native=(STYLE_FIXTURES/'native-standard.bin').read_bytes()
    f.tint_calls=[];msg,rootp,words,rgb,cpxs,tail=style_root(f,native)
    f.u.mem_write(msg+16,struct.pack('<I',0x42170802));f.call(hook_b,msg,0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    check('probe-second-upload-call-site-also-applies',len(ups)==1 and ups[0][2]!=rootp)
    f.u.mem_write(applied,struct.pack('<I',0))
    f.clock_offset+=PROBE_WINDOW_MS;f.tint_calls=[];msg,rootp,words,rgb,cpxs,tail=style_root(f,native);f.call(hook_b,msg,0,0,0)
    ups=[c for c in f.tint_calls if c[0]==0x100d59c6]
    check('probe-stops-after-10-minutes-and-Nikon-root-goes-through',len(ups)==1 and ups[0][2]==rootp and word(f,'z7_tint_applied')==0)


PRE_SLOTS=(0xa2343618,0xa23435e4,0xa188d798)
PRE_NATIVES=(0x100aae57,0x100ab0ab,0x101f5d3b)
PRE_STATE=0xa188d78c
PRE_PATH='A:'+chr(92)+'Z7PRE.DAT'
PRE_HEADER,PRE_EVENT,PRE_STORED=296,440,160
PRE_FILE=PRE_HEADER+PRE_STORED*PRE_EVENT


def pre_fixture(f,base=0xa3e00000):
    """File/card writer requests (card owner->context chain resolvable) and a notify argument in RAM."""
    try:f.u.mem_write(base,bytes(16))
    except Exception:f.u.mem_map(base,0x10000)
    for addr in PRE_SLOTS+(PRE_STATE,):
        try:f.u.mem_read(addr,4)
        except Exception:f.u.mem_map(addr&~0xffff,0x10000)
    req_file,req_card,arg,owner,context=base,base+0x400,base+0x800,base+0x1000,base+0x2000
    words={req_file:[0x1000+i for i in range(256)],req_card:[0x2000+i for i in range(128)],arg:[0x3000+i for i in range(96)],
           owner:[0x4000+i for i in range(256)]}
    words[req_card][3]=owner;words[owner][0x3a4//4]=context
    for p,w in words.items():f.u.mem_write(p,struct.pack('<%dI'%len(w),*w))
    f.u.mem_write(context,bytes(0x24a0));f.u.mem_write(context+0x249e,b'\x02')
    f.u.mem_write(PRE_STATE+0x18,struct.pack('<2I',req_card,req_file))
    fw,cw,ow=words[req_file],words[req_card],words[owner]
    expect={'file':(fw[:64]+fw[0x2a0//4:0x2a0//4+32],[fw[3],0,0,0,0,0,fw[0x2c0//4],fw[0x7c//4]]),
            'card':(cw[:96],[owner,context,2,ow[0x330//4],ow[0x340//4],ow[0x2c//4],0,cw[0x7c//4]]),
            'arg':(words[arg],[0]*8)}
    return req_file,req_card,arg,words,expect


def precap_checks(f,restore,check,tick,word,symbols):
    """Read-only pre-capture log v2: three writer hooks, arguments, request windows, derived fields, ring."""
    hooks=[(f.base+symbols[n])|1 for n in ('z7_pre_hook_file','z7_pre_hook_card','z7_pre_hook_notify')]
    f=restore();req_file,req_card,arg,words,expect=pre_fixture(f)
    f.u.mem_write(PRE_SLOTS[0],struct.pack('<I',0x10123457))
    for s,n in zip(PRE_SLOTS[1:],PRE_NATIVES[1:]):f.u.mem_write(s,struct.pack('<I',n))
    tick(f,2)
    check('precap-log-installs-each-hook-only-over-its-stock-entry',f.read(PRE_SLOTS[0])==0x10123457 and
          [f.read(s) for s in PRE_SLOTS[1:]]==hooks[1:] and word(f,'z7_pre_installed')==6)
    f=restore();req_file,req_card,arg,words,expect=pre_fixture(f)
    for s,n in zip(PRE_SLOTS,PRE_NATIVES):f.u.mem_write(s,struct.pack('<I',n))
    tick(f)
    check('precap-log-installs-all-three-writer-hooks',[f.read(s) for s in PRE_SLOTS]==hooks and word(f,'z7_pre_installed')==7)
    before={p:bytes(f.u.mem_read(p,4*len(w))) for p,w in words.items()};ctx=bytes(f.u.mem_read(0xa3e02000,0x24a0))
    state=bytes(f.u.mem_read(PRE_STATE,0x20))
    f.pre_native=[]
    r0=f.call(hooks[0],1,0x22,0x33,0x44);r1=f.call(hooks[1],3,0x55,0x66,0x77);r2=f.call(hooks[2],0x041a0002,arg,0x88,0x99)
    r3=f.call(hooks[2],0x041a0001,5,0,0)
    check('precap-log-hands-every-argument-to-each-stock-handler-unchanged',
          (r0,r1,r2,r3)==(0x5a5a,)*4 and f.pre_native==[(0x100aae56,1,0x22,0x33,0x44),(0x100ab0aa,3,0x55,0x66,0x77),
                                                       (0x101f5d3a,0x041a0002,arg,0x88,0x99),(0x101f5d3a,0x041a0001,5,0,0)])
    check('precap-log-never-writes-Nikon-requests-owners-or-writer-state',
          all(bytes(f.u.mem_read(p,len(b)))==b for p,b in before.items()) and bytes(f.u.mem_read(0xa3e02000,0x24a0))==ctx and
          bytes(f.u.mem_read(PRE_STATE,0x20))==state)
    tick(f)
    check('precap-log-waits-for-quiet-before-writing',PRE_PATH not in f.sound_files)
    f.clock_offset+=4000;tick(f)
    data=f.sound_files.get(PRE_PATH,b'')
    ok=len(data)==PRE_FILE
    if ok:
        h=struct.unpack_from('<10I',data)
        codes=struct.unpack_from('<64I',data,40)
        ok=h[:5]==(0x4552375a,2,PRE_EVENT,4,4) and h[5]==7 and h[7:10]==(1,1,2) and codes[:4]==(0x041a0002,1,0x041a0001,1)
        want=[(0,0,1,req_file,req_file)+expect['file'],(1,1,3,req_card,req_card)+expect['card'],
              (2,2,0x041a0002,arg,arg)+expect['arg'],(3,2,0x041a0001,5,0,[0]*96,[0]*8)]
        for k,(seq,kind,a0,a1,ptr,w,dv) in enumerate(want):
            e=struct.unpack_from('<110I',data,PRE_HEADER+k*PRE_EVENT)
            good=(e[0],e[2],e[3],e[4],e[5])==(seq,kind,a0,a1,ptr) and list(e[6:102])==w and list(e[102:110])==dv
            if not good:print('PRE-DEBUG',k,[hex(x) for x in e[:6]],[hex(x) for x in e[102:110]],[hex(x) for x in dv],flush=True)
            ok=ok and good
    check('precap-log-file-holds-each-call-request-windows-and-derived-fields-byte-for-byte',ok)
    for i in range(200):f.call(hooks[i%2],1,0,0,0)
    f.clock_offset+=4000;tick(f)
    data=f.sound_files.get(PRE_PATH,b'')
    seqs=[struct.unpack_from('<I',data,PRE_HEADER+PRE_EVENT*k)[0] for k in range(PRE_STORED)] if len(data)==PRE_FILE else []
    check('precap-log-keeps-first-32-and-latest-128-events',sorted(seqs)==list(range(32))+list(range(204-128,204)) and
          struct.unpack_from('<I',data,12)[0]==204)
PRC_PATH='A:'+chr(92)+'Z7PRC.DAT'
PRC_JPG=['A:'+chr(92)+'Z7PC%d.JPG'%i for i in (1,2,3)]
PRC_ENTRY=12*4+6*16


def prc_setup(f,heap_mb=50,foreign=0,kind_id=0x20,total_fix=0,outside=False):
    """Card request with one JPEG record; two parts in RAM; a big native heap."""
    req_file,req_card,arg,words,expect=pre_fixture(f)
    for s,n in zip(PRE_SLOTS,PRE_NATIVES):f.u.mem_write(s,struct.pack('<I',n))
    big=0xb8000000
    try:f.u.mem_read(big,4)
    except Exception:f.u.mem_map(big,0x4000000)
    f.heap_next=f.heap_base=big;f.heap_end=big+heap_mb*0x100000;f.heap_live={}
    src=0xa3d00000
    try:f.u.mem_read(src,4)
    except Exception:f.u.mem_map(src,0x80000)
    part_a=b'\xff\xd8'+bytes((i*7+3)&0xff for i in range(0x20000-2));part_b=bytes((i*13+1)&0xff for i in range(0x8000))
    f.u.mem_write(src,part_a);f.u.mem_write(src+0x40000,part_b)
    total=len(part_a)+len(part_b)+0x40+total_fix
    record=req_card+0x90+0x20
    f.u.mem_write(req_card+0x7c,struct.pack('<I',1))
    f.u.mem_write(record,struct.pack('<I',kind_id));f.u.mem_write(record+0x18,struct.pack('<2I',total,0));f.u.mem_write(record+0x34,struct.pack('<I',foreign))
    f.prc_parts=[(1,(0,0,0)),(0,(0x10000000 if outside else src,len(part_a),0)),(1,(0,0,0)),(0,(src+0x40000,len(part_b)+0x40,0x40)),(1,(0,0,0)),(1,(0,0,0))]
    f.prc_calls=[]
    return req_card,record,part_a+part_b+bytes(0x40),src


def precap_copy_checks(f,restore,check,tick,word,symbols):
    """Pre-capture step 2: shadow copy of the first three JPEG card jobs."""
    hooks=[(f.base+symbols[n])|1 for n in ('z7_pre_hook_file','z7_pre_hook_card','z7_pre_hook_notify')]
    f=restore();req,record,jpeg,src=prc_setup(f);tick(f,2)
    check('copy-allocates-three-16MB-buffers-after-the-card-hook-is-in',
          word(f,'z7_prc_capacity')==16<<20 and word(f,'z7_prc_ready')==1 and len(f.heap_live)==3)
    nikon=bytes(f.u.mem_read(req,0x200));source=bytes(f.u.mem_read(src,0x50000))
    f.pre_native=[];r=f.call(hooks[1],1,0x55,0x66,0x77)
    check('copy-runs-before-Nikon-card-writer-and-hands-its-arguments-on-unchanged',
          r==0x5a5a and f.pre_native==[(0x100ab0aa,1,0x55,0x66,0x77)] and word(f,'z7_prc_copies')==1 and len(f.prc_calls)==6)
    check('copy-never-writes-Nikon-request-record-or-JPEG',
          bytes(f.u.mem_read(req,0x200))==nikon and bytes(f.u.mem_read(src,0x50000))==source)
    tick(f)
    check('copy-files-wait-for-the-writers-to-go-quiet',PRC_JPG[0] not in f.sound_files)
    f.clock_offset+=4000;tick(f)
    got=f.sound_files.get(PRC_JPG[0],b'');dat=f.sound_files.get(PRC_PATH,b'')
    ok=got==jpeg and len(dat)==28+3*PRC_ENTRY
    if ok:
        h=struct.unpack_from('<7I',dat);e=struct.unpack_from('<12I',dat,28)
        ok=h[:2]==(0x4352375a,1) and h[2]==PRC_ENTRY and h[3]==16<<20 and h[5]==1 and \
           (e[2],e[3],e[4],e[5],e[6],e[8],e[9],e[10],e[11])==(req,1,0x20,0,len(jpeg),0,2,len(jpeg),1)
    check('copy-writes-the-exact-JPEG-and-its-record',ok)
    for _ in range(4):f.call(hooks[1],1,0,0,0)
    check('copy-stops-after-three-jobs',word(f,'z7_prc_copies')==3)
    f.clock_offset+=4000;tick(f)
    check('copy-frees-Nikon-heap-after-saving-three',all(p in f.sound_files for p in PRC_JPG) and not f.heap_live and word(f,'z7_prc_freed')==1)
    f.pre_native=[];f.call(hooks[1],1,0,0,0)
    check('after-release-the-card-hook-only-logs-and-passes-on',f.pre_native==[(0x100ab0aa,1,0,0,0)] and word(f,'z7_prc_copies')==3)
    for name,kw,reason in (('non-JPEG-kind',dict(kind_id=0x21),4),('foreign-CPU-record',dict(foreign=2),5),
                           ('part-outside-RAM',dict(outside=True),7),('sizes-that-do-not-add-up',dict(total_fix=4),8)):
        f=restore();req,record,jpeg,src=prc_setup(f,**kw);tick(f,2);f.call(hooks[1],1,0,0,0)
        e=struct.unpack_from('<12I',bytes(f.u.mem_read(f.base+symbols['z7_prc']+28,48)))
        f.clock_offset+=4000;tick(f)
        check('copy-skips-%s'%name,e[8]==reason and PRC_JPG[0] not in f.sound_files)
    f=restore();prc_setup(f,heap_mb=26);tick(f,2)
    check('copy-falls-back-to-8MB-buffers',word(f,'z7_prc_capacity')==8<<20 and len(f.heap_live)==3)
    f.clock_offset+=600000;tick(f)
    check('copy-frees-the-buffers-after-ten-minutes-without-a-JPEG',not f.heap_live and word(f,'z7_prc_freed')==1)



PCP_LOG='A:'+chr(92)+'Z7PCAP.DAT'
PCP_DCIM='A:'+chr(92)+'DCIM'+chr(92)+'114NCZ_7'+chr(92)
PCP_REQUEST=bytes([0,0,0,0])+struct.pack('<4I',0,1,0,8)
PCP_LOCK,PCP_EVENT,PCP_CAPTURE=0xa2343644,0xa234362c,0xa18b83c0
PCP_STUBS={0x101c345c:'enter',0x101c344c:'leave',0x10170be8:'event',0x100aafe0:'writer',0x100aae78:'aux',
           0x103f7dee:'precheck',0x102d8918:'precheck-miss',0x10129154:'lease',0x101ed3de:'stop',
           0x103f7d6c:'object',0x103f80ce:'path',0x103f7a4c:'object-release',
           0x1031dcd4:'rollback',0x103f815a:'invalidate',0x1035fe92:'refresh'}
PCP_GEN,PCP_FRAME=16*4,8*4
PCP_HEAD=15*4
PCP_SIZE=PCP_HEAD+16*16*4+64*8*4+48
PCP_POOL_SIZE=PCP_SIZE+16          # version 4 (image pool build): pool record appended
PCP_POOL_BIG=0x56ac000
PCP_POOL_BASE,PCP_POOL_RECORDS=0xc8000000,0xa3f00000


def pcp_id(n,kind=0):return (((114<<14)|n)<<5)|kind


def pcp_setup(f,heap_mb=160,silent=1,pool_mb=300,big87=None):
    """Pre-capture fixture: writer slots stock (hooks install), a card request whose
    owner/context/lease chain resolves, two JPEG parts in RAM and a big native heap."""
    req_file,req_card,arg,words,expect=pre_fixture(f)
    for s,n in zip(PRE_SLOTS,PRE_NATIVES):f.u.mem_write(s,struct.pack('<I',n))
    for page in (0xa18b0000,0xa1820000,0xa2010000):
        try:f.u.mem_read(page,4)
        except Exception:f.u.mem_map(page,0x10000)
    f.u.mem_write(PCP_CAPTURE,b'\0');f.u.mem_write(0xa201d510,bytes(4));f.u.mem_write(0xa18237c6,b'\0')
    f.u.mem_write(RSLOT,bytes(4));f.u.mem_write(SW0,bytes(4))
    big=0xb8000000
    try:f.u.mem_read(big,4)
    except Exception:f.u.mem_map(big,0xa000000)
    f.heap_next=f.heap_base=big;f.heap_end=big+heap_mb*0x100000;f.heap_live={}
    src=0xa3d00000
    try:f.u.mem_read(src,4)
    except Exception:f.u.mem_map(src,0x80000)
    f.silent=silent
    for page,size in ((PCP_POOL_BASE,0x14000000),(PCP_POOL_RECORDS,0x10000),(0xa1f10000,0x10000)):
        try:f.u.mem_read(page,4)
        except Exception:f.u.mem_map(page,size)
    total=pool_mb*0x100000
    f.u.mem_write(0xa1f1d98c+0x10*0x68,struct.pack('<4I',0x20000000,PCP_POOL_BASE,total,0x34c800))
    f.pool=dict(base=PCP_POOL_BASE,next=PCP_POOL_BASE,total=total,free=total,rec=PCP_POOL_RECORDS,live={},calls=[],big=big87)
    f.pcp=dict(calls=[],release_code=0,objects={},paths={},kind={})
    if 'z7_pcp_af_code' in f.symbols or 'z7_pcp_half_owned' in f.symbols:
        # Ordinary ring/writer cases supply admission reads as well as capture.
        # af_checks replaces these boundaries and executes both entry bodies.
        f.af_stubs={0x101edef6:0,0x10061202:0,0x10060e10:0,0x10062484:0,0x10060356:1}
        f.af_native=False
    owner=struct.unpack('<I',bytes(f.u.mem_read(req_card+0xc,4)))[0]
    context=struct.unpack('<I',bytes(f.u.mem_read(owner+0x3a4,4)))[0]
    f.u.mem_write(context+0x249e,b'\0');f.u.mem_write(context+0xa3,b'\0')
    f.u.mem_write(owner+0x330,struct.pack('<2I',0x330330,0x7777))
    f.u.mem_write(PRE_STATE+0xc,struct.pack('<I',0x101f5d3b));f.u.mem_write(PRE_STATE+0x20,struct.pack('<I',0x2020))
    f.u.mem_write(PRE_STATE,b'\0\0')
    f.pcp_req,f.pcp_owner,f.pcp_src=req_card,owner,src
    return req_card


PCP_CAMERA_RECORD=False   # set for the owned build (camera-verified record layout)
def pcp_job(f,n,kind=0,count=1,outside=False,seed=1,odd=False):
    """Load one card job (request count, record n=count) with a JPEG of two parts.
    odd: first part 0x17FF bytes from an address 1 past a word, so neither part
    shares the ring slot's word alignment (byte copy path)."""
    req=f.pcp_req
    a_at=f.pcp_src+(1 if odd else 0)
    part_a=b'\xff\xd8'+bytes((i*seed+3)&0xff for i in range((0x17ff if odd else 0x1800)-2));part_b=bytes((i*13+seed)&0xff for i in range(0x800))
    f.u.mem_write(a_at,part_a);f.u.mem_write(f.pcp_src+0x40000,part_b)
    total=len(part_a)+len(part_b)+0x40
    f.u.mem_write(req+4,bytes(4));f.u.mem_write(req+0x78,bytes(4))
    f.u.mem_write(req+0x7c,struct.pack('<I',count))
    record=req+0x90*count+0x20
    f.u.mem_write(record,struct.pack('<I',pcp_id(n,kind)))
    if PCP_CAMERA_RECORD:
        # Card record as logged on the camera (Dec 3, Z7PRE.DAT): size +0x10, +0x14 zero,
        # other words at +0x18/+0x1C/+0x34 that are not the size.
        f.u.mem_write(record+0x10,struct.pack('<4I',total,0,0x81fe,0x3d9fa));f.u.mem_write(record+0x34,struct.pack('<I',0xffffffff))
    else:
        f.u.mem_write(record+0x18,struct.pack('<2I',total,0));f.u.mem_write(record+0x34,struct.pack('<I',0))
    f.u.mem_write(record-0x30+0x8c,b'\x55')
    f.u.mem_write(f.pcp_owner+0x330+4*count,struct.pack('<I',0x7777))
    f.prc_parts=[(1,(0,0,0)),(0,(0x10000000 if outside else a_at,len(part_a),0)),(1,(0,0,0)),(0,(f.pcp_src+0x40000,len(part_b)+0x40,0x40)),(1,(0,0,0)),(1,(0,0,0))]
    f.prc_calls=[]
    return part_a+part_b+bytes(0x40)


def precap_v1_checks(f,restore,check,tick,word,symbols,labels,press,put):
    """JPEG pre-capture v1: menu, ring memory, burst start/stop, hold-back, window save, log."""
    hooks=[(f.base+symbols[n])|1 for n in ('z7_pre_hook_file','z7_pre_hook_card','z7_pre_hook_notify')]
    dispatch=f.base+symbols['z7_pn_input_dispatch']
    def calls(f):return [c[0] for c in f.pcp['calls']]
    def enable(f,index=1):
        put(f,'z7_settings_view',5)
        for _ in range(index):press(f,3)
    POOL='z7_pcp_pool_base' in symbols   # ring memory from Nikon's image pool 0x10
    OWNED='z7_pcp_half_owned' in symbols
    global PCP_CAMERA_RECORD;PCP_CAMERA_RECORD=OWNED
    RING=5 if OWNED else 8   # owned build: 5 x 16 MB ring
    VERSION=9 if OWNED else 5 if 'z7_pcp_af_code' in symbols else 4 if POOL else 3
    PCP_GEN=96 if VERSION>=5 else 64
    request=bytes([0,0,2,0])+PCP_REQUEST[4:] if OWNED else PCP_REQUEST
    def lease(f):
        # Owned build (log v8): enabling only probes the pool and returns it; each
        # burst leases its own ring at the press. Lease it here so the ring checks
        # below apply; per-burst leasing is audited in audit_z7_capture_admission.py.
        if OWNED and not word(f,'z7_pcp_error') and word(f,'z7_pcp_state')==1 and not f.pool['live']:
            f.call(f.base+symbols['z7_pcp_alloc'])
        return f
    def run(f,heap_mb=160,silent=1,index=1,pool_mb=300,big=None):
        f=restore();pcp_setup(f,heap_mb,silent,pool_mb,big);tick(f);enable(f,index);tick(f);return lease(f)
    def ring(f):return f.pool['live'] if POOL else f.heap_live
    LOG_SIZE=(PCP_POOL_SIZE if POOL else PCP_SIZE)+16*(PCP_GEN-64)+(16+16+16*32+16*64 if OWNED else 0)   # v9: input counters, hook counters, 16 half-callback records, 16 burst records
    def half(f,on=True):
        f.u.mem_write(SW0,struct.pack('<I',0x80000000 if on else 0))
        if OWNED:f.call(dispatch,1 if on else 8)
    def card(f):f.pcp['calls']=[];f.pre_native=[];f.call(hooks[1],1,0,0,0)

    f=restore();pcp_setup(f);tick(f,2)
    check('precap-off-by-default-no-memory-and-card-jobs-go-to-Nikon',word(f,'z7_pcp_window_index')==0 and not ring(f) and
          word(f,'z7_pcp_state')==0 and [f.read(s) for s in PRE_SLOTS]==hooks)
    jpeg=pcp_job(f,101);card(f)
    check('precap-off-card-hook-calls-the-stock-dispatcher-unchanged',f.pre_native==[(0x100ab0aa,1,0,0,0)] and not f.pcp['calls'] and word(f,'z7_pcp_held')==0)
    put(f,'z7_settings_view',5);lab=labels(f)
    tail=['Version','AF-area buttons','Back'] if 'z7_ab_state' in symbols else ['Version','Focus' if 'z7_trk_step' in symbols else 'Wide-area L size','Back'] if 'z7_waf_choice' in symbols else ['Version','Back']
    check('extras-page-shows-JPEG-pre-capture-row-Off',lab.get(234)=='JPEG pre-capture' and lab.get(241)=='Off' and
          (lab.get(235)=='Back' or [lab.get(235+i) for i in range(len(tail))]==tail))
    press(f,3);lab=labels(f)
    check('menu-row-cycles-to-0.3',word(f,'z7_pcp_window_index')==1 and lab.get(241)=='0.3')
    seen=[lab.get(241)]
    for _ in range(4):press(f,3);seen.append(labels(f).get(241))
    check('menu-row-cycles-through-all-windows-back-to-Off',word(f,'z7_pcp_window_index')==0 and seen==['0.3','0.5','0.7','1.0','Off'])
    shown=set(seen)
    for error in (1,3):
        put(f,'z7_pcp_window_index',2);put(f,'z7_pcp_error',error);shown.add(labels(f).get(241))
    put(f,'z7_pcp_error',0);put(f,'z7_pcp_window_index',0)
    check('every-value-the-row-can-show-is-one-of-the-measured-values-that-fit',shown=={'Off','0.3','0.5','0.7','1.0','Mem!','JPG!'} and all(len(x)<=4 for x in shown))

    if POOL:
        f=run(f)
        leases=[c for c in f.pool['calls'] if c[0]==0x100d85a8]
        check('enabling-leases-eight-16MB-blocks-from-image-pool-0x10',word(f,'z7_pcp_slots')==RING and len(f.pool['live'])==RING and
              all(n==16<<20 for a,n in f.pool['live'].values()) and word(f,'z7_pcp_state')==1 and
              all(c[2]==0x10 and c[3]==16<<20 for c in leases) and
              sorted(x for x in struct.unpack('<8I',bytes(f.u.mem_read(f.base+symbols['z7_pcp_buf'],32))) if x)==sorted(a for a,n in f.pool['live'].values()))
        f=run(f,pool_mb=96,big=0)
        check('the-ring-leaves-three-blocks-of-its-slot-size-free',word(f,'z7_pcp_slots')==3 and f.pool['free']//(16<<20)==3)
        f=run(f,pool_mb=200)
        check('the-ring-never-takes-Nikons-last-free-87MB-block',word(f,'z7_pcp_slots')==min(7,RING) and f.pool['free']>=PCP_POOL_BIG and len(f.pool['live'])==min(7,RING))
        f=run(f,pool_mb=40,big=0)
        check('a-pool-too-small-for-16MB-slots-falls-back-to-smaller-slots',word(f,'z7_pcp_slots')==3 and word(f,'z7_pcp_slot_bytes')==6<<20 and
              len(f.pool['live'])==3)
        f=run(f,pool_mb=20,big=0)
        data=f.sound_files.get(PCP_LOG,b'')
        o=PCP_HEAD+16*PCP_GEN+64*PCP_FRAME
        probe=list(struct.unpack_from('<10I',data,o)) if len(data)==LOG_SIZE else []
        tail=list(struct.unpack_from('<4I',data,o+48)) if len(data)==LOG_SIZE else []
        check('too-little-pool-shows-Mem!-returns-everything-and-logs-the-pool-probe',word(f,'z7_pcp_slots')==0 and not f.pool['live'] and
              word(f,'z7_pcp_error')==1 and (put(f,'z7_settings_view',5) or labels(f).get(241)=='Mem!') and
              probe==[16,0,12,0,8,0,6,0,4,2] and tail==[1,0,0,PCP_POOL_BASE] and data[4:8]==struct.pack('<I',VERSION))
        f.pool.update(total=300<<20,free=300<<20,big=None);f.u.mem_write(0xa1f1d98c+0x10*0x68+8,struct.pack('<I',300<<20));press(f,3);tick(f);lease(f)
        check('choosing-the-next-value-after-Mem!-tries-again',word(f,'z7_pcp_window_index')==2 and word(f,'z7_pcp_error')==0 and
              word(f,'z7_pcp_slots')==RING and labels(f).get(241)=='0.5')
        f=restore();pcp_setup(f);f.u.mem_write(0x100d85a8,b'\0\0\0\0');tick(f);enable(f);tick(f)
        check('no-lease-unless-Nikons-pool-code-words-match',not [c for c in f.pool['calls'] if c[0]==0x100d85a8] and word(f,'z7_pcp_error')==1)
        f=restore();pcp_setup(f);f.u.mem_write(0xa1f1d98c+0x10*0x68+8,bytes(4));tick(f);enable(f);tick(f)
        check('no-lease-without-a-pool-address-range',not f.pool['live'] and word(f,'z7_pcp_error')==1)
    else:
        f=run(f)
        check('enabling-allocates-eight-16MB-slots-and-keeps-headroom',word(f,'z7_pcp_slots')==8 and len(f.heap_live)==8 and
              all(v>=16<<20 for v in f.heap_live.values()) and word(f,'z7_pcp_state')==1)
        f=run(f,heap_mb=100)
        check('smaller-heap-takes-fewer-slots-and-leaves-one-free',word(f,'z7_pcp_slots')==5 and len(f.heap_live)==5)
        f=run(f,heap_mb=40)
        check('a-heap-too-small-for-16MB-slots-falls-back-to-three-8MB-slots',word(f,'z7_pcp_slots')==3 and len(f.heap_live)==3 and
              word(f,'z7_pcp_slot_bytes')==8<<20 and all(v<(9<<20) for v in f.heap_live.values()) and word(f,'z7_pcp_state')==1)
        f=run(f,heap_mb=14)
        data=f.sound_files.get(PCP_LOG,b'')
        probe=list(struct.unpack_from('<10I',data,PCP_HEAD+16*PCP_GEN+64*PCP_FRAME)) if len(data)==PCP_SIZE else []
        check('too-little-heap-shows-Mem!-frees-everything-and-logs-the-heap-probe',word(f,'z7_pcp_slots')==0 and not f.heap_live and
              word(f,'z7_pcp_error')==1 and (put(f,'z7_settings_view',5) or labels(f).get(241)=='Mem!') and
              probe==[16,0,12,1,8,1,6,2,4,3])

    f=run(f);tick(f,2)
    check('no-burst-without-a-half-press',not f.fires and word(f,'z7_pcp_state')==1)
    f=run(f,silent=0);half(f);tick(f,2)
    check('no-burst-without-silent-photography',not f.fires and word(f,'z7_pcp_state')==1)
    f=run(f);put(f,'z7_pn_mode',1);half(f);tick(f,2)
    check('no-burst-while-pixel-shift-is-on',not f.fires and word(f,'z7_pcp_state')==1)
    f=run(f);f.u.mem_write(PCP_CAPTURE,b'\x02');half(f);tick(f,2)
    check('no-burst-while-Nikon-is-already-capturing',not f.fires)
    f=run(f);half(f);tick(f)
    check('half-press-starts-one-continuous-burst-with-the-module-callback',len(f.fires)==1 and f.fires[0]['request']==request and
          f.fires[0]['callback']==(f.base+symbols['z7_pcp_callback'])|1 and word(f,'z7_pcp_state')==2)
    tick(f,3);check('burst-is-requested-once-per-half-press',len(f.fires)==1)

    # Held job: the stock writer path with the export replaced by the copy.
    req=f.pcp_req;src_before=None
    jpeg=pcp_job(f,101);src=bytes(f.u.mem_read(f.pcp_src,0x48000));card(f)
    entry=req+0x90-0x10
    seq=calls(f)
    check('held-job-follows-the-stock-writer-order-without-the-writer',
          seq==['enter','precheck','lease','aux','leave','event'] and [x[:3] for x in f.pre_native]==[(0x101f5d3a,0x041a0002,0)] and
          f.pcp['calls'][0][1]==PCP_LOCK and f.pcp['calls'][2][1:3]==(0x7777,0xe) and f.pcp['calls'][3][1]==req and
          f.pcp['calls'][4][1:3]==(PCP_LOCK,0x32) and f.pcp['calls'][5][1:3]==(PCP_EVENT,1))
    check('held-job-is-answered-like-the-writer-result-0-lease-released-count-0-flags-2',
          bytes(f.u.mem_read(entry+0x8c,1))==b'\0' and f.read(f.pcp_owner+0x334)==0 and f.read(req+0x7c)==0 and f.read(req+0x78)==2)
    slot0=struct.unpack('<I',bytes(f.u.mem_read(f.base+symbols['z7_pcp_buf'],4)))[0]
    check('held-job-ring-slot-holds-the-exact-JPEG-and-Nikons-memory-is-unchanged',
          bytes(f.u.mem_read(slot0,len(jpeg)))==jpeg and bytes(f.u.mem_read(f.pcp_src,0x48000))==src and word(f,'z7_pcp_held')==1)
    odd=pcp_job(f,110,odd=True,seed=7);card(f)
    slot1=struct.unpack('<I',bytes(f.u.mem_read(f.base+symbols['z7_pcp_buf']+4,4)))[0]
    check('unaligned-parts-are-copied-exactly-by-the-byte-path',bytes(f.u.mem_read(slot1,len(odd)))==odd and word(f,'z7_pcp_held')==2)
    pcp_job(f,102,outside=True);card(f)
    check('copy-failure-runs-Nikons-own-writer-inside-the-lock',calls(f)==['enter','writer','aux','leave','event'] and
          word(f,'z7_pcp_held')==2 and word(f,'z7_pcp_state')==2)

    # Mixed output stops holding and the burst.
    g=run(f);half(g);tick(g);pcp_job(g,103,kind=1);card(g)
    check('non-JPEG-job-goes-to-Nikons-writer-and-latches-JPEG-only',calls(g)==['enter','writer','aux','leave','event'] and word(g,'z7_pcp_mixed')==1)
    tick(g);check('non-JPEG-stops-the-burst-and-shows-JPG!',calls(g)[-1:]==['stop'] and word(g,'z7_pcp_state')==4 and
          (put(g,'z7_settings_view',5) or labels(g).get(241)=='JPG!'))
    g=run(f);half(g);tick(g);pcp_job(g,103,count=2);card(g)
    check('two-file-request-NEF-plus-JPEG-is-never-held',calls(g)==['enter','writer','aux','leave','event'] and word(g,'z7_pcp_mixed')==1)

    # Window save: four held frames, full press, release, writers quiet.
    f=run(f,index=1);half(f);tick(f)
    t0=f.read(f.base+symbols['z7_pcp_last_job_ms'])
    saved={}
    for n,dt in ((201,0),(202,400),(203,700),(204,900)):
        f.clock_offset+=dt-(0 if n==201 else prev);prev=dt
        saved[n]=pcp_job(f,n,seed=n);card(f)
    f.clock_offset+=50
    f.input_forwarded=[];f.call(dispatch,2)
    check('full-press-during-burst-is-consumed-and-freezes',word(f,'z7_pcp_frozen')==1 and not any(x&2 for x in f.input_forwarded))
    tick(f);pcp_job(f,205,seed=205);card(f)
    check('after-the-full-press-jobs-go-to-Nikon',f.pre_native==[(0x100ab0aa,1,0,0,0)] and word(f,'z7_pcp_held')==4 and word(f,'z7_pcp_state')==3)
    f.pcp['objects']={pcp_id(n):0x0b0b0000+n for n in (203,)};f.pcp['paths']={0x0b0b0000+203:PCP_DCIM+'DSC_0203.JPG'}
    f.call(dispatch,4);half(f,False);f.pcp['calls']=[];tick(f)
    check('full-release-is-consumed-and-stops-the-burst',calls(f)==['stop'] and word(f,'z7_pcp_state')==4)
    tick(f);check('save-waits-for-Nikon-to-go-quiet',not any(k.endswith('.JPG') for k in f.sound_files))
    f.clock_offset+=1000;tick(f)
    files={k:v for k,v in f.sound_files.items() if k.endswith('.JPG')}
    book=[c for c in f.pcp['calls'] if c[0] in ('invalidate','refresh','rollback')]
    check('saved-frame-metadata-is-invalidated-and-refreshed-and-dropped-numbers-rolled-back',
          book==[('invalidate',0x0b0b0000+203,0),('refresh',pcp_id(203),0),('rollback',pcp_id(201),0),('rollback',pcp_id(202),0)] or
          [(c[0],c[1]) for c in book]==[('invalidate',0x0b0b0000+203),('refresh',pcp_id(203)),('rollback',pcp_id(201)),('rollback',pcp_id(202))])
    check('saves-only-the-window-in-number-order-to-Nikons-path-or-PC_nnnn',
          files=={PCP_DCIM+'DSC_0203.JPG':saved[203],'A:'+chr(92)+'PC_0204.JPG':saved[204]} and
          [e[1] for e in f.sound_events if e[0]=='create' and e[1].endswith('.JPG')]==[PCP_DCIM+'DSC_0203.JPG','A:'+chr(92)+'PC_0204.JPG'] and
          word(f,'z7_pcp_state')==1)
    f.clock_offset+=2500;tick(f)
    data=f.sound_files.get(PCP_LOG,b'')
    ok=len(data)==LOG_SIZE
    if ok:
        h=struct.unpack_from('<15I',data);g1=struct.unpack_from('<16I',data,PCP_HEAD+PCP_GEN*1)
        fr=[struct.unpack_from('<8I',data,PCP_HEAD+16*PCP_GEN+PCP_FRAME*k) for k in range(4)]
        ok=h[:2]==(0x5043375a,VERSION) and h[4]==RING and h[5]==16<<20 and h[7]==1 and h[8]==4 and g1[0]==1 and g1[6:10]==(4,1,2,0) and g1[14:16]==(2,1) and \
           [x[2] for x in fr]==[pcp_id(n) for n in (201,202,203,204)] and [x[6] for x in fr]==[4,4,2,2] and \
           [x[7] for x in fr]==[0x1000,0x1000,0x101,2]
    check('log-records-the-generation-and-each-frame',ok)
    tick(f);check('no-new-burst-while-the-shutter-is-up',len(f.fires)==1)
    half(f);tick(f);check('a-new-half-press-starts-a-new-generation',len(f.fires)==2 and word(f,'z7_pcp_gen')==2)

    # Half released without a full press: nothing saved.
    f=run(f);half(f);tick(f);pcp_job(f,301);card(f);half(f,False);tick(f)
    check('half-release-stops-the-burst',calls(f)[-1:]==['stop'] and word(f,'z7_pcp_state')==4)
    pcp_job(f,302);card(f)
    check('frames-still-in-the-pipeline-after-stop-are-held-not-written',word(f,'z7_pcp_held')==2 and 'writer' not in calls(f))
    f.clock_offset+=1000;tick(f)
    check('without-a-full-press-nothing-is-saved',not any(k.endswith('.JPG') for k in f.sound_files) and word(f,'z7_pcp_state')==1)
    check('without-a-full-press-every-held-number-is-rolled-back',
          [(c[0],c[1]) for c in f.pcp['calls'] if c[0]=='rollback']==[('rollback',pcp_id(301)),('rollback',pcp_id(302))])
    put(f,'z7_settings_view',5);press(f,3);press(f,3);press(f,3);press(f,3);tick(f)
    check('turning-it-Off-returns-all-memory',word(f,'z7_pcp_window_index')==0 and not ring(f) and word(f,'z7_pcp_state')==0)

    f=run(f);f.u.mem_write(0x1031dcd4,b'\0\0\0\0');half(f);tick(f);pcp_job(f,501);card(f);half(f,False);tick(f);f.clock_offset+=1000;tick(f)
    check('no-rollback-or-refresh-unless-Nikons-code-words-match',not [c for c in f.pcp['calls'] if c[0] in ('rollback','refresh','invalidate')] and
          word(f,'z7_pcp_state')==1)

    # A small ring keeps the newest frames.
    f=run(f,heap_mb=70,pool_mb=96,big=0);half(f);tick(f)
    for n in range(401,406):pcp_job(f,n,seed=n);card(f);f.clock_offset+=50
    f.call(dispatch,2);tick(f);f.call(dispatch,4);half(f,False);tick(f);f.clock_offset+=1000;tick(f)
    files=sorted(k for k in f.sound_files if k.endswith('.JPG'))
    check('a-three-slot-ring-saves-the-newest-three-in-the-window',word(f,'z7_pcp_slots')==3 and
          files==['A:'+chr(92)+'PC_%04d.JPG'%n for n in (403,404,405)])

    # Nikon never ends the burst: bounded wait, re-stop, give up after 10 s.
    f=run(f);half(f);tick(f);f.u.mem_write(PCP_CAPTURE,b'\x02');half(f,False);tick(f)
    for _ in range(12):f.clock_offset+=1000;tick(f)
    check('a-burst-that-does-not-stop-is-retried-then-abandoned-after-10-s',calls(f).count('stop')>=3 and word(f,'z7_pcp_state')==1 and word(f,'z7_pcp_error')==4)
    f=run(f);f.pcp['release_code']=0x1c;half(f);tick(f,3)
    check('refused-burst-waits-for-a-new-half-press',len(f.fires)==1 and word(f,'z7_pcp_state')==1 and word(f,'z7_pcp_rearm_block')==1)
    if 'z7_pcp_af_code' in symbols:
        from audit_z7_precap_af import af_checks
        af_checks(run,half,check,tick,word,put,symbols)


def about_checks(f,restore,check,tick,word,symbols,labels,press,put,module_id):
    """Firmware version page: Extras > Version shows the module ID the build tool recorded."""
    f=restore();put(f,'z7_settings_view',5);lab=labels(f)
    # AF-area buttons, Wide-area L size and Focus builds keep their row between Version and Back.
    tail=['Version','AF-area buttons','Back'] if 'z7_ab_state' in symbols else ['Version','Focus' if 'z7_trk_step' in symbols else 'Wide-area L size','Back'] if 'z7_waf_choice' in symbols else ['Version','Back']
    check('extras-page-has-a-Version-row-above-Back',[lab.get(235+i) for i in range(len(tail))]==tail and lab.get(242)=='')
    press(f,4);lab=labels(f)
    check('Version-opens-the-firmware-version-page',word(f,'z7_settings_view')==20 and lab.get(230,'').startswith('Firmware version'))
    check('module-ID-on-the-camera-equals-the-build-record',lab.get(231)=='Module '+module_id and len(module_id)==8)
    check('firmware-line-and-Back',lab.get(232)=='Firmware C 3.80' and lab.get(233)=='Back' and
          all(lab.get(238+i)=='' for i in range(7)))
    press(f,0);check('text-lines-do-nothing-when-pressed',word(f,'z7_settings_view')==20)
    press(f,2);check('Back-returns-to-Extras',word(f,'z7_settings_view')==5)

# Wide-area L size (wide_af_size.h). Z7 C 3.80 AF geometry: ROM banks of 8
# modes x 9 profiles of 28-byte rows; Nikon's boot loader 0x1016D816 copies
# them to RAM (assisted QEMU, qemu-af-select-02: the RAM copies equal ROM after
# boot); the live block is rebuilt from a RAM bank on each AF setup.
WAF_FRAME,WAF_ROM,WAF_RAM,WAF_LIVE,WAF_FLAG=0x114b64dc,(0x114b6528,0x114b6d50),(0xa2368604,0xa2368e2c),0xa2367ddc,0xa18b60d5
WAF_BANK=72*28;WAF_L=(4*9*28,5*9*28)   # Wide-area L (mode 4) rows inside a bank


def waf_scale(row,steps,frame):
    """Python model of upstream's wide_geometry_scale_row (steps of 1/20, 25 keeps the grid, 40 reaches the edges)."""
    l,t,r,b,w,h,px,py,sx,sy,c,n=row
    if not (w and h and sx and sy and c and n and l<r and t<b) or steps==20:return row
    def ext(stock,e):
        if steps<=25:return stock*steps//20
        base=stock*25//20
        return e if base>=e else base+(e-base)*(steps-25)//15
    def axis(e,low,high,size,pitch,count):
        rs=ext(size,e);start=low+size//2-rs//2;end=high+rs-size+start-low
        if steps>25:
            avail=e-rs;iv=count-1
            if avail<iv:count,pitch,iv=1,1,0
            elif iv and pitch*iv>avail:pitch=avail//iv
            start=min(max(start,0),avail-pitch*iv);end=start+rs+pitch*iv
        return start&0xffff,end&0xffff,rs,pitch,count
    l,r,w,sx,c=axis(frame[0],l,r,w,sx,c);t,b,h,sy,n=axis(frame[1],t,b,h,sy,n)
    return (l,t,r,b,w,h,px,py,sx,sy,c,n)


def waf_checks(f,restore,check,word,labels,press,put,focus=False):
    """Extras > Wide-area L size (or Extras > Focus > Wide-area L size) rewrites only Wide-area L,
    in both RAM banks and the live block."""
    view,row,name,value,back=(21,0,231,238,6) if focus else (5,5,236,243,6)
    rd=lambda a,n:bytes(f.u.mem_read(a,n))
    mapped=[(lo,hi) for lo,hi,_ in f.u.mem_regions()]
    for page in sorted({a&~0xfff for a in (WAF_FLAG,WAF_LIVE,WAF_RAM[0],WAF_RAM[1]+WAF_BANK)} |
                       {a&~0xfff for a in range(WAF_LIVE,WAF_RAM[1]+WAF_BANK,0x1000)}):
        if not any(lo<=page<=hi for lo,hi in mapped):f.u.mem_map(page,0x1000)   # Nikon AF RAM, absent from this harness
    rom=[rd(a,WAF_BANK) for a in WAF_ROM];frame=struct.unpack('<2H',rd(WAF_FRAME,4))
    rows=lambda data:[struct.unpack_from('<10H2I',data,WAF_L[0]+28*p) for p in range(9)]
    def expect(bank,steps):
        out=bytearray(rom[bank])
        for p,row in enumerate(rows(rom[bank])):struct.pack_into('<10H2I',out,WAF_L[0]+28*p,*waf_scale(row,steps,frame))
        return bytes(out)
    def seed(f,live_bank=0):
        for a,data in zip(WAF_RAM,rom):f.u.mem_write(a,data)   # as Nikon's loader leaves them
        f.u.mem_write(WAF_LIVE,rom[live_bank]);f.u.mem_write(WAF_FLAG,bytes([live_bank]))
    state=lambda f:([rd(a,WAF_BANK) for a in WAF_RAM],rd(WAF_LIVE,WAF_BANK))
    check('ROM-holds-Wide-area-L-as-on-the-Z7II',frame==(8256,5504) and rows(rom[0])[0][4:6]==(2244,1503) and rows(rom[1])[4][4:6]==(2486,1665))
    f=restore();seed(f);put(f,'z7_settings_view',5);lab=labels(f)
    if focus:
        check('extras-page-has-a-Focus-row-above-Back',lab.get(235)=='Version' and lab.get(236)=='Focus' and
              lab.get(243)=='' and lab.get(237)=='Back')
        press(f,5);lab=labels(f)
        check('Focus-opens-a-page-with-Wide-area-L-size-Reacquire-and-Back',word(f,'z7_settings_view')==21 and
              lab.get(230,'').startswith('Focus') and lab.get(231)=='Wide-area L size' and lab.get(238)=='Std' and
              lab.get(232)=='Reacquire' and lab.get(239)=='Off' and lab.get(233)=='Back' and lab.get(240)=='')
    else:
        check('extras-page-has-Wide-area-L-size-above-Back',lab.get(235)=='Version' and lab.get(236)=='Wide-area L size' and
              lab.get(243)=='Std' and lab.get(237)=='Back')
    for steps,text in ((10,'1/2'),(15,'3/4'),(30,'Big'),(40,'Max')):
        press(f,row);banks,live=state(f)
        check('%s-rewrites-only-Wide-area-L-in-both-banks-and-the-live-block'%text,labels(f).get(value)==text and
              banks==[expect(0,steps),expect(1,steps)] and live==expect(0,steps) and word(f,'z7_waf_applied')==steps)
        new=rows(banks[0])+rows(banks[1])
        check('%s-rows-stay-valid-inside-the-frame'%text,all(r[0]<r[2]<=frame[0] and r[1]<r[3]<=frame[1] and r[4] and r[8] and r[10]
                                                            for r in new if r[4]))
    press(f,row);banks,live=state(f)
    check('Std-restores-Nikons-rows-byte-for-byte',labels(f).get(value)=='Std' and banks==rom and live==rom[0] and word(f,'z7_waf_applied')==0)
    f=restore();seed(f,live_bank=1);put(f,'z7_settings_view',view);press(f,row);banks,live=state(f)
    check('live-block-follows-the-bank-Nikon-copied-last',live==expect(1,10) and banks==[expect(0,10),expect(1,10)])
    f=restore();seed(f);put(f,'z7_settings_view',view)
    f.u.mem_write(WAF_RAM[1]+WAF_L[0]+28*4,struct.pack('<H',999));before=state(f)
    press(f,row)
    check('unexpected-bank-rows-refuse-and-change-nothing',state(f)==before and labels(f).get(value)=='N/A' and
          word(f,'z7_waf_choice')==0 and word(f,'z7_waf_applied')==0)
    if focus:
        f=restore();seed(f);put(f,'z7_settings_view',21);press(f,2)
        check('Focus-Back-returns-to-Extras',word(f,'z7_settings_view')==5)
    f=restore();seed(f);put(f,'z7_settings_view',5);press(f,6)
    check('Back-still-leaves-Extras',word(f,'z7_settings_view')==0)


# Reacquire after occlusion (track_reacquire.h). Z7 C 3.80 twins of the Z 7II
# tracker (SUBJECT_TRACKING_RESEARCH.md): step 0x100B85F7 in the RAM handler
# slots for messages 0x202/0x205, matcher 0x10100ED3, work block 0xA238FD6C.
TRK_SLOTS=(0xa18bb70c,0xa18bc90c);TRK_STEP=0x100b85f7;TRK_MATCH=0x10100ed3
TRK_WORK=0xa238fd6c;TRK_STATUS=0xa18f226c;TRK_TEMPLATE=0xa18f22bc;TRK_WEAK=0xa18f235c
TRK_HELPERS=dict(job_frame=0x100b851d,attach=0x100b6e73,deliver=0x100f922f,send_a=0x100f9485,send_b=0x100f94b7,clock=0x103ffa2d)
TRK_JOB=0xa3e0e000


def trk_checks(f,restore,check,word,labels,press,put,symbols):
    """Extras > Focus > Reacquire swaps Nikon's tracker step for the module's in both RAM
    slots; the module's step seeds the matcher from the last clean position."""
    rd=lambda a,n:bytes(f.u.mem_read(a,n))
    wr=lambda a,v:f.u.mem_write(a,struct.pack('<I',v))
    rw=lambda a:struct.unpack('<I',rd(a,4))[0]
    mine=(f.base+symbols['z7_trk_step'])|1
    check('ROM-still-holds-the-tracker-step-matcher-and-literals',rw(TRK_STEP-1)==0x4604b57c and rw(TRK_MATCH-1)==0x4fffe92d and
          rw(0x100b875c)==TRK_WORK and rw(0x10100fb8)==TRK_TEMPLATE)
    def setup(f):
        mapped=[(lo,hi) for lo,hi,_ in f.u.mem_regions()]
        for page in sorted({a&~0xfff for a in TRK_SLOTS+(TRK_WORK,TRK_WORK+0x2a4,TRK_STATUS,TRK_WEAK,TRK_JOB,TRK_JOB+0x184)}):
            if not any(lo<=page<=hi for lo,hi in mapped):f.u.mem_map(page,0x1000)   # Nikon tracker RAM, absent from this harness
        for s in TRK_SLOTS:wr(s,TRK_STEP)   # as the assisted QEMU boot leaves them
    f=restore();setup(f);put(f,'z7_settings_view',21);lab=labels(f)
    check('Reacquire-starts-Off-with-Nikons-step-in-both-slots',lab.get(239)=='Off' and [rw(s) for s in TRK_SLOTS]==[TRK_STEP]*2 and
          word(f,'z7_trk_enabled')==0)
    press(f,1);lab=labels(f)
    check('On-puts-the-module-step-in-both-slots',lab.get(239)=='On' and [rw(s) for s in TRK_SLOTS]==[mine]*2 and word(f,'z7_trk_enabled')==1)
    press(f,1);lab=labels(f)
    check('Off-puts-Nikons-step-back-in-both-slots',lab.get(239)=='Off' and [rw(s) for s in TRK_SLOTS]==[TRK_STEP]*2 and word(f,'z7_trk_enabled')==0)
    f=restore();setup(f);put(f,'z7_settings_view',21);wr(TRK_SLOTS[1],0x10203041);press(f,1);lab=labels(f)
    check('unexpected-slot-refuses-and-changes-nothing',lab.get(239)=='N/A' and [rw(s) for s in TRK_SLOTS]==[TRK_STEP,0x10203041] and
          word(f,'z7_trk_enabled')==0)
    f=restore();setup(f);put(f,'z7_settings_view',21);wr(TRK_SLOTS[0],mine);press(f,1)
    check('half-installed-slots-complete-on-On',[rw(s) for s in TRK_SLOTS]==[mine]*2 and word(f,'z7_trk_enabled')==1)

    # The step itself, with Nikon's routines answered by stubs.
    def run(f,frames,enabled=True,job_fields=None,template=0):
        """frames: (ms, status_before, weak_before, result, position_after, weak_after, status_after)."""
        log=dict(native=0,seeds=[],matches=0,sends=[]);clock=[0];script=[]
        def native(u):log['native']+=1;f.ret(0x77)
        def match(u):
            log['matches']+=1;log['seeds'].append(rw(TRK_WORK+0x44))
            result,pos,weak,status=script.pop(0)
            wr(TRK_WORK+0x44,pos);f.u.mem_write(TRK_WEAK,struct.pack('<H',weak));f.u.mem_write(TRK_STATUS,bytes([status]));f.ret(result)
        f.trk={TRK_STEP&~1:native,TRK_MATCH&~1:match,
               TRK_HELPERS['job_frame']&~1:lambda u:f.ret(0x1234),TRK_HELPERS['attach']&~1:lambda u:f.ret(1),
               TRK_HELPERS['deliver']&~1:lambda u:f.ret(1),
               TRK_HELPERS['send_a']&~1:lambda u:(log['sends'].append('a'),f.ret(0)),
               TRK_HELPERS['send_b']&~1:lambda u:(log['sends'].append('b'),f.ret(0)),
               TRK_HELPERS['clock']&~1:lambda u:f.ret(clock[0])}
        put(f,'z7_trk_enabled',1 if enabled else 0)
        f.u.mem_write(TRK_JOB,bytes(0x200));wr(TRK_JOB+0x180,0xa3e0e800)
        for k,v in (job_fields or {}).items():wr(TRK_JOB+k,v)
        f.u.mem_write(TRK_WORK,bytes(0x2c0));wr(TRK_WORK+0x2a4,1);wr(TRK_WORK+0x10,(480<<16)|640)
        f.u.mem_write(TRK_WORK+0x3c,struct.pack('<H',32));wr(TRK_WORK+0x20,0x5000);wr(TRK_WORK+0x1c,1);wr(TRK_WORK+0x28,0x6000)
        f.u.mem_write(TRK_TEMPLATE,bytes([template]));f.u.mem_write(TRK_STATUS,bytes(1));f.u.mem_write(TRK_WEAK,bytes(2))
        rets=[]
        for ms,status_before,weak_before,result,pos,weak,status in frames:
            clock[0]=ms
            if status_before is not None:f.u.mem_write(TRK_STATUS,bytes([status_before]))
            if weak_before is not None:f.u.mem_write(TRK_WEAK,struct.pack('<H',weak_before))
            script.append((result,pos,weak,status))
            rets.append(f.call(f.base+symbols['z7_trk_step'],TRK_JOB))
        f.trk=None
        return log,rets
    P=lambda x,y:(y<<16)|x
    f=restore();setup(f)
    log,rets=run(f,[(1000,None,None,0,P(100,100),0,0)],enabled=False)
    check('Off-step-runs-Nikons-step-unchanged',log['native']==1 and log['matches']==0 and rets==[0x77])
    for label,fields in (('job-busy',{4:1}),('job-stopped',{0x80:1}),('no-tracking-source',{0x180:0}),('other-tracking-source',{0x184:1})):
        f=restore();setup(f);log,rets=run(f,[(1000,None,None,0,P(100,100),0,0)],job_fields=fields)
        check('%s-falls-back-to-Nikons-step'%label,log['native']==1 and log['matches']==0)
    f=restore();setup(f)
    log,rets=run(f,[(1000,None,None,0,P(100,100),0,0),(1033,None,None,0,P(104,100),0,0),
                    (1066,None,None,0,P(300,200),1,0),     # weak match drifts away
                    (1150,None,None,0,P(110,102),1,0),     # assisted: seeded with the anchor
                    (1160,None,None,0,P(310,210),1,0),     # 10 ms later: no second assist
                    (1240,None,None,0,P(112,104),1,0),     # 90 ms after the assist: assisted again
                    (1500,None,None,0,P(320,220),1,0)])    # 467 ms after the anchor: expired
    seeds=log['seeds']
    check('clean-matches-run-Nikons-matcher-and-deliver-both-outputs',log['native']==0 and log['matches']==7 and rets==[0]*7 and
          log['sends'][:2]==['a','b'])
    check('weak-streak-seeds-the-matcher-with-the-last-clean-position',seeds[3]==P(104,100) and word(f,'z7_trk_assists')==2)
    check('assists-are-at-least-80-ms-apart',seeds[4]==P(110,102) and seeds[5]==P(104,100))
    check('anchor-expires-after-400-ms',seeds[6]==P(112,104))
    f=restore();setup(f)
    log,rets=run(f,[(1000,None,None,0,P(100,100),0,0),(1033,None,None,0,P(104,100),0,0),
                    (1066,None,None,0,P(300,200),1,0),(1150,None,None,5,P(999,999),1,0)])
    check('failed-assisted-match-restores-Nikons-position',log['seeds'][3]==P(104,100) and rw(TRK_WORK+0x44)==P(300,200) and
          rw(TRK_WORK+0x40)==P(300,200))
    f=restore();setup(f)
    log,rets=run(f,[(1000,None,None,0,P(100,100),0,0),(1033,None,None,0,P(104,100),0,0),
                    (1066,None,None,0,P(300,200),1,1),(1150,1,None,0,P(310,200),1,1)])
    check('Nikon-recovery-status-1-is-left-alone',log['seeds'][3]==P(300,200) and log['native']==0)
    f=restore();setup(f)
    log,rets=run(f,[(1000,2,None,0,P(100,100),0,0)])
    check('status-above-1-falls-back-to-Nikons-step',log['native']==1 and log['matches']==0)
    f=restore();setup(f)
    log,rets=run(f,[(1000,None,None,0,P(100,100),0,0)],template=1)
    check('template-not-ready-falls-back-to-Nikons-step',log['native']==1 and log['matches']==0)
    f=restore();setup(f)
    log,rets=run(f,[(1000,None,None,0,P(100,100),0,0),(1033,None,None,0,P(630,100),0,0),
                    (1066,None,None,0,P(300,200),1,0),(1150,None,None,0,P(310,200),1,0)])
    check('positions-outside-the-image-never-become-the-anchor',log['seeds'][3]==P(300,200) and word(f,'z7_trk_assists')==0)


SECTIONS=('color','precap','precap-copy','about','wide-af','reacquire','pixel-cal','merge2','merge-tmp','release')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('host','module','output','clip'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--merge-nefs',type=Path,nargs=4,required=True,help='Four uncompressed camera NEFs (private)')
    p.add_argument('--merge-tif',type=Path,required=True,help='PC core aligned output for the same NEFs (check_z7_pixel_merge.py)')
    p.add_argument('--merge-result',type=Path,required=True,help='check_z7_pixel_merge.py result.json for the same run (plans, colour)')
    p.add_argument('--merge-dng',type=Path,help='PC DNG for the same NEFs (z7_pixel_merge_host --dng); needed by --only merge2')
    p.add_argument('--merge-nefx',type=Path,help='PC NEFX for the same NEFs (z7_pixel_merge_host --nefx); needed by --only merge-tmp on a NEFX build')
    p.add_argument('--only',choices=SECTIONS,help='Scoped gate: run only this feature section (see tools/run_z7_scoped_gates.py)')
    p.add_argument('--colour-only',action='store_true',help='Same as --only color')
    p.add_argument('--warm-only',action='store_true',help='Development run omitting cold preference reloads; report scope records this')
    a=p.parse_args();out=require_private_output(a.output)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes();symbols=m['symbols']
    assert hashlib.sha256(packet).hexdigest()==m['module_sha256'] and m['configuration']['pixel_nikon_menu']
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256']
    checks=[]
    def check(name,ok):
        if not ok:
            debug=dict(check=name,fires=len(f.fires),quality_writes=f.quality_writes,
                       properties={hex(k):v for k,v in f.properties.items()},
                       state={n:f.read(f.base+symbols[n]) for n in ('z7_vm_stage','z7_vs_photos','z7_pn_mode','z7_pn_job_error','z7_pn_job_active','z7_pn_exposure_owned') if n in symbols})
            if LOG in f.sound_files:
                out.with_suffix('.failed.dat').write_bytes(f.sound_files[LOG])
                try:debug['log']={k:v for k,v in decode(f.sound_files[LOG]).items() if k!='entries'}
                except ValueError as e:debug['log_error']=str(e)
            print(json.dumps(debug),flush=True)
        assert ok,name
        checks.append(name);print(name,flush=True)
    def load(files=None):
        NikonUnit.sound_files={WAV:a.clip.read_bytes(),**(files or {})}
        # Camera run 13e0ce7d: Nikon hands VR back (state 1) after every capture.
        f=NikonUnit(raw,h,packet,{NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)},no_press=True,post_capture_loss=True)
        if 'z7_wa_preset' in symbols:   # Wide-L size reads Nikon's AF geometry bank: zero = not loaded yet
            try:f.u.mem_map(0xa2360000,0x10000)
            except Exception:pass
        f.u.mem_write(0xa238c1b4,struct.pack('<I',0x1005f757))
        f.u.mem_write(0xa238c140,struct.pack('<4I',*f.shutter_callbacks()))
        f.file_paths=PATHS+NEW;f.u.mem_write(SLOT,bytes(4));f.u.mem_write(BUSY,bytes(4))
        assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
        f.base=f.words()[12];f.symbols=symbols;f.setword(40,8)
        f.reply_addr=f.base+symbols['z7_vm_reply'];f.called_addr=f.base+symbols['z7_vm_d2_called']
        f.setup(f.base,symbols);f.write(f.base+symbols['sm_lcd_rows_ready'],1)
        return f
    def word(f,n):return f.read(f.base+symbols[n])
    def put(f,n,v):f.write(f.base+symbols[n],v)
    def tick(f,n=1):
        for _ in range(n):f.call(h['symbols']['z7_module_worker_tick'])
    def labels(f):
        f.menu_labels.clear();f.call(f.base+symbols['sm_render'],OBJECT);return dict(f.menu_labels)
    def press(f,row):
        f.u.mem_write(OBJECT+22,struct.pack('<2H',row,0));f.call(f.base+symbols['sm_activate'])
    def choose(f,root,choice):
        put(f,'z7_settings_view',7);press(f,root)
        if root==3:
            for _ in range(choice):f.call(f.base+symbols['sm_pn_interval_up'])
            press(f,0)
        else:press(f,choice)
    def trigger(f):
        f.arm_fires=len(f.fires);f.press_polls=0;f.long_delays=0
        f.u.mem_write(SW0,bytes(4));tick(f)
        # The real order from 10060A38: half down, full down, full up, half up.
        f.u.mem_write(SW0,struct.pack('<I',0x80000000));f.call(f.base+symbols['z7_pn_input_dispatch'],1)
        f.u.mem_write(SW0,struct.pack('<I',0xc0000000))
        f.call(f.base+symbols['z7_pn_input_dispatch'],2)
        f.u.mem_write(SW0,struct.pack('<I',0x80000000));f.call(f.base+symbols['z7_pn_input_dispatch'],4)
        f.u.mem_write(SW0,bytes(4));f.call(f.base+symbols['z7_pn_input_dispatch'],8)
        assert not f.nikon_half_pressed(),'Nikon left half-pressed'
        tick(f)
    def moves(f):return [r['payload'] for r in f.requests if r['opcode']==0xf1f1]
    def release_checks():
        # Nikon's release-mode list (0x103DD6D6) writes single frame as 0x007 0 and 0x208 0,
        # continuous as 0x208 1 with 0x209 the speed (kept while single), the self-timer as
        # 0x007 1. 0x008 copies exposure compensation 0x203 (1/6 EV). The setter model clears
        # 0x007 on a 0x208 write, so restoring in the wrong order loses the self-timer.
        def release(f):return {k:f.properties.get(k,0) for k in (0x007,0x208,0x209)}
        def untouched(f):return not any(k in (0x209,0x008,0x203) for k,_ in f.property_writes)
        def writes(f):return [w for w in f.property_writes if w[0] in (0x007,0x208)]
        for key,value in ((0x208,1),(0x007,1),(0x576,0)):
            f=restore();choose(f,0,1);f.properties[key]=value;trigger(f)
            check(f'configuration-{key:x}-prepared-and-restored',len(f.fires)==4 and f.properties[key]==value)
        for name,state,expected in (('single-frame-after-CH-extended',{0x209:2},[]),
                                    ('continuous-low',{0x208:1,0x209:0},[(0x208,0),(0x208,1)]),
                                    ('continuous-high',{0x208:1,0x209:1},[(0x208,0),(0x208,1)]),
                                    ('self-timer',{0x007:1,0x209:0},[(0x007,0),(0x007,1)]),
                                    ('self-timer-after-continuous-low',{0x007:1,0x208:1,0x209:0},[(0x007,0),(0x208,0),(0x208,1),(0x007,1)])):
            f=restore();choose(f,0,1);f.properties.update(state);before=release(f);trigger(f);tick(f,2)
            check(f'release-{name}-single-frame-for-group-then-restored',len(f.fires)==4 and f.release_modes==[(0,0)]*4 and
                  writes(f)==expected and release(f)==before and untouched(f) and not word(f,'z7_pn_setup_owned'))
        for name,ev in (('minus-1-EV',-6),('minus-5-EV',-30),('plus-2-EV',12),('plus-5-EV',30)):
            f=restore();choose(f,0,1);f.properties.update({0x203:ev&0xffffffff,0x008:ev&0xffffffff});trigger(f)
            check(f'exposure-compensation-{name}-arms-and-is-never-written',len(f.fires)==4 and untouched(f) and
                  f.properties[0x203]==f.properties[0x008]==ev&0xffffffff)
        for key,value in ((0x007,2),(0x208,2)):
            f=restore();choose(f,0,1);f.properties[key]=value;trigger(f)
            check(f'release-unknown-{key:x}-{value}-refused-before-any-write',not f.fires and not f.requests and not f.property_writes and word(f,'z7_pn_mode')==0)
        # A release mode the user picks during a group is theirs: 0x007 and 0x208 are one choice.
        for name,state,change,kept in (('self-timer-over-continuous',{0x208:1},{0x007:1},{0x007:1,0x208:0}),
                                       ('continuous-low-over-self-timer',{0x007:1},{0x007:0,0x208:1,0x209:0},{0x007:0,0x208:1})):
            f=restore();choose(f,0,1);f.properties.update(state);f.external_exposure=change;trigger(f);tick(f,4)
            check(f'user-{name}-during-group-aborts-and-is-kept',0<len(f.fires)<4 and word(f,'z7_pn_mode')==0 and
                  all(f.properties[k]==v for k,v in kept.items()) and len(writes(f))==1 and
                  not word(f,'z7_pn_setup_owned') and not word(f,'z7_pn_setup_ready'))
        f=restore();f.properties.update({0x567:2,0x568:2,0x208:1,0x209:2,0x007:1,0x576:0});choose(f,0,1);trigger(f)
        check('AF-C-dynamic-and-release-setup-restored-after-group',len(f.fires)==4 and all(f.properties[k]==v for k,v in {0x567:2,0x568:2,0x208:1,0x209:2,0x007:1,0x576:0}.items()))
    f=load();restore=snapshot(f)
    if a.colour_only:a.only='color'
    if a.only:
        need={'color':'z7_clr_hook_a','precap':'z7_pre_hook_file','precap-copy':'z7_prc_card','about':'z7_about_hash','wide-af':'z7_waf_choice','reacquire':'z7_trk_step','pixel-cal':'z7_pcm_runs','merge2':'z7_fop_done','merge-tmp':'z7_pmg_finish','release':'z7_pn_setup_owned'}[a.only]
        assert need in symbols,'module has no %s section'%a.only
        if a.only=='color':
            colour_log_checks(f,restore,check,tick,word,symbols)
            if 'z7_tint_root' in symbols:tint_checks(f,restore,check,tick,word,symbols)
        elif a.only=='precap':
            precap_checks(f,restore,check,tick,word,symbols)
            if 'z7_pcp_card_take' in symbols:precap_v1_checks(f,restore,check,tick,word,symbols,labels,press,put)
        elif a.only=='about':
            about_checks(f,restore,check,tick,word,symbols,labels,press,put,m['module_id'])
        elif a.only=='wide-af':
            waf_checks(f,restore,check,word,labels,press,put,focus='z7_trk_step' in symbols)
        elif a.only=='reacquire':
            trk_checks(f,restore,check,word,labels,press,put,symbols)
        elif a.only=='merge-tmp':
            # The merge writes PS_nnnnT.TMP / PS_nnnnD.TMP and renames them only when it completes.
            assert a.merge_dng,'--only merge-tmp needs --merge-dng'
            B=chr(92);band=8*8256*6
            T,D,TIF,DNG,J,JPG,N,NX=('A:'+B+'PS_8678'+x for x in ('T.TMP','D.TMP','.TIF','.DNG','J.TMP','.JPG','N.TMP','.NEFX'))
            jpeg='pmg_jpeg_start' in symbols   # third output (--pixel-merge-jpeg)
            nefx='z7_pmg_nefx_start' in symbols   # fourth output (--pixel-merge-nefx)
            assert not nefx or a.merge_nefx,'a NEFX build needs --merge-nefx'
            strips=[]
            f=restore();choose(f,0,1);trigger(f);tick(f,3)
            check('tmp-records-the-4-shot-group',word(f,'z7_pmg_ready')==1)
            put(f,'z7_settings_view',7);labels(f);press(f,6)
            if nefx:
                # The NEFX writer (~1.9 MB) on top of TIF/DNG/JPEG outgrows the default 4 MB
                # heap: give the merge 12 MB, the low end of the camera's free native heap.
                big=0xb8000000
                try:f.u.mem_read(big,4)
                except Exception:f.u.mem_map(big,0x4000000)
                f.heap_next=f.heap_base=big;f.heap_end=big+12*0x100000
                f.call_timeout_us=1800000000   # the merge runs in one worker tick under the per-instruction hook
            heap_before=dict(f.heap_live)
            pc=json.loads(a.merge_result.read_text())['core'];plans=pc['plans'];frames=[]
            for i,nef in enumerate(a.merge_nefs):
                data=nef.read_bytes()
                u16=lambda o:struct.unpack_from('<H',data,o)[0];u32=lambda o:struct.unpack_from('<I',data,o)[0]
                def entry(ifd,tag):return next(ifd+2+12*j for j in range(u16(ifd)) if u16(ifd+2+12*j)==tag)
                raw_ifd=u32(u32(entry(u32(4),0x14a)+8)+4);strip=u32(entry(raw_ifd,0x111)+8)
                f.sound_files[NEF_DIR+'DSC_%04d.NEF'%(8678+i)]=data[:strip+(8+plans[i][1]-2+12)*14512]
                frames.append([strip,*pc['black'],*pc['gain']]);strips.append(strip)
            f.measure=(0,frames,plans)
            f.sound_files[TIF]=b'earlier merge'
            started=time.time();press(f,0);tick(f)
            print('merge tick %.0f s'%(time.time()-started),flush=True)
            made=[e[1] for e in f.sound_events if e[0]=='create' and 'PS_' in e[1]]
            gone=getattr(f,'deleted_files',{})
            if made!=[T,D]+([J] if jpeg else [])+([N] if nefx else []):print('made',made,'error',word(f,'z7_pmg_error'),'heap peak',f.heap_peak,flush=True)
            check('merge-writes-only-temporary-names',made==[T,D]+([J] if jpeg else [])+([N] if nefx else []))
            check('temporary-files-held-the-PC-TIF-and-DNG-bands',gone.get(T,b'')[:512+band]==a.merge_tif.read_bytes()[:512+band] and
                  gone.get(D,b'')[:2048+band]==a.merge_dng.read_bytes()[:2048+band])
            check('failed-merge-deletes-its-temporary-files-and-keeps-the-earlier-output',
                  T not in f.sound_files and D not in f.sound_files and f.sound_files.get(TIF)==b'earlier merge' and DNG not in f.sound_files and
                  J not in f.sound_files and JPG not in f.sound_files)
            if jpeg:check('failed-merge-deleted-the-JPEG-temporary-before-any-JPEG-data',gone.get(J,b'x')==b'')
            if nefx:
                # Frame 0's bytes (pictures blanked, root moved) and the first packed band, as the PC writes them.
                upto=((strips[0]+63)&~63)+8*(8256*21//4)
                check('NEFX-temporary-held-the-PC-prefix-and-first-band',len(gone.get(N,b''))==upto and
                      gone.get(N,b'')==a.merge_nefx.read_bytes()[:upto])
                check('failed-merge-deleted-the-NEFX-temporary',N not in f.sound_files and NX not in f.sound_files)
            check('failed-merge-shows-E11-and-frees-everything',word(f,'z7_pmg_state')==3 and word(f,'z7_pmg_error')==11 and
                  f.heap_live==heap_before and not f.sound_handles)
            f.sound_files[T]=b'new tif';f.sound_files[D]=b'new dng'
            if jpeg:f.sound_files[J]=b'new jpg'
            if nefx:f.sound_files[N]=b'new nefx'
            r=f.call(f.base+symbols['z7_pmg_finish'],0)
            check('complete-merge-renames-both-and-replaces-the-earlier-output',r==0 and f.sound_files.get(TIF)==b'new tif' and
                  f.sound_files.get(DNG)==b'new dng' and T not in f.sound_files and D not in f.sound_files and
                  (not jpeg or (f.sound_files.get(JPG)==b'new jpg' and J not in f.sound_files)) and
                  (not nefx or (f.sound_files.get(NX)==b'new nefx' and N not in f.sound_files)))
            f.sound_files[T]=b'x';f.sound_files[D]=b'y'
            if jpeg:f.sound_files[J]=b'z'
            if nefx:f.sound_files[N]=b'w'
            r=f.call(f.base+symbols['z7_pmg_finish'],11)
            check('finish-after-failure-deletes-temporaries-and-keeps-outputs',r==11 and T not in f.sound_files and D not in f.sound_files and
                  f.sound_files.get(TIF)==b'new tif' and J not in f.sound_files and (not jpeg or f.sound_files.get(JPG)==b'new jpg') and
                  N not in f.sound_files and (not nefx or f.sound_files.get(NX)==b'new nefx'))
            f.sound_files[D]=b'complete dng'
            r=f.call(f.base+symbols['z7_pmg_finish'],0)
            check('missing-temporary-reports-E16-and-keeps-the-earlier-output',r==16 and f.sound_files.get(TIF)==b'new tif' and
                  f.sound_files.get(DNG)==b'complete dng' and D not in f.sound_files)
            f.sound_files[T]=b'complete tif';f.sound_handles[0x7ff]=[T,0]   # held open: rename refused
            r=f.call(f.base+symbols['z7_pmg_finish'],0);del f.sound_handles[0x7ff]
            check('refused-rename-reports-E16-and-keeps-the-complete-temporary',r==16 and f.sound_files.get(T)==b'complete tif' and
                  f.sound_files.get(DNG)==b'complete dng' and not f.sound_handles)
        elif a.only=='merge2':
            # Merge groundwork build: the 4-shot merge also writes PS_nnnn.DNG, and the first
            # merge after power-on runs the file-call probe (A:\Z7FOP.LOG) before measuring.
            assert a.merge_dng,'--only merge2 needs --merge-dng'
            B=chr(92)
            def fop(f):
                lines=f.sound_files.get('A:'+B+'Z7FOP.LOG',b'').decode('ascii','replace').split('\r\n')
                return [[tuple(t.split('=',1)) for t in line.split() if '=' in t] for line in lines if line and not line.startswith('#')]
            def merge_setup(f):
                pc=json.loads(a.merge_result.read_text())['core'];plans=pc['plans'];frames=[]
                for i,nef in enumerate(a.merge_nefs):
                    data=nef.read_bytes()
                    u16=lambda o:struct.unpack_from('<H',data,o)[0];u32=lambda o:struct.unpack_from('<I',data,o)[0]
                    def entry(ifd,tag):return next(ifd+2+12*j for j in range(u16(ifd)) if u16(ifd+2+12*j)==tag)
                    raw_ifd=u32(u32(entry(u32(4),0x14a)+8)+4);strip=u32(entry(raw_ifd,0x111)+8)
                    f.sound_files[NEF_DIR+'DSC_%04d.NEF'%(8678+i)]=data[:strip+(8+plans[i][1]-2+12)*14512]
                    frames.append([strip,*pc['black'],*pc['gain']])
                f.measure=(0,frames,plans)
            f=restore();choose(f,0,1);trigger(f);tick(f,3)
            check('merge2-records-the-4-shot-group',word(f,'z7_pmg_ready')==1 and word(f,'z7_fop_done')==0)
            put(f,'z7_settings_view',7);labels(f);press(f,6)
            heap_before=dict(f.heap_live);merge_setup(f)
            press(f,0);tick(f)
            band=8*8256*6
            tif=f.sound_files.get('A:'+B+'PS_8678.TIF',b'');dng=f.sound_files.get('A:'+B+'PS_8678.DNG',b'')
            check('merge2-TIF-first-band-still-equals-PC-core',tif==a.merge_tif.read_bytes()[:512+band] and getattr(f,'measure_calls',0)==1)
            ref=a.merge_dng.read_bytes()[:2048+band]
            if dng!=ref:print('DNG-DIFF',len(dng),len(ref),next((i for i in range(min(len(dng),len(ref))) if dng[i]!=ref[i]),None),flush=True)
            check('merge2-DNG-header-and-first-band-equal-PC-writer-byte-for-byte',dng==ref)
            check('merge2-truncated-input-fails-cleanly-and-frees-everything',word(f,'z7_pmg_state')==3 and word(f,'z7_pmg_error')==11 and
                  f.heap_live==heap_before and not f.sound_handles)
            lines=fop(f);d=[dict(l) for l in lines];print('FOP',lines,flush=True)
            NF='0x%08X'%NOT_FOUND
            check('probe-ran-once-and-wrote-every-step',word(f,'z7_fop_done')==1 and len(lines)==7)
            check('probe-scratch-create-and-256KB-write',int(d[0]['create'],16)<0x80000000 and d[0]['write']=='1')
            check('probe-seek-end-set-and-current-land-and-read-the-right-bytes',
                  lines[1][1:]==[('seek_end_r','0x00000000'),('pos','262144'),('seek_set_r','0x00000000'),('pos','100000'),('data_ok','1'),
                                 ('seek_cur_r','0x00000000'),('pos','104160'),('data_ok','1')])
            check('probe-NEF-seek-is-read-only-and-logged',d[2]['seek_r']=='0x00000000' and d[2]['pos']=='30000000' and
                  not any(e[0] in ('create','write','rename','delete') and 'DCIM' in str(e[1]) for e in f.sound_events))
            check('probe-opens-40-handles-and-closes-them-all',d[3]=={'handles':'40','refused':'0x00000000','closed':'40'})
            check('probe-rename-moves-the-scratch-file',d[4]['rename_r']=='0x00000000' and d[4]['old_open']==NF and int(d[4]['new_open'],16)<0x80000000)
            check('probe-delete-removes-it-and-leaves-no-scratch-files',d[5]=={'delete_r':'0x00000000','after_open':NF} and
                  not any('Z7FOP.TMP' in k or 'Z7FOP.REN' in k for k in f.sound_files))
            check('probe-logs-merge-error-and-phase-times',d[6]['merge_error']=='11' and 'measure_ms' in d[6] and 'merge_ms' in d[6] and int(d[6]['bytes'])>0)
            f.measure=None;merge_setup(f);press(f,0);tick(f)
            lines2=fop(f)
            check('second-merge-skips-the-probe-and-appends-its-times',lines2[:7]==lines and len(lines2)==8 and
                  sum(1 for e in f.sound_events if e[0]=='create' and 'Z7FOP.TMP' in e[1])==1)
        elif a.only=='pixel-cal':
            B=chr(92)
            def psc(f):return {k:v for k,v in f.sound_files.items() if k.startswith('A:'+B+'PSC_')}
            def cmds(n):
                out=[]
                for k in range(n):
                    c=((0,0),(1,0),(1,1),(0,1));x=20*c[k&3][0]+10*c[(k>>2)&3][0];y=18*c[k&3][1]+9*c[(k>>2)&3][1];out.append((x,y))
                return out
            # Baseline: an 8-shot group is never measured; whatever it leaves live is the series' own.
            f=restore();choose(f,1,1);choose(f,0,1);trigger(f);tick(f,4)
            check('cal-8-shot-group-is-not-measured',word(f,'z7_pcm_runs')==0 and not psc(f))
            base_heap=sorted(f.heap_live.values())
            for index,count in ((2,16),(3,32)):
                f=restore();choose(f,1,index);choose(f,0,1);trigger(f);tick(f,4)
                files=psc(f)
                check(f'cal-{count}-shot-group-measures-once-and-writes-one-CSV',word(f,'z7_pcm_runs')==1 and len(files)==1)
                text=next(iter(files.values()),b'').decode('ascii')
                lines=[l for l in text.split(chr(13)+chr(10)) if l]
                rows=[l.split(',') for l in lines[1:] if not l.startswith('#')]
                check(f'cal-{count}-CSV-has-header-every-frame-and-summary',lines[0].startswith('frame,file,cmd_x,cmd_y') and len(rows)==count and lines[-1].startswith('# z7 pixel-shift calibration measure v1, shots %d'%count))
                check(f'cal-{count}-CSV-commands-follow-the-series-geometry',[(int(r[2]),int(r[3])) for r in rows]==cmds(count))
                check(f'cal-{count}-expected-shift-x-minus-16-per-20-y-plus-16-per-18',all(int(r[4])==round(-16*int(r[2])/20) and int(r[5])==round(16*int(r[3])/18) for r in rows))
                check(f'cal-{count}-missing-NEF-fails-cleanly-as-E10',int(rows[0][-1])==10 and word(f,'z7_pmg_state')==3 and word(f,'z7_pmg_error')==10 and word(f,'z7_pcm_request')==0)
                check(f'cal-{count}-file-named-after-the-first-frame',next(iter(files)).endswith('_%04d.CSV'%int(rows[0][1])))
                check(f'cal-{count}-measuring-frees-all-memory-and-closes-files',sorted(f.heap_live.values())==base_heap and not f.sound_handles and f.heap_peak<64<<20)
            f=restore();choose(f,0,1);trigger(f);tick(f,4)
            check('cal-4-shot-group-is-not-measured',word(f,'z7_pcm_runs')==0 and not psc(f) and word(f,'z7_pmg_ready')==1)
        elif a.only=='precap-copy':
            precap_checks(f,restore,check,tick,word,symbols)
            precap_copy_checks(f,restore,check,tick,word,symbols)
        elif a.only=='release':
            release_checks()
        out.write_text(json.dumps(dict(passed=True,count=len(checks),checks=checks,section=a.only,module_sha256=m['module_sha256'],
                                       host_main_sha256=h['main_payload_sha256'],camera_access=False,card_written=False),indent=2)+'\n',encoding='utf-8')
        print(json.dumps(dict(passed=True,checks=len(checks),section=a.only)));return
    f.call(0x1049d133)
    check('original-NEF-row-writes-quality-501-to-one',f.properties[0x501]==1 and f.quality_writes==[1])
    check('original-quality-converter-identifies-NEF-only',f.call(0x104a6443,0,1,0)==13)
    f=restore();choose(f,0,1)
    check('mode-menu-does-not-write-quality',not f.quality_writes)
    trigger(f)
    check('single-worker-selects-RAW-and-restores-original-JPEG',f.quality_writes==[1,0] and f.properties[0x501]==0 and len(f.fires)==4 and not word(f,'z7_pn_raw_owned'))
    f=restore();f.properties[0x501]=1;choose(f,0,1);trigger(f)
    check('existing-RAW-quality-never-rewritten',not f.quality_writes and len(f.fires)==4)
    f=restore();f.properties[0x501]=3;choose(f,0,0);trigger(f);tick(f,32)
    check('series-retains-RAW-until-mode-Off',f.quality_writes==[1] and f.properties[0x501]==1)
    choose(f,0,2);tick(f)
    check('Off-restores-original-RAW-plus-JPEG',f.quality_writes==[1,3] and f.properties[0x501]==3)
    f=restore();choose(f,0,0);tick(f);f.properties[0x501]=2;tick(f)
    check('external-quality-change-cancels-without-overwriting-user',word(f,'z7_pn_mode')==0 and f.properties[0x501]==2 and f.quality_writes==[1] and not f.fires)
    f=restore();f.quality_reject=1;choose(f,0,1);trigger(f);tick(f)
    check('RAW-refusal-disables-before-sensor-or-release',not f.requests and not f.fires and word(f,'z7_pn_mode')==0 and word(f,'z7_pn_raw_error')==1 and f.properties[0x501]==0)
    f=restore();f.quality_reject=1;f.quality_partial=True;choose(f,0,1);trigger(f);tick(f)
    check('partial-RAW-refusal-restores-before-rearm',not f.requests and not f.fires and f.quality_writes==[1,0] and f.properties[0x501]==0)
    f=restore();f.quality_reject=0;choose(f,0,1);trigger(f);tick(f,5)
    check('failed-quality-restore-is-latched-without-repeated-writes',word(f,'z7_pn_raw_error')==2 and f.quality_writes==[1,0])
    choose(f,0,1);check('failed-quality-restore-prevents-rearm',word(f,'z7_pn_mode')==0)
    f=restore();f.properties[0x501]=99;choose(f,0,1);trigger(f)
    check('unknown-quality-refuses-without-movement-or-write',not f.requests and not f.fires and not f.quality_writes and word(f,'z7_pn_mode')==0)
    f=restore()
    check('shutter-callback-table-derived-from-Nikon-registration-code',f.read(0xa238c140+4)==0x10062a37 and f.read(0xa238c140+12)==0x100609d9)
    check('native-input-slot-published',f.read(0xa238c1b4)==(f.base+symbols['z7_pn_input_dispatch']|1) and word(f,'z7_pn_input_ready')==1)
    f.call(f.base+symbols['z7_pn_input_dispatch'],2|4|0x4000)
    check('mode-Off-preserves-normal-full-down-up-and-other-events',f.input_forwarded==[2,4,0x4000] and not word(f,'z7_pn_full_pending'))
    f=restore();choose(f,0,0);f.call(f.base+symbols['z7_pn_input_dispatch'],1)
    check('half-press-forwarded-without-queuing-pixel-group',f.input_forwarded==[1] and not word(f,'z7_pn_full_pending'))
    f.call(f.base+symbols['z7_pn_input_dispatch'],2)
    f.call(f.base+symbols['z7_pn_input_dispatch'],2)
    check('full-press-queues-once-without-native-capture-or-worker-work',word(f,'z7_pn_full_pending')==1 and word(f,'z7_pn_input_requests')==1 and not f.requests and not f.fires and f.input_forwarded==[1])
    choose(f,0,2);f.call(f.base+symbols['z7_pn_input_dispatch'],4)
    check('Off-cancels-pending-and-owned-full-release-stays-consumed',not word(f,'z7_pn_full_pending') and not word(f,'z7_pn_full_owned') and f.input_forwarded==[1])
    f.call(f.base+symbols['z7_pn_input_dispatch'],8)
    check('half-up-always-reaches-Nikon-so-it-never-stays-half-pressed',f.input_forwarded==[1,8] and not f.nikon_half_pressed())
    f=restore();choose(f,0,1);trigger(f)
    check('post-capture-VR-handback-does-not-stop-the-group',len(f.fires)==4 and word(f,'z7_pn_job_error')==0 and
          all(x['state']==0x40 for x in f.fires))
    for count_index,count in enumerate((4,8)):
        f=restore();f.hold_noise=19;choose(f,1,count_index);choose(f,0,1);trigger(f);tick(f,40)
        check(f'camera-hold-noise-19-completes-{count}-frames-and-restores',f.hold_reads>=count*3 and len(f.fires)==count and
              all(x['state']==0x40 for x in f.fires) and word(f,'z7_pn_job_error')==0 and f.properties[0x501]==0 and not word(f,'z7_pn_job_active'))
    f=restore();f.hold_noise=40;choose(f,0,1);trigger(f);tick(f,40)
    check('hold-noise-beyond-tolerance-never-fires-and-restores',not f.fires and f.properties[0x501]==0 and not word(f,'z7_pn_job_active'))
    f=restore();f.ok_after=1;choose(f,0,1);trigger(f);f.u.mem_write(0xa1f90ab8,bytes(4));tick(f,5)
    check('physical-OK-during-group-cancels-after-first-frame',len(f.fires)==1 and word(f,'z7_pn_ok_cancels')==1 and
          word(f,'z7_pn_mode')==0 and f.properties[0x501]==0 and not word(f,'z7_pn_job_active'))
    f=restore();f.ok_after=0;choose(f,0,1);trigger(f);f.u.mem_write(0xa1f90ab8,bytes(4));tick(f,5)
    check('physical-OK-in-settle-cancels-before-any-frame',not f.fires and word(f,'z7_pn_mode')==0 and not word(f,'z7_pn_job_active'))
    f=restore();choose(f,0,1);trigger(f);tick(f,3)
    check('watch-ends-once-VR-is-normal',word(f,'z7_vm_stage')==3)
    choose(f,1,1);put(f,'z7_settings_view',7)
    check('shot-count-can-change-seconds-after-a-group',word(f,'z7_pm_count_index')==1 and labels(f).get(239)=='8')
    f=restore();f.centre_noise=True;choose(f,0,1);trigger(f);tick(f,40)
    check('noisy-centre-still-restores-settings-once-VR-is-normal',f.noise_reads>=20 and len(f.fires)==4 and word(f,'z7_pn_job_error')==0 and
          f.properties[0x501]==0 and not word(f,'z7_pn_raw_owned') and not word(f,'z7_pn_job_active'))
    put(f,'z7_settings_view',7);check('noisy-centre-shows-Off-not-Reboot','Off' in labels(f).values() and 'Reboot' not in labels(f).values())
    f=restore();choose(f,0,1);trigger(f)
    check('full-press-cycle-forwards-half-down-and-up-and-owns-only-full',f.input_forwarded[:2]==[1,8] and
          not any(x&6 for x in f.input_forwarded) and not f.nikon_half_pressed() and len(f.fires)==4)
    f=restore();choose(f,0,1)
    for bit in (1,8,1,8):f.call(f.base+symbols['z7_pn_input_dispatch'],bit)
    check('half-press-and-release-never-arms-a-group',f.input_forwarded==[1,8,1,8] and not word(f,'z7_pn_full_pending') and not word(f,'z7_pn_input_requests'))
    f=restore();choose(f,0,1)
    for bit in (1,2):f.call(f.base+symbols['z7_pn_input_dispatch'],bit)
    for bit in (4,8):f.call(f.base+symbols['z7_pn_input_dispatch'],bit)
    for bit in (1,2,4,8):f.call(f.base+symbols['z7_pn_input_dispatch'],bit)
    check('second-press-while-armed-is-consumed-but-half-stays-balanced',f.input_forwarded==[1,8,1,8] and word(f,'z7_pn_input_requests')==1 and not f.nikon_half_pressed())
    f=restore();f.u.mem_write(0xa238c1b4,struct.pack('<I',0x10001));f.call(f.base+symbols['z7_pn_input_publish'])
    check('input-publication-never-overwrites-foreign-owner',f.read(0xa238c1b4)==0x10001)
    f=restore()
    photo=0xa1833548+0x29*44
    meta=f.read(photo+40);controls=f.read(meta+12);maps=f.read(meta+16)
    check('photo-menu-preserves-all-33-native-controls',bytes(f.u.mem_read(controls,33*28))==bytes(f.u.mem_read(0x113ec730,33*28)))
    check('photo-menu-preserves-all-33-native-maps',bytes(f.u.mem_read(maps,33*4))==bytes(f.u.mem_read(0x114384c8,33*4)))
    check('photo-menu-adds-one-row-with-native-eight-row-viewport',f.read(meta+20)==0x00080022)
    f.call(f.base+symbols['z7_pn_photo_open'])
    check('photo-entry-opens-pixel-root',word(f,'z7_settings_view')==7 and word(f,'z7_pn_photo_origin')==1)
    f.call(f.base+symbols['sm_back_event'])
    check('photo-entry-Back-pops-to-parent',f.back_request==0x3a1 and word(f,'z7_pn_photo_origin')==0)
    f=restore();choose(f,3,0)
    put(f,'z7_settings_view',7);press(f,3)
    f.call(f.base+symbols['sm_pn_interval_down'])
    check('numeric-interval-clamps-at-zero',word(f,'z7_pn_interval_draft')==0)
    for _ in range(35):f.call(f.base+symbols['sm_pn_interval_up'])
    check('numeric-interval-clamps-at-thirty',word(f,'z7_pn_interval_draft')==30)
    f.call(f.base+symbols['sm_back_event'])
    check('numeric-interval-cancel-preserves-committed-value',word(f,'z7_pn_interval_index')==0)
    choose(f,3,17);check('numeric-interval-supports-non-preset-seventeen',word(f,'z7_pn_interval_index')==17)
    f=restore()
    tick(f,3);check('boot-Off-no-VR-or-capture',not f.requests and not f.fires and word(f,'z7_pn_mode')==0)
    put(f,'z7_settings_view',7);lab=labels(f)
    check('six-Nikon-root-labels',[lab.get(231+i) for i in range(6)]==['Pixel shift shooting mode','Number of shots','Delay','Interval until next shot','Options','Starting storage folder'])
    check('Nikon-title',lab.get(230)=='Pixel shift shooting')
    choose(f,0,1);check('single-mode-selects-without-arming',word(f,'z7_pn_mode')==2 and not word(f,'z7_pm_requested'))
    choose(f,1,1);check('eight-shot-menu-selection',word(f,'z7_pm_count_index')==1 and labels(f).get(239)=='8')
    choose(f,2,0);check('ten-second-delay-selection',word(f,'z7_pn_delay_index')==5)
    choose(f,3,3);check('three-second-interval-selection',word(f,'z7_pn_interval_index')==3)
    put(f,'z7_settings_view',7);press(f,4);check('options-default-Off',labels(f).get(231)=='AE bracketing' and labels(f).get(239)=='*')
    press(f,0);check('AE-opens-shot-count-and-increment',word(f,'z7_settings_view')==15 and labels(f).get(231)=='Number of shots' and labels(f).get(232)=='Increment')
    press(f,0);f.call(f.base+symbols['sm_pn_interval_up']);press(f,0);press(f,2)
    check('AE-Done-commits-five-groups',word(f,'z7_pn_ae_enabled')==1 and word(f,'z7_pn_ae_count')==6)
    choose(f,4,1)
    check('Options-Off-disables-AE',word(f,'z7_pn_ae_enabled')==0)
    press(f,5);check('folder-checkboxes-default-Off',labels(f).get(231)=='New folder' and labels(f).get(238)=='[ ]' and labels(f).get(239)=='[ ]')
    check('folder-entry-focuses-New-folder',f.read(OBJECT+22)&0xffff==0)
    press(f,1);check('reset-numbering-requires-new-folder',word(f,'z7_pn_reset_numbering')==0)
    press(f,0);press(f,1)
    check('folder-checkboxes-toggle-without-card-actions',word(f,'z7_pn_new_folder')==1 and word(f,'z7_pn_reset_numbering')==1 and not f.folder_calls)
    f.call(f.base+symbols['sm_back_event']);check('folder-Back-restores-correct-root-row',word(f,'z7_settings_view')==7 and f.read(OBJECT+22)&0xffff==5)
    f=restore();tick(f,5);check('no-default-preference-write',PIXPREF not in f.sound_files)
    choose(f,1,1);choose(f,2,0);choose(f,3,3);tick(f,5)
    check('count-delay-interval-saved',f.sound_files.get(PIXPREF)==preference(1|5<<4|3<<8))
    n=word(f,'z7_pn_saves');choose(f,0,1);tick(f,5)
    check('mode-never-persisted',word(f,'z7_pn_saves')==n and f.sound_files.get(PIXPREF)==preference(1|5<<4|3<<8))
    for index,count in enumerate((4,8,16,32)):
        f=restore();choose(f,1,index);choose(f,0,1);trigger(f)
        check(f'{count}-exact-capture-count',len(f.fires)==count)
        expected=[]
        for k in range(count):
            cx,cy=CORNERS[k&3];px,py=CORNERS[(k>>2)&3] if count>=16 else (0,0)
            expected.append((0x40,[-4*(20*cx+10*px),-4*(18*cy+9*py),-4*(18*cy+9*py)]))
        check(f'{count}-positions-correct',[(r['state'],r['target']) for r in f.fires]==expected)
        check(f'{count}-single-mode-automatically-Off',word(f,'z7_pn_mode')==0)
        check(f'{count}-centres-and-restores',moves(f)[-1]==CENTRE and len(f.d2_calls)==1)
        tick(f,32);trigger(f);check(f'{count}-Off-does-not-repeat',len(f.fires)==count)
    f=restore();choose(f,0,0);trigger(f);tick(f,32)
    check('series-mode-remains-On',word(f,'z7_pn_mode')==1 and len(f.fires)==4)
    tick(f,2);check('series-needs-new-trigger',len(f.fires)==4)
    trigger(f);check('series-new-trigger-captures-second-group',len(f.fires)==8)
    f=restore();choose(f,2,0);choose(f,0,1);trigger(f)
    check('selected-delay-at-least-ten-seconds',f.fire_times[0]>=10000)
    f=restore();choose(f,2,5);choose(f,3,5);choose(f,0,1);trigger(f)
    check('zero-delay-keeps-Z7-minimum-settling',f.fire_times[0]>=7500)
    check('five-second-interval-is-minimum',all(b-a>=5000 for a,b in zip(f.fire_times,f.fire_times[1:])))
    f=restore();f.processing_per_frame=2000;choose(f,3,30);choose(f,0,1);trigger(f)
    # The <=100 ms poll plus final native telemetry read add 110 ms in this
    # fixture. The injected 2000 ms processing must not be added again.
    processing_intervals=[b-a for a,b in zip(f.fire_times,f.fire_times[1:])]
    check('interval-uses-real-clock-including-capture-processing',len(f.fires)==4 and all(30000<=d<30200 for d in processing_intervals))
    f=restore();f.clock_offset=0xfffffc18;choose(f,3,5);choose(f,0,1);trigger(f)
    check('millisecond-clock-wrap-preserves-four-frames-and-interval',len(f.fires)==4 and all(b-a>=5000 for a,b in zip(f.fire_times,f.fire_times[1:])))
    f=restore();put(f,'z7_pn_new_folder',1);put(f,'z7_pn_reset_numbering',1);choose(f,0,0);trigger(f)
    check('folder-created-once-before-any-sensor-move',f.folder_calls==[dict(reset=1,moves=0)] and len(f.fires)==4)
    tick(f,32);trigger(f);check('series-creates-a-new-folder-for-each-group',len(f.folder_calls)==2 and len(f.fires)==8)
    f=restore();put(f,'z7_pn_new_folder',1);f.folder_admission=0;choose(f,0,1);trigger(f)
    check('folder-unavailable-aborts-without-moving-or-firing',not moves(f) and not f.fires and not f.folder_calls and word(f,'z7_pn_mode')==0)
    f=restore();put(f,'z7_pn_new_folder',1);f.folder_code=0x04390089;choose(f,0,1);trigger(f)
    check('native-folder-failure-aborts-without-moving-or-firing',not moves(f) and not f.fires and len(f.folder_calls)==1)
    f=restore();choose(f,0,0);f.off_after=1;trigger(f)
    check('Off-cancels-active-series-and-restores',len(f.fires)==1 and moves(f)[-1]==CENTRE and len(f.d2_calls)==1 and word(f,'z7_pn_mode')==0)
    f=restore();choose(f,0,1);f.lose_hold_frame=1;trigger(f)
    check('lost-hold-aborts-and-clears-single-mode',len(f.fires)==1 and moves(f)[-1]==CENTRE and word(f,'z7_pn_mode')==0)
    f=restore();choose(f,0,1);f.codes=[0,0xd];trigger(f)
    check('refused-capture-aborts-restores-and-disables',len(f.fires)==2 and len(f.d2_calls)==1 and word(f,'z7_pn_mode')==0)
    release_checks()
    f=restore();choose(f,0,1);f.u.mem_write(0xa18237c6,bytes([1]));trigger(f)
    check('menu-playback-guard-does-not-arm',not f.fires and not f.requests)
    for index,count in enumerate((4,8,16,32)):
        f=restore();put(f,'z7_pn_ae_enabled',1);choose(f,1,index);choose(f,0,1);trigger(f)
        expected=[(3,tv,48,120,0) for tv in (72,96,48) for _ in range(count)]
        check(f'AE-{count}-each-group-holds-one-exposure',f.exposures==expected)
        log=decode(f.sound_files[LOG])
        check(f'AE-{count}-all-groups-have-distinct-complete-key-sets',len(log['groups'])==3 and all(g['complete'] and len(g['file_keys'])==count for g in log['groups']) and len(set(log['file_keys']))==3*count)
        check(f'AE-{count}-centres-restores-each-group-and-exposure',len(f.d2_calls)==3 and f.properties[0x204]==72 and not word(f,'z7_pn_exposure_owned') and word(f,'z7_pn_mode')==0)
    f=restore();put(f,'z7_pn_ae_enabled',1);put(f,'z7_pn_ae_count',8);choose(f,1,3);choose(f,0,1);trigger(f)
    log=decode(f.sound_files[LOG])
    check('AE-nine-by-thirty-two-captures-288-files',len(f.fires)==288 and len(log['file_keys'])==288 and len(set(log['file_keys']))==288 and len(log['groups'])==9)
    check('AE-largest-log-retains-final-frame-beyond-byte-index',any(e['phase']==7 and e['poll']==288 for e in log['entries']) and log['entries_used']<4608)
    # In-camera merge v1: exact files recorded per group, menu, worker job.
    f=restore();choose(f,0,1);trigger(f);tick(f,3)
    check('merge-records-the-completed-4-shot-group-files',word(f,'z7_pmg_ready')==1 and
          [word(f,'z7_pmg_keys')] and all(f.read(f.base+symbols['z7_pmg_keys']+4*i)==((114<<14)|(8678+i))<<5 for i in range(4)))
    put(f,'z7_settings_view',7);lab=labels(f)
    check('root-row-7-is-In-camera-merge-showing-Ready','In-camera merge' in lab.values() and ('Ready' in lab.values() or 'Rdy' in lab.values()))
    press(f,6)
    check('merge-page-names-the-exact-files',word(f,'z7_settings_view')==18 and 'DSC_8678-8681' in labels(f).values())
    merge_ready=snapshot(f);heap_before=dict(f.heap_live)
    press(f,0);tick(f)
    check('merge-with-missing-files-fails-cleanly-without-output',word(f,'z7_pmg_state')==3 and word(f,'z7_pmg_error')==10 and
          not any(k.startswith('A:'+chr(92)+'PS_') for k in f.sound_files) and f.heap_live==heap_before and not f.sound_handles)
    f=merge_ready()
    pc=json.loads(a.merge_result.read_text())['core'];plans=pc['plans'];frames=[]
    for i,nef in enumerate(a.merge_nefs):
        # Keep the header plus the rows pass 2 needs for its first band (a
        # two-row halo above, the band, two below); every NEF's strip offset
        # differs with its preview sizes.
        data=nef.read_bytes()
        u16=lambda o:struct.unpack_from('<H',data,o)[0];u32=lambda o:struct.unpack_from('<I',data,o)[0]
        def entry(ifd,tag):
            return next(ifd+2+12*j for j in range(u16(ifd)) if u16(ifd+2+12*j)==tag)
        raw_ifd=u32(u32(entry(u32(4),0x14a)+8)+4);strip=u32(entry(raw_ifd,0x111)+8)
        f.sound_files[NEF_DIR+'DSC_%04d.NEF'%(8678+i)]=data[:strip+(8+plans[i][1]-2+12)*14512]
        frames.append([strip,*pc['black'],*pc['gain']])
    f.measure=(0,frames,plans)
    press(f,0)
    check('merge-start-shows-running',word(f,'z7_pmg_state')==1 and word(f,'z7_pmg_request')==1)
    try:tick(f)
    except Exception:
        from unicorn.arm_const import UC_ARM_REG_PC,UC_ARM_REG_LR
        pc,lr=f.u.reg_read(UC_ARM_REG_PC),f.u.reg_read(UC_ARM_REG_LR)
        near=lambda a:min(((a-(f.base+v)),k) for k,v in symbols.items() if 0<=a-(f.base+v)<0x4000) if f.base<=a<f.base+0x10000 else hex(a)
        print('MERGE-CRASH pc',hex(pc),near(pc),'lr',hex(lr),near(lr),'state',word(f,'z7_pmg_state'),'pct',word(f,'z7_pmg_percent'),
              [e for e in f.sound_events if 'PS_' in str(e) or 'DCIM' in str(e)][-4:],flush=True);raise
    tif=f.sound_files.get('A:'+chr(92)+'PS_8678.TIF',b'')
    expected=a.merge_tif.read_bytes()[:512+8*8256*6]
    if tif!=expected:
        diff=next((i for i in range(min(len(tif),len(expected))) if tif[i]!=expected[i]),None)
        print('MERGE-BAND',len(tif),len(expected),'first-diff',diff,'state',word(f,'z7_pmg_state'),'error',word(f,'z7_pmg_error'),
              'events',[e for e in f.sound_events if 'DCIM' in str(e) or 'PS_' in str(e)][-10:],flush=True)
    check('camera-build-aligned-first-band-equals-PC-core-byte-for-byte',len(tif)==len(expected) and tif==expected and
          getattr(f,'measure_calls',0)==1 and any(p_[2] or p_[3] for p_ in plans))
    check('merge-stops-cleanly-at-truncated-input-and-frees-everything',word(f,'z7_pmg_state')==3 and word(f,'z7_pmg_error')==11 and
          f.heap_live==heap_before and not f.sound_handles and f.heap_peak-sum(heap_before.values())<1600*1024)
    check('merge-reads-sequentially-without-seek',all(e[0]!='seek' for e in f.sound_events))
    f=merge_ready();f.measure=(21,[[0]*7]*4,[[0,0,0,0,1024]]*4)
    press(f,0);tick(f)
    check('alignment-refusal-shows-Err-21-and-writes-nothing',word(f,'z7_pmg_state')==3 and word(f,'z7_pmg_error')==21 and
          not any(k.startswith('A:'+chr(92)+'PS_') for k in f.sound_files) and f.heap_live==heap_before and not f.sound_handles)
    record_path='A:'+chr(92)+'Z7PSM.DAT'
    saved=f.sound_files.get(record_path,b'')
    keys=[((114<<14)|(8678+i))<<5 for i in range(4)]
    check('merge-group-record-saved-to-card-with-last-result',len(saved)==40 and struct.unpack('<6I',saved[:24])==(0x4d50375a,2,*keys) and
          struct.unpack('<2I',saved[28:36])==(3,21))
    f=load({record_path:saved});tick(f,2)
    check('last-merge-result-survives-restart',word(f,'z7_pmg_state')==3 and word(f,'z7_pmg_error')==21)
    v1=struct.pack('<6I',0x4d50375a,1,*keys);c=0x4d50375a^1
    for k in keys:c=((c^k)*0x9e3779b1)&0xffffffff
    f=load({record_path:v1+struct.pack('<I',c)});tick(f,2)
    check('version-1-record-still-loads',word(f,'z7_pmg_ready')==1 and word(f,'z7_pmg_state')==0)
    f=load({record_path:saved});tick(f,2)
    check('saved-group-survives-restart-and-is-offered',word(f,'z7_pmg_ready')==1 and
          all(f.read(f.base+symbols['z7_pmg_keys']+4*i)==keys[i] for i in range(4)))
    bad=bytearray(saved);bad[10]^=1
    f=load({record_path:bytes(bad)});tick(f,2)
    check('corrupt-group-record-is-ignored',word(f,'z7_pmg_ready')==0)
    f=restore();choose(f,1,1);choose(f,0,1);trigger(f);tick(f,3)
    check('8-shot-group-is-not-offered-in-v1',word(f,'z7_pmg_ready')==0)
    cleared=f.sound_files.get(record_path,b'')
    check('8-shot-group-clears-the-saved-record',len(cleared)==40 and struct.unpack('<4I',cleared[8:24])==(0,0,0,0))
    put(f,'z7_settings_view',7)
    check('no-group-shows-dashes',('--' in labels(f).values()))
    for mode in (0,1,2):
        f=restore();f.properties.update({0x136f:mode,0x508:1,0xb08:168});choose(f,0,1);trigger(f)
        check(f'dial-mode-{mode}-refused-before-any-write-or-move',not f.fires and not f.exposures and word(f,'z7_pn_job_error')==6 and
              not getattr(f,'mode_write_refusals',0) and not any(k in (1,0x508,0x207,0x205,0x20d,0x204) for k,_ in f.property_writes))
        check(f'dial-mode-{mode}-leaves-settings-and-shows-Use-M',all(f.properties[k]==v for k,v in {0x136f:mode,0x508:1,0x207:120,0x205:48,0x204:72}.items()) and
              not word(f,'z7_pn_exposure_owned') and word(f,'z7_pn_mode')==0)
    f=restore();choose(f,0,1);trigger(f)
    writes=[w for w in f.property_writes if w[0]==0x506]
    check('lossless-NEF-switched-to-uncompressed-for-group-then-restored',writes==[(0x506,0),(0x506,1)] and f.properties[0x506]==1 and len(f.fires)==4)
    f=restore();f.properties.update({0x507:0,0x506:2});choose(f,0,1);trigger(f)
    check('12-bit-compressed-forced-14-bit-uncompressed-then-restored',(0x507,1) in f.property_writes and f.properties[0x507]==0 and f.properties[0x506]==2 and len(f.fires)==4)
    f=restore();f.properties[0x506]=0;choose(f,0,1);trigger(f)
    check('already-uncompressed-is-never-rewritten',not any(k==0x506 for k,_ in f.property_writes) and len(f.fires)==4)
    f=restore();f.reject_property_value=(0x506,0);choose(f,0,1);trigger(f)
    check('camera-refusing-uncompressed-stops-before-any-frame',not f.fires and f.properties[0x506]==1 and word(f,'z7_pn_mode')==0)
    f=restore();f.external_exposure={0x204:60};choose(f,0,1);trigger(f)
    check('external-exposure-change-aborts-and-is-preserved',len(f.fires)==1 and f.properties[0x204]==60 and word(f,'z7_pn_mode')==0)
    f=restore();put(f,'z7_pn_ae_enabled',1);f.reject_property_value=(0x204,96);choose(f,0,1);trigger(f)
    check('between-group-exposure-refusal-prevents-next-group',len(f.fires)==4 and f.properties[0x204]==72 and decode(f.sound_files[LOG])['groups'][0]['complete'])
    f=restore();put(f,'z7_pn_ae_enabled',1);put(f,'z7_pn_ae_count',0);f.reject_property_value=(0x204,72);choose(f,0,1);trigger(f)
    check('failed-exposure-restore-latches-ownership-and-blocks-rearm',len(f.fires)==8 and word(f,'z7_pn_exposure_owned') and word(f,'z7_pn_job_error')==2 and word(f,'z7_pn_mode')==0)
    choose(f,0,1);check('failed-exposure-restore-cannot-enable-mode',word(f,'z7_pn_mode')==0)
    f=restore();put(f,'z7_pm_running',1);f.u.mem_write(0xa1f90ab8,struct.pack('<I',1));f.call(f.base+symbols['z7_pn_gui_key'],0,1,2,3)
    check('physical-J-key-callback-latches-cancellation',word(f,'z7_pm_cancel')==1 and word(f,'z7_pn_j_cancels')==1)
    f=restore();f.u.mem_write(SW0+4,struct.pack('<I',1));choose(f,0,1);trigger(f);f.u.mem_write(SW0+4,bytes(4));tick(f,5)
    check('SW0-previous-word-is-not-OK-and-never-cancels',len(f.fires)==4 and not word(f,'z7_pn_ok_cancels'))
    if 'z7_clr_hook_a' in symbols:
        colour_log_checks(f,restore,check,tick,word,symbols)
    if 'z7_pre_hook_file' in symbols:
        precap_checks(f,restore,check,tick,word,symbols)
    if 'z7_prc_card' in symbols:
        precap_copy_checks(f,restore,check,tick,word,symbols)
    if 'z7_pcp_card_take' in symbols:
        precap_v1_checks(f,restore,check,tick,word,symbols,labels,press,put)
    if 'z7_about_hash' in symbols:
        about_checks(f,restore,check,tick,word,symbols,labels,press,put,m['module_id'])
    if 'z7_waf_choice' in symbols:
        waf_checks(f,restore,check,word,labels,press,put,focus='z7_trk_step' in symbols)
    if 'z7_trk_step' in symbols:
        trk_checks(f,restore,check,word,labels,press,put,symbols)
    if 'z7_tint_root' in symbols:
        tint_checks(f,restore,check,tick,word,symbols)
    if a.warm_only:
        out.write_text(json.dumps(dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],cold_preferences_tested=False,camera_access=False),indent=2)+'\n')
        print(json.dumps(dict(passed=True,checks=len(checks),cold_preferences_tested=False)));return
    print('cold preference reloads',flush=True)
    f=load({PIXPREF:preference(1|5<<4|3<<8)})
    check('cold-reload-retains-settings-but-mode-Off',word(f,'z7_pm_count_index')==1 and word(f,'z7_pn_delay_index')==5 and word(f,'z7_pn_interval_index')==3 and word(f,'z7_pn_mode')==0)
    f=load({PIXPREF:preference(15)})
    check('invalid-config-falls-back-to-disarmed-defaults',word(f,'z7_pm_count_index')==0 and word(f,'z7_pn_delay_index')==0 and word(f,'z7_pn_mode')==0 and word(f,'z7_pn_loaded')==2)
    f=load({PIXPREF:preference(2|3<<4|6<<8,version=1)})
    check('v1-preferences-migrate-to-ten-second-delay-thirty-second-interval',word(f,'z7_pm_count_index')==2 and word(f,'z7_pn_delay_index')==5 and word(f,'z7_pn_interval_index')==30 and word(f,'z7_pn_mode')==0)
    f=load({PIXPREF:preference(1|5<<4|17<<8|1<<13|1<<14,version=3)})
    check('v3-folder-flags-and-numeric-interval-cold-load-with-mode-Off',word(f,'z7_pn_new_folder')==1 and word(f,'z7_pn_reset_numbering')==1 and word(f,'z7_pn_interval_index')==17 and word(f,'z7_pn_mode')==0)
    report=dict(passed=True,count=len(checks),checks=checks,processing_interval_ms=processing_intervals,module_sha256=m['module_sha256'],host_main_sha256=h['main_payload_sha256'],
                camera_access=False,card_written=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(passed=True,checks=len(checks))))


if __name__=='__main__':main()
