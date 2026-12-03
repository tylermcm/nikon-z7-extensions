/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 file-call probe for the
 * pixel-shift merge groundwork (merge design item 0).
 *
 * The merge has only used open/read/create/write/close on the camera. Longer
 * merges need seek, rename and delete, and 8/16/32 shots need to know how
 * many files can be open at once. Static analysis of C 3.80 (Dec 3):
 *   seek   1027C077(fd, offset, whence, &pos)  request kind 0x0A (+0x1C fd,
 *          +0x34 offset, +0x38 whence, +0x3C &pos); Nikon's own reader at
 *          105238B2 calls (fd,0,2,&pos) for the size, then (fd,0,0,&pos);
 *   rename 1027C103(old, new)                  kind 0x0E (+0x4C, +0x50);
 *   delete 1027C129(path)                      kind 0x0F (+0x10).
 * Once per boot, at the start of the first In-camera merge, the worker runs
 * each call on its own scratch file (A:\Z7FOP.TMP, 256 KB) and on the
 * group's first NEF (read only), and writes every raw return value to
 * A:\Z7FOP.LOG. The merge's own phase times are appended when it ends.
 * Nothing else on the card is touched.
 */
#ifndef Z7_PIXEL_FILE_PROBE_H
#define Z7_PIXEL_FILE_PROBE_H
enum { FOP_TMP_BYTES=0x40000u, FOP_HANDLES=40u, FOP_NEF_AT=30000000u };
static const char z7_fop_tmp[]="A:\\Z7FOP.TMP",z7_fop_ren[]="A:\\Z7FOP.REN",z7_fop_log_path[]="A:\\Z7FOP.LOG";
volatile uint32_t z7_fop_done,z7_fop_writes,z7_fop_handles,z7_fop_flags;
static _Alignas(64) char z7_fop_text[2048];
static uint32_t z7_fop_len;
static uint32_t z7_fop_fds[FOP_HANDLES];

static uint32_t z7_fop_seek(uint32_t fd,uint32_t offset,uint32_t whence,uint32_t *pos)
{ return PMG_F(0x1027c077u,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t *)(fd,offset,whence,pos); }
static uint32_t z7_fop_open(const char *path) { return PMG_F(0x1027bfa3u,uint32_t,const char *,uint32_t,uint32_t)(path,0,0); }
static uint32_t z7_fop_pattern(uint32_t i) { return i*0x9e3779b1u+0x12345678u; }

static void z7_fop_put(const char *s) { while (*s && z7_fop_len<sizeof(z7_fop_text)-1u) z7_fop_text[z7_fop_len++]=*s++; }
static void z7_fop_hex(uint32_t v)
{
    char t[11];t[0]='0';t[1]='x';
    for (uint32_t i=0;i<8u;++i) t[2u+i]="0123456789ABCDEF"[(v>>(28u-4u*i))&15u];
    t[10]=0;z7_fop_put(t);
}
static void z7_fop_dec(uint32_t v) { char t[12],*p=z7_pcm_int(t,(int32_t)v);*p=0;z7_fop_put(t); }
static void z7_fop_item(const char *name,uint32_t v,int hex) { z7_fop_put(name);z7_fop_put("=");if (hex) z7_fop_hex(v); else z7_fop_dec(v);z7_fop_put(" "); }
static void z7_fop_line(void) { z7_fop_put("\r\n"); }
/* Rewrite the whole log after every step, so a hang still leaves the last result. */
__attribute__((noinline)) static void z7_fop_save(void)
{
    uint32_t fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_fop_log_path,0);
    if ((int32_t)fd<0) return;
    if (z7_pmg_write(fd,z7_fop_text,z7_fop_len)) ++z7_fop_writes;
    z7_pmg_close(&fd);
}

/* Read 64 bytes at the current position and compare with the scratch pattern at byte offset at. */
static uint32_t z7_fop_check(uint32_t fd,uint8_t *buf,uint32_t at)
{
    if (!z7_pmg_read(fd,buf,64u)) return 0;
    for (uint32_t i=0;i<16u;++i) {
        uint32_t w=buf[4u*i]|(uint32_t)buf[4u*i+1u]<<8|(uint32_t)buf[4u*i+2u]<<16|(uint32_t)buf[4u*i+3u]<<24;
        if (w!=z7_fop_pattern(at/4u+i)) return 0;
    }
    return 1;
}

