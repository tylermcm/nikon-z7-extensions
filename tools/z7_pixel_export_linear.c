/* SPDX-License-Identifier: MIT. Host-only linear RGB16 -> DNG/NEFX exporter.
 * Uses the existing portable metadata and packed-14-bit writers. The input is
 * camera RGB on the DNG 4x raw scale, black included, no WB/matrix/tone curve.
 * Build with Z7_PIXEL_EXPORT_SCALE=1 or 2. Never compiled into camera modules. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include "pixel_merge_core.h"
#ifndef Z7_PIXEL_EXPORT_SCALE
#define Z7_PIXEL_EXPORT_SCALE 2
#endif
#if Z7_PIXEL_EXPORT_SCALE != 1 && Z7_PIXEL_EXPORT_SCALE != 2
#error Unsupported export scale
#endif
/* Core input parsing retains the original NEF dimensions. Only the following
 * output writers see the enlarged geometry, including DNG strip byte counts. */
#define PMG_W (8256u*Z7_PIXEL_EXPORT_SCALE)
#define PMG_H (5504u*Z7_PIXEL_EXPORT_SCALE)
#define PMG_OUT_ROW (PMG_W*6u)
#include "pixel_merge_dng.h"
#include "pixel_merge_nefx.h"

static int put(FILE *f,const void *p,size_t n) { return fwrite(p,1,n,f)==n; }
static int exif_dimensions(struct pmg_nefx *x)
{
    uint32_t values_at=x->raw_at+PMG_NEFX_RAW_BYTES+x->note_total;
    uint8_t *root=x->dirs+(x->root_at-values_at);
    uint8_t *entry=pmg_nefx_entry(root,0x8769u);
    if (!entry) return 0;
    uint32_t off=pmg_u32(entry+8)-values_at;
    if (off>=x->dirs_bytes) return 0;
    uint8_t *ex=x->dirs+off;
    for (uint32_t i=0;i<2u;++i) {
        entry=pmg_nefx_entry(ex,0xa002u+i);
        if (!entry) continue;
        uint32_t type=pmg_u16(entry+2);
        if (pmg_u32(entry+4)!=1u || (type!=3u && type!=4u)) return 0;
        pmg_nefx_put(entry+8,i ? PMG_H : PMG_W,4);
    }
    return 1;
}
int main(int argc,char **argv)
{
    if (argc!=6) { fprintf(stderr,"usage: export-linear first.NEF camera-rgb16.work out.DNG out.NEFX shots\n");return 2; }
    unsigned shots=(unsigned)strtoul(argv[5],0,10);
    if ((Z7_PIXEL_EXPORT_SCALE==2 && shots!=16u && shots!=32u) ||
        (Z7_PIXEL_EXPORT_SCALE==1 && shots!=4u && shots!=8u)) return 2;
    FILE *src=fopen(argv[1],"rb"),*raw=fopen(argv[2],"rb");
    if (!src || !raw) return 3;
    static uint8_t header[PMG_HEADER_BYTES],dh[PMG_DNG_HEADER];
    struct pmg_frame frame;static struct pmg_nefx nefx;
    if (fread(header,1,sizeof header,src)!=sizeof header || pmg_parse(header,sizeof header,&frame) ||
        !pmg_dng_header(dh,&frame) || pmg_nefx_plan(&nefx,header,sizeof header,frame.strip,shots) ||
        !exif_dimensions(&nefx)) return 4;
    FILE *d=fopen(argv[3],"wbx"),*n=fopen(argv[4],"wbx");
    if (!d || !n) return 5;
    if (!put(d,dh,sizeof dh) || fseek(src,0,SEEK_SET)) return 6;
    for (uint32_t at=0;at<nefx.raw_at;) {
        uint32_t size=nefx.raw_at-at>sizeof header ? sizeof header : nefx.raw_at-at;
        if (fread(header,1,size,src)!=size) return 6;
        pmg_nefx_prefix(&nefx,header,at,size);
        if (!put(n,header,size)) return 6;
        at+=size;
    }
    if (fclose(src)) return 6;
    static uint16_t row[PMG_W*3u];
    for (uint32_t y=0;y<PMG_H;++y) {
        if (fread(row,1,sizeof row,raw)!=sizeof row || !put(d,row,sizeof row)) return 7;
        uint32_t bytes=pmg_nefx_rows(&nefx,row,1u);
        if (!put(n,row,bytes)) return 7;
    }
    if (fgetc(raw)!=EOF || ferror(raw) || !pmg_nefx_done(&nefx) ||
        !put(n,nefx.note,nefx.note_total) || !put(n,nefx.dirs,nefx.dirs_bytes)) return 8;
    if (fclose(raw) || fclose(d) || fclose(n)) return 9;
    printf("{\"width\":%u,\"height\":%u,\"shots\":%u,\"black\":[%u,%u,%u]}\n",
        PMG_W,PMG_H,shots,frame.black[0],frame.black[1],frame.black[2]);
    return 0;
}
