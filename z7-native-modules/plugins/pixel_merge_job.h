/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 in-camera merge job (v1).
 *
 * The group's exact files are recorded when it completes (no card scan):
 * a still-file key is ((folder<<14)|number)<<5, e.g. 60046528 ->
 * 114/8678 -> A:\DCIM\114NCZ_7\DSC_8678.NEF (camera NEFs, Nov 28).
 * The worker merges on request with only camera-proven file calls:
 * open 1027BFA3, read 1027C019, create 1027C0DB, write 1027C049,
 * close 1027BFCD; cache invalidate 101E9F77 around reads, clean 101E9F39
 * before writes. Reads are sequential (no seek): header, skip to the strip,
 * then 8 rows per frame per band. Memory comes from the native heap
 * (1016FE38/1016FE4A) only while merging.
 */
#ifndef Z7_PIXEL_MERGE_JOB_H
#define Z7_PIXEL_MERGE_JOB_H
#include "pixel_merge_core.h"
enum { PMG_IDLE=0, PMG_RUNNING=1, PMG_SAVED=2, PMG_FAILED=3,
       PMG_BAND=8, PMG_PACKED_BAND=PMG_BAND*PMG_STRIDE, PMG_OUT_BAND=PMG_BAND*PMG_OUT_ROW,
       PMG_E_OPEN=10, PMG_E_READ=11, PMG_E_CREATE=12, PMG_E_WRITE=13, PMG_E_MEMORY=14, PMG_E_KEYS=15 };
volatile uint32_t z7_pmg_keys[4],z7_pmg_ready,z7_pmg_request,z7_pmg_state,z7_pmg_error,z7_pmg_percent,
    z7_pmg_bytes_written,z7_pmg_ms;
static char z7_pmg_label[24],z7_pmg_value[8];
#define PMG_F(a,r,...) VM_F(a,r,__VA_ARGS__)

static uint32_t z7_pmg_folder(uint32_t key) { return key>>19; }
static uint32_t z7_pmg_number(uint32_t key) { return (key>>5)&0x3fffu; }
static uint32_t z7_pmg_key_valid(uint32_t key)
{
    uint32_t f=z7_pmg_folder(key),n=z7_pmg_number(key);
    return !(key&31u) && f>=100u && f<=999u && n>=1u && n<=9999u;
}
static char *z7_pmg_digits(char *p,uint32_t v,uint32_t width)
{
    for (uint32_t i=width;i--;) { p[i]=(char)('0'+v%10u);v/=10u; }
    return p+width;
}
/* A:\DCIM\114NCZ_7\DSC_8678.NEF (prefix "DSC_" or, in Adobe RGB, "_DSC"). */
static void z7_pmg_path(char *path,uint32_t key,uint32_t adobe)
{
    static const char a[]="A:\\DCIM\\",b[]="NCZ_7\\";
    char *p=path;
    for (uint32_t i=0;a[i];++i) *p++=a[i];
    p=z7_pmg_digits(p,z7_pmg_folder(key),3);
    for (uint32_t i=0;b[i];++i) *p++=b[i];
    const char *prefix=adobe ? "_DSC" : "DSC_";
    for (uint32_t i=0;i<4u;++i) *p++=prefix[i];
    p=z7_pmg_digits(p,z7_pmg_number(key),4);
    *p++='.';*p++='N';*p++='E';*p++='F';*p=0;
}
static void z7_pmg_out_path(char *path,uint32_t key)
{
    static const char a[]="A:\\PS_";
    char *p=path;
    for (uint32_t i=0;a[i];++i) *p++=a[i];
    p=z7_pmg_digits(p,z7_pmg_number(key),4);
    *p++='.';*p++='T';*p++='I';*p++='F';*p=0;
}

/* The record survives standby and power cycles in its own file (camera run
 * 5d64a963: waking from standby restarted the module and lost it). */
