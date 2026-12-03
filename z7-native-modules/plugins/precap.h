/* SPDX-License-Identifier: MIT. JPEG pre-capture v1, original Z7 C 3.80.
 * Concept from JKWTCN's MIT z7ii-extensions plugins/pre_capture (Z7 II): while
 * the shutter is half-pressed the module runs a continuous burst and keeps
 * each JPEG in its own RAM ring instead of letting Nikon write it; a full
 * press saves the frames from the chosen time before it. Every Z7 address
 * below was derived from the Z7 C 3.80 firmware; none is a Z7 II address.
 *
 * Burst: Nikon's release call 0x101ECFB0(request, callback), the same call
 * pixel shift uses on the camera. Request {mode 0, destination 0 (camera
 * setting), no AF, +8 = 1 continuous, frames 8}: the capture call stores +8
 * as its continuous flag (0x101ED28C, read with release mode 0x1319) as on
 * the Z7 II, and Nikon's own remote burst (0x10520ED4) fills the same layout.
 * Z7_PCP_OWNED instead uses AF selector 2 (the upstream normal request) and
 * owns the physical half-press lifecycle, avoiding a competing native body
 * capture. It calls the stock SDK; no admission predicate is bypassed.
 * Stop: 0x101ED3DF(&mode), which stops only while the capture state byte
 * (0xA18B83C0, read by 0x101EDEF7) reports a continuous burst (2).
 *
 * Hold-back: the card task dispatcher (slot 0xA23435E4, stock 0x100AB0AB)
 * is wrapped by z7_pcp_card_take below. Outside a pre-capture burst the
 * stock dispatcher runs with every register as received. During one it does what the stock dispatcher
 * and card writer (0x100AB0AA, 0x100AAFE0) do - writer lock 0xA2343644,
 * the writer's checks, result byte entry+0x8C, lease release
 * 0x10129155(owner[+0x330+4n], 0xE), count to 0, done notify
 * [0xA188D798](0x041A0002, 0), request flags +0x78 |= 2, aux 0x100AAE78,
 * unlock, done event 0xA234362C - except for the export 0x10324568 that
 * writes the file: instead the JPEG (Nikon's part getter 0x1026F6AF) is
 * copied into a ring slot. Any check or copy that fails runs Nikon's own
 * writer instead, so that frame is written as usual. Only single-file JPEG
 * jobs are held (count 1, DCF kind 0 or 3); a multi-file request (NEF+JPEG)
 * or any non-JPEG job is left to Nikon and ends holding for the burst.
 *
 * Full press during the burst: consumed (Nikon does not start a second
 * capture), the ring freezes and later jobs go to Nikon's writer while the
 * button stays down. Release: stop, wait for the writers, then write the
 * held frames whose card job arrived within the window before the press to
 * the path Nikon reserved for them (file object 0x103F7D6D / path
 * 0x103F80CF / release 0x103F7A4D; else A:\PC_nnnn.JPG) with the
 * camera-proven file calls 0x1027C0DB / 0x1027C049 / 0x1027BFCD, then (as
 * upstream) invalidate and refresh that id's metadata. Other held frames are
 * dropped and their file numbers rolled back (Z7_PCP_BOOKKEEPING, below).
 *
 * Not like upstream: a CPU block copy instead of DMA, and saved frames are
 * plain file writes rather than Nikon's still-file finalizer, so camera
 * playback may still list them only after a power cycle. Log A:\Z7PCAP.DAT.
 */
#ifndef Z7_PRECAP_H
#define Z7_PRECAP_H
#ifndef Z7_PRECAP_LOG
#error pre-capture builds on the writer log (precap_log.h)
#endif
enum {
    PCP_OFF=0u, PCP_IDLE=1u, PCP_RUNNING=2u, PCP_FROZEN=3u, PCP_STOPPING=4u,
    PCP_SLOTS=8u, PCP_SLOT_BYTES=16u<<20, PCP_MIN_SLOTS=3u, PCP_PARTS=6u,
    PCP_FRAMES=64u, PCP_GENS=16u, PCP_MAX_RUN_MS=30000u, PCP_STOP_WAIT_MS=10000u,
    PCP_QUIET_MS=600u,
    PCP_E_MEMORY=1u, PCP_E_REFUSED=2u, PCP_E_MIXED=3u, PCP_E_STOP=4u,
    /* frame states */
    PCF_EMPTY=0u, PCF_HELD=1u, PCF_SAVED=2u, PCF_SAVE_FAILED=3u, PCF_DROPPED=4u
};
#define PCP_STATE 0xa188d78cu
#define PCP_LOCK 0xa2343644u
#define PCP_DONE_EVENT 0xa234362cu
#define PCP_CAPTURE_STATE 0xa18b83c0u
#define PCP_RELEASE_SLOT (0xa238ba48u+0x38u*4u)
#define PCP_SW0 0xa1f90aa4u
/* Nikon's DCF bookkeeping (Z7 twins of upstream's calls, matched instruction
 * by instruction): reservation rollback 0x1031DCD4 (Z7 II 0x105070FC),
 * metadata invalidate 0x103F815A (0x10567FFE), metadata refresh 0x1035FE92
 * (0x1055E1A0). Each is called only if its first two instruction words are
 * the stock ones. Build with Z7_PCP_BOOKKEEPING 0 for v1 behaviour. */
#ifndef Z7_PCP_BOOKKEEPING
#define Z7_PCP_BOOKKEEPING 1
#endif
#define PCP_ROLLBACK 0x1031dcd5u
#define PCP_INVALIDATE 0x103f815bu
#define PCP_REFRESH 0x1035fe93u
static const uint16_t z7_pcp_windows[5]={0,300,500,700,1000};
struct z7_pcp_request { uint8_t mode,destination,af_mode,sub; uint32_t af,continuous,wordc,frames; };
_Static_assert(sizeof(struct z7_pcp_request)==0x14,"pre-capture request");
#ifdef Z7_PCP_OWNED
/* Upstream normal H* request: AF selector 2, handled by Nikon's SDK. */
static const struct z7_pcp_request z7_pcp_request={0,0,2,0,0,1,0,8};
#else
static const struct z7_pcp_request z7_pcp_request={0,0,0,0,0,1,0,8};
#endif
/* One record per held frame, newest last (ring of 64). */
struct pcp_frame { uint32_t gen,ms,id,bytes,slot,copy_ms,state,save; };
/* save: bits 0-3 path (1 Nikon's, 2 PC_nnnn), 4-7 write error, bit 8 metadata
 * refreshed, bit 9 refresh failed, bit 12 reservation rolled back. */
struct pcp_gen { uint32_t gen,start_ms,result,press_ms,stop_ms,end_ms,held,passed,saved,failed,first_id,last_id,window_ms,flags,rolled_back,refreshed;
#ifdef Z7_PCP_AF
    uint32_t checks[5],af_raw,af_allowed,prepare;
#elif defined(Z7_PCP_OWNED)
    uint32_t checks[5],half_owned,half_downs,half_ups;
#endif
};
/* Version 3 appends the heap probe: per slot size tried (16/12/8/6/4 MB) how
 * many blocks Nikon's heap gave (up to 9), and how many JPEGs were larger
 * than the chosen slot (left to Nikon). */
