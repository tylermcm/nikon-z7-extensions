/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 real trap.
 * Native input-task separation follows JKWTCN's MIT trap_focus.h design idea.
 * Z7 bindings only. No capture SDK entry, setting writes or owned half edges.
 */
#ifndef Z7_TRAP_FIRE_H
#define Z7_TRAP_FIRE_H
enum { TF_HOLD_MS=200u,TF_WATCHDOG_MS=1500u,TF_FRESH_MS=66u,TF_RECORDS=128u };
/* Nikon's release API 0x101ECFB0 refuses while any of these conditions is
 * set (0x100600C4 with 0x11, 8, 9 and 10: results 0xF, 0x19, 0xB, 0x11).
 * Their names are not proved; the trap refuses on the same set. */
enum { TF_CONDITION_SET=0xa18b8998u,TF_BUSY_CONDITIONS=(1u<<8)|(1u<<9)|(1u<<10)|(1u<<17) };
/* Shooting display shutter field (0xA201D4D0+0x1C): 0 Time, 1 Bulb. */
enum { TF_SHUTTER_FIELD=0xa201d4ecu };
enum { TF_OK=0u,TF_REF_STALE=1u,TF_REF_OFF=2u,TF_REF_GATE=3u,TF_REF_BINDING=4u };
enum { TF_UP_NONE=0u,TF_UP_STILL=1u,TF_UP_TIMER=2u,TF_UP_HALF=3u,
       TF_UP_WATCHDOG=4u,TF_UP_PHYSICAL=5u,TF_UP_DISABLED=6u };
enum { TF_FOCUS,TF_HALF,TF_FULL,TF_AFON,TF_INHIBIT,TF_MOVIE,TF_MENU,TF_PLAY,
       TF_OWN_MENU,TF_CAPTURE,TF_SLOT,TF_PIXEL,TF_RELEASE_CONT,TF_SELF_TIMER,
       TF_BODY,TF_AF_MASK,TF_NATIVE_A,TF_NATIVE_B,TF_CONDITIONS,TF_PROPS,
       TF_SHUTTER,TF_NGATES };
struct tf_record {
    uint32_t seq,epoch,report_ms,af_seq,service_ms,result,down_ms,up_ms,up_reason,
        acceptance_ms,inhibit_down,inhibit_up,still_key,gates[TF_NGATES];
};
/* v4 diagnostics, after the records. Each count or time has one writer task;
 * the worker copies them outside the record bracket. stage is the input task's
 * last step: 1 report taken, 2 gates read, 3 calling Nikon's full-down, 4 it
 * returned, 5 hold timer set, 6 calling Nikon's full-up, 7 it returned. The
 * last twelve words are sampled when the file is packed. */
enum { TF_STAGE_MAIL=1u,TF_STAGE_GATES=2u,TF_STAGE_DOWN=3u,TF_STAGE_DOWN_BACK=4u,
       TF_STAGE_HOLD=5u,TF_STAGE_UP=6u,TF_STAGE_UP_BACK=7u };
struct tf_diag {
    uint32_t stage,stage_ms,input_calls,input_ms,worker_ticks,worker_ms,af_focus,af_skip,
        published,alarm_calls,timer_calls,arms,arm_why,save_why,pack_refused,forced,
        down_calls,down_returns,up_calls,up_returns,
        armed,pending,input_flag,forward,capture,half,full,inhibit,now_ms,slot1,slot2,latched;
};
struct tf_trailer {
    uint32_t magic,version,bytes,record_bytes,count,stored,enabled,epoch,
        owe_up,physical_owner,bindings,properties,conditions_bound,hold_ms,watchdog_ms,ready_parts;
    struct tf_record records[TF_RECORDS];
    struct tf_diag diag;
};
#define TF_D z7_tf_log.diag
static struct tf_trailer z7_tf_log;
static struct {struct tl_file legacy;struct tf_trailer fire;} z7_tf_file;
static uint32_t z7_tf_alarm[5];
static volatile uint32_t z7_tf_conditions_bound;
static volatile uint32_t z7_tf_ready,z7_tf_properties,z7_tf_epoch,z7_tf_armed,
    z7_tf_latched,z7_tf_pending,z7_tf_mail_epoch,z7_tf_mail_ms,z7_tf_mail_seq,
    z7_tf_owe_up,z7_tf_down_ms,z7_tf_alarm_due,z7_tf_watchdog,z7_tf_physical,
    z7_tf_still_ms,z7_tf_still_key,z7_tf_still_pending,z7_tf_version,z7_tf_last_ms,
    z7_tf_observe_epoch,z7_tf_observed,z7_tf_released,z7_tf_still_epoch,z7_tf_physical_up,z7_tf_cleanup_now;
