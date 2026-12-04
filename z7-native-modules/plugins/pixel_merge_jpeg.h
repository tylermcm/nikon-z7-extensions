/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 pixel-shift merge: JPEG output.
 *
 * Portable (no camera calls): the PC harness tools/z7_pixel_merge_host.c
 * writes the same file from the same code.
 *
 * Design follows JKWTCN's MIT z7ii-extensions JPEG writer
 * (plugins/pixel_shift/ibis_merge_jpeg.h at 86c6a37): baseline sequential
 * JPEG from the merge's 16-bit sRGB rows, 4:2:0, the T.81 Annex K tables
 * scaled to quality 92, a separable integer DCT and quantisation by
 * reciprocals (the Cortex-A9 has no divider). This file is our own encoder;
 * the JPEG format is ITU-T T.81.
 */
#ifndef Z7_PIXEL_MERGE_JPEG_H
#define Z7_PIXEL_MERGE_JPEG_H
enum { PMG_JPEG_QUALITY=92, PMG_JPEG_CHUNK=32768u, PMG_JPEG_BUF=PMG_JPEG_CHUNK+8192u, PMG_JPEG_ROWS=16u,
       PMG_JPEG_STRIDE=PMG_W*3 };
_Static_assert(PMG_W%16==0 && PMG_H%16==0,"whole 16x16 MCUs");

/* Receives the file in order: full PMG_JPEG_CHUNK pieces, then the tail. */
typedef uint32_t (*pmg_jpeg_sink)(void *ctx,const uint8_t *data,uint32_t bytes);
struct pmg_jpeg {
    _Alignas(64) uint8_t out[PMG_JPEG_BUF];
    uint32_t code[4][256];         /* DC0, AC0, DC1, AC1: length<<16 | code */
    uint32_t recip[2][64];         /* natural order; includes the DCT's factor of 8 */
    uint8_t quant[2][64];          /* natural order */
    uint32_t used,acc,nacc,rows;
    int32_t dc[3];
    int16_t block[6][64];          /* Y00 Y01 Y10 Y11 Cb Cr (kept off the worker's stack) */
    uint8_t rgb[PMG_JPEG_ROWS*PMG_JPEG_STRIDE];
};

/* Natural index of each zigzag position. */
static const uint8_t pmg_jpeg_zz[64]={
    0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,12,19,26,33,40,48,41,34,27,20,13,6,7,14,21,28,
    35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,58,59,52,45,38,31,39,46,53,60,61,54,47,55,62,63};
/* T.81 Annex K.1 quantisation tables (quality 50), natural order. */
static const uint8_t pmg_jpeg_base[2][64]={
    {16,11,10,16,24,40,51,61, 12,12,14,19,26,58,60,55, 14,13,16,24,40,57,69,56, 14,17,22,29,51,87,80,62,
     18,22,37,56,68,109,103,77, 24,35,55,64,81,104,113,92, 49,64,78,87,103,121,120,101, 72,92,95,98,112,100,103,99},
    {17,18,24,47,99,99,99,99, 18,21,26,66,99,99,99,99, 24,26,56,99,99,99,99,99, 47,66,99,99,99,99,99,99,
     99,99,99,99,99,99,99,99, 99,99,99,99,99,99,99,99, 99,99,99,99,99,99,99,99, 99,99,99,99,99,99,99,99}};
