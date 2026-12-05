/* SPDX-License-Identifier: MIT. PC harness for the 16-shot (2x) merge in
 * z7-native-modules/plugins/pixel_merge_core.h, built with -DZ7_PIXEL_MERGE16=1.
 * Runs the module's own placement and row code on a window of raw rows
 * (tools/test_z7_pixel_merge16.py renders them at known shifts).
 *
 * Usage: harness frames.bin r0 rows y0 y1 out16.bin [options]
 *   frames.bin  16 frames, each `rows` raw rows x 8288 uint16, from raw row r0
 *   y0 y1       output raw rows (1x); writes 2x rows 2*y0 .. 2*y1-1, DNG scale
 *   --table f   16 "ox oy" lines in 1/16 px (default: nominal series)
 *   --align     measure frames 1-15 against frame 0 (camera pass; needs the
 *               probe band in the window), then plan with --mode
 *   --mode m    0 table, 1 measured, 2 table + common shift (default 0)
 *   --nearest   drop the fractions (nearest lattice point)
 *   --four f    also write the 4-shot merge of frames 0-3 (1x DNG rows)
 *   --tif f     also write the 2x sRGB TIF rows (smoke test of dng=0)
 *   --ring B    also stream through per-frame rings of B+4 rows, as the
 *               camera would, and count rows differing from the direct path
 *   --headers f write the 2x TIF header then the 2x DNG header to f */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "pixel_merge_core.h"
#include "pixel_merge_dng.h"

