/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 pixel-shift merge: DNG output.
 *
 * Portable (no camera calls): the PC harness tools/z7_pixel_merge_host.c
 * writes the same file from the same code.
 *
 * Layout follows JKWTCN's MIT z7ii-extensions DNG writer
 * (plugins/pixel_shift/ibis_merge_dng.h at 86c6a37): uncompressed 16-bit
 * LinearRaw RGB, three samples per pixel, every channel on a 4x scale of the
 * 14-bit raw so one black and white level fit all (R and B x4, G is the sum
 * of two samples x2). No white balance or matrix is applied to the pixels;
 * the reader does that from AsShotNeutral and ColorMatrix1.
 *
 * Z7 values: ColorMatrix1 is LibRaw's "Nikon Z 7" (D65), checked against
 * DSC_8678 with rawpy on Dec 3; black from MakerNote 0x3D, white 16383.
 * This file is our own writer. The DNG format is Adobe's published
 * specification.
 */
#ifndef Z7_PIXEL_MERGE_DNG_H
#define Z7_PIXEL_MERGE_DNG_H
enum { PMG_DNG_HEADER=2048u, PMG_DNG_STRIP_ROWS=128u, PMG_DNG_STRIPS=PMG_H/PMG_DNG_STRIP_ROWS };
_Static_assert(PMG_H%PMG_DNG_STRIP_ROWS==0,"whole strips");

/* One output row of camera RGB on the 4x scale, black included. Same sampling
 * and brightness match as pmg_row, so the DNG and the TIF agree pixel for pixel. */
__attribute__((unused)) static void pmg_row_dng(uint16_t *out,const uint16_t *const centre[4],uint32_t y,const struct pmg_frame *c,
                        const struct pmg_plan plan[4])
{
    for (uint32_t x=0;x<PMG_W;++x,out+=3) {
        uint32_t s[3]={0,0,0};
        for (uint32_t k=0;k<4u;++k) {
            uint32_t rx=(uint32_t)((int32_t)(PMG_LEFT+x)+plan[k].ix),ry=(uint32_t)((int32_t)(PMG_TOP+y)+plan[k].iy);
            uint32_t ch=(ry&1u)+(rx&1u),v=pmg_sample(centre[k]+rx,&plan[k]);
            if (plan[k].gain!=1024u) {
                uint32_t bl=c->black[ch];
                v=v>bl ? bl+(((v-bl)*plan[k].gain+512u)>>10) : v;
            }
            s[ch]+=v;
        }
        uint32_t r=s[0]<<2,g=s[1]<<1,b=s[2]<<2;
        out[0]=(uint16_t)(r>65535u ? 65535u : r);
        out[1]=(uint16_t)(g>65535u ? 65535u : g);
        out[2]=(uint16_t)(b>65535u ? 65535u : b);
    }
}

#ifdef Z7_PIXEL_MERGE8
/* n frames (4 or 8, see pmg_row_n). Eight shots sum two samples per site, so
 * the 4x scale takes one shift less: R and B x2, G (four samples) x1. */
static void pmg_row_dng_n(uint16_t *out,const uint16_t *const centre[],uint32_t y,const struct pmg_frame *c,
                          const struct pmg_plan plan[],uint32_t n)
{
    uint32_t ls=n>>3;
    for (uint32_t x=0;x<PMG_W;++x,out+=3) {
        uint32_t s[3]={0,0,0};
        for (uint32_t k=0;k<n;++k) {
            uint32_t rx=(uint32_t)((int32_t)(PMG_LEFT+x)+plan[k].ix),ry=(uint32_t)((int32_t)(PMG_TOP+y)+plan[k].iy);
            uint32_t ch=(ry&1u)+(rx&1u),v=pmg_sample(centre[k]+rx,&plan[k]);
            if (plan[k].gain!=1024u) {
                uint32_t bl=c->black[ch];
                v=v>bl ? bl+(((v-bl)*plan[k].gain+512u)>>10) : v;
            }
            s[ch]+=v;
        }
        uint32_t r=s[0]<<(2u-ls),g=s[1]<<(1u-ls),b=s[2]<<(2u-ls);
        out[0]=(uint16_t)(r>65535u ? 65535u : r);
        out[1]=(uint16_t)(g>65535u ? 65535u : g);
        out[2]=(uint16_t)(b>65535u ? 65535u : b);
    }
}
#endif

