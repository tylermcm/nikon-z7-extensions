/* SPDX-License-Identifier: MIT. Independent original-Z7 screenshot codec.
 * Adapted from this repository's pixel_merge_jpeg.h (MIT), itself informed
 * by JKWTCN's MIT encoder; see z7-native-modules/NOTICE.md. Tables/DCT are
 * unchanged. This variant takes RGBA8 rows, emits 4:2:2 and DCF Exif/MPF.
 * Portable; no camera calls, allocation or full upscaled RGB frame.
 */
#ifndef Z7_SCREENSHOT_JPEG_CODEC_H
#define Z7_SCREENSHOT_JPEG_CODEC_H
#include <stdint.h>
static uint32_t sj_div(uint64_t n,uint32_t d)
{
    uint32_t q=0;uint64_t r=0;
    for (int i=31;i>=0;--i) { r=(r<<1)|((n>>i)&1u);if (r>=d) {r-=d;q|=1u<<i;} }
    return q;
}
enum { SJ_JPEG_QUALITY=92, SJ_JPEG_CHUNK=32768u, SJ_JPEG_BUF=SJ_JPEG_CHUNK+8192u, SJ_JPEG_ROWS=8u,
       SJ_JPEG_STRIDE=2160u*3u };


/* Receives the file in order: full SJ_JPEG_CHUNK pieces, then the tail. */
typedef uint32_t (*sj_jpeg_sink)(void *ctx,const uint8_t *data,uint32_t bytes);
struct sj_jpeg {
    _Alignas(64) uint8_t out[SJ_JPEG_BUF];
    uint32_t code[4][256];         /* DC0, AC0, DC1, AC1: length<<16 | code */
    uint32_t recip[2][64];         /* natural order; includes the DCT's factor of 8 */
    uint8_t quant[2][64];          /* natural order */
    uint32_t used,acc,nacc,rows;
    int32_t dc[3];
    int16_t block[6][64];          /* Y00 Y01 Y10 Y11 Cb Cr (kept off the worker's stack) */
    uint8_t rgb[SJ_JPEG_ROWS*SJ_JPEG_STRIDE];
};

/* Natural index of each zigzag position. */
static const uint8_t sj_jpeg_zz[64]={
    0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,12,19,26,33,40,48,41,34,27,20,13,6,7,14,21,28,
    35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,58,59,52,45,38,31,39,46,53,60,61,54,47,55,62,63};
/* T.81 Annex K.1 quantization tables (quality 50), natural order. */
static const uint8_t sj_jpeg_base[2][64]={
    {16,11,10,16,24,40,51,61, 12,12,14,19,26,58,60,55, 14,13,16,24,40,57,69,56, 14,17,22,29,51,87,80,62,
     18,22,37,56,68,109,103,77, 24,35,55,64,81,104,113,92, 49,64,78,87,103,121,120,101, 72,92,95,98,112,100,103,99},
    {17,18,24,47,99,99,99,99, 18,21,26,66,99,99,99,99, 24,26,56,99,99,99,99,99, 47,66,99,99,99,99,99,99,
     99,99,99,99,99,99,99,99, 99,99,99,99,99,99,99,99, 99,99,99,99,99,99,99,99, 99,99,99,99,99,99,99,99}};
