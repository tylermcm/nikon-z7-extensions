/* SPDX-License-Identifier: MIT. PC harness for the original-Z7 merge core:
 * runs z7-native-modules/plugins/pixel_merge_core.h on four real NEFs and
 * writes the TIF the camera would write.
 * Usage: harness out.tif a b c d [e f g h] [--nominal] [--bump k dx dy]
 *   eight NEFs need -DZ7_PIXEL_MERGE8 (an 8-shot group: frames 4-7 repeat
 *   the four corners and are placed against frame 0, as on the camera)
 *   --jpeg path (built with -DZ7_PIXEL_JPEG) also write the camera's JPEG
 *   --row-check (Z7_PIXEL_MERGE8, four NEFs) also run pmg_row / pmg_row_dng
 *               and count rows where pmg_row_n / pmg_row_dng_n differ
 *   --nominal   skip alignment (version-1 output)
 *   --bump      move frame k's raw content by whole pixels (simulated tripod bump)
 *   --dng path  also write the DNG the camera would write
 *   --nefx path (built with -DZ7_PIXEL_NEFX) also write the camera's NEFX */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "pixel_merge_core.h"
#include "pixel_merge_dng.h"
#ifdef Z7_PIXEL_JPEG
#include "pixel_merge_jpeg.h"
static uint32_t jpeg_sink(void *ctx,const uint8_t *data,uint32_t bytes) { return fwrite(data,1,bytes,(FILE *)ctx)==bytes; }
#endif
#ifdef Z7_PIXEL_NEFX
#include "pixel_merge_nefx.h"
#endif

static uint16_t *load_raw(FILE *in,const struct pmg_frame *f)
{
    uint16_t *raw=malloc((size_t)PMG_RAW_W*PMG_RAW_H*2);
    static uint8_t packed[PMG_STRIDE];
    if (!raw || fseek(in,(long)f->strip,SEEK_SET)) return 0;
    for (uint32_t y=0;y<PMG_RAW_H;++y) {
        if (fread(packed,1,PMG_STRIDE,in)!=PMG_STRIDE) return 0;
        pmg_unpack(raw+(size_t)y*PMG_RAW_W,packed);
    }
    return raw;
}
static void bump(uint16_t *raw,int dx,int dy)
{
    /* content moves by (dx,dy): out(x,y)=in(x-dx,y-dy), edges clamped */
    uint16_t *copy=malloc((size_t)PMG_RAW_W*PMG_RAW_H*2);
    memcpy(copy,raw,(size_t)PMG_RAW_W*PMG_RAW_H*2);
    for (int y=0;y<PMG_RAW_H;++y) for (int x=0;x<PMG_RAW_W;++x) {
        int sx=x-dx,sy=y-dy;
        while (sx<0) sx+=2; while (sx>=PMG_RAW_W) sx-=2; while (sy<0) sy+=2; while (sy>=PMG_RAW_H) sy-=2;
        raw[(size_t)y*PMG_RAW_W+x]=copy[(size_t)sy*PMG_RAW_W+sx];
    }
    free(copy);
}

