/* SPDX-License-Identifier: MIT. Independent original-Z7 C 3.80 work.
 * RAW video probe, step 1 (.private/research/20261206-raw-video/: frame map,
 * card map, PROBE-SAFETY.md). Three parts, all from the resident worker:
 *
 * 1. Card write benchmark, photo mode, once per card. Runs only while the
 *    file A:\Z7RVB.RUN exists (the staging script makes it; the module
 *    deletes it when the benchmark has finished or failed). At least 12 s
 *    after start, after 6 s with no press, capture, recording or movie mode,
 *    with the other modules' card traffic quiet. One 2 MiB heap buffer
 *    (0x1016FE39, as the pixel merge), filled with a pattern and cleaned.
 *    Phases: warm 16 MiB in 2 MiB calls; 32 MiB each in 128K, 256K, 512K,
 *    1M and 2M calls; 256 MiB in 2 MiB calls; then whole-frame call sizes
 *    from the sensor frame slot region (0x44C00000 + k*0x220D000, a DMA read
 *    of RAM only, no CPU access): 30 calls of 3,641,344 B (1080p frame
 *    record) and 8 calls of 12,398,592 B (4K frame record). Files
 *    A:\Z7RVB1..9.DAT, each closed after its phase and deleted if nothing is
 *    pressed, capturing or recording at that moment (else left for the next
 *    attempt or the restore script). Any error, short write, call that took
 *    over 2 s or close/delete error ends the benchmark. A press, capture,
 *    movie mode or recording before any call ends the attempt (up to 3
 *    attempts per power-on; the trigger file stays).
 * 2. Recording probe, read only. From the worker tick that sees the encoder
 *    phase byte 0xA18152DC == 1 in movie mode until it is back to 0: every
 *    1 ms the PREVIEW channel bank index (0x20069A74) is read; each change is
 *    logged (with the bank address, cursor and status registers). Samples of
 *    the frame source registers, recorder words and mask words every 20 ms
 *    for 48 samples, then every 500 ms. MMIO is read only while the phase
 *    byte is 1 in movie mode and Nikon's stop-pending word 0xA261D6F0 is 0
 *    (the same rule as upstream), checked with
 *    IRQs off right before each group of reads, and only if the page table
 *    maps section 0x200. RAM snapshots
 *    (page table entries, pools, heaps, vector slot, config structs, fps
 *    candidates) at load, on movie-mode entry and at clip start and end.
 * 3. Frame bytes. When the index moves from a to b and the frame source
 *    passes every check (status 3, geometry format 2 and control 2, stride by
 *    the formula, eight bank registers = four banks repeated, all four inside
 *    the table's slot region 0x44C00000..0x4D434000, page table sections
 *    identity-mapped normal memory), 64 bytes of bank a are copied to the log
 *    after invalidating those lines (fresh row each time), and once per clip
 *    (2 s or more into it) a center crop of up to 640 x 360 pixels of bank a
 *    is copied to a buffer in this module's memory after invalidating its
 *    rows (in 256 KiB pieces, never the whole-cache path). It is kept only if
 *    the index moved by at most one step and less than 20 ms passed from
 *    just before the index read that saw the change to the end of the copy
 *    and its check. The crop is written
 *    to A:\Z7RC<log digit><n>.RAW after recording, never during it (no
 *    .BIN names: the card root keeps Z7APP.BIN as its only .BIN file).
 *
 * No hooks, no handler or vector changes, no Nikon RAM writes, no writes to
 * MMIO. Native calls: clock, microsecond time, delay, open/create/write/
 * close/delete, clean, invalidate (bank lines only), heap alloc/free (the
 * benchmark buffer only). Card files are started only with no press,
 * capture or recording, 5 s or more after recording, no pixel-shift or
 * merge job running and the other loggers quiet; outside the benchmark,
 * every create and write call is preceded by a fresh check for a press,
 * capture or recording, which stops the file there (closing it; a crop
 * stopped before create is tried again, up to 3 times). Benchmark files are
 * deleted only if nothing is pressed, capturing or recording at that moment;
 * the trigger file the same way, else later when the card is free.
 * Firmware check first: FNV-1a hashes of 24 code ranges and 19 literal
 * values; a mismatch turns the module off before any Nikon RAM read, MMIO
 * access or native call other than the module's own clock.
 * Log A:\Z7RVP.DAT or the first free of Z7RVP1..9.DAT: the first save about
 * 5 s after start, saves at the start and end of the benchmark and after a
 * crop, otherwise when there is news, 15 s apart; at most 60 saves.
 *
 * 4. RAW recorder, step 2 (only with Z7_RAW_REC, builder --raw-rec;
 *    .private/research/20261206-raw-video/STEP2-DESIGN.md). 1080p only
 *    (2070x1166, stride 3120, format 2) at 30 fps or less: armed 0.5 s or
 *    more into a clip after 8 index changes in a row, each by one step,
 *    with every index read at most 20 ms after the read before it (timed
 *    from before the earlier read to after the later one: three frames take
 *    25 ms even at 120p, so no step can hide a whole turn of the four banks
 *    and each single step is exactly one frame), and a lower bound of the
 *    frame period of 25 ms or more (the 8 frames ended after the poll before
 *    the last change and began before the first change's read ended; the
 *    modes are 24/25/30 fps or 50 fps and up, so this admits only 33.3 ms
 *    frames or longer), on XQD media, with every bank
 *    identity-mapped for a whole record. Then A:\Z7RF<log digit><n>.RAW is created (never over an
 *    existing file) with a 4096-byte header, and at each index change the
 *    bank just completed ((index+3) mod 4) goes to the card in one write
 *    call of 3,641,344 bytes (the frame plus the bank tail, so records stay
 *    4 KiB aligned) straight from the slot (the XQD driver DMAs aligned
 *    buffers directly: no CPU access, no cache operation). Each write is
 *    preceded by the frame checks and a fresh check that recording is live,
 *    nothing is capturing and no module gate is set; the index is read
 *    again after it (TORN if it moved three steps, LATE if that re-read
 *    ended 90 ms or more after the poll before the change). The live,
 *    capture, gate, time and log checks also run at every poll. The file is
 *    closed as soon as recording is no longer live, on any error or short write, on a
 *    write over 100 ms or a moving average over 22 ms (the card not keeping
 *    up: Nikon's movie writer shares the file service; the average starts
 *    at the third write, since the first writes of a new file are slow, and
 *    is tested after 8 writes in it), after 450 frames or
 *    15 s, or when the log has under 8 KiB left; at most 4 RAW clips per
 *    power-on, none after a close that failed (one close per file, never
 *    retried). The header write needs the check again after the create
 *    (else the file is closed empty). Samples during clips also read Nikon's
 *    movie chunk queue (0xA1F71190) and chunks-in-flight words (RAM). While a
 *    RAW file is open the clip loop does not yield to the other modules'
 *    workers, so their log and settings saves wait until it is closed: the
 *    worker task's only card calls then are one exists check, create, the
 *    header write, the frame writes and close. While the file is open there
 *    are no crops and no INDEX records (FRAME records instead); after it
 *    closes the clip goes on as step 1.
 */
#ifndef Z7_RAW_PROBE_H
#define Z7_RAW_PROBE_H
#include <stdint.h>
#if !defined(Z7_TRAP_FIRE) || !defined(Z7_PIXEL_NIKON_MENU) || !defined(Z7_VR_RESTORE) || !defined(Z7_TRAP_LOG)
#error "The RAW probe builds on the trap-fire line only"
#endif
#if defined(Z7_VR_SURVEY) || defined(Z7_VR_WRITE) || defined(Z7_VR_MOTION)
#error "The RAW probe never shares a build with the VR survey, write test or motion logger"
#endif

#define RVP_W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define RVP_B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define RVP_F(a,r,...) ((r (*)(__VA_ARGS__))(uintptr_t)(a))
#define RVP_DMB() __asm__ volatile("dmb sy" ::: "memory")
/* IRQs off (this core) for a recording check and the few register reads that
 * follow it, so no task switch can come between them. No calls inside; at
 * most about 70 reads. Restored only if they were on before. */
