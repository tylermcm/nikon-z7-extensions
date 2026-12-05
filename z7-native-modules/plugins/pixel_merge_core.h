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
#ifndef Z7_PIXEL_MERGE16
#define Z7_PIXEL_MERGE16 0   /* 16 shots, 2x output: offline only so far */
#endif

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

/* Per-frame placement. Scene content at frame-0 raw position p appears in
 * frame k at p + (ix,iy) + (fx,fy)/16. The whole-pixel part picks the sample
 * (and so its Bayer colour); the fraction blends same-colour neighbours two
 * raw pixels apart, as upstream's merge_accumulate does. Nominal plans are
 * (0,0), (-1,0), (-1,+1), (0,+1) with no fraction (camera-measured on the Z7). */
struct pmg_plan { int32_t ix,iy,fx,fy; uint32_t gain; };
static struct pmg_plan pmg_nominal(uint32_t k)
{
    return (struct pmg_plan){-(int32_t)pmg_dx[k],(int32_t)pmg_dy[k],0,0,1024u};
}
static uint32_t pmg_sample(const uint16_t *p,const struct pmg_plan *q)
{
    if (!q->fx && !q->fy) return *p;
    uint32_t wx=(uint32_t)(q->fx<0 ? -q->fx : q->fx),wy=(uint32_t)(q->fy<0 ? -q->fy : q->fy);
    int32_t sx=q->fx<0 ? -2 : 2,sy=(q->fy<0 ? -2 : 2)*PMG_RAW_W;
    uint32_t a=(32u-wx)*(32u-wy),b=wx*(32u-wy),c=(32u-wx)*wy,d=wx*wy;
    return (a*p[0]+b*p[sx]+c*p[sy]+d*p[sy+sx]+512u)>>10;
}

/* One output row. centre[k] points at frame k's unpacked raw row TOP+Y+iy,
 * with the rows two above and below at -/+2*PMG_RAW_W. Colour comes from
 * frame 0. Output: little-endian 16-bit sRGB, R G B. */
__attribute__((unused)) static void pmg_row(uint16_t *out,const uint16_t *const centre[4],uint32_t y,const struct pmg_frame *c,
                    const struct pmg_plan plan[4])
{
    /* Linear sRGB from white-balanced camera RGB, Q12 (x4 maps 14 to 16 bits). */
    static const int16_t m[3][3]={{5220,-354,-770},{-444,5823,-1283},{22,-1445,5519}};
    for (uint32_t x=0;x<PMG_W;++x,out+=3) {
        uint32_t s[3]={0,0,0};
        for (uint32_t k=0;k<4u;++k) {
            uint32_t rx=(uint32_t)((int32_t)(PMG_LEFT+x)+plan[k].ix),ry=(uint32_t)((int32_t)(PMG_TOP+y)+plan[k].iy);
            /* RGGB: (even,even)=R, (odd,odd)=B, else G. */
            uint32_t ch=(ry&1u)+(rx&1u),v=pmg_sample(centre[k]+rx,&plan[k]);
            if (plan[k].gain!=1024u) {
                /* Brightness match to frame 0 (LED flicker under the electronic shutter). */
                uint32_t bl=c->black[ch];
                v=v>bl ? bl+(((v-bl)*plan[k].gain+512u)>>10) : v;
            }
            s[ch]+=v;
        }
        int r=(int)s[0]-(int)c->black[0],g=(int)(s[1]>>1)-(int)c->black[1],b=(int)s[2]-(int)c->black[2];
        r=r>0 ? (int)(((uint32_t)r*c->gain[0])>>10) : 0;
        g=g>0 ? (int)(((uint32_t)g*c->gain[1])>>10) : 0;
        b=b>0 ? (int)(((uint32_t)b*c->gain[2])>>10) : 0;
        for (uint32_t i=0;i<3u;++i) out[i]=pmg_encode((m[i][0]*r+m[i][1]*g+m[i][2]*b)>>10);
    }
}

