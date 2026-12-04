/* SPDX-License-Identifier: MIT. Live-view boost probe (Starlight View
 * research, step 1), original Z7 C 3.80.
 *
 * Upload worker A (0x100D6130, entry slot 0xA1D87FFC) sends Nikon's
 * live-view color uploads: matrix selector byte +0x3A = 1, RGB pointers 1,
 * 3 and 5, 65 nodes each (0, 64, ..., 4032, 4095 at normal settings; color
 * port camera runs 1-2). The probe relocates worker A the way color_tint.h
 * relocates worker B (technique from JKWTCN's MIT z7ii-extensions; every Z7
 * address here comes from the Z7 firmware): the copy's uploader calls go to
 * z7_lvb_upload, which gives the uploader a module copy of the root whose
 * three live tables pass through a +2 EV shoulder curve (x4 at the bottom,
 * no hard clip). Nikon's root and tables are never written.
 *
 * Probe rule: live messages alternate, the 2nd, 4th, ... are boosted, so the
 * display changes at each live upload and the log shows which camera actions
 * upload. Photo uploads (worker B) and non-live layouts go through unchanged.
 * Log: A:\Z7LVB.DAT, written by the module worker when uploads have been
 * quiet for three seconds or ten seconds have passed since the last save
 * (so the first save can follow the first upload at once), at most forty
 * times per power-on.
 */
#ifndef Z7_LV_BOOST_H
#define Z7_LV_BOOST_H
#define LVB_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define LVB_SLOT 0xa1d87ffcu
#define LVB_NATIVE 0x100d6131u
#define LVB_UPLOADER 0x100d59c7u
#define LVB_D8 0xa24f1828u      /* d8 Apply settings to live view, property 0x102C */
#define LVB_A11 0xa24f17b8u     /* a11 Low-light AF, property 0x1010 */
#define LVB_LIVE_HANDLE 0xa180b698u   /* h1: live-view uploads; h2 (+4) is the photo instance */
/* Worker A lies inside the span color_tint.h copies for worker B (same
 * FNV-1a hash) and is entered at +0x10C. Its eleven call and tail-branch
 * sites are re-pointed through absolute stubs; target 0 = uploader ->
 * z7_lvb_upload. Two are tail branches, not calls: +0x13A is a B.W and
 * +0x198 a 16-bit B, and must stay branches (a BL there breaks the live
 * path). +0x152 and +0x1C2 call 0x100D60EE inside the span: they go to the
 * native function. Map: .private/research/20261203-starlight/WORKER_A_MAP.md. */
#define LVB_SPAN_START 0x100d6024u
#define LVB_SPAN_BYTES 0x310u
#define LVB_SPAN_HASH 0xd20be832u
#define LVB_ENTRY_OFFSET 0x10cu
enum { LVB_BL=0u, LVB_BW=1u, LVB_B16=2u };
static const uint32_t lvb_calls[][3]={
    {0x13au,0x100d56edu,LVB_BW},{0x144u,0x100d6877u,LVB_BL},{0x152u,0x100d60efu,LVB_BL},
    {0x15eu,0u,LVB_BL},{0x174u,0u,LVB_BL},{0x186u,0u,LVB_BL},{0x198u,0x100d5f23u,LVB_B16},
    {0x1bau,0x100d6877u,LVB_BL},{0x1c2u,0x100d60efu,LVB_BL},{0x1ceu,0u,LVB_BL},{0x1deu,0u,LVB_BL}};
enum { LVB_CALLS=sizeof(lvb_calls)/sizeof(lvb_calls[0]) };
enum { LVB_ROOT=53u, LVB_MATRIX=176u, LVB_RGB=6u, LVB_TABLE=66u, LVB_NODES=65u,
       LVB_FIRST=16u, LVB_RING=48u, LVB_RECORDS=LVB_FIRST+LVB_RING,
       LVB_QUIET_MS=3000u, LVB_BUSY_MS=10000u, LVB_MAX_SAVES=40u };
/* +2 EV shoulder: y = 4095*4x/(4095+3x) at x = 64*i (last node 4095). */
static const uint16_t lvb_curve[LVB_NODES]={
    0,245,468,673,862,1037,1199,1349,1489,1620,1743,1858,1966,2068,2164,2254,
    2340,2422,2499,2572,2642,2709,2772,2833,2891,2946,2999,3050,3099,3146,3191,3235,
    3276,3317,3355,3393,3429,3464,3497,3530,3561,3592,3621,3650,3677,3704,3730,3756,
    3780,3804,3827,3850,3872,3893,3914,3934,3954,3973,3992,4010,4028,4046,4062,4079,4095};
