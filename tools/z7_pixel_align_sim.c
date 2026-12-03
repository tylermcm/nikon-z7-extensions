/* SPDX-License-Identifier: MIT. PC harness: the camera's pixel-shift
 * alignment (pixel_merge_core.h, pmg_probe_row + pmg_align_frame) on raw
 * Bayer bands, for testing it on simulated frames with known shifts.
 *
 *   z7_pixel_align_sim frames.bin count first_row
 *
 * frames.bin holds count frames, each (PMG_PROBE_ROWS+2) raw rows of
 * PMG_RAW_W uint16 starting at raw row first_row = PMG_PROBE_TOP-1. Frame 0
 * is the reference; one JSON line per later frame: shift16, plan, measured.
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include "pixel_merge_core.h"

enum { ROWS=PMG_PROBE_ROWS+2 };
static struct pmg_probe probe[2];
static int64_t surface[(2*PMG_SEARCH+1)*(2*PMG_SEARCH+1)];
static uint16_t band[ROWS][PMG_RAW_W];

static int load(FILE *f,struct pmg_probe *p)
{
    if (fread(band,sizeof band,1,f)!=1) return 0;
    for (uint32_t i=1;i+1<ROWS;++i)
        pmg_probe_row(p,band[i-1],band[i],band[i+1],PMG_PROBE_TOP-1u+i);
    return 1;
}
int main(int argc,char **argv)
{
    if (argc<4 || (uint32_t)atoi(argv[3])!=PMG_PROBE_TOP-1u) { fprintf(stderr,"usage: %s frames.bin count %d\n",argv[0],PMG_PROBE_TOP-1);return 2; }
    FILE *f=fopen(argv[1],"rb");int count=atoi(argv[2]);
    if (!f || !load(f,&probe[0])) { fprintf(stderr,"read\n");return 1; }
    for (int k=1;k<count;++k) {
        if (!load(f,&probe[1])) { fprintf(stderr,"read %d\n",k);return 1; }
        struct pmg_plan plan;uint32_t measured=0;int32_t s16[2]={0,0};
        uint32_t e=pmg_align_frame(&probe[0],&probe[1],1,&plan,&measured,s16,surface);
        printf("{\"k\":%d,\"error\":%u,\"measured\":%u,\"x16\":%d,\"y16\":%d,\"gain\":%u}\n",k,e,measured,s16[0],s16[1],plan.gain);
    }
    return 0;
}