/* ---- Alignment -------------------------------------------------------
 * A probe region in the middle of every frame, 36 tiles (12 across, 3 down)
 * of 64x64. Each tile holds a green proxy (green samples as-is, red and blue
 * sites from their four green neighbours) so frames compare on equal terms.
 * For frames 1-3 the squared-difference surfaces of all tiles are summed over
 * every whole-pixel shift within +/-PMG_SEARCH (wider than upstream's
 * +/-0.5 px, so a bumped tripod is measured rather than ignored). A tripod
 * error moves the whole image, so the pooled minimum is far steadier than
 * per-tile votes on low-contrast scenes (first try on camera NEFs: per-tile
 * estimates scattered by +/-10/16 px). A parabola through the pooled surface
 * refines to 1/16 px. Vertical range is limited by the 8-row margin above the
 * crop and the 2-row interpolation halo, hence 6 px. */
enum { PMG_SEARCH=6, PMG_TILE=64, PMG_WIN=PMG_TILE+2*PMG_SEARCH+2,
       PMG_TILES_X=12, PMG_TILES_Y=3, PMG_TILES=PMG_TILES_X*PMG_TILES_Y,
       PMG_PROBE_TOP=2640, PMG_PROBE_ROWS=PMG_TILES_Y*PMG_WIN,
       PMG_E_ALIGN=20, PMG_E_PHASE=21 };
struct pmg_probe { uint16_t g[PMG_TILES][PMG_WIN][PMG_WIN]; };
static uint32_t pmg_tile_left(uint32_t t)
{
    /* Even raw columns, evenly spread inside the crop. */
    uint32_t span=PMG_W-128u-PMG_WIN;
    return (PMG_LEFT+64u+(t%PMG_TILES_X)*(span/(PMG_TILES_X-1u)))&~1u;
}
/* Proxy row ry from three consecutive unpacked raw rows (ry-1, ry, ry+1).
 * Called for every raw row in [PMG_PROBE_TOP, PMG_PROBE_TOP+PMG_PROBE_ROWS). */
static void pmg_probe_row(struct pmg_probe *pr,const uint16_t *up,const uint16_t *row,const uint16_t *down,uint32_t ry)
{
    if (ry<PMG_PROBE_TOP || ry>=PMG_PROBE_TOP+PMG_PROBE_ROWS) return;
    uint32_t j=ry-PMG_PROBE_TOP,band=j/PMG_WIN,y=j%PMG_WIN;
    for (uint32_t c=0;c<PMG_TILES_X;++c) {
        uint32_t t=band*PMG_TILES_X+c,x0=pmg_tile_left(t);
        uint16_t *dst=pr->g[t][y];
        for (uint32_t x=0;x<PMG_WIN;++x) {
            uint32_t rx=x0+x;
            if ((rx^ry)&1u) dst[x]=row[rx];
            else dst[x]=(uint16_t)((up[rx]+down[rx]+row[rx-1u]+row[rx+1u]+2u)>>2);
        }
    }
}
static uint32_t pmg_isqrt(uint64_t v)
{
    uint64_t r=0,bit=(uint64_t)1<<62;
    while (bit>v) bit>>=2;
    while (bit) {
        if (v>=r+bit) { v-=r+bit;r=(r>>1)+bit; } else r>>=1;
        bit>>=2;
    }
    return (uint32_t)r;
}
/* Normalised cross-correlation of one tile at shift (dx,dy), Q15 in [-32768,32768].
 * Each row's mean is removed first: under LED flicker the electronic shutter
 * records frames up to 18% apart in brightness, with row banding (camera group
 * DSC_8686-8689), which broke a plain squared-difference match. */
