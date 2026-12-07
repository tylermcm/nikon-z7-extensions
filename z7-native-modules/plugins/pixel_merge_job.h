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
#ifdef Z7_PIXEL_MERGE8
/* Up to eight frames: 4-shot groups as before, 8-shot groups average two
 * four-frame sets (pmg_row_n). z7_pmg_count is set with the keys. Arrays the
 * merge loops over are static so the worker's small stack does not grow. */
#if Z7_PIXEL_MERGE16
#define PMG_MAXN 16u
#else
#define PMG_MAXN 8u
#endif
#define PMG_N z7_pmg_count
#define PMG_CORNER(k) ((k)&3u)
#define PMG_PHASES(plan) pmg_phases_n(plan,z7_pmg_count)
#define PMG_MEASURE_PERCENT(k) (4u+((3u*(k))>>(z7_pmg_count>>3)))
#define PMG_ROW(o,c,y,f,p) pmg_row_n(o,c,y,f,p,z7_pmg_count)
#define PMG_ROW_DNG(o,c,y,f,p) pmg_row_dng_n(o,c,y,f,p,z7_pmg_count)
#define PMG_SCRATCH static
#if Z7_PIXEL_MERGE16
#define PMG_NO_GROUP "No 4/8/16 group yet"
#else
#define PMG_NO_GROUP "No 4/8-shot group yet"
#endif
volatile uint32_t z7_pmg_count;
#else
#define PMG_MAXN 4u
#define PMG_N 4u
#define PMG_CORNER(k) k
#define PMG_PHASES(plan) pmg_phases(plan)
#define PMG_MEASURE_PERCENT(k) 4u+4u*k
#define PMG_ROW(o,c,y,f,p) pmg_row(o,c,y,f,p)
#define PMG_ROW_DNG(o,c,y,f,p) pmg_row_dng(o,c,y,f,p)
#define PMG_SCRATCH
#define PMG_NO_GROUP "No 4-shot group yet"
#endif
enum { PMG_IDLE=0, PMG_RUNNING=1, PMG_SAVED=2, PMG_FAILED=3,
       PMG_BAND=8, PMG_PACKED_BAND=PMG_BAND*PMG_STRIDE, PMG_OUT_BAND=PMG_BAND*PMG_OUT_ROW,
       PMG_E_OPEN=10, PMG_E_READ=11, PMG_E_CREATE=12, PMG_E_WRITE=13, PMG_E_MEMORY=14, PMG_E_KEYS=15 };
volatile uint32_t z7_pmg_keys[PMG_MAXN],z7_pmg_ready,z7_pmg_request,z7_pmg_state,z7_pmg_error,z7_pmg_percent,
    z7_pmg_bytes_written,z7_pmg_ms;
static char z7_pmg_label[24],z7_pmg_value[8];
#define PMG_F(a,r,...) VM_F(a,r,__VA_ARGS__)
#ifdef Z7_PIXEL_DNG
#include "pixel_merge_dng.h"
static uint32_t z7_pmg_dng_fd=UINT32_MAX;
#endif
#ifdef Z7_PIXEL_JPEG
#if !defined(Z7_PIXEL_DNG) || !defined(Z7_PIXEL_TMP_OUT)
#error "JPEG output is the third output after TIF and DNG, through temporary files"
#endif
#include "pixel_merge_jpeg.h"
static uint32_t z7_pmg_jpeg_fd=UINT32_MAX;
#endif
#ifdef Z7_PIXEL_NEFX
#ifndef Z7_PIXEL_JPEG
#error "the NEFX output builds on the JPEG build"
#endif
#include "pixel_merge_nefx.h"
static uint32_t z7_pmg_nefx_fd=UINT32_MAX;
#endif
#if Z7_PIXEL_MERGE16 && !(defined(Z7_PIXEL_MERGE8) && defined(Z7_PIXEL_DNG) && defined(Z7_PIXEL_TMP_OUT))
#error "the 16-shot merge builds on the 8-shot merge with DNG and temporary outputs"
#endif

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
#ifdef Z7_PIXEL_TMP_OUT
/* Output k (0 TIF, 1 DNG). While the merge writes, the files are PS_nnnnT.TMP
 * and PS_nnnnD.TMP; z7_pmg_finish renames them to PS_nnnn.TIF / .DNG only
 * when the merge completed, and deletes them when it failed. Rename 1027C103
 * and delete 1027C129 return 0 on success (camera probe, Dec 3). */
enum { PMG_E_RENAME=16 };
static uint32_t z7_pmg_created;
static void z7_pmg_output_path(char *path,uint32_t key,uint32_t k,uint32_t temporary)
{
    z7_pmg_out_path(path,key);
    char *dot=path;while (*dot!='.') ++dot;
    if (temporary) { dot[0]=k ? 'D' : 'T';dot[1]='.';dot[2]='T';dot[3]='M';dot[4]='P';dot[5]=0; }
    else if (k) { dot[1]='D';dot[2]='N';dot[3]='G'; }
#ifdef Z7_PIXEL_JPEG
    /* k 2: PS_nnnnJ.TMP, then PS_nnnn.JPG */
    if (k==2u) { if (temporary) dot[0]='J'; else { dot[1]='J';dot[2]='P';dot[3]='G'; } }
#endif
#ifdef Z7_PIXEL_NEFX
    /* k 3: PS_nnnnN.TMP, then PS_nnnn.NEFX */
    if (k==3u) { if (temporary) dot[0]='N'; else { dot[1]='N';dot[2]='E';dot[3]='F';dot[4]='X';dot[5]=0; } }
#endif
}
#endif

/* The record survives standby and power cycles in its own file (camera run
 * 5d64a963: waking from standby restarted the module and lost it). */
static const char z7_pmg_record_path[]="A:\\Z7PSM.DAT";
#if Z7_PIXEL_MERGE16
static _Alignas(64) uint32_t z7_pmg_file[32];   /* two whole cache lines */
#else
static _Alignas(64) uint32_t z7_pmg_file[16];
#endif
volatile uint32_t z7_pmg_loaded,z7_pmg_saves,z7_pmg_save_errors;
#ifdef Z7_PIXEL_MERGE8
/* Record v3 (60 bytes): magic, version, shot count, eight keys (unused ones
 * zero), check, then the last merge's state, error and duration in ms.
 * v1/v2 records (four keys) still load. */
static uint32_t z7_pmg_check_words(uint32_t words)
{
    uint32_t c=0x4d50375au^z7_pmg_file[1];
    for (uint32_t i=0;i<words;++i) c=(c^z7_pmg_file[2u+i])*0x9e3779b1u;
    return c;
}
#if Z7_PIXEL_MERGE16
/* Record v4 (92 bytes) for 16-shot groups: magic, version, shot count, sixteen
 * keys, check, then the last merge's state, error and duration in ms. 4- and
 * 8-shot groups are still saved as v3, so older builds keep reading them.
 * v1-v3 records still load. */