struct lvb_rec {
    uint32_t ms,message,msg,code,handle,root,live,flags;   /* flags: 1 live, 2 boosted, 4 tables ok, 8 repeat call */
    uint32_t d8,a11,ptr[3];
    uint16_t node[3][6];                                   /* Nikon nodes 0,1,2,16,32,64 of tables 1,3,5 */
};
struct lvb_header {
    uint32_t magic,version,rec_bytes,messages,calls,live,boosted,passed,prepared,installed,saves,records;
};
struct lvb_log { struct lvb_header h; struct lvb_rec rec[LVB_RECORDS]; };
static _Alignas(64) struct lvb_log z7_lvb_log;
static _Alignas(64) uint8_t lvb_code[LVB_SPAN_BYTES+LVB_CALLS*8u];
static _Alignas(64) uint32_t lvb_root[2][LVB_ROOT+3u];
static _Alignas(64) uint32_t lvb_ptrs[2][8];
static _Alignas(64) uint16_t lvb_rgb[2][3][LVB_TABLE];
volatile uint32_t z7_lvb_messages,z7_lvb_calls,z7_lvb_live,z7_lvb_boosted,z7_lvb_passed,z7_lvb_prepared,
    z7_lvb_installed,z7_lvb_last_ms,z7_lvb_written,z7_lvb_saves,z7_lvb_save_errors,z7_lvb_save_ms;
/* Message being handled by worker A (set by the slot hook on its task). */
volatile uint32_t z7_lvb_msg,z7_lvb_msg_seq,z7_lvb_decided=0xffffffffu,z7_lvb_result;
__attribute__((used)) volatile uint32_t z7_lvb_target=LVB_NATIVE;
static const char z7_lvb_path[]="A:\\Z7LVB.DAT";
#ifdef Z7_STARLIGHT
/* Starlight view (photo Lv), Custom Setting d9: while ON, every live upload
 * in photo mode gets the boosted tables (movie mode byte 0xA201D4D0+0x40 is
 * 0 in photo mode). Saved in A:\Z7SLV.DAT; OFF until the file says ON,
 * and OFF whenever the d9 row could not be published. */
volatile uint32_t z7_slv_on,z7_slv_loaded,z7_slv_saves,z7_slv_errors;
volatile uint32_t z7_slv_menu=0xffffffffu;  /* 0 once the d9 row is published */
static uint32_t z7_slv_saved,z7_slv_observed,z7_slv_quiet,z7_slv_retry;
static _Alignas(64) uint32_t z7_slv_record[16];
static const char z7_slv_path[]="A:\\Z7SLV.DAT";
#define LVB_PHOTO() (!*(volatile uint8_t *)(uintptr_t)(0xa201d4d0u+0x40u))
#define LVB_WANT(live) (z7_slv_on && !z7_slv_menu && LVB_PHOTO())
#define LVB_MODE_FLAGS() ((LVB_PHOTO() ? 0u : 1u<<16)|(z7_slv_on ? 1u<<17 : 0u))
#else
#define LVB_WANT(live) ((live)&1u)
#define LVB_MODE_FLAGS() 0u
#endif

