/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 pixel-shift merge: NEFX output.
 *
 * Portable (no camera calls): the PC harness tools/z7_pixel_merge_host.c
 * writes the same file from the same code.
 *
 * Idea from JKWTCN's MIT z7ii-extensions NEFX writer
 * (plugins/pixel_shift/pixel_shift_merge_nefx.h): a NEFX is the group's first
 * NEF with its raw image turned into 14-bit packed linear RGB (black level
 * and white balance as shot, so NX Studio develops it as a raw) and two
 * MakerNote entries added: 0xE2D (merge record) and 0xE2E (a 640 x 424
 * 16-bit RGB preview of the merge). This file is our own writer. Checked in
 * NX Studio on Z7 files (Dec 3): PIXEL badge, merged raw developed.
 *
 * Z7 choices:
 *  - layout: frame 0's bytes up to its raw strip, the raw, then the grown
 *    MakerNote and the new directories, so the camera never seeks back;
 *  - frame 0's JPEG previews and thumbnail are blanked. NX Studio shows the
 *    largest embedded JPEG of an unedited picture, which would be one frame;
 *    with none it shows its own rendering of the merged raw.
 * Samples are the DNG rows / 4: the 14-bit raw scale with black included.
 */
#ifndef Z7_PIXEL_MERGE_NEFX_H
#define Z7_PIXEL_MERGE_NEFX_H
enum {
    PMG_NEFX_PW=640, PMG_NEFX_PH=424, PMG_NEFX_PREVIEW=16+PMG_NEFX_PW*PMG_NEFX_PH*6,
    PMG_NEFX_GROW=24, PMG_NEFX_NOTE_MAX=262144, PMG_NEFX_ROW=PMG_W*21/4,
    PMG_NEFX_IFD_MAX=6+64*12, PMG_NEFX_BLANKS=8, PMG_E_NEFX=22
};
#define PMG_NEFX_RAW_BYTES ((uint32_t)PMG_NEFX_ROW*PMG_H)
_Static_assert((PMG_W*3)%4==0,"every row packs whole four-sample groups");

struct pmg_nefx {
    _Alignas(64) uint8_t note[PMG_NEFX_NOTE_MAX+PMG_NEFX_GROW+2+16+PMG_NEFX_PREVIEW];
    _Alignas(64) uint8_t dirs[64+3*PMG_NEFX_IFD_MAX];   /* values, raw IFD, Exif IFD, root IFD */
    uint32_t raw_at,root_at,note_total,dirs_bytes,blanks,rows,next;
    uint32_t blank[PMG_NEFX_BLANKS][2];
    uint8_t *preview;
    uint16_t px[PMG_NEFX_PW],py[PMG_NEFX_PH];
};