/* T.81 Annex K.3 Huffman tables: 16 code-length counts, then the symbols. */
static const uint8_t pmg_jpeg_dc0[28]={0,1,5,1,1,1,1,1,1,0,0,0,0,0,0,0, 0,1,2,3,4,5,6,7,8,9,10,11};
static const uint8_t pmg_jpeg_dc1[28]={0,3,1,1,1,1,1,1,1,1,1,0,0,0,0,0, 0,1,2,3,4,5,6,7,8,9,10,11};
static const uint8_t pmg_jpeg_ac0[178]={0,2,1,3,3,2,4,3,5,5,4,4,0,0,1,0x7d,
    0x01,0x02,0x03,0x00,0x04,0x11,0x05,0x12,0x21,0x31,0x41,0x06,0x13,0x51,0x61,0x07,0x22,0x71,0x14,0x32,0x81,0x91,0xa1,0x08,
    0x23,0x42,0xb1,0xc1,0x15,0x52,0xd1,0xf0,0x24,0x33,0x62,0x72,0x82,0x09,0x0a,0x16,0x17,0x18,0x19,0x1a,0x25,0x26,0x27,0x28,
    0x29,0x2a,0x34,0x35,0x36,0x37,0x38,0x39,0x3a,0x43,0x44,0x45,0x46,0x47,0x48,0x49,0x4a,0x53,0x54,0x55,0x56,0x57,0x58,0x59,
    0x5a,0x63,0x64,0x65,0x66,0x67,0x68,0x69,0x6a,0x73,0x74,0x75,0x76,0x77,0x78,0x79,0x7a,0x83,0x84,0x85,0x86,0x87,0x88,0x89,
    0x8a,0x92,0x93,0x94,0x95,0x96,0x97,0x98,0x99,0x9a,0xa2,0xa3,0xa4,0xa5,0xa6,0xa7,0xa8,0xa9,0xaa,0xb2,0xb3,0xb4,0xb5,0xb6,
    0xb7,0xb8,0xb9,0xba,0xc2,0xc3,0xc4,0xc5,0xc6,0xc7,0xc8,0xc9,0xca,0xd2,0xd3,0xd4,0xd5,0xd6,0xd7,0xd8,0xd9,0xda,0xe1,0xe2,
    0xe3,0xe4,0xe5,0xe6,0xe7,0xe8,0xe9,0xea,0xf1,0xf2,0xf3,0xf4,0xf5,0xf6,0xf7,0xf8,0xf9,0xfa};
static const uint8_t pmg_jpeg_ac1[178]={0,2,1,2,4,4,3,4,7,5,4,4,0,1,2,0x77,
    0x00,0x01,0x02,0x03,0x11,0x04,0x05,0x21,0x31,0x06,0x12,0x41,0x51,0x07,0x61,0x71,0x13,0x22,0x32,0x81,0x08,0x14,0x42,0x91,
    0xa1,0xb1,0xc1,0x09,0x23,0x33,0x52,0xf0,0x15,0x62,0x72,0xd1,0x0a,0x16,0x24,0x34,0xe1,0x25,0xf1,0x17,0x18,0x19,0x1a,0x26,
    0x27,0x28,0x29,0x2a,0x35,0x36,0x37,0x38,0x39,0x3a,0x43,0x44,0x45,0x46,0x47,0x48,0x49,0x4a,0x53,0x54,0x55,0x56,0x57,0x58,
    0x59,0x5a,0x63,0x64,0x65,0x66,0x67,0x68,0x69,0x6a,0x73,0x74,0x75,0x76,0x77,0x78,0x79,0x7a,0x82,0x83,0x84,0x85,0x86,0x87,
    0x88,0x89,0x8a,0x92,0x93,0x94,0x95,0x96,0x97,0x98,0x99,0x9a,0xa2,0xa3,0xa4,0xa5,0xa6,0xa7,0xa8,0xa9,0xaa,0xb2,0xb3,0xb4,
    0xb5,0xb6,0xb7,0xb8,0xb9,0xba,0xc2,0xc3,0xc4,0xc5,0xc6,0xc7,0xc8,0xc9,0xca,0xd2,0xd3,0xd4,0xd5,0xd6,0xd7,0xd8,0xd9,0xda,
    0xe2,0xe3,0xe4,0xe5,0xe6,0xe7,0xe8,0xe9,0xea,0xf2,0xf3,0xf4,0xf5,0xf6,0xf7,0xf8,0xf9,0xfa};