/* T.81 Annex K.3 Huffman tables: 16 code-length counts, then the symbols. */
static const uint8_t sj_jpeg_dc0[28]={0,1,5,1,1,1,1,1,1,0,0,0,0,0,0,0, 0,1,2,3,4,5,6,7,8,9,10,11};
static const uint8_t sj_jpeg_dc1[28]={0,3,1,1,1,1,1,1,1,1,1,0,0,0,0,0, 0,1,2,3,4,5,6,7,8,9,10,11};
static const uint8_t sj_jpeg_ac0[178]={0,2,1,3,3,2,4,3,5,5,4,4,0,0,1,0x7d,
    0x01,0x02,0x03,0x00,0x04,0x11,0x05,0x12,0x21,0x31,0x41,0x06,0x13,0x51,0x61,0x07,0x22,0x71,0x14,0x32,0x81,0x91,0xa1,0x08,
    0x23,0x42,0xb1,0xc1,0x15,0x52,0xd1,0xf0,0x24,0x33,0x62,0x72,0x82,0x09,0x0a,0x16,0x17,0x18,0x19,0x1a,0x25,0x26,0x27,0x28,
    0x29,0x2a,0x34,0x35,0x36,0x37,0x38,0x39,0x3a,0x43,0x44,0x45,0x46,0x47,0x48,0x49,0x4a,0x53,0x54,0x55,0x56,0x57,0x58,0x59,
    0x5a,0x63,0x64,0x65,0x66,0x67,0x68,0x69,0x6a,0x73,0x74,0x75,0x76,0x77,0x78,0x79,0x7a,0x83,0x84,0x85,0x86,0x87,0x88,0x89,
    0x8a,0x92,0x93,0x94,0x95,0x96,0x97,0x98,0x99,0x9a,0xa2,0xa3,0xa4,0xa5,0xa6,0xa7,0xa8,0xa9,0xaa,0xb2,0xb3,0xb4,0xb5,0xb6,
    0xb7,0xb8,0xb9,0xba,0xc2,0xc3,0xc4,0xc5,0xc6,0xc7,0xc8,0xc9,0xca,0xd2,0xd3,0xd4,0xd5,0xd6,0xd7,0xd8,0xd9,0xda,0xe1,0xe2,
    0xe3,0xe4,0xe5,0xe6,0xe7,0xe8,0xe9,0xea,0xf1,0xf2,0xf3,0xf4,0xf5,0xf6,0xf7,0xf8,0xf9,0xfa};
static const uint8_t sj_jpeg_ac1[178]={0,2,1,2,4,4,3,4,7,5,4,4,0,1,2,0x77,
    0x00,0x01,0x02,0x03,0x11,0x04,0x05,0x21,0x31,0x06,0x12,0x41,0x51,0x07,0x61,0x71,0x13,0x22,0x32,0x81,0x08,0x14,0x42,0x91,
    0xa1,0xb1,0xc1,0x09,0x23,0x33,0x52,0xf0,0x15,0x62,0x72,0xd1,0x0a,0x16,0x24,0x34,0xe1,0x25,0xf1,0x17,0x18,0x19,0x1a,0x26,
    0x27,0x28,0x29,0x2a,0x35,0x36,0x37,0x38,0x39,0x3a,0x43,0x44,0x45,0x46,0x47,0x48,0x49,0x4a,0x53,0x54,0x55,0x56,0x57,0x58,
    0x59,0x5a,0x63,0x64,0x65,0x66,0x67,0x68,0x69,0x6a,0x73,0x74,0x75,0x76,0x77,0x78,0x79,0x7a,0x82,0x83,0x84,0x85,0x86,0x87,
    0x88,0x89,0x8a,0x92,0x93,0x94,0x95,0x96,0x97,0x98,0x99,0x9a,0xa2,0xa3,0xa4,0xa5,0xa6,0xa7,0xa8,0xa9,0xaa,0xb2,0xb3,0xb4,
    0xb5,0xb6,0xb7,0xb8,0xb9,0xba,0xc2,0xc3,0xc4,0xc5,0xc6,0xc7,0xc8,0xc9,0xca,0xd2,0xd3,0xd4,0xd5,0xd6,0xd7,0xd8,0xd9,0xda,
    0xe2,0xe3,0xe4,0xe5,0xe6,0xe7,0xe8,0xe9,0xea,0xf2,0xf3,0xf4,0xf5,0xf6,0xf7,0xf8,0xf9,0xfa};