static inline uint32_t z7_rvp_irq_off(void)
{
    uint32_t s;
    __asm__ volatile("mrs %0, cpsr\n cpsid i" : "=r"(s) :: "memory");
    return s;
}
static inline void z7_rvp_irq_on(uint32_t s)
{
    if (!(s&0x80u)) __asm__ volatile("cpsie i" ::: "memory");
}
enum {
    /* Camera state (RAM, read only), as the motion logger. */
    RVP_HALF=0xa18b89e0u, RVP_FULL=0xa18b89e4u, RVP_CAPTURE=0xa18b83c0u, RVP_CAPTURE_SLOT=0xa238bb28u,
    RVP_MOVIE=0xa201d510u, RVP_PHASE=0xa18152dcu, RVP_MPHASE=0xa18152e8u,
    /* Frame source MMIO (read only, while recording only). */
    RVP_IRQ=0x20068210u, RVP_IRQ2=0x20068230u, RVP_GEOM=0x20069500u, RVP_PRIM=0x20069800u, RVP_PREV=0x20069a00u,
    /* RAM (read only). */
    RVP_MASK=0xa1806848u, RVP_MASK2=0xa180684cu, RVP_CBTAB=0xa1806810u, RVP_VSLOT=0xa29f8b58u,
    RVP_CONFIG=0xa261e594u, RVP_PCONFIG=0xa261e550u, RVP_PSTOP=0xa261d6f0u, RVP_L1=0xa2a04000u,
    RVP_TYPE=0xa188d630u, RVP_SENSOR=0xa18fa624u, RVP_PROGRESS=0xa1f7128cu, RVP_MODEB=0xa261e83cu,
    RVP_POOLS=0xa1f1d98cu, RVP_POOLBASE=0xa261e6fcu, RVP_HEAPS=0xa1f92d0cu,
    RVP_LAYOUT0=0xa18d1f28u, RVP_LAYOUT1=0xa18d2028u, RVP_FPS0=0xa1f71bb4u, RVP_FPS1=0xa1f71d80u,
    RVP_NEF=0xa180b700u, RVP_NEFQ=0xa1d885b8u, RVP_MEDIA=0xa18016dcu, RVP_VOLS=0xa29e0f80u,
    /* The four RAW frame slots in Nikon's table 0x11524948 (candidate). */
    RVP_SLOT0=0x44c00000u, RVP_SLOT_STRIDE=0x220d000u, RVP_SLOTS=4u, RVP_SLOT_END=0x44c00000u+4u*0x220d000u,
    /* Native calls. */
    RVP_US=0x101b329du, RVP_DELAY=0x1017081fu,
    RVP_OPEN=0x1027bfa3u, RVP_CREATE=0x1027c0dbu, RVP_WRITE=0x1027c049u, RVP_CLOSE=0x1027bfcdu, RVP_DELETE=0x1027c129u,
    RVP_CLEAN=0x101e9f39u, RVP_INVAL=0x101e9f77u, RVP_ALLOC=0x1016fe39u, RVP_FREE=0x1016fe4bu,
    /* Sizes and timing. */
    RVP_DATA=229376u, RVP_NAMES=10u, RVP_PIECE=0x40000u,
    RVP_BOOT_MS=5000u, RVP_QUIET_MS=3000u, RVP_REC_QUIET_MS=5000u, RVP_SAVE_GAP_MS=15000u, RVP_MAX_SAVES=60u,
    RVP_YIELD_MS=1000u, RVP_FAST_MS=20u, RVP_FAST_N=48u, RVP_SLOW_MS=500u, RVP_CLIP_MAX_MS=1800000u,
    RVP_CLIP_SAMPLES=400u, RVP_CLIP_INDEX=1500u, RVP_CLIP_BYTES=96u, RVP_BYTES_EVERY=64u,
    RVP_CROP_AFTER_MS=2000u, RVP_CROP_TRIES=20u, RVP_CROP_MAX_US=20000u, RVP_MAX_CROPS=4u, RVP_MAX_SNAPS=24u,
    RVP_CROP_W=640u, RVP_CROP_H=360u, RVP_CROP_ROW=RVP_CROP_W*3u/2u, RVP_CROP_HEAD=4096u,
    RVP_CROP_BYTES=RVP_CROP_HEAD+RVP_CROP_ROW*RVP_CROP_H,
    RVP_BENCH_BOOT_MS=12000u, RVP_BENCH_IDLE_MS=6000u, RVP_BENCH_TRIES=3u, RVP_BENCH_BUF=0x200000u,
    RVP_STALL_US=2000000u, RVP_BENCH_PHASES=9u, RVP_BENCH_MAX_CALLS=256u,
    RVP_MAGIC=0x5652375au /* "Z7RV" */, RVP_CROP_MAGIC=0x4352375au /* "Z7RC" */, RVP_VERSION=2u, RVP_CROP_VERSION=1u,
    /* RAW recorder (Z7_RAW_REC). */
    RVP_REC_W=2070u, RVP_REC_H=1166u, RVP_REC_STRIDE=3120u, RVP_REC_BYTES=3641344u, RVP_REC_HEAD=4096u,
    RVP_REC_ARM=8u, RVP_REC_MIN_US=25000u, RVP_REC_ARM_GAP_US=20000u, RVP_REC_AFTER_MS=500u, RVP_REC_MAX_FRAMES=450u,
    RVP_REC_MAX_MS=15000u, RVP_REC_MAX_CLIPS=4u, RVP_REC_LATE_US=90000u, RVP_REC_STALL_US=100000u, RVP_REC_SLOW_US=22000u,
    RVP_REC_WARM=2u,
    RVP_REC_LOG_RESERVE=8192u, RVP_REC_MAGIC=0x4652375au /* "Z7RF" */, RVP_REC_VERSION=1u,
    /* XQD media (Z7-CARD-MAP.md): the file ops table pointer and its write entry. */
    RVP_XQD_OPS=0xa18016e8u, RVP_XQD_WRITE_OP=0x102725ebu,
    /* Nikon's movie writer (Z7-REC-WRITE.md, sampled only): chunk queue 0xA1F71190, chunks in flight. */
    RVP_MOVQ=0xa1f71190u, RVP_MOVFLIGHT=0xa1f71cf0u+0x98u
};
_Static_assert(RVP_REC_BYTES==((RVP_REC_STRIDE*RVP_REC_H+4095u)&~4095u),"RAW record: one 1080p frame, 4 KiB rounded");
_Static_assert(RVP_REC_STRIDE==((RVP_REC_W*3u/2u+15u)&~15u),"RAW stride formula");
_Static_assert(RVP_CROP_BYTES==349696u,"crop file size");
enum { RVP_R_TABLE=1u, RVP_R_SNAP=2u, RVP_R_SAMPLE=3u, RVP_R_INDEX=4u, RVP_R_BYTES=5u,
       RVP_R_BENCH=6u, RVP_R_EVENT=7u, RVP_R_CROP=8u, RVP_R_FRAME=9u };
enum { RVP_T_SNAP=1u, RVP_T_SAMPLE=2u };
enum { RVP_SNAP_LOAD=1u, RVP_SNAP_MOVIE=2u, RVP_SNAP_REC_START=3u, RVP_SNAP_REC_END=4u, RVP_SNAP_BENCH=5u };
enum { RVP_E_TRIGGER=1u, RVP_E_BENCH_START=2u, RVP_E_BENCH_END=3u, RVP_E_TRIGGER_DELETE=4u, RVP_E_MOVIE=5u,
       RVP_E_REC_START=6u, RVP_E_REC_END=7u, RVP_E_NO_MMIO=8u, RVP_E_CROP_FILE=9u, RVP_E_CROP_SKIP=10u,
       RVP_E_LEFTOVER=11u, RVP_E_GATED=12u, RVP_E_CROP_WAIT=13u, RVP_E_PSTOP=14u, RVP_E_RAW_OPEN=15u,
       RVP_E_RAW_CLOSE=16u, RVP_E_CPU=17u, RVP_E_RAW_SETTING=18u };
/* RAW_OPEN results (c) and RAW_CLOSE reasons (a); FRAME flags. */
enum { RVP_RO_OK=1u, RVP_RO_GATE=2u, RVP_RO_EXISTS=3u, RVP_RO_CREATE=4u, RVP_RO_HEAD=5u, RVP_RO_UNNAMED=6u,
       RVP_RO_CLIPS=7u, RVP_RO_GEOM=8u, RVP_RO_RATE=9u, RVP_RO_MEDIA=10u, RVP_RO_LOG=11u, RVP_RO_STUCK=12u,
       RVP_RO_OFF=13u };
/* Close reasons; RVP_RC_ERROR and above count as errors. */
enum { RVP_RC_END=1u, RVP_RC_GATE=2u, RVP_RC_CAP=3u, RVP_RC_GEOM=4u, RVP_RC_TIME=5u, RVP_RC_LOGFULL=6u, RVP_RC_SLOW=7u,
       RVP_RC_ERROR=8u, RVP_RC_WRITE=8u, RVP_RC_SHORT=9u, RVP_RC_STALL=10u };
enum { RVP_F_TORN=1u, RVP_F_LATE=2u, RVP_F_SKIP=4u, RVP_F_ENDED=8u };
enum { RVP_END_IDLE=1u, RVP_END_MOVIE=2u, RVP_END_GATE=3u, RVP_END_LONG=4u };
/* Benchmark results (header bench_result, BENCH_END event). */
enum { RVP_B_NONE=0u, RVP_B_PASS=1u, RVP_B_MEM=2u, RVP_B_CREATE=3u, RVP_B_WRITE=4u, RVP_B_SHORT=5u,
       RVP_B_STALL=6u, RVP_B_CLOSE=7u, RVP_B_DELETE=8u, RVP_B_GATE=9u, RVP_B_NO_BANK_MAP=10u };
/* Crop results (CROP record). */
enum { RVP_C_KEPT=1u, RVP_C_MOVED=2u, RVP_C_CHANGED=3u, RVP_C_SLOW=4u };
/* State word: press/capture/movie bits, gates << 16. */
enum { RVP_S_HALF=1u<<0, RVP_S_FULL=1u<<1, RVP_S_CAPTURE=1u<<2, RVP_S_SLOT=1u<<3, RVP_S_MOVIE=1u<<4,
       RVP_S_PHASE=1u<<5, RVP_S_REC=1u<<6 };
#define RVP_S_ACTIVE (RVP_S_HALF|RVP_S_FULL|RVP_S_CAPTURE|RVP_S_SLOT|RVP_S_PHASE)
enum { RVP_G_PIXEL=1u<<0, RVP_G_VR=1u<<1, RVP_G_MERGE=1u<<2, RVP_G_TRAP=1u<<3 };
/* Header flags. */
enum { RVP_NATIVE=1u<<0, RVP_OFF=1u<<1, RVP_FULL_DATA=1u<<2, RVP_NAMED=1u<<3, RVP_NO_NAME=1u<<4,
       RVP_SAVES_USED=1u<<5, RVP_TRIGGER=1u<<6, RVP_MMIO_OK=1u<<7, RVP_BENCH_DONE=1u<<8 };

struct z7_rvp_header {                                   /* file offset 0 */
    uint32_t magic, version, header_bytes, data_offset;           /* 0x00 */
    uint32_t file_bytes, data_used, data_size, records;           /* 0x10 */
    uint32_t flags, boot_ms, boot_us_lo, boot_us_hi;              /* 0x20 */
    uint32_t now_ms, now_us_lo, now_us_hi, ticks;                 /* 0x30 */
    uint32_t saves, save_errors, last_save_ms, file_index;        /* 0x40: 0 Z7RVP.DAT, k Z7RVPk.DAT */
    uint32_t clips, samples, index_events, byte_samples;          /* 0x50 */
    uint32_t crops, crop_files, crop_errors, snaps;               /* 0x60 */
    uint32_t bench_attempts, bench_result, bench_phases, bench_ms;/* 0x70 */
    uint32_t movie_entries, gated_clips, early_ticks, events;     /* 0x80 */
    uint32_t l1_mmio, max_poll_gap_ms, index_skips, valid_frames; /* 0x90: index_skips: changes by more than one */
    uint32_t marker_ms, trigger_delete, bank_map_ok, reserved0;   /* 0xA0 */
    uint32_t raw_clips, raw_frames, raw_dropped, raw_torn;        /* 0xB0: RAW recorder (version 2) */
    uint32_t raw_late, raw_errors, raw_max_write_us, cpsr;        /* 0xC0: cpsr at the first worker tick */
    uint32_t reserved[204];                                       /* 0xD0 */
};
_Static_assert(sizeof(struct z7_rvp_header)==0x400,"probe header");
struct z7_rvp_rec { uint16_t type, words; uint32_t ms; };
struct z7_rvp_event { struct z7_rvp_rec r; uint32_t kind, a, b, c, d; };
_Static_assert(sizeof(struct z7_rvp_event)==28,"probe event");
struct z7_rvp_index {                    /* PREVIEW +0x74 changed */
    struct z7_rvp_rec r; uint32_t us;
    uint8_t prev, now, primary, flags;   /* flags: 1 = changed by more than one step */
    uint32_t address, cursor, status;    /* PREVIEW +0x78, +0x7C, +0x70 */
};
_Static_assert(sizeof(struct z7_rvp_index)==28,"probe index");
struct z7_rvp_bytes {
    struct z7_rvp_rec r; uint32_t us, bank, address, offset, row;
    uint8_t data[64];
};
_Static_assert(sizeof(struct z7_rvp_bytes)==92,"probe bytes");
struct z7_rvp_bench {                    /* one phase; us[] follows (calls_done words) */
    struct z7_rvp_rec r;
    uint32_t phase, call_bytes, calls, calls_done, source;
    uint32_t create_us, close_us, delete_us, fd, close_r, delete_r, result, fail_call, fail_ret, fail_actual;
    uint32_t start_us_lo, start_us_hi, end_us_lo, end_us_hi, start_ms, end_ms;
};
_Static_assert(sizeof(struct z7_rvp_bench)==92,"probe bench");
struct z7_rvp_geom { uint32_t format, control, w, h, stride, status, index, banks[8]; };
struct z7_rvp_crop_head {                /* .RAW crop file offset 0; pixels at 4096, rows of 960 B packed RAW12 as stored */
    uint32_t magic, version, header_bytes, data_offset;           /* 0x00 */
    uint32_t data_bytes, crop_w, crop_h, row_bytes;               /* 0x10 */
    uint32_t src_w, src_h, src_stride, src_format;                /* 0x20 */
    uint32_t x0, y0, bank_index, bank_address;                    /* 0x30 */
    uint32_t clip, ms, us_lo, us_hi;                              /* 0x40 */
    uint32_t copy_us, index_before, index_after, tries;           /* 0x50 */
    uint32_t geom_control, sensor_mode, type_word, progress_ms;   /* 0x60 */
    uint32_t banks[8];                                            /* 0x70 */
    uint32_t sample[64];                                          /* 0x90: SAMPLE table values at the grab */
    uint32_t log_index, crop_number, reserved0, reserved1;        /* 0x190 */
};