enum { PCP_SIZES=5u };
static const uint8_t z7_pcp_sizes_mb[PCP_SIZES]={16,12,8,6,4};
struct pcp_file {
    uint32_t magic,version,frame_bytes,gen_bytes,slots,slot_bytes,alloc_tries,generations,
        held,passed,refusals,events,last_event,errors,frames;
    struct pcp_gen g[PCP_GENS];
    struct pcp_frame f[PCP_FRAMES];
    uint32_t probe[PCP_SIZES][2],too_big,reserved;
#ifdef Z7_PCP_POOL
    /* Version 4: free 16 MB blocks in pool 0x10 before leasing, whether
     * Nikon's 87 MB block was free before and after, the pool base. */
    uint32_t pool_free16,pool_big_before,pool_big_after,pool_base;
#endif
#ifdef Z7_PCP_OWNED
    uint32_t half_downs,half_ups,release_pending,early_fulls;
    /* Version 7 (camera run Dec 2, aa9ef65c: no half-press was ever owned and
     * nothing was logged): every half callback the input hook sees, with the
     * reasons it was not owned and the raw input words, newest last (ring of
     * 16). kind: 1 half-down, 2 half-up. why: bit per failed check (see
     * z7_pcp_owned_half). Plus the hook's counters. */
    uint32_t input_ready,dispatches,half_seen,idle_entries;
    struct pcp_half { uint32_t seq,ms,kind_why,sw0,body,busy,misc,fef3; } half[16];
    /* Version 8 (camera run Dec 2, 8c4fa639: two bursts accepted, no frame
     * held, then refusals 0x7 and a buffer that only a power cycle freed).
     * The ring is leased per burst and returned after it. Per generation:
     * Nikon's free 87 MB blocks before leasing, after leasing and after
     * returning; card jobs seen while the ring was not holding; hold attempts;
     * a bit per hold refusal reason; the first refusal's reason, its
     * n | destination<<8 | kind<<16, and its JPEG size. */
    struct pcp_gdiag { uint32_t big_start,big_end,not_holding,attempts,why_mask,first_why,first_detail,first_total,
        pool_start[4],pool_end[4]; } gd[PCP_GENS];
    /* Version 9 (camera run Dec 3, 97880129): Nikon's free 0x100D85F2 queues
     * a record on the pool's list at +0x24 instead of freeing it while the
     * byte at +0x20 is 0, so per-burst leases drained the pool (87 MB blocks
     * 5 -> 3 -> 1 -> Mem!). The ring is leased once again, 5 x 16 MB. Each
     * burst records the pool table words +0x20..+0x2C at start and end. */
#endif
};
static _Alignas(64) struct pcp_file z7_pcp_log;
static uint8_t *z7_pcp_buf[PCP_SLOTS];
static void *z7_pcp_raw[PCP_SLOTS];
static struct pcp_frame *z7_pcp_slot_frame[PCP_SLOTS];
volatile uint32_t z7_pcp_window_index,z7_pcp_state,z7_pcp_slots,z7_pcp_error,z7_pcp_gen,z7_pcp_hook_busy,
    z7_pcp_frozen,z7_pcp_press_ms,z7_pcp_full_owned,z7_pcp_rearm_block,z7_pcp_multi,z7_pcp_mixed,
    z7_pcp_next_slot,z7_pcp_last_job_ms,z7_pcp_stop_ms,z7_pcp_log_pending,z7_pcp_log_saves,z7_pcp_log_errors,
    z7_pcp_events,z7_pcp_last_event,z7_pcp_held,z7_pcp_passed,z7_pcp_restop_ms,z7_pcp_slot_bytes;
#ifdef Z7_PCP_OWNED
volatile uint32_t z7_pcp_half_owned,z7_pcp_half_downs,z7_pcp_half_ups,z7_pcp_release_pending,z7_pcp_early_fulls,
    z7_pcp_dispatches,z7_pcp_hold_why,z7_pcp_hold_detail,z7_pcp_hold_total;
#define PCP_REC_TOTAL 0x10u
/* Ring size: 5 x 16 MB covers the 1 s window at about 4.5 frames/s and leaves
 * Nikon more of pool 0x10 than the 8 slots did. */
#define PCP_RING_SLOTS 5u
#ifndef Z7_PCP_POOL
#error the owned build leases its ring from the image pool per burst
#endif
#define PCP_WHY(w,d) (z7_pcp_hold_why=(w),z7_pcp_hold_detail=(d))
static uint32_t z7_pcp_owned_half(uint32_t callback);
#else
#define PCP_WHY(w,d) ((void)0)
#endif
static uint32_t sm_menu_visible(void);
static struct pcp_gen *z7_pcp_cur(void) { return &z7_pcp_log.g[z7_pcp_gen%PCP_GENS]; }
static uint32_t pcp_ram(uint32_t p,uint32_t n) { return p>=0xa0000000u && p<0xb0000000u && n<=0xb0000000u-p; }
#ifdef Z7_PCP_POOL
/* Ring memory from Nikon's image pool 0x10 instead of the native heap, which
 * has only 12-16 MB free (camera run Dec 1, c24db7d1: 16 MB x0, 12 MB x1,
 * 8 MB x1, 6 MB x2, 4 MB x3). Pool 0x10 is the Z7 II's pool 0xF (the Z7
 * numbers pools one higher from 7 up; Nikon's callers ask both for the same
 * 62/60/4 MB blocks). Z7 twins of upstream's lease 0x10298BEB, free
 * 0x10298C61 and count 0x10298CBD: 0x100D85A9 (owner, pool, bytes) ->
 * record {owner, node}, node {address, capacity}; 0x100D85F3 (record, pool);
 * 0x100D8655 (pool, bytes) -> free blocks of that size (Nikon calls it
 * without a lock). Each is called only if its first two code words are the
 * stock ones. The table 0xA1F1D98C (0x68 per pool) gives the pool's address
 * range (+4 base, +8 size; emulator: 0xB5F00000, 0x1CDD6000, 28 free 16 MB
 * blocks after boot). The ring leaves at least three blocks of its slot size
 * free, and never takes the last 87 MB block Nikon checks for (0x10125A12). */
#define PCP_POOL 0x10u
#define PCP_POOL_TABLE 0xa1f1d98cu
#define PCP_POOL_BIG 0x56ac000u
enum { PCP_POOL_KEEP=3u };
static uint32_t z7_pcp_pool_base,z7_pcp_pool_end;
static uint32_t pcp_pool_stock(void)
{
    return VM_W(0x100d85a8u)==0x41f0e92du && VM_W(0x100d85acu)==0x4680460eu &&
        VM_W(0x100d85f2u)==0x41f0e92du && VM_W(0x100d85f6u)==0x68404606u &&
        VM_W(0x100d8654u)==0x460bb570u && VM_W(0x100d8658u)==0xf7ff4604u;
}
static uint32_t pcp_pool_mem(uint32_t p,uint32_t n)
{
    return z7_pcp_pool_end && p>=z7_pcp_pool_base && p<z7_pcp_pool_end && n<=z7_pcp_pool_end-p;
}
static uint32_t pcp_pool_count(uint32_t bytes) { return VM_F(0x100d8655u,uint32_t,uint32_t,uint32_t)(PCP_POOL,bytes); }
static void pcp_pool_free(uint32_t lease) { VM_F(0x100d85f3u,uint32_t,uint32_t,uint32_t)(lease,PCP_POOL); }
#define PCP_SRC_OK(p,n) (pcp_ram(p,n) || pcp_pool_mem(p,n))
/* Pool 0x10's table words +0x20..+0x2C: the byte at +0x20 decides whether
 * 0x100D85F2 frees at once or queues on the list at +0x24 (log v9). */