static void pmg_nefx_put(uint8_t *p,uint32_t v,uint32_t bytes)
{
    for (uint32_t i=0;i<bytes;++i) p[i]=(uint8_t)(v>>(8u*i));
}
/* Word-at-a-time helpers for the megabytes of frame 0 this touches. */
typedef uint32_t pmg_nefx_word __attribute__((may_alias));
static void pmg_nefx_zero(uint8_t *p,uint32_t n)
{
    for (;n && ((uintptr_t)p&3u);--n) *p++=0;
    for (;n>=4u;n-=4u,p+=4) *(pmg_nefx_word *)p=0;
    while (n--) *p++=0;
}
static void pmg_nefx_copy(uint8_t *d,const uint8_t *s,uint32_t n)
{
    if (!(((uintptr_t)d|(uintptr_t)s)&3u)) for (;n>=4u;n-=4u,d+=4,s+=4) *(pmg_nefx_word *)d=*(const pmg_nefx_word *)s;
    while (n--) *d++=*s++;
}
/* p[0..n) moves up by 'by' (a multiple of 4), last byte first. */
static void pmg_nefx_move_up(uint8_t *p,uint32_t n,uint32_t by)
{
    if ((uintptr_t)p&3u) { while (n) { --n;p[n+by]=p[n]; } return; }
    while (n&3u) { --n;p[n+by]=p[n]; }
    for (;n;n-=4u) *(pmg_nefx_word *)(p+n-4u+by)=*(const pmg_nefx_word *)(p+n-4u);
}
static uint8_t *pmg_nefx_entry(uint8_t *d,uint32_t tag)
{
    for (uint32_t i=0,n=pmg_u16(d);i<n;++i) if (pmg_u16(d+2+12*i)==tag) return d+2+12*i;
    return 0;
}
/* Bytes of an entry's value; UINT32_MAX for an unknown type. */
static uint32_t pmg_nefx_size(const uint8_t *e)
{
    static const uint8_t unit[14]={0,1,1,2,4,8,1,1,2,4,8,4,8,4};
    uint32_t t=pmg_u16(e+2),c=pmg_u32(e+4);
    return !t || t>13u || c>0x10000000u ? UINT32_MAX : c*unit[t];
}
/* Copy the IFD at h+at (at most 64 entries, no next IFD). */
static uint32_t pmg_nefx_ifd(uint8_t *d,const uint8_t *h,uint32_t size,uint32_t at)
{
    if (at<8u || at>size-2u) return 0;
    uint32_t n=pmg_u16(h+at),bytes=6u+12u*n;
    if (!n || n>64u || bytes>size-at || pmg_u32(h+at+bytes-4u)) return 0;
    for (uint32_t i=0;i<bytes;++i) d[i]=h[at+i];
    return bytes;
}
/* Every out-of-line value still lies in frame 0's copied bytes. */
static uint32_t pmg_nefx_inside(uint8_t *d,uint32_t prefix)
{
    for (uint32_t i=0,n=pmg_u16(d);i<n;++i) {
        const uint8_t *e=d+2+12*i;
        uint32_t s=pmg_nefx_size(e),at=pmg_u32(e+8);
        if (s==UINT32_MAX) return 0;
        if (s>4u && (at<8u || at>prefix || s>prefix-at)) return 0;
    }
    return 1;
}
static uint32_t pmg_nefx_set(uint8_t *d,uint32_t tag,uint32_t type,uint32_t v)
{
    uint8_t *e=pmg_nefx_entry(d,tag);
    if (!e || pmg_u16(e+2)!=type || pmg_u32(e+4)!=1u) return 0;
    pmg_nefx_put(e+8,v,4);
    return 1;
}
/* MakerNote IFD at note offset ifd: its out-of-line values (and the offset
 * kept in tag 'offset_tag') sit after the main IFD and move by GROW. */
static uint32_t pmg_nefx_relocate(uint8_t *note,uint32_t bytes,uint32_t ifd,uint32_t end,uint32_t offset_tag)
{
    if (ifd>bytes-16u) return 0;
    uint8_t *d=note+10u+ifd;
    uint32_t n=pmg_u16(d);
    if (!n || n>512u || 6u+12u*n>bytes-10u-ifd) return 0;
    for (uint32_t i=0;i<n;++i) {
        uint8_t *e=d+2+12*i;
        uint32_t s=pmg_nefx_size(e),v=pmg_u32(e+8);
        if (s==UINT32_MAX) return 0;
        if (s<=4u && pmg_u16(e)!=offset_tag) continue;
        if (v<end || v>bytes-10u || (s>4u && s>bytes-10u-v)) return 0;
        pmg_nefx_put(e+8,v+PMG_NEFX_GROW,4);
    }
    return 1;
}
static uint32_t pmg_nefx_blank(struct pmg_nefx *x,uint32_t at,uint32_t bytes)
{
    if (!bytes) return 1;
    if (x->blanks==PMG_NEFX_BLANKS || at<8u || at>x->raw_at || bytes>x->raw_at-at) return 0;
    x->blank[x->blanks][0]=at;x->blank[x->blanks++][1]=bytes;
    return 1;
}

/* Lay out the NEFX from frame 0's first 'size' bytes (h) and raw strip offset.
 * PMG_OK, or PMG_E_NEFX for a NEF this writer does not recognise. */
