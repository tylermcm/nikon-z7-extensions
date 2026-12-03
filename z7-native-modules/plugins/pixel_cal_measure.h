/* SPDX-License-Identifier: MIT. Original-Z7 C 3.80 pixel-shift calibration,
 * step 1: measure only (IBIS_CALIBRATION.md).
 *
 * After a complete 16- or 32-shot group, the worker measures every frame
 * against the group's first frame with the merge's own alignment pass
 * (pixel_merge_core.h: 36-tile probe band, +/-6 px, 1/16 px) and writes one
 * CSV line per frame to A:\PSC_nnnn.CSV (nnnn = first file number). Nothing
 * is corrected and no profile is saved. In 32-shot mode frames 16-31 repeat
 * the 16 positions, so the repeats show drift and repeatability.
 *
 * Expected image shift per command count, measured on this Z7 (Nov 27):
 * x +20 counts = -1 px, y +18 counts = +1 px (PIXEL_SHIFT_RESEARCH.md).
 * The merge row shows the progress (n%) and then OK or E<code>.
 */
#ifndef Z7_PIXEL_CAL_MEASURE_H
#define Z7_PIXEL_CAL_MEASURE_H
enum { PCM_MAX=32u, PCM_LINE=96u };
static void z7_vs_target(uint32_t frame,int *x,int *y);
volatile uint32_t z7_pcm_keys[PCM_MAX],z7_pcm_count,z7_pcm_request,z7_pcm_runs,z7_pcm_error,z7_pcm_ms;
static int16_t z7_pcm_cmd[PCM_MAX][2];
struct pcm_result { int32_t x16,y16; uint32_t measured,gain,error; };
static struct pcm_result z7_pcm_result[PCM_MAX];
static _Alignas(64) char z7_pcm_text[(PCM_MAX+4u)*PCM_LINE];   /* card writes use 64-byte aligned buffers */

/* Worker, when a group completes: keep the last complete group's files and commands. */
static void z7_pcm_record(uint32_t shots,uint32_t groups,uint32_t photos)
{
    if (shots<16u || shots>PCM_MAX || !groups || photos<groups*shots || z7_pmg_state==PMG_RUNNING) return;
    uint32_t first=(groups-1u)*shots;
    for (uint32_t i=0;i<shots;++i) {
        uint32_t key=z7_vm_log.keys[first+i];
        if (!z7_pmg_key_valid(key)) return;
        int x,y; z7_vs_target(first+i,&x,&y);
        z7_pcm_keys[i]=key;z7_pcm_cmd[i][0]=(int16_t)x;z7_pcm_cmd[i][1]=(int16_t)y;
    }
    z7_pcm_count=shots;
    __atomic_store_n(&z7_pcm_request,1u,__ATOMIC_RELEASE);
}

static char *z7_pcm_int(char *p,int32_t v)
{
    char t[12];uint32_t n=0,u;
    if (v<0) { *p++='-';u=(uint32_t)-v; } else u=(uint32_t)v;
    do { t[n++]=(char)('0'+u%10u);u/=10u; } while (u);
    while (n) *p++=t[--n];
    return p;
}
static char *z7_pcm_str(char *p,const char *s) { while (*s) *p++=*s++; return p; }
/* Rounded expected shift in 1/16 px for a command: x -16/20 per count, y +16/18. */
static int32_t z7_pcm_div_round(int32_t n,int32_t d) { return n>=0 ? (n+d/2)/d : -((-n+d/2)/d); }

__attribute__((noinline)) static uint32_t z7_pcm_measure(void)
{
    void *m[4]={0,0,0,0};
    uint8_t *header=z7_pmg_alloc(PMG_HEADER_BYTES,&m[0]);
    uint8_t *packed=z7_pmg_alloc(PMG_PACKED_BAND,&m[1]);
    uint16_t *ring=z7_pmg_alloc(3u*PMG_RAW_W*2u,&m[2]);
    struct pmg_probe *probes=z7_pmg_alloc(2u*sizeof(struct pmg_probe),&m[3]);
    static int64_t surface[(2*PMG_SEARCH+1)*(2*PMG_SEARCH+1)];
    static struct pmg_frame frame;
    uint32_t e=header && packed && ring && probes ? PMG_OK : PMG_E_MEMORY,count=z7_pcm_count;
    for (uint32_t k=0;k<PCM_MAX;++k) z7_pcm_result[k]=(struct pcm_result){0,0,0,1024u,PMG_E_KEYS};
    for (uint32_t k=0;!e && k<count;++k) {
        struct pmg_probe *probe=probes+(k ? 1u : 0u);
        uint32_t fd=z7_pmg_open(z7_pcm_keys[k]),position=0,fe=PMG_OK;
        if ((int32_t)fd<0) fe=PMG_E_OPEN;
        else if (!z7_pmg_read(fd,header,PMG_HEADER_BYTES)) fe=PMG_E_READ;
        else fe=pmg_parse(header,PMG_HEADER_BYTES,&frame);
        position=PMG_HEADER_BYTES;
        if (!fe && !z7_pmg_skip(fd,&position,frame.strip+(PMG_PROBE_TOP-1u)*(uint32_t)PMG_STRIDE,header,PMG_CHUNK)) fe=PMG_E_READ;
        for (uint32_t j=0;!fe && j<PMG_PROBE_READ;j+=PMG_BAND) {
            uint32_t rows=PMG_PROBE_READ-j>PMG_BAND ? PMG_BAND : PMG_PROBE_READ-j;
            if (!z7_pmg_read(fd,packed,rows*PMG_STRIDE)) { fe=PMG_E_READ;break; }
            for (uint32_t r=0;r<rows;++r) {
                uint32_t n=j+r;
                pmg_unpack(ring+(n%3u)*PMG_RAW_W,packed+r*PMG_STRIDE);
                if (n>=2u) pmg_probe_row(probe,ring+((n-2u)%3u)*PMG_RAW_W,ring+((n-1u)%3u)*PMG_RAW_W,ring+(n%3u)*PMG_RAW_W,
                                         PMG_PROBE_TOP+n-2u);
            }
        }
        z7_pmg_close(&fd);
        struct pcm_result *res=&z7_pcm_result[k];
        if (!fe && k) {
            struct pmg_plan plan;int32_t shift16[2]={0,0};uint32_t measured=0;
            fe=pmg_align_frame(probes,probe,k&3u,&plan,&measured,shift16,surface);
            res->x16=shift16[0];res->y16=shift16[1];res->measured=measured;res->gain=plan.gain;
        } else if (!fe) res->measured=1;   /* frame 0 is the reference */
        res->error=fe;
        if (!k && fe) e=fe;                /* no reference: nothing to measure against */
        z7_pmg_percent=pmg_div((uint64_t)(k+1u)*90u,count);
        z7_vm_sleep(1);
    }
    for (uint32_t i=4u;i--;) z7_pmg_free(m[i]);
    return e;
}