#ifdef Z7_PCP_OWNED
static void pcp_pool_words(uint32_t *w) { for (uint32_t i=0;i<4u;++i) w[i]=VM_W(PCP_POOL_TABLE+PCP_POOL*0x68u+0x20u+4u*i); }
#endif
#else
#define PCP_SRC_OK(p,n) pcp_ram(p,n)
#endif
static uint32_t z7_pcp_window_ms(void) { return z7_pcp_windows[z7_pcp_window_index<5u ? z7_pcp_window_index : 0u]; }
static uint32_t z7_pcp_holding(void)
{
    uint32_t s=__atomic_load_n(&z7_pcp_state,__ATOMIC_ACQUIRE);
    return (s==PCP_RUNNING || s==PCP_STOPPING) && !__atomic_load_n(&z7_pcp_frozen,__ATOMIC_ACQUIRE) && !z7_pcp_mixed;
}

/* ---- Nikon's card task ---- */
/* Copy n bytes: 32 bytes per step (eight word loads and stores) once source
 * and destination share their word alignment, else byte by byte. */
typedef uint32_t __attribute__((may_alias)) pcp_word;
__attribute__((noinline)) static void z7_pcp_move(uint8_t *dst,const uint8_t *src,uint32_t n)
{
    if (!(((uintptr_t)dst^(uintptr_t)src)&3u)) {
        while (n && ((uintptr_t)src&3u)) { *dst++=*src++;--n; }
        pcp_word *d=(pcp_word *)(void *)dst;const pcp_word *s=(const pcp_word *)(const void *)src;
        for (;n>=32u;n-=32u,d+=8,s+=8) {
            uint32_t a=s[0],b=s[1],c=s[2],e=s[3],f=s[4],g=s[5],h=s[6],k=s[7];
            d[0]=a;d[1]=b;d[2]=c;d[3]=e;d[4]=f;d[5]=g;d[6]=h;d[7]=k;
        }
        for (;n>=4u;n-=4u) *d++=*s++;
        dst=(uint8_t *)d;src=(const uint8_t *)s;
    }
    while (n--) *dst++=*src++;
}
/* Copy the JPEG of a single-file job (record, DCF kind) into dst. */
__attribute__((noinline)) static uint32_t z7_pcp_copy(uint32_t record,uint32_t kind,uint8_t *dst,uint32_t *bytes)
{
#ifdef Z7_PCP_OWNED
    /* Camera run Dec 3 (97880129, Z7PRE.DAT): in the card record (request
     * +0x90*n+0x20) the JPEG size is +0x10, equal byte for byte to the file
     * written (DSC_8852-8855), and +0x14 is always 0. +0x18/+0x1C/+0x34 hold
     * other values (0x81FE.., 0x3D9FA.., 0 or 0xFFFFFFFF), so the earlier
     * offsets refused every JPEG. Nikon's part getter still supplies the
     * parts; their sum must equal this size and start with FFD8. */
    uint32_t total=PRE_W(record+PCP_REC_TOTAL);
    if (total>z7_pcp_slot_bytes) { ++z7_pcp_log.too_big;return 5; }
    if (PRE_W(record+PCP_REC_TOTAL+4u) || total<8u) return 10;
#else
    uint32_t total=PRE_W(record+0x18u);
    if (total>z7_pcp_slot_bytes) { ++z7_pcp_log.too_big;return 5; }
    if (PRE_W(record+0x1cu) || total<8u || PRE_W(record+0x34u)>1u) return 5;
#endif
    uint32_t sum=0;
    for (uint32_t i=0;i<PCP_PARTS;++i) {
        uint32_t comp=VM_F(0x1026f701u,uint32_t,uint32_t,uint32_t)(kind,i),part[3]={0,0,0};
        uint32_t r=VM_F(0x1026f6afu,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t *)(kind,record,comp,part);
        if (r==1u) continue;
        if (r || part[1]<part[2]) return 6;
        uint32_t n=part[1]-part[2];
        if (!PCP_SRC_OK(part[0],n) || n>total-sum || part[2]>total-sum-n || part[2]>512u) return 7;
        VM_F(0x101e9f39u,void,const void *,uint32_t)((const void *)(uintptr_t)part[0],n);
        z7_pcp_move(dst+sum,(const uint8_t *)(uintptr_t)part[0],n);
        for (uint32_t k=0;k<part[2];++k) dst[sum+n+k]=0;
        sum+=n+part[2];
    }
    if (sum!=total) return 8;
    if (dst[0]!=0xffu || dst[1]!=0xd8u) return 9;
    *bytes=total;return 0;
}
/* The stock card writer 0x100AAFE0 with its export replaced by the copy.
 * Returns 1 when the job was held and answered, 0 to run Nikon's writer. */
