/* SPDX-License-Identifier: MIT
 * Automatic placement for 16-shot merges (Z7_PIXEL_MERGE16_LK).
 *
 * Pass 1 already reads the probe band across the middle of every frame. This
 * copies twelve 120 x 120 windows of it (rows ZLK_TOP.., spread across the
 * width) and measures each frame against frame 0 with pixel_cal_lk.h: one
 * grey image from a neutral target, cubic-spline Lucas-Kanade, about 1/200 px
 * on a simulated printed page. A frame counts when at least four windows are
 * textured and at least two thirds of them agree within ZLK_AGREE (1/16 px,
 * the merge's placement step; 1/8 px in the --merge16-lk2 build); the merge
 * then places it where it was measured instead of
 * where the series commanded it. Frames that don't count get the commanded
 * position plus the counted frames' median offset. With fewer than eight
 * counted frames the merge keeps its earlier plan (PMG16_COMMON).
 *
 * Pure: no firmware calls, so the PC harness (tools/z7_pixel_merge16_lk_host.c)
 * runs the same code. Needs pixel_merge_core.h with Z7_PIXEL_MERGE16.
 *
 * Units 1/4096 px (Q12). The measurement's d means frame(p) = frame0(p + d);
 * the merge's positions o (1/16 px) mean frame(p + o) = frame0(p): o = -d/256.
 */
#ifndef Z7_PIXEL_MERGE_LK_H
#define Z7_PIXEL_MERGE_LK_H
#include "pixel_cal_lk.h"
#ifndef ZLK_YIELD
#define ZLK_YIELD() ((void)0)
#endif

#ifndef Z7_ZLK_AGREE
#define Z7_ZLK_AGREE 256   /* windows agree within this, 1/4096 px */
#endif
#ifndef Z7_ZLK_TAG
#define Z7_ZLK_TAG "v1"    /* PSL_nnnn.CSV summary version */
#endif
enum { ZLK_TILES=12, ZLK_TOP=2696, ZLK_LEFT=PMG_LEFT+64, ZLK_STEP=728,
       ZLK_MIN_TILES=4, ZLK_AGREE=Z7_ZLK_AGREE, ZLK_MIN_FRAMES=8 };
_Static_assert((int)ZLK_AGREE>0 && (int)ZLK_AGREE<=1024,"agreement between 1/4096 and 1/4 px");
_Static_assert((int)ZLK_TOP>=(int)PMG_PROBE_TOP && (int)ZLK_TOP+(int)PLK_W<=(int)PMG_PROBE_TOP+(int)PMG_PROBE_ROWS && !(ZLK_TOP&1),"windows inside the probe band, even row");
_Static_assert((int)ZLK_LEFT+(ZLK_TILES-1)*ZLK_STEP+(int)PLK_W<=(int)PMG_RAW_W && !(ZLK_LEFT&1) && !(ZLK_STEP&1),"windows inside the row, even column");

struct zlk_job {
    struct plk_tile reft[ZLK_TILES],cur[ZLK_TILES];
    struct plk_ref ref[ZLK_TILES];
    uint32_t scratch[PLK_SCRATCH];
    uint32_t green_q4;
    int32_t drift[2];   /* last counted frame's d minus its commanded d */
};
/* Per frame, d convention. Frame 0: valid counts its textured windows. */
struct zlk_frame {
    int32_t dx,dy,init_dx,init_dy,spread;
    int32_t tx[ZLK_TILES],ty[ZLK_TILES];
    uint8_t ts[ZLK_TILES];   /* PLK_OK, PLK_FLAT, ... per window */
    uint8_t valid,agree,ok,ran;
};
static _Alignas(4) struct zlk_frame z7_zlk[PMG16_N];
/* used: positions came from the measurement; state 0 not run, 1 run, 2 no memory. */
static uint32_t z7_zlk_used,z7_zlk_frames,z7_zlk_state;
static int32_t z7_zlk_common[2];   /* median (measured - commanded) of counted frames, merge convention, Q12 */
static const uint8_t zlk_cfa[2][2]={{0,1},{3,2}};   /* R G / G2 B */

static void zlk_start(struct zlk_job *j)
{
    uint32_t *w=(uint32_t *)z7_zlk;   /* word loop: the module links no memset */
    for (uint32_t i=0;i<sizeof(z7_zlk)/4u;++i) w[i]=0;
    z7_zlk_used=z7_zlk_frames=0;z7_zlk_common[0]=z7_zlk_common[1]=0;
    z7_zlk_state=j ? 1u : 2u;
    pmg16_nominal_table();
    if (j) { j->green_q4=0;j->drift[0]=j->drift[1]=0; }
}

