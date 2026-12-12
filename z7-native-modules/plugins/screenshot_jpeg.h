/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 screenshot DCF
 * writer. See notes/Z7_SCREENSHOTS_V2.md, Stage A, for stock call-site evidence.
 * Native finalizer owns abort and release after open. Never delete or return
 * a finalized identity on a later metadata failure. Always retain the BMP.
 */
#ifndef Z7_SCREENSHOT_JPEG_H
#define Z7_SCREENSHOT_JPEG_H
#include "screenshot_jpeg_codec.h"
#include "screenshot_jpeg_bindings.h"
__attribute__((used)) static const uint32_t z7_shot_jpeg_layout[]={sizeof(struct sj_workspace),
    __builtin_offsetof(struct sj_workspace,used),__builtin_offsetof(struct sj_workspace,out),
    __builtin_offsetof(struct sj_workspace,date),__builtin_offsetof(struct sj_workspace,mpf),SJ_WORK_BYTES};
static uint32_t z7_ip_still(uint32_t,uint32_t,uint32_t,uint32_t);
enum { SJ_OK=0x04390080u, SJ_EVENT=0x041e0002u, SJ_SLOT=0xa18d2750u };
enum { SJ_NONE,SJ_SAVED,SJ_GEOMETRY,SJ_WORKSPACE,SJ_GUARD,SJ_ENCODE,SJ_RESERVE,SJ_ID,
       SJ_OBJECT,SJ_PATH,SJ_COLLISION,SJ_OPEN,SJ_WRITE,SJ_FINALIZE,SJ_METADATA,SJ_NOTICE,SJ_DATE };