__attribute__((noinline)) static uint32_t z7_pcp_hold(uint32_t request)
{
    PCP_WHY(0u,0u);
#ifdef Z7_PCP_OWNED
    z7_pcp_hold_total=0;
#endif
    if (!pre_ram(request,0x4740u) || PRE_W(request+4u)) { PCP_WHY(1u,0u);return 0; }
    uint32_t owner=PRE_W(request+0xcu),n=PRE_W(request+0x7cu);
    if (n>1u) { PCP_WHY(2u,n);z7_pcp_multi=request;__atomic_store_n(&z7_pcp_mixed,1u,__ATOMIC_RELEASE);return 0; }
    if (z7_pcp_multi==request) { PCP_WHY(3u,n);z7_pcp_multi=0;return 0; }
    if (n!=1u || !pre_ram(owner,0x340u)) { PCP_WHY(4u,n);return 0; }
    uint32_t context=PRE_W(owner+0x3a4u);
    if (!pcp_ram(context,0x24a0u) || *(volatile uint8_t *)(uintptr_t)(context+0xa3u)) { PCP_WHY(5u,n);return 0; }
    uint8_t destination=*(volatile uint8_t *)(uintptr_t)(context+0x249eu);
    if ((destination && destination!=2u) || !PRE_W(owner+0x330u)) { PCP_WHY(6u,n|(uint32_t)destination<<8);return 0; }
    uint32_t entry=request+0x90u*n-0x10u,record=entry+0x30u,id=PRE_W(record);
    uint32_t kind=VM_F(0x103098cfu,uint32_t,uint32_t)(id);
    if (kind!=0u && kind!=3u) {
        PCP_WHY(7u,n|(uint32_t)destination<<8|kind<<16);
        __atomic_store_n(&z7_pcp_mixed,1u,__ATOMIC_RELEASE);return 0;
    }
    uint32_t slot=z7_pcp_next_slot<z7_pcp_slots ? z7_pcp_next_slot : 0u;   /* no divide helper */
    struct pcp_frame *old=z7_pcp_slot_frame[slot];
    if (old && old->state==PCF_HELD) old->state=PCF_DROPPED;
    z7_pcp_slot_frame[slot]=0;
    uint32_t start=z7_pn_now(),bytes=0;
#ifdef Z7_PCP_OWNED
    if (!z7_pcp_slots || !z7_pcp_buf[slot]) { PCP_WHY(8u,n|(uint32_t)destination<<8|kind<<16);return 0; }
    { uint32_t c=z7_pcp_copy(record,kind,z7_pcp_buf[slot],&bytes);
      if (c) { PCP_WHY(16u+c,n|(uint32_t)destination<<8|kind<<16|(PRE_W(record+PCP_REC_TOTAL)>>20)<<24);
               z7_pcp_hold_total=PRE_W(record+PCP_REC_TOTAL);return 0; } }
#else
    if (z7_pcp_copy(record,kind,z7_pcp_buf[slot],&bytes)) return 0;
#endif
    /* Stock writer from here, minus the export (0x10324568). */
    if (!VM_F(0x103f7defu,uint32_t,uint32_t)(id)) VM_F(0x102d8919u,uint32_t,uint32_t)(PRE_W(PCP_STATE+0x20u));
    *(volatile uint8_t *)(uintptr_t)(entry+0x8cu)=0;
    uint32_t lease=owner+0x330u+4u*n;
    VM_F(0x10129155u,void,uint32_t,uint32_t)(PRE_W(lease),0xeu);
    PRE_W(lease)=0;
    PRE_W(request+0x7cu)=0;
    VM_F(PRE_W(PCP_STATE+0xcu),void,uint32_t,uint32_t)(0x041a0002u,0);
    PRE_W(request+0x78u)|=2u;
    uint32_t seq=z7_pcp_log.frames++;
    struct pcp_frame *f=&z7_pcp_log.f[seq%PCP_FRAMES];
    f->gen=z7_pcp_gen;f->ms=start;f->id=id;f->bytes=bytes;f->slot=slot;
    f->copy_ms=z7_pn_now()-start;f->save=0;f->state=PCF_HELD;
    z7_pcp_slot_frame[slot]=f;z7_pcp_next_slot=slot+1u;
    struct pcp_gen *g=z7_pcp_cur();
    if (!g->held) g->first_id=id;
    g->last_id=id;++g->held;++z7_pcp_held;
    return 1;
}
/* Card dispatcher hook (precap_log.h), on Nikon's card task: returns 0 to
 * let the hook jump to the stock dispatcher with every register as received,
 * or 1 after doing the dispatcher's work itself for a pre-capture job. */
__attribute__((used,noinline)) uint32_t z7_pcp_card_take(uint32_t flags)
{
    if (!(flags&1u)) return 0;
    __atomic_add_fetch(&z7_pcp_hook_busy,1u,__ATOMIC_ACQ_REL);
    if (!z7_pcp_holding()) {
        if (__atomic_load_n(&z7_pcp_state,__ATOMIC_ACQUIRE)>=PCP_RUNNING) {
            ++z7_pcp_cur()->passed;++z7_pcp_passed;
#ifdef Z7_PCP_OWNED
            ++z7_pcp_log.gd[z7_pcp_gen%PCP_GENS].not_holding;
#endif
        }
        z7_pcp_last_job_ms=z7_pn_now();
        __atomic_sub_fetch(&z7_pcp_hook_busy,1u,__ATOMIC_ACQ_REL);
        return 0;
    }
    VM_F(0x101c345du,void,uint32_t)(PCP_LOCK);
    uint32_t request=PRE_W(PCP_STATE+0x18u);
#ifdef Z7_PCP_OWNED
    struct pcp_gdiag *gd=&z7_pcp_log.gd[z7_pcp_gen%PCP_GENS];++gd->attempts;
#endif
    if (!z7_pcp_hold(request)) {
        ++z7_pcp_cur()->passed;++z7_pcp_passed;
#ifdef Z7_PCP_OWNED
        gd->why_mask|=1u<<(z7_pcp_hold_why&31u);
        if (!gd->first_why) { gd->first_why=z7_pcp_hold_why;gd->first_detail=z7_pcp_hold_detail;gd->first_total=z7_pcp_hold_total; }
#endif
        VM_F(0x100aafe1u,uint32_t,uint32_t)(request);
    }
    VM_F(0x100aae79u,void,uint32_t)(PRE_W(PCP_STATE+0x18u));
    VM_F(0x101c344du,void,uint32_t,uint32_t)(PCP_LOCK,0x32u);
    z7_pcp_last_job_ms=z7_pn_now();
    __atomic_sub_fetch(&z7_pcp_hook_busy,1u,__ATOMIC_ACQ_REL);
    VM_F(0x10170be9u,void,uint32_t,uint32_t)(PCP_DONE_EVENT,1u);
    return 1;
}

/* ---- input task (from z7_pn_input_dispatch) ---- */
static uint32_t z7_pcp_full_down(void)
{
#ifdef Z7_PCP_OWNED
    if (z7_pcp_half_owned && z7_pcp_state!=PCP_RUNNING) {
        /* A quick full edge must not start an ordinary competing capture. */
        __atomic_store_n(&z7_pcp_full_owned,1u,__ATOMIC_RELEASE);
        z7_pcp_rearm_block=1;++z7_pcp_early_fulls;z7_pcp_log_pending=1;return 1;
    }
#endif
    if (__atomic_load_n(&z7_pcp_state,__ATOMIC_ACQUIRE)!=PCP_RUNNING || z7_pcp_mixed) return 0;
    z7_pcp_press_ms=z7_pn_now();
    __atomic_store_n(&z7_pcp_full_owned,1u,__ATOMIC_RELEASE);
    __atomic_store_n(&z7_pcp_frozen,1u,__ATOMIC_RELEASE);
    return 1;
}
static uint32_t z7_pcp_full_up(void) {
    uint32_t owned=__atomic_exchange_n(&z7_pcp_full_owned,0u,__ATOMIC_ACQ_REL);
#ifdef Z7_PCP_OWNED
    if (owned) __atomic_fetch_or(&z7_pcp_release_pending,4u,__ATOMIC_RELEASE);
#endif
    return owned;
}

/* ---- capture task: release progress (record only) ---- */
static uint32_t z7_pcp_callback(uint32_t event,const uint32_t *arg,uint32_t c,uint32_t d)
{
    (void)arg;(void)c;(void)d;
    __atomic_store_n(&z7_pcp_last_event,event,__ATOMIC_RELEASE);
    __atomic_add_fetch(&z7_pcp_events,1u,__ATOMIC_RELEASE);
    return 0;
}