static void pmg_jpeg_byte(struct pmg_jpeg *j,uint32_t b) { j->out[j->used++]=(uint8_t)b; }
static void pmg_jpeg_word(struct pmg_jpeg *j,uint32_t w) { pmg_jpeg_byte(j,w>>8);pmg_jpeg_byte(j,w&255u); }
/* A marker segment: marker, length, the class/id byte when id>=0, then data. */
static void pmg_jpeg_segment(struct pmg_jpeg *j,uint32_t marker,int32_t id,const uint8_t *data,uint32_t bytes)
{
    pmg_jpeg_word(j,0xff00u|marker);pmg_jpeg_word(j,2u+(id>=0)+bytes);
    if (id>=0) pmg_jpeg_byte(j,(uint32_t)id);
    for (uint32_t i=0;i<bytes;++i) pmg_jpeg_byte(j,data[i]);
}
/* Canonical Huffman codes (T.81 Annex C) from counts and symbols. */
static void pmg_jpeg_codes(uint32_t *code,const uint8_t *table,uint32_t symbols)
{
    uint32_t c=0,s=16;
    for (uint32_t len=1;len<=16u;++len,c<<=1)
        for (uint32_t i=0;i<table[len-1u] && s<16u+symbols;++i) code[table[s++]]=len<<16|c++;
}
/* Minimal Exif APP1 like the TIF: Make, Model, Orientation 1, Software. */
__attribute__((noinline)) static void pmg_jpeg_exif(struct pmg_jpeg *j)
{
    static const char make[]="NIKON CORPORATION",model[]="NIKON Z 7",soft[]="Z7 pixel shift merge";
    static const uint8_t head[]={'E','x','i','f',0,0,'I','I',42,0,8,0,0,0,4,0};
    enum { IFD_END=8+2+4*12+4, MO=IFD_END, MDO=MO+sizeof(make), SO=MDO+sizeof(model), TIFF=SO+sizeof(soft) };
    const uint32_t e[4][4]={{0x10f,2,sizeof(make),MO},{0x110,2,sizeof(model),MDO},{0x112,3,1,1},{0x131,2,sizeof(soft),SO}};
    pmg_jpeg_word(j,0xffe1u);pmg_jpeg_word(j,2u+6u+TIFF);
    for (uint32_t i=0;i<sizeof(head);++i) pmg_jpeg_byte(j,head[i]);
    for (uint32_t i=0;i<4u;++i) {
        pmg_jpeg_byte(j,e[i][0]&255u);pmg_jpeg_byte(j,e[i][0]>>8);pmg_jpeg_byte(j,e[i][1]);pmg_jpeg_byte(j,0);
        for (uint32_t b=0;b<4u;++b) pmg_jpeg_byte(j,e[i][2]>>(8u*b)&255u);
        for (uint32_t b=0;b<4u;++b) pmg_jpeg_byte(j,e[i][3]>>(8u*b)&255u);
    }
    for (uint32_t b=0;b<4u;++b) pmg_jpeg_byte(j,0);
    for (uint32_t i=0;i<sizeof(make);++i) pmg_jpeg_byte(j,(uint8_t)make[i]);
    for (uint32_t i=0;i<sizeof(model);++i) pmg_jpeg_byte(j,(uint8_t)model[i]);
    for (uint32_t i=0;i<sizeof(soft);++i) pmg_jpeg_byte(j,(uint8_t)soft[i]);
}
/* Tables, then SOI, Exif, DQT, SOF0, DHT and SOS into the buffer. */
__attribute__((noinline)) static void pmg_jpeg_start(struct pmg_jpeg *j)
{
    uint32_t scale=200u-2u*PMG_JPEG_QUALITY;   /* IJG scaling for quality >= 50 */
    for (uint32_t t=0;t<2u;++t)
        for (uint32_t i=0;i<64u;++i) {
            uint32_t q=pmg_div((uint64_t)pmg_jpeg_base[t][i]*scale+50u,100u);
            q=q<1u ? 1u : q>255u ? 255u : q;
            j->quant[t][i]=(uint8_t)q;
            j->recip[t][i]=pmg_div((1u<<20)+4u*q,8u*q);
        }
    for (uint32_t i=0;i<4u;++i) for (uint32_t s=0;s<256u;++s) j->code[i][s]=0;
    pmg_jpeg_codes(j->code[0],pmg_jpeg_dc0,12);pmg_jpeg_codes(j->code[1],pmg_jpeg_ac0,162);
    pmg_jpeg_codes(j->code[2],pmg_jpeg_dc1,12);pmg_jpeg_codes(j->code[3],pmg_jpeg_ac1,162);
    j->used=j->acc=j->nacc=j->rows=0;j->dc[0]=j->dc[1]=j->dc[2]=0;
    pmg_jpeg_word(j,0xffd8u);
    pmg_jpeg_exif(j);
    for (uint32_t t=0;t<2u;++t) {
        uint8_t zz[64];
        for (uint32_t k=0;k<64u;++k) zz[k]=j->quant[t][pmg_jpeg_zz[k]];
        pmg_jpeg_segment(j,0xdb,(int32_t)t,zz,64);
    }
    const uint8_t frame[]={8,PMG_H>>8,PMG_H&255,PMG_W>>8,PMG_W&255,3, 1,0x22,0, 2,0x11,1, 3,0x11,1};
    pmg_jpeg_segment(j,0xc0,-1,frame,sizeof(frame));
    pmg_jpeg_segment(j,0xc4,0x00,pmg_jpeg_dc0,sizeof(pmg_jpeg_dc0));
    pmg_jpeg_segment(j,0xc4,0x10,pmg_jpeg_ac0,sizeof(pmg_jpeg_ac0));
    pmg_jpeg_segment(j,0xc4,0x01,pmg_jpeg_dc1,sizeof(pmg_jpeg_dc1));
    pmg_jpeg_segment(j,0xc4,0x11,pmg_jpeg_ac1,sizeof(pmg_jpeg_ac1));
    const uint8_t scan[]={3, 1,0x00, 2,0x11, 3,0x11, 0,63,0};
    pmg_jpeg_segment(j,0xda,-1,scan,sizeof(scan));
}

