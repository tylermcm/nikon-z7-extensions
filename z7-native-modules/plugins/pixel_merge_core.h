/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 in-camera pixel-shift merge core.
 *
 * Portable: no camera calls, so the same code is checked on a PC against real
 * Z7 NEFs (tools/check_z7_pixel_merge.py) and runs in the module.
 *
 * Design and pixel maths follow JKWTCN's MIT z7ii-extensions merge
 * (plugins/pixel_shift/pixel_shift_merge_pixels.h, _alignment.h, _file.h at
 * 8b76a65). Every input was re-verified on original-Z7 C 3.80 NEFs (Nov 28):
 *  - packed 14-bit uncompressed strip, 8288 x 5520, row stride 14512,
 *    80,106,240 bytes, CFA RGGB; MakerNote 0x51 (+10) = 10 marks it packed
 *    (the Z7 II keeps this code in 0x93);
 *  - MakerNote crop 0x45 = 16,8,8256,5504, black 0x3D (RGGB), WB 0x0C;
 *  - LibRaw's "Nikon Z 7" colour data reproduces upstream's Q12 matrix.
 * Version 1: four shots, nominal one-pixel offsets, no alignment/EXIF/CA.
 */
#ifndef Z7_PIXEL_MERGE_CORE_H
#define Z7_PIXEL_MERGE_CORE_H
#include <stdint.h>

enum {
    PMG_RAW_W=8288, PMG_RAW_H=5520, PMG_W=8256, PMG_H=5504, PMG_LEFT=16, PMG_TOP=8,
    PMG_STRIDE=14512, PMG_STRIP_BYTES=80106240u, PMG_OUT_ROW=PMG_W*6,
    PMG_HEADER_BYTES=524288u, PMG_TIF_HEADER=512u,
    PMG_OK=0, PMG_E_TIFF=1, PMG_E_RAW=2, PMG_E_PACKED=3, PMG_E_NOTE=4, PMG_E_COLOUR=5
};
#define PMG_TIF_BYTES ((uint32_t)PMG_W*PMG_H*6u)

struct pmg_frame {
    uint32_t strip;          /* byte offset of the packed raw strip */
    uint32_t black[3];       /* R, G, B */
    uint32_t gain[3];        /* Q10, white balance x 14-bit white-point scale */
};

static uint32_t pmg_u16(const uint8_t *p) { return p[0]|(uint32_t)p[1]<<8; }
static uint32_t pmg_u32(const uint8_t *p) { return pmg_u16(p)|pmg_u16(p+2)<<16; }

/* Unsigned a/b without a runtime divider (Cortex-A9 has none). */
static uint32_t pmg_div(uint64_t a,uint64_t b)
{
    if (!b) return 0;
    uint32_t q=0;
    for (int bit=31;bit>=0;--bit)
        if ((b<<bit)<=a && (b<<bit)>>bit==b) { a-=b<<bit;q|=1u<<bit; }
    return q;
}

/* One TIFF IFD entry lookup within the header buffer. */
static const uint8_t *pmg_entry(const uint8_t *base,uint32_t size,uint32_t ifd,uint32_t tag)
{
    if (ifd>size-2u) return 0;
    uint32_t n=pmg_u16(base+ifd);
    if (n>512u || ifd+2u+12u*n>size) return 0;
    for (uint32_t i=0;i<n;++i) {
        const uint8_t *e=base+ifd+2u+12u*i;
        if (pmg_u16(e)==tag) return e;
    }
    return 0;
}
static uint32_t pmg_scalar(const uint8_t *e)
{
    return pmg_u16(e+2)==3u ? pmg_u16(e+8) : pmg_u32(e+8);
}