static _Alignas(64) struct {
    struct z7_rvp_header h;
    uint8_t data[RVP_DATA];
} z7_rvp_file;
#define RVP_H z7_rvp_file.h
static _Alignas(64) uint8_t z7_rvp_crop[RVP_CROP_BYTES];
static char z7_rvp_path[20];
static uint32_t z7_rvp_started, z7_rvp_off, z7_rvp_named, z7_rvp_marker, z7_rvp_dirty, z7_rvp_latch, z7_rvp_movie;
static uint32_t z7_rvp_rec_ms, z7_rvp_busy_ms, z7_rvp_armed, z7_rvp_announced, z7_rvp_crop_pending, z7_rvp_full;
static uint32_t z7_rvp_trigger_due, z7_rvp_crop_waits, z7_rvp_pstop0, z7_rvp_was_phase, z7_rvp_was_busy, z7_rvp_bs_logged;
static uint32_t z7_rvp_row=3u-97u;   /* the first sample reads row 3 */
static uint32_t z7_rvp_snap_addr[384], z7_rvp_snap_n, z7_rvp_sample_addr[64], z7_rvp_sample_n;

/* Nikon's code, as in the C 3.80 image (tools/audit_z7_raw_probe.py
 * recomputes these from the stock image). */
static uint32_t z7_rvp_fnv(uint32_t a, uint32_t n)
{
    uint32_t h=0x811c9dc5u;
    for (uint32_t i=0;i<n;++i) { h^=RVP_W(a+4u*i); h*=0x01000193u; }
    return h;
}
static uint32_t z7_rvp_native_ok(void)
{
    static const uint32_t range[][3]={
        {0x1010bac8u,40u,0xa6504f92u},   /* IRQ 0x5E handler: status 0x20068210/0x230 reads, acknowledge, dispatch */
        {0x1010bb40u,8u,0xadadd0b4u},    /* handler registration (IRQ 0x5E, 0x5F) */
        {0x1010a164u,32u,0x2ce5cf68u},   /* sensor output channel programming (PRIMARY/PREVIEW fields) */
        {0x10038d50u,12u,0x26763ad1u},   /* IRQ dispatcher: vector table index */
        {0x101b329cu,6u,0x593fe0fdu},    /* microsecond time */
        {0x101f50ccu,2u,0x64448b01u},    /* clock */
        {0x1017081cu,2u,0xcc499408u},    /* delay */
        {0x1027bfa0u,8u,0xd2200256u},    /* open (kind 5) */
        {0x1027bfccu,6u,0xc15b8000u},    /* close (kind 6) */
        {0x1027c128u,6u,0x9bc5f839u},    /* delete (kind 0x0F) */
        {0x1027c0d8u,8u,0x7c668f67u},    /* create (kind 0x0D) */
        {0x1027c048u,8u,0x3fec68b8u},    /* write (kind 9) */
        {0x101e9f38u,12u,0x5dc58ca4u},   /* clean by line, whole cache above 0x45000 */
        {0x101e9f74u,14u,0x79f8628fu},   /* invalidate by line, whole cache above 0x45000 */
        {0x1016fe38u,4u,0xc1fe0944u},    /* heap alloc */
        {0x1016fed0u,6u,0xeae6d671u},    /* heap alloc inner: 0 on failure */
        {0x1016fe48u,8u,0x53fdc58cu},    /* heap free */
        {0x1010a1e4u,32u,0x9e279484u},   /* channel programming, continued */
        {0x101e3e28u,10u,0xfeead3f4u},   /* cached-address check used by clean and invalidate */
        {0x10035ad0u,10u,0x6dbc50deu},   /* whole-cache operation (never reached: pieces <= 256 KiB) */
        {0x1027beacu,16u,0xa2cf9c71u},   /* file service submit */
        {0x1023f0ccu,16u,0xf5d22a15u},   /* file service partial-write retry loop */
        {0x1027aa14u,16u,0xcf205523u},   /* XQD block write */
        {0x100bc54cu,6u,0x359f7da5u}     /* stop-pending field: base +0x48, word +0x14 */
    };
    static const uint32_t literal[][2]={
        {0x1010bdd0u,0x1010bacfu},{0x1010bdc0u,0x20068000u},{0x1010bdc4u,RVP_CBTAB},{0x1010a464u,RVP_GEOM},
        {0x10038dc8u,0xa29f89e0u},{0x100bd8a4u,RVP_CONFIG},{0x100bcb84u,RVP_PCONFIG},{0x1025c994u,RVP_MPHASE},
        {0x102671c8u,RVP_PHASE},{0x101238c4u,RVP_MODEB},{0x100d881cu,RVP_POOLS},{0x1016fee8u,RVP_HEAPS},
        {0x1002036cu,RVP_L1},{0x100a49d0u,RVP_TYPE},{0x1017b630u,0xa18fa598u},
        {0x11524950u,RVP_SLOT_STRIDE},{0x11524954u,RVP_SLOTS},{0x11524958u,RVP_SLOT0},
        {0x100bc718u,RVP_PSTOP-0x5cu}
    };
    for (uint32_t i=0;i<sizeof(range)/sizeof(range[0]);++i)
        if (z7_rvp_fnv(range[i][0],range[i][1])!=range[i][2]) return 0;
    for (uint32_t i=0;i<sizeof(literal)/sizeof(literal[0]);++i)
        if (RVP_W(literal[i][0])!=literal[i][1]) return 0;
    return 1;
}
static void z7_rvp_sleep(uint32_t ms) { RVP_F(RVP_DELAY,void,uint32_t)(ms); }
static uint64_t z7_rvp_us(void)
{
    uint64_t t=0;
    RVP_F(RVP_US,void,uint64_t *)(&t);
    return t;
}
static uint32_t z7_rvp_gates(void)
{
    uint32_t g=0;
    if (z7_pn_mode|z7_pm_running|z7_pm_requested|z7_pn_job_active|z7_pn_full_pending|
        z7_pn_full_owned|z7_pn_exposure_owned) g|=RVP_G_PIXEL;
    if ((z7_vm_stage && z7_vm_stage!=3u) || Z7_VM_CLEANUP_PENDING()) g|=RVP_G_VR;
    if (z7_pmg_state==PMG_RUNNING || z7_pmg_request) g|=RVP_G_MERGE;
    if (z7_tf_armed|z7_tf_pending|z7_tf_owe_up|z7_tf_physical) g|=RVP_G_TRAP;
    return g;
}
static uint32_t z7_rvp_state(void)
{
    uint32_t ph=RVP_B(RVP_PHASE);
    return (uint32_t)(RVP_W(RVP_HALF)!=0u) | (uint32_t)(RVP_W(RVP_FULL)!=0u)<<1 |
        (uint32_t)(RVP_B(RVP_CAPTURE)!=0u)<<2 | (uint32_t)(RVP_W(RVP_CAPTURE_SLOT)!=0u)<<3 |
        (uint32_t)(RVP_B(RVP_MOVIE)!=0u)<<4 | (uint32_t)(ph!=0u)<<5 | (uint32_t)(ph==1u)<<6 | z7_rvp_gates()<<16;
}
/* Card traffic of our own or Nikon's: a press, capture, recording or the 5 s
 * after it, or a pixel-shift or merge job. Card writes wait for none. */
static uint32_t z7_rvp_card_block(uint32_t st, uint32_t now)
{
    return (st&RVP_S_ACTIVE) || now-z7_rvp_rec_ms<RVP_REC_QUIET_MS ||
        z7_pm_running || z7_pn_job_active || z7_pmg_state==PMG_RUNNING || z7_pmg_request;
}
static uint32_t z7_rvp_quiet(uint32_t now)
{
    for (uint32_t i=0;i<3u;++i)
        if ((z7_tl_stream[i].version&1u) || now-z7_tl_stream[i].last_ms<RVP_QUIET_MS) return 0;
    return 1;
}
static void z7_rvp_yield(void)
{
    z7_tl_worker();
    persistence_worker();
}
/* Records. */
static void *z7_rvp_alloc(uint32_t type, uint32_t n)
{
    uint32_t used=RVP_H.data_used;
    if (z7_rvp_full || used+n>RVP_DATA) { z7_rvp_full=1; RVP_H.flags|=RVP_FULL_DATA; return 0; }
    uint32_t *w=(uint32_t *)(void *)(z7_rvp_file.data+used);
    for (uint32_t i=0;i<n/4u;++i) w[i]=0;
    struct z7_rvp_rec *r=(struct z7_rvp_rec *)(void *)w;
    r->type=(uint16_t)type; r->words=(uint16_t)(n/4u); r->ms=z7_pn_now();
    RVP_H.data_used=used+n; ++RVP_H.records; z7_rvp_dirty=1;
    return w;
}
static void z7_rvp_event(uint32_t kind, uint32_t a, uint32_t b, uint32_t c, uint32_t d)
{
    struct z7_rvp_event *e=z7_rvp_alloc(RVP_R_EVENT,sizeof(*e));
    if (!e) return;
    ++RVP_H.events;
    e->kind=kind; e->a=a; e->b=b; e->c=c; e->d=d;
}
/* Address tables, expanded once and stored at the start of the data area. */
static void z7_rvp_span(uint32_t *list, uint32_t *n, uint32_t cap, uint32_t a, uint32_t count)
{
    for (uint32_t i=0;i<count && *n<cap;++i) list[(*n)++]=a+4u*i;
}
#define RVP_POOL(p) (RVP_POOLS+0x68u*(p))
static void z7_rvp_tables(void)
{
    static const uint32_t snap[][2]={
        {RVP_MOVIE,1u},{RVP_PHASE,1u},{RVP_MPHASE,1u},{RVP_MODEB,1u},{RVP_SENSOR,1u},{RVP_TYPE,1u},
        {RVP_PROGRESS,1u},{RVP_PSTOP,1u},{RVP_VSLOT,2u},{RVP_CBTAB,16u},{RVP_LAYOUT0,12u},{RVP_LAYOUT1,44u},
        {RVP_POOLBASE+4u*0x10u,1u},{RVP_POOLBASE+4u*0x2eu,7u},
        {RVP_POOL(0x10u),12u},{RVP_POOL(0x2eu),12u},{RVP_POOL(0x2fu),12u},{RVP_POOL(0x30u),12u},
        {RVP_POOL(0x31u),12u},{RVP_POOL(0x33u),12u},{RVP_POOL(0x34u),12u},
        {RVP_HEAPS,10u},{RVP_L1+4u*0x200u,1u},{RVP_L1+4u*(RVP_SLOT0>>20),9u},
        {RVP_CONFIG,17u},{RVP_PCONFIG,17u},{RVP_FPS0,5u},{RVP_FPS1,33u},{RVP_MEDIA,3u},
        {RVP_NEF,2u},{RVP_NEFQ,1u},{RVP_VOLS,68u}
    };
    static const uint32_t sample[][2]={
        {RVP_PROGRESS,1u},{RVP_TYPE,1u},{RVP_PHASE,1u},{RVP_MPHASE,1u},{RVP_PSTOP,1u},{RVP_SENSOR,1u},
        {RVP_MASK,2u},{RVP_NEF,2u},{RVP_NEFQ,1u},
        {RVP_IRQ,1u},{RVP_IRQ2,1u},{RVP_GEOM+0x14u,3u},{RVP_GEOM+0x2cu,1u},
        {RVP_PREV+0x08u,1u},{RVP_PREV+0x3cu,1u},{RVP_PREV+0x50u,12u},
        {RVP_PRIM+0x08u,1u},{RVP_PRIM+0x3cu,1u},{RVP_PRIM+0x50u,12u},
        {RVP_MOVQ,16u},{RVP_MOVFLIGHT,2u}   /* Nikon's movie chunk queue and chunks in flight (RAM) */
    };
    z7_rvp_snap_n=0; z7_rvp_sample_n=0;
    for (uint32_t i=0;i<sizeof(snap)/sizeof(snap[0]);++i)
        z7_rvp_span(z7_rvp_snap_addr,&z7_rvp_snap_n,sizeof(z7_rvp_snap_addr)/4u,snap[i][0],snap[i][1]);
    for (uint32_t i=0;i<sizeof(sample)/sizeof(sample[0]);++i)
        z7_rvp_span(z7_rvp_sample_addr,&z7_rvp_sample_n,sizeof(z7_rvp_sample_addr)/4u,sample[i][0],sample[i][1]);
    for (uint32_t t=0;t<2u;++t) {
        const uint32_t *list=t ? z7_rvp_sample_addr : z7_rvp_snap_addr, n=t ? z7_rvp_sample_n : z7_rvp_snap_n;
        uint32_t *w=z7_rvp_alloc(RVP_R_TABLE,16u+4u*n);
        if (!w) return;
        w[2]=t ? RVP_T_SAMPLE : RVP_T_SNAP; w[3]=n;
        for (uint32_t i=0;i<n;++i) w[4u+i]=list[i];
    }
}
/* RAM snapshot: plain RAM words only, never MMIO. */
static void z7_rvp_snap(uint32_t reason, uint32_t clip)
{
    if (RVP_H.snaps>=RVP_MAX_SNAPS) return;
    uint32_t *w=z7_rvp_alloc(RVP_R_SNAP,20u+4u*z7_rvp_snap_n);
    if (!w) return;
    ++RVP_H.snaps;
    w[2]=reason; w[3]=(uint32_t)z7_rvp_us(); w[4]=clip;
    for (uint32_t i=0;i<z7_rvp_snap_n;++i) w[5u+i]=RVP_W(z7_rvp_snap_addr[i]);
}
/* Page table: section 0x200 (the frame source MMIO) must be mapped; a bank
 * span must be identity-mapped normal memory (upstream's identity check). */
