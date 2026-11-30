/* SPDX-License-Identifier: MIT. JPEG pre-capture step 2: shadow copy, original Z7 C 3.80.
 * Extends the read-only writer log (precap_log.h). Concept from JKWTCN's MIT
 * z7ii-extensions plugins/pre_capture (ring_copy_jpeg); every Z7 address
 * below was derived from the Z7 firmware:
 *   card request: count +0x7C, record n at request+0x90*n+0x20 (record word 0
 *     is the DCF id), from the Z7 card writer 0x100AAFE0;
 *   DCF id kind 0x103098CF (0 and 3 are JPEG exports, as upstream);
 *   JPEG component id 0x1026F701(mode, index), part getter
 *     0x1026F6AF(mode, record, component, parts[3]) -> 0 part, 1 none;
 *     part = {address, bytes+padding, padding} (twins of 0x104EF019 /
 *     0x104EEFC5).
 * On the first three JPEG card jobs after power-on it copies the JPEG Nikon
 * is about to write into a module buffer, before Nikon's card writer runs,
 * then lets Nikon write as usual. Nikon's memory is only read: Nikon's
 * source is cleaned (written back), never invalidated. A part outside this
 * CPU's RAM, a foreign-CPU record (+0x34 > 1), a non-JPEG kind, a size
 * mismatch or a JPEG larger than the buffer skips the copy and records why.
 * The module's worker allocates three buffers once (16 MB each, else 8 MB,
 * from the native heap), writes A:\Z7PC1.JPG .. Z7PC3.JPG and A:\Z7PRC.DAT
 * after the writers go quiet, then frees the buffers; it also frees them if
 * no JPEG arrives within ten minutes of power-on. A gate word keeps the
 * writer hook and the free from overlapping.
 */
#ifndef Z7_PRECAP_COPY_H
#define Z7_PRECAP_COPY_H
enum { PRC_COPIES=3u, PRC_PARTS=6u };
struct prc_entry {
    uint32_t seq,ms,request,count,id,kind,total,foreign,reason,parts,copied,saved;
    uint32_t part[PRC_PARTS][4];   /* component, address, bytes+padding, padding */
};
struct prc_file { uint32_t magic,version,entry_bytes,capacity,alloc_tries,copies,attempts; struct prc_entry e[PRC_COPIES]; };
static _Alignas(64) struct prc_file z7_prc;
static uint8_t *z7_prc_buf[PRC_COPIES];
static void *z7_prc_raw[PRC_COPIES];
volatile uint32_t z7_prc_capacity,z7_prc_ready,z7_prc_copies,z7_prc_written,z7_prc_gate,z7_prc_freed;
enum { PRC_WINDOW_MS=600000u };
/* reason: 0 copied, 1 no buffer, 2 count, 3 record unreadable, 4 not JPEG,
 * 5 header (size/+0x1C/foreign), 6 part getter error, 7 part outside RAM or
 * oversize, 8 sizes do not add up, 9 not a JPEG start (FFD8). */