/* Entropy-coded bits, MSB first, with 0xFF byte stuffing. length <= 16. */
static void pmg_jpeg_bits(struct pmg_jpeg *j,uint32_t value,uint32_t length)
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
static void pmg_jpeg_put(struct pmg_jpeg *j,const uint32_t *code,uint32_t run,int32_t v)
{
    uint32_t m=(uint32_t)(v<0 ? -v : v),size=m ? 32u-(uint32_t)__builtin_clz(m) : 0;
    uint32_t c=code[run<<4|size];
    pmg_jpeg_bits(j,c&0xffffu,c>>16);
    if (size) pmg_jpeg_bits(j,v<0 ? ((1u<<size)-1u)-m : m,size);
}

/* One 8-point DCT pass in place. Output is sqrt(8) times the orthonormal
 * DCT; the two passes together give 8x the JPEG coefficient (the quantiser
 * divides by 8q). Q11 constants sqrt(2)cos(k pi/16); shift 9 then 13 keeps
 * two fraction bits between the passes. */
static void pmg_jpeg_dct(int16_t *b,uint32_t s,uint32_t shift)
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
static int32_t pmg_jpeg_q(int32_t c,uint32_t recip)
{
    uint32_t m=(uint32_t)(c<0 ? -c : c);
    int32_t v=(int32_t)(((uint64_t)m*recip+(1u<<19))>>20);
    return c<0 ? -v : v;
}
static void pmg_jpeg_block(struct pmg_jpeg *j,int16_t *b,uint32_t comp)
{
    uint32_t t=comp ? 1u : 0u;
    const uint32_t *ac=j->code[2u*t+1u],*recip=j->recip[t];
    for (uint32_t i=0;i<8u;++i) pmg_jpeg_dct(b+8u*i,1,9);
    for (uint32_t i=0;i<8u;++i) pmg_jpeg_dct(b+i,8,13);
    int32_t dc=pmg_jpeg_q(b[0],recip[0]);
    pmg_jpeg_put(j,j->code[2u*t],0,dc-j->dc[comp]);j->dc[comp]=dc;
    uint32_t run=0;
    for (uint32_t k=1;k<64u;++k) {
        uint32_t n=pmg_jpeg_zz[k];
        int32_t v=pmg_jpeg_q(b[n],recip[n]);
        if (!v) { ++run;continue; }
        for (;run>=16u;run-=16u) pmg_jpeg_bits(j,ac[0xf0]&0xffffu,ac[0xf0]>>16);
        pmg_jpeg_put(j,ac,run,v);run=0;
    }
    if (run) pmg_jpeg_bits(j,ac[0]&0xffffu,ac[0]>>16);
}
static int16_t pmg_jpeg_luma(const uint8_t *p) { return (int16_t)(((77*p[0]+150*p[1]+29*p[2]+128)>>8)-128); }
/* One 16x16 MCU from the 8-bit row buffer: four luma blocks, then Cb and Cr
 * from 2x2 averages (BT.601 full range, as JFIF). */