/* One unpacked raw row ry of frame k: copy the windows, black-subtracted. */
static void zlk_row(struct zlk_job *j,uint32_t k,const uint16_t *row,uint32_t ry,const struct pmg_frame *f)
{
    if (!j || ry<ZLK_TOP || ry>=ZLK_TOP+PLK_W) return;
    uint32_t y=ry-ZLK_TOP,b0=f->black[ry&1u],b1=f->black[1u+(ry&1u)];   /* even column R or G, odd G or B */
    for (uint32_t t=0;t<ZLK_TILES;++t) {
        uint16_t *dst=(k ? j->cur : j->reft)[t].px[y];
        const uint16_t *src=row+ZLK_LEFT+t*ZLK_STEP;
        for (uint32_t x=0;x<PLK_W;x+=2u) {
            uint32_t a=src[x],b=src[x+1u];
            dst[x]=(uint16_t)(a>b0 ? a-b0 : 0u);dst[x+1u]=(uint16_t)(b>b1 ? b-b1 : 0u);
        }
    }
}

/* After frame k's rows: frame 0's windows become the references; a later
 * frame is measured from its commanded position plus the drift so far. */
static void zlk_finish(struct zlk_job *j,uint32_t k)
{
    struct zlk_frame *r=&z7_zlk[k];
    if (!j) return;
    r->ran=1;
    int32_t nx=-256*pmg16_table[k][0],ny=-256*pmg16_table[k][1];
    r->init_dx=nx+j->drift[0];r->init_dy=ny+j->drift[1];
    struct plk_tile *tiles=k ? j->cur : j->reft;
    uint32_t g[4];
    if (!k) j->green_q4=0;
    if (!plk_gains(tiles,ZLK_TILES,zlk_cfa,&j->green_q4,g)) {
        for (uint32_t t=0;t<ZLK_TILES;++t) {
            r->ts[t]=PLK_FLAT;
            if (!k) { j->ref[t].t=&j->reft[t];j->ref[t].status=PLK_FLAT; }
        }
        return;
    }
    int32_t sx[ZLK_TILES],sy[ZLK_TILES];uint32_t n=0;
    for (uint32_t t=0;t<ZLK_TILES;++t) {
        plk_prepare(&tiles[t],zlk_cfa,g,j->scratch);
        if (!k) {
            j->ref[t].t=&j->reft[t];plk_ref_init(&j->ref[t]);
            r->ts[t]=(uint8_t)j->ref[t].status;n+=!j->ref[t].status;
        } else {
            struct plk_result p=plk_track(&j->ref[t],&tiles[t],r->init_dx,r->init_dy,j->scratch);
            r->tx[t]=p.dx;r->ty[t]=p.dy;r->ts[t]=(uint8_t)p.status;
            if (!p.status) { sx[n]=p.dx;sy[n]=p.dy;++n; }
        }
        ZLK_YIELD();
    }
    r->valid=(uint8_t)n;
    if (!k) { r->ok=1;return; }
    if (n<ZLK_MIN_TILES) return;
    r->dx=plk_median(sx,n);r->dy=plk_median(sy,n);
    uint32_t agree=0;int32_t spread=0;
    for (uint32_t t=0;t<ZLK_TILES;++t) if (!r->ts[t]) {
        int32_t ex=r->tx[t]-r->dx,ey=r->ty[t]-r->dy;
        ex=ex<0 ? -ex : ex;ey=ey<0 ? -ey : ey;
        int32_t m=ex>ey ? ex : ey;
        agree+=m<=ZLK_AGREE;
        if (m>spread) spread=m;
    }
    r->agree=(uint8_t)agree;r->spread=spread;
    r->ok=agree>=ZLK_MIN_TILES && 3u*agree>=2u*n;
    if (r->ok) { j->drift[0]=r->dx-nx;j->drift[1]=r->dy-ny; }
}

static int32_t zlk_round16(int32_t q12) { return q12>=0 ? (q12+128)>>8 : -((-q12+128)>>8); }

/* After pass 1: with enough counted frames, pos gets the merge positions
 * (1/16 px) of all sixteen frames. */
static void zlk_decide(int32_t pos[PMG16_N][2])
{
    int32_t cx[PMG16_N],cy[PMG16_N];uint32_t n=0;
    for (uint32_t k=1;k<PMG16_N;++k) if (z7_zlk[k].ok) {
        cx[n]=-z7_zlk[k].dx-256*pmg16_table[k][0];cy[n]=-z7_zlk[k].dy-256*pmg16_table[k][1];++n;
    }
    z7_zlk_frames=n;z7_zlk_used=n>=ZLK_MIN_FRAMES;
    z7_zlk_common[0]=plk_median(cx,n);z7_zlk_common[1]=plk_median(cy,n);
    if (!z7_zlk_used) return;
    pos[0][0]=pos[0][1]=0;
    for (uint32_t k=1;k<PMG16_N;++k) {
        const struct zlk_frame *r=&z7_zlk[k];
        pos[k][0]=zlk_round16(r->ok ? -r->dx : 256*pmg16_table[k][0]+z7_zlk_common[0]);
        pos[k][1]=zlk_round16(r->ok ? -r->dy : 256*pmg16_table[k][1]+z7_zlk_common[1]);
    }
}
#endif