static uint32_t z7_tf_alarm_ready,z7_tf_written,z7_tf_snapshot_version,z7_tf_current,
    z7_tf_have_current,z7_tf_seen_generation,z7_tf_retry,z7_tf_forcing,z7_tf_stage_written,
    z7_tf_snapshot_stage;
/* Set once on the worker when Nikon's condition-set bitmap pointer is RAM.
 * Input then reads its first word without Nikon's lock: one aligned load. */
static uint32_t z7_tf_conditions(void)
{
    uint32_t bitmap=TL_W(TF_CONDITION_SET+4u);
    if (!z7_tf_conditions_bound || bitmap<0xa0000000u || bitmap>0xaffffffcu || (bitmap&3u))
        return 0xffffffffu;
    return TL_W(bitmap);
}
static uint32_t z7_tf_busy(void) { return z7_td_enabled || z7_tf_owe_up || z7_tf_physical; }
static void z7_tf_wake(void)
{
    /* Bit 14 runs slot 14 natively, without a null check: Nikon's queue drain. */
    if (TL_W(PN_INPUT_CALLBACKS+56u)==0x1005f78du)
        VM_F(0x1017088du,void,uint32_t,uint32_t)(0xa238c188u,0x4000u);
}
__attribute__((noinline,used)) static void z7_tf_alarm_callback(void *unused)
{
    (void)unused;++TF_D.alarm_calls;
    __atomic_store_n(&z7_tf_alarm_due,1u,__ATOMIC_RELEASE);z7_tf_wake();
}
/* Nikon's button handler 0x10060A38 is the only writer of input slots 0..3.
 * Through 0x1005F83C it stores one fixed handler per slot when that edge first
 * happens after power-on; until then the slot is 0. The native dispatcher
 * calls a slot without a null check and never clears it. */