__attribute__((noinline)) static void z7_pmg_save(uint32_t valid)
{
    uint32_t n=valid ? z7_pmg_count : 0,slots=n>8u ? 16u : 8u;
    for (uint32_t i=0;i<32u;++i) z7_pmg_file[i]=0;
    z7_pmg_file[0]=0x4d50375au;z7_pmg_file[1]=n>8u ? 4u : 3u;z7_pmg_file[2]=n;
    for (uint32_t i=0;i<slots;++i) z7_pmg_file[3u+i]=i<n ? z7_pmg_keys[i] : 0;
    z7_pmg_file[3u+slots]=z7_pmg_check_words(1u+slots);
    z7_pmg_file[4u+slots]=valid && z7_pmg_state!=PMG_RUNNING ? z7_pmg_state : PMG_IDLE;
    z7_pmg_file[5u+slots]=z7_pmg_error;z7_pmg_file[6u+slots]=z7_pmg_ms;
    uint32_t bytes=n>8u ? 92u : 60u;
    PMG_F(0x101e9f39u,void,const void *,uint32_t)(z7_pmg_file,sizeof(z7_pmg_file));
    uint32_t fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_pmg_record_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=PMG_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_pmg_file,bytes,&actual);
        uint32_t closed=PMG_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_pmg_save_errors; else ++z7_pmg_saves;
}
static void z7_pmg_load(void)
{
    uint32_t fd=PMG_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_pmg_record_path,0,0),actual=0;
    if ((int32_t)fd<0) return;
    PMG_F(0x101e9f77u,void,void *,uint32_t)(z7_pmg_file,sizeof(z7_pmg_file));
    uint32_t r=PMG_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_pmg_file,sizeof(z7_pmg_file),&actual);
    PMG_F(0x101e9f77u,void,void *,uint32_t)(z7_pmg_file,sizeof(z7_pmg_file));
    uint32_t closed=PMG_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
    uint32_t v=z7_pmg_file[1],n=4u,first=2u,words=4u,check=6u,last=7u;
    if (v==3u || v==4u) { uint32_t slots=v==4u ? 16u : 8u;n=z7_pmg_file[2];first=3u;words=1u+slots;check=3u+slots;last=4u+slots; }
    if (r || closed || z7_pmg_file[0]!=0x4d50375au ||
        !((v==1u && actual==28u) || (v==2u && actual==40u) || (v==3u && actual==60u) || (v==4u && actual==92u)) ||
        (v==4u ? n!=16u : (n!=4u && n!=8u)) || z7_pmg_file[check]!=z7_pmg_check_words(words)) return;
    for (uint32_t i=0;i<n;++i) if (!z7_pmg_key_valid(z7_pmg_file[first+i])) return;
    for (uint32_t i=0;i<n;++i) z7_pmg_keys[i]=z7_pmg_file[first+i];
    z7_pmg_count=n;
    if (v>=2u && (z7_pmg_file[last]==PMG_SAVED || z7_pmg_file[last]==PMG_FAILED) && z7_pmg_file[last+1u]<100u) {
        z7_pmg_state=z7_pmg_file[last];z7_pmg_error=z7_pmg_file[last+1u];z7_pmg_ms=z7_pmg_file[last+2u];
    }
    __atomic_store_n(&z7_pmg_ready,1u,__ATOMIC_RELEASE);
}
#else
__attribute__((noinline)) static void z7_pmg_save(uint32_t valid)
{
    uint32_t n=valid ? z7_pmg_count : 0;
    z7_pmg_file[0]=0x4d50375au;z7_pmg_file[1]=3;z7_pmg_file[2]=n;
    for (uint32_t i=0;i<8u;++i) z7_pmg_file[3u+i]=i<n ? z7_pmg_keys[i] : 0;
    z7_pmg_file[11]=z7_pmg_check_words(9);
    z7_pmg_file[12]=valid && z7_pmg_state!=PMG_RUNNING ? z7_pmg_state : PMG_IDLE;
    z7_pmg_file[13]=z7_pmg_error;z7_pmg_file[14]=z7_pmg_ms;z7_pmg_file[15]=0;
    PMG_F(0x101e9f39u,void,const void *,uint32_t)(z7_pmg_file,sizeof(z7_pmg_file));
    uint32_t fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_pmg_record_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=PMG_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_pmg_file,60u,&actual);
        uint32_t closed=PMG_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=60u)) r=1;
    }
    if (r) ++z7_pmg_save_errors; else ++z7_pmg_saves;
}
static void z7_pmg_load(void)
{
    uint32_t fd=PMG_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(z7_pmg_record_path,0,0),actual=0;
    if ((int32_t)fd<0) return;
    PMG_F(0x101e9f77u,void,void *,uint32_t)(z7_pmg_file,sizeof(z7_pmg_file));
    uint32_t r=PMG_F(0x1027c019u,uint32_t,uint32_t,void *,uint32_t,uint32_t *)(fd,z7_pmg_file,sizeof(z7_pmg_file),&actual);
    PMG_F(0x101e9f77u,void,void *,uint32_t)(z7_pmg_file,sizeof(z7_pmg_file));
    uint32_t closed=PMG_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
    uint32_t v=z7_pmg_file[1],n=4u,first=2u,words=4u,check=6u,last=7u;
    if (v==3u) { n=z7_pmg_file[2];first=3u;words=9u;check=11u;last=12u; }
    if (r || closed || z7_pmg_file[0]!=0x4d50375au || !((v==1u && actual==28u) || (v==2u && actual==40u) || (v==3u && actual==60u)) ||
        (n!=4u && n!=8u) || z7_pmg_file[check]!=z7_pmg_check_words(words)) return;
    for (uint32_t i=0;i<n;++i) if (!z7_pmg_key_valid(z7_pmg_file[first+i])) return;
    for (uint32_t i=0;i<n;++i) z7_pmg_keys[i]=z7_pmg_file[first+i];
    z7_pmg_count=n;
    if (v>=2u && (z7_pmg_file[last]==PMG_SAVED || z7_pmg_file[last]==PMG_FAILED) && z7_pmg_file[last+1u]<100u) {
        z7_pmg_state=z7_pmg_file[last];z7_pmg_error=z7_pmg_file[last+1u];z7_pmg_ms=z7_pmg_file[last+2u];
    }
    __atomic_store_n(&z7_pmg_ready,1u,__ATOMIC_RELEASE);
}
#endif
#else
static uint32_t z7_pmg_check(void)
{
    uint32_t c=0x4d50375au^z7_pmg_file[1];
    for (uint32_t i=0;i<4u;++i) c=(c^z7_pmg_file[2u+i])*0x9e3779b1u;
    return c;
}
/* Record v2 (40 bytes): magic, version, four keys, check, then the last
 * merge's state, error and duration in ms, so Saved/Err and the timing are
 * still known after the camera restarts. v1 records (28 bytes) still load. */