static uint32_t lvb_ram(uint32_t p,uint32_t bytes)
{
    return !(p&3u) && p>=0xa0000000u && p<0xb0000000u && bytes<=0xb0000000u-p;
}
static uint32_t lvb_node(const volatile uint16_t *t,uint32_t i) { return t[i]; }
static uint32_t lvb_boost(uint32_t v)
{
    uint32_t i=v>>6,f=v&63u;
    if (i>=LVB_NODES-1u) return lvb_curve[LVB_NODES-1u];
    return lvb_curve[i]+((((uint32_t)lvb_curve[i+1u]-lvb_curve[i])*f+32u)>>6);
}
/* Runs on worker A's task for every message, before the worker. */
__attribute__((used,noinline)) void z7_lvb_message(uint32_t msg)
{
    z7_lvb_msg=msg;
    z7_lvb_msg_seq=++z7_lvb_messages;
}
static void lvb_record(uint32_t root,uint32_t handle,uint32_t live,uint32_t flags,uint32_t r)
{
    uint32_t n=z7_lvb_calls++;
    struct lvb_rec *e=&z7_lvb_log.rec[n<LVB_FIRST ? n : LVB_FIRST+(n-LVB_FIRST)%LVB_RING];
    uint32_t msg=z7_lvb_msg;
    e->ms=z7_pn_now();e->message=z7_lvb_msg_seq;e->msg=msg;e->code=lvb_ram(msg,0x18u) ? LVB_W(msg+0x10u) : 0;
    e->handle=handle;e->root=root;e->live=live;e->flags=flags;e->d8=LVB_W(LVB_D8);e->a11=LVB_W(LVB_A11);
    for (uint32_t k=0;k<3u;++k) {
        uint32_t p=lvb_ram(r,4u*LVB_RGB) ? LVB_W(r+4u*(2u*k+1u)) : 0;
        e->ptr[k]=p;
        static const uint8_t at[6]={0,1,2,16,32,64};
        for (uint32_t j=0;j<6u;++j) e->node[k][j]=(uint16_t)(lvb_ram(p,2u*LVB_TABLE) ? lvb_node((const volatile uint16_t *)(uintptr_t)p,at[j]) : 0xffffu);
    }
    z7_lvb_last_ms=z7_pn_now();
}
/* Returns the root the uploader should receive. Runs on worker A's task. */
__attribute__((used,noinline)) uint32_t z7_lvb_root(uint32_t root,uint32_t handle)
{
    if (handle!=LVB_W(LVB_LIVE_HANDLE) || !lvb_ram(root,4u*LVB_ROOT)) { ++z7_lvb_passed;lvb_record(root,handle,0xffffffffu,0,0);return root; }
    uint32_t m=LVB_W(root+4u*21u),r=LVB_W(root+4u*25u);
    if (!lvb_ram(m,LVB_MATRIX) || (LVB_W(m+0x38u)>>16&0xffu)!=1u || !lvb_ram(r,4u*LVB_RGB)) {
        ++z7_lvb_passed;lvb_record(root,handle,0xffffffffu,0,r);return root;
    }
    if (z7_lvb_decided==z7_lvb_msg_seq) {   /* second upload of the same message: same answer */
        lvb_record(root,handle,z7_lvb_live-1u,1u|8u|(z7_lvb_result!=root ? 2u : 0u),r);
        return z7_lvb_result;
    }
    uint32_t live=z7_lvb_live++,ok=!LVB_W(r)&&!LVB_W(r+8u)&&!LVB_W(r+16u);   /* live layout: pointers 0, 2, 4 null */
    for (uint32_t k=0;k<3u && ok;++k) {
        uint32_t p=LVB_W(r+4u*(2u*k+1u));
        if (!lvb_ram(p,2u*LVB_TABLE)) ok=0;
        else for (uint32_t j=0;j<LVB_NODES;++j) if (lvb_node((const volatile uint16_t *)(uintptr_t)p,j)>4095u) { ok=0;break; }
    }
    uint32_t out=root;
    if (ok && LVB_WANT(live)) {
        uint32_t b=z7_lvb_boosted&1u;
        for (uint32_t i=0;i<LVB_ROOT;++i) lvb_root[b][i]=LVB_W(root+4u*i);
        for (uint32_t i=0;i<LVB_RGB;++i) lvb_ptrs[b][i]=LVB_W(r+4u*i);
        for (uint32_t k=0;k<3u;++k) {
            const volatile uint16_t *t=(const volatile uint16_t *)(uintptr_t)lvb_ptrs[b][2u*k+1u];
            for (uint32_t j=0;j<LVB_TABLE;++j) lvb_rgb[b][k][j]=(uint16_t)(j<LVB_NODES ? lvb_boost(lvb_node(t,j)) : lvb_node(t,j));
            lvb_ptrs[b][2u*k+1u]=(uint32_t)(uintptr_t)lvb_rgb[b][k];
        }
        lvb_root[b][25]=(uint32_t)(uintptr_t)lvb_ptrs[b];
        VM_F(0x101e9f39u,void,const void *,uint32_t)(lvb_rgb[b],sizeof(lvb_rgb[b]));
        VM_F(0x101e9f39u,void,const void *,uint32_t)(lvb_ptrs[b],sizeof(lvb_ptrs[b]));
        VM_F(0x101e9f39u,void,const void *,uint32_t)(lvb_root[b],sizeof(lvb_root[b]));
        ++z7_lvb_boosted;out=(uint32_t)(uintptr_t)lvb_root[b];
    } else if (!ok) ++z7_lvb_passed;
    z7_lvb_result=out;z7_lvb_decided=z7_lvb_msg_seq;
    lvb_record(root,handle,live,1u|(out!=root ? 2u : 0u)|(ok ? 4u : 0u)|LVB_MODE_FLAGS(),r);
    return out;
}
/* Called by the relocated worker in place of the uploader:
 * upload(handle, root, a, b). Swaps the root and jumps on, adding no stack. */