__attribute__((noinline)) static void z7_fop_run(uint32_t nef_key)
{
    void *m=0;uint8_t *buf=z7_pmg_alloc(PMG_CHUNK,&m);
    z7_fop_len=0;z7_fop_put("# Z7 file-call probe v1 (pixel_file_probe.h)\r\n");
    if (!buf) { z7_fop_put("memory=fail\r\n");z7_fop_save();return; }
    uint32_t pos,r,fd,t0;
    /* 1. Scratch file: 256 KB pattern. */
    fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(z7_fop_tmp,0);
    z7_fop_item("create",fd,1);
    if ((int32_t)fd>=0) {
        for (uint32_t i=0;i<PMG_CHUNK/4u;++i) {
            uint32_t w=z7_fop_pattern(i);
            buf[4u*i]=(uint8_t)w;buf[4u*i+1u]=(uint8_t)(w>>8);buf[4u*i+2u]=(uint8_t)(w>>16);buf[4u*i+3u]=(uint8_t)(w>>24);
        }
        z7_fop_item("write",z7_pmg_write(fd,buf,FOP_TMP_BYTES),0);
        z7_pmg_close(&fd);
    }
    z7_fop_line();z7_fop_save();
    /* 2. Seek within it: end, absolute, relative. */
    fd=z7_fop_open(z7_fop_tmp);z7_fop_item("open",fd,1);
    if ((int32_t)fd>=0) {
        pos=0xffffffffu;r=z7_fop_seek(fd,0,2,&pos);z7_fop_item("seek_end_r",r,1);z7_fop_item("pos",pos,0);
        pos=0xffffffffu;r=z7_fop_seek(fd,100000u,0,&pos);z7_fop_item("seek_set_r",r,1);z7_fop_item("pos",pos,0);
        z7_fop_item("data_ok",z7_fop_check(fd,buf,100000u),0);
        pos=0xffffffffu;r=z7_fop_seek(fd,4096u,1,&pos);z7_fop_item("seek_cur_r",r,1);z7_fop_item("pos",pos,0);
        z7_fop_item("data_ok",z7_fop_check(fd,buf,100000u+64u+4096u),0);
        z7_pmg_close(&fd);
    }
    z7_fop_line();z7_fop_save();
    /* 3. The NEF: seek to 30 MB vs reading up to it. Read only. */
    if (z7_pmg_key_valid(nef_key)) {
        static _Alignas(64) uint8_t a[128];
        fd=z7_pmg_open(nef_key);z7_fop_item("nef_open",fd,1);
        if ((int32_t)fd>=0) {
            t0=z7_pn_now();pos=0xffffffffu;r=z7_fop_seek(fd,FOP_NEF_AT,0,&pos);
            uint32_t ok=z7_pmg_read(fd,a,64u);
            z7_fop_item("seek_r",r,1);z7_fop_item("pos",pos,0);z7_fop_item("read",ok,0);z7_fop_item("seek_ms",z7_pn_now()-t0,0);
            z7_pmg_close(&fd);
            fd=z7_pmg_open(nef_key);
            if ((int32_t)fd>=0) {
                uint32_t at=0,same=0;t0=z7_pn_now();
                if (z7_pmg_skip(fd,&at,FOP_NEF_AT,buf,PMG_CHUNK) && z7_pmg_read(fd,buf,64u)) {
                    same=1;for (uint32_t i=0;i<64u;++i) if (buf[i]!=a[i]) same=0;
                }
                z7_fop_item("skip_ms",z7_pn_now()-t0,0);z7_fop_item("same_bytes",same,0);
                z7_pmg_close(&fd);
            }
        }
    } else z7_fop_put("nef=none");
    z7_fop_line();z7_fop_save();
    /* 4. Open-handle limit: the scratch file, read only, until refused; all closed again. */
    uint32_t n=0,last=0;
    for (;n<FOP_HANDLES;++n) {
        last=z7_fop_open(z7_fop_tmp);
        if ((int32_t)last<0) break;
        z7_fop_fds[n]=last;
    }
    z7_fop_handles=n;
    uint32_t closed=0;
    for (uint32_t i=n;i--;) if (!PMG_F(0x1027bfcdu,uint32_t,uint32_t)(z7_fop_fds[i])) ++closed;
    z7_fop_item("handles",n,0);z7_fop_item("refused",n<FOP_HANDLES ? last : 0,1);z7_fop_item("closed",closed,0);
    z7_fop_line();z7_fop_save();
    /* 5. Rename, then 6. delete. */
    r=PMG_F(0x1027c103u,uint32_t,const char *,const char *)(z7_fop_tmp,z7_fop_ren);
    z7_fop_item("rename_r",r,1);
    fd=z7_fop_open(z7_fop_tmp);z7_fop_item("old_open",fd,1);if ((int32_t)fd>=0) z7_pmg_close(&fd);
    fd=z7_fop_open(z7_fop_ren);z7_fop_item("new_open",fd,1);if ((int32_t)fd>=0) z7_pmg_close(&fd);
    z7_fop_line();z7_fop_save();
    r=PMG_F(0x1027c129u,uint32_t,const char *)(z7_fop_ren);
    z7_fop_item("delete_r",r,1);
    fd=z7_fop_open(z7_fop_ren);z7_fop_item("after_open",fd,1);if ((int32_t)fd>=0) z7_pmg_close(&fd);
    z7_fop_line();z7_fop_save();
    z7_pmg_free(m);
}
/* Merge phase times, appended after the probe lines. */
__attribute__((noinline)) static void z7_fop_times(uint32_t measure_ms,uint32_t merge_ms,uint32_t error,uint32_t bytes)
{
    z7_fop_item("merge_error",error,0);z7_fop_item("measure_ms",measure_ms,0);z7_fop_item("merge_ms",merge_ms,0);
    z7_fop_item("bytes",bytes,0);z7_fop_line();z7_fop_save();
}
#endif