__attribute__((noinline)) static void z7_pmg_save(uint32_t valid)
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

#endif

/* Called by the worker when a group finishes. Only complete 4-shot groups are
 * mergeable in v1; with AE bracketing the last group is recorded. */
#if Z7_PIXEL_MERGE16
__attribute__((noinline))   /* out of line so the audit can call it */
#endif
static void z7_pmg_record(uint32_t shots,uint32_t groups,uint32_t photos)
{
    if (z7_pmg_state==PMG_RUNNING) return;
    z7_pmg_ready=0;z7_pmg_loaded=1;
#ifdef Z7_PIXEL_REFERENCE_CALIBRATION
    /* Reference-calibration positions are not a merge lattice, and 4/8-shot
     * prefixes of the table would pass the checks below. Never record them:
     * the card's ordinary record (Z7PSM.DAT) is left as it is and comes back
     * at the next power-on. Until then the merge row shows no group, as
     * before, and the calibration measurement (pixel_cal_measure.h) still
     * runs and reports there. */
    (void)shots;(void)groups;(void)photos;
    return;
#endif
#ifdef Z7_PIXEL_MERGE8
    /* 4- and 8-shot groups (8 repeats the four corners). */
#if Z7_PIXEL_MERGE16
    uint32_t valid=(shots==4u || shots==8u || shots==16u) && groups && photos>=groups*shots;
#else
    uint32_t valid=(shots==4u || shots==8u) && groups && photos>=groups*shots;
#endif
    uint32_t first=valid ? (groups-1u)*shots : 0;
    for (uint32_t i=0;valid && i<shots;++i) {
        uint32_t key=z7_vm_log.keys[first+i];
        if (!z7_pmg_key_valid(key)) valid=0; else z7_pmg_keys[i]=key;
    }
    if (valid) z7_pmg_count=shots;
#else
    uint32_t valid=shots==4u && groups && photos>=groups*4u;
    uint32_t first=valid ? (groups-1u)*4u : 0;
    for (uint32_t i=0;valid && i<4u;++i) {
        uint32_t key=z7_vm_log.keys[first+i];
        if (!z7_pmg_key_valid(key)) valid=0; else z7_pmg_keys[i]=key;
    }
#endif
    z7_pmg_state=PMG_IDLE;z7_pmg_error=0;z7_pmg_percent=0;
    z7_pmg_save(valid);
    if (valid) __atomic_store_n(&z7_pmg_ready,1u,__ATOMIC_RELEASE);
}

