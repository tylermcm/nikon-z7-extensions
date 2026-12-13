/* SPDX-License-Identifier: MIT. Host harness for the exact screenshot codec.
 * Takes RGBA8 720x480 input, writes one Exif/MPF JPEG. No camera APIs. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../z7-native-modules/plugins/screenshot_jpeg_codec.h"
static unsigned calls,cancel_after;
static int idle(void) {return !cancel_after || ++calls<cancel_after;}
int main(int argc,char **argv)
{
    if(argc<3)return 2;
    uint8_t *pixels=malloc(720*480*4);struct sj_workspace *w=malloc(SJ_WORK_BYTES);
    if(!pixels || !w)return 3;
    FILE *in=fopen(argv[1],"rb");if(!in || fread(pixels,4,720*480,in)!=720*480)return 4;fclose(in);
    sj_workspace_init(w);const uint8_t date[]={0xea,7,12,11,21,30,15,0,0,0,0,0};memcpy(w->date,date,12);
    if(argc>3)cancel_after=(unsigned)atoi(argv[3]);
    for(unsigned i=1;i<4;++i)if(!sj_encode(w,pixels,720,480,i,idle))return 5;
    if(!sj_encode(w,pixels,720,480,0,idle))return 5;
    sj_mpf(w);
    FILE *out=fopen(argv[2],"wb");if(!out)return 6;
    int ok=fwrite(w->out[0],1,SJ_PREFIX,out)==SJ_PREFIX && fwrite(w->out[1],1,w->used[1],out)==w->used[1] &&
        fwrite(w->mpf,1,SJ_MPF,out)==SJ_MPF && fwrite(w->out[0]+SJ_PREFIX,1,w->used[0]-SJ_PREFIX,out)==w->used[0]-SJ_PREFIX &&
        fwrite(w->out[2],1,w->used[2],out)==w->used[2] && fwrite(w->out[3],1,w->used[3],out)==w->used[3];
    if(fclose(out))ok=0;
    printf("%u %u %u %u %zu\n",w->used[0],w->used[1],w->used[2],w->used[3],(size_t)SJ_WORK_BYTES);
    free(w);free(pixels);return ok ? 0 : 7;
}