/* ---- module worker ---- */
static void z7_pcp_free(void)
{
    for (uint32_t i=0;i<PCP_SLOTS;++i) {
#ifdef Z7_PCP_POOL
        if (z7_pcp_raw[i]) pcp_pool_free((uint32_t)(uintptr_t)z7_pcp_raw[i]);
#else
        if (z7_pcp_raw[i]) VM_F(0x1016fe4bu,void,void *)(z7_pcp_raw[i]);
#endif
        z7_pcp_raw[i]=0;z7_pcp_buf[i]=0;z7_pcp_slot_frame[i]=0;
    }
    z7_pcp_slots=0;
}
/* Up to eight slots of the largest size (16/12/8/6/4 MB) that gives at least
 * three, always keeping one more block of that size free for Nikon. Camera
 * run Nov 30 (ae4a681f): 16 MB gave fewer than three. Every size tried is
 * logged with the number of blocks the heap gave. */
#ifdef Z7_PCP_POOL
/* Lease up to eight blocks while more than three of this size stay free and
 * Nikon's 87 MB block (if it was free) stays free. Any lease whose record or
 * node does not look as expected is given straight back. */
static uint32_t z7_pcp_alloc_size(uint32_t bytes,uint32_t *raw_blocks)
{
    uint32_t n=0,big=z7_pcp_log.pool_big_before;
#ifdef Z7_PCP_OWNED
    while (n<PCP_RING_SLOTS && pcp_pool_count(bytes)>PCP_POOL_KEEP) {
#else
    while (n<PCP_SLOTS && pcp_pool_count(bytes)>PCP_POOL_KEEP) {
#endif
        uint32_t lease=VM_F(0x100d85a9u,uint32_t,uint32_t,uint32_t,uint32_t)((uint32_t)(uintptr_t)&z7_pcp_log,PCP_POOL,bytes);
        if (!lease) break;
        uint32_t node=pcp_ram(lease,8u) && VM_W(lease)==(uint32_t)(uintptr_t)&z7_pcp_log ? VM_W(lease+4u) : 0u;
        uint32_t address=pcp_ram(node,8u) ? VM_W(node) : 0u,capacity=node ? VM_W(node+4u) : 0u;
        if (!address || capacity<bytes || !pcp_pool_mem(address,bytes) || (big && !pcp_pool_count(PCP_POOL_BIG))) {
            pcp_pool_free(lease);break;
        }
        z7_pcp_raw[n]=(void *)(uintptr_t)lease;z7_pcp_buf[n]=(uint8_t *)(uintptr_t)address;++n;
    }
    *raw_blocks=n;z7_pcp_slots=n;
    if (n<PCP_MIN_SLOTS) { z7_pcp_free();return 0; }
    return 1;
}
#else
static uint32_t z7_pcp_alloc_size(uint32_t bytes,uint32_t *raw_blocks)
{
    uint32_t n=0;
    for (;n<PCP_SLOTS+1u;++n) {
        void *raw=VM_F(0x1016fe39u,void *,uint32_t,uint32_t)(bytes+192u,0);
        if (!raw) break;
        if (n==PCP_SLOTS) { VM_F(0x1016fe4bu,void,void *)(raw);++n;break; }
        z7_pcp_raw[n]=raw;z7_pcp_buf[n]=(uint8_t *)(((uintptr_t)raw+63u)&~(uintptr_t)63u);
    }
    *raw_blocks=n;
    if (n<=PCP_SLOTS) {   /* heap ran out: give the last slot back as headroom */
        if (n) { --n;VM_F(0x1016fe4bu,void,void *)(z7_pcp_raw[n]);z7_pcp_raw[n]=0;z7_pcp_buf[n]=0; }
    } else n=PCP_SLOTS;
    z7_pcp_slots=n;
    if (n<PCP_MIN_SLOTS) { z7_pcp_free();return 0; }
    return 1;
}
#endif
static uint32_t z7_pcp_alloc(void)
{
    ++z7_pcp_log.alloc_tries;
#ifdef Z7_PCP_POOL
    {
        uint32_t entry=PCP_POOL_TABLE+PCP_POOL*0x68u,base=VM_W(entry+4u),size=VM_W(entry+8u);
        z7_pcp_pool_base=base;z7_pcp_pool_end=0;
        if (!pcp_pool_stock() || !base || !size || size>0xffffffffu-base) return 0;
        z7_pcp_pool_end=base+size;z7_pcp_log.pool_base=base;
        z7_pcp_log.pool_free16=pcp_pool_count(16u<<20);
        z7_pcp_log.pool_big_before=pcp_pool_count(PCP_POOL_BIG);
    }
    uint32_t ok=0;
    for (uint32_t i=0;i<PCP_SIZES && !ok;++i) {
        uint32_t bytes=(uint32_t)z7_pcp_sizes_mb[i]<<20,got=0;
        ok=z7_pcp_alloc_size(bytes,&got);
        z7_pcp_log.probe[i][0]=z7_pcp_sizes_mb[i];z7_pcp_log.probe[i][1]=got;
        if (ok) { z7_pcp_slot_bytes=bytes;z7_pcp_next_slot=0; }
    }
    z7_pcp_log.pool_big_after=pcp_pool_count(PCP_POOL_BIG);
    if (!ok) z7_pcp_slot_bytes=0;
    return ok;
#endif
    for (uint32_t i=0;i<PCP_SIZES;++i) {
        uint32_t bytes=(uint32_t)z7_pcp_sizes_mb[i]<<20,got=0,ok=z7_pcp_alloc_size(bytes,&got);
        z7_pcp_log.probe[i][0]=z7_pcp_sizes_mb[i];z7_pcp_log.probe[i][1]=got;
        if (ok) { z7_pcp_slot_bytes=bytes;z7_pcp_next_slot=0;return 1; }
    }
    z7_pcp_slot_bytes=0;
    return 0;
}
static uint32_t z7_pcp_half_now(void) { return !!(VM_W(PCP_SW0)&0xa0000000u); }
#ifdef Z7_PCP_OWNED
/* Camera run Dec 2 (28f200dc, log v7): the switch word lags the input
 * callbacks. At every half-down callback it still read released (0x200), and
 * at every half-up it still read pressed. Holds of about 4 s matched the
 * owner's 2 s half + 1 s full presses, and Nikon's input words were clear at
 * the down edge and set at the up edge. While pre-capture owns the press, the
 * owned flag (set at half-down, cleared at half-up) is the held state. */
#define PCP_HELD() (!!z7_pcp_half_owned)
#else
#define PCP_HELD() z7_pcp_half_now()
#endif
static uint32_t z7_pcp_ready(void)
{
    return
#ifdef Z7_PCP_OWNED
        z7_pcp_half_owned && !z7_pcp_release_pending &&
#endif
        PCP_HELD() && !z7_pcp_rearm_block && !z7_pn_mode && !z7_pn_busy() &&
        VM_W(0xa201d510u)==0u && !*(volatile uint8_t *)(uintptr_t)0xa18237c6u && !sm_menu_visible() &&
        VM_F(0x1016fef3u,uint32_t,uint32_t)(0x576u)==1u &&
        !*(volatile uint8_t *)(uintptr_t)PCP_CAPTURE_STATE && !VM_W(PCP_RELEASE_SLOT) &&
        (z7_pre_installed&2u) && PRE_W(PRE_SLOT_CARD)!=PRE_NATIVE_CARD;
}
#ifdef Z7_PCP_OWNED
/* Record one half callback (diagnostics, log version 7). */
static void z7_pcp_half_note(uint32_t kind,uint32_t why)
{
    struct pcp_file *l=&z7_pcp_log;
    uint32_t n=l->half_seen++;
    struct pcp_half *h=&l->half[n%16u];
    h->seq=n+1u;h->ms=z7_pn_now();h->kind_why=(kind<<28)|(why&0x0fffffffu);
    h->sw0=VM_W(PCP_SW0);h->body=VM_W(0xa238c22cu);h->busy=VM_W(0xa238c284u);
    h->misc=(z7_pcp_state&0xffu)|((z7_pcp_window_index&0xffu)<<8)|((z7_pcp_error&0xffu)<<16)|
        ((uint32_t)*(volatile uint8_t *)(uintptr_t)PCP_CAPTURE_STATE<<24);
    h->fef3=VM_F(0x1016fef3u,uint32_t,uint32_t)(0x576u);
    z7_pcp_log_pending=1;
}
static uint32_t z7_pcp_owned_half(uint32_t callback)
{
    if (callback==0x100609d9u) {
        uint32_t owned=__atomic_exchange_n(&z7_pcp_half_owned,0u,__ATOMIC_ACQ_REL);
        z7_pcp_half_note(2u,owned ? 0u : 1u);
        if (!owned) return 0;
        ++z7_pcp_half_ups;z7_pcp_log_pending=1;
        __atomic_fetch_or(&z7_pcp_release_pending,8u,__ATOMIC_RELEASE);return 1;
    }
    if (callback!=0x10062a53u) return 0;
    if (z7_pcp_half_owned) { z7_pcp_half_note(1u,1u<<20);return 1; }
    if (z7_pcp_release_pending) {
        /* A new physical cycle cannot overtake the previous deferred up.
         * Swallow this short cycle and require another fresh press. */
        z7_pcp_half_note(1u,1u<<21);
        ++z7_pcp_half_downs;z7_pcp_rearm_block=1;
        __atomic_store_n(&z7_pcp_half_owned,1u,__ATOMIC_RELEASE);return 1;
    }
    /* Own only a fresh press with an allocated, idle ring. A forwarded down
     * always keeps its native up, even if pre-capture is enabled mid-press.
     * Each failed check sets one bit of why (log version 7). Bit 5 (switch
     * word not yet pressed) is recorded but does not refuse: the word lags
     * the callback (camera run Dec 2). */
    uint32_t why=
        (z7_pcp_state!=PCP_IDLE)<<0 | (!z7_pcp_window_index)<<1 | (!!z7_pcp_error)<<2 |
        (!!z7_pcp_release_pending)<<3 | (!!z7_pcp_rearm_block)<<4 | (!z7_pcp_half_now())<<5 |
        (!!(VM_W(PCP_SW0)&0x40000000u))<<6 | (!!z7_pn_mode)<<7 | (!!z7_pn_busy())<<8 |
        (!!VM_W(0xa201d510u))<<9 | (!!*(volatile uint8_t *)(uintptr_t)0xa18237c6u)<<10 |
        (!!sm_menu_visible())<<11 | (VM_F(0x1016fef3u,uint32_t,uint32_t)(0x576u)!=1u)<<12 |
        (!!*(volatile uint8_t *)(uintptr_t)PCP_CAPTURE_STATE)<<13 | (!!VM_W(PCP_RELEASE_SLOT))<<14 |
        (!!VM_W(0xa238c22cu))<<15 | (!!VM_W(0xa238c284u))<<16 |
        (!(z7_pre_installed&2u))<<17 | (PRE_W(PRE_SLOT_CARD)==PRE_NATIVE_CARD)<<18;
    z7_pcp_half_note(1u,why);
    if (why&~(1u<<5)) return 0;
    ++z7_pcp_half_downs;
    __atomic_store_n(&z7_pcp_half_owned,1u,__ATOMIC_RELEASE);return 1;
}
static void z7_pcp_owned_release(void)
{
    if (!z7_pcp_release_pending || z7_pcp_half_owned || z7_pcp_full_owned ||
        z7_pcp_state==PCP_RUNNING || z7_pcp_state==PCP_FROZEN || z7_pcp_state==PCP_STOPPING ||
        *(volatile uint8_t *)(uintptr_t)PCP_CAPTURE_STATE || VM_W(PCP_RELEASE_SLOT) ||
        z7_pcp_hook_busy || *(volatile uint8_t *)(uintptr_t)(PCP_STATE+1u)) return;
    uint32_t flags=__atomic_exchange_n(&z7_pcp_release_pending,0u,__ATOMIC_ACQ_REL);
    if (flags) VM_F(0x1005f757u,void,uint32_t)(flags);
}
#endif
static uint32_t z7_pcp_write(const char *path,const uint8_t *data,uint32_t bytes)
{
    uint32_t fd=VM_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(path,0),actual=0,r=0;
    if ((int32_t)fd<0) return 1;
    while (bytes && !r) {
        uint32_t n=bytes>0x40000u ? 0x40000u : bytes;
        VM_F(0x101e9f39u,void,const void *,uint32_t)(data,n);
        r=VM_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,data,n,&actual);
        if (!r && actual!=n) r=1;
        data+=n;bytes-=n;
    }
    uint32_t closed=VM_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
    return r || closed ? 2u : 0u;
}
/* Nikon's reserved path for this DCF id (A:\DCIM\...\xxxx.JPG), else A:\PC_nnnn.JPG.
 * Returns 1 for Nikon's path, 2 for the fallback. */
