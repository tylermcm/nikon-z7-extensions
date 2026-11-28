/* SPDX-License-Identifier: MIT. PC harness for the original-Z7 merge core:
 * runs z7-native-modules/plugins/pixel_merge_core.h on four real NEFs and
 * writes the TIF the camera would write. Usage: harness out.tif a b c d */
#include <stdio.h>
#include <stdlib.h>
#include "pixel_merge_core.h"

int main(int argc,char **argv)
{
    if (argc!=6) { fprintf(stderr,"usage: %s out.tif a.nef b.nef c.nef d.nef\n",argv[0]); return 2; }
    FILE *in[4]; struct pmg_frame f[4];
    static uint8_t header[PMG_HEADER_BYTES];
    for (int k=0;k<4;++k) {
        in[k]=fopen(argv[2+k],"rb");
        if (!in[k] || fread(header,1,PMG_HEADER_BYTES,in[k])!=PMG_HEADER_BYTES) { fprintf(stderr,"read %s\n",argv[2+k]); return 1; }
        uint32_t e=pmg_parse(header,PMG_HEADER_BYTES,&f[k]);
        if (e) { fprintf(stderr,"parse %s: error %u\n",argv[2+k],e); return 10+(int)e; }
    }
    FILE *out=fopen(argv[1],"wb");
    uint8_t tif[PMG_TIF_HEADER]; pmg_tif_header(tif); fwrite(tif,1,sizeof tif,out);
    static uint8_t packed[PMG_STRIDE]; static uint16_t raw[4][PMG_RAW_W]; static uint16_t row[PMG_W*3];
    uint16_t *ptr[4]={raw[0],raw[1],raw[2],raw[3]};
    for (uint32_t y=0;y<PMG_H;++y) {
        for (int k=0;k<4;++k) {
            long at=(long)f[k].strip+(long)(PMG_TOP+y+pmg_dy[k])*PMG_STRIDE;
            if (fseek(in[k],at,SEEK_SET) || fread(packed,1,PMG_STRIDE,in[k])!=PMG_STRIDE) return 3;
            pmg_unpack(raw[k],packed);
        }
        pmg_row(row,ptr,y,&f[0]);
        fwrite(row,2,PMG_W*3,out);
    }
    fclose(out);
    printf("{\"black\":[%u,%u,%u],\"gain\":[%u,%u,%u],\"strip\":%u}\n",f[0].black[0],f[0].black[1],f[0].black[2],
           f[0].gain[0],f[0].gain[1],f[0].gain[2],f[0].strip);
    return 0;
}