static uint32_t pmg_nefx_plan(struct pmg_nefx *x,const uint8_t *h,uint32_t size,uint32_t strip,uint32_t count)
{
    static const uint8_t magic[18]={'N','i','k','o','n',0,2,0x11,0,0,'I','I',42,0,8,0,0,0};
    static const char software[]="Z7 pixel shift merge";
    uint8_t *values=x->dirs,*image=values+64,*root=values+64+2*PMG_NEFX_IFD_MAX;
    if (size<1024u || h[0]!='I' || h[1]!='I' || pmg_u16(h+2)!=42u || strip<size || strip>0x40000000u) return PMG_E_NEFX;
    x->raw_at=(strip+63u)&~63u;x->blanks=0;x->rows=0;x->next=0;
    for (uint32_t i=0;i<64u;++i) values[i]=0;
    uint32_t root_bytes=pmg_nefx_ifd(root,h,size,pmg_u32(h+4));
    if (!root_bytes) return PMG_E_NEFX;
    uint8_t *subs=pmg_nefx_entry(root,0x14a),*exif=pmg_nefx_entry(root,0x8769);
    if (!subs || !exif || pmg_u16(subs+2)!=4u || pmg_u16(exif+2)!=4u || pmg_u32(exif+4)!=1u) return PMG_E_NEFX;
    uint32_t nsub=pmg_u32(subs+4),list=pmg_u32(subs+8);
    if (nsub<2u || nsub>8u || list<8u || list>size-32u) return PMG_E_NEFX;
    for (uint32_t k=0;k<nsub;++k) pmg_nefx_put(values+4*k,pmg_u32(h+list+4*k),4);
    uint32_t image_bytes=pmg_nefx_ifd(image,h,size,pmg_u32(h+list+4));
    uint8_t *ex=image+image_bytes;
    uint32_t exif_bytes=image_bytes ? pmg_nefx_ifd(ex,h,size,pmg_u32(exif+8)) : 0;
    if (!exif_bytes) return PMG_E_NEFX;
    uint8_t *note_e=pmg_nefx_entry(ex,0x927c),*strip_e=pmg_nefx_entry(image,0x111),*bits=pmg_nefx_entry(image,0x102);
    if (!note_e || pmg_u16(note_e+2)!=7u || !strip_e || pmg_u32(strip_e+8)!=strip ||
        !bits || pmg_u16(bits+2)!=3u || pmg_u32(bits+4)!=1u ||
        !pmg_nefx_inside(root,strip) || !pmg_nefx_inside(image,strip) || !pmg_nefx_inside(ex,strip)) return PMG_E_NEFX;

    /* MakerNote: two entries appended to the main IFD; the data after it moves by GROW. */
    uint32_t nb=pmg_u32(note_e+4),no=pmg_u32(note_e+8);
    if (nb<64u || nb>PMG_NEFX_NOTE_MAX || no>size || nb>size-no) return PMG_E_NEFX;
    uint8_t *note=x->note;
    pmg_nefx_copy(note,h+no,nb);
    for (uint32_t i=0;i<18u;++i) if (note[i]!=magic[i]) return PMG_E_NEFX;
    uint32_t n=pmg_u16(note+18),end=8u+2u+12u*n+4u;   /* note offsets count from note+10 */
    if (!n || n>512u || end>nb-10u || pmg_u32(note+10u+end-4u) || pmg_u16(note+20u+12u*(n-1u))>=0xe2du) return PMG_E_NEFX;
    uint8_t *prev=pmg_nefx_entry(note+18,0x11);
    if (!prev || pmg_u16(prev+2)!=4u || pmg_u32(prev+4)!=1u) return PMG_E_NEFX;
    uint32_t pv=pmg_u32(prev+8);
    if (!pmg_nefx_relocate(note,nb,pv,end,0x201u) || !pmg_nefx_relocate(note,nb,8u,end,0x11u)) return PMG_E_NEFX;
    pmg_nefx_move_up(note+10u+end,nb-10u-end,PMG_NEFX_GROW);
    uint32_t result=(nb+PMG_NEFX_GROW+1u)&~1u;
    note[result-1u]=result==nb+PMG_NEFX_GROW ? note[result-1u] : 0;
    uint8_t *add=note+10u+end-4u;
    pmg_nefx_put(note+18,n+2u,2);
    pmg_nefx_put(add,0xe2du,2);pmg_nefx_put(add+2,7,2);pmg_nefx_put(add+4,16,4);pmg_nefx_put(add+8,result-10u,4);
    pmg_nefx_put(add+12,0xe2eu,2);pmg_nefx_put(add+14,7,2);pmg_nefx_put(add+16,PMG_NEFX_PREVIEW,4);pmg_nefx_put(add+20,result+6u,4);
    pmg_nefx_put(add+24,0,4);
    uint8_t *crop=pmg_nefx_entry(note+18,0x45);
    if (!crop || pmg_u16(crop+2)!=3u || pmg_u32(crop+4)!=4u || pmg_u32(crop+8)>result-18u) return PMG_E_NEFX;
    uint8_t *c=note+10u+pmg_u32(crop+8);
    pmg_nefx_put(c,0,4);pmg_nefx_put(c+4,PMG_W,2);pmg_nefx_put(c+6,PMG_H,2);
    /* Frame 0's MakerNote preview JPEG */
    uint8_t *pd=note+10u+pv+PMG_NEFX_GROW,*jo=pmg_nefx_entry(pd,0x201),*jl=pmg_nefx_entry(pd,0x202);
    if (jo && jl) {
        uint32_t a=pmg_u32(jo+8),l=pmg_u32(jl+8);
        if (pmg_u16(jo+2)!=4u || pmg_u16(jl+2)!=4u || a>result-10u || l>result-10u-a) return PMG_E_NEFX;
        pmg_nefx_zero(note+10u+a,l);
    }
    uint32_t mode=count==4u ? 1u : count==8u ? 2u : count==16u ? 3u : 4u;
    uint8_t *r=note+result;
    pmg_nefx_put(r,0x30303130u,4);pmg_nefx_put(r+4,2u|mode<<16|mode<<24,4);pmg_nefx_put(r+8,0,4);pmg_nefx_put(r+12,0,4);
    x->preview=r+16;
    pmg_nefx_put(x->preview,0x30303130u,4);pmg_nefx_put(x->preview+4,16,4);
    pmg_nefx_put(x->preview+8,PMG_NEFX_PW|PMG_NEFX_PH<<16,4);pmg_nefx_put(x->preview+12,0x0e0e0e03u,4);
    x->note_total=result+16u+PMG_NEFX_PREVIEW;

    /* Frame 0's pictures in the copied bytes: root thumbnail, JPEG sub-IFDs. */
    uint8_t *to=pmg_nefx_entry(root,0x111),*tl=pmg_nefx_entry(root,0x117);
    if (to && tl && !pmg_nefx_blank(x,pmg_u32(to+8),pmg_u32(tl+8))) return PMG_E_NEFX;
    for (uint32_t k=0;k<nsub;++k) {
        if (k==1u) continue;
        uint32_t at=pmg_u32(values+4*k);
        const uint8_t *so=pmg_entry(h,size,at,0x201),*sl=pmg_entry(h,size,at,0x202);
        if (so && sl && !pmg_nefx_blank(x,pmg_u32(so+8),pmg_u32(sl+8))) return PMG_E_NEFX;
    }
    if (!pmg_nefx_blank(x,strip,x->raw_at-strip)) return PMG_E_NEFX;

    /* New directories after the MakerNote: values, raw IFD, Exif IFD, root IFD. */
    uint32_t note_at=x->raw_at+PMG_NEFX_RAW_BYTES,values_at=note_at+x->note_total;
    uint32_t image_at=values_at+64u,exif_at=image_at+image_bytes;
    x->root_at=exif_at+exif_bytes;
    pmg_nefx_put(values+4,image_at,4);
    for (uint32_t i=0;i<3u;++i) pmg_nefx_put(values+32+2*i,14,2);
    for (uint32_t i=0;i<sizeof software;++i) values[40+i]=(uint8_t)software[i];
    if (!pmg_nefx_set(image,0x100,4,PMG_W) || !pmg_nefx_set(image,0x101,4,PMG_H) || !pmg_nefx_set(image,0x106,3,2) ||
        !pmg_nefx_set(image,0x115,3,3) || !pmg_nefx_set(image,0x116,4,PMG_H) ||
        !pmg_nefx_set(image,0x111,4,x->raw_at) || !pmg_nefx_set(image,0x117,4,PMG_NEFX_RAW_BYTES)) return PMG_E_NEFX;
    pmg_nefx_put(bits+4,3,4);pmg_nefx_put(bits+8,values_at+32u,4);
    pmg_nefx_put(note_e+4,x->note_total,4);pmg_nefx_put(note_e+8,note_at,4);
    pmg_nefx_put(subs+8,values_at,4);pmg_nefx_put(exif+8,exif_at,4);
    uint8_t *sw=pmg_nefx_entry(root,0x131);
    if (sw && pmg_u16(sw+2)==2u) { pmg_nefx_put(sw+4,sizeof software,4);pmg_nefx_put(sw+8,values_at+40u,4); }
    uint8_t *dst=ex+exif_bytes;
    for (uint32_t i=0;i<root_bytes;++i) dst[i]=root[i];
    x->dirs_bytes=64u+image_bytes+exif_bytes+root_bytes;
    for (uint32_t i=0;i<PMG_NEFX_PW;++i) x->px[i]=(uint16_t)((2u*i+1u)*(uint32_t)PMG_W/(2u*PMG_NEFX_PW));
    for (uint32_t i=0;i<PMG_NEFX_PH;++i) x->py[i]=(uint16_t)((2u*i+1u)*(uint32_t)PMG_H/(2u*PMG_NEFX_PH));
    return PMG_OK;
}