static uint32_t z7_tf_slot_ok(uint32_t slot,uint32_t fn)
{
    uint32_t v=TL_W(PN_INPUT_CALLBACKS+slot*4u);
    return v==0u || v==fn;
}
/* Store the handler exactly as 0x1005F83C does, then dispatch on input. */
static void z7_tf_native(uint32_t slot,uint32_t fn)
{
    TL_W(PN_INPUT_CALLBACKS+slot*4u)=fn;TL_BARRIER();
    VM_F(PN_INPUT_NATIVE,void,uint32_t)(1u<<slot);
}
/* Bit 0 alarm, 1 properties, 2 conditions, 3..10 bindings, 16..31 alarm id. */
static uint32_t z7_tf_parts(void)
{
    return z7_tf_alarm_ready | z7_tf_properties<<1 | z7_tf_conditions_bound<<2 |
        (z7_tl_guard!=0u)<<3 |
        (TL_W(TL_SLOT)==((uint32_t)(uintptr_t)z7_tl_af|1u))<<4 |
        (TL_W(PN_INPUT_SLOT)==((uint32_t)(uintptr_t)z7_pn_input_dispatch|1u))<<5 |
        z7_tf_slot_ok(0u,0x10062a53u)<<6 | z7_tf_slot_ok(1u,PN_FULL_DOWN)<<7 |
        z7_tf_slot_ok(2u,PN_FULL_UP)<<8 | z7_tf_slot_ok(3u,0x100609d9u)<<9 |
        (TL_W(PN_INPUT_CALLBACKS+56u)==0x1005f78du)<<10 | (z7_tf_alarm[0]&0xffffu)<<16;
}
static uint32_t z7_tf_bindings(void) { return (z7_tf_parts()&0x7f8u)==0x7f8u; }
static struct tf_record *z7_tf_record(void) { return &z7_tf_log.records[z7_tf_current]; }
static void z7_tf_begin(void) { ++z7_tf_version;TL_BARRIER(); }
static void z7_tf_end(void) { z7_tf_last_ms=z7_pn_now();TL_BARRIER();++z7_tf_version; }
static void z7_tf_stage(uint32_t stage) { TF_D.stage_ms=z7_pn_now();TF_D.stage=stage;TL_BARRIER(); }
static void z7_tf_timer(uint32_t ms)
{
    if (z7_tf_alarm_ready) { ++TF_D.timer_calls;VM_F(0x101c344du,void,uint32_t *,uint32_t)(z7_tf_alarm,ms); }
}
__attribute__((noinline,used)) static void z7_tf_up(uint32_t reason)
{
    if (!z7_tf_owe_up) return;
    z7_tf_cleanup_now=1;
    uint32_t inhibit=TL_W(0xa238c238u);
    z7_tf_begin();z7_tf_record()->inhibit_up=inhibit;z7_tf_record()->up_reason=reason;z7_tf_end();
    /* An inhibited native edge is dropped. Keep the debt and retry on input.
     * A foreign up callback also blocks cleanup rather than calling it.
     * Nikon runs outside the record bracket: a call that never returns
     * leaves stage 6 and the log still saves.
     */
    if (!z7_tf_slot_ok(2u,PN_FULL_UP)) { z7_tf_timer(20u);return; }
    z7_tf_stage(TF_STAGE_UP);++TF_D.up_calls;
    z7_tf_native(2u,PN_FULL_UP);
    ++TF_D.up_returns;z7_tf_stage(TF_STAGE_UP_BACK);
    if (!inhibit && !TL_W(0xa238c238u)) {
        z7_tf_begin();z7_tf_record()->up_ms=z7_pn_now();z7_tf_end();
        z7_tf_cleanup_now=0;
        __atomic_store_n(&z7_tf_owe_up,0u,__ATOMIC_RELEASE);
    }
    if (z7_tf_owe_up) z7_tf_timer(20u);
    else VM_F(0x101c345du,void,uint32_t *)(z7_tf_alarm);
}
/* Single input-task owner of epochs, attempts, down/up and log records. */
__attribute__((noinline,used)) static uint32_t z7_tf_edge(uint32_t slot)
{
    if (slot==3u) {
        __atomic_store_n(&z7_tf_armed,0u,__ATOMIC_RELEASE);
        z7_tf_released=1;
        z7_tf_up(TF_UP_HALF);
    } else if (slot==0u) {
        ++z7_tf_epoch;z7_tf_latched=0;z7_tf_pending=0;
        z7_tf_seen_generation=z7_td_generation;
        uint32_t released=__atomic_exchange_n(&z7_tf_released,0u,__ATOMIC_ACQ_REL);
        /* Why this half-press did not arm: 1 no half release since the last
         * one, 2 a14 OFF, 4 not ready, 8 owes a full-up, 16 physical press. */
        uint32_t why=(uint32_t)(!released) | (uint32_t)(!z7_td_enabled)<<1 |
            (uint32_t)(!z7_tf_ready)<<2 | (uint32_t)(z7_tf_owe_up!=0u)<<3 |
            (uint32_t)(z7_tf_physical!=0u)<<4;
        TF_D.arm_why=why;if (!why) ++TF_D.arms;
        __atomic_store_n(&z7_tf_armed,!why,__ATOMIC_RELEASE);
    } else if (slot==1u && (z7_tf_owe_up || z7_tf_physical)) {
        if (z7_tf_owe_up) {
            z7_tf_begin();z7_tf_record()->up_reason=TF_UP_PHYSICAL;
            z7_tf_physical=1;__atomic_store_n(&z7_tf_owe_up,0u,__ATOMIC_RELEASE);z7_tf_end();
            VM_F(0x101c345du,void,uint32_t *)(z7_tf_alarm);
        }
        return 1u; /* Nikon has our down already. The real up is forwarded. */
    } else if (slot==2u && z7_tf_physical) {
        z7_tf_physical_up=1; /* Finish only after the unchanged native edge. */
        z7_tf_begin();z7_tf_record()->inhibit_up=TL_W(0xa238c238u);z7_tf_end();
    }
    return 0;
}
/* AF task: existing Nikon call/log precede this bounded mailbox publication. */
__attribute__((noinline,used)) static void z7_tf_af(uint32_t event,const uint8_t *report)
{
    uint32_t p=(uint32_t)(uintptr_t)report;
    uint32_t epoch=__atomic_load_n(&z7_tf_epoch,__ATOMIC_ACQUIRE);
    if (event!=0x04260011u || p<0xa0000000u || p>0xafffff44u || report[0]!=2u) return;
    /* Why this in-focus report was not used: 1 not armed, 2 a14 OFF,
     * 4 settings changed, 8 no half-press yet, 16 this half-press already used. */
    uint32_t why=(uint32_t)(!__atomic_load_n(&z7_tf_armed,__ATOMIC_ACQUIRE)) |
        (uint32_t)(!z7_td_enabled)<<1 | (uint32_t)(z7_tf_seen_generation!=z7_td_generation)<<2 |
        (uint32_t)(!epoch)<<3 | (uint32_t)(__atomic_load_n(&z7_tf_latched,__ATOMIC_ACQUIRE)==epoch)<<4;
    ++TF_D.af_focus;TF_D.af_skip=why;
    if (why) return;
    /* The AF service is the single producer. Plain atomic publication avoids
     * an exclusive-store retry loop on that service task. Input only resets
     * the latch while starting a different epoch. */
    __atomic_store_n(&z7_tf_latched,epoch,__ATOMIC_RELEASE);
    z7_tf_mail_epoch=epoch;z7_tf_mail_ms=z7_tl_stream[0].last_ms;
    z7_tf_mail_seq=z7_tl_stream[0].count-1u;++TF_D.published;
    __atomic_store_n(&z7_tf_pending,1u,__ATOMIC_RELEASE);z7_tf_wake();
}
__attribute__((noinline,used)) static void z7_tf_still(uint32_t key)
{
    uint32_t epoch=__atomic_load_n(&z7_tf_observe_epoch,__ATOMIC_ACQUIRE);
    if (!epoch ||
        __atomic_exchange_n(&z7_tf_observed,1u,__ATOMIC_ACQ_REL)) return;
    z7_tf_still_ms=z7_pn_now();z7_tf_still_key=key;z7_tf_still_epoch=epoch;
    __atomic_store_n(&z7_tf_still_pending,1u,__ATOMIC_RELEASE);z7_tf_wake();
}
/* Single frame: Nikon's release-mode list (0x103DD6D6) writes 0x208 = 0 for
 * single frame and 0x208 = 1 for continuous, with 0x209 picking the continuous
 * speed (kept after leaving), and 0x007 = 1 for the self-timer. Builds up to
 * 4fb6f5b0 read 0x209 and 0x008; 0x008 is a copy of 0x203 (exposure
 * compensation, 1/6 EV) and read 6 on the camera, refusing every press. */
