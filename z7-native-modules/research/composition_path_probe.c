/* SPDX-License-Identifier: MIT. Emulator-only caller-admitted path prototype.
 * No host registration, firmware edits, key handling or live camera admission.
 * Caller must own the graphics task and hold a stable context through enter/leave.
 * State/paint setup callbacks are a supplied research boundary, not live bindings.
 */
#include <stdint.h>
#include "module.h"
struct guide_asset {uint32_t w,h,segments,coordinates;const uint8_t *commands;const int32_t *points;};
#include "composition_path_assets.h"
struct guide_request {
    uint32_t kind,rotation,mirror,x,y,w,h,surface_w,surface_h,margin;
    uint32_t output,photo_live,menu,movie,owner;
};
struct guide_scope {uint32_t words[32];};
struct guide_api {
    uint32_t (*context)(void);
    uint32_t (*enter)(uint32_t context,struct guide_scope *saved);
    void (*style)(uint32_t rgba,uint32_t width_q8);
    void (*leave)(uint32_t context,struct guide_scope *saved);
    uint32_t (*healthy)(void); /* Supplied scoped backend-error policy. */
};
static struct {uint32_t context,path;struct guide_request key;} cache;
static int32_t coordinates[68];
volatile uint32_t guide_builds,guide_draws,guide_rejected;
#define CALL(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)((a)|1u))
/* Software division avoids assuming hardware UDIV on the Cortex-A9 build target. */
static uint32_t divide(uint32_t n,uint32_t d)
{
    uint32_t q=0,r=0;
    for(uint32_t i=32;i;--i){r=(r<<1)|((n>>(i-1))&1u);if(r>=d){r-=d;q|=1u<<(i-1);}}
    return q;
}
static uint32_t same(const struct guide_request *a,const struct guide_request *b)
{
    const uint32_t *x=(const uint32_t *)a,*y=(const uint32_t *)b;
    for(uint32_t i=0;i<sizeof(*a)/4;i++)if(x[i]!=y[i])return 0;
    return 1;
}
static void destroy(void)
{
    if(cache.path)CALL(0x104508a6,void,uint32_t)(cache.path);
    cache.path=0;cache.context=0;
}
uint32_t guide_reset(const struct guide_api *api)
{
    if(!api||!api->context||!cache.path)return !cache.path;
    if(api->context()!=cache.context)return 0; /* Never destroy another context's handle. */
    destroy();return 1;
}
/* Only after the owner has already destroyed the old context, not as a reset shortcut. */
uint32_t guide_forget_destroyed_context(uint32_t context)
{
    if(cache.context!=context)return 0;
    cache.path=0;cache.context=0;return 1;
}
uint32_t guide_draw(const struct guide_request *r,const struct guide_api *api)
{
    if(!r||!api||!api->context||!api->enter||!api->style||!api->leave||!api->healthy ||
       !r->owner||!r->photo_live||r->menu||r->movie||(r->output!=1&&r->output!=2)||
       r->kind<1||r->kind>3||r->rotation>3||r->mirror>3||
       r->surface_w>2048||r->surface_h>2048||r->surface_w<32||r->surface_h<32||
       r->w<32||r->h<32||r->x>r->surface_w||r->y>r->surface_h||
       r->w>r->surface_w-r->x||r->h>r->surface_h-r->y||r->margin>64||
       2*r->margin>=r->w-1||2*r->margin>=r->h-1){++guide_rejected;return 0;}
    uint32_t context=api->context();
    if(!context||(cache.path&&cache.context!=context)){++guide_rejected;return 0;}
    struct guide_scope saved;
    if(!api->enter(context,&saved)){++guide_rejected;return 0;}
    if(cache.path&&!same(r,&cache.key))destroy();
    if(!cache.path){
        const struct guide_asset *a=guide_assets+r->kind-1;
        uint32_t sw=(r->rotation&1)?a->h:a->w,sh=(r->rotation&1)?a->w:a->h;
        uint32_t sx=divide((r->w-1-2*r->margin)*65536u,sw>>8),sy=divide((r->h-1-2*r->margin)*65536u,sh>>8),s=sx<sy?sx:sy;
        int32_t ox=(int32_t)(r->x*256u+((r->w-1)*256u-(uint32_t)(((uint64_t)sw*s)>>16))/2);
        int32_t oy=(int32_t)(r->y*256u+((r->h-1)*256u-(uint32_t)(((uint64_t)sh*s)>>16))/2);
        for(uint32_t i=0;i<a->coordinates;i+=2){
            int32_t x=a->points[i],y=a->points[i+1],u=x,v=y;
            if(r->rotation==1){u=(int32_t)a->h-y;v=x;}
            if(r->rotation==2){u=(int32_t)a->w-x;v=(int32_t)a->h-y;}
            if(r->rotation==3){u=y;v=(int32_t)a->w-x;}
            if(r->mirror&1)u=(int32_t)sw-u;if(r->mirror&2)v=(int32_t)sh-v;
            coordinates[i]=ox+(int32_t)(((int64_t)u*s)>>16);
            /* Native path coordinates use bottom origin; scope binds identity matrix. */
            coordinates[i+1]=(int32_t)((r->surface_h-1)*256u)-oy-(int32_t)(((int64_t)v*s)>>16);
        }
        uint32_t path=CALL(0x10450852,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t,uint32_t)
            (0,2,0x3b800000u,0,a->segments,a->coordinates,0xfffu); /* S32 Q8, scale 1/256 */
        if(!path){api->leave(context,&saved);++guide_rejected;return 0;}
        CALL(0x10450910,void,uint32_t,uint32_t,const uint8_t *,const int32_t *)(path,a->segments,a->commands,coordinates);
        if(!api->healthy()){
            CALL(0x104508a6,void,uint32_t)(path);api->leave(context,&saved);++guide_rejected;return 0;
        }
        cache.context=context;cache.path=path;cache.key=*r;++guide_builds;
    }
    api->style(0xd8d8d8ffu,512u); /* Opaque gray, two pixels; alpha UI is deferred. */
    if(!api->healthy()){api->leave(context,&saved);++guide_rejected;return 0;}
    CALL(0x10450a3e,void,uint32_t,uint32_t)(cache.path,2);
    uint32_t ok=api->healthy();api->leave(context,&saved);
    if(!ok){++guide_rejected;return 0;}
    ++guide_draws;return 1;
}
uint32_t z7_main(const struct z7_module_api *api)
{(void)api;return 1;} /* Deliberately refuses installation. Invoke only from the audit. */
