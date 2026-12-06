/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * VR WRITE TEST 1, on top of the read-only VR survey 2 (plugins/vr_survey.h).
 * Safety analysis: .private/research/20261205-ibis-stops/desk-map/
 * WRITE-TEST-SAFETY.md; field map: REPORT-04.md there.
 *
 * ONE 2-byte RAM write target in the stabilizer chip: chip address 0x005E,
 * the settled gyro drift-filter cutoff of axis 0 (Nikon's value 100). The
 * only values ever written are 100 (Nikon's) and 50 (the test). Writes go
 * through Nikon's own BodyVr request 0xF041 (chip command F1 sub 0, a plain
 * RAM write; checked in Nikon's descriptor table first), one request at a
 * time, only while Nikon's service is idle and the survey's read gates are
 * clear. Never F1 sub 1 or 3 (flash), never another address, length or value.
 *
 * Once per card: only if A:\Z7VRWR.DAT does not exist; it is created before
 * the first write. About 20 s after the worker starts, after the survey's
 * boot dump, and only if block A in that dump is Nikon's ROM table (CRC-32)
 * and 0x0058..0x0067 still read Nikon's bytes:
 *  1. write 100 (no change), read blocks A and B: must equal the boot dump;
 *  2. write 50, read A and B: only 0x005E may differ;
 *  3. hold 30 s, reading 0x0058..0x0067 every 2 s (must still hold 50);
 *  4. write 100, read A and B: must equal the boot dump (retries while busy);
 *  5. one full dump, then the result file.
 * Any failure once 50 may be in place goes to step 4. A timeout stops all
 * requests (survey rule); power-off restores the chip's table either way.
 */
#ifndef Z7_VR_WRITE_TEST_H
#define Z7_VR_WRITE_TEST_H
#if !defined(Z7_VR_SURVEY_H) || !defined(Z7_VR_WRITE)
#error "The VR write test builds on the VR survey only"
#endif

enum {
    VRW_OPCODE=0xf041u, VRW_ADDR=0x005eu, VRW_LEN=2u, VRW_KEEP=100u, VRW_TEST=50u,
    VRW_FIELD=0x0058u, VRW_FIELD_BYTES=16u, VRW_AB_BYTES=0xc00u,
    VRW_START_MS=20000u, VRW_HOLD_MS=30000u, VRW_CHECK_MS=2000u, VRW_UNDO_TRIES=10u,
    VRW_ROOM=65536u, VRW_A_CRC=0x04fa93e9u,
    VRW_MAGIC=0x5756375au /* "Z7VW" */, VRW_VERSION=1u, VRW_LOG=24u
};
enum { VRW_WAIT=0u, VRW_HOLD=1u, VRW_UNDO=2u, VRW_FINAL=3u, VRW_DONE=4u };
/* Stop reasons (result.stop). */
enum { VRW_OK=1u, VRW_RAN=2u, VRW_NOT_NIKON_A=3u, VRW_DESC=4u, VRW_FIELD_BAD=5u, VRW_CREATE_FAILED=6u,
       VRW_NO_ROOM=7u, VRW_SURVEY_OFF=8u, VRW_NOOP_WRITE=9u, VRW_NOOP_CHECK=10u, VRW_TEST_WRITE=11u,
       VRW_TEST_CHECK=12u, VRW_HOLD_BAD=13u, VRW_UNDO_PENDING=14u, VRW_NO_BOOT=15u, VRW_GATED=16u };
/* Flags. */
enum { VRW_F_STARTED=1u<<0, VRW_F_NOOP_OK=1u<<1, VRW_F_TEST_SENT=1u<<2, VRW_F_TEST_OK=1u<<3,
       VRW_F_UNDO_OK=1u<<4, VRW_F_FINAL=1u<<5 };
/* Events in the log. */
enum { VRW_E_PRECHECK=1u, VRW_E_CREATE=2u, VRW_E_WRITE=3u, VRW_E_CHECK=4u, VRW_E_HOLD=5u,
       VRW_E_UNDO=6u, VRW_E_FINAL=7u, VRW_E_STOP=8u };

struct z7_vrw_entry { uint32_t ms, event, status, value; };
struct z7_vrw_result {
    uint32_t magic, version, state, stop;                       /* 0x00 */
    uint32_t flags, boot_ms, start_ms, test_ms;                 /* 0x10 */
    uint32_t undo_ms, done_ms, writes, write_errors;            /* 0x20 */
    uint32_t undo_tries, hold_checks, hold_bad, a_crc;          /* 0x30 */
    uint8_t before[16], after_noop[16], after_test[16], after_undo[16];  /* 0x40: 0x0058..0x0067 */
    uint8_t desc_write[12], desc_read[12];                      /* 0x80: descriptor +0xA8, +0xE4 */
    uint32_t log_count, last_status, saves, save_errors;        /* 0x98 */
    struct z7_vrw_entry log[VRW_LOG];                           /* 0xA8 */
    uint8_t pad[0x400u-0xa8u-VRW_LOG*16u];
};
_Static_assert(sizeof(struct z7_vrw_result)==0x400,"write-test result");
static _Alignas(64) struct z7_vrw_result z7_vrw_result;
static const char z7_vrw_path[]="A:\\Z7VRWR.DAT";
/* Nikon's bytes at 0x0058..0x0067 (block A ROM table, both surveys). */
static const uint8_t z7_vrw_expect[VRW_FIELD_BYTES]={
    0xc8,0x00,0x64,0x00,0x78,0x00,0x64,0x00,0xfc,0x08,0x64,0x00,0x60,0xf0,0xa2,0xfe};
static _Alignas(8) uint8_t z7_vrw_payload[8];
static uint8_t z7_vrw_field[VRW_FIELD_BYTES];       /* last good read of 0x0058..0x0067 */
static const uint8_t *z7_vrw_boot;                  /* the survey's boot dump, chip 0x0000.. */
static uint32_t z7_vrw_state, z7_vrw_hold_at, z7_vrw_check_at, z7_vrw_phase;

static void z7_vrw_log(uint32_t event, uint32_t status, uint32_t value)
{
    struct z7_vrw_result *r=&z7_vrw_result;
    uint32_t n=r->log_count;
    if (n<VRW_LOG) { r->log[n].ms=z7_pn_now(); r->log[n].event=event; r->log[n].status=status; r->log[n].value=value; }
    r->log_count=n+1;
}
static uint32_t z7_vrw_crc(const uint8_t *p, uint32_t n)
{
    uint32_t c=0xffffffffu;
    for (uint32_t i=0;i<n;++i) {
        c^=p[i];
        for (uint32_t k=0;k<8u;++k) c=c>>1 ^ (0xedb88320u & (0u-(c&1u)));
    }
    return ~c;
}
static void z7_vrw_copy(uint8_t *d, const uint8_t *s, uint32_t n) { for (uint32_t i=0;i<n;++i) d[i]=s[i]; }
static uint32_t z7_vrw_same(const uint8_t *a, const uint8_t *b, uint32_t n)
{
    uint32_t d=0;
    for (uint32_t i=0;i<n;++i) d|=a[i]^b[i];
    return !d;
}
/* The survey's boot dump: a complete full record with reason boot. */
static const uint8_t *z7_vrw_find_boot(void)
{
    uint32_t off=0, end=VRS_H.data_used;
    while (off+sizeof(struct z7_vrs_record)<=end) {
        const struct z7_vrs_record *e=(const struct z7_vrs_record *)(const void *)(z7_vrs_file.data+off);
        if (e->magic!=VRS_RECORD_MAGIC) return 0;
        if (e->reason==VRS_BOOT && e->set==VRS_SET_FULL && !e->status && e->valid==VRS_FULL_BYTES)
            return (const uint8_t *)(e+1);
        off+=sizeof(*e)+e->bytes;
    }
    return 0;
}
static uint32_t z7_vrw_save(void)
{
    struct z7_vrw_result *r=&z7_vrw_result;
    uint32_t bytes=sizeof(*r), actual=0;
    VRS_F(VRS_CLEAN,void,const void *,uint32_t)(r,bytes);
    uint32_t fd=VRS_F(VRS_CREATE,uint32_t,const char *,uint32_t)(z7_vrw_path,0), s=fd;
    if ((int32_t)fd>=0) {
        s=VRS_F(VRS_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,r,bytes,&actual);
        uint32_t closed=VRS_F(VRS_CLOSE,uint32_t,uint32_t)(fd);
        if (!s && (closed || actual!=bytes)) s=1;
    }
    if (s) ++r->save_errors; else ++r->saves;
    return s;
}
/* One F041 write of VRW_LEN bytes at VRW_ADDR; value 100 or 50 only. The
 * payload's other 6 bytes are the chip's current 0x0060..0x0065, so even an
 * 8-byte frame could change nothing else. Waits for Nikon's completion. */
static uint32_t z7_vrw_write(uint32_t value)
{
    if (value!=VRW_KEEP && value!=VRW_TEST) return VRS_RANGE;
    if (z7_vrs_off) return VRS_TIMEOUT;
    uint32_t t0=z7_pn_now();
    while (!z7_vrs_idle()) {
        if (z7_pn_now()-t0>=VRS_IDLE_WAIT_MS) { ++VRS_H.not_idle; return VRS_NOT_IDLE; }
        z7_vrs_sleep(2);
    }
    z7_vrw_payload[0]=(uint8_t)value; z7_vrw_payload[1]=(uint8_t)(value>>8);
    for (uint32_t i=2;i<8u;++i) z7_vrw_payload[i]=z7_vrw_field[VRW_ADDR-VRW_FIELD+i];
    uint32_t *q=(uint32_t *)&z7_vrs_request;
    for (uint32_t i=0;i<sizeof(z7_vrs_request)/4u;++i) q[i]=0;
    z7_vrs_request.opcode=VRW_OPCODE; z7_vrs_request.address=VRW_ADDR;
    z7_vrs_request.length=VRW_LEN; z7_vrs_request.payload=z7_vrw_payload;
    __atomic_store_n(&z7_vrs_reply,VRS_WAITING,__ATOMIC_RELEASE);
    __atomic_store_n(&z7_vrs_waiting,1u,__ATOMIC_RELEASE);
    ++VRS_H.sends; ++z7_vrw_result.writes;
    uint32_t start=z7_pn_now();
    if (!VRS_F(VRS_SEND,uint32_t,const struct z7_vrs_request *,void (*)(uint32_t,const uint8_t *))
            (&z7_vrs_request,z7_vrs_complete)) {
        __atomic_store_n(&z7_vrs_waiting,0u,__ATOMIC_RELEASE);
        ++VRS_H.refused; return VRS_REFUSED;
    }
    for (;;) {
        uint32_t s=__atomic_load_n(&z7_vrs_reply,__ATOMIC_ACQUIRE), ms=z7_pn_now()-start;
        if (s!=VRS_WAITING) {
            __atomic_store_n(&z7_vrs_waiting,0u,__ATOMIC_RELEASE);
            ++VRS_H.completions;
            if (s) { ++VRS_H.errors; ++z7_vrw_result.write_errors; }
            return s;
        }
        if (ms>=VRS_READ_TIMEOUT_MS) {
            __atomic_store_n(&z7_vrs_waiting,0u,__ATOMIC_RELEASE);
            ++VRS_H.timeouts;
            if (!VRS_X.stop_ms) {
                VRS_X.stop_ms=z7_pn_now(); VRS_X.stop_state=z7_vrs_state();
                VRS_X.stop_busy=VRS_W(VRS_BUSY); VRS_X.stop_slot=VRS_W(VRS_SLOT);
            }
            z7_vrs_off=1; VRS_H.flags|=VRS_STOPPED; VRS_H.stop_reason=VRS_STOP_TIMEOUTS; z7_vrs_dirty=1;
            return VRS_TIMEOUT;
        }
        z7_vrs_sleep(1);
    }
}
/* One recorded dump of the write-test set; returns its data or 0 (status in *s). */
static const uint8_t *z7_vrw_dump(uint32_t set, uint32_t *s)
{
    uint32_t used=VRS_H.data_used, want=set==VRS_SET_AB ? VRW_AB_BYTES : VRW_FIELD_BYTES;
    *s=z7_vrs_dump(VRS_WRITE_TEST,set,z7_vrw_phase,0);
    ++z7_vrw_phase;
    if (*s || VRS_H.data_used==used) { if (!*s) *s=VRS_NO_ROOM; return 0; }
    const struct z7_vrs_record *e=(const struct z7_vrs_record *)(const void *)(z7_vrs_file.data+used);
    if (e->valid!=want) { *s=VRS_RANGE; return 0; }
    return (const uint8_t *)(e+1);
}
/* A then B, against the boot dump; with test, 0x005E must hold 50 (0x005F unchanged). */
static uint32_t z7_vrw_ab_ok(const uint8_t *ab, uint32_t test)
{
    const uint8_t *a=z7_vrw_boot;
    for (uint32_t i=0;i<0xb00u;++i) {
        uint32_t want=a[i];
        if (test && i==VRW_ADDR) want=VRW_TEST;
        if (ab[i]!=want) return 0;
    }
    return z7_vrw_same(ab+0xb00u,a+0x2000u,0x100u);
}
static uint32_t z7_vrw_field_ok(const uint8_t *f, uint32_t test)
{
    for (uint32_t i=0;i<VRW_FIELD_BYTES;++i) {
        uint32_t want=z7_vrw_expect[i];
        if (test && i==VRW_ADDR-VRW_FIELD) want=VRW_TEST;
        if (f[i]!=want) return 0;
    }
    return 1;
}
static void z7_vrw_stop(uint32_t why)
{
    struct z7_vrw_result *r=&z7_vrw_result;
    r->stop=why; r->state=z7_vrw_state=VRW_DONE; r->done_ms=z7_pn_now();
    z7_vrw_log(VRW_E_STOP,why,r->flags);
    if (r->flags&VRW_F_STARTED) z7_vrw_save();
}
/* Steps 1 and 2 in one worker tick; 50 is sent only after the no-op passed. */
static void z7_vrw_begin(uint32_t now)
{
    struct z7_vrw_result *r=&z7_vrw_result;
    uint32_t s;
    const uint8_t *f=z7_vrw_dump(VRS_SET_FIELD,&s);
    z7_vrw_log(VRW_E_PRECHECK,s,f ? f[VRW_ADDR-VRW_FIELD] : 0u);
    if (!f) { z7_vrw_stop(s&VRS_GATED ? VRW_GATED : VRW_FIELD_BAD); return; }
    z7_vrw_copy(r->before,f,VRW_FIELD_BYTES);
    if (!z7_vrw_field_ok(f,0)) { z7_vrw_stop(VRW_FIELD_BAD); return; }
    z7_vrw_copy(z7_vrw_field,f,VRW_FIELD_BYTES);
    r->flags|=VRW_F_STARTED; r->start_ms=now;
    s=z7_vrw_save(); z7_vrw_log(VRW_E_CREATE,s,0);
    if (s) { r->flags&=~VRW_F_STARTED; z7_vrw_stop(VRW_CREATE_FAILED); return; }
    s=z7_vrw_write(VRW_KEEP); r->last_status=s; z7_vrw_log(VRW_E_WRITE,s,VRW_KEEP);
    if (s) { z7_vrw_stop(VRW_NOOP_WRITE); return; }
    const uint8_t *ab=z7_vrw_dump(VRS_SET_AB,&s);
    z7_vrw_log(VRW_E_CHECK,s,ab ? ab[VRW_ADDR] : 0u);
    if (ab) z7_vrw_copy(r->after_noop,ab+VRW_FIELD,VRW_FIELD_BYTES);
    if (!ab || !z7_vrw_ab_ok(ab,0)) { z7_vrw_stop(s&VRS_GATED ? VRW_GATED : VRW_NOOP_CHECK); return; }
    r->flags|=VRW_F_NOOP_OK;
    z7_vrw_copy(z7_vrw_field,ab+VRW_FIELD,VRW_FIELD_BYTES);
    r->flags|=VRW_F_TEST_SENT; r->test_ms=z7_pn_now();
    s=z7_vrw_write(VRW_TEST); r->last_status=s; z7_vrw_log(VRW_E_WRITE,s,VRW_TEST);
    if (s) { r->stop=VRW_TEST_WRITE; r->state=z7_vrw_state=VRW_UNDO; return; }
    ab=z7_vrw_dump(VRS_SET_AB,&s);
    z7_vrw_log(VRW_E_CHECK,s,ab ? ab[VRW_ADDR] : 0u);
    if (ab) z7_vrw_copy(r->after_test,ab+VRW_FIELD,VRW_FIELD_BYTES);
    if (!ab || !z7_vrw_ab_ok(ab,1)) { r->stop=VRW_TEST_CHECK; r->state=z7_vrw_state=VRW_UNDO; return; }
    r->flags|=VRW_F_TEST_OK;
    z7_vrw_hold_at=z7_vrw_check_at=z7_pn_now(); r->state=z7_vrw_state=VRW_HOLD;
}
/* Returns 1 while the write test owns the worker tick (the survey waits). */
__attribute__((noinline,used)) static uint32_t z7_vrw_step(uint32_t now)
{
    struct z7_vrw_result *r=&z7_vrw_result;
    if (z7_vrw_state==VRW_DONE) return 0;
    if (z7_vrs_off) {                            /* survey stopped: no more requests */
        if (z7_vrw_state!=VRW_WAIT) z7_vrw_stop(r->flags&VRW_F_TEST_SENT && !(r->flags&VRW_F_UNDO_OK) ?
                                               VRW_UNDO_PENDING : VRW_SURVEY_OFF);
        else { r->state=z7_vrw_state=VRW_DONE; r->stop=VRW_SURVEY_OFF; }
        return 0;
    }
    if (z7_vrw_state==VRW_WAIT) {
        if (!r->magic) {
            r->magic=VRW_MAGIC; r->version=VRW_VERSION; r->boot_ms=VRS_H.boot_ms;
            for (uint32_t i=0;i<12u;++i) {
                r->desc_write[i]=VRS_B(VRS_DESC+0xa8u+i); r->desc_read[i]=VRS_B(VRS_DESC+0xe4u+i);
            }
        }
        if (now-VRS_H.boot_ms<VRW_START_MS) return 0;
        if (!z7_vrw_boot) {
            z7_vrw_boot=z7_vrw_find_boot();
            if (!z7_vrw_boot) {
                if (!z7_vrs_boot_pending) { r->state=z7_vrw_state=VRW_DONE; r->stop=VRW_NO_BOOT; }
                return 0;
            }
            r->a_crc=z7_vrw_crc(z7_vrw_boot,0xb00u);
            if (r->a_crc!=VRW_A_CRC || z7_vrw_boot[0x01c8u]!=1u) {
                r->state=z7_vrw_state=VRW_DONE; r->stop=VRW_NOT_NIKON_A; return 0;
            }
            /* Nikon's F041 entry must send F1 sub 0 (RAM), F040 must send F2 sub 0. */
            if (VRS_B(VRS_DESC+0xaau)!=0xf1u || VRS_B(VRS_DESC+0xabu)!=0u || VRS_B(VRS_DESC+0xa9u)!=0xf1u ||
                VRS_B(VRS_DESC+0xe6u)!=0xf2u || VRS_B(VRS_DESC+0xe7u)!=0u) {
                r->state=z7_vrw_state=VRW_DONE; r->stop=VRW_DESC; return 0;
            }
            if (VRS_DATA-VRS_H.data_used<VRW_ROOM) { r->state=z7_vrw_state=VRW_DONE; r->stop=VRW_NO_ROOM; return 0; }
            uint32_t fd=VRS_F(VRS_OPEN,uint32_t,const char *,uint32_t,uint32_t)(z7_vrw_path,0,0);
            if ((int32_t)fd>=0) {                /* ran before on this card: never again */
                VRS_F(VRS_CLOSE,uint32_t,uint32_t)(fd);
                r->state=z7_vrw_state=VRW_DONE; r->stop=VRW_RAN; return 0;
            }
        }
        if (VRS_W(VRS_HALF) || z7_vrs_read_gates(0) || !z7_vrs_idle() || !z7_vrs_quiet(now)) return 0;
        z7_vrw_begin(now);
        return 1;
    }
    if (z7_vrw_state==VRW_HOLD) {
        if (now-z7_vrw_hold_at>=VRW_HOLD_MS) { r->state=z7_vrw_state=VRW_UNDO; return 1; }
        if (now-z7_vrw_check_at<VRW_CHECK_MS || z7_vrs_read_gates(0) || !z7_vrs_idle()) return 1;
        z7_vrw_check_at=now;
        uint32_t s;
        const uint8_t *f=z7_vrw_dump(VRS_SET_FIELD,&s);
        if (!f) return 1;                        /* gated or busy: try at the next check */
        ++r->hold_checks;
        if (!z7_vrw_field_ok(f,1)) {
            ++r->hold_bad; z7_vrw_log(VRW_E_HOLD,f[VRW_ADDR-VRW_FIELD],f[VRW_ADDR-VRW_FIELD+1]);
            r->stop=VRW_HOLD_BAD; r->state=z7_vrw_state=VRW_UNDO;
        } else z7_vrw_copy(z7_vrw_field,f,VRW_FIELD_BYTES);
        return 1;
    }
    if (z7_vrw_state==VRW_UNDO) {
        if (z7_vrs_read_gates(0) || !z7_vrs_idle()) return 1;
        if (r->undo_tries>=VRW_UNDO_TRIES) { z7_vrw_stop(VRW_UNDO_PENDING); return 1; }
        ++r->undo_tries;
        uint32_t s=z7_vrw_write(VRW_KEEP);
        r->last_status=s; z7_vrw_log(VRW_E_UNDO,s,VRW_KEEP);
        if (s) return 1;                         /* a timeout set z7_vrs_off: stop on the next tick */
        const uint8_t *ab=z7_vrw_dump(VRS_SET_AB,&s);
        z7_vrw_log(VRW_E_CHECK,s,ab ? ab[VRW_ADDR] : 0u);
        if (ab) z7_vrw_copy(r->after_undo,ab+VRW_FIELD,VRW_FIELD_BYTES);
        if (!ab || !z7_vrw_ab_ok(ab,0)) return 1;   /* write 100 again on a later tick */
        r->flags|=VRW_F_UNDO_OK; r->undo_ms=z7_pn_now();
        r->state=z7_vrw_state=VRW_FINAL;
        return 1;
    }
    /* VRW_FINAL: one full dump for the record, then the result file. */
    if (z7_vrs_read_gates(0) || !z7_vrs_idle()) return 1;
    uint32_t s=z7_vrs_dump(VRS_WRITE_TEST,VRS_SET_FULL,z7_vrw_phase++,0);
    z7_vrw_log(VRW_E_FINAL,s,0);
    if (z7_vrs_retry(s)) return 1;
    if (!s) r->flags|=VRW_F_FINAL;
    z7_vrw_stop(r->stop ? r->stop : VRW_OK);
    return 1;
}
#endif