static void sj_jpeg_byte(struct sj_jpeg *j,uint32_t b) { j->out[j->used++]=(uint8_t)b; }
static void sj_jpeg_word(struct sj_jpeg *j,uint32_t w) { sj_jpeg_byte(j,w>>8);sj_jpeg_byte(j,w&255u); }
/* A marker segment: marker, length, the class/id byte when id>=0, then data. */
static void sj_jpeg_segment(struct sj_jpeg *j,uint32_t marker,int32_t id,const uint8_t *data,uint32_t bytes)
{
    sj_jpeg_word(j,0xff00u|marker);sj_jpeg_word(j,2u+(id>=0)+bytes);
    if (id>=0) sj_jpeg_byte(j,(uint32_t)id);
    for (uint32_t i=0;i<bytes;++i) sj_jpeg_byte(j,data[i]);
}
/* Canonical Huffman codes (T.81 Annex C) from counts and symbols. */
static void sj_jpeg_codes(uint32_t *code,const uint8_t *table,uint32_t symbols)
{
    uint32_t c=0,s=16;
    for (uint32_t len=1;len<=16u;++len,c<<=1)
        for (uint32_t i=0;i<table[len-1u] && s<16u+symbols;++i) code[table[s++]]=len<<16|c++;
}
/* Entropy-coded bits, MSB first, with 0xFF byte stuffing. length <= 16. */
static void sj_jpeg_bits(struct sj_jpeg *j,uint32_t value,uint32_t length)
{
    uint32_t acc=j->acc<<length|value,n=j->nacc+length;
    while (n>=8u) {
        n-=8u;
        uint32_t b=acc>>n&255u;
        j->out[j->used++]=(uint8_t)b;
        if (b==255u) j->out[j->used++]=0;
    }
    j->acc=acc&((1u<<n)-1u);j->nacc=n;
}
static void sj_jpeg_put(struct sj_jpeg *j,const uint32_t *code,uint32_t run,int32_t v)
{
    uint32_t m=(uint32_t)(v<0 ? -v : v),size=m ? 32u-(uint32_t)__builtin_clz(m) : 0;
    uint32_t c=code[run<<4|size];
    sj_jpeg_bits(j,c&0xffffu,c>>16);
    if (size) sj_jpeg_bits(j,v<0 ? ((1u<<size)-1u)-m : m,size);
}

/* One 8-point DCT pass in place. Output is sqrt(8) times the orthonormal
 * DCT; the two passes together give 8x the JPEG coefficient (the quantizer
 * divides by 8q). Q11 constants sqrt(2)cos(k pi/16); shift 9 then 13 keeps
 * two fraction bits between the passes. */
static void sj_jpeg_dct(int16_t *b,uint32_t s,uint32_t shift)
{
    enum { C1=2841, C2=2676, C3=2408, C5=1609, C6=1108, C7=565 };
    int32_t s07=b[0]+b[7*s],s16=b[s]+b[6*s],s25=b[2*s]+b[5*s],s34=b[3*s]+b[4*s];
    int32_t d07=b[0]-b[7*s],d16=b[s]-b[6*s],d25=b[2*s]-b[5*s],d34=b[3*s]-b[4*s];
    int32_t e0=s07+s34,e1=s16+s25,e2=s07-s34,e3=s16-s25,r=1<<(shift-1u);
    b[0]=(int16_t)(((e0+e1)*2048+r)>>shift);
    b[4*s]=(int16_t)(((e0-e1)*2048+r)>>shift);
    b[2*s]=(int16_t)((C2*e2+C6*e3+r)>>shift);
    b[6*s]=(int16_t)((C6*e2-C2*e3+r)>>shift);
    b[s]=(int16_t)((C1*d07+C3*d16+C5*d25+C7*d34+r)>>shift);
    b[3*s]=(int16_t)((C3*d07-C7*d16-C1*d25-C5*d34+r)>>shift);
    b[5*s]=(int16_t)((C5*d07-C1*d16+C7*d25+C3*d34+r)>>shift);
    b[7*s]=(int16_t)((C7*d07-C5*d16+C3*d25-C1*d34+r)>>shift);
}
static int32_t sj_jpeg_q(int32_t c,uint32_t recip)
{
    uint32_t m=(uint32_t)(c<0 ? -c : c);
    int32_t v=(int32_t)(((uint64_t)m*recip+(1u<<19))>>20);
    return c<0 ? -v : v;
}
static void sj_jpeg_block(struct sj_jpeg *j,int16_t *b,uint32_t comp)
{
    uint32_t t=comp ? 1u : 0u;
    const uint32_t *ac=j->code[2u*t+1u],*recip=j->recip[t];
    for (uint32_t i=0;i<8u;++i) sj_jpeg_dct(b+8u*i,1,9);
    for (uint32_t i=0;i<8u;++i) sj_jpeg_dct(b+i,8,13);
    int32_t dc=sj_jpeg_q(b[0],recip[0]);
    sj_jpeg_put(j,j->code[2u*t],0,dc-j->dc[comp]);j->dc[comp]=dc;
    uint32_t run=0;
    for (uint32_t k=1;k<64u;++k) {
        uint32_t n=sj_jpeg_zz[k];
        int32_t v=sj_jpeg_q(b[n],recip[n]);
        if (!v) { ++run;continue; }
        for (;run>=16u;run-=16u) sj_jpeg_bits(j,ac[0xf0]&0xffffu,ac[0xf0]>>16);
        sj_jpeg_put(j,ac,run,v);run=0;
    }
    if (run) sj_jpeg_bits(j,ac[0]&0xffffu,ac[0]>>16);
}
static int16_t sj_jpeg_luma(const uint8_t *p) { return (int16_t)(((77*p[0]+150*p[1]+29*p[2]+128)>>8)-128); }
static void sj_le16(uint8_t *p,uint32_t v) {p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8);}
static void sj_le32(uint8_t *p,uint32_t v) {for (unsigned i=0;i<4;++i)p[i]=(uint8_t)(v>>(8*i));}
static void sj_tag(uint8_t *t,unsigned ifd,unsigned tag,unsigned type,unsigned count,unsigned value)
{
    unsigned n=t[ifd]|((unsigned)t[ifd+1]<<8);uint8_t *p=t+ifd+2+12*n;
    sj_le16(p,tag);sj_le16(p+2,type);sj_le32(p+4,count);sj_le32(p+8,value);sj_le16(t+ifd,n+1);
}
enum { SJ_TIFF=1024, SJ_PREFIX=12+SJ_TIFF, SJ_MPF=128,
       SJ_MAIN_LIMIT=2097152, SJ_THUMB_LIMIT=32768, SJ_SMALL_LIMIT=262144, SJ_LARGE_LIMIT=524288 };
