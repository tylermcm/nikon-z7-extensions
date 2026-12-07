/* Host harness around upstream's detector (JKWTCN z7ii-extensions 4219f34,
 * MIT): runs bird_direct_infer + bird_direct_select on 384x256 frames.
 * Input: frames file (N x 98304 bytes), origins file (N x int32 left, top).
 * Output: per frame 48*32*4 int16 (bird_fixed_work0) + int32 x, y, side, score. */
#include <stdint.h>
#include <stdio.h>
typedef uint32_t u32;
#include "bird_fixed_infer.h"
static int bird_fixed_parallel(const int16_t *src,int16_t *dst,unsigned width,unsigned height,
                               const struct bird_fixed_layer *layer,int relu)
{
    (void)src;(void)dst;(void)width;(void)height;(void)layer;(void)relu;
    return 0;
}
#include "bird_direct_select.h"

int main(int argc,char **argv)
{
    if (argc!=4) { fprintf(stderr,"usage: frames origins out\n"); return 2; }
    FILE *f=fopen(argv[1],"rb"),*o=fopen(argv[2],"rb"),*out=fopen(argv[3],"wb");
    if (!f || !o || !out) { fprintf(stderr,"open failed\n"); return 2; }
    static unsigned char frame[384*256];
    int32_t org[2];
    unsigned n=0;
    while (fread(frame,1,sizeof frame,f)==sizeof frame && fread(org,4,2,o)==2) {
        bird_direct_infer(frame,(unsigned)org[0],(unsigned)org[1],48,32);
        fwrite(bird_fixed_work0,2,48*32*4,out);
        struct bird_direct_pick p=bird_direct_select(0,0,384,256,(unsigned)org[0],(unsigned)org[1],48,32);
        int32_t pk[4]={p.x,p.y,p.side,p.score};
        fwrite(pk,4,4,out);
        ++n;
    }
    fclose(out);
    fprintf(stderr,"frames %u gate %d\n",n,(int)BIRD_DIRECT_GATE);
    return 0;
}