static int32_t pmg_ncc(const struct pmg_probe *a,const struct pmg_probe *b,uint32_t t,int32_t dx,int32_t dy)
{
    int64_t ab=0,aa=0,bb=0;
    for (uint32_t y=0;y<PMG_TILE;++y) {
        const uint16_t *pa=&a->g[t][y+PMG_SEARCH+1u][PMG_SEARCH+1u];
        const uint16_t *pb=&b->g[t][(uint32_t)((int32_t)(y+PMG_SEARCH+1u)+dy)][(uint32_t)((int32_t)(PMG_SEARCH+1u)+dx)];
        int32_t sa=0,sb=0;
        for (uint32_t x=0;x<PMG_TILE;++x) { sa+=pa[x];sb+=pb[x]; }
        int32_t ma=sa/(int32_t)PMG_TILE,mb=sb/(int32_t)PMG_TILE;   /* constant divisor: a shift */
        for (uint32_t x=0;x<PMG_TILE;++x) {
            int32_t da=((int32_t)pa[x]-ma)>>1,db=((int32_t)pb[x]-mb)>>1;
            ab+=da*db;aa+=da*da;bb+=db*db;
        }
    }
    if (aa<=0 || bb<=0) return 0;
    uint64_t den=(uint64_t)pmg_isqrt((uint64_t)aa)*pmg_isqrt((uint64_t)bb);
    if (!den) return 0;
    uint64_t mag=(uint64_t)(ab<0 ? -ab : ab);
    uint32_t q=pmg_div(mag<<15,den);
    if (q>32768u) q=32768u;
    return ab<0 ? -(int32_t)q : (int32_t)q;
}
/* Parabola vertex through (-1,a), (0,b), (+1,c) around a maximum, sixteenths. */
static int32_t pmg_vertex(int64_t a,int64_t b,int64_t c)
{
    int64_t den=2*b-a-c;
    if (den<=0 || a>b || c>b) return 0;
    int64_t num=c-a;   /* vertex = (c-a)/(2*den) */
    uint32_t v=pmg_div((uint64_t)(num<0 ? -num : num)*8u,(uint64_t)den);
    if (v>8u) v=8u;
    return num<0 ? -(int32_t)v : (int32_t)v;
}
/* Place frame k against frame 0 (probes a, b). surface is caller scratch of
 * (2*PMG_SEARCH+1)^2 entries. Tiles vote only when their own correlation peak
 * is clear (above 0.5), and the votes are pooled into one surface whose
 * maximum gives the whole-pixel shift; a parabola refines it to 1/16 px. Then
 * the frame's brightness is matched to frame 0 over the voting tiles. Returns
 * PMG_OK or PMG_E_ALIGN; *measured is set when the plan was measured
 * (otherwise nominal: too little detail to measure). */
static uint32_t pmg_align_frame(const struct pmg_probe *a,const struct pmg_probe *b,uint32_t k,struct pmg_plan *plan,
                                uint32_t *measured,int32_t shift16[2],int64_t *surface)
{
    enum { N=2*PMG_SEARCH+1 };
    static int32_t tile_surface[N*N];
    uint32_t used=0;uint64_t used_mask=0;
    *measured=0;
    for (uint32_t i=0;i<N*N;++i) surface[i]=0;
    for (uint32_t t=0;t<PMG_TILES;++t) {
        int32_t peak=-32768;
        for (int32_t dy=-PMG_SEARCH;dy<=PMG_SEARCH;++dy)
            for (int32_t dx=-PMG_SEARCH;dx<=PMG_SEARCH;++dx) {
                int32_t v=pmg_ncc(a,b,t,dx,dy);
                tile_surface[(dy+PMG_SEARCH)*N+dx+PMG_SEARCH]=v;
                if (v>peak) peak=v;
            }
        if (peak<16384) continue;
        for (uint32_t i=0;i<N*N;++i) surface[i]+=tile_surface[i];
        ++used;used_mask|=(uint64_t)1<<t;
    }
    struct pmg_plan nominal=pmg_nominal(k);
    int32_t ox=nominal.ix*16,oy=nominal.iy*16;
    uint32_t gain=1024u;
    if (used>=3u) {
        uint32_t best=0;
        for (uint32_t i=1;i<N*N;++i) if (surface[i]>surface[best]) best=i;
        int32_t bx=(int32_t)(best%N)-PMG_SEARCH,by=(int32_t)(best/N)-PMG_SEARCH;
        if (bx<=-PMG_SEARCH || bx>=PMG_SEARCH || by<=-PMG_SEARCH || by>=PMG_SEARCH)
            return PMG_E_ALIGN;         /* best match at the edge: moved more than 6 px */
        ox=bx*16+pmg_vertex(surface[best-1u],surface[best],surface[best+1u]);
        oy=by*16+pmg_vertex(surface[best-N],surface[best],surface[best+N]);
        *measured=1;
        /* Brightness ratio over the voting tiles at the whole-pixel shift. */
        uint64_t s0=0,sk=0;
        for (uint32_t t=0;t<PMG_TILES;++t) if (used_mask>>t&1u)
            for (uint32_t y=0;y<PMG_TILE;++y)
                for (uint32_t x=0;x<PMG_TILE;++x) {
                    s0+=a->g[t][y+PMG_SEARCH+1u][x+PMG_SEARCH+1u];
                    sk+=b->g[t][(uint32_t)((int32_t)(y+PMG_SEARCH+1u)+by)][(uint32_t)((int32_t)(x+PMG_SEARCH+1u)+bx)];
                }
        if (sk) {
            gain=pmg_div(s0*1024u,sk);
            if (gain<512u || gain>2048u) return PMG_E_ALIGN;   /* frames differ by more than 2x */
        }
    }
    shift16[0]=ox;shift16[1]=oy;
    int32_t ix=(ox+8)>>4,iy=(oy+8)>>4;  /* nearest whole pixel; fraction in [-8,7] */
    *plan=(struct pmg_plan){ix,iy,ox-16*ix,oy-16*iy,gain};
    return PMG_OK;
}
/* Every output pixel needs all four Bayer phases: the whole-pixel parts must differ in parity. */
static uint32_t pmg_phases(const struct pmg_plan plan[4])
{
    uint32_t seen=0;
    for (uint32_t k=0;k<4u;++k) seen|=1u<<(((uint32_t)plan[k].ix&1u)|(((uint32_t)plan[k].iy&1u)<<1));
    return seen==15u ? PMG_OK : PMG_E_PHASE;
}
/* All four frames at once (PC harness). */
__attribute__((unused)) static uint32_t pmg_align(const struct pmg_probe pr[4],struct pmg_plan plan[4],uint32_t *measured,int32_t shift16[4][2],
                          int64_t *surface)
{
    *measured=0;
    plan[0]=pmg_nominal(0);shift16[0][0]=shift16[0][1]=0;
    for (uint32_t k=1;k<4u;++k) {
        uint32_t m=0,e=pmg_align_frame(&pr[0],&pr[k],k,&plan[k],&m,shift16[k],surface);
        if (e) return e;
        *measured|=m<<k;
    }
    return pmg_phases(plan);
}