struct sj_workspace {
    struct sj_jpeg codec;
    uint8_t tiff[SJ_TIFF],mpf[SJ_MPF],date[12];
    uint16_t xmap[2160];
    uint32_t used[4];
    uint8_t *out[4];
};
/* All offsets are relative to the TIFF header, including IFD1's JPEG offset. */
static void sj_exif(struct sj_workspace *w)
{
    uint8_t *t=w->tiff;for (unsigned i=0;i<SJ_TIFF;++i)t[i]=0;
    sj_le32(t,0x002a4949u);sj_le32(t+4,8);
    const char *strings[]={"NIKON CORPORATION","NIKON Z 7","Z7 screenshot"};
    unsigned offsets[3],lengths[3],v=640;
    for (unsigned n=0;n<3;++n) {
        offsets[n]=v;unsigned k=0;do {t[v++]=(uint8_t)strings[n][k];} while(strings[n][k++]);lengths[n]=k;
    }
    unsigned date=v;const char fmt[]="0000:00:00 00:00:00";
    for (unsigned i=0;i<20;++i)t[v+i]=(uint8_t)fmt[i];v+=20;
    const uint8_t pos[]={0,5,8,11,14,17};
    for (unsigned i=0;i<6;++i) {
        unsigned value=i ? w->date[i+1] : w->date[0]|((unsigned)w->date[1]<<8),digits=i ? 2 : 4;
        for (unsigned d=digits;d;--d) {t[date+pos[i]+d-1]=(uint8_t)('0'+value%10);value/=10;}
    }
    unsigned dpi=v;sj_le32(t+v,72);sj_le32(t+v+4,1);
    sj_tag(t,8,0x10f,2,lengths[0],offsets[0]);sj_tag(t,8,0x110,2,lengths[1],offsets[1]);
    sj_tag(t,8,0x112,3,1,1);sj_tag(t,8,0x11a,5,1,dpi);sj_tag(t,8,0x11b,5,1,dpi);
    sj_tag(t,8,0x128,3,1,2);sj_tag(t,8,0x131,2,lengths[2],offsets[2]);sj_tag(t,8,0x132,2,20,date);
    sj_tag(t,8,0x213,3,1,1);sj_tag(t,8,0x8769,4,1,224);
    sj_le32(t+8+2+12*10,480);
    sj_tag(t,224,0x9000,7,4,0x31333230);sj_tag(t,224,0x9003,2,20,date);
    sj_tag(t,224,0x9101,7,4,0x00030201);sj_tag(t,224,0xa000,7,4,0x30303130);
    sj_tag(t,224,0xa001,3,1,1);sj_tag(t,224,0xa002,4,1,2160);sj_tag(t,224,0xa003,4,1,1440);
    sj_tag(t,224,0xa005,4,1,384);
    sj_tag(t,384,1,2,4,0x00383952);sj_tag(t,384,2,7,4,0x30303130);
    sj_tag(t,480,0x103,3,1,6);sj_tag(t,480,0x112,3,1,1);
    sj_tag(t,480,0x11a,5,1,dpi);sj_tag(t,480,0x11b,5,1,dpi);sj_tag(t,480,0x128,3,1,2);
    sj_tag(t,480,0x201,4,1,SJ_TIFF);sj_tag(t,480,0x202,4,1,w->used[1]);
}
static void sj_start(struct sj_workspace *w,unsigned width,unsigned height,unsigned main)
{
    struct sj_jpeg *j=&w->codec;unsigned scale=200u-2u*SJ_JPEG_QUALITY;
    for(unsigned t=0;t<2;++t) for(unsigned i=0;i<64;++i) {
        unsigned q=sj_div((uint64_t)sj_jpeg_base[t][i]*scale+50,100);q=q<1 ? 1 : q>255 ? 255 : q;
        j->quant[t][i]=(uint8_t)q;j->recip[t][i]=sj_div((1u<<20)+4*q,8*q);
    }
    for(unsigned i=0;i<4;++i)for(unsigned s=0;s<256;++s)j->code[i][s]=0;
    sj_jpeg_codes(j->code[0],sj_jpeg_dc0,12);sj_jpeg_codes(j->code[1],sj_jpeg_ac0,162);
    sj_jpeg_codes(j->code[2],sj_jpeg_dc1,12);sj_jpeg_codes(j->code[3],sj_jpeg_ac1,162);
    j->used=j->acc=j->nacc=j->rows=0;j->dc[0]=j->dc[1]=j->dc[2]=0;
    sj_jpeg_word(j,0xffd8);
    if(main) {
        sj_exif(w);sj_jpeg_word(j,0xffe1);sj_jpeg_word(j,8+SJ_TIFF+w->used[1]);
        const uint8_t magic[]={'E','x','i','f',0,0};
        for(unsigned i=0;i<6;++i)sj_jpeg_byte(j,magic[i]);
        for(unsigned i=0;i<SJ_TIFF;++i)sj_jpeg_byte(j,w->tiff[i]);
    }
    for(unsigned t=0;t<2;++t) {
        uint8_t zz[64];for(unsigned i=0;i<64;++i)zz[i]=j->quant[t][sj_jpeg_zz[i]];
        sj_jpeg_segment(j,0xdb,(int)t,zz,64);
    }
    const uint8_t frame[]={8,(uint8_t)(height>>8),(uint8_t)height,(uint8_t)(width>>8),(uint8_t)width,3,1,0x21,0,2,0x11,1,3,0x11,1};
    sj_jpeg_segment(j,0xc0,-1,frame,sizeof frame);
    sj_jpeg_segment(j,0xc4,0x00,sj_jpeg_dc0,sizeof sj_jpeg_dc0);sj_jpeg_segment(j,0xc4,0x10,sj_jpeg_ac0,sizeof sj_jpeg_ac0);
    sj_jpeg_segment(j,0xc4,0x01,sj_jpeg_dc1,sizeof sj_jpeg_dc1);sj_jpeg_segment(j,0xc4,0x11,sj_jpeg_ac1,sizeof sj_jpeg_ac1);
    const uint8_t scan[]={3,1,0,2,0x11,3,0x11,0,63,0};sj_jpeg_segment(j,0xda,-1,scan,sizeof scan);
}
static void sj_mcu422(struct sj_jpeg *j,const uint8_t *p,unsigned stride)
{
    for(unsigned y=0;y<8;++y)for(unsigned x=0;x<8;++x) {
        const uint8_t *a=p+y*stride+6*x;unsigned block=x>>2,k=8*y+2*(x&3);
        j->block[block][k]=sj_jpeg_luma(a);j->block[block][k+1]=sj_jpeg_luma(a+3);
        int r=a[0]+a[3],g=a[1]+a[4],b=a[2]+a[5];
        j->block[2][8*y+x]=(int16_t)((-43*r-85*g+128*b+255)>>9);
        j->block[3][8*y+x]=(int16_t)((128*r-107*g-21*b+255)>>9);
    }
    sj_jpeg_block(j,j->block[0],0);sj_jpeg_block(j,j->block[1],0);
    sj_jpeg_block(j,j->block[2],1);sj_jpeg_block(j,j->block[3],2);
}
static unsigned sj_collect(struct sj_workspace *w,unsigned image)
{
    static const unsigned limits[]={SJ_MAIN_LIMIT,SJ_THUMB_LIMIT,SJ_SMALL_LIMIT,SJ_LARGE_LIMIT};
    unsigned n=w->codec.used;if(n>limits[image]-w->used[image])return 0;
    for(unsigned i=0;i<n;++i)w->out[image][w->used[image]+i]=w->codec.out[i];
    w->used[image]+=n;w->codec.used=0;return 1;
}
/* idle returns false on a foreign capture; no allocation, files or division
 * per pixel. One 8-row padded MCU strip plus a 2160-entry x map. */