/* Frame 0's bytes [at, at+bytes) on their way out: root offset, pictures blanked. */
static void pmg_nefx_prefix(const struct pmg_nefx *x,uint8_t *buf,uint32_t at,uint32_t bytes)
{
    if (!at && bytes>=8u) pmg_nefx_put(buf+4,x->root_at,4);
    for (uint32_t b=0;b<x->blanks;++b) {
        uint32_t lo=x->blank[b][0],hi=lo+x->blank[b][1];
        if (hi<=at || lo>=at+bytes) continue;
        if (lo<at) lo=at;
        if (hi>at+bytes) hi=at+bytes;
        pmg_nefx_zero(buf+(lo-at),hi-lo);
    }
}

/* The next 'rows' DNG rows (in band, overwritten): preview samples, then the
 * rows packed in place, four 14-bit samples in seven bytes. Returns the bytes. */
static uint32_t pmg_nefx_rows(struct pmg_nefx *x,uint16_t *band,uint32_t rows)
{
    for (;x->next<PMG_NEFX_PH && x->py[x->next]<x->rows+rows;++x->next) {
        const uint16_t *row=band+(x->py[x->next]-x->rows)*(uint32_t)PMG_W*3u;
        uint8_t *d=x->preview+16u+6u*PMG_NEFX_PW*x->next;
        for (uint32_t i=0;i<PMG_NEFX_PW;++i,d+=6) {
            const uint16_t *p=row+3u*x->px[i];
            pmg_nefx_put(d,p[0]>>2,2);pmg_nefx_put(d+2,p[1]>>2,2);pmg_nefx_put(d+4,p[2]>>2,2);
        }
    }
    x->rows+=rows;
    uint32_t samples=rows*(uint32_t)PMG_W*3u;
    uint8_t *o=(uint8_t *)band;
    for (uint32_t i=0;i<samples;i+=4u,o+=7) {
        uint32_t a=band[i]>>2,b=band[i+1]>>2,c=band[i+2]>>2,d=band[i+3]>>2;
        pmg_nefx_put(o,a|b<<14|c<<28,4);pmg_nefx_put(o+4,c>>4|d<<10,3);
    }
    return rows*(uint32_t)PMG_NEFX_ROW;
}
static uint32_t pmg_nefx_done(const struct pmg_nefx *x) { return x->rows==PMG_H && x->next==PMG_NEFX_PH; }
#endif