/* Parse the first PMG_HEADER_BYTES of a NEF. */
static uint32_t pmg_parse(const uint8_t *h,uint32_t size,struct pmg_frame *f)
{
    if (size<1024u || h[0]!='I' || h[1]!='I' || pmg_u16(h+2)!=42u) return PMG_E_TIFF;
    uint32_t ifd0=pmg_u32(h+4);
    const uint8_t *sub=pmg_entry(h,size,ifd0,0x14au),*exif=pmg_entry(h,size,ifd0,0x8769u);
    if (!sub || !exif || pmg_u32(sub+4)<2u) return PMG_E_TIFF;
    uint32_t list=pmg_u32(sub+8);
    if (list>size-8u) return PMG_E_TIFF;
    /* The 14-bit full-size raw is the second SubIFD on the Z7. */
    uint32_t raw=pmg_u32(h+list+4u);
    const uint8_t *w=pmg_entry(h,size,raw,0x100u),*ht=pmg_entry(h,size,raw,0x101u),
        *bps=pmg_entry(h,size,raw,0x102u),*off=pmg_entry(h,size,raw,0x111u),
        *rows=pmg_entry(h,size,raw,0x116u),*bytes=pmg_entry(h,size,raw,0x117u),
        *photo=pmg_entry(h,size,raw,0x106u);
    if (!w || !ht || !bps || !off || !rows || !bytes || !photo) return PMG_E_RAW;
    if (pmg_scalar(w)!=PMG_RAW_W || pmg_scalar(ht)!=PMG_RAW_H || pmg_u16(bps+8)!=14u ||
        pmg_u16(photo+8)!=32803u || pmg_scalar(rows)!=PMG_RAW_H || pmg_u32(bytes+4)!=1u ||
        pmg_scalar(bytes)!=PMG_STRIP_BYTES) return PMG_E_RAW;
    f->strip=pmg_scalar(off);
    if (f->strip<size) return PMG_E_RAW;    /* strip must follow the header we read */

    uint32_t exif_ifd=pmg_u32(exif+8);
    const uint8_t *note=pmg_entry(h,size,exif_ifd,0x927cu);
    if (!note) return PMG_E_NOTE;
    uint32_t mo=pmg_u32(note+8),mlen=pmg_u32(note+4);
    if (mo>size-18u || mlen>size-mo) return PMG_E_NOTE;
    static const uint8_t magic[18]={'N','i','k','o','n',0,2,0x11,0,0,'I','I',42,0,8,0,0,0};
    for (uint32_t i=0;i<18u;++i) if (h[mo+i]!=magic[i]) return PMG_E_NOTE;
    const uint8_t *nb=h+mo+10u;              /* MakerNote TIFF base */
    uint32_t nsize=mlen-10u;
    const uint8_t *format=pmg_entry(nb,nsize,8u,0x51u),*crop=pmg_entry(nb,nsize,8u,0x45u),
        *black=pmg_entry(nb,nsize,8u,0x3du),*wb=pmg_entry(nb,nsize,8u,0x0cu);
    if (!format || !crop || !black || !wb) return PMG_E_NOTE;
    uint32_t fo=pmg_u32(format+8),co=pmg_u32(crop+8),bo=pmg_u32(black+8),wo=pmg_u32(wb+8);
    if (pmg_u32(format+4)<12u || fo>nsize-12u || co>nsize-8u || bo>nsize-8u || wo>nsize-32u) return PMG_E_NOTE;
    if (pmg_u16(nb+fo+10u)!=10u) return PMG_E_PACKED;
    if (pmg_u16(nb+co)!=PMG_LEFT || pmg_u16(nb+co+2u)!=PMG_TOP || pmg_u16(nb+co+4u)!=PMG_W ||
        pmg_u16(nb+co+6u)!=PMG_H) return PMG_E_RAW;

    /* Black levels are RGGB; WB rationals are R, B, G1, G2. */
    f->black[0]=pmg_u16(nb+bo);
    f->black[1]=(pmg_u16(nb+bo+2u)+pmg_u16(nb+bo+4u))>>1;
    f->black[2]=pmg_u16(nb+bo+6u);
    uint32_t gains[4];
    for (uint32_t i=0;i<4u;++i) {
        uint32_t n=pmg_u32(nb+wo+8u*i),d=pmg_u32(nb+wo+8u*i+4u);
        if (!n || !d || n>4096u || d>4096u || n*8u<d || n>d*8u) return PMG_E_COLOUR;
        gains[i]=pmg_div((uint64_t)n*1024u,d);
    }
    uint32_t green=(gains[2]+gains[3])>>1,rgb[3]={gains[0],green,gains[1]};
    for (uint32_t i=0;i<3u;++i) {
        if (f->black[i]>2048u || rgb[i]>green*4u) return PMG_E_COLOUR;
        uint32_t wb_q10=pmg_div((uint64_t)rgb[i]*1024u,green);
        uint32_t white_q10=pmg_div((uint64_t)16383u*1024u,16383u-f->black[i]);
        f->gain[i]=(wb_q10*white_q10+512u)>>10;
    }
    return PMG_OK;
}