static unsigned sj_encode(struct sj_workspace *w,const uint8_t *rgba,unsigned sw,unsigned sh,unsigned image,int (*idle)(void))
{
    const unsigned widths[]={2160,160,640,1620},heights[]={1440,120,424,1080};
    unsigned width=widths[image],height=heights[image],stride=(width+15)&~15u;
    unsigned fw=width,fh=sj_div(sh*width,sw);
    if(fh>height) {fh=height;fw=sj_div(sw*height,sh);}
    if(!fw || !fh)return 0;
    unsigned left=(width-fw)/2,top=(height-fh)/2;
    for(unsigned x=0;x<stride;++x) {
        unsigned dx=x<width ? x : width-1;
        w->xmap[x]=(uint16_t)(dx<left || dx>=left+fw ? 0xffff : sj_div((dx-left)*sw,fw));
    }
    sj_start(w,width,height,image==0);
    for(unsigned y=0;y<height;y+=8) {
        if(!idle())return 0;
        for(unsigned dy=0;dy<8;++dy) {
            unsigned yy=y+dy<height ? y+dy : height-1;
            unsigned sy=yy<top || yy>=top+fh ? 0xffff : sj_div((yy-top)*sh,fh);
            for(unsigned x=0;x<stride;++x) {
                uint8_t *d=w->codec.rgb+3*(dy*stride+x);
                if(sy==0xffff || w->xmap[x]==0xffff) {d[0]=d[1]=d[2]=0;continue;}
                const uint8_t *s=rgba+4*(sy*sw+w->xmap[x]);d[0]=s[0];d[1]=s[1];d[2]=s[2];
            }
        }
        for(unsigned x=0;x<width;x+=16) {
            sj_mcu422(&w->codec,w->codec.rgb+3*x,3*stride);
            if(w->codec.used>=SJ_JPEG_CHUNK && !sj_collect(w,image))return 0;
        }
    }
    if(w->codec.nacc)sj_jpeg_bits(&w->codec,(1u<<(8-w->codec.nacc))-1,8-w->codec.nacc);
    sj_jpeg_word(&w->codec,0xffd9);return sj_collect(w,image);
}
static void sj_mpf(struct sj_workspace *w)
{
    uint8_t *p=w->mpf;for(unsigned i=0;i<SJ_MPF;++i)p[i]=0;
    p[0]=255;p[1]=0xe2;p[3]=SJ_MPF-2;p[4]='M';p[5]='P';p[6]='F';
    uint8_t *t=p+8;sj_le32(t,0x002a4949);sj_le32(t+4,8);sj_le16(t+8,3);
    sj_le16(t+10,0xb000);sj_le16(t+12,7);sj_le32(t+14,4);sj_le32(t+18,0x30303130);
    sj_le16(t+22,0xb001);sj_le16(t+24,4);sj_le32(t+26,1);sj_le32(t+30,3);
    sj_le16(t+34,0xb002);sj_le16(t+36,7);sj_le32(t+38,48);sj_le32(t+42,50);
    unsigned main=w->used[0]+w->used[1]+SJ_MPF,origin=SJ_PREFIX+w->used[1]+8;
    sj_le32(t+50,0xa0030000);sj_le32(t+54,main);sj_le16(t+62,2);sj_le16(t+64,3);
    sj_le32(t+66,0x40010001);sj_le32(t+70,w->used[2]);sj_le32(t+74,main-origin);
    sj_le32(t+82,0x40010002);sj_le32(t+86,w->used[3]);sj_le32(t+90,main+w->used[2]-origin);
}
static void sj_workspace_init(struct sj_workspace *w)
{
    w->out[0]=(uint8_t *)(w+1);w->out[1]=w->out[0]+SJ_MAIN_LIMIT;
    w->out[2]=w->out[1]+SJ_THUMB_LIMIT;w->out[3]=w->out[2]+SJ_SMALL_LIMIT;
    for(unsigned i=0;i<4;++i)w->used[i]=0;
}
#define SJ_WORK_BYTES (sizeof(struct sj_workspace)+SJ_MAIN_LIMIT+SJ_THUMB_LIMIT+SJ_SMALL_LIMIT+SJ_LARGE_LIMIT)
#endif