#ifdef Z7_PIXEL_MERGE8
/* Eight shots: frames 4-7 repeat the four Bayer corners of frames 0-3 (the
 * series moves to corner frame&3), and every frame is placed on its own
 * measured plan. Each output pixel then sums two samples per colour site
 * (R and B two, G four); the colour sums are halved after black removal, so
 * the output keeps the 4-shot scale with one more bit of precision. With
 * n=4 these give exactly pmg_row / pmg_phases (checked by the PC harness). */
static void pmg_row_n(uint16_t *out,const uint16_t *const centre[],uint32_t y,const struct pmg_frame *c,
                      const struct pmg_plan plan[],uint32_t n)
{
    static const int16_t m[3][3]={{5220,-354,-770},{-444,5823,-1283},{22,-1445,5519}};
    uint32_t ls=n>>3;   /* log2 of the number of four-frame sets: 0 or 1 */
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
        int r=(int)s[0]-((int)c->black[0]<<ls),g=(int)(s[1]>>1)-((int)c->black[1]<<ls),b=(int)s[2]-((int)c->black[2]<<ls);
        r=r>0 ? (int)(((uint32_t)r*c->gain[0])>>(10u+ls)) : 0;
        g=g>0 ? (int)(((uint32_t)g*c->gain[1])>>(10u+ls)) : 0;
        b=b>0 ? (int)(((uint32_t)b*c->gain[2])>>(10u+ls)) : 0;
        for (uint32_t i=0;i<3u;++i) out[i]=pmg_encode((m[i][0]*r+m[i][1]*g+m[i][2]*b)>>10);
    }
}
/* Each four-frame set must cover all four Bayer phases on its own. */
static uint32_t pmg_phases_n(const struct pmg_plan plan[],uint32_t n)
{
    for (uint32_t k=0;k<n;k+=4u) if (pmg_phases(plan+k)) return PMG_E_PHASE;
    return PMG_OK;
}
#endif