static char z7_pcp_path_buf[64];
static uint32_t z7_pcp_path(uint32_t id)
{
    uint32_t object=VM_F(0x103f7d6du,uint32_t,uint32_t)(id),used=0;
    if (object) {
        uint32_t p=VM_F(0x103f80cfu,uint32_t,uint32_t)(object),n=0;
        if (p && pcp_ram(p,64u)) {
            const volatile char *s=(const volatile char *)(uintptr_t)p;
            while (n<63u && s[n]) { z7_pcp_path_buf[n]=s[n];++n; }
            z7_pcp_path_buf[n]=0;
            used=n>=16u && n<63u && s[0]=='A' && s[1]==':' && s[2]=='\\' && s[3]=='D' &&
                (s[n-3]=='J' || s[n-3]=='j') && s[n-4]=='.';
        }
        VM_F(0x103f7a4du,void,uint32_t)(object);
    }
    if (used) return 1;
    static const char a[]="A:\\PC_";
    char *p=z7_pcp_path_buf;
    for (uint32_t i=0;a[i];++i) *p++=a[i];
    uint32_t number=(id>>5)&0x3fffu;
    for (uint32_t i=4u;i--;) { p[i]=(char)('0'+number%10u);number/=10u; }
    p+=4;*p++='.';*p++='J';*p++='P';*p++='G';*p=0;
    return 2;
}
static uint32_t z7_pcp_bookkeeping_ok(void)
{
    return VM_W(PCP_ROLLBACK-1u)==0x43f8e92du && VM_W(PCP_ROLLBACK+3u)==0x46064ffau &&
        VM_W(PCP_INVALIDATE-1u)==0x0004b510u && VM_W(PCP_INVALIDATE+3u)==0xf678d00eu &&
        VM_W(PCP_REFRESH-1u)==0x2401b5f8u && VM_W(PCP_REFRESH+3u)==0xf7bf4605u;
}
/* Frozen generation, writers quiet: write the window in file-number order. */
__attribute__((noinline)) static void z7_pcp_save(void)
{
    struct pcp_gen *g=z7_pcp_cur();
    uint32_t window=z7_pcp_window_ms(),press=z7_pcp_press_ms;
    g->window_ms=window;
    for (;;) {
        struct pcp_frame *next=0;uint32_t slot=0;
        for (uint32_t i=0;i<z7_pcp_slots;++i) {
            struct pcp_frame *f=z7_pcp_slot_frame[i];
            if (!f || f->state!=PCF_HELD || f->gen!=z7_pcp_gen) continue;
            int32_t before=(int32_t)(press-f->ms);
            if (before>(int32_t)window) { f->state=PCF_DROPPED;continue; }
            if (!next || f->id<next->id) { next=f;slot=i; }
        }
        if (!next) break;
        uint32_t kind=z7_pcp_path(next->id);
        uint32_t r=z7_pcp_write(z7_pcp_path_buf,z7_pcp_buf[slot],next->bytes);
        next->save=kind|r<<4;
        next->state=r ? PCF_SAVE_FAILED : PCF_SAVED;
        if (r) ++g->failed; else ++g->saved;
#if Z7_PCP_BOOKKEEPING
        /* As upstream after its finalizer: the reserved id may have cached
         * "no image" metadata; invalidate it, then reload it from the file. */
        if (!r && kind==1u && z7_pcp_bookkeeping_ok()) {
            uint32_t object=VM_F(0x103f7d6du,uint32_t,uint32_t)(next->id);
            if (object) {
                VM_F(PCP_INVALIDATE,void,uint32_t)(object);
                VM_F(0x103f7a4du,void,uint32_t)(object);
            }
            uint32_t ok=VM_F(PCP_REFRESH,uint32_t,uint32_t)(next->id)==1u;
            next->save|=ok ? 0x100u : 0x200u;
            if (ok) ++g->refreshed;
        }
#endif
    }
}
static void z7_pcp_drop_all(void)
{
    for (uint32_t i=0;i<z7_pcp_slots;++i) {
        struct pcp_frame *f=z7_pcp_slot_frame[i];
        if (f && f->state==PCF_HELD) f->state=PCF_DROPPED;
    }
#if Z7_PCP_BOOKKEEPING
    /* Give back the file numbers of this burst's frames that were never
     * written (never a saved or failed one, so no file can be touched). */
    if (!z7_pcp_bookkeeping_ok()) return;
    struct pcp_gen *g=z7_pcp_cur();
    for (uint32_t k=0;k<PCP_FRAMES;++k) {
        struct pcp_frame *f=&z7_pcp_log.f[k];
        if (f->gen!=z7_pcp_gen || f->state!=PCF_DROPPED || f->save || !f->id) continue;
        VM_F(PCP_ROLLBACK,void,uint32_t)(f->id);
        f->save=0x1000u;++g->rolled_back;
    }
#endif
}
static void z7_pcp_save_log(void)
{
    struct pcp_file *l=&z7_pcp_log;
#ifdef Z7_PCP_POOL
    l->magic=0x5043375au;l->version=4;
#else
    l->magic=0x5043375au;l->version=3;
#endif
#ifdef Z7_PCP_AF
    l->version=5;
#elif defined(Z7_PCP_OWNED)
    l->version=6;l->half_downs=z7_pcp_half_downs;l->half_ups=z7_pcp_half_ups;
    l->release_pending=z7_pcp_release_pending;l->early_fulls=z7_pcp_early_fulls;
    l->version=9;l->input_ready=z7_pn_input_ready;l->dispatches=z7_pcp_dispatches;
    z7_pcp_cur()->half_downs=z7_pcp_half_downs;z7_pcp_cur()->half_ups=z7_pcp_half_ups;
#endif
    l->frame_bytes=sizeof(struct pcp_frame);l->gen_bytes=sizeof(struct pcp_gen);
    l->slots=z7_pcp_slots;l->slot_bytes=z7_pcp_slot_bytes;l->generations=z7_pcp_gen;
    l->held=z7_pcp_held;l->passed=z7_pcp_passed;l->events=z7_pcp_events;l->last_event=z7_pcp_last_event;l->errors=z7_pcp_error;
    if (z7_pcp_write("A:\\Z7PCAP.DAT",(const uint8_t *)l,sizeof(*l))) ++z7_pcp_log_errors;
    else { ++z7_pcp_log_saves;z7_pcp_log_pending=0; }
}
#ifdef Z7_PCP_AF
#include "precap_af.h"
#endif
static void z7_pcp_start(uint32_t now)
{
    ++z7_pcp_gen;
    struct pcp_gen *g=z7_pcp_cur();
    for (uint32_t i=0;i<sizeof(*g)/4u;++i) ((volatile uint32_t *)g)[i]=0;
    g->gen=z7_pcp_gen;g->start_ms=now;
    z7_pcp_frozen=0;z7_pcp_multi=0;z7_pcp_mixed=0;
    __atomic_store_n(&z7_pcp_state,PCP_RUNNING,__ATOMIC_RELEASE);
#ifdef Z7_PCP_AF
    uint32_t r=z7_pcp_af_capture();
#else
#ifdef Z7_PCP_OWNED
    g->checks[0]=VM_F(0x101edef7u,uint32_t,void)();
    g->checks[1]=VM_F(0x10061203u,uint32_t,void)(); /* body-input word */
    g->checks[2]=VM_F(0x10060e11u,uint32_t,void)(); /* AF-source mask */
    g->checks[3]=VM_F(0x10062485u,uint32_t,void)();
    g->checks[4]=VM_F(0x10060357u,uint32_t,void)();
    g->half_owned=z7_pcp_half_owned;g->half_downs=z7_pcp_half_downs;g->half_ups=z7_pcp_half_ups;
#endif
    uint32_t r=VM_F(0x101ecfb1u,uint32_t,const struct z7_pcp_request *,
        uint32_t (*)(uint32_t,const uint32_t *,uint32_t,uint32_t))(&z7_pcp_request,z7_pcp_callback);
#endif
    g->result=r;
    if (r) {
        __atomic_store_n(&z7_pcp_state,PCP_IDLE,__ATOMIC_RELEASE);
        ++z7_pcp_log.refusals;z7_pcp_rearm_block=1;g->flags|=1u;g->end_ms=now;z7_pcp_log_pending=1;
    }
}
static void z7_pcp_stop(uint32_t now)
{
    uint32_t mode=0;
    z7_pcp_stop_ms=z7_pcp_restop_ms=now;z7_pcp_cur()->stop_ms=now;
    __atomic_store_n(&z7_pcp_state,PCP_STOPPING,__ATOMIC_RELEASE);
    VM_F(0x101ed3dfu,uint32_t,const uint32_t *)(&mode);
}
__attribute__((noinline)) static void z7_pcp_worker(void)
{
#ifdef Z7_PCP_OWNED
    z7_pcp_owned_release();
#endif
    uint32_t now=z7_pn_now(),state=z7_pcp_state,want=z7_pcp_window_index!=0u;
    if (state==PCP_OFF) {
        if (want && !z7_pcp_error && (z7_pre_installed&2u)) {
            if (z7_pcp_alloc()) {
                __atomic_store_n(&z7_pcp_state,PCP_IDLE,__ATOMIC_RELEASE);
#ifdef Z7_PCP_OWNED
                ++z7_pcp_log.idle_entries;z7_pcp_log_pending=1;
#endif
            }
            else { z7_pcp_error=PCP_E_MEMORY;z7_pcp_save_log(); }   /* the heap probe is the result */
        }
        if (!want) z7_pcp_error=0;
        return;
    }
    if (state==PCP_IDLE) {
        if (!want) {   /* the card hook never touches the ring outside a burst */
            __atomic_store_n(&z7_pcp_state,PCP_OFF,__ATOMIC_RELEASE);
            z7_pcp_free();
            if (z7_pcp_log_pending) z7_pcp_save_log();
            return;
        }
        /* Re-arm only once the press is over by both measures (the switch
         * word lags; an owned press ends at its half-up callback). */
#ifdef Z7_PCP_OWNED
        if (z7_pcp_rearm_block && !z7_pcp_half_now() && !PCP_HELD()) z7_pcp_rearm_block=0;
#else
        if (z7_pcp_rearm_block && !z7_pcp_half_now()) z7_pcp_rearm_block=0;
#endif
#ifdef Z7_PCP_OWNED
        if (z7_pcp_ready()) {
            uint32_t big=pcp_pool_count(PCP_POOL_BIG);
            z7_pcp_start(now);
            struct pcp_gdiag *gd=&z7_pcp_log.gd[z7_pcp_gen%PCP_GENS];
            for (uint32_t i=0;i<sizeof(*gd)/4u;++i) ((volatile uint32_t *)gd)[i]=0;
            gd->big_start=big;pcp_pool_words(gd->pool_start);
            if (z7_pcp_state==PCP_IDLE) { gd->big_end=pcp_pool_count(PCP_POOL_BIG);pcp_pool_words(gd->pool_end); }   /* refused */
            return;
        }
#else
        if (z7_pcp_ready()) { z7_pcp_start(now);return; }
#endif
        if (z7_pcp_log_pending && now-z7_pcp_last_job_ms>=2000u) z7_pcp_save_log();
        return;
    }
    if (state==PCP_RUNNING) {
        if (__atomic_load_n(&z7_pcp_frozen,__ATOMIC_ACQUIRE)) {
            z7_pcp_cur()->press_ms=z7_pcp_press_ms;
            __atomic_store_n(&z7_pcp_state,PCP_FROZEN,__ATOMIC_RELEASE);return;
        }
        if (
#ifdef Z7_PCP_OWNED
            !want ||
#endif
            !PCP_HELD() || z7_pcp_mixed || now-z7_pcp_cur()->start_ms>=PCP_MAX_RUN_MS) {
            if (z7_pcp_mixed) { z7_pcp_cur()->flags|=2u;z7_pcp_error=PCP_E_MIXED; }
            z7_pcp_stop(now);
        }
        return;
    }
    if (state==PCP_FROZEN) {
        if (
#ifdef Z7_PCP_OWNED
            !want ||
#endif
            !__atomic_load_n(&z7_pcp_full_owned,__ATOMIC_ACQUIRE) || now-z7_pcp_press_ms>=PCP_MAX_RUN_MS) z7_pcp_stop(now);
        return;
    }
    /* PCP_STOPPING: wait for Nikon to end the burst and the writers to go quiet. */
    uint32_t capturing=*(volatile uint8_t *)(uintptr_t)PCP_CAPTURE_STATE;
    if (now-z7_pcp_stop_ms<PCP_STOP_WAIT_MS) {
        if (capturing==2u && now-z7_pcp_restop_ms>=500u) {
            uint32_t mode=0;z7_pcp_restop_ms=now;VM_F(0x101ed3dfu,uint32_t,const uint32_t *)(&mode);
        }
        if (capturing || __atomic_load_n(&z7_pcp_hook_busy,__ATOMIC_ACQUIRE) ||
            *(volatile uint8_t *)(uintptr_t)(PCP_STATE+1u) || now-z7_pcp_last_job_ms<PCP_QUIET_MS) return;
    } else {
        if (__atomic_load_n(&z7_pcp_hook_busy,__ATOMIC_ACQUIRE)) return;
        z7_pcp_cur()->flags|=4u;z7_pcp_error=PCP_E_STOP;
    }
    /* No new job can be held from here on (state leaves STOPPING first). */
    uint32_t frozen=z7_pcp_frozen;
    __atomic_store_n(&z7_pcp_state,PCP_IDLE,__ATOMIC_RELEASE);
    while (__atomic_load_n(&z7_pcp_hook_busy,__ATOMIC_ACQUIRE)) z7_vm_sleep(1);
    if (frozen) z7_pcp_save();
    z7_pcp_drop_all();
#ifdef Z7_PCP_OWNED
    z7_pcp_log.gd[z7_pcp_gen%PCP_GENS].big_end=pcp_pool_count(PCP_POOL_BIG);
    pcp_pool_words(z7_pcp_log.gd[z7_pcp_gen%PCP_GENS].pool_end);
#endif
    z7_pcp_cur()->end_ms=z7_pn_now();
    z7_pcp_frozen=0;z7_pcp_rearm_block=1;z7_pcp_log_pending=1;
}