__attribute__((naked,used)) void z7_lvb_upload(void)
{
    __asm__ volatile(
        "push {r0, r1, r2, r3, r12, lr}\n"
        "mov r2, r0\n"
        "mov r0, r1\n"
        "mov r1, r2\n"
        "bl z7_lvb_root\n"
        "str r0, [sp, #4]\n"
        "pop {r0, r1, r2, r3, r12, lr}\n"
        "ldr r12, =0x100d59c7\n"
        "bx r12\n"
        ".ltorg\n");
}
/* Installed in worker A's slot: note the message, then run the worker. */
__attribute__((naked,used)) void z7_lvb_hook(void)
{
    __asm__ volatile(
        "push {r0, r1, r2, r3, r12, lr}\n"
        "bl z7_lvb_message\n"
        "pop {r0, r1, r2, r3, r12, lr}\n"
        "ldr r12, =z7_lvb_target\n"
        "ldr r12, [r12]\n"
        "bx r12\n"
        ".ltorg\n");
}
static void lvb_write_call(uint32_t site,uint32_t stub,uint32_t target,uint32_t kind)
{
    uint32_t offset=stub-(site+4u),s=(offset>>24)&1u,imm10=(offset>>12)&1023u,imm11=(offset>>1)&2047u;
    uint32_t j1=1u^(((offset>>23)&1u)^s),j2=1u^(((offset>>22)&1u)^s);
    if (kind==LVB_B16) *(volatile uint16_t *)(uintptr_t)site=(uint16_t)(0xe000u|((offset>>1)&0x7ffu));   /* b (16-bit) */
    else {
        *(volatile uint16_t *)(uintptr_t)site=(uint16_t)(0xf000u|(s<<10)|imm10);
        *(volatile uint16_t *)(uintptr_t)(site+2u)=(uint16_t)((kind==LVB_BW ? 0x9000u : 0xd000u)|(j1<<13)|(j2<<11)|imm11);
    }
    *(volatile uint16_t *)(uintptr_t)stub=0xf8dfu;*(volatile uint16_t *)(uintptr_t)(stub+2u)=0xf000u;   /* ldr.w pc,[pc] */
    *(volatile uint32_t *)(uintptr_t)(stub+4u)=target;
}
/* Module task, before the hook goes in. Returns the entry to continue at,
 * or 0 when the stock span is not the one mapped (nothing is installed). */