int main(int argc,char **argv)
{
    if (argc<7) { fprintf(stderr,"usage: %s frames.bin r0 rows y0 y1 out16.bin [options]\n",argv[0]);return 2; }
    uint32_t r0=(uint32_t)atoi(argv[2]),rows=(uint32_t)atoi(argv[3]),y0=(uint32_t)atoi(argv[4]),y1=(uint32_t)atoi(argv[5]);
    const char *table=0,*four=0,*tif=0,*headers=0;int align=0,nearest=0;uint32_t mode=PMG16_TABLE,ring_b=0;
    for (int i=7;i<argc;++i) {
        if (!strcmp(argv[i],"--table") && i+1<argc) table=argv[++i];
        else if (!strcmp(argv[i],"--align")) align=1;
        else if (!strcmp(argv[i],"--mode") && i+1<argc) mode=(uint32_t)atoi(argv[++i]);
        else if (!strcmp(argv[i],"--nearest")) nearest=1;
        else if (!strcmp(argv[i],"--four") && i+1<argc) four=argv[++i];
        else if (!strcmp(argv[i],"--tif") && i+1<argc) tif=argv[++i];
        else if (!strcmp(argv[i],"--ring") && i+1<argc) ring_b=(uint32_t)atoi(argv[++i]);
        else if (!strcmp(argv[i],"--headers") && i+1<argc) headers=argv[++i];
        else { fprintf(stderr,"unknown option %s\n",argv[i]);return 2; }
    }
    size_t frame_px=(size_t)rows*PMG_RAW_W;
    uint16_t *raw=malloc(frame_px*2*PMG16_N);
    FILE *in=fopen(argv[1],"rb");
    if (!raw || !in || fread(raw,2,frame_px*PMG16_N,in)!=frame_px*PMG16_N) { fprintf(stderr,"read frames\n");return 1; }
    fclose(in);
    /* Raw row ry of frame k (window-relative), or 0 outside the window. */
    #define IN(ry) ((uint32_t)(ry)>=r0 && (uint32_t)(ry)<r0+rows)
    #define ROW(k,ry) (raw+(size_t)(k)*frame_px+(size_t)((uint32_t)(ry)-r0)*PMG_RAW_W)

    struct pmg_frame f={0,{1008,1008,1008},{1024,1024,1024}};
    pmg16_nominal_table();
    if (table) {
        FILE *t=fopen(table,"r");
        for (uint32_t k=0;t && k<PMG16_N;++k) { int a,b; if (fscanf(t,"%d %d",&a,&b)!=2) return 1; pmg16_table[k][0]=(int16_t)a;pmg16_table[k][1]=(int16_t)b; }
        if (t) fclose(t); else return 1;
    }
    int32_t pos[PMG16_N][2]={{0}};uint32_t gain[PMG16_N],measured=0,e=PMG_OK;
    for (uint32_t k=0;k<PMG16_N;++k) gain[k]=1024u;
    if (align) {
        static struct pmg_probe pr[2];
        static int64_t surface[(2*PMG_SEARCH+1)*(2*PMG_SEARCH+1)];
        for (uint32_t k=0;!e && k<PMG16_N;++k) {
            struct pmg_probe *p=&pr[k ? 1 : 0];
            for (uint32_t y=PMG_PROBE_TOP;y<PMG_PROBE_TOP+PMG_PROBE_ROWS;++y) {
                const uint16_t *u=ROW(k,y-1),*c=ROW(k,y),*d=ROW(k,y+1);
                if (!u || !c || !d) { fprintf(stderr,"probe band outside the window\n");return 1; }
                pmg_probe_row(p,u,c,d,y);
            }
            if (!k) continue;
            struct pmg_plan pl=pmg_nominal(0);uint32_t m=0;int32_t s16[2]={0,0};
            e=pmg_align_frame(&pr[0],&pr[1],k&3u,&pl,&m,s16,surface);
            if (m) { pos[k][0]=s16[0];pos[k][1]=s16[1];measured|=1u<<k;gain[k]=pl.gain; }
        }
    }
    struct pmg_plan plan[PMG16_N];
    if (!e) e=pmg16_plans(plan,(const int32_t (*)[2])pos,measured,gain,mode);
    if (nearest) for (uint32_t k=0;k<PMG16_N;++k) plan[k].fx=plan[k].fy=0;
    printf("{\"error\":%u,\"measured\":%u,\"mode\":%u,\"nearest\":%d,\"pos\":[",e,measured,mode,nearest);
    for (uint32_t k=0;k<PMG16_N;++k) printf("%s[%d,%d]",k?",":"",pos[k][0],pos[k][1]);
    printf("],\"plans\":[");
    for (uint32_t k=0;k<PMG16_N;++k) printf("%s[%d,%d,%d,%d,%u]",k?",":"",plan[k].ix,plan[k].iy,plan[k].fx,plan[k].fy,plan[k].gain);
    printf("]");
    if (e) { printf("}\n");return 0; }

    static uint16_t row[PMG16_W*3],row2[PMG16_W*3];
    FILE *o=fopen(argv[6],"wb"),*ot=tif ? fopen(tif,"wb") : 0;
    for (uint32_t y2=2*y0;y2<2*y1;++y2) {
        const uint16_t *centre[PMG16_N];
        for (uint32_t k=0;k<PMG16_N;++k) {
            int32_t ry=(int32_t)(PMG_TOP+(y2>>1))+plan[k].iy;
            if (!IN(ry-2) || !IN(ry+2)) { fprintf(stderr,"row %u outside the window\n",y2);return 1; }
            centre[k]=ROW(k,ry);
        }
        pmg16_row(row,centre,y2,&f,plan,1);fwrite(row,2,PMG16_W*3,o);
        if (ot) { pmg16_row(row,centre,y2,&f,plan,0);fwrite(row,2,PMG16_W*3,ot); }
    }
    fclose(o);if (ot) fclose(ot);

    if (four) {
        /* The 4-shot merge of frames 0-3 (pmg_row_dng), with their plans
         * relative to class 0 (whole-pixel corners). */
        FILE *q=fopen(four,"wb");
        static uint16_t row1[PMG_W*3];
        for (uint32_t y=y0;y<y1;++y) {
            const uint16_t *centre[4];
            for (uint32_t k=0;k<4u;++k) centre[k]=ROW(k,(int32_t)(PMG_TOP+y)+plan[k].iy);
            (void)pmg_parse;(void)pmg_unpack;
            pmg_row_dng(row1,centre,y,&f,plan);fwrite(row1,2,PMG_W*3,q);
        }
        fclose(q);
    }
    if (ring_b) {
        /* As the camera: each frame's ring starts at raw row TOP+y0+iy-2 and
         * holds B+4 rows; after a band the last four rows move to the front
         * and B new rows are read. Rows compared with the direct path. */
        uint32_t ring_rows=ring_b+4u;unsigned long differ=0,bands=0;
        uint16_t *ring=malloc((size_t)PMG16_N*ring_rows*PMG_RAW_W*2);
        uint32_t next[PMG16_N];
        for (uint32_t k=0;k<PMG16_N;++k) {
            next[k]=(uint32_t)((int32_t)(PMG_TOP+y0)+plan[k].iy-2);
            for (uint32_t r=0;r<ring_rows;++r,++next[k]) memcpy(ring+((size_t)k*ring_rows+r)*PMG_RAW_W,ROW(k,next[k]),PMG_RAW_W*2);
        }
        FILE *chk=fopen(argv[6],"rb");
        for (uint32_t y=y0;y+ring_b<=y1;y+=ring_b,++bands) {
            for (uint32_t r=0;r<ring_b;++r)
                for (uint32_t h=0;h<2u;++h) {
                    const uint16_t *centre[PMG16_N];
                    for (uint32_t k=0;k<PMG16_N;++k) centre[k]=ring+((size_t)k*ring_rows+r+2u)*PMG_RAW_W;
                    pmg16_row(row,centre,2u*(y+r)+h,&f,plan,1);
                    if (fread(row2,2,PMG16_W*3,chk)!=PMG16_W*3) return 1;
                    differ+=!!memcmp(row,row2,sizeof row);
                }
            for (uint32_t k=0;k<PMG16_N;++k) {
                uint16_t *base=ring+(size_t)k*ring_rows*PMG_RAW_W;
                memmove(base,base+(size_t)ring_b*PMG_RAW_W,4u*PMG_RAW_W*2);
                for (uint32_t r=0;r<ring_b;++r,++next[k]) {
                    if (IN(next[k])) memcpy(base+(size_t)(4u+r)*PMG_RAW_W,ROW(k,next[k]),PMG_RAW_W*2);
                }
            }
        }
        fclose(chk);free(ring);
        printf(",\"ring\":{\"band\":%u,\"bands\":%lu,\"rows_differing\":%lu}",ring_b,bands,differ);
    }
    if (headers) {
        static uint8_t ht[PMG_TIF_HEADER],hd[PMG_DNG_HEADER];
        FILE *hf=fopen(headers,"wb");
        uint32_t a=pmg16_tif_header(ht),b=pmg16_dng_header(hd,&f);
        fwrite(ht,1,sizeof ht,hf);fwrite(hd,1,sizeof hd,hf);fclose(hf);
        printf(",\"headers\":[%u,%u]",a,b);
    }
    printf("}\n");
    return 0;
}