/* PMG_DNG_HEADER bytes: TIFF header, IFD0 and its values; pixel data follows. */
PMG_HEADER_FN static uint32_t pmg_dng_header(uint8_t *h,const struct pmg_frame *f)
{
    for (uint32_t i=0;i<PMG_DNG_HEADER;++i) h[i]=0;
    static const char make[]="NIKON CORPORATION",model[]="NIKON Z 7",unique[]="Nikon Z 7",soft[]="Z7 pixel shift merge";
    static const int32_t matrix[9]={13705,-6004,-1400,-5464,13568,2062,-940,1706,7618};
    #define PMG_D16(o,v) (h[(o)]=(uint8_t)(v),h[(o)+1]=(uint8_t)((v)>>8))
    #define PMG_D32(o,v) (PMG_D16((o),(uint32_t)(v)&0xffffu),PMG_D16((o)+2,(uint32_t)(v)>>16))
    h[0]='I';h[1]='I';PMG_D16(2,42);PMG_D32(4,8);
    /* Value area from 512. */
    uint32_t o=512,bps=o;o+=8;
    uint32_t mk=o;o+=sizeof(make)+1u&~1u;
    uint32_t md=o;o+=sizeof(model)+1u&~1u;
    uint32_t un=o;o+=sizeof(unique)+1u&~1u;
    uint32_t sw=o;o+=sizeof(soft)+1u&~1u;
    o=(o+3u)&~3u;
    uint32_t bl=o;o+=12;uint32_t wl=o;o+=12;uint32_t cm=o;o+=72;uint32_t an=o;o+=24;
    uint32_t so=o;o+=4u*PMG_DNG_STRIPS;uint32_t sc=o;o+=4u*PMG_DNG_STRIPS;
    for (uint32_t i=0;i<3u;++i) PMG_D16(bps+2u*i,16);
    for (uint32_t i=0;i<sizeof(make);++i) h[mk+i]=(uint8_t)make[i];
    for (uint32_t i=0;i<sizeof(model);++i) h[md+i]=(uint8_t)model[i];
    for (uint32_t i=0;i<sizeof(unique);++i) h[un+i]=(uint8_t)unique[i];
    for (uint32_t i=0;i<sizeof(soft);++i) h[sw+i]=(uint8_t)soft[i];
    for (uint32_t i=0;i<3u;++i) {
        PMG_D32(bl+4u*i,4u*f->black[i]);PMG_D32(wl+4u*i,4u*16383u);
        /* AsShotNeutral = 1/WB. gain = WB x white scale (both Q10), so 1/WB = scale/gain. */
        uint32_t scale=pmg_div((uint64_t)16383u*1024u,16383u-f->black[i]);
        PMG_D32(an+8u*i,scale);PMG_D32(an+8u*i+4u,f->gain[i] ? f->gain[i] : 1u);
    }
    for (uint32_t i=0;i<9u;++i) { PMG_D32(cm+8u*i,(uint32_t)matrix[i]);PMG_D32(cm+8u*i+4u,10000u); }
    const uint32_t strip_bytes=PMG_DNG_STRIP_ROWS*(uint32_t)PMG_OUT_ROW;
    for (uint32_t i=0;i<PMG_DNG_STRIPS;++i) { PMG_D32(so+4u*i,PMG_DNG_HEADER+i*strip_bytes);PMG_D32(sc+4u*i,strip_bytes); }
    /* Tag, type, count, value-or-offset; ascending tag order. */
    const uint32_t e[][4]={
        {254,4,1,0},{256,4,1,PMG_W},{257,4,1,PMG_H},{258,3,3,bps},{259,3,1,1},{262,3,1,34892},
        {271,2,sizeof(make),mk},{272,2,sizeof(model),md},{273,4,PMG_DNG_STRIPS,so},{274,3,1,1},
        {277,3,1,3},{278,4,1,PMG_DNG_STRIP_ROWS},{279,4,PMG_DNG_STRIPS,sc},{284,3,1,1},
        {305,2,sizeof(soft),sw},{50706,1,4,0x00000401u},{50707,1,4,0x00000101u},
        {50708,2,sizeof(unique),un},{50714,4,3,bl},{50717,4,3,wl},{50721,10,9,cm},
        {50728,5,3,an},{50778,3,1,21}};
    uint32_t n=sizeof(e)/sizeof(e[0]),ifd=8;
    PMG_D16(ifd,n);
    for (uint32_t i=0;i<n;++i) {
        uint32_t p=ifd+2u+12u*i;
        PMG_D16(p,e[i][0]);PMG_D16(p+2,e[i][1]);PMG_D32(p+4,e[i][2]);
        if (e[i][1]==3u && e[i][2]==1u) PMG_D16(p+8,e[i][3]);
        else if (e[i][1]==1u) { h[p+8]=(uint8_t)(e[i][3]&0xffu);h[p+9]=(uint8_t)(e[i][3]>>8);h[p+10]=0;h[p+11]=0; }
        else PMG_D32(p+8,e[i][3]);
    }
    PMG_D32(ifd+2u+12u*n,0);
    #undef PMG_D16
    #undef PMG_D32
    return o<=PMG_DNG_HEADER ? PMG_DNG_HEADER : 0;
}
#if Z7_PIXEL_MERGE16
/* The 2x image: 86 strips of 128 rows, their offset and size lists moved past
 * the 1x lists (which end at byte 1044) to PMG16_DNG_LISTS. */