static uint32_t z7_rvp_mmio_ok(void)
{
    uint32_t e=RVP_W(RVP_L1+4u*0x200u);
    RVP_H.l1_mmio=e;
    if ((e&3u)==0u || (e&3u)==3u) return 0;   /* fault or reserved (no LPAE on the A9) */
    if ((e&3u)==2u && (e>>20)!=0x200u) return 0;   /* a section must be the identity one; a page table is Nikon's own map of this block */
    return 1;
}
static uint32_t z7_rvp_identity(uint32_t a, uint32_t n)
{
    if (!n || a+n<a) return 0;
    for (uint32_t s=a>>20;s<=(a+n-1u)>>20;++s) {
        uint32_t e=RVP_W(RVP_L1+4u*s)^(s<<20);
        if (e!=0x14422u && e!=0x14426u) return 0;
    }
    return 1;
}
/* Frame source registers (MMIO, recording only) and the checks for reading
 * a bank: status 3, format 2, control 2, w and h in the high halves, the
 * stride formula, four banks repeated in the eight registers, each inside the
 * slot region and its page table sections identity normal memory. */
/* Recording in movie mode right now, and no stop requested: Nikon's
 * stop-pending word is 0, as upstream requires before every frame register
 * read (its value at clip start is logged, event 14). Checked again, with
 * IRQs off, right before each group of MMIO reads. */
static uint32_t z7_rvp_live(void)
{
    return RVP_B(RVP_PHASE)==1u && RVP_B(RVP_MOVIE)!=0u && RVP_W(RVP_PSTOP)==0u;
}
static uint32_t z7_rvp_geom(struct z7_rvp_geom *g)
{
    uint32_t irq=z7_rvp_irq_off();
    if (!z7_rvp_live()) { z7_rvp_irq_on(irq); return 0; }
    g->format=RVP_W(RVP_GEOM+0x14u); g->w=RVP_W(RVP_GEOM+0x18u); g->h=RVP_W(RVP_GEOM+0x1cu);
    g->control=RVP_W(RVP_GEOM+0x2cu); g->stride=RVP_W(RVP_PREV+0x08u);
    g->status=RVP_W(RVP_PREV+0x70u); g->index=RVP_W(RVP_PREV+0x74u);
    for (uint32_t i=0;i<8u;++i) g->banks[i]=RVP_W(RVP_PREV+0x50u+4u*i);
    z7_rvp_irq_on(irq);
    if (g->format!=2u || g->control!=2u || g->status!=3u || g->index>=RVP_SLOTS) return 0;
    if ((g->w&0xffffu) || (g->h&0xffffu)) return 0;
    uint32_t w=g->w>>16, h=g->h>>16;
    if (w<64u || w>8256u || h<64u || h>5504u || g->stride!=((w*3u/2u+15u)&~15u)) return 0;
    uint32_t bytes=g->stride*h;
    if (bytes+128u>RVP_SLOT_STRIDE) return 0;
    for (uint32_t i=0;i<RVP_SLOTS;++i) {
        uint32_t b=g->banks[i];
        if (g->banks[i+4u]!=b || (b&63u) || b<RVP_SLOT0 || b+bytes+128u>RVP_SLOT_END || !z7_rvp_identity(b,bytes+128u)) return 0;
        for (uint32_t j=0;j<i;++j) if (g->banks[j]==b) return 0;
    }
    return 1;
}
static void z7_rvp_inval(uint32_t a, uint32_t n)
{
    while (n) {
        uint32_t k=n>RVP_PIECE ? RVP_PIECE : n;
        RVP_F(RVP_INVAL,void,uint32_t,uint32_t)(a,k);
        a+=k; n-=k;
    }
}
static void z7_rvp_clean(const void *p, uint32_t n)
{
    uint32_t a=(uint32_t)(uintptr_t)p;
    while (n) {
        uint32_t k=n>RVP_PIECE ? RVP_PIECE : n;
        RVP_F(RVP_CLEAN,void,uint32_t,uint32_t)(a,k);
        a+=k; n-=k;
    }
}
static void z7_rvp_sample(uint32_t clip)
{
    if (!z7_rvp_live()) return;
    uint32_t *w=z7_rvp_alloc(RVP_R_SAMPLE,16u+4u*z7_rvp_sample_n);
    if (!w) return;
    ++RVP_H.samples;
    w[2]=(uint32_t)z7_rvp_us(); w[3]=clip;
    uint32_t irq=z7_rvp_irq_off(), live=z7_rvp_live();   /* recording ended since the check above: all ones */
    for (uint32_t i=0;i<z7_rvp_sample_n;++i) w[4u+i]=live ? RVP_W(z7_rvp_sample_addr[i]) : 0xffffffffu;
    z7_rvp_irq_on(irq);
}
/* 64 bytes of completed bank b, a fresh row each time, lines invalidated
 * first (bank memory is written by the sensor DMA only). */
static void z7_rvp_bytes(const struct z7_rvp_geom *g, uint32_t b)
{
    uint32_t h=g->h>>16, row=z7_rvp_row+97u;   /* row 3, then 97 rows on each time, wrapping (no divide helper) */
    while (row>=h) row-=h;
    z7_rvp_row=row;
    uint32_t off=row*g->stride+((g->stride/2u)/192u)*192u, a=g->banks[b]+off;
    if (off+128u>g->stride*h) return;
    struct z7_rvp_bytes *e=z7_rvp_alloc(RVP_R_BYTES,sizeof(*e));
    if (!e) return;
    if (!z7_rvp_live()) { RVP_H.data_used-=sizeof(*e); --RVP_H.records; return; }   /* the record just taken, given back */
    ++RVP_H.byte_samples;
    z7_rvp_inval(a,64u);
    for (uint32_t i=0;i<16u;++i) ((uint32_t *)(void *)e->data)[i]=RVP_W(a+4u*i);
    e->us=(uint32_t)z7_rvp_us(); e->bank=b; e->address=a; e->offset=off; e->row=row;
}
/* The crop: up to 640 x 360 pixels (upstream's first crop size) from the center of completed bank b,
 * rows invalidated first, kept if the index moved at most one step (the
 * next writes go to banks b+1, b+2; bank b is rewritten three steps on) and
 * less than 20 ms passed from just before the index read that saw the change
 * (seen) to the end of the post-copy check: a wrap of all four banks takes three more frame times, 25 ms at
 * 120p, so the index cannot have come round to look unmoved. */