#if Z7_PIXEL_MERGE16
/* ---- Sixteen shots, 2x output ----------------------------------------
 * Frame k sits at Bayer corner k&3 plus a half step at corner (k>>2)&3
 * (z7_vs_target). The 2x lattice has four classes, (X2&1, Y2&1), half a
 * pixel apart; frames 4c..4c+3 fill class c in corner order (0,0), (1,0),
 * (1,1), (0,1). Inside its class a frame is a 4-shot frame whose position is
 * moved by the class's half pixel, so each 2x pixel is the 4-shot merge of
 * its class at raw (X2>>1, Y2>>1). Design and harness results:
 * .private/research/20261204-merge16/. */
enum { PMG16_N=16, PMG16_W=2*PMG_W, PMG16_H=2*PMG_H, PMG16_OUT_ROW=PMG16_W*6,
       PMG16_TABLE=0, PMG16_MEASURED=1, PMG16_COMMON=2 };
#define PMG16_TIF_BYTES ((uint32_t)PMG16_W*PMG16_H*6u)
/* Frame positions in 1/16 px (content shift against frame 0, as plans).
 * pmg16_nominal_table() fills the series' nominal values; a calibration
 * profile may overwrite them before a merge. */
static int16_t pmg16_table[PMG16_N][2];
__attribute__((unused)) static void pmg16_nominal_table(void)
{
    for (uint32_t k=0;k<PMG16_N;++k) {
        uint32_t c=k&3u,h=(k>>2)&3u;
        pmg16_table[k][0]=(int16_t)(-16*(int32_t)pmg_dx[c]-8*(int32_t)pmg_dx[h]);
        pmg16_table[k][1]=(int16_t)(16*(int32_t)pmg_dy[c]+8*(int32_t)pmg_dy[h]);
    }
}
/* Class-relative plan of frame k at position (ox, oy) in 1/16 px. */
static struct pmg_plan pmg16_plan(uint32_t k,int32_t ox,int32_t oy,uint32_t gain)
{
    int32_t ex=ox+8*(int32_t)pmg_dx[(k>>2)&3u],ey=oy+8*(int32_t)pmg_dy[(k>>2)&3u];
    int32_t ix=(ex+8)>>4,iy=(ey+8)>>4;
    return (struct pmg_plan){ix,iy,ex-16*ix,ey-16*iy,gain};
}
/* Plans for all frames. pos[k] is frame k's measured position when bit k of
 * measured is set (frame 0 is (0,0)). PMG16_TABLE: table only.
 * PMG16_MEASURED: each measured frame's own position. PMG16_COMMON: the table
 * plus the median of (measured - table), which removes tripod drift without
 * trusting single measurements (0.5 px wrong on fine detail, Dec 3 sim).
 * Every class must cover the four Bayer phases; rows stay inside the raw. */
__attribute__((unused)) static uint32_t pmg16_plans(struct pmg_plan plan[PMG16_N],const int32_t pos[PMG16_N][2],uint32_t measured,
                            const uint32_t gain[PMG16_N],uint32_t mode)
{
    int32_t common[2]={0,0};
    for (uint32_t a=0;mode==PMG16_COMMON && a<2u;++a) {
        int32_t d[PMG16_N];uint32_t n=0;
        for (uint32_t k=0;k<PMG16_N;++k) if (!k || measured>>k&1u) {
            int32_t v=k ? pos[k][a]-pmg16_table[k][a] : 0;
            uint32_t i=n++;
            for (;i && d[i-1u]>v;--i) d[i]=d[i-1u];
            d[i]=v;
        }
        common[a]=d[n>>1];
    }
    for (uint32_t k=0;k<PMG16_N;++k) {
        int32_t ox=pmg16_table[k][0]+common[0],oy=pmg16_table[k][1]+common[1];
        if (mode==PMG16_MEASURED && k && (measured>>k&1u)) { ox=pos[k][0];oy=pos[k][1]; }
        plan[k]=pmg16_plan(k,ox,oy,gain[k]);
        if (plan[k].iy<-6 || plan[k].iy>6 || plan[k].ix<-12 || plan[k].ix>12) return PMG_E_ALIGN;
    }
    for (uint32_t k=0;k<PMG16_N;k+=4u) if (pmg_phases(plan+k)) return PMG_E_PHASE;
    return PMG_OK;
}
/* One 2x output row Y2. centre[k] points at frame k's unpacked raw row
 * TOP+(Y2>>1)+plan[k].iy, with rows two above and below at -/+2*PMG_RAW_W
 * (only the eight frames of this row's two classes are read). dng=0: sRGB
 * as pmg_row; dng=1: camera RGB on the DNG's 4x scale as pmg_row_dng. */