/* Menu text: "DSC_8678-8681" and a six-character status. */
static const char *z7_pmg_label_text(void)
{
    if (!z7_pmg_ready) return PMG_NO_GROUP;
    char *p=z7_pmg_label;
    for (uint32_t i=0;i<4u;++i) *p++="DSC_"[i];
    p=z7_pmg_digits(p,z7_pmg_number(z7_pmg_keys[0]),4);*p++='-';
    p=z7_pmg_digits(p,z7_pmg_number(z7_pmg_keys[PMG_N-1u]),4);*p=0;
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
#ifdef Z7_VALUES_FIT_CARD   /* values no wider than "Card" in Nikon's font: OK, E12, Rdy */
    if (s==PMG_SAVED) return "OK";
    if (s==PMG_FAILED) {
        char *p=z7_pmg_value;*p++='E';
#else
    if (s==PMG_SAVED) return "Saved";
    if (s==PMG_FAILED) {
        char *p=z7_pmg_value;*p++='E';*p++='r';*p++='r';*p++=' ';
#endif
        p=z7_pmg_digits(p,z7_pmg_error,z7_pmg_error>9u ? 2u : 1u);*p=0;
        return z7_pmg_value;
    }
#ifdef Z7_VALUES_FIT_CARD
    return z7_pmg_ready ? "Rdy" : "--";
#else
    return z7_pmg_ready ? "Ready" : "--";
#endif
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
#ifdef Z7_PIXEL_AWAKE
/* Keep the camera awake while a merge runs. At most every 500 ms of merge
 * reads and writes, the worker makes the two refreshes a button press makes:
 * display and menu activity (102E3D9A, flags 1|2) and the standby restart
 * (101D81A2, which posts 0x420D0013 to the power task). Both entries are
 * checked once against their stock first instructions; on a mismatch the
 * merge runs without them. After the merge, the camera's own c3 delay runs
 * from the last refresh. */
volatile uint32_t z7_pmg_awake_calls,z7_pmg_awake_refused;
static uint32_t z7_pmg_awake_at,z7_pmg_awake_checked;
static void z7_pmg_awake(void)
{
    if (z7_pmg_state!=PMG_RUNNING) return;
    if (!z7_pmg_awake_checked) {
        const volatile uint16_t *d=(const volatile uint16_t *)0x102e3d9au,*s=(const volatile uint16_t *)0x101d81a2u;
        z7_pmg_awake_checked=1u;
        z7_pmg_awake_refused=!(d[0]==0xb510u && d[1]==0x4604u && s[0]==0x4832u && s[1]==0x2200u);
    }
    if (z7_pmg_awake_refused) return;
    uint32_t now=z7_pn_now();
    if (z7_pmg_awake_calls && now-z7_pmg_awake_at<500u) return;
    z7_pmg_awake_at=now;++z7_pmg_awake_calls;
    PMG_F(0x102e3d9bu,void,uint32_t)(3u);
    PMG_F(0x101d81a3u,void,void)();
}
#define PMG_AWAKE() z7_pmg_awake()
#else
#define PMG_AWAKE() ((void)0)
#endif
/* Nikon's cache helpers switch to whole-cache maintenance above 0x45000
 * bytes (101E9F84). Keep every transfer at or below 256 KB so maintenance
 * stays on our own buffer lines. */
enum { PMG_CHUNK=0x40000u };
static uint32_t z7_pmg_read(uint32_t fd,void *buffer,uint32_t bytes)
{
    for (uint8_t *p=buffer;bytes;) {
        uint32_t n=bytes>PMG_CHUNK ? PMG_CHUNK : bytes,actual=0;
        PMG_AWAKE();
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
        PMG_AWAKE();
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

/* Sequential skip from *position to target, using scratch (<= PMG_CHUNK per read). */
static uint32_t z7_pmg_skip(uint32_t fd,uint32_t *position,uint32_t target,uint8_t *scratch,uint32_t scratch_bytes)
{
    while (*position<target) {
        uint32_t n=target-*position;
        if (n>scratch_bytes) n=scratch_bytes;
        if (!z7_pmg_read(fd,scratch,n)) return 0;
        *position+=n;
    }
    return 1;
}

/* Pass 1: measure. Every frame is read down through the probe region (rows
 * PMG_PROBE_TOP-1 .. +PMG_PROBE_ROWS) into a green proxy; frames 1-3 are
 * placed against frame 0 one at a time, so only two probes are held.
 * Kept out of line so the simulator can supply plans for this pass (its
 * correlation search is verified on the PC with the same source). */
enum { PMG_PROBE_READ=PMG_PROBE_ROWS+2u };
volatile uint32_t z7_pmg_measured,z7_pmg_plan_words[PMG_MAXN][5];
#if Z7_PIXEL_MERGE16
/* Sixteen shots: the series' nominal positions plus the median offset of the
 * measured frames from them (tripod drift). Single measurements are not
 * trusted for half-pixel work: on fine detail they are up to 5/16 px wrong
 * (Dec 4 harness), where a half step needs about 1/16 px. */
static int32_t z7_pmg_pos16[PMG16_N][2];
#ifdef Z7_PIXEL_MERGE16_LK
#define ZLK_YIELD() z7_vm_sleep(1)
#include "pixel_merge_lk.h"
/* A:\PSL_nnnn.CSV after every 16-shot measure (nnnn: the first frame). Per
 * frame: commanded, starting and measured positions and measured minus
 * commanded (merge convention, 1/4096 px); windows textured or matched, how
 * many agree, their spread, whether the frame counted; the position the
 * merge used (1/16 px) and its brightness gain (1/1024); each window's
 * status (O ok, F flat, R range, M mismatch, D diverged) and position.
 * Best effort: a failed write never stops the merge. */
enum { ZLK_LINE=512 };
static _Alignas(64) char z7_zlk_text[(PMG16_N+2u)*ZLK_LINE];
static char z7_zlk_path[20];
volatile uint32_t z7_zlk_writes,z7_zlk_write_errors;
static char *zlk_str(char *p,const char *s) { while (*s) *p++=*s++; return p; }
static char *zlk_int(char *p,int32_t v)
{
    char t[11];uint32_t n=0,u=v<0 ? 0u-(uint32_t)v : (uint32_t)v;
    if (v<0) *p++='-';
    do { t[n++]=(char)('0'+u%10u);u/=10u; } while (u);
    while (n) *p++=t[--n];
    return p;
}
static char *zlk_field(char *p,int32_t v) { p=zlk_int(p,v);*p++=',';return p; }
__attribute__((noinline)) static void zlk_write(const struct pmg_plan plan[PMG16_N],uint32_t error)
{
    char *p=zlk_str(z7_zlk_text,"frame,file,commanded_x,commanded_y,start_x,start_y,measured_x,measured_y,diff_x,diff_y,"
                    "windows,agree,spread,counted,used_x16,used_y16,gain,status");
    for (uint32_t t=1;t<=ZLK_TILES;++t) { p=zlk_str(p,",w");p=zlk_int(p,(int32_t)t);p=zlk_str(p,"_x,w");p=zlk_int(p,(int32_t)t);p=zlk_str(p,"_y"); }
    p=zlk_str(p,"\r\n");
    for (uint32_t k=0;k<PMG16_N;++k) {
        const struct zlk_frame *r=&z7_zlk[k];uint32_t h=(k>>2)&3u;
        int32_t cx=256*pmg16_table[k][0],cy=256*pmg16_table[k][1];
        p=zlk_field(p,(int32_t)k+1);p=zlk_field(p,(int32_t)z7_pmg_number(z7_pmg_keys[k]));
        p=zlk_field(p,cx);p=zlk_field(p,cy);p=zlk_field(p,-r->init_dx);p=zlk_field(p,-r->init_dy);
        if (!k || r->valid>=ZLK_MIN_TILES) {
            p=zlk_field(p,-r->dx);p=zlk_field(p,-r->dy);p=zlk_field(p,-r->dx-cx);p=zlk_field(p,-r->dy-cy);
        } else { for (uint32_t i=0;i<4u;++i) *p++=','; }
        p=zlk_field(p,r->valid);p=zlk_field(p,r->agree);p=zlk_field(p,r->spread);p=zlk_field(p,r->ok);
        p=zlk_field(p,16*plan[k].ix+plan[k].fx-8*(int32_t)pmg_dx[h]);p=zlk_field(p,16*plan[k].iy+plan[k].fy-8*(int32_t)pmg_dy[h]);
        p=zlk_field(p,(int32_t)plan[k].gain);
        for (uint32_t t=0;t<ZLK_TILES;++t) *p++=r->ran ? "OFRMD?"[r->ts[t]<5u ? r->ts[t] : 5u] : '-';
        for (uint32_t t=0;t<ZLK_TILES;++t) {
            *p++=',';if (k && !r->ts[t] && r->ran) p=zlk_int(p,-r->tx[t]);
            *p++=',';if (k && !r->ts[t] && r->ran) p=zlk_int(p,-r->ty[t]);
        }
        p=zlk_str(p,"\r\n");
    }
    p=zlk_str(p,"# z7 16-shot automatic placement " Z7_ZLK_TAG ": 1/4096 px (used 1/16 px), frame(p + offset) = frame 1(p); counted ");
    p=zlk_int(p,(int32_t)z7_zlk_frames);p=zlk_str(p," of 15, measurement used ");p=zlk_int(p,(int32_t)z7_zlk_used);
    p=zlk_str(p,", common ");p=zlk_int(p,z7_zlk_common[0]);*p++=' ';p=zlk_int(p,z7_zlk_common[1]);
    p=zlk_str(p,", state ");p=zlk_int(p,(int32_t)z7_zlk_state);p=zlk_str(p,", plan error ");p=zlk_int(p,(int32_t)error);p=zlk_str(p,"\r\n");
    uint32_t bytes=(uint32_t)(p-z7_zlk_text);
    char *q=zlk_str(z7_zlk_path,"A:\\PSL_");q=z7_pmg_digits(q,z7_pmg_number(z7_pmg_keys[0]),4);q=zlk_str(q,".CSV");*q=0;
    PMG_F(0x101e9f39u,void,const void *,uint32_t)(z7_zlk_text,bytes);
    uint32_t fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_zlk_path,0),actual=0,r=fd;
    if ((int32_t)fd>=0) {
        r=PMG_F(0x1027c049u,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_zlk_text,bytes,&actual);
        uint32_t closed=PMG_F(0x1027bfcdu,uint32_t,uint32_t)(fd);
        if (!r && (closed || actual!=bytes)) r=1;
    }
    if (r) ++z7_zlk_write_errors; else ++z7_zlk_writes;
}
#endif
__attribute__((noinline)) static uint32_t z7_pmg_plans16(struct pmg_plan plan[PMG16_N])
{
    static uint32_t gain[PMG16_N];
    for (uint32_t k=0;k<PMG16_N;++k) gain[k]=k ? plan[k].gain : 1024u;
    z7_pmg_pos16[0][0]=z7_pmg_pos16[0][1]=0;
    pmg16_nominal_table();
#ifdef Z7_PIXEL_MERGE16_LK
    /* Measured positions when enough frames counted, else the earlier plan. */
    zlk_decide(z7_pmg_pos16);
    uint32_t e=pmg16_plans(plan,(const int32_t (*)[2])z7_pmg_pos16,z7_zlk_used ? 0xffffu : z7_pmg_measured,gain,
                           z7_zlk_used ? PMG16_MEASURED : PMG16_COMMON);
    zlk_write(plan,e);
    return e;
#else
    return pmg16_plans(plan,(const int32_t (*)[2])z7_pmg_pos16,z7_pmg_measured,gain,PMG16_COMMON);
#endif
}
#elif defined(Z7_PIXEL_MERGE16_LK)
#error "Z7_PIXEL_MERGE16_LK needs Z7_PIXEL_MERGE16"
#endif
__attribute__((noinline)) static uint32_t z7_pmg_measure(struct pmg_frame frame[PMG_MAXN],struct pmg_plan plan[PMG_MAXN])
{
    void *m[5]={0,0,0,0,0};
    uint8_t *header=z7_pmg_alloc(PMG_HEADER_BYTES,&m[0]);
    uint8_t *packed=z7_pmg_alloc(PMG_PACKED_BAND,&m[1]);
    uint16_t *ring=z7_pmg_alloc(3u*PMG_RAW_W*2u,&m[2]);
    struct pmg_probe *probe0=z7_pmg_alloc(sizeof(struct pmg_probe),&m[3]);
    struct pmg_probe *probek=z7_pmg_alloc(sizeof(struct pmg_probe),&m[4]);
    static int64_t surface[(2*PMG_SEARCH+1)*(2*PMG_SEARCH+1)];
    uint32_t e=header && packed && ring && probe0 && probek ? PMG_OK : PMG_E_MEMORY;
    z7_pmg_measured=0;
    plan[0]=pmg_nominal(0);
#ifdef Z7_PIXEL_MERGE16_LK
    void *zraw=0;struct zlk_job *zj=0;
    if (!e && z7_pmg_count==PMG16_N) { zj=z7_pmg_alloc(sizeof(struct zlk_job),&zraw);zlk_start(zj); }
#endif
    for (uint32_t k=0;!e && k<PMG_N;++k) {
        uint32_t fd=z7_pmg_open(z7_pmg_keys[k]),position=0;
        if ((int32_t)fd<0) { e=PMG_E_OPEN;break; }
        struct pmg_probe *probe=k ? probek : probe0;
        if (!z7_pmg_read(fd,header,PMG_HEADER_BYTES)) e=PMG_E_READ;
        else e=pmg_parse(header,PMG_HEADER_BYTES,&frame[k]);
        position=PMG_HEADER_BYTES;
        if (!e && !z7_pmg_skip(fd,&position,frame[k].strip+(PMG_PROBE_TOP-1u)*(uint32_t)PMG_STRIDE,header,PMG_CHUNK)) e=PMG_E_READ;
        /* Rows PROBE_TOP-1 .. PROBE_TOP+PROBE_ROWS; proxy row r needs r-1..r+1. */
        for (uint32_t j=0;!e && j<PMG_PROBE_READ;j+=PMG_BAND) {
            uint32_t rows=PMG_PROBE_READ-j>PMG_BAND ? PMG_BAND : PMG_PROBE_READ-j;
            if (!z7_pmg_read(fd,packed,rows*PMG_STRIDE)) { e=PMG_E_READ;break; }
            for (uint32_t r=0;r<rows;++r) {
                uint32_t n=j+r;   /* raw row PROBE_TOP-1+n */
                pmg_unpack(ring+(n%3u)*PMG_RAW_W,packed+r*PMG_STRIDE);
#ifdef Z7_PIXEL_MERGE16_LK
                zlk_row(zj,k,ring+(n%3u)*PMG_RAW_W,PMG_PROBE_TOP-1u+n,&frame[k]);
#endif
                if (n>=2u) pmg_probe_row(probe,ring+((n-2u)%3u)*PMG_RAW_W,ring+((n-1u)%3u)*PMG_RAW_W,ring+(n%3u)*PMG_RAW_W,
                                         PMG_PROBE_TOP+n-2u);
            }
        }
        z7_pmg_close(&fd);
#ifdef Z7_PIXEL_MERGE16_LK
        if (!e) zlk_finish(zj,k);
#endif
        if (!e && k) {
            uint32_t measured=0;int32_t shift16[2];
            e=pmg_align_frame(probe0,probek,PMG_CORNER(k),&plan[k],&measured,shift16,surface);
            z7_pmg_measured|=measured<<k;
#if Z7_PIXEL_MERGE16
            z7_pmg_pos16[k][0]=shift16[0];z7_pmg_pos16[k][1]=shift16[1];
#endif
        }
        z7_pmg_percent=PMG_MEASURE_PERCENT(k);
        z7_vm_sleep(1);
    }
    for (uint32_t i=5u;i--;) z7_pmg_free(m[i]);
#ifdef Z7_PIXEL_MERGE16_LK
    z7_pmg_free(zraw);
#endif
#if Z7_PIXEL_MERGE16
    if (!e) e=z7_pmg_count==PMG16_N ? z7_pmg_plans16(plan) : PMG_PHASES(plan);
#else
    if (!e) e=PMG_PHASES(plan);
#endif
    for (uint32_t k=0;k<PMG_N;++k) {
        z7_pmg_plan_words[k][0]=(uint32_t)plan[k].ix;z7_pmg_plan_words[k][1]=(uint32_t)plan[k].iy;
        z7_pmg_plan_words[k][2]=(uint32_t)plan[k].fx;z7_pmg_plan_words[k][3]=(uint32_t)plan[k].fy;
        z7_pmg_plan_words[k][4]=plan[k].gain;
    }
    return e;
}

#ifdef Z7_PIXEL_JPEG
_Static_assert(PMG_JPEG_ROWS%PMG_BAND==0,"JPEG MCU rows end on band boundaries");
/* The encoder hands over 32 KB pieces from its 64-byte aligned buffer. */
static uint32_t z7_pmg_jpeg_sink(void *ctx,const uint8_t *data,uint32_t bytes)
{
    (void)ctx;
    return z7_pmg_write(z7_pmg_jpeg_fd,data,bytes);
}
#endif
#ifdef Z7_PIXEL_NEFX
/* Fourth output, before any raw: frame 0's bytes up to its raw strip, with
 * its pictures blanked, read through a second handle (the camera probe held
 * 30 read handles on one file). */
__attribute__((noinline)) static uint32_t z7_pmg_nefx_start(struct pmg_nefx *x,uint32_t strip)
{
    static char npath[24];
    void *hraw=0;
    uint8_t *h=z7_pmg_alloc(PMG_HEADER_BYTES,&hraw);
    uint32_t src=UINT32_MAX,e=h ? PMG_OK : PMG_E_MEMORY;
    if (!e) { src=z7_pmg_open(z7_pmg_keys[0]);if ((int32_t)src<0) e=PMG_E_OPEN; }
    if (!e && !z7_pmg_read(src,h,PMG_HEADER_BYTES)) e=PMG_E_READ;
    if (!e) e=pmg_nefx_plan(x,h,PMG_HEADER_BYTES,strip,PMG_N);
    if (!e) {
        z7_pmg_output_path(npath,z7_pmg_keys[0],3,1);
        z7_pmg_nefx_fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(npath,0);
        if ((int32_t)z7_pmg_nefx_fd<0) e=PMG_E_CREATE;
    }
    for (uint32_t at=0;!e && at<x->raw_at;) {
        uint32_t bytes=x->raw_at-at>PMG_HEADER_BYTES ? PMG_HEADER_BYTES : x->raw_at-at;
        if (at && !z7_pmg_read(src,h,bytes)) { e=PMG_E_READ;break; }
        pmg_nefx_prefix(x,h,at,bytes);
        if (!z7_pmg_write(z7_pmg_nefx_fd,h,bytes)) { e=PMG_E_WRITE;break; }
        at+=bytes;
    }
    z7_pmg_close(&src);
    z7_pmg_free(hraw);
    return e;
}
#endif
/* Pass 2: merge with the plans. Each frame keeps a ring of PMG_BAND+4
 * unpacked rows (two-row halo for the fractional blend), filled
 * sequentially from raw row TOP+iy-2. */
__attribute__((noinline)) static uint32_t z7_pmg_merge(const struct pmg_frame frame[PMG_MAXN],const struct pmg_plan plan[PMG_MAXN],uint32_t *out_fd)
{
    enum { RING=PMG_BAND+4u };
#ifdef Z7_PIXEL_DNG
    void *m[4]={0,0,0,0};
#else
    void *m[3]={0,0,0};
#endif
    uint8_t *packed=z7_pmg_alloc(PMG_PACKED_BAND,&m[0]);
    uint16_t *ring=z7_pmg_alloc(PMG_N*RING*PMG_RAW_W*2u,&m[1]);
    uint8_t *out=z7_pmg_alloc(PMG_OUT_BAND,&m[2]);
#ifdef Z7_PIXEL_MERGE8
    static uint32_t fd[PMG_MAXN];
    for (uint32_t k=0;k<PMG_MAXN;++k) fd[k]=UINT32_MAX;
#else
    uint32_t fd[4]={UINT32_MAX,UINT32_MAX,UINT32_MAX,UINT32_MAX};
#endif
    uint32_t e=packed && ring && out ? PMG_OK : PMG_E_MEMORY;
#ifdef Z7_PIXEL_DNG
    uint8_t *dng=z7_pmg_alloc(PMG_OUT_BAND,&m[3]);
    if (!dng) e=PMG_E_MEMORY;
#endif
    for (uint32_t k=0;!e && k<PMG_N;++k) {
        uint32_t position=0;
        fd[k]=z7_pmg_open(z7_pmg_keys[k]);
        if ((int32_t)fd[k]<0) { e=PMG_E_OPEN;break; }
        uint32_t first=(uint32_t)((int32_t)PMG_TOP+plan[k].iy-2);
        if (!z7_pmg_skip(fd[k],&position,frame[k].strip+first*(uint32_t)PMG_STRIDE,out,PMG_OUT_BAND & ~63u)) { e=PMG_E_READ;break; }
        uint16_t *base=ring+k*RING*PMG_RAW_W;
        for (uint32_t r=0;r<RING;r+=4u) {          /* 12 rows in reads of 4 */
            if (!z7_pmg_read(fd[k],packed,4u*PMG_STRIDE)) { e=PMG_E_READ;break; }
            for (uint32_t i=0;i<4u;++i) pmg_unpack(base+(r+i)*PMG_RAW_W,packed+i*PMG_STRIDE);
        }
        z7_vm_sleep(1);
    }
    if (!e) {
        char path[24];
#ifdef Z7_PIXEL_TMP_OUT
        z7_pmg_output_path(path,z7_pmg_keys[0],0,1);z7_pmg_created=1;
#else
        z7_pmg_out_path(path,z7_pmg_keys[0]);
#endif
        *out_fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(path,0);
        if ((int32_t)*out_fd<0) e=PMG_E_CREATE;
        else { pmg_tif_header(out);if (!z7_pmg_write(*out_fd,out,PMG_TIF_HEADER)) e=PMG_E_WRITE; }
    }
#ifdef Z7_PIXEL_DNG
    if (!e) {
        static char dpath[24];
#ifdef Z7_PIXEL_TMP_OUT
        z7_pmg_output_path(dpath,z7_pmg_keys[0],1,1);
#else
        z7_pmg_out_path(dpath,z7_pmg_keys[0]);
        for (uint32_t i=0;dpath[i];++i) if (dpath[i]=='.') { dpath[i+1]='D';dpath[i+2]='N';dpath[i+3]='G';break; }
#endif
        z7_pmg_dng_fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(dpath,0);
        if ((int32_t)z7_pmg_dng_fd<0) e=PMG_E_CREATE;
        else if (!pmg_dng_header(dng,&frame[0]) || !z7_pmg_write(z7_pmg_dng_fd,dng,PMG_DNG_HEADER)) e=PMG_E_WRITE;
    }
#endif
#ifdef Z7_PIXEL_JPEG
    /* Third output: a baseline JPEG of the TIF rows (encoder state ~430 KB). */
    void *jraw=0;
    struct pmg_jpeg *jpeg=e ? 0 : z7_pmg_alloc(sizeof(struct pmg_jpeg),&jraw);
    if (!e && !jpeg) e=PMG_E_MEMORY;
    if (!e) {
        static char jpath[24];
        z7_pmg_output_path(jpath,z7_pmg_keys[0],2,1);
        z7_pmg_jpeg_fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(jpath,0);
        if ((int32_t)z7_pmg_jpeg_fd<0) e=PMG_E_CREATE; else pmg_jpeg_start(jpeg);
    }
#endif
#ifdef Z7_PIXEL_NEFX
    /* Fourth output: NEFX from the DNG rows (writer state ~1.9 MB). */
    void *nraw=0;
    struct pmg_nefx *nefx=e ? 0 : z7_pmg_alloc(sizeof(struct pmg_nefx),&nraw);
    if (!e && !nefx) e=PMG_E_MEMORY;
    if (!e) e=z7_pmg_nefx_start(nefx,frame[0].strip);
#endif
    for (uint32_t y=0;!e && y<PMG_H;y+=PMG_BAND) {
        for (uint32_t r=0;r<PMG_BAND;++r) {
            PMG_SCRATCH const uint16_t *centre[PMG_MAXN];
            for (uint32_t k=0;k<PMG_N;++k) centre[k]=ring+(k*RING+r+2u)*PMG_RAW_W;
            PMG_ROW((uint16_t *)(out+r*PMG_OUT_ROW),centre,y+r,&frame[0],plan);
        }
        if (!z7_pmg_write(*out_fd,out,PMG_OUT_BAND)) { e=PMG_E_WRITE;break; }
#ifdef Z7_PIXEL_DNG
        for (uint32_t r=0;r<PMG_BAND;++r) {
            PMG_SCRATCH const uint16_t *centre[PMG_MAXN];
            for (uint32_t k=0;k<PMG_N;++k) centre[k]=ring+(k*RING+r+2u)*PMG_RAW_W;
            PMG_ROW_DNG((uint16_t *)(dng+r*PMG_OUT_ROW),centre,y+r,&frame[0],plan);
        }
        if (!z7_pmg_write(z7_pmg_dng_fd,dng,PMG_OUT_BAND)) { e=PMG_E_WRITE;break; }
#endif
#ifdef Z7_PIXEL_NEFX
        if (!z7_pmg_write(z7_pmg_nefx_fd,dng,pmg_nefx_rows(nefx,(uint16_t *)dng,PMG_BAND))) { e=PMG_E_WRITE;break; }
#endif
#ifdef Z7_PIXEL_JPEG
        if (!pmg_jpeg_rows(jpeg,(const uint16_t *)out,PMG_BAND,z7_pmg_jpeg_sink,0)) { e=PMG_E_WRITE;break; }
#endif
        z7_pmg_percent=16u+(y+PMG_BAND)*84u/PMG_H;
        if (y+PMG_BAND<PMG_H)
            for (uint32_t k=0;k<PMG_N;++k) {
                uint16_t *base=ring+k*RING*PMG_RAW_W;
                /* Keep the last four rows as the next band's halo, read eight new. */
                for (uint32_t i=0;i<4u*PMG_RAW_W;++i) base[i]=base[PMG_BAND*PMG_RAW_W+i];
                if (!z7_pmg_read(fd[k],packed,PMG_PACKED_BAND)) { e=PMG_E_READ;break; }
                for (uint32_t i=0;i<PMG_BAND;++i) pmg_unpack(base+(4u+i)*PMG_RAW_W,packed+i*PMG_STRIDE);
            }
        z7_vm_sleep(1);
    }
    for (uint32_t k=0;k<PMG_N;++k) z7_pmg_close(&fd[k]);
#ifdef Z7_PIXEL_JPEG
    if (!e && !pmg_jpeg_finish(jpeg,z7_pmg_jpeg_sink,0)) e=PMG_E_WRITE;
    z7_pmg_close(&z7_pmg_jpeg_fd);
    z7_pmg_free(jraw);
#endif
#ifdef Z7_PIXEL_NEFX
    if (!e && (!pmg_nefx_done(nefx) || !z7_pmg_write(z7_pmg_nefx_fd,nefx->note,nefx->note_total) ||
               !z7_pmg_write(z7_pmg_nefx_fd,nefx->dirs,nefx->dirs_bytes))) e=PMG_E_WRITE;
    z7_pmg_close(&z7_pmg_nefx_fd);
    z7_pmg_free(nraw);
#endif
#ifdef Z7_PIXEL_DNG
    z7_pmg_close(&z7_pmg_dng_fd);
    for (uint32_t i=4u;i--;) z7_pmg_free(m[i]);
#else
    for (uint32_t i=3u;i--;) z7_pmg_free(m[i]);
#endif
    return e;
}

#if Z7_PIXEL_MERGE16
/* Pass 2 for sixteen shots: a 2x TIF and DNG (16512 x 11008, about 1.09 GB
 * each); no JPEG or NEFX yet. All sixteen files stay open (the camera held 30
 * handles). Each frame keeps a ring of 4+4 unpacked rows; every band of four
 * raw rows gives eight 2x rows, computed into one buffer for the TIF and then
 * again for the DNG. About 3 MB in all, less than the 8-shot NEFX merge. */
enum { PMG16_BAND=4, PMG16_RING=PMG16_BAND+4, PMG16_OUT_BAND=2*PMG16_BAND*PMG16_OUT_ROW };
_Static_assert(PMG_H%PMG16_BAND==0,"whole bands");
__attribute__((noinline)) static uint32_t z7_pmg_merge16(const struct pmg_frame frame[PMG_MAXN],const struct pmg_plan plan[PMG_MAXN],uint32_t *out_fd)
{
    void *m[3]={0,0,0};
    uint8_t *packed=z7_pmg_alloc(PMG16_BAND*PMG_STRIDE,&m[0]);
    uint16_t *ring=z7_pmg_alloc(PMG16_N*PMG16_RING*PMG_RAW_W*2u,&m[1]);
    uint8_t *out=z7_pmg_alloc(PMG16_OUT_BAND,&m[2]);
    static uint32_t fd[PMG16_N];
    static const uint16_t *centre[PMG16_N];
    static char path[24],dpath[24];
    for (uint32_t k=0;k<PMG16_N;++k) fd[k]=UINT32_MAX;
    uint32_t e=packed && ring && out ? PMG_OK : PMG_E_MEMORY;
    for (uint32_t k=0;!e && k<PMG16_N;++k) {
        uint32_t position=0;
        fd[k]=z7_pmg_open(z7_pmg_keys[k]);
        if ((int32_t)fd[k]<0) { e=PMG_E_OPEN;break; }
        uint32_t first=(uint32_t)((int32_t)PMG_TOP+plan[k].iy-2);
        if (!z7_pmg_skip(fd[k],&position,frame[k].strip+first*(uint32_t)PMG_STRIDE,out,PMG16_OUT_BAND & ~63u)) { e=PMG_E_READ;break; }
        uint16_t *base=ring+k*PMG16_RING*PMG_RAW_W;
        for (uint32_t r=0;r<PMG16_RING;r+=PMG16_BAND) {   /* 8 rows in reads of 4 */
            if (!z7_pmg_read(fd[k],packed,PMG16_BAND*PMG_STRIDE)) { e=PMG_E_READ;break; }
            for (uint32_t i=0;i<PMG16_BAND;++i) pmg_unpack(base+(r+i)*PMG_RAW_W,packed+i*PMG_STRIDE);
        }
        z7_vm_sleep(1);
    }
    if (!e) {
        z7_pmg_output_path(path,z7_pmg_keys[0],0,1);z7_pmg_created=1;
        *out_fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(path,0);
        if ((int32_t)*out_fd<0) e=PMG_E_CREATE;
        else if (!pmg16_tif_header(out) || !z7_pmg_write(*out_fd,out,PMG_TIF_HEADER)) e=PMG_E_WRITE;
    }
    if (!e) {
        z7_pmg_output_path(dpath,z7_pmg_keys[0],1,1);
        z7_pmg_dng_fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(dpath,0);
        if ((int32_t)z7_pmg_dng_fd<0) e=PMG_E_CREATE;
        else if (!pmg16_dng_header(out,&frame[0]) || !z7_pmg_write(z7_pmg_dng_fd,out,PMG_DNG_HEADER)) e=PMG_E_WRITE;
    }
    for (uint32_t y=0;!e && y<PMG_H;y+=PMG16_BAND) {
        for (uint32_t dng=0;!e && dng<2u;++dng) {
            for (uint32_t r=0;r<2u*PMG16_BAND;++r) {
                for (uint32_t k=0;k<PMG16_N;++k) centre[k]=ring+(k*PMG16_RING+(r>>1)+2u)*PMG_RAW_W;
                pmg16_row((uint16_t *)(out+r*PMG16_OUT_ROW),centre,2u*y+r,&frame[0],plan,dng);
            }
            if (!z7_pmg_write(dng ? z7_pmg_dng_fd : *out_fd,out,PMG16_OUT_BAND)) e=PMG_E_WRITE;
        }
        z7_pmg_percent=16u+(y+PMG16_BAND)*84u/PMG_H;
        if (!e && y+PMG16_BAND<PMG_H)
            for (uint32_t k=0;k<PMG16_N;++k) {
                uint16_t *base=ring+k*PMG16_RING*PMG_RAW_W;
                /* Keep the last four rows as the next band's halo, read four new. */
                for (uint32_t i=0;i<4u*PMG_RAW_W;++i) base[i]=base[PMG16_BAND*PMG_RAW_W+i];
                if (!z7_pmg_read(fd[k],packed,PMG16_BAND*PMG_STRIDE)) { e=PMG_E_READ;break; }
                for (uint32_t i=0;i<PMG16_BAND;++i) pmg_unpack(base+(4u+i)*PMG_RAW_W,packed+i*PMG_STRIDE);
            }
        z7_vm_sleep(1);
    }
    for (uint32_t k=0;k<PMG16_N;++k) z7_pmg_close(&fd[k]);
    z7_pmg_close(&z7_pmg_dng_fd);
    for (uint32_t i=3u;i--;) z7_pmg_free(m[i]);
    return e;
}
#endif
/* Worker task only. The worker shares the resident loader task's small stack:
 * keeping the merge out of line (and its arrays static) leaves the routine
 * the worker always runs at its previous frame size. Inlining it grew that
 * frame by 88 bytes and the emulator's stack overflowed inside Nikon's open
 * wrapper (172 bytes of its own). */
#ifdef Z7_PIXEL_CAL_MEASURE
#include "pixel_cal_measure.h"
#endif
#ifdef Z7_PIXEL_FOP
#include "pixel_file_probe.h"
#endif
static struct pmg_frame z7_pmg_frames[PMG_MAXN];
static struct pmg_plan z7_pmg_plans[PMG_MAXN];
#ifdef Z7_PIXEL_TMP_OUT
#if defined(Z7_PIXEL_NEFX)
#define PMG_OUTPUTS 4u
#elif defined(Z7_PIXEL_JPEG)
#define PMG_OUTPUTS 3u
#elif defined(Z7_PIXEL_DNG)
#define PMG_OUTPUTS 2u
#else
#define PMG_OUTPUTS 1u
#endif
#if Z7_PIXEL_MERGE16
#define PMG_OUTPUTS_NOW (z7_pmg_count==PMG16_N ? 2u : PMG_OUTPUTS)   /* 16 shots: TIF and DNG */
#else
#define PMG_OUTPUTS_NOW PMG_OUTPUTS
#endif
/* Files closed. A failed merge drops its partial files; a complete one is
 * renamed into place, replacing an earlier merge of the same group only now.
 * If a rename is refused the complete .TMP stays on the card (E16). */
__attribute__((noinline)) static uint32_t z7_pmg_finish(uint32_t e)
{
    static char tmp[24],fin[24];
    uint32_t r=e;
    for (uint32_t k=0;k<PMG_OUTPUTS_NOW;++k) {
        z7_pmg_output_path(tmp,z7_pmg_keys[0],k,1);
        if (e) { PMG_F(0x1027c129u,uint32_t,const char *)(tmp);continue; }
        z7_pmg_output_path(fin,z7_pmg_keys[0],k,0);
        if (PMG_F(0x1027c103u,uint32_t,const char *,const char *)(tmp,fin)) {
            /* Refused: most likely an earlier output with the same name. Replace it only
             * if the new file is really there, so a missing one never costs the old. */
            uint32_t fd=PMG_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(tmp,0,0);
            if ((int32_t)fd<0) { r=PMG_E_RENAME;continue; }
            z7_pmg_close(&fd);
            PMG_F(0x1027c129u,uint32_t,const char *)(fin);
            if (PMG_F(0x1027c103u,uint32_t,const char *,const char *)(tmp,fin)) r=PMG_E_RENAME;
        }
    }
    return r;
}
#endif
__attribute__((noinline)) static void z7_pmg_run_request(void)
{
    uint32_t started=z7_pn_now(),out_fd=UINT32_MAX;
    struct pmg_frame *frame=z7_pmg_frames;struct pmg_plan *plan=z7_pmg_plans;
    z7_pmg_bytes_written=0;
#ifdef Z7_PIXEL_FOP
    if (!z7_fop_done) { z7_fop_done=1;z7_fop_run(z7_pmg_keys[0]);started=z7_pn_now();z7_pmg_bytes_written=0; }
#endif
    uint32_t e=z7_pmg_measure(frame,plan);
#ifdef Z7_PIXEL_FOP
    uint32_t measured_at=z7_pn_now();
#endif
#ifdef Z7_PIXEL_TMP_OUT
    z7_pmg_created=0;
#endif
#if Z7_PIXEL_MERGE16
    if (!e) e=z7_pmg_count==PMG16_N ? z7_pmg_merge16(frame,plan,&out_fd) : z7_pmg_merge(frame,plan,&out_fd);
#else
    if (!e) e=z7_pmg_merge(frame,plan,&out_fd);
#endif
    z7_pmg_close(&out_fd);
#ifdef Z7_PIXEL_TMP_OUT
    if (z7_pmg_created) e=z7_pmg_finish(e);
#endif
    z7_pmg_ms=z7_pn_now()-started;
#ifdef Z7_PIXEL_FOP
    z7_fop_times(measured_at-started,z7_pn_now()-measured_at,e,z7_pmg_bytes_written);
#endif
    z7_pmg_error=e;
    __atomic_store_n(&z7_pmg_state,e ? PMG_FAILED : PMG_SAVED,__ATOMIC_RELEASE);
    z7_pmg_save(1);
}
__attribute__((noinline)) static void z7_pmg_load_once(void) { z7_pmg_loaded=1;z7_pmg_load(); }
static void z7_pmg_worker(void)
{
    if (!z7_pmg_loaded) z7_pmg_load_once();
    if (__atomic_exchange_n(&z7_pmg_request,0u,__ATOMIC_ACQ_REL)) z7_pmg_run_request();
#ifdef Z7_PIXEL_CAL_MEASURE
    z7_pcm_worker();
#endif
}
#endif