int main(int argc,char **argv)
{
    int n=0;
    while (2+n<argc && strncmp(argv[2+n],"--",2)) ++n;
#ifdef Z7_PIXEL_MERGE8
    if (n!=4 && n!=8) { fprintf(stderr,"usage: %s out.tif a b c d [e f g h] [--nominal] [--bump k dx dy] [--dng path] [--row-check]\n",argv[0]); return 2; }
#else
    if (n!=4) { fprintf(stderr,"usage: %s out.tif a b c d [--nominal] [--bump k dx dy] [--dng path]\n",argv[0]); return 2; }
#endif
    int nominal=0,bk=-1,bdx=0,bdy=0,row_check=0;const char *dng=0,*jpg=0,*nefx=0;
    for (int i=2+n;i<argc;++i) {
        if (!strcmp(argv[i],"--nominal")) nominal=1;
        else if (!strcmp(argv[i],"--row-check")) row_check=1;
        else if (!strcmp(argv[i],"--dng") && i+1<argc) dng=argv[++i];
        else if (!strcmp(argv[i],"--jpeg") && i+1<argc) jpg=argv[++i];
        else if (!strcmp(argv[i],"--nefx") && i+1<argc) nefx=argv[++i];
        else if (!strcmp(argv[i],"--bump") && i+3<argc) { bk=atoi(argv[i+1]);bdx=atoi(argv[i+2]);bdy=atoi(argv[i+3]);i+=3; }
    }
    struct pmg_frame f[8]; uint16_t *raw[8];
    static uint8_t header[PMG_HEADER_BYTES];
    for (int k=0;k<n;++k) {
        FILE *in=fopen(argv[2+k],"rb");
        if (!in || fread(header,1,PMG_HEADER_BYTES,in)!=PMG_HEADER_BYTES) { fprintf(stderr,"read %s\n",argv[2+k]); return 1; }
        uint32_t e=pmg_parse(header,PMG_HEADER_BYTES,&f[k]);
        if (e) { fprintf(stderr,"parse %s: error %u\n",argv[2+k],e); return 10+(int)e; }
        raw[k]=load_raw(in,&f[k]); fclose(in);
        if (!raw[k]) return 3;
        if (k==bk) bump(raw[k],bdx,bdy);
    }
    struct pmg_plan plan[8]; uint32_t measured=0; int32_t shift16[8][2]={{0}};
    uint32_t e=PMG_OK;
    if (nominal) for (int k=0;k<n;++k) { plan[k]=pmg_nominal((uint32_t)k&3u);shift16[k][0]=plan[k].ix*16;shift16[k][1]=plan[k].iy*16; }
    else if (n==4) {
        static struct pmg_probe pr[4];
        static int64_t surface[(2*PMG_SEARCH+1)*(2*PMG_SEARCH+1)];
        for (int k=0;k<4;++k)
            for (uint32_t y=PMG_PROBE_TOP;y<PMG_PROBE_TOP+PMG_PROBE_ROWS;++y)
                pmg_probe_row(&pr[k],raw[k]+(size_t)(y-1)*PMG_RAW_W,raw[k]+(size_t)y*PMG_RAW_W,raw[k]+(size_t)(y+1)*PMG_RAW_W,y);
        e=pmg_align(pr,plan,&measured,shift16,surface);
    }
#ifdef Z7_PIXEL_MERGE8
    else {
        /* As z7_pmg_measure: every frame against frame 0, nominal corner k&3. */
        static struct pmg_probe pr[8];
        static int64_t surface[(2*PMG_SEARCH+1)*(2*PMG_SEARCH+1)];
        for (int k=0;k<n;++k)
            for (uint32_t y=PMG_PROBE_TOP;y<PMG_PROBE_TOP+PMG_PROBE_ROWS;++y)
                pmg_probe_row(&pr[k],raw[k]+(size_t)(y-1)*PMG_RAW_W,raw[k]+(size_t)y*PMG_RAW_W,raw[k]+(size_t)(y+1)*PMG_RAW_W,y);
        plan[0]=pmg_nominal(0);
        for (int k=1;!e && k<n;++k) {
            uint32_t m=0;
            e=pmg_align_frame(&pr[0],&pr[k],(uint32_t)k&3u,&plan[k],&m,shift16[k],surface);
            measured|=m<<k;
        }
        if (!e) e=pmg_phases_n(plan,(uint32_t)n);
    }
#endif
    printf("{\"frames\":%d,\"error\":%u,\"measured\":%u,\"plans\":[",n,e,measured);
    for (int k=0;k<n;++k) printf("%s[%d,%d,%d,%d,%u]",k?",":"",plan[k].ix,plan[k].iy,plan[k].fx,plan[k].fy,plan[k].gain);
    printf("],\"shift16\":[");
    for (int k=0;k<n;++k) printf("%s[%d,%d]",k?",":"",shift16[k][0],shift16[k][1]);
    printf("],\"black\":[%u,%u,%u],\"gain\":[%u,%u,%u],\"strip\":%u",f[0].black[0],f[0].black[1],f[0].black[2],
           f[0].gain[0],f[0].gain[1],f[0].gain[2],f[0].strip);
    if (e) { printf("}\n"); return 0; }   /* the camera writes nothing on an alignment error */
    static uint16_t check_row[PMG_W*3];
    unsigned long row_mismatch=0,dng_mismatch=0;
    (void)check_row;(void)row_check;
#ifdef Z7_PIXEL_JPEG
    static struct pmg_jpeg jpeg;
    FILE *jf=jpg ? fopen(jpg,"wb") : 0;
    if (jpg && !jf) return 5;
    if (jf) pmg_jpeg_start(&jpeg);
#else
    if (jpg) { fprintf(stderr,"--jpeg needs -DZ7_PIXEL_JPEG\n"); return 2; }
#endif
    FILE *out=fopen(argv[1],"wb");
    uint8_t tif[PMG_TIF_HEADER]; pmg_tif_header(tif); fwrite(tif,1,sizeof tif,out);
    static uint16_t row[PMG_W*3];
    for (uint32_t y=0;y<PMG_H;++y) {
        const uint16_t *centre[8];
        for (int k=0;k<n;++k) centre[k]=raw[k]+(size_t)((int32_t)(PMG_TOP+y)+plan[k].iy)*PMG_RAW_W;
#ifdef Z7_PIXEL_MERGE8
        pmg_row_n(row,centre,y,&f[0],plan,(uint32_t)n);
        if (row_check && n==4) { pmg_row(check_row,centre,y,&f[0],plan);row_mismatch+=!!memcmp(row,check_row,sizeof row); }
#else
        pmg_row(row,centre,y,&f[0],plan);
#endif
        fwrite(row,2,PMG_W*3,out);
#ifdef Z7_PIXEL_JPEG
        if (jf && !pmg_jpeg_rows(&jpeg,row,1,jpeg_sink,jf)) return 6;
#endif
    }
    fclose(out);
#ifdef Z7_PIXEL_JPEG
    if (jf) { if (!pmg_jpeg_finish(&jpeg,jpeg_sink,jf)) return 6; fclose(jf); }
#endif
#ifdef Z7_PIXEL_NEFX
    if (nefx) {
        /* As the camera: frame 0's bytes with pictures blanked, the DNG rows packed, then the directories. */
        static struct pmg_nefx x;static uint8_t buf[PMG_HEADER_BYTES];
        FILE *src=fopen(argv[2],"rb"),*o=fopen(nefx,"wb");
        if (!src || !o || fread(buf,1,PMG_HEADER_BYTES,src)!=PMG_HEADER_BYTES) return 7;
        if (pmg_nefx_plan(&x,buf,PMG_HEADER_BYTES,f[0].strip,(uint32_t)n)) { fprintf(stderr,"nefx: unexpected NEF layout\n");return 8; }
        for (uint32_t at=0;at<x.raw_at;) {
            uint32_t b=x.raw_at-at>PMG_HEADER_BYTES ? PMG_HEADER_BYTES : x.raw_at-at;
            if (fseek(src,(long)at,SEEK_SET) || fread(buf,1,b,src)!=b) return 7;
            pmg_nefx_prefix(&x,buf,at,b);fwrite(buf,1,b,o);at+=b;
        }
        fclose(src);
        for (uint32_t y=0;y<PMG_H;++y) {
            const uint16_t *centre[8];
            for (int k=0;k<n;++k) centre[k]=raw[k]+(size_t)((int32_t)(PMG_TOP+y)+plan[k].iy)*PMG_RAW_W;
            pmg_row_dng_n(row,centre,y,&f[0],plan,(uint32_t)n);
            fwrite(row,1,pmg_nefx_rows(&x,row,1),o);
        }
        if (!pmg_nefx_done(&x)) return 8;
        fwrite(x.note,1,x.note_total,o);fwrite(x.dirs,1,x.dirs_bytes,o);fclose(o);
    }
#else
    if (nefx) { fprintf(stderr,"--nefx needs -DZ7_PIXEL_NEFX\n"); return 2; }
#endif
    if (dng) {
        FILE *d=fopen(dng,"wb");
        static uint8_t dh[PMG_DNG_HEADER];
        if (!d || !pmg_dng_header(dh,&f[0])) return 4;
        fwrite(dh,1,sizeof dh,d);
        for (uint32_t y=0;y<PMG_H;++y) {
            const uint16_t *centre[8];
            for (int k=0;k<n;++k) centre[k]=raw[k]+(size_t)((int32_t)(PMG_TOP+y)+plan[k].iy)*PMG_RAW_W;
#ifdef Z7_PIXEL_MERGE8
            pmg_row_dng_n(row,centre,y,&f[0],plan,(uint32_t)n);
            if (row_check && n==4) { pmg_row_dng(check_row,centre,y,&f[0],plan);dng_mismatch+=!!memcmp(row,check_row,sizeof row); }
#else
            pmg_row_dng(row,centre,y,&f[0],plan);
#endif
            fwrite(row,2,PMG_W*3,d);
        }
        fclose(d);
    }
    if (row_check) printf(",\"row_check\":{\"tif_rows_differing\":%lu,\"dng_rows_differing\":%lu}",row_mismatch,dng_mismatch);
    printf("}\n");
    return 0;
}