static void pmg_unpack(uint16_t *px,const uint8_t *row)
{
    for (uint32_t x=0;x<PMG_RAW_W;x+=4,row+=7,px+=4) {
        px[0]=(uint16_t)((row[0]|(uint32_t)row[1]<<8)&0x3fffu);
        px[1]=(uint16_t)(((row[1]>>6)|(uint32_t)row[2]<<2|(uint32_t)row[3]<<10)&0x3fffu);
        px[2]=(uint16_t)(((row[3]>>4)|(uint32_t)row[4]<<4|(uint32_t)row[5]<<12)&0x3fffu);
        px[3]=(uint16_t)((row[5]>>2)|(uint32_t)row[6]<<6);
    }
}

/* Frame k's image moves left by x[k] and down by y[k] raw pixels (camera-measured
 * on the Z7: (-1,0), (-1,+1), (0,+1)). Output (X,Y) samples frame k at raw
 * (LEFT+X-x[k], TOP+Y+y[k]). The four Bayer phases give one R, two G, one B. */
static const uint8_t pmg_dx[4]={0,1,1,0},pmg_dy[4]={0,0,1,1};

/* IEC sRGB transfer at 257 points, identical to upstream's table. */
static const uint16_t pmg_srgb[257]={
    0,3255,5552,7237,8618,9809,10867,11827,12710,13531,14300,15025,
    15713,16368,16995,17595,18173,18730,19269,19790,20295,20786,21263,21728,
    22181,22624,23056,23478,23892,24297,24694,25083,25465,25840,26209,26571,
    26927,27278,27623,27963,28298,28627,28953,29273,29590,29902,30210,30515,
    30815,31112,31406,31696,31983,32266,32547,32824,33099,33370,33639,33906,
    34169,34430,34689,34945,35199,35450,35699,35947,36191,36434,36675,36914,
    37151,37385,37619,37850,38079,38307,38533,38757,38980,39201,39420,39638,
    39854,40069,40282,40494,40705,40914,41122,41328,41533,41737,41939,42141,
    42341,42539,42737,42934,43129,43323,43516,43708,43899,44089,44277,44465,
    44652,44837,45022,45206,45388,45570,45751,45931,46110,46288,46465,46642,
    46817,46992,47166,47339,47511,47682,47853,48023,48192,48360,48527,48694,
    48860,49025,49190,49354,49517,49679,49841,50002,50162,50322,50481,50639,
    50797,50954,51111,51266,51422,51576,51730,51884,52036,52189,52340,52491,
    52642,52792,52941,53090,53238,53386,53533,53680,53826,53972,54117,54262,
    54406,54549,54693,54835,54977,55119,55260,55401,55541,55681,55820,55959,
    56098,56236,56373,56510,56647,56783,56919,57054,57189,57324,57458,57592,
    57725,57858,57990,58122,58254,58385,58516,58647,58777,58907,59036,59165,
    59294,59422,59550,59678,59805,59932,60058,60184,60310,60435,60561,60685,
    60810,60934,61058,61181,61304,61427,61549,61671,61793,61915,62036,62157,
    62277,62398,62518,62637,62757,62876,62994,63113,63231,63349,63466,63584,
    63701,63817,63934,64050,64166,64281,64397,64512,64626,64741,64855,64969,
    65083,65196,65309,65422,65535,
};
static uint16_t pmg_encode(int linear)
{
    if (linear<=0) return 0;
    if (linear>=65535) return 65535;
    uint32_t v=(uint32_t)linear,lo=pmg_srgb[v>>8],hi=pmg_srgb[(v>>8)+1];
    return (uint16_t)(lo+((hi-lo)*(v&255u)+128u)/256u);
}

/* One output row. raw[k] is frame k's unpacked raw row TOP+Y+pmg_dy[k];
 * colour comes from frame 0. Output: little-endian 16-bit sRGB, R G B. */
