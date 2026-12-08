/* SPDX-License-Identifier: MIT
 * Host-only runner. Compile with Z7DET_SOURCE and Z7DET_PROVIDER pointing to
 * a pinned upstream detector translation unit and descriptor. Native SDK
 * admission/task boundaries are stubbed; no native prepare/AF calls are run.
 */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include Z7DET_SOURCE

int z72_subject_af_current(z72_u32 epoch) { return epoch==1u; }
int z72_subject_af_prepare(void) { return 0; }
int z72_subject_af_start_task(struct z72_subject_af_task *task,unsigned affinity,void (*entry)(void *))
{ (void)task;(void)affinity;(void)entry;return 0; }

int main(int argc,char **argv)
{
    if(argc!=7) return 2;
    struct z72_subject_af_roi roi;
    unsigned *coords[]={&roi.left,&roi.top,&roi.right,&roi.bottom};
    for(unsigned i=0;i<4;i++){
        char *end;unsigned long value=strtoul(argv[i+3],&end,10);
        if(!*argv[i+3] || *end || value>384u) return 2;
        *coords[i]=(unsigned)value;
    }
    if(roi.left>=roi.right || roi.top>=roi.bottom || roi.right>384 || roi.bottom>256) return 2;
    FILE *input=fopen(argv[1],"rb"),*output=fopen(argv[2],"wx");
    if(!input || !output)return 3;
    static _Alignas(64) unsigned char frame[384*256];
    unsigned n=0;
    for(;;){
        size_t got=fread(frame,1,sizeof frame,input);
        if(!got){if(ferror(input))return 4;break;}
        if(got!=sizeof frame)return 4;
        struct z72_subject_af_hit hit={0},stale_hit={0};
        int accepted=Z7DET_PROVIDER.detect(frame,&roi,1,&hit);
        int stale=Z7DET_PROVIDER.detect(frame,&roi,2,&stale_hit);
        if(stale)return 5;
        if(fprintf(output,"{\"frame\":%u,\"accepted\":%s,\"stale_accepted\":false,\"box_q16\":[%u,%u,%u,%u]}\n",
                   n++,accepted?"true":"false",hit.x,hit.y,hit.width,hit.height)<0)return 6;
    }
    if(fclose(input) || fclose(output))return 6;
    return 0;
}