static uint32_t prc_ram(uint32_t p,uint32_t n) { return p>=0xa0000000u && p<0xb0000000u && n<=0xb0000000u-p; }
__attribute__((noinline)) static uint32_t z7_prc_copy(struct prc_entry *e,uint8_t *dst,uint32_t request)
{
    uint32_t n=PRE_W(request+0x7cu);
    e->count=n;
    if (!n || n>8u) return 2;
    uint32_t record=request+0x90u*n+0x20u;
    if (!pre_ram(record,0x40u)) return 3;
    uint32_t id=PRE_W(record),kind=VM_F(0x103098cfu,uint32_t,uint32_t)(id);
    e->id=id;e->kind=kind;
    if (kind!=0u && kind!=3u) return 4;
    uint32_t total=PRE_W(record+0x18u);
    e->total=total;e->foreign=PRE_W(record+0x34u);
    if (PRE_W(record+0x1cu) || total<8u || total>z7_prc_capacity || e->foreign>1u) return 5;
    uint32_t sum=0,off=0;
    for (uint32_t i=0;i<PRC_PARTS;++i) {
        uint32_t comp=VM_F(0x1026f701u,uint32_t,uint32_t,uint32_t)(kind,i),part[3]={0,0,0};
        uint32_t r=VM_F(0x1026f6afu,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t *)(kind,record,comp,part);
        if (r==1u) continue;
        if (r) return 6;
        struct prc_entry *x=e;
        if (x->parts<PRC_PARTS) { x->part[x->parts][0]=comp;x->part[x->parts][1]=part[0];x->part[x->parts][2]=part[1];x->part[x->parts][3]=part[2]; }
        ++x->parts;
        if (part[1]<part[2]) return 7;
        uint32_t bytes=part[1]-part[2];
        if (!prc_ram(part[0],bytes) || bytes>total-sum || part[2]>total-sum-bytes || part[2]>512u) return 7;
        VM_F(0x101e9f39u,void,const void *,uint32_t)((const void *)(uintptr_t)part[0],bytes);
        const volatile uint8_t *src=(const volatile uint8_t *)(uintptr_t)part[0];
        for (uint32_t k=0;k<bytes;++k) dst[off+k]=src[k];
        off+=bytes;
        for (uint32_t k=0;k<part[2];++k) dst[off+k]=0;
        off+=part[2];sum+=bytes+part[2];
    }
    if (sum!=total) return 8;
    if (dst[0]!=0xffu || dst[1]!=0xd8u) return 9;
    e->copied=total;
    return 0;
}
/* Card-writer hook, before Nikon's handler, on Nikon's task. */
__attribute__((noinline)) static void z7_prc_card(uint32_t flags,uint32_t request)
{
    if (!(flags&1u) || !__atomic_load_n(&z7_prc_ready,__ATOMIC_ACQUIRE) || !pre_ram(request,0x200u)) return;
    uint32_t open=0;
    if (!__atomic_compare_exchange_n(&z7_prc_gate,&open,1u,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return;
    uint32_t i=z7_prc_copies;
    if (i>=PRC_COPIES) { __atomic_store_n(&z7_prc_gate,0u,__ATOMIC_RELEASE);return; }
    ++z7_prc.attempts;
    struct prc_entry *e=&z7_prc.e[i];
    e->seq=z7_pre_events;e->ms=z7_pn_now();e->request=request;
    e->reason=z7_prc_buf[i] ? z7_prc_copy(e,z7_prc_buf[i],request) : 1u;
    __atomic_store_n(&z7_prc_copies,i+1u,__ATOMIC_RELEASE);
    __atomic_store_n(&z7_prc_gate,0u,__ATOMIC_RELEASE);
}
static void *z7_prc_alloc(uint32_t bytes,void **raw)
{
    *raw=VM_F(0x1016fe39u,void *,uint32_t,uint32_t)(bytes+192u,0);
    return *raw ? (void *)(((uintptr_t)*raw+63u)&~(uintptr_t)63u) : 0;
}
static const char *const z7_prc_names[PRC_COPIES]={"A:\\Z7PC1.JPG","A:\\Z7PC2.JPG","A:\\Z7PC3.JPG"};
static uint32_t z7_prc_write(const char *path,const void *data,uint32_t bytes)
{
    uint32_t fd=VM_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(path,0),actual=0,r=0;
    if ((int32_t)fd<0) return 1;
    for (const uint8_t *p=data;bytes && !r;) {
        uint32_t n=bytes>0x40000u ? 0x40000u : bytes;
        VM_F(0x101e9f39u,void,const void *,uint32_t)(p,n);
        r=VM_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,p,n,&actual);
        if (!r && actual!=n) r=1;
        p+=n;bytes-=n;
    }
    uint32_t closed=VM_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
    return r || closed;
}
/* Close the gate for good, then return the buffers to Nikon's heap. */
static void z7_prc_release(void)
{
    uint32_t open=0;
    if (!__atomic_compare_exchange_n(&z7_prc_gate,&open,2u,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) return;
    __atomic_store_n(&z7_prc_ready,0u,__ATOMIC_RELEASE);
    for (uint32_t i=0;i<PRC_COPIES;++i) {
        if (z7_prc_raw[i]) VM_F(0x1016fe4bu,void,void *)(z7_prc_raw[i]);
        z7_prc_raw[i]=0;z7_prc_buf[i]=0;
    }
    z7_prc_freed=1;
}
/* Module worker: allocate once, then save each finished copy (after the
 * writers have been quiet, as the log does). */
__attribute__((noinline)) static void z7_prc_worker(uint32_t quiet)
{
    if (!z7_prc_ready && !z7_prc_freed && (z7_pre_installed&2u)) {
        static const uint32_t sizes[2]={16u<<20,8u<<20};
        for (uint32_t s=0;s<2u && !z7_prc_capacity;++s) {
            ++z7_prc.alloc_tries;
            uint32_t ok=1;
            for (uint32_t i=0;i<PRC_COPIES;++i) {
                z7_prc_buf[i]=z7_prc_alloc(sizes[s],&z7_prc_raw[i]);
                if (!z7_prc_buf[i]) ok=0;
            }
            if (ok) { z7_prc_capacity=sizes[s];break; }
            for (uint32_t i=0;i<PRC_COPIES;++i) {
                if (z7_prc_raw[i]) VM_F(0x1016fe4bu,void,void *)(z7_prc_raw[i]);
                z7_prc_raw[i]=0;z7_prc_buf[i]=0;
            }
        }
        z7_prc.capacity=z7_prc_capacity;
        __atomic_store_n(&z7_prc_ready,1u,__ATOMIC_RELEASE);
    }
    if (z7_prc_freed) return;
    uint32_t done=__atomic_load_n(&z7_prc_copies,__ATOMIC_ACQUIRE);
    if (!done && z7_pn_now()>=PRC_WINDOW_MS) { z7_prc_release();return; }
    if (!quiet || done==z7_prc_written) return;
    for (uint32_t i=z7_prc_written;i<done;++i) {
        struct prc_entry *e=&z7_prc.e[i];
        if (!e->reason) e->saved=z7_prc_write(z7_prc_names[i],z7_prc_buf[i],e->copied) ? 2u : 1u;
    }
    z7_prc.magic=0x4352375au;z7_prc.version=1;z7_prc.entry_bytes=sizeof(struct prc_entry);z7_prc.copies=done;
    if (!z7_prc_write("A:\\Z7PRC.DAT",&z7_prc,sizeof(z7_prc))) z7_prc_written=done;
    if (z7_prc_written==PRC_COPIES) z7_prc_release();
}
#endif