__attribute__((noinline)) static uint32_t z7_pcm_write(uint32_t e)
{
    char *p=z7_pcm_text;
    p=z7_pcm_str(p,"frame,file,cmd_x,cmd_y,expect_x16,expect_y16,meas_x16,meas_y16,err_x16,err_y16,measured,gain,error\r\n");
    for (uint32_t k=0;k<z7_pcm_count;++k) {
        const struct pcm_result *r=&z7_pcm_result[k];
        int32_t cx=z7_pcm_cmd[k][0]-z7_pcm_cmd[0][0],cy=z7_pcm_cmd[k][1]-z7_pcm_cmd[0][1];
        int32_t ex=z7_pcm_div_round(-16*cx,20),ey=z7_pcm_div_round(16*cy,18);
        p=z7_pcm_int(p,(int32_t)k+1);*p++=',';
        p=z7_pcm_int(p,(int32_t)z7_pmg_number(z7_pcm_keys[k]));*p++=',';
        p=z7_pcm_int(p,z7_pcm_cmd[k][0]);*p++=',';p=z7_pcm_int(p,z7_pcm_cmd[k][1]);*p++=',';
        p=z7_pcm_int(p,ex);*p++=',';p=z7_pcm_int(p,ey);*p++=',';
        p=z7_pcm_int(p,r->x16);*p++=',';p=z7_pcm_int(p,r->y16);*p++=',';
        p=z7_pcm_int(p,r->x16-ex);*p++=',';p=z7_pcm_int(p,r->y16-ey);*p++=',';
        p=z7_pcm_int(p,(int32_t)r->measured);*p++=',';p=z7_pcm_int(p,(int32_t)r->gain);*p++=',';
        p=z7_pcm_int(p,(int32_t)r->error);*p++='\r';*p++='\n';
    }
    p=z7_pcm_str(p,"# z7 pixel-shift calibration measure v1, shots ");p=z7_pcm_int(p,(int32_t)z7_pcm_count);
    p=z7_pcm_str(p,", error ");p=z7_pcm_int(p,(int32_t)e);
    p=z7_pcm_str(p,", ms ");p=z7_pcm_int(p,(int32_t)(z7_pn_now()-z7_pcm_ms));
    p=z7_pcm_str(p,", x 20/px y 18/px\r\n");
    static char path[20];char *q=path;
    q=z7_pcm_str(q,"A:\\PSC_");q=z7_pmg_digits(q,z7_pmg_number(z7_pcm_keys[0]),4);q=z7_pcm_str(q,".CSV");*q=0;
    uint32_t fd=PMG_F(0x1027c0dbu,uint32_t,const char *,uint32_t)(path,0);
    if ((int32_t)fd<0) return PMG_E_CREATE;
    uint32_t ok=z7_pmg_write(fd,z7_pcm_text,(uint32_t)(p-z7_pcm_text));
    z7_pmg_close(&fd);
    return ok ? PMG_OK : PMG_E_WRITE;
}

/* Out of line, like the merge: the worker shares the loader task's small stack. */
__attribute__((noinline)) static void z7_pcm_run(void)
{
    ++z7_pcm_runs;z7_pcm_ms=z7_pn_now();
    z7_pmg_percent=0;z7_pmg_error=0;
    __atomic_store_n(&z7_pmg_state,PMG_RUNNING,__ATOMIC_RELEASE);
    uint32_t e=z7_pcm_measure(),w=z7_pcm_write(e);
    if (!e) e=w;
    z7_pcm_error=e;z7_pmg_error=e;z7_pmg_percent=100u;
    __atomic_store_n(&z7_pmg_state,e ? PMG_FAILED : PMG_SAVED,__ATOMIC_RELEASE);
}
static void z7_pcm_worker(void)
{
    if (!__atomic_load_n(&z7_pcm_request,__ATOMIC_ACQUIRE) || z7_pn_busy() || z7_pmg_state==PMG_RUNNING) return;
    __atomic_store_n(&z7_pcm_request,0u,__ATOMIC_RELEASE);
    z7_pcm_run();
}
#endif