__attribute__((noinline,used)) static uint32_t z7_tf_gates(uint32_t *g)
{
    g[TF_FOCUS]=TL_W(0xa24e33f4u);g[TF_HALF]=TL_W(0xa18b89e0u);
    g[TF_FULL]=TL_W(0xa18b89e4u);g[TF_AFON]=TL_W(0xa18b89e8u);
    g[TF_INHIBIT]=TL_W(0xa238c238u);g[TF_MOVIE]=TL_B(0xa201d510u);
    uint32_t menu=VM_F(0x1048b0e5u,uint32_t,void)();
    uint32_t play=VM_F(0x105006e5u,uint32_t,void)();
    /* Native state getter is one byte load, not a property or task call. */
    g[TF_MENU]=menu==0xa182ecb8u ? VM_F(0x10465021u,uint32_t,uint32_t)(menu) : 0xffffffffu;
    g[TF_PLAY]=play==0xa183dd90u ? VM_F(0x10465021u,uint32_t,uint32_t)(play) : 0xffffffffu;
    g[TF_OWN_MENU]=sm_menu_visible();g[TF_CAPTURE]=TL_B(0xa18b83c0u);
    g[TF_SLOT]=TL_W(0xa238bb28u);
    g[TF_PIXEL]=z7_pn_mode|z7_pm_running|z7_pm_requested|z7_pn_job_active|
        z7_pn_full_pending|z7_pn_full_owned|z7_pn_exposure_owned;
    g[TF_RELEASE_CONT]=TL_W(0xa24e2e20u);g[TF_SELF_TIMER]=TL_W(0xa24e1b80u);
    g[TF_BODY]=TL_W(0xa238c22cu);g[TF_AF_MASK]=TL_W(0xa238c284u);
    g[TF_NATIVE_A]=TL_W(0xa238b7c0u)|TL_B(0xa238b7c5u);
    g[TF_NATIVE_B]=TL_W(0xa238b878u)|TL_B(0xa238b87du);
    g[TF_CONDITIONS]=z7_tf_conditions();g[TF_PROPS]=z7_tf_properties;
    g[TF_SHUTTER]=TL_W(TF_SHUTTER_FIELD);
    return g[TF_FOCUS] || !g[TF_HALF] || g[TF_FULL] || g[TF_INHIBIT] || g[TF_MOVIE] ||
        g[TF_MENU]!=4u || g[TF_PLAY]!=4u || g[TF_OWN_MENU] || g[TF_CAPTURE] ||
        g[TF_SLOT] || g[TF_PIXEL] || g[TF_RELEASE_CONT] || g[TF_SELF_TIMER] ||
        g[TF_BODY]!=1u || (g[TF_AF_MASK]&~4u) || g[TF_NATIVE_A] || g[TF_NATIVE_B] ||
        (g[TF_CONDITIONS]&TF_BUSY_CONDITIONS) || !g[TF_PROPS] || g[TF_SHUTTER]<=1u;
}
__attribute__((noinline,used)) static void z7_tf_input(void)
{
    uint32_t bound=z7_tf_bindings(),now=z7_pn_now();
    ++TF_D.input_calls;TF_D.input_ms=now;
    if (z7_tf_physical_up) {
        z7_tf_physical_up=0;z7_tf_physical=0;z7_tf_begin();
        if (z7_tf_record()->inhibit_up || TL_W(0xa238c238u)) {
            z7_tf_owe_up=1;z7_tf_cleanup_now=1;z7_tf_timer(20u);
        } else z7_tf_record()->up_ms=now;
        z7_tf_end();
    }
    if (!bound) { z7_tf_ready=0;z7_td_enabled=0;z7_tf_armed=0; }
    if (__atomic_exchange_n(&z7_tf_still_pending,0u,__ATOMIC_ACQ_REL) && z7_tf_have_current &&
        z7_tf_record()->epoch==z7_tf_still_epoch) {
        z7_tf_begin();z7_tf_record()->acceptance_ms=z7_tf_still_ms;
        z7_tf_record()->still_key=z7_tf_still_key;z7_tf_end();
        /* Finalized-file notification is not a proved exposure acceptance
         * or a correlation with this down. It does not shorten the hold. */
    }
    if (z7_tf_owe_up) {
        uint32_t age=now-z7_tf_down_ms;
        uint32_t watchdog=__atomic_exchange_n(&z7_tf_watchdog,0u,__ATOMIC_ACQ_REL);
        uint32_t alarm=__atomic_exchange_n(&z7_tf_alarm_due,0u,__ATOMIC_ACQ_REL);
        /* A canceled alarm or old worker wake may arrive in a newer epoch.
         * Wakes do not carry ownership: the current down's deadline does. */
        uint32_t reason=!z7_td_enabled ? TF_UP_DISABLED :
            (alarm || watchdog) && z7_tf_cleanup_now ? z7_tf_record()->up_reason :
            watchdog && age>=TF_WATCHDOG_MS ? TF_UP_WATCHDOG :
            alarm && age>=TF_HOLD_MS ? TF_UP_TIMER : 0u;
        if (reason) z7_tf_up(reason);
        else if (alarm || watchdog) z7_tf_timer(age<TF_HOLD_MS ? TF_HOLD_MS-age : 20u);
    }
    if (!__atomic_exchange_n(&z7_tf_pending,0u,__ATOMIC_ACQ_REL)) return;
    if (z7_tf_owe_up || z7_tf_physical) return; /* Never replace the cleanup record. */
    __atomic_store_n(&z7_tf_observe_epoch,0u,__ATOMIC_RELEASE);
    z7_tf_armed=0; /* Every consumed mailbox spends its epoch, including refusal. */
    /* Gates and Nikon's calls run outside the record bracket: a call that
     * never returns leaves its stage set and the log still saves. */
    uint32_t g[TF_NGATES];z7_tf_stage(TF_STAGE_MAIL);
    uint32_t gate=z7_tf_gates(g);z7_tf_stage(TF_STAGE_GATES);
    z7_tf_begin();uint32_t n=z7_tf_log.count++;
    z7_tf_current=n<16u ? n : 16u+(n-16u)%112u;z7_tf_have_current=1;
    struct tf_record *r=z7_tf_record();
    for (uint32_t i=0;i<sizeof(*r)/4u;++i) ((uint32_t *)r)[i]=0;
    r->seq=n;r->epoch=z7_tf_mail_epoch;r->report_ms=z7_tf_mail_ms;
    r->af_seq=z7_tf_mail_seq;r->service_ms=now;
    for (uint32_t i=0;i<TF_NGATES;++i) r->gates[i]=g[i];
    r->result=!bound ? TF_REF_BINDING : !z7_td_enabled || z7_tf_seen_generation!=z7_td_generation ? TF_REF_OFF :
        r->epoch!=z7_tf_epoch || now-r->report_ms>TF_FRESH_MS ? TF_REF_STALE : gate ? TF_REF_GATE : TF_OK;
    uint32_t fire=r->result==TF_OK;
    if (fire) {
        r->inhibit_down=TL_W(0xa238c238u);r->down_ms=z7_tf_down_ms=now;
        z7_tf_alarm_due=z7_tf_watchdog=z7_tf_still_pending=z7_tf_cleanup_now=0;
        z7_tf_observed=0;__atomic_store_n(&z7_tf_observe_epoch,r->epoch,__ATOMIC_RELEASE);
        __atomic_store_n(&z7_tf_owe_up,1u,__ATOMIC_RELEASE);
    }
    z7_tf_end();
    if (!fire) return;
    z7_tf_stage(TF_STAGE_DOWN);++TF_D.down_calls;
    z7_tf_native(1u,PN_FULL_DOWN);
    ++TF_D.down_returns;z7_tf_stage(TF_STAGE_DOWN_BACK);
    z7_tf_timer(TF_HOLD_MS);z7_tf_stage(TF_STAGE_HOLD);
}
__attribute__((noinline,used)) static void z7_td_set(uint32_t enabled)
{
    if (enabled && (z7_pn_mode || z7_pm_running || z7_pm_requested ||
        z7_pn_job_active || z7_pn_full_pending || z7_pn_full_owned)) return;
    z7_tf_armed=0;z7_td_enabled=!!enabled;
    if (enabled && !TL_W(0xa18b89e0u)) z7_tf_released=1;
    __atomic_add_fetch(&z7_td_generation,1u,__ATOMIC_RELEASE);
    z7_tf_wake(); /* Off also wakes owed-up cleanup; never calls it on the UI task. */
}
__attribute__((noinline,used)) static void z7_td_worker(void)
{
    ++TF_D.worker_ticks;TF_D.worker_ms=z7_pn_now();
    if (!z7_tf_alarm_ready) {
        VM_F(0x101c3401u,void,uint32_t *,void (*)(void *),const char *)
            (z7_tf_alarm,z7_tf_alarm_callback,0);
        z7_tf_alarm_ready=(int32_t)z7_tf_alarm[0]>0;
    }
    if (!z7_tf_properties) {
        uint32_t a=VM_F(0x104065a5u,uint32_t,uint32_t)(0x208u);
        uint32_t b=VM_F(0x104065a5u,uint32_t,uint32_t)(0x007u);
        z7_tf_properties=(a==TL_W(0xa24e2e20u) && b==TL_W(0xa24e1b80u));
    }
    if (!z7_tf_conditions_bound) {
        uint32_t bitmap=TL_W(TF_CONDITION_SET+4u);
        z7_tf_conditions_bound=bitmap>=0xa0000000u && bitmap<=0xaffffffcu && !(bitmap&3u);
    }
    z7_tf_ready=z7_tf_alarm_ready && z7_tf_properties && z7_tf_conditions_bound && z7_tf_bindings();
    if (!z7_tf_ready) { z7_td_enabled=0;z7_tf_armed=0; }
    if (z7_tf_owe_up && z7_pn_now()-z7_tf_down_ms>=TF_WATCHDOG_MS) {
        __atomic_store_n(&z7_tf_watchdog,1u,__ATOMIC_RELEASE);z7_tf_wake();
    }
}
/* Save 3 s after a record or the input stage changed, or retry a refused pack. */
static uint32_t z7_tf_dirty(uint32_t now)
{
    return z7_tf_retry ||
        (z7_tf_version!=z7_tf_written && !(z7_tf_version&1u) && now-z7_tf_last_ms>=3000u) ||
        (TF_D.stage_ms!=z7_tf_stage_written && now-TF_D.stage_ms>=3000u);
}
/* Per logger stream on the worker; 1 stops this save pass. A stream that is
 * never quiet for 3 s still saves 20 s after the last attempt. save_why bits:
 * 0..2 stream mid-write, 3..5 stream busy, 6 pack refused. */