static void z7_rvp_grab(const struct z7_rvp_geom *g, uint32_t b, uint32_t next, uint32_t clip, uint32_t tries, uint64_t seen)
{
    uint32_t w=g->w>>16, h=g->h>>16, cw=w<RVP_CROP_W ? (w&~7u) : RVP_CROP_W, ch=h<RVP_CROP_H ? (h&~1u) : RVP_CROP_H;
    uint32_t x0=((w-cw)/2u)&~7u, y0=((h-ch)/2u)&~1u, row=cw*3u/2u;
    uint32_t src=g->banks[b]+y0*g->stride+x0*3u/2u;
    struct z7_rvp_crop_head *c=(struct z7_rvp_crop_head *)(void *)z7_rvp_crop;
    uint64_t t0=z7_rvp_us();
    if (!z7_rvp_live()) return;   /* the bank is invalidated only while it is a recording frame bank */
    z7_rvp_inval(g->banks[b]+y0*g->stride,ch*g->stride);
    uint32_t *dst=(uint32_t *)(void *)(z7_rvp_crop+RVP_CROP_HEAD);
    for (uint32_t r=0;r<ch;++r) {
        const uint32_t s=src+r*g->stride;
        for (uint32_t i=0;i<row/4u;++i) *dst++=RVP_W(s+4u*i);
    }
    RVP_DMB();
    uint32_t irq=z7_rvp_irq_off(), live=z7_rvp_live(), after=0xffffffffu, bank_now=0, stride_now=0;
    if (live) { after=RVP_W(RVP_PREV+0x74u); bank_now=RVP_W(RVP_PREV+0x50u+4u*b); stride_now=RVP_W(RVP_PREV+0x08u); }
    z7_rvp_irq_on(irq);
    uint64_t t1=z7_rvp_us();   /* after the check: the span covers it */
    uint32_t moved=(after+RVP_SLOTS-next)%RVP_SLOTS;
    uint64_t span=t1-seen;
    uint32_t result=!live ? RVP_C_CHANGED : span>=RVP_CROP_MAX_US ? RVP_C_SLOW :
        after>=RVP_SLOTS || moved>1u ? RVP_C_MOVED :
        (bank_now!=g->banks[b] || stride_now!=g->stride) ? RVP_C_CHANGED : RVP_C_KEPT;
    for (uint32_t i=0;i<RVP_CROP_HEAD/4u;++i) ((uint32_t *)(void *)c)[i]=0;
    c->magic=RVP_CROP_MAGIC; c->version=RVP_CROP_VERSION; c->header_bytes=RVP_CROP_HEAD; c->data_offset=RVP_CROP_HEAD;
    c->data_bytes=row*ch; c->crop_w=cw; c->crop_h=ch; c->row_bytes=row;
    c->src_w=w; c->src_h=h; c->src_stride=g->stride; c->src_format=g->format;
    c->x0=x0; c->y0=y0; c->bank_index=b; c->bank_address=g->banks[b];
    c->clip=clip; c->ms=z7_pn_now(); c->us_lo=(uint32_t)t0; c->us_hi=(uint32_t)(t0>>32);
    c->copy_us=(uint32_t)(t1-t0); c->index_before=next; c->index_after=after; c->tries=tries;
    c->geom_control=g->control; c->sensor_mode=RVP_W(RVP_SENSOR); c->type_word=RVP_W(RVP_TYPE); c->progress_ms=RVP_W(RVP_PROGRESS);
    for (uint32_t i=0;i<8u;++i) c->banks[i]=g->banks[i];
    irq=z7_rvp_irq_off();
    if (live && z7_rvp_live()) for (uint32_t i=0;i<z7_rvp_sample_n && i<64u;++i) c->sample[i]=RVP_W(z7_rvp_sample_addr[i]);
    z7_rvp_irq_on(irq);
    c->log_index=RVP_H.file_index; c->crop_number=RVP_H.crops+1u;
    uint32_t *e=z7_rvp_alloc(RVP_R_CROP,8u+4u*24u);
    if (e) {
        e[2]=result; e[3]=clip; e[4]=tries; e[5]=b; e[6]=g->banks[b]; e[7]=w; e[8]=h; e[9]=g->stride;
        e[10]=x0; e[11]=y0; e[12]=cw; e[13]=ch; e[14]=c->copy_us; e[15]=next; e[16]=after; e[17]=bank_now;
        e[18]=stride_now; e[19]=c->sensor_mode; e[20]=c->type_word; e[21]=c->progress_ms;
        e[22]=span>0xffffffffu ? 0xffffffffu : (uint32_t)span;
    }
    if (result==RVP_C_KEPT) { z7_rvp_crop_pending=1; ++RVP_H.crops; }
}
#ifdef Z7_RAW_REC
/* Part 4, the RAW recorder. */
struct z7_rvp_frame {                    /* one frame written to the RAW file */
    struct z7_rvp_rec r;
    uint32_t seen_us, gap_us, write_us;  /* seen: before the index read that saw the change; gap: from the poll before */
    uint32_t ordinal, actual;            /* record number in the file (offset 4096 + ordinal*3641344), bytes written */
    uint8_t bank, cur, after, flags;     /* bank written, index at seen and after the write (0xFF: not read), RVP_F_* */
    uint32_t result;                     /* write call result */
};
_Static_assert(sizeof(struct z7_rvp_frame)==36,"probe frame");
struct z7_rvp_rf_head {                  /* Z7RF<log digit><n>.RAW offset 0; frame k at header_bytes + k*record_bytes */
    uint32_t magic, version, header_bytes, record_bytes;          /* 0x00 */
    uint32_t w, h, stride, format;                                /* 0x10 */
    uint32_t frame_bytes, clip, log_index, file_number;           /* 0x20 */
    uint32_t sensor_mode, type_word, us_lo, us_hi;                /* 0x30 */
    uint32_t ms, control, period_us, reserved0;                   /* 0x40 */
    uint32_t banks[8];                                            /* 0x50 */
};
static _Alignas(64) uint8_t z7_rvp_rfh[RVP_REC_HEAD];
static uint32_t z7_rvp_rf_fd=0xffffffffu, z7_rvp_rf_frames, z7_rvp_rf_ms, z7_rvp_rf_avg, z7_rvp_rf_stuck;
static struct z7_rvp_geom z7_rvp_rf_g;
static void z7_rvp_name(char *p, const char *stem, uint32_t d1, uint32_t d2, const char *ext);
static uint32_t z7_rvp_exists(const char *p);
/* A frame may go to the card now: recording live (phase 1, movie, stop-pending 0),
 * no capture and no module gate. */
static uint32_t z7_rvp_rec_gate(void)
{
    uint32_t st=z7_rvp_state();
    return z7_rvp_live() && !(st&(RVP_S_CAPTURE|RVP_S_SLOT)) && !(st>>16);
}
static void z7_rvp_rec_close(uint32_t reason)
{
    uint32_t fd=z7_rvp_rf_fd, c=RVP_F(RVP_CLOSE,uint32_t,uint32_t)(fd);   /* one close per file, never retried */
    z7_rvp_rf_fd=0xffffffffu;
    if (c) z7_rvp_rf_stuck=1u;   /* the file may still be open: no more RAW files this power-on */
    if (reason>=RVP_RC_ERROR || c) ++RVP_H.raw_errors;
    z7_rvp_event(RVP_E_RAW_CLOSE,reason,z7_rvp_rf_frames,c,fd);
}
/* Close conditions, checked at every poll and again before every frame write: 0 = go on. */
static uint32_t z7_rvp_rec_limits(void)
{
    if (!z7_rvp_rec_gate()) return z7_rvp_live() ? RVP_RC_GATE : RVP_RC_END;
    if (RVP_H.data_used+RVP_REC_LOG_RESERVE>RVP_DATA) return RVP_RC_LOGFULL;   /* room kept for the events and samples to the end */
    if (z7_pn_now()-z7_rvp_rf_ms>=RVP_REC_MAX_MS) return RVP_RC_TIME;
    return 0;
}
/* 1080p, armed: create the clip's file and write its header; 1 = recording. */
static uint32_t z7_rvp_rec_open(const struct z7_rvp_geom *g, uint32_t clip, uint32_t period_us)
{
    if (!z7_rvp_named) { z7_rvp_event(RVP_E_RAW_OPEN,clip,0,RVP_RO_UNNAMED,0); return 0; }
    if (z7_rvp_rf_stuck) { z7_rvp_event(RVP_E_RAW_OPEN,clip,0,RVP_RO_STUCK,0); return 0; }
    if (RVP_H.raw_clips>=RVP_REC_MAX_CLIPS) { z7_rvp_event(RVP_E_RAW_OPEN,clip,0,RVP_RO_CLIPS,0); return 0; }
    if ((g->w>>16)!=RVP_REC_W || (g->h>>16)!=RVP_REC_H || g->stride!=RVP_REC_STRIDE) return 0;   /* not 1080p: probe only */
    if (RVP_W(RVP_MEDIA+8u)!=RVP_XQD_OPS || RVP_W(RVP_XQD_OPS+0x0cu)!=RVP_XQD_WRITE_OP) {   /* XQD only: the DMA path mapped */
        z7_rvp_event(RVP_E_RAW_OPEN,clip,0,RVP_RO_MEDIA,RVP_W(RVP_MEDIA+8u)); return 0;
    }
    if (RVP_H.data_used+4u*RVP_REC_LOG_RESERVE>RVP_DATA) { z7_rvp_event(RVP_E_RAW_OPEN,clip,0,RVP_RO_LOG,RVP_H.data_used); return 0; }
    for (uint32_t i=0;i<RVP_SLOTS;++i)
        if (g->banks[i]+RVP_REC_BYTES>RVP_SLOT_END || !z7_rvp_identity(g->banks[i],RVP_REC_BYTES)) {
            z7_rvp_event(RVP_E_RAW_OPEN,clip,0,RVP_RO_GEOM,g->banks[i]); return 0;
        }
    char p[20];
    uint32_t n=++RVP_H.raw_clips;
    z7_rvp_name(p,"A:\\Z7RF",'0'+RVP_H.file_index,'0'+n,"RAW");
    if (!z7_rvp_rec_gate()) { z7_rvp_event(RVP_E_RAW_OPEN,clip,n,RVP_RO_GATE,0); return 0; }
    if (z7_rvp_exists(p)) { z7_rvp_event(RVP_E_RAW_OPEN,clip,n,RVP_RO_EXISTS,0); return 0; }
    struct z7_rvp_rf_head *h=(struct z7_rvp_rf_head *)(void *)z7_rvp_rfh;
    for (uint32_t i=0;i<RVP_REC_HEAD/4u;++i) ((uint32_t *)(void *)z7_rvp_rfh)[i]=0;
    uint64_t us=z7_rvp_us();
    h->magic=RVP_REC_MAGIC; h->version=RVP_REC_VERSION; h->header_bytes=RVP_REC_HEAD; h->record_bytes=RVP_REC_BYTES;
    h->w=RVP_REC_W; h->h=RVP_REC_H; h->stride=RVP_REC_STRIDE; h->format=g->format;
    h->frame_bytes=RVP_REC_STRIDE*RVP_REC_H; h->clip=clip; h->log_index=RVP_H.file_index; h->file_number=n;
    h->sensor_mode=RVP_W(RVP_SENSOR); h->type_word=RVP_W(RVP_TYPE); h->us_lo=(uint32_t)us; h->us_hi=(uint32_t)(us>>32);
    h->ms=z7_pn_now(); h->control=g->control; h->period_us=period_us;
    for (uint32_t i=0;i<8u;++i) h->banks[i]=g->banks[i];
    z7_rvp_clean(z7_rvp_rfh,RVP_REC_HEAD);
    if (!z7_rvp_rec_gate()) { z7_rvp_event(RVP_E_RAW_OPEN,clip,n,RVP_RO_GATE,0); return 0; }
    uint32_t fd=RVP_F(RVP_CREATE,uint32_t,const char *,uint32_t)(p,0);
    if ((int32_t)fd<0) { ++RVP_H.raw_errors; z7_rvp_event(RVP_E_RAW_OPEN,clip,n,RVP_RO_CREATE,fd); return 0; }
    z7_rvp_rf_fd=fd; z7_rvp_rf_frames=0; z7_rvp_rf_g=*g; z7_rvp_rf_ms=z7_pn_now(); z7_rvp_rf_avg=0;
    if (!z7_rvp_rec_gate()) {   /* the create may have waited through a stop or a capture: closed empty */
        z7_rvp_event(RVP_E_RAW_OPEN,clip,n,RVP_RO_GATE,1u);
        z7_rvp_rec_close(z7_rvp_live() ? RVP_RC_GATE : RVP_RC_END);
        return 0;
    }
    uint32_t actual=0, r=RVP_F(RVP_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,z7_rvp_rfh,RVP_REC_HEAD,&actual);
    if (r || actual!=RVP_REC_HEAD) {
        z7_rvp_event(RVP_E_RAW_OPEN,clip,n,RVP_RO_HEAD,r ? r : actual);
        z7_rvp_rec_close(RVP_RC_WRITE);
        return 0;
    }
    z7_rvp_event(RVP_E_RAW_OPEN,clip,n,RVP_RO_OK,period_us);
    return 1;
}
/* The bank completed before index cur, to the file in one call; 0 = go on,
 * else the reason to close. moved: index steps since the poll before. */