/* ---- menu (Extras, row 3) ---- */
static void z7_pcp_menu_next(void)
{
    uint32_t s=z7_pcp_state;
    if (s!=PCP_OFF && s!=PCP_IDLE) return;
    z7_pcp_window_index=(z7_pcp_window_index+1u)%5u;
#ifdef Z7_PCP_POOL
#ifdef Z7_PCP_OWNED
    if (z7_pcp_error==PCP_E_MEMORY && !z7_pcp_slots) z7_pcp_error=0;   /* each new value tries again */
#else
    if (s==PCP_OFF && z7_pcp_error==PCP_E_MEMORY) z7_pcp_error=0;   /* each new value tries again */
#endif
#endif
}
static const char *z7_pcp_value_text(void)
{
    /* No value may be wider than "Card" (x 615-689 on the emulator frame, 75 px),
     * measured in Nikon's font with tools/measure_z7_menu_value_width.py:
     * "0.3"/"1.0" 55-56 px, "Mem!"/"JPG!" 70 px; "0.3s" and "Mem?" were 76 px. */
    static const char *const text[5]={"Off","0.3","0.5","0.7","1.0"};
    if (z7_pcp_window_index && z7_pcp_error==PCP_E_MEMORY) return "Mem!";
    if (z7_pcp_window_index && z7_pcp_error==PCP_E_MIXED) return "JPG!";
    return text[z7_pcp_window_index<5u ? z7_pcp_window_index : 0u];
}
#endif