static const char z7_pmg_record_path[]="A:\\Z7PSM.DAT";
static _Alignas(64) uint32_t z7_pmg_file[16];
volatile uint32_t z7_pmg_loaded,z7_pmg_saves,z7_pmg_save_errors;
static uint32_t z7_pmg_check(void)
{
    uint32_t c=0x4d50375au^z7_pmg_file[1];
    for (uint32_t i=0;i<4u;++i) c=(c^z7_pmg_file[2u+i])*0x9e3779b1u;
    return c;
}
/* Record v2 (40 bytes): magic, version, four keys, check, then the last
 * merge's state, error and duration in ms, so Saved/Err and the timing are
 * still known after the camera restarts. v1 records (28 bytes) still load. */
static void z7_pmg_save(uint32_t valid)
{
    z7_pmg_file[0]=0x4d50375au;z7_pmg_file[1]=2;
    for (uint32_t i=0;i<4u;++i) z7_pmg_file[2u+i]=valid ? z7_pmg_keys[i] : 0;
    z7_pmg_file[6]=z7_pmg_check();
    z7_pmg_file[7]=valid && z7_pmg_state!=PMG_RUNNING ? z7_pmg_state : PMG_IDLE;
    z7_pmg_file[8]=z7_pmg_error;z7_pmg_file[9]=z7_pmg_ms;
    PMG_F(0x101e9f39u,void,const void *,uint32_t)(z7_pmg_file,sizeof(z7_pmg_file));
    uint32_t fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_pmg_record_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=PMG_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_pmg_file,40u,&actual);
        uint32_t closed=PMG_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=40u)) r=1;
    }
    if (r) ++z7_pmg_save_errors; else ++z7_pmg_saves;
}
static void z7_pmg_load(void)
{
    uint32_t fd=PMG_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_pmg_record_path,0,0),actual=0;
    if ((int32_t)fd<0) return;
    PMG_F(0x101e9f77u,void,void *,uint32_t)(z7_pmg_file,sizeof(z7_pmg_file));
    uint32_t r=PMG_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_pmg_file,44u,&actual);
    PMG_F(0x101e9f77u,void,void *,uint32_t)(z7_pmg_file,sizeof(z7_pmg_file));
    uint32_t closed=PMG_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
    uint32_t v=z7_pmg_file[1];
    if (r || closed || z7_pmg_file[0]!=0x4d50375au || !((v==1u && actual==28u) || (v==2u && actual==40u)) ||
        z7_pmg_file[6]!=z7_pmg_check()) return;
    for (uint32_t i=0;i<4u;++i) if (!z7_pmg_key_valid(z7_pmg_file[2u+i])) return;
    for (uint32_t i=0;i<4u;++i) z7_pmg_keys[i]=z7_pmg_file[2u+i];
    if (v==2u && (z7_pmg_file[7]==PMG_SAVED || z7_pmg_file[7]==PMG_FAILED) && z7_pmg_file[8]<100u) {
        z7_pmg_state=z7_pmg_file[7];z7_pmg_error=z7_pmg_file[8];z7_pmg_ms=z7_pmg_file[9];
    }
    __atomic_store_n(&z7_pmg_ready,1u,__ATOMIC_RELEASE);
}

/* Called by the worker when a group finishes. Only complete 4-shot groups are
 * mergeable in v1; with AE bracketing the last group is recorded. */
static void z7_pmg_record(uint32_t shots,uint32_t groups,uint32_t photos)
{
    if (z7_pmg_state==PMG_RUNNING) return;
    z7_pmg_ready=0;z7_pmg_loaded=1;
    uint32_t valid=shots==4u && groups && photos>=groups*4u;
    uint32_t first=valid ? (groups-1u)*4u : 0;
    for (uint32_t i=0;valid && i<4u;++i) {
        uint32_t key=z7_vm_log.keys[first+i];
        if (!z7_pmg_key_valid(key)) valid=0; else z7_pmg_keys[i]=key;
    }
    z7_pmg_state=PMG_IDLE;z7_pmg_error=0;z7_pmg_percent=0;
    z7_pmg_save(valid);
    if (valid) __atomic_store_n(&z7_pmg_ready,1u,__ATOMIC_RELEASE);
}