enum { PMG16_DNG_STRIPS=PMG16_H/PMG_DNG_STRIP_ROWS, PMG16_DNG_LISTS=1056u };
_Static_assert(PMG16_H%PMG_DNG_STRIP_ROWS==0 && PMG16_DNG_LISTS+8u*PMG16_DNG_STRIPS<=PMG_DNG_HEADER,"2x strip lists fit");
__attribute__((unused)) PMG_HEADER_FN static uint32_t pmg16_dng_header(uint8_t *h,const struct pmg_frame *f)
{
    if (!pmg_dng_header(h,f)) return 0;
    const uint8_t *w=pmg_entry(h,PMG_DNG_HEADER,8u,256u),*ht=pmg_entry(h,PMG_DNG_HEADER,8u,257u),
        *so=pmg_entry(h,PMG_DNG_HEADER,8u,273u),*sc=pmg_entry(h,PMG_DNG_HEADER,8u,279u);
    if (!w || !ht || !so || !sc || pmg_u32(sc+8)+4u*PMG_DNG_STRIPS>PMG16_DNG_LISTS) return 0;
    pmg16_put32(w,PMG16_W);pmg16_put32(ht,PMG16_H);
    const uint32_t strip_bytes=PMG_DNG_STRIP_ROWS*(uint32_t)PMG16_OUT_ROW,o=PMG16_DNG_LISTS,c=o+4u*PMG16_DNG_STRIPS;
    for (uint32_t i=0;i<PMG16_DNG_STRIPS;++i) {
        pmg16_put32(h+o+4u*i-8u,PMG_DNG_HEADER+i*strip_bytes);
        pmg16_put32(h+c+4u*i-8u,strip_bytes);
    }
    pmg16_put32(so-4,PMG16_DNG_STRIPS);pmg16_put32(so,o);   /* count, then offset */
    pmg16_put32(sc-4,PMG16_DNG_STRIPS);pmg16_put32(sc,c);
    return PMG_DNG_HEADER;
}
#endif
#endif