static void pmg_jpeg_mcu(struct pmg_jpeg *j,const uint8_t *p)
{
    for (uint32_t y=0;y<8u;++y)
        for (uint32_t x=0;x<8u;++x) {
            const uint8_t *a=p+2u*y*PMG_JPEG_STRIDE+6u*x,*c=a+PMG_JPEG_STRIDE;
            int16_t *blk=j->block[(y>>2)*2u+(x>>2)]+(y&3u)*16u+(x&3u)*2u;
            blk[0]=pmg_jpeg_luma(a);blk[1]=pmg_jpeg_luma(a+3);blk[8]=pmg_jpeg_luma(c);blk[9]=pmg_jpeg_luma(c+3);
            int32_t r=a[0]+a[3]+c[0]+c[3],g=a[1]+a[4]+c[1]+c[4],b=a[2]+a[5]+c[2]+c[5];
            j->block[4][8u*y+x]=(int16_t)((-43*r-85*g+128*b+512)>>10);
            j->block[5][8u*y+x]=(int16_t)((128*r-107*g-21*b+512)>>10);
        }
    for (uint32_t i=0;i<4u;++i) pmg_jpeg_block(j,j->block[i],0);
    pmg_jpeg_block(j,j->block[4],1);
    pmg_jpeg_block(j,j->block[5],2);
}
/* Hand a full chunk to the sink and keep the rest at the front. */
static uint32_t pmg_jpeg_drain(struct pmg_jpeg *j,pmg_jpeg_sink sink,void *ctx)
{
    if (!sink(ctx,j->out,PMG_JPEG_CHUNK)) return 0;
    for (uint32_t i=PMG_JPEG_CHUNK;i<j->used;++i) j->out[i-PMG_JPEG_CHUNK]=j->out[i];
    j->used-=PMG_JPEG_CHUNK;
    return 1;
}
/* Rows of the merge's 16-bit sRGB output (the TIF rows), top to bottom.
 * Every sixteenth row encodes one MCU row. Returns 0 if the sink failed. */
static uint32_t pmg_jpeg_rows(struct pmg_jpeg *j,const uint16_t *src,uint32_t rows,pmg_jpeg_sink sink,void *ctx)
{
    for (;rows;--rows,src+=PMG_JPEG_STRIDE) {
        uint8_t *d=j->rgb+j->rows*(uint32_t)PMG_JPEG_STRIDE;
        for (uint32_t i=0;i<(uint32_t)PMG_JPEG_STRIDE;++i) {
            uint32_t v=((uint32_t)src[i]+128u)>>8;
            d[i]=(uint8_t)(v>255u ? 255u : v);
        }
        if (++j->rows<PMG_JPEG_ROWS) continue;
        j->rows=0;
        for (uint32_t x=0;x<(uint32_t)PMG_W;x+=16u) {
            pmg_jpeg_mcu(j,j->rgb+3u*x);
            if (j->used>=PMG_JPEG_CHUNK && !pmg_jpeg_drain(j,sink,ctx)) return 0;
        }
    }
    return 1;
}
/* After the last row: pad with ones, EOI, hand over the rest. */
static uint32_t pmg_jpeg_finish(struct pmg_jpeg *j,pmg_jpeg_sink sink,void *ctx)
{
    if (j->rows) return 0;
    if (j->nacc) pmg_jpeg_bits(j,(1u<<(8u-j->nacc))-1u,8u-j->nacc);
    pmg_jpeg_word(j,0xffd9u);
    while (j->used>=PMG_JPEG_CHUNK) if (!pmg_jpeg_drain(j,sink,ctx)) return 0;
    return !j->used || sink(ctx,j->out,j->used);
}
#endif