__attribute__((noinline)) static uint32_t z7_lvb_prepare(void)
{
    uint32_t hash=2166136261u,code=(uint32_t)(uintptr_t)lvb_code;
    for (uint32_t i=0;i<LVB_SPAN_BYTES;++i) hash=(hash^*(volatile uint8_t *)(uintptr_t)(LVB_SPAN_START+i))*16777619u;
    if (hash!=LVB_SPAN_HASH) { z7_lvb_prepared=2;return 0; }
    for (uint32_t i=0;i<LVB_SPAN_BYTES;++i) lvb_code[i]=*(volatile uint8_t *)(uintptr_t)(LVB_SPAN_START+i);
    for (uint32_t i=0;i<LVB_CALLS;++i)
        lvb_write_call(code+lvb_calls[i][0],code+LVB_SPAN_BYTES+8u*i,
                       lvb_calls[i][1] ? lvb_calls[i][1] : (uint32_t)(uintptr_t)z7_lvb_upload|1u,lvb_calls[i][2]);
    VM_F(0x101e9f39u,void,const void *,uint32_t)(lvb_code,sizeof(lvb_code));
    uint32_t zero=0;
    __asm__ volatile("dsb sy\n mcr p15,0,%0,c7,c1,0\n mcr p15,0,%0,c7,c1,6\n dsb sy\n isb sy" :: "r"(zero) : "memory");
    z7_lvb_prepared=1;
    return (code+LVB_ENTRY_OFFSET)|1u;
}
__attribute__((noinline)) static void z7_lvb_save(void)
{
    struct lvb_log *l=&z7_lvb_log;
    uint32_t calls=z7_lvb_calls;
    l->h.magic=0x564c375au;l->h.version=1;l->h.rec_bytes=sizeof(struct lvb_rec);
    l->h.messages=z7_lvb_messages;l->h.calls=calls;l->h.live=z7_lvb_live;l->h.boosted=z7_lvb_boosted;
    l->h.passed=z7_lvb_passed;l->h.prepared=z7_lvb_prepared;l->h.installed=z7_lvb_installed;l->h.saves=z7_lvb_saves;
    l->h.records=calls<LVB_RECORDS ? calls : LVB_RECORDS;
    uint32_t bytes=(uint32_t)sizeof(*l);
    VM_F(0x101e9f39u,void,const void *,uint32_t)(l,bytes);
    uint32_t fd=VM_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_lvb_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=VM_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,l,bytes,&actual);
        uint32_t closed=VM_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_lvb_save_errors; else { ++z7_lvb_saves;z7_lvb_written=calls; }
}
#ifdef Z7_STARLIGHT
static uint32_t z7_slv_check(uint32_t s) { return 0x4c53375au ^ (1u<<8) ^ s*0x9e3779b1u; }
static void z7_slv_prepare(void)
{
    z7_slv_loaded=2;
    uint32_t fd=VM_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_slv_path,0,0),actual=0;
    if ((int32_t)fd<0) { z7_slv_saved=z7_slv_observed=z7_slv_on;return; }
    VM_F(0x101e9f77u,void,void *,uint32_t)(z7_slv_record,sizeof(z7_slv_record));
    uint32_t r=VM_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_slv_record,sizeof(z7_slv_record),&actual);
    VM_F(0x101e9f77u,void,void *,uint32_t)(z7_slv_record,sizeof(z7_slv_record));
    uint32_t closed=VM_F(0x1027bfcdu,uint32_t,uint32_t)(fd),s=z7_slv_record[2];
    if (!r && !closed && actual==16u && z7_slv_record[0]==0x4c53375au && z7_slv_record[1]==1u && s<=1u &&
        z7_slv_record[3]==z7_slv_check(s)) { z7_slv_on=s;z7_slv_loaded=1; }
    z7_slv_saved=z7_slv_observed=z7_slv_on;
}
/* Saves the d9 value after it has been stable for two worker ticks. */
static void z7_slv_save_worker(void)
{
    uint32_t s=z7_slv_on;
    if (s==z7_slv_saved) return;
    if (s!=z7_slv_observed) { z7_slv_observed=s;z7_slv_quiet=0;return; }
    if (z7_slv_quiet<2u) { ++z7_slv_quiet;return; }
    if (z7_slv_retry) { --z7_slv_retry;return; }
    z7_slv_record[0]=0x4c53375au;z7_slv_record[1]=1u;z7_slv_record[2]=s;z7_slv_record[3]=z7_slv_check(s);
    VM_F(0x101e9f39u,void,const void *,uint32_t)(z7_slv_record,sizeof(z7_slv_record));
    uint32_t fd=VM_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_slv_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=VM_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_slv_record,16u,&actual);
        uint32_t closed=VM_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=16u)) r=1;
    }
    if (!r) { z7_slv_saved=s;++z7_slv_saves; } else { ++z7_slv_errors;z7_slv_retry=5; }
}
#endif
/* Module worker task: install once, only over the stock entry (it waits
 * while the slot is still 0), then save new records after three quiet
 * seconds or ten seconds after the last save. */
__attribute__((noinline)) static void z7_lvb_worker(void)
{
#ifdef Z7_STARLIGHT
    if (!z7_slv_loaded) z7_slv_prepare();
    z7_slv_save_worker();
#endif
    if (!z7_lvb_installed && LVB_W(LVB_SLOT)==LVB_NATIVE) {
        uint32_t entry=z7_lvb_prepared ? 0 : z7_lvb_prepare();
        z7_lvb_installed=entry ? 1u : 2u;
        if (entry) {
            z7_lvb_target=entry;
            __asm__ volatile("dmb sy" ::: "memory");
            LVB_W(LVB_SLOT)=(uint32_t)(uintptr_t)z7_lvb_hook|1u;
        }
    }
    if (z7_lvb_installed==2u && !z7_lvb_saves && !z7_lvb_save_errors) { z7_lvb_save();return; }   /* report a refused install */
    uint32_t n=z7_lvb_calls,now=z7_pn_now();
    if (n==z7_lvb_written || z7_lvb_saves+z7_lvb_save_errors>=LVB_MAX_SAVES) return;
    if (now-z7_lvb_last_ms>=LVB_QUIET_MS || now-z7_lvb_save_ms>=LVB_BUSY_MS) { z7_lvb_save_ms=now;z7_lvb_save(); }
}
#endif