/* Menu text: "DSC_8678-8681" and a six-character status. */
static const char *z7_pmg_label_text(void)
{
    if (!z7_pmg_ready) return "No 4-shot group yet";
    char *p=z7_pmg_label;
    for (uint32_t i=0;i<4u;++i) *p++="DSC_"[i];
    p=z7_pmg_digits(p,z7_pmg_number(z7_pmg_keys[0]),4);*p++='-';
    p=z7_pmg_digits(p,z7_pmg_number(z7_pmg_keys[3]),4);*p=0;
    return z7_pmg_label;
}
static const char *z7_pmg_status_text(void)
{
    uint32_t s=z7_pmg_state;
    if (s==PMG_RUNNING) {
        char *p=z7_pmg_value;uint32_t v=z7_pmg_percent>99u ? 99u : z7_pmg_percent;
        p=z7_pmg_digits(p,v,v>9u ? 2u : 1u);*p++='%';*p=0;
        return z7_pmg_value;
    }
    if (s==PMG_SAVED) return "Saved";
    if (s==PMG_FAILED) {
        char *p=z7_pmg_value;*p++='E';*p++='r';*p++='r';*p++=' ';
        p=z7_pmg_digits(p,z7_pmg_error,z7_pmg_error>9u ? 2u : 1u);*p=0;
        return z7_pmg_value;
    }
    return z7_pmg_ready ? "Ready" : "--";
}
/* Menu action; the worker does the work. */
static void z7_pmg_start(void)
{
    if (!z7_pmg_ready || z7_pmg_state==PMG_RUNNING || z7_pn_busy()) return;
    z7_pmg_percent=0;z7_pmg_error=0;z7_pmg_state=PMG_RUNNING;
    __atomic_store_n(&z7_pmg_request,1u,__ATOMIC_RELEASE);
}

static void *z7_pmg_alloc(uint32_t bytes,void **raw)
{
    *raw=PMG_F(0x1016fe39u,void *,uint32_t,uint32_t)(bytes+192u,0);
    return *raw ? (void *)(((uintptr_t)*raw+63u)&~(uintptr_t)63u) : 0;
}
static void z7_pmg_free(void *raw) { if (raw) PMG_F(0x1016fe4bu,void,void *)(raw); }
/* Nikon's cache helpers switch to whole-cache maintenance above 0x45000
 * bytes (101E9F84). Keep every transfer at or below 256 KB so maintenance
 * stays on our own buffer lines. */
enum { PMG_CHUNK=0x40000u };
static uint32_t z7_pmg_read(uint32_t fd,void *buffer,uint32_t bytes)
{
    for (uint8_t *p=buffer;bytes;) {
        uint32_t n=bytes>PMG_CHUNK ? PMG_CHUNK : bytes,actual=0;
        PMG_F(0x101e9f77u,void,void *,uint32_t)(p,n+1u);
        uint32_t result=PMG_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,p,n,&actual);
        PMG_F(0x101e9f77u,void,void *,uint32_t)(p,n+1u);
        if (result || actual!=n) return 0;
        p+=n;bytes-=n;
    }
    return 1;
}
static uint32_t z7_pmg_write(uint32_t fd,const void *buffer,uint32_t bytes)
{
    for (const uint8_t *p=buffer;bytes;) {
        uint32_t n=bytes>PMG_CHUNK ? PMG_CHUNK : bytes,actual=0;
        PMG_F(0x101e9f39u,void,const void *,uint32_t)(p,n);
        uint32_t result=PMG_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,p,n,&actual);
        if (result || actual!=n) return 0;
        z7_pmg_bytes_written+=n;p+=n;bytes-=n;
    }
    return 1;
}
static void z7_pmg_close(uint32_t *fd)
{
    if ((int32_t)*fd>=0) PMG_F(0x1027bfcdu,uint32_t,uint32_t)(*fd);
    *fd=UINT32_MAX;
}
static uint32_t z7_pmg_open(uint32_t key)
{
    char path[40];
    for (uint32_t adobe=0;adobe<2u;++adobe) {
        z7_pmg_path(path,key,adobe);
        uint32_t fd=PMG_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(path,0,0);
        if ((int32_t)fd>=0) return fd;
    }
    return UINT32_MAX;
}