static void pmg_row(uint16_t *out,uint16_t *const raw[4],uint32_t y,const struct pmg_frame *c)
{
    /* Linear sRGB from white-balanced camera RGB, Q12 (x4 maps 14 to 16 bits). */
    static const int16_t m[3][3]={{5220,-354,-770},{-444,5823,-1283},{22,-1445,5519}};
    for (uint32_t x=0;x<PMG_W;++x,out+=3) {
        uint32_t s[3]={0,0,0};
        for (uint32_t k=0;k<4u;++k) {
            uint32_t rx=PMG_LEFT+x-pmg_dx[k],ry=PMG_TOP+y+pmg_dy[k];
            /* RGGB: (even,even)=R, (odd,odd)=B, else G. */
            uint32_t ch=(ry&1u)+(rx&1u);
            s[ch]+=raw[k][rx];
        }
        int r=(int)s[0]-(int)c->black[0],g=(int)(s[1]>>1)-(int)c->black[1],b=(int)s[2]-(int)c->black[2];
        r=r>0 ? (int)(((uint32_t)r*c->gain[0])>>10) : 0;
        g=g>0 ? (int)(((uint32_t)g*c->gain[1])>>10) : 0;
        b=b>0 ? (int)(((uint32_t)b*c->gain[2])>>10) : 0;
        for (uint32_t i=0;i<3u;++i) out[i]=pmg_encode((m[i][0]*r+m[i][1]*g+m[i][2]*b)>>10);
    }
}

/* Baseline uncompressed RGB TIFF header, PMG_TIF_HEADER bytes, data follows. */
static uint32_t pmg_tif_header(uint8_t *h)
{
    for (uint32_t i=0;i<PMG_TIF_HEADER;++i) h[i]=0;
    static const char make[]="NIKON CORPORATION",model[]="NIKON Z 7",soft[]="Z7 pixel shift merge";
    uint32_t n=0,ifd=8,strings=400;
    #define PMG_PUT16(o,v) (h[(o)]=(uint8_t)(v),h[(o)+1]=(uint8_t)((v)>>8))
    #define PMG_PUT32(o,v) (PMG_PUT16((o),(v)&0xffffu),PMG_PUT16((o)+2,(uint32_t)(v)>>16))
    h[0]='I';h[1]='I';PMG_PUT16(2,42);PMG_PUT32(4,ifd);
    uint32_t bps=360,mo=strings,mdo=mo+sizeof(make),so=mdo+sizeof(model);
    PMG_PUT16(bps,16);PMG_PUT16(bps+2,16);PMG_PUT16(bps+4,16);
    for (uint32_t i=0;i<sizeof(make);++i) h[mo+i]=(uint8_t)make[i];
    for (uint32_t i=0;i<sizeof(model);++i) h[mdo+i]=(uint8_t)model[i];
    for (uint32_t i=0;i<sizeof(soft);++i) h[so+i]=(uint8_t)soft[i];
    const uint32_t e[][4]={
        {256,4,1,PMG_W},{257,4,1,PMG_H},{258,3,3,bps},{259,3,1,1},{262,3,1,2},
        {271,2,sizeof(make),mo},{272,2,sizeof(model),mdo},{273,4,1,PMG_TIF_HEADER},
        {274,3,1,1},{277,3,1,3},{278,4,1,PMG_H},{279,4,1,PMG_TIF_BYTES},{284,3,1,1},
        {305,2,sizeof(soft),so}};
    n=sizeof(e)/sizeof(e[0]);
    PMG_PUT16(ifd,n);
    for (uint32_t i=0;i<n;++i) {
        uint32_t o=ifd+2+12*i;
        PMG_PUT16(o,e[i][0]);PMG_PUT16(o+2,e[i][1]);PMG_PUT32(o+4,e[i][2]);
        if (e[i][1]==3 && e[i][2]==1) PMG_PUT16(o+8,e[i][3]); else PMG_PUT32(o+8,e[i][3]);
    }
    PMG_PUT32(ifd+2+12*n,0);
    #undef PMG_PUT16
    #undef PMG_PUT32
    return PMG_TIF_HEADER;
}
#endif