static volatile uint32_t z7_shot_jpeg_pending,z7_shot_jpeg_active;
static uint32_t z7_shot_jpeg_payload[3];
static char z7_shot_jpeg_path[32];
/* Called before any pose or pixel-shift bookkeeping in the existing wrapper. */
__attribute__((noinline,used)) static uint32_t z7_shot_jpeg_defer(uint32_t event,uint32_t packet)
{
    uint32_t id=__atomic_load_n(&z7_shot_jpeg_active,__ATOMIC_ACQUIRE);
    if(!id || event!=SJ_EVENT || (packet&3u) || packet<0xa0000000u || packet>0xb0000000u-12u || SHOT_W(packet)!=id)return 0;
    uint32_t expected=0;
    if(__atomic_compare_exchange_n(&z7_shot_jpeg_pending,&expected,1,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE)) {
        for(unsigned i=0;i<3;++i)z7_shot_jpeg_payload[i]=SHOT_W(packet+4*i);
        __atomic_store_n(&z7_shot_jpeg_pending,2,__ATOMIC_RELEASE);
    }
    return 1;
}
static int z7_shot_jpeg_idle(void)
{
    return !SHOT_W(SHOT_FULL_PRESS) && !SHOT_B(0xa18b83c0u) && !SHOT_B(0xa188d78du) &&
        !SHOT_W(0xa238bb28u) && !SHOT_W(0xa238c22cu);
}
__attribute__((noinline,used)) static uint32_t z7_shot_jpeg_guard(void)
{
    for(unsigned n=0;n<sizeof sj_spans/sizeof sj_spans[0];++n) {
        uint32_t h=2166136261u;
        for(unsigned i=0;i<sj_spans[n][1];++i)h=(h^SHOT_B(sj_spans[n][0]+i))*16777619u;
        if(h!=sj_spans[n][2])return 0;
    }
    return SHOT_W(SJ_SLOT)==(uint32_t)(uintptr_t)z7_ip_still;
}
/* Refuse every open failure except the native file-not-found status. */
static uint32_t z7_shot_jpeg_missing(const char *path)
{
    uint32_t fd=SHOT_F(SHOT_OPEN,uint32_t,const char *,uint32_t,uint32_t)(path,0,0);
    if((int32_t)fd>=0) {SHOT_F(SHOT_CLOSE,uint32_t,uint32_t)(fd);return 0;}
    return fd==0x80000010u;
}
static uint32_t z7_shot_jpeg_valid_id(uint32_t id)
{
    uint32_t folder=(id>>19)&1023u,number=(id>>5)&16383u;
    return (id>>29)==0 && !(id&31u) && folder>=100 && folder<=999 && number && number<=9999;
}
static uint32_t z7_shot_jpeg_get_path(uint32_t object,uint32_t id)
{
    uint32_t p=SHOT_F(0x103f80cfu,uint32_t,uint32_t)(object);
    if(p<0xa0000000u || p>0xb0000000u-32u)return 0;
    unsigned n=0;
    for(;n<31u && SHOT_B(p+n);++n)z7_shot_jpeg_path[n]=(char)SHOT_B(p+n);
    z7_shot_jpeg_path[n]=0;
    const char prefix[]="A:\\DCIM\\";
    if(n!=29 || z7_shot_jpeg_path[16]!='\\')return 0;
    for(unsigned i=0;i<8;++i)if(z7_shot_jpeg_path[i]!=prefix[i])return 0;
    const char suffix[]=".JPG";for(unsigned i=0;i<4;++i)if(z7_shot_jpeg_path[25+i]!=suffix[i])return 0;
    unsigned folder=0,number=0;
    for(unsigned i=8;i<25;++i) {
        char c=z7_shot_jpeg_path[i];
        if(i<11 || i>=21) {
            if(c<'0' || c>'9')return 0;
            if(i<11)folder=folder*10+(unsigned)(c-'0');else number=number*10+(unsigned)(c-'0');
        } else if(i!=16 && !((c>='A' && c<='Z') || (c>='0' && c<='9') || c=='_'))return 0;
    }
    return folder==((id>>19)&1023u) && number==((id>>5)&16383u);
}
static uint32_t z7_shot_jpeg_write(uint32_t object,const uint8_t *p,uint32_t bytes)
{
    while(bytes) {
        if(!z7_shot_jpeg_idle()) {z7_shot_current.jpeg_detail=SJ_GUARD;return 0;}
        uint32_t n=bytes>65536u ? 65536u : bytes,actual=0;
        z7_shot_cache(SHOT_CLEAN,(void *)p,n);
        uint32_t r=SHOT_F(0x103f7f1du,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(object,p,n,&actual);
        if(r!=SJ_OK || actual!=n) {z7_shot_current.jpeg_detail=r!=SJ_OK ? r : actual;return 0;}
        p+=n;bytes-=n;
    }
    return 1;
}
__attribute__((noinline,used)) static uint32_t z7_shot_jpeg_store(struct sj_workspace *w)
{
    uint32_t spec[10],result[9],date[2];_Alignas(4) uint8_t flags[4];
    z7_shot_words(spec,0,sizeof spec);z7_shot_words(result,0,sizeof result);
    z7_shot_words(date,0,sizeof date);z7_shot_words(flags,0,sizeof flags);spec[0]=1;
    uint32_t bytes=SJ_MPF,object=0,id=0,complete=0;
    for(unsigned i=0;i<4;++i)bytes+=w->used[i];
    z7_shot_current.jpeg_bytes=bytes;spec[4]=bytes;
    if(!z7_shot_jpeg_idle())return SJ_GUARD;
    if(SHOT_F(0x10331303u,uint32_t,void *,const void *)(date,w->date))return SJ_DATE;
    uint32_t r=SHOT_F(0x1031e547u,uint32_t,uint32_t,uint32_t,void *,void *,void *,void *)(0,2,flags,date,spec,result);
    z7_shot_current.jpeg_detail=r;
    if(r!=SJ_OK)return SJ_RESERVE;
    /* Never clean up an unvalidated result as if it were our reservation. */
    if(result[0]!=1 || result[1]!=1 || !z7_shot_jpeg_valid_id(result[2]))return SJ_ID;
    id=result[2];z7_shot_current.jpeg_id=id;
    object=SHOT_F(0x103f7d6du,uint32_t,uint32_t)(id);
    r=SJ_OBJECT;if(!object)goto cancel;
    r=SJ_PATH;if(!z7_shot_jpeg_get_path(object,id))goto release;
    r=SJ_COLLISION;
    if(!z7_shot_jpeg_missing(z7_shot_jpeg_path))goto release;
    char raw[32];for(unsigned i=0;i<32;++i)raw[i]=z7_shot_jpeg_path[i];
    raw[26]='N';raw[27]='E';raw[28]='F';
    if(!z7_shot_jpeg_missing(raw))goto release;
    r=SJ_GUARD;if(!z7_shot_jpeg_idle())goto release;
    z7_shot_current.jpeg_detail=SHOT_F(0x103f7e21u,uint32_t,uint32_t)(object);
    if(z7_shot_current.jpeg_detail!=SJ_OK) {
        /* Native saver owns removal/rollback via abort after a failed open. */
        SHOT_F(0x103f7b99u,void,uint32_t)(id);
        SHOT_F(0x103f7a4du,void,uint32_t)(object);
        return SJ_OPEN;
    }
    complete=z7_shot_jpeg_write(object,w->out[0],SJ_PREFIX) &&
        z7_shot_jpeg_write(object,w->out[1],w->used[1]) &&
        z7_shot_jpeg_write(object,w->mpf,SJ_MPF) &&
        z7_shot_jpeg_write(object,w->out[0]+SJ_PREFIX,w->used[0]-SJ_PREFIX) &&
        z7_shot_jpeg_write(object,w->out[2],w->used[2]) &&
        z7_shot_jpeg_write(object,w->out[3],w->used[3]) && z7_shot_jpeg_idle();
    __atomic_store_n(&z7_shot_jpeg_pending,0,__ATOMIC_RELEASE);
    __atomic_store_n(&z7_shot_jpeg_active,id,__ATOMIC_RELEASE);
    uint32_t previous=z7_shot_current.jpeg_detail;
    uint32_t final=SHOT_F(0x1026faddu,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t)(object,id,complete ? bytes : 0,0,complete ? 0 : 3);
    /* Finalizer always releases this reference, even on error. */
    object=0;
    r=complete ? SJ_FINALIZE : SJ_WRITE;
    z7_shot_current.jpeg_detail=complete ? final : previous;
    if(!complete || final)goto done;
    r=SJ_OBJECT;object=SHOT_F(0x103f7d6du,uint32_t,uint32_t)(id);
    if(!object)goto done;
    SHOT_F(0x103f815bu,void,uint32_t)(object);SHOT_F(0x103f7a4du,void,uint32_t)(object);object=0;
    r=SJ_METADATA;z7_shot_current.jpeg_detail=SHOT_F(0x1035fe93u,uint32_t,uint32_t)(id);
    if(z7_shot_current.jpeg_detail!=1)goto done;
    r=SJ_NOTICE;
    if(__atomic_load_n(&z7_shot_jpeg_pending,__ATOMIC_ACQUIRE)!=2)goto done;
    /* Bypass photo-pose bookkeeping; forward only the original captured notice. */
    SHOT_F(0x104db211u,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t)(SJ_EVENT,(uint32_t)(uintptr_t)z7_shot_jpeg_payload,0,0);
    z7_shot_current.jpeg_notice=1;z7_shot_current.jpeg_detail=0;r=SJ_SAVED;
 done:
    __atomic_store_n(&z7_shot_jpeg_active,0,__ATOMIC_RELEASE);
    __atomic_store_n(&z7_shot_jpeg_pending,0,__ATOMIC_RELEASE);
    return r; /* Finished identities are retained on a metadata/index failure. */
 release:
    SHOT_F(0x103f7a4du,void,uint32_t)(object);
 cancel:
    SHOT_F(0x1031dcd5u,void,uint32_t)(id);return r;
}
__attribute__((noinline,used)) static uint32_t z7_shot_save_jpeg(void)
{
    if(!z7_shot_jpeg_guard() || !z7_shot_jpeg_idle())return SJ_GUARD;
    uintptr_t start=((uintptr_t)z7_shot_file+z7_shot_file_bytes+63u)&~(uintptr_t)63u;
    uintptr_t end=(uintptr_t)z7_shot_file+SHOT_HEADER+z7_shot_capacity;
    if(start>end || SJ_WORK_BYTES>end-start)return SJ_WORKSPACE;
    struct sj_workspace *w=(void *)start;sj_workspace_init(w);
    for(unsigned i=0;i<12;++i)w->date[i]=0;
    if(!SHOT_F(0x101e9b25u,uint32_t,void *,void *)(0,w->date))return SJ_DATE;
    unsigned year=w->date[0]|((unsigned)w->date[1]<<8);
    if(year<1980 || year>2107 || !w->date[2] || w->date[2]>12 || !w->date[3] || w->date[3]>31 ||
        w->date[4]>23 || w->date[5]>59 || w->date[6]>59)return SJ_DATE;
    for(unsigned i=1;i<4;++i)if(!sj_encode(w,z7_shot_file+SHOT_HEADER,z7_shot_file_w,z7_shot_file_h,i,z7_shot_jpeg_idle))return SJ_ENCODE;
    if(!sj_encode(w,z7_shot_file+SHOT_HEADER,z7_shot_file_w,z7_shot_file_h,0,z7_shot_jpeg_idle))return SJ_ENCODE;
    sj_mpf(w);return z7_shot_jpeg_store(w);
}
#endif
