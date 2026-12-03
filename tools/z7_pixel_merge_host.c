/* SPDX-License-Identifier: MIT. PC harness for the original-Z7 merge core:
 * runs z7-native-modules/plugins/pixel_merge_core.h on four real NEFs and
 * writes the TIF the camera would write.
 * Usage: harness out.tif a b c d [--nominal] [--bump k dx dy]
 *   --nominal   skip alignment (version-1 output)
 *   --bump      move frame k's raw content by whole pixels (simulated tripod bump)
 *   --dng path  also write the DNG the camera would write */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "pixel_merge_core.h"
#include "pixel_merge_dng.h"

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
    if (argc<6) { fprintf(stderr,"usage: %s out.tif a b c d [--nominal] [--bump k dx dy]\n",argv[0]); return 2; }
    int nominal=0,bk=-1,bdx=0,bdy=0;const char *dng=0;
    for (int i=6;i<argc;++i) {
        if (!strcmp(argv[i],"--nominal")) nominal=1;
        else if (!strcmp(argv[i],"--dng") && i+1<argc) dng=argv[++i];
        else if (!strcmp(argv[i],"--bump") && i+3<argc) { bk=atoi(argv[i+1]);bdx=atoi(argv[i+2]);bdy=atoi(argv[i+3]);i+=3; }
    }
    struct pmg_frame f[4]; uint16_t *raw[4];
    static uint8_t header[PMG_HEADER_BYTES];
    for (int k=0;k<4;++k) {
        FILE *in=fopen(argv[2+k],"rb");
        if (!in || fread(header,1,PMG_HEADER_BYTES,in)!=PMG_HEADER_BYTES) { fprintf(stderr,"read %s\n",argv[2+k]); return 1; }
        uint32_t e=pmg_parse(header,PMG_HEADER_BYTES,&f[k]);
        if (e) { fprintf(stderr,"parse %s: error %u\n",argv[2+k],e); return 10+(int)e; }
        raw[k]=load_raw(in,&f[k]); fclose(in);
        if (!raw[k]) return 3;
        if (k==bk) bump(raw[k],bdx,bdy);
    }
    struct pmg_plan plan[4]; uint32_t measured=0; int32_t shift16[4][2]={{0}};
    uint32_t e=PMG_OK;
    if (nominal) for (uint32_t k=0;k<4;++k) { plan[k]=pmg_nominal(k);shift16[k][0]=plan[k].ix*16;shift16[k][1]=plan[k].iy*16; }
    else {
        static struct pmg_probe pr[4];
        static int64_t surface[(2*PMG_SEARCH+1)*(2*PMG_SEARCH+1)];
        for (int k=0;k<4;++k)
            for (uint32_t y=PMG_PROBE_TOP;y<PMG_PROBE_TOP+PMG_PROBE_ROWS;++y)
                pmg_probe_row(&pr[k],raw[k]+(size_t)(y-1)*PMG_RAW_W,raw[k]+(size_t)y*PMG_RAW_W,raw[k]+(size_t)(y+1)*PMG_RAW_W,y);
        e=pmg_align(pr,plan,&measured,shift16,surface);
    }
    printf("{\"error\":%u,\"measured\":%u,\"plans\":[",e,measured);
    for (int k=0;k<4;++k) printf("%s[%d,%d,%d,%d,%u]",k?",":"",plan[k].ix,plan[k].iy,plan[k].fx,plan[k].fy,plan[k].gain);
    printf("],\"shift16\":[");
    for (int k=0;k<4;++k) printf("%s[%d,%d]",k?",":"",shift16[k][0],shift16[k][1]);
    printf("],\"black\":[%u,%u,%u],\"gain\":[%u,%u,%u],\"strip\":%u}\n",f[0].black[0],f[0].black[1],f[0].black[2],
           f[0].gain[0],f[0].gain[1],f[0].gain[2],f[0].strip);
    if (e) return 0;   /* the camera writes nothing on an alignment error */
    FILE *out=fopen(argv[1],"wb");
    uint8_t tif[PMG_TIF_HEADER]; pmg_tif_header(tif); fwrite(tif,1,sizeof tif,out);
    static uint16_t row[PMG_W*3];
    for (uint32_t y=0;y<PMG_H;++y) {
        const uint16_t *centre[4];
        for (int k=0;k<4;++k) centre[k]=raw[k]+(size_t)((int32_t)(PMG_TOP+y)+plan[k].iy)*PMG_RAW_W;
        pmg_row(row,centre,y,&f[0],plan);
        fwrite(row,2,PMG_W*3,out);
    }
    fclose(out);
    if (dng) {
        FILE *d=fopen(dng,"wb");
        static uint8_t dh[PMG_DNG_HEADER];
        if (!d || !pmg_dng_header(dh,&f[0])) return 4;
        fwrite(dh,1,sizeof dh,d);
        for (uint32_t y=0;y<PMG_H;++y) {
            const uint16_t *centre[4];
            for (int k=0;k<4;++k) centre[k]=raw[k]+(size_t)((int32_t)(PMG_TOP+y)+plan[k].iy)*PMG_RAW_W;
            pmg_row_dng(row,centre,y,&f[0],plan);
            fwrite(row,2,PMG_W*3,d);
        }
        fclose(d);
    }
    return 0;
}
