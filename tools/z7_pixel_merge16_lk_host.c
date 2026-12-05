/* SPDX-License-Identifier: MIT. PC harness for the 16-shot automatic
 * placement: z7-native-modules/plugins/pixel_merge_lk.h, the same source the
 * --merge16-lk module runs, built here with -DZ7_PIXEL_MERGE16=1.
 *
 *   z7_pixel_merge16_lk_host rows.bin
 *
 * rows.bin, for each of the sixteen frames: uint32 black[3] (R, G, B) as the
 * module parses them, then raw rows ZLK_TOP .. ZLK_TOP+PLK_W-1 unpacked
 * (PMG_RAW_W uint16 each). Prints one JSON object: per frame the measurement
 * (1/4096 px, frame(p) = frame0(p + d)), then the decision and, when the
 * measurement is used, the merge positions (1/16 px). */
#include <stdio.h>
#include <stdlib.h>
#include "pixel_merge_core.h"
#include "pixel_merge_lk.h"

static struct zlk_job job;
static uint16_t row[PMG_RAW_W];
static int32_t pos[PMG16_N][2];

static void list(const char *name,const int32_t *v,uint32_t n,const char *end)
{
    printf("\"%s\":[",name);
    for (uint32_t i=0;i<n;++i) printf("%s%d",i ? "," : "",v[i]);
    printf("]%s",end);
}

int main(int argc,char **argv)
{
    if (argc!=2) { fprintf(stderr,"usage: %s rows.bin\n",argv[0]);return 2; }
    FILE *f=fopen(argv[1],"rb");
    if (!f) { fprintf(stderr,"open\n");return 1; }
    zlk_start(&job);
    for (uint32_t k=0;k<PMG16_N;++k) {
        struct pmg_frame fr={0,{0,0,0},{0,0,0}};
        if (fread(fr.black,4,3,f)!=3) { fprintf(stderr,"black %u\n",k);return 1; }
        for (uint32_t y=0;y<PLK_W;++y) {
            if (fread(row,2,PMG_RAW_W,f)!=PMG_RAW_W) { fprintf(stderr,"row %u %u\n",k,y);return 1; }
            zlk_row(&job,k,row,ZLK_TOP+y,&fr);
        }
        zlk_finish(&job,k);
    }
    zlk_decide(pos);
    printf("{\"frames\":[");
    for (uint32_t k=0;k<PMG16_N;++k) {
        const struct zlk_frame *r=&z7_zlk[k];int32_t ts[ZLK_TILES];
        for (uint32_t t=0;t<ZLK_TILES;++t) ts[t]=r->ts[t];
        printf("%s{\"dx\":%d,\"dy\":%d,\"init\":[%d,%d],\"spread\":%d,\"valid\":%u,\"agree\":%u,\"ok\":%u,\"ran\":%u,",
               k ? "," : "",r->dx,r->dy,r->init_dx,r->init_dy,r->spread,r->valid,r->agree,r->ok,r->ran);
        list("tx",r->tx,ZLK_TILES,",");list("ty",r->ty,ZLK_TILES,",");list("ts",ts,ZLK_TILES,"}");
    }
    printf("],\"used\":%u,\"counted\":%u,\"common\":[%d,%d],\"pos\":[",z7_zlk_used,z7_zlk_frames,z7_zlk_common[0],z7_zlk_common[1]);
    for (uint32_t k=0;k<PMG16_N;++k) printf("%s[%d,%d]",k ? "," : "",pos[k][0],pos[k][1]);
    printf("]}\n");
    return 0;
}