static uint32_t z7_tf_hold(uint32_t now,uint32_t i,uint32_t odd,uint32_t busy)
{
    if (!i) z7_tf_forcing=0;
    if (odd) { TF_D.save_why|=1u<<i;return 1; }
    if (!busy) return 0;
    TF_D.save_why|=8u<<i;
    if (now-z7_tl_save_ms<20000u) return 1;
    z7_tf_forcing=1;return 0;
}
static void z7_tf_saved(uint32_t error)
{
    if (!error) {
        z7_tf_written=z7_tf_snapshot_version;z7_tf_stage_written=z7_tf_snapshot_stage;
        z7_tf_retry=0;TF_D.save_why=0;if (z7_tf_forcing) ++TF_D.forced;
    }
    z7_tf_forcing=0;
}
static const void *z7_tf_refused(void) { ++TF_D.pack_refused;TF_D.save_why|=1u<<6;z7_tf_retry=1;return 0; }
__attribute__((noinline,used)) static const void *z7_td_pack(const struct tl_file *legacy,uint32_t *bytes)
{
    uint32_t v=__atomic_load_n(&z7_tf_version,__ATOMIC_ACQUIRE);
    if (v&1u) return z7_tf_refused();
    volatile const uint32_t *s=(const void *)legacy;uint32_t *d=(void *)&z7_tf_file.legacy;
    for (uint32_t i=0;i<sizeof(*legacy)/4u;++i) d[i]=s[i];
    s=(const void *)&z7_tf_log;d=(void *)&z7_tf_file.fire;
    for (uint32_t i=0;i<sizeof(z7_tf_log)/4u;++i) d[i]=s[i];
    if (v!=__atomic_load_n(&z7_tf_version,__ATOMIC_ACQUIRE)) return z7_tf_refused();
    struct tf_trailer *h=&z7_tf_file.fire;
    h->magic=0x4654375au;h->version=5;h->bytes=sizeof(*h);h->record_bytes=sizeof(struct tf_record);
    h->stored=h->count<TF_RECORDS ? h->count : TF_RECORDS;h->enabled=z7_td_enabled;h->epoch=z7_tf_epoch;
    h->owe_up=z7_tf_owe_up;h->physical_owner=z7_tf_physical;h->bindings=z7_tf_ready;
    h->properties=z7_tf_properties;h->conditions_bound=z7_tf_conditions_bound;
    h->hold_ms=TF_HOLD_MS;h->watchdog_ms=TF_WATCHDOG_MS;h->ready_parts=z7_tf_parts();
    struct tf_diag *x=&h->diag;
    x->armed=z7_tf_armed;x->pending=z7_tf_pending;x->input_flag=TL_W(0xa18b8960u);
    x->forward=TL_W(0xa18b8574u);x->capture=TL_B(0xa18b83c0u);x->half=TL_W(0xa18b89e0u);
    x->full=TL_W(0xa18b89e4u);x->inhibit=TL_W(0xa238c238u);x->now_ms=z7_pn_now();
    x->slot1=TL_W(PN_INPUT_CALLBACKS+4u);x->slot2=TL_W(PN_INPUT_CALLBACKS+8u);x->latched=z7_tf_latched;
    z7_tf_snapshot_version=v;z7_tf_snapshot_stage=x->stage_ms;*bytes=sizeof(z7_tf_file);return &z7_tf_file;
}
#endif