static uint32_t z7_rvp_rec_frame(uint32_t cur, uint32_t moved, uint64_t seen, uint64_t prev_seen)
{
    struct z7_rvp_geom g;
    uint32_t c=(cur+RVP_SLOTS-1u)%RVP_SLOTS;
    if (!z7_rvp_geom(&g)) return z7_rvp_live() ? RVP_RC_GEOM : RVP_RC_END;
    if (g.index!=cur) { ++RVP_H.raw_dropped; return 0; }   /* moved on since the poll: this frame skipped */
    if (g.w!=z7_rvp_rf_g.w || g.h!=z7_rvp_rf_g.h || g.stride!=z7_rvp_rf_g.stride || g.format!=z7_rvp_rf_g.format) return RVP_RC_GEOM;
    for (uint32_t i=0;i<8u;++i) if (g.banks[i]!=z7_rvp_rf_g.banks[i]) return RVP_RC_GEOM;
    uint32_t why=z7_rvp_rec_limits();
    if (why) return why;
    uint32_t actual=0;
    uint64_t t0=z7_rvp_us();
    uint32_t r=RVP_F(RVP_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(z7_rvp_rf_fd,
        (const void *)(uintptr_t)g.banks[c],RVP_REC_BYTES,&actual);
    uint64_t t1=z7_rvp_us();
    uint32_t irq=z7_rvp_irq_off(), live=z7_rvp_live(), after=live ? RVP_W(RVP_PREV+0x74u) : 0xffu;
    z7_rvp_irq_on(irq);
    uint64_t t2=z7_rvp_us();   /* after the re-read: within 90 ms of the poll before, the index cannot have turned round */
    uint32_t flags=moved>1u ? RVP_F_SKIP : 0u, dt=t1-t0>0xffffffffu ? 0xffffffffu : (uint32_t)(t1-t0);
    if (!live) flags|=RVP_F_ENDED;
    else if (after>=RVP_SLOTS || (after+RVP_SLOTS-cur)%RVP_SLOTS>=3u) flags|=RVP_F_TORN;
    if (prev_seen && t2-prev_seen>=RVP_REC_LATE_US) flags|=RVP_F_LATE;
    struct z7_rvp_frame *e=z7_rvp_alloc(RVP_R_FRAME,sizeof(*e));
    if (e) {
        e->seen_us=(uint32_t)seen; e->gap_us=prev_seen ? (uint32_t)(seen-prev_seen) : 0u; e->write_us=dt;
        e->ordinal=z7_rvp_rf_frames; e->actual=actual;
        e->bank=(uint8_t)c; e->cur=(uint8_t)cur; e->after=(uint8_t)after; e->flags=(uint8_t)flags; e->result=r;
    }
    ++z7_rvp_rf_frames; ++RVP_H.raw_frames;
    if (flags&RVP_F_TORN) ++RVP_H.raw_torn;
    if (flags&RVP_F_LATE) ++RVP_H.raw_late;
    if (dt>RVP_H.raw_max_write_us) RVP_H.raw_max_write_us=dt;
    /* Moving average of the write time from the third write: the first writes of a new file are
     * slow (camera run 1: 74 and 41.5 ms, then 10-19 ms); seeding the average with them closed
     * every file at frame 8. STALL below still bounds every write, these included. */
    if (z7_rvp_rf_frames>RVP_REC_WARM)
        z7_rvp_rf_avg=z7_rvp_rf_frames==RVP_REC_WARM+1u ? dt : z7_rvp_rf_avg-z7_rvp_rf_avg/8u+dt/8u;
    if (r) return RVP_RC_WRITE;
    if (actual!=RVP_REC_BYTES) return RVP_RC_SHORT;
    if (dt>RVP_REC_STALL_US) return RVP_RC_STALL;   /* one slow call: no more RAW this clip */
    if (z7_rvp_rf_frames>=RVP_REC_WARM+8u && z7_rvp_rf_avg>RVP_REC_SLOW_US) return RVP_RC_SLOW;   /* the card is not keeping up: leave it to Nikon */
    if (z7_rvp_rf_frames>=RVP_REC_MAX_FRAMES) return RVP_RC_CAP;
    return 0;
}
#endif
/* One clip, from the worker: until the phase byte is 0 again. */
static void z7_rvp_clip(uint32_t st)
{
    uint32_t start=z7_pn_now(), clip=++RVP_H.clips;
    z7_rvp_pstop0=RVP_W(RVP_PSTOP);
    z7_rvp_event(RVP_E_REC_START,clip,st,RVP_W(RVP_PROGRESS),RVP_W(RVP_SENSOR));
    z7_rvp_event(RVP_E_PSTOP,clip,z7_rvp_pstop0,0,0);
    z7_rvp_snap(RVP_SNAP_REC_START,clip);
    uint32_t mmio=z7_rvp_mmio_ok();
    if (mmio) RVP_H.flags|=RVP_MMIO_OK;
    else z7_rvp_event(RVP_E_NO_MMIO,clip,RVP_H.l1_mmio,0,0);
    uint32_t samples=0, last_sample=start, last_yield=start, last_poll=start, idx=0xffffffffu;
    uint32_t nindex=0, nbytes=0, changes=0, tries=0, reason=0, gap=0;
    uint32_t rawst=0;   /* RAW recorder: 0 not armed, 1 writing, 2 done for this clip (always 0 without Z7_RAW_REC) */
#ifdef Z7_RAW_REC
    uint32_t narm=0, arm_gap=0;   /* longest read-to-read bound while arming (from before one read to after the next) */
    uint64_t arm_us=0, prev_seen=0;
#endif
#ifdef Z7_RAW_REC_MENU
    if (z7_rvm_menu || !(z7_rvm_on&1u)) {   /* the Movie shooting menu row is OFF (or not published) as the clip starts */
        rawst=2u; tries=RVP_CROP_TRIES;     /* no RAW file and no crop for this clip */
        z7_rvp_event(RVP_E_RAW_OPEN,clip,0,RVP_RO_OFF,z7_rvm_menu);
    }
#endif
    struct z7_rvp_geom g;
    for (;;) {
        uint32_t t=z7_pn_now();
        if (t-last_poll>gap) gap=t-last_poll;
        last_poll=t;
        uint32_t ph=RVP_B(RVP_PHASE);
        if (!RVP_B(RVP_MOVIE)) { reason=RVP_END_MOVIE; break; }
        if (!ph) { reason=RVP_END_IDLE; break; }
        if (z7_rvp_gates()) { reason=RVP_END_GATE; break; }
        if (t-start>=RVP_CLIP_MAX_MS) { reason=RVP_END_LONG; break; }
        z7_rvp_rec_ms=t;
        uint64_t seen=ph==1u && mmio ? z7_rvp_us() : 0u;   /* before the read: a change seen now happened after this */
        uint32_t irq=z7_rvp_irq_off(), live=ph==1u && mmio && z7_rvp_live(), cur=live ? RVP_W(RVP_PREV+0x74u) : 0u;
        z7_rvp_irq_on(irq);
#ifdef Z7_RAW_REC
        uint64_t done=live ? z7_rvp_us() : 0u;   /* the index read happened between seen and done */
        if (rawst==1u) {   /* recording stopping, a capture, a gate, the time cap or the log: closed right away */
            uint32_t why=live ? z7_rvp_rec_limits() : RVP_RC_END;
            if (why) { z7_rvp_rec_close(why); rawst=2u; }
        }
        if (live && prev_seen && done-prev_seen>arm_gap) arm_gap=done-prev_seen>0xffffffffu ? 0xffffffffu : (uint32_t)(done-prev_seen);
#endif
        if (live) {
            if (cur!=idx) {
                uint32_t prim=0, addr=0, cursor=0, status=0;
                irq=z7_rvp_irq_off();
                if (z7_rvp_live()) { prim=RVP_W(RVP_PRIM+0x74u); addr=RVP_W(RVP_PREV+0x78u); cursor=RVP_W(RVP_PREV+0x7cu); status=RVP_W(RVP_PREV+0x70u); }
                z7_rvp_irq_on(irq);
                uint32_t prev=idx; idx=cur; ++changes; ++RVP_H.index_events;
                uint32_t skip=prev<RVP_SLOTS && cur<RVP_SLOTS && cur!=(prev+1u)%RVP_SLOTS;
                if (skip) ++RVP_H.index_skips;
                if (rawst!=1u && nindex<RVP_CLIP_INDEX) {   /* FRAME records instead while writing RAW */
                    struct z7_rvp_index *e=z7_rvp_alloc(RVP_R_INDEX,sizeof(*e));
                    if (e) {
                        ++nindex;
                        e->us=(uint32_t)seen; e->prev=(uint8_t)prev; e->now=(uint8_t)cur;
                        e->primary=(uint8_t)prim; e->flags=(uint8_t)skip;
                        e->address=addr; e->cursor=cursor; e->status=status;
                    }
                }
                if (prev<RVP_SLOTS && !skip && z7_rvp_geom(&g) && g.index==cur) {
                    ++RVP_H.valid_frames;
                    if (nbytes<RVP_CLIP_BYTES && (changes<=32u || !(changes%RVP_BYTES_EVERY))) { ++nbytes; z7_rvp_bytes(&g,prev); }
                    if (rawst!=1u && !z7_rvp_crop_pending && RVP_H.crops<RVP_MAX_CROPS && tries<RVP_CROP_TRIES &&
                        t-start>=RVP_CROP_AFTER_MS) z7_rvp_grab(&g,prev,cur,clip,++tries,seen);
                }
#ifdef Z7_RAW_REC
                if (rawst==0u && prev<RVP_SLOTS && t-start>=RVP_REC_AFTER_MS) {   /* arming: 8 single steps, reads 20 ms apart at most */
                    if (skip || !narm || arm_gap>RVP_REC_ARM_GAP_US) { narm=1u; arm_us=done; arm_gap=0; }
                    else if (++narm>RVP_REC_ARM) {   /* 8 frames: from before done at the first change to after the poll before this one */
                        uint32_t per=prev_seen>arm_us ? (uint32_t)((prev_seen-arm_us)/RVP_REC_ARM) : 0u;
                        if (per<RVP_REC_MIN_US) { rawst=2u; z7_rvp_event(RVP_E_RAW_OPEN,clip,0,RVP_RO_RATE,per); }
                        else rawst=z7_rvp_geom(&g) && z7_rvp_rec_open(&g,clip,per) ? 1u : 2u;
                    }
                }
                else if (rawst==1u && prev<RVP_SLOTS) {
                    uint32_t moved=(cur+RVP_SLOTS-prev)%RVP_SLOTS;
                    if (!moved) moved=RVP_SLOTS;
                    if (moved>1u) RVP_H.raw_dropped+=moved-1u;
                    uint32_t why=z7_rvp_rec_frame(cur,moved,seen,prev_seen);
                    if (why) { z7_rvp_rec_close(why); rawst=2u; }
                }
#endif
            }
#ifdef Z7_RAW_REC
            prev_seen=seen;
#endif
            uint32_t every=samples<RVP_FAST_N ? RVP_FAST_MS : RVP_SLOW_MS;
            if (samples<RVP_CLIP_SAMPLES && (!samples || t-last_sample>=every)) { ++samples; last_sample=t; z7_rvp_sample(clip); }
        }
        if (rawst!=1u && t-last_yield>=RVP_YIELD_MS) { z7_rvp_yield(); last_yield=z7_pn_now(); }   /* 1 s after they finish, as the host; not while a RAW file is open */
        z7_rvp_sleep(1u);
    }
#ifdef Z7_RAW_REC
    if (rawst==1u) z7_rvp_rec_close(reason==RVP_END_GATE ? RVP_RC_GATE : RVP_RC_END);
#endif
    if (gap>RVP_H.max_poll_gap_ms) RVP_H.max_poll_gap_ms=gap;
    z7_rvp_snap(RVP_SNAP_REC_END,clip);
    z7_rvp_event(RVP_E_REC_END,clip,reason,z7_pn_now()-start,changes);
    z7_rvp_rec_ms=z7_pn_now();
}
/* Files. */
static void z7_rvp_name(char *p, const char *stem, uint32_t d1, uint32_t d2, const char *ext)
{
    uint32_t n=0;
    for (;*stem;++stem) p[n++]=*stem;
    if (d1) p[n++]=(char)d1;
    if (d2) p[n++]=(char)d2;
    p[n++]='.';
    for (;*ext;++ext) p[n++]=*ext;
    p[n]=0;
}
static uint32_t z7_rvp_exists(const char *p)
{
    uint32_t fd=RVP_F(RVP_OPEN,uint32_t,const char *,uint32_t,uint32_t)(p,0,0);
    if ((int32_t)fd<0) return 0;
    RVP_F(RVP_CLOSE,uint32_t,uint32_t)(fd);
    return 1;
}
static uint32_t z7_rvp_delete(const char *p) { return RVP_F(RVP_DELETE,uint32_t,const char *)(p); }
/* No press, capture or recording right now (checked again before every
 * card call outside the benchmark). */
static uint32_t z7_rvp_card_ok(void) { return !(z7_rvp_state()&RVP_S_ACTIVE); }
/* create, write in 256 KiB calls (camera-proven size), close; 0 = written.
 * A press, capture or recording seen before create returns RVP_PUT_GATED
 * (nothing made); seen before a later write, RVP_PUT_CUT (the file is closed
 * short). */
enum { RVP_PUT_GATED=0x52565047u /* "GPVR": nothing created */, RVP_PUT_CUT=0x54554356u /* "VCUT": file closed short */ };
static uint32_t z7_rvp_put(const char *p, const void *buf, uint32_t bytes)
{
    z7_rvp_clean(buf,bytes);
    if (!z7_rvp_card_ok()) return RVP_PUT_GATED;
    uint32_t fd=RVP_F(RVP_CREATE,uint32_t,const char *,uint32_t)(p,0), r=0;
    if ((int32_t)fd<0) return fd ? fd : 1u;
    const uint8_t *b=buf;
    for (uint32_t done=0;done<bytes && !r;) {
        uint32_t k=bytes-done>RVP_PIECE ? RVP_PIECE : bytes-done, actual=0;
        if (!z7_rvp_card_ok()) { r=RVP_PUT_CUT; break; }
        r=RVP_F(RVP_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,b+done,k,&actual);
        if (!r && actual!=k) r=1u;
        done+=k;
    }
    uint32_t closed=RVP_F(RVP_CLOSE,uint32_t,uint32_t)(fd);
    if (!r && closed) r=closed;
    return r;
}
#ifdef Z7_RAW_REC_MENU
/* RAW movie recording (raw_movie_menu.h) on the card: the marker file
 * A:\Z7RAW.ON, present = ON. Read once with the log name; a toggle made
 * before that read wins. Written or deleted once the value has held for
 * RVM_SETTLE_MS, only when the card is free, at most RVM_MAX_ERRORS failures. */
#define RVM_FILE "A:\\Z7RAW.ON"
enum { RVM_SETTLE_MS=1000u, RVM_MAX_ERRORS=3u, RVM_READ=1u, RVM_SAVED=2u };
static uint32_t z7_rvm_loaded, z7_rvm_saved, z7_rvm_seen, z7_rvm_seen_ms, z7_rvm_errors;
static _Alignas(64) char z7_rvm_text[64]="Z7 RAW movie recording is ON. \r\n";
_Static_assert(sizeof("Z7 RAW movie recording is ON. \r\n")==33u,"marker text: 32 bytes");
static void z7_rvm_load(uint32_t now)
{
    if (z7_rvm_loaded) return;
    uint32_t on=z7_rvp_exists(RVM_FILE);
    if (!z7_rvm_toggles) z7_rvm_on=on;
    z7_rvm_loaded=1; z7_rvm_saved=on; z7_rvm_seen=z7_rvm_on&1u; z7_rvm_seen_ms=now;
    z7_rvp_event(RVP_E_RAW_SETTING,RVM_READ,on,z7_rvm_on&1u,z7_rvm_menu);
}
static uint32_t z7_rvm_due(uint32_t now)
{
    if (!z7_rvm_loaded || z7_rvm_errors>=RVM_MAX_ERRORS) return 0;
    uint32_t on=z7_rvm_on&1u;
    if (on!=z7_rvm_seen) { z7_rvm_seen=on; z7_rvm_seen_ms=now; return 0; }
    return on!=z7_rvm_saved && now-z7_rvm_seen_ms>=RVM_SETTLE_MS;
}
static void z7_rvm_sync(void)
{
    uint32_t on=z7_rvm_seen, r;
    if (on) r=z7_rvp_put(RVM_FILE,z7_rvm_text,32u);
    else { r=z7_rvp_delete(RVM_FILE); if (r && !z7_rvp_exists(RVM_FILE)) r=0; }
    if (r==RVP_PUT_GATED) return;   /* nothing made: the next free tick */
    if (r) ++z7_rvm_errors; else z7_rvm_saved=on;
    z7_rvp_event(RVP_E_RAW_SETTING,RVM_SAVED,on,r,z7_rvm_toggles);
}
#endif
static uint32_t z7_rvp_pick(void)
{
    for (uint32_t k=0;k<RVP_NAMES;++k) {
        z7_rvp_name(z7_rvp_path,"A:\\Z7RVP",k ? '0'+k : 0u,0u,"DAT");
        if (!z7_rvp_exists(z7_rvp_path)) { RVP_H.file_index=k; z7_rvp_named=1; RVP_H.flags|=RVP_NAMED; return 1; }
    }
    z7_rvp_path[0]=0;
    return 0;
}
static void z7_rvp_write(uint32_t now)
{
    if (RVP_H.saves+RVP_H.save_errors>=RVP_MAX_SAVES) return;
    uint64_t us=z7_rvp_us();
    RVP_H.now_ms=now; RVP_H.now_us_lo=(uint32_t)us; RVP_H.now_us_hi=(uint32_t)(us>>32);
    RVP_H.file_bytes=sizeof(RVP_H)+RVP_H.data_used;
    RVP_H.last_save_ms=now; z7_rvp_dirty=0;
    if (RVP_H.saves+RVP_H.save_errors+1u>=RVP_MAX_SAVES) RVP_H.flags|=RVP_SAVES_USED;
    if (z7_rvp_put(z7_rvp_path,&z7_rvp_file,RVP_H.file_bytes)) { ++RVP_H.save_errors; z7_rvp_dirty=1; }
    else ++RVP_H.saves;
}
/* Periodic saves 15 s apart; force (the first save, benchmark start and
 * end, after a crop) skips only the spacing, never the card checks. */
static void z7_rvp_save(uint32_t now, uint32_t st, uint32_t force)
{
    if (!z7_rvp_named || RVP_H.saves+RVP_H.save_errors>=RVP_MAX_SAVES || !z7_rvp_dirty) return;
    if (!force && now-RVP_H.last_save_ms<RVP_SAVE_GAP_MS) return;
    if (z7_rvp_card_block(st,now) || !z7_rvp_quiet(now)) return;
    z7_rvp_write(now);
}
/* The crop file, after recording: A:\Z7RC<log digit><n>.RAW, never over an
 * existing file. */
static void z7_rvp_crop_write(void)
{
    char p[20];
    struct z7_rvp_crop_head *c=(struct z7_rvp_crop_head *)(void *)z7_rvp_crop;
    z7_rvp_name(p,"A:\\Z7RC",'0'+RVP_H.file_index,'0'+c->crop_number,"RAW");
    if (z7_rvp_exists(p)) { z7_rvp_crop_pending=0; z7_rvp_crop_waits=0; z7_rvp_event(RVP_E_CROP_SKIP,c->crop_number,0,0,0); return; }
    c->log_index=RVP_H.file_index;   /* the log named by now, as in the file name */
    uint64_t t0=z7_rvp_us();
    uint32_t r=z7_rvp_put(p,z7_rvp_crop,RVP_CROP_HEAD+c->data_bytes);
    if (r==RVP_PUT_GATED && ++z7_rvp_crop_waits<3u) {   /* nothing made: the worker tries again when the card is free */
        z7_rvp_event(RVP_E_CROP_WAIT,c->crop_number,z7_rvp_crop_waits,0,0);
        return;
    }
    z7_rvp_crop_pending=0; z7_rvp_crop_waits=0;
    if (r) ++RVP_H.crop_errors; else ++RVP_H.crop_files;   /* RVP_PUT_CUT: a short file, given up */
    z7_rvp_event(RVP_E_CROP_FILE,c->crop_number,r,RVP_CROP_HEAD+c->data_bytes,(uint32_t)(z7_rvp_us()-t0));
}
/* Benchmark. */
struct z7_rvp_phase_def { uint32_t call, calls, bank; };
static const struct z7_rvp_phase_def z7_rvp_phase_def[RVP_BENCH_PHASES]={
    {0x200000u,8u,0u},    /* warm: 16 MiB */
    {0x20000u,256u,0u},   /* 128 KiB x 256 = 32 MiB */
    {0x40000u,128u,0u},   /* 256 KiB */
    {0x80000u,64u,0u},    /* 512 KiB */
    {0x100000u,32u,0u},   /* 1 MiB */
    {0x200000u,16u,0u},   /* 2 MiB */
    {0x200000u,128u,0u},  /* sustained: 256 MiB */
    {3641344u,30u,1u},    /* 1080p frame record (64 + 3120 x 1166, 4 KiB rounded) x 30, from the slots */
    {12398592u,8u,1u}     /* 4K frame record (64 + 5744 x 2158, 4 KiB rounded) x 8, from the slots */
};
static uint32_t z7_rvp_bench_gate(void)
{
    uint32_t st=z7_rvp_state();
    return (st&(RVP_S_ACTIVE|RVP_S_MOVIE)) || (st>>16) ? st|0x80000000u : 0u;
}
static uint32_t z7_rvp_bench_phase(uint32_t p, const uint8_t *buf)
{
    const struct z7_rvp_phase_def *d=&z7_rvp_phase_def[p];
    struct z7_rvp_bench *e=z7_rvp_alloc(RVP_R_BENCH,sizeof(*e)+4u*d->calls);
    if (!e) return RVP_B_MEM;
    uint32_t *us=(uint32_t *)(void *)(e+1);
    char path[20];
    z7_rvp_name(path,"A:\\Z7RVB",'1'+p,0u,"DAT");
    e->phase=p; e->call_bytes=d->call; e->calls=d->calls; e->source=d->bank;
    e->fd=0xffffffffu; e->close_r=0xffffffffu; e->delete_r=0xffffffffu; e->fail_call=0xffffffffu;
    e->start_ms=z7_pn_now();
    uint64_t t=z7_rvp_us();
    e->start_us_lo=(uint32_t)t; e->start_us_hi=(uint32_t)(t>>32);
    uint32_t result=0, g=z7_rvp_bench_gate();
    if (g) { e->result=RVP_B_GATE; e->fail_ret=g; return RVP_B_GATE; }
    uint32_t fd=RVP_F(RVP_CREATE,uint32_t,const char *,uint32_t)(path,0);
    e->create_us=(uint32_t)(z7_rvp_us()-t); e->fd=fd;
    if ((int32_t)fd<0) { e->result=RVP_B_CREATE; return RVP_B_CREATE; }
    for (uint32_t i=0;i<d->calls;++i) {
        g=z7_rvp_bench_gate();
        if (g) { result=RVP_B_GATE; e->fail_call=i; e->fail_ret=g; break; }
        const void *src=d->bank ? (const void *)(uintptr_t)(RVP_SLOT0+(i%RVP_SLOTS)*RVP_SLOT_STRIDE) : (const void *)buf;
        uint32_t actual=0;
        uint64_t a=z7_rvp_us();
        uint32_t r=RVP_F(RVP_WRITE,uint32_t,uint32_t,const void *,uint32_t,uint32_t *)(fd,src,d->call,&actual);
        uint64_t dt=z7_rvp_us()-a;
        us[i]=dt>0xffffffffu ? 0xffffffffu : (uint32_t)dt; e->calls_done=i+1u;
        if (r || actual!=d->call) { result=r ? RVP_B_WRITE : RVP_B_SHORT; e->fail_call=i; e->fail_ret=r; e->fail_actual=actual; break; }
        if (dt>RVP_STALL_US) { result=RVP_B_STALL; e->fail_call=i; break; }
    }
    t=z7_rvp_us();
    e->close_r=RVP_F(RVP_CLOSE,uint32_t,uint32_t)(fd);
    e->close_us=(uint32_t)(z7_rvp_us()-t);
    if (!result && e->close_r) result=RVP_B_CLOSE;
    t=z7_rvp_us();
    if (!z7_rvp_card_ok()) e->delete_r=0xfffffffeu;   /* press, capture or recording now: left for the next attempt or the restore script */
    else e->delete_r=z7_rvp_delete(path);
    e->delete_us=(uint32_t)(z7_rvp_us()-t);
    if (!result && e->delete_r==0xfffffffeu) result=RVP_B_GATE;
    if (!result && e->delete_r) result=RVP_B_DELETE;
    t=z7_rvp_us();
    e->end_us_lo=(uint32_t)t; e->end_us_hi=(uint32_t)(t>>32); e->end_ms=z7_pn_now();
    e->result=result ? result : RVP_B_PASS;
    return result;
}
static void z7_rvp_trigger_del(void)
{
    z7_rvp_trigger_due=0;
    RVP_H.trigger_delete=z7_rvp_delete("A:\\Z7RVB.RUN");
    z7_rvp_event(RVP_E_TRIGGER_DELETE,RVP_H.trigger_delete,0,0,0);
}
static void z7_rvp_bench(void)
{
    uint32_t start=z7_pn_now(), result=RVP_B_PASS, last_yield=start;
    ++RVP_H.bench_attempts; RVP_H.bench_phases=0;
    z7_rvp_snap(RVP_SNAP_BENCH,0);
    for (uint32_t k=1;k<=RVP_BENCH_PHASES;++k) {   /* leftovers of an attempt cut short by power-off */
        char p[20];
        z7_rvp_name(p,"A:\\Z7RVB",'0'+k,0u,"DAT");
        if (!z7_rvp_card_ok() || !z7_rvp_exists(p)) continue;
        z7_rvp_event(RVP_E_LEFTOVER,k,z7_rvp_card_ok() ? z7_rvp_delete(p) : 0xfffffffeu,0,0);
    }
    void *raw=RVP_F(RVP_ALLOC,void *,uint32_t,uint32_t)(RVP_BENCH_BUF+192u,0);
    if (!raw) result=RVP_B_MEM;
    else {
        uint8_t *buf=(uint8_t *)(((uintptr_t)raw+63u)&~(uintptr_t)63u);
        uint32_t x=0x2545f491u;
        for (uint32_t i=0;i<RVP_BENCH_BUF/4u;++i) { x^=x<<13; x^=x>>17; x^=x<<5; ((uint32_t *)(void *)buf)[i]=x; }
        z7_rvp_clean(buf,RVP_BENCH_BUF);
        RVP_H.bank_map_ok=z7_rvp_identity(RVP_SLOT0,RVP_SLOT_END-RVP_SLOT0);
        for (uint32_t p=0;p<RVP_BENCH_PHASES && result==RVP_B_PASS;++p) {
            if (z7_rvp_phase_def[p].bank && !RVP_H.bank_map_ok) { result=RVP_B_NO_BANK_MAP; break; }
            uint32_t r=z7_rvp_bench_phase(p,buf);
            if (r) result=r; else RVP_H.bench_phases=p+1u;
            if (z7_pn_now()-last_yield>=RVP_YIELD_MS) { z7_rvp_yield(); last_yield=z7_pn_now(); }
        }
        RVP_F(RVP_FREE,void,void *)(raw);
    }
    RVP_H.bench_result=result; RVP_H.bench_ms=z7_pn_now()-start;
    z7_rvp_event(RVP_E_BENCH_END,result,RVP_H.bench_phases,RVP_H.bench_ms,RVP_H.bench_attempts);
    if (result!=RVP_B_GATE || RVP_H.bench_attempts>=RVP_BENCH_TRIES) {
        z7_rvp_armed=0; RVP_H.flags|=RVP_BENCH_DONE;
        if (result!=RVP_B_GATE) {   /* once per card: finished or failed */
            if (z7_rvp_card_ok()) z7_rvp_trigger_del();
            else z7_rvp_trigger_due=1;   /* deleted by the worker once the card is free */
        }
    }
    z7_rvp_announced=0; z7_rvp_bs_logged=0;
}
static void z7_rvp_start(uint32_t now)
{
    z7_rvp_started=1;
    struct z7_rvp_header *h=&RVP_H;
    h->magic=RVP_MAGIC; h->version=RVP_VERSION; h->header_bytes=sizeof(*h);
    h->data_offset=sizeof(*h); h->data_size=RVP_DATA; h->boot_ms=now;
    if (!z7_rvp_native_ok()) { z7_rvp_off=1; h->flags|=RVP_OFF; return; }
    h->flags|=RVP_NATIVE;
    uint64_t us=z7_rvp_us();
    h->boot_us_lo=(uint32_t)us; h->boot_us_hi=(uint32_t)(us>>32);
    z7_rvp_rec_ms=now-RVP_REC_QUIET_MS; z7_rvp_busy_ms=now;
    z7_rvp_tables();
    z7_rvp_snap(RVP_SNAP_LOAD,0);
    uint32_t cpsr;
    __asm__ volatile("mrs %0, cpsr" : "=r"(cpsr));
    h->cpsr=cpsr;   /* mode bits: in user mode (0x10) cpsid/cpsie would do nothing */
    z7_rvp_event(RVP_E_CPU,cpsr,0,0,0);
}
/* Resident worker only, after Nikon's and our other worker steps. */
__attribute__((noinline,used)) static void z7_rvp_worker(void)
{
    uint32_t now=z7_pn_now();
    if (!z7_rvp_started) { z7_rvp_start(now); return; }
    if (z7_rvp_off) return;                      /* firmware mismatch: no reads, no calls */
    ++RVP_H.ticks;
    uint32_t st=z7_rvp_state(), phase=(st&RVP_S_PHASE)!=0u, busy=(st&(RVP_S_ACTIVE|RVP_S_MOVIE)) || (st>>16);
    if (phase || z7_rvp_was_phase) z7_rvp_rec_ms=now;   /* also the first tick after: the 5 s count from when it was seen ended */
    if (busy || z7_rvp_was_busy) z7_rvp_busy_ms=now;    /* the same for the 6 s before the benchmark */
    z7_rvp_was_phase=phase; z7_rvp_was_busy=busy;
    uint32_t movie=(st&RVP_S_MOVIE)!=0u;
    if (movie!=z7_rvp_movie) {
        z7_rvp_movie=movie;
        z7_rvp_event(RVP_E_MOVIE,movie,st,RVP_W(RVP_SENSOR),RVP_W(RVP_MODEB));
        if (movie) { ++RVP_H.movie_entries; z7_rvp_snap(RVP_SNAP_MOVIE,0); }
    }
    if (!(st&RVP_S_PHASE)) z7_rvp_latch=0;
    if ((st&RVP_S_REC) && movie && !z7_rvp_latch) {   /* one probe session per clip */
        z7_rvp_latch=1;
        if (now-RVP_H.boot_ms<RVP_BOOT_MS) ++RVP_H.early_ticks;
        else if (st>>16) { ++RVP_H.gated_clips; z7_rvp_event(RVP_E_GATED,st,0,0,0); }
        else { z7_rvp_clip(st); return; }
    }
    if (!z7_rvp_named) {                         /* named, trigger looked up, then the first save */
        if (now-RVP_H.boot_ms<RVP_BOOT_MS || z7_rvp_card_block(st,now)) return;
#ifdef Z7_RAW_REC_MENU
        z7_rvm_load(now);
#endif
        if (!z7_rvp_pick()) { z7_rvp_off=1; RVP_H.flags|=RVP_NO_NAME; return; }
        z7_rvp_armed=z7_rvp_exists("A:\\Z7RVB.RUN");
        if (z7_rvp_armed) RVP_H.flags|=RVP_TRIGGER;
        z7_rvp_event(RVP_E_TRIGGER,z7_rvp_armed,0,0,0);
        z7_rvp_marker=1;
    }
    if (z7_rvp_marker) {
        if (z7_rvp_card_block(st,now) || !z7_rvp_quiet(now)) return;
        z7_rvp_marker=0; RVP_H.marker_ms=now; z7_rvp_save(now,st,1);
        return;
    }
    if (z7_rvp_trigger_due) {                    /* benchmark ended during a press: the trigger now */
        if (z7_rvp_card_block(st,now) || !z7_rvp_quiet(now)) return;
        z7_rvp_trigger_del();
        z7_rvp_save(z7_pn_now(),z7_rvp_state(),1);
        return;
    }
    if (z7_rvp_crop_pending) {                   /* after recording, then the log */
        if (z7_rvp_card_block(st,now) || !z7_rvp_quiet(now)) return;
        z7_rvp_crop_write();
        z7_rvp_save(z7_pn_now(),z7_rvp_state(),1);   /* only if the card is still free */
        return;
    }
#ifdef Z7_RAW_REC_MENU
    if (z7_rvm_due(now)) {                       /* the menu value changed: the marker file */
        if (z7_rvp_card_block(st,now) || !z7_rvp_quiet(now)) return;
        z7_rvm_sync();
        return;
    }
#endif
    if (z7_rvp_armed && !movie && !(st&RVP_S_ACTIVE) && !(st>>16) && now-RVP_H.boot_ms>=RVP_BENCH_BOOT_MS &&
        now-z7_rvp_busy_ms>=RVP_BENCH_IDLE_MS && !z7_rvp_card_block(st,now) && z7_rvp_quiet(now)) {
        if (!z7_rvp_announced) {                 /* the log says a benchmark starts, then it runs on a later tick */
            if (!z7_rvp_bs_logged) { z7_rvp_bs_logged=1; z7_rvp_event(RVP_E_BENCH_START,RVP_H.bench_attempts+1u,st,0,0); }
            uint32_t saved=RVP_H.saves;
            z7_rvp_save(now,st,1);
            if (RVP_H.saves!=saved) z7_rvp_announced=1;   /* only once that save is complete on the card */
            return;
        }
        z7_rvp_bench();
        z7_rvp_save(z7_pn_now(),z7_rvp_state(),1);   /* only if the card is still free */
        return;
    }
    z7_rvp_save(now,st,0);
}
#endif