__attribute__((unused)) static void pmg16_row(uint16_t *out,const uint16_t *const centre[PMG16_N],uint32_t y2,const struct pmg_frame *c,
                      const struct pmg_plan plan[PMG16_N],uint32_t dng)
{
    static const int16_t m[3][3]={{5220,-354,-770},{-444,5823,-1283},{22,-1445,5519}};
    static const uint8_t first[2][2]={{0,4},{12,8}};   /* [Y2&1][X2&1]: class (0,0) 0, (1,0) 1, (1,1) 2, (0,1) 3 */
    uint32_t y=y2>>1;
    for (uint32_t x2=0;x2<PMG16_W;++x2,out+=3) {
        uint32_t x=x2>>1,k0=first[y2&1u][x2&1u],s[3]={0,0,0};
        for (uint32_t k=k0;k<k0+4u;++k) {
            uint32_t rx=(uint32_t)((int32_t)(PMG_LEFT+x)+plan[k].ix),ry=(uint32_t)((int32_t)(PMG_TOP+y)+plan[k].iy);
            uint32_t ch=(ry&1u)+(rx&1u),v=pmg_sample(centre[k]+rx,&plan[k]);
            if (plan[k].gain!=1024u) {
                uint32_t bl=c->black[ch];
                v=v>bl ? bl+(((v-bl)*plan[k].gain+512u)>>10) : v;
            }
            s[ch]+=v;
        }
        if (dng) {
            uint32_t r=s[0]<<2,g=s[1]<<1,b=s[2]<<2;
            out[0]=(uint16_t)(r>65535u ? 65535u : r);
            out[1]=(uint16_t)(g>65535u ? 65535u : g);
            out[2]=(uint16_t)(b>65535u ? 65535u : b);
            continue;
        }
        int r=(int)s[0]-(int)c->black[0],g=(int)(s[1]>>1)-(int)c->black[1],b=(int)s[2]-(int)c->black[2];
        r=r>0 ? (int)(((uint32_t)r*c->gain[0])>>10) : 0;
        g=g>0 ? (int)(((uint32_t)g*c->gain[1])>>10) : 0;
        b=b>0 ? (int)(((uint32_t)b*c->gain[2])>>10) : 0;
        for (uint32_t i=0;i<3u;++i) out[i]=pmg_encode((m[i][0]*r+m[i][1]*g+m[i][2]*b)>>10);
    }
}
#endif

/* The 8-shot build keeps the two file-header writers out of line: inlined,
 * their IFD tables sit in z7_pmg_merge's frame for the whole merge, which
 * runs on the worker's small stack. */
#ifdef Z7_PIXEL_MERGE8
#define PMG_HEADER_FN __attribute__((noinline))
#else
#define PMG_HEADER_FN
#endif
/* Baseline uncompressed RGB TIFF header, PMG_TIF_HEADER bytes, data follows. */
PMG_HEADER_FN static uint32_t pmg_tif_header(uint8_t *h)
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
#if Z7_PIXEL_MERGE16
static void pmg16_put32(const uint8_t *e,uint32_t v)
{
    uint8_t *p=(uint8_t *)(uintptr_t)(e+8);
    p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8);p[2]=(uint8_t)(v>>16);p[3]=(uint8_t)(v>>24);
}
/* The same header for the 2x image: width, height, rows and strip size. */
__attribute__((unused)) PMG_HEADER_FN static uint32_t pmg16_tif_header(uint8_t *h)
{
    pmg_tif_header(h);
    static const uint32_t patch[4][2]={{256,PMG16_W},{257,PMG16_H},{278,PMG16_H},{279,PMG16_TIF_BYTES}};
    for (uint32_t i=0;i<4u;++i) {
        const uint8_t *e=pmg_entry(h,PMG_TIF_HEADER,8u,patch[i][0]);
        if (!e) return 0;
        pmg16_put32(e,patch[i][1]);
    }
    return PMG_TIF_HEADER;
}
#endif
#endif