static uint32_t z7_pmg_run(uint8_t *header,uint8_t *packed,uint16_t *raw,uint8_t *out,uint32_t *fd,uint32_t *out_fd)
{
    struct pmg_frame frame[4];
    uint32_t position[4];
    for (uint32_t k=0;k<4u;++k) {
        fd[k]=z7_pmg_open(z7_pmg_keys[k]);
        if ((int32_t)fd[k]<0) return PMG_E_OPEN;
        if (!z7_pmg_read(fd[k],header,PMG_HEADER_BYTES)) return PMG_E_READ;
        uint32_t e=pmg_parse(header,PMG_HEADER_BYTES,&frame[k]);
        if (e) return e;
        position[k]=PMG_HEADER_BYTES;
        /* Sequential skip to this frame's first needed row. */
        uint32_t target=frame[k].strip+(PMG_TOP+pmg_dy[k])*(uint32_t)PMG_STRIDE;
        while (position[k]<target) {
            uint32_t n=target-position[k];
            if (n>PMG_CHUNK) n=PMG_CHUNK;
            if (!z7_pmg_read(fd[k],header,n)) return PMG_E_READ;
            position[k]+=n;
        }
        z7_vm_sleep(1);
    }
    char path[24];
    z7_pmg_out_path(path,z7_pmg_keys[0]);
    *out_fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(path,0);
    if ((int32_t)*out_fd<0) return PMG_E_CREATE;
    pmg_tif_header(out);
    if (!z7_pmg_write(*out_fd,out,PMG_TIF_HEADER)) return PMG_E_WRITE;
    uint16_t *rows[4]={raw,raw+PMG_RAW_W,raw+2*PMG_RAW_W,raw+3*PMG_RAW_W};
    for (uint32_t y=0;y<PMG_H;y+=PMG_BAND) {
        for (uint32_t k=0;k<4u;++k)
            if (!z7_pmg_read(fd[k],packed+k*PMG_PACKED_BAND,PMG_PACKED_BAND)) return PMG_E_READ;
        for (uint32_t r=0;r<PMG_BAND;++r) {
            for (uint32_t k=0;k<4u;++k) pmg_unpack(rows[k],packed+k*PMG_PACKED_BAND+r*PMG_STRIDE);
            pmg_row((uint16_t *)(out+r*PMG_OUT_ROW),rows,y+r,&frame[0]);
        }
        if (!z7_pmg_write(*out_fd,out,PMG_OUT_BAND)) return PMG_E_WRITE;
        z7_pmg_percent=(y+PMG_BAND)*100u/PMG_H;
        z7_vm_sleep(1);
    }
    return PMG_OK;
}

/* Worker task only. */
static void z7_pmg_worker(void)
{
    if (!z7_pmg_loaded) { z7_pmg_loaded=1;z7_pmg_load(); }
    if (!__atomic_exchange_n(&z7_pmg_request,0u,__ATOMIC_ACQ_REL)) return;
    uint32_t started=z7_pn_now();
    void *m[4]={0,0,0,0};
    uint8_t *header=z7_pmg_alloc(PMG_HEADER_BYTES,&m[0]);
    uint8_t *packed=z7_pmg_alloc(4u*PMG_PACKED_BAND,&m[1]);
    uint16_t *raw=z7_pmg_alloc(4u*PMG_RAW_W*2u,&m[2]);
    uint8_t *out=z7_pmg_alloc(PMG_OUT_BAND,&m[3]);
    uint32_t fd[4]={UINT32_MAX,UINT32_MAX,UINT32_MAX,UINT32_MAX},out_fd=UINT32_MAX;
    z7_pmg_bytes_written=0;
    uint32_t e=header && packed && raw && out ? z7_pmg_run(header,packed,raw,out,fd,&out_fd) : PMG_E_MEMORY;
    for (uint32_t k=0;k<4u;++k) z7_pmg_close(&fd[k]);
    z7_pmg_close(&out_fd);
    for (uint32_t i=4u;i--;) z7_pmg_free(m[i]);
    z7_pmg_ms=z7_pn_now()-started;
    z7_pmg_error=e;
    __atomic_store_n(&z7_pmg_state,e ? PMG_FAILED : PMG_SAVED,__ATOMIC_RELEASE);
    z7_pmg_save(1);
}
#endif
