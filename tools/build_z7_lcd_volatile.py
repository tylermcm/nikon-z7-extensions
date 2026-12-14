"""Build private LCD checkpoints, without camera/card access (MIT)."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from build_z7_module import ROOT,SDK,build
from build_z7_module_host import ZIG
from prepare_flash_review import require_private_output


def module_id(packet,meta,functions):
    """The ID the Version page shows (about_page.h): FNV-1a over the module's
    code up to the read-only constant z7_about_mark, relocated words as offsets
    from the load address. The mark must follow every function."""
    end=meta['symbols']['z7_about_mark']
    assert all((f['address']&~1)+f['bytes']<=end for f in functions.values()),'z7_about_mark does not follow all code'
    image=packet[64:64+meta['image_bytes']];top=meta['image_bytes']+meta['bss_bytes']
    h=0x811c9dc5
    for p in range(0,end-3,4):
        w=int.from_bytes(image[p:p+4],'little')
        for i in range(4):h=((h^((w>>(8*i))&255))*0x01000193)&0xffffffff
    assert all(int.from_bytes(image[o:o+4],'little')<top for o in meta['relocations'])
    return h


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--photo-zebras',action='store_true',help='Photo LCD highlights port (API72 paired warning-transaction host required); d19 pattern / d20 threshold')
    p.add_argument('--issue15-display',action='store_true',help='Native-placement build with d15 Full / Small / Clr (transparent compact photo LCD histogram)')
    profiles=p.add_mutually_exclusive_group()
    p.add_argument('--net-log',action='store_true',help='Read-only main-CPU network state logger on the NEFX line')
    p.add_argument('--net-observe',action='store_true',help='Twelve-field worker-only network observation logger with bounded session slots')
    p.add_argument('--movie-shutter-log',action='store_true',help='Read-only movie Tv, sensor timing and recorder logger (Z7MSS.DAT) on the NEFX line')
    p.add_argument('--movie-slow-range',action='store_true',help='EXPERIMENTAL: NEFX line plus movie mode M 1/15, 1/8 and 1/4 s, with recording refused at those speeds (Z7MSR.DAT)')
    p.add_argument('--playback-shadow-log',action='store_true',help='Offline NEFX playback copy with log-only hooks; requires passed step-1 camera log before staging')
    p.add_argument('--comp-ref',action='store_true',help='NEFX line plus the display-only composition reference: Z7REF1.RFG at a fixed 50%% stipple over rear-LCD photo live view')
    p.add_argument('--playback-log',action='store_true',help='Read-only playback slot, RAM handler and mode logger on the NEFX line')
    p.add_argument('--video-rotation',action='store_true',help='API44 NEFX line with per-file movie orientation and idle-only Z7VROT.DAT log')
    p.add_argument('--trap-log',action='store_true',help='Read-only AF logger; may be combined with --pixel-merge-nefx')
    p.add_argument('--trap-dry',action='store_true',help='NEFX AF logger plus volatile dry trap; never releases the shutter')
    p.add_argument('--starlight',action='store_true',help='--lv-boost plus Custom Setting d9 Starlight view (photo Lv): ON boosts photo live view, saved in Z7SLV.DAT')
    p.add_argument('--merge-awake',action='store_true',help='--starlight plus keep-awake: the camera stays on while an in-camera merge runs')
    p.add_argument('--merge16',action='store_true',help='--merge-awake plus the 16-shot in-camera merge (2x TIF and DNG)')
    p.add_argument('--merge16-lk',action='store_true',help='--merge16 plus automatic placement: each 16-shot merge measures where its frames landed (PSL_nnnn.CSV on the card)')
    p.add_argument('--merge16-lk2',action='store_true',help='--merge16-lk with placement windows agreeing within 1/8 px instead of 1/16 px (PSL summary v2)')
    p.add_argument('--trap-dry-lk2',action='store_true',help='--merge16-lk2 plus the dry trap (Pixel shift shooting > More > Trap focus); never releases the shutter')
    p.add_argument('--trap-a14',action='store_true',help='--trap-dry-lk2 with Nikon menu spots: Pixel shift shooting after Focus shift shooting, Trap focus as Custom Setting a14; never releases the shutter')
    p.add_argument('--trap-fire',action='store_true',help='Experimental a14 trap: native input-task shutter path with fail-closed admission')
    p.add_argument('--vr-survey',action='store_true',help='--trap-fire plus a READ-ONLY VR chip RAM survey (F040 reads only, Z7VRMAP.DAT on the card)')
    p.add_argument('--vr-motion',action='store_true',help='--trap-fire plus the RAM-ONLY body-VR motion logger (copies Nikon\'s IBIS history from main RAM, sends nothing to the chip; Z7VRMOT.DAT on the card)')
    p.add_argument('--subselector-nav',action='store_true',help='--raw-menu plus Custom Setting f10 Sub-selector navigation (OFF/ON, saved as Z7SSN.DAT): while ON the sub-selector acts as the multi-selector and its center as OK in MENU and photo playback; shooting unchanged (WonderLantern f10 port)')
    p.add_argument('--focal-display',action='store_true',help='--raw-menu plus Custom Setting d13 Focal length display (OFF / Always display / Detailed view only, saved as Z7FLD.DAT): live focal length of a CPU lens on the rear-LCD photo shooting display (WonderLantern d12 port)')
    p.add_argument('--wonderlantern',action='store_true',help="Combined profile: --raw-menu, WonderLantern ports of issue #13, native menu placement, f2 AF-area roles, a16 subject tracking, d18 composition reference and screenshot BMP/playback JPEG (inert without A:\\Z7SHOT.ON)")
    p.add_argument('--splash',action='store_true',help="--screenshot plus the rear-monitor start-up splash: with A:\\Z7SPLASH.RFG on the card the module shows it for 2 s or until a button changes, then puts Nikon's screen back exactly (notes/SPLASH.md)")
    p.add_argument('--screenshot',action='store_true',help="--comp-ref-d18 plus on-camera screenshots: with A:\\Z7SHOT.ON on the card, Fn1 freezes the screen and AF-ON (Fn1 held) saves A:\\Z7SHnnnn.BMP plus a native DCIM playback JPEG, live view under the GUI, log A:\\Z7SLnnnn.LOG (notes/SCREENSHOTS.md)")
    p.add_argument('--comp-ref-d18',action='store_true',help="--subject-track plus the composition reference (A:\\Z7REF1.RFG from tools/z7_composition_reference.py) with Custom Setting d18 Composition reference OFF/25%%/50%%/75%% after d17 (notes/COMPOSITION_REFERENCE_D18.md)")
    p.add_argument('--subject-track',action='store_true',help="--native-placement plus Custom Setting a16 Subject tracking after a15: with a16 ON, in photo AF-C Auto-area on the shooting screen, the module raises Nikon's own tracking reticle as if OK had been pressed (notes/SUBJECT_TRACKING.md)")
    p.add_argument('--native-placement',action='store_true',help="Same as --wonderlantern: the module's settings where Nikon's newer bodies put them (notes/NATIVE_MENU_PLACEMENT.md): Custom Settings d14 Virtual horizon type, d15 Histogram size, d16 Battery percentage, d17 Custom monitor shooting display (Display 1-5, each at the Z7's own screen until changed); Setup menu Shutter sound after Beep options (Volume, Type); Reset custom settings resets them; the h Display settings group and its Extras page are gone")
    p.add_argument('--af-on-function',action='store_true',help='--raw-menu plus Custom Setting f9 Custom AF-ON function (WonderLantern port): OFF, AF-S to AF-C while AF-ON is held, or the center point while held (af_on_function.h); saved in Z7AFO.DAT, OFF by default')
    p.add_argument('--type-a-horizon',action='store_true',help="--raw-menu plus WonderLantern's Type A virtual horizon (Z8 look) on the photo LCD and EVF: Display settings > preset > Horizon style Z7/Z8 (Z7 = Nikon's, default), saved in Z7DSTY.DAT; card-module painter in the horizon widget's RAM paint slot; may be combined with --compact-histogram")
    p.add_argument('--compact-histogram',action='store_true',help="--raw-menu plus WonderLantern's compact LCD histogram (Z8 layout, 162x82 at 466,254): Display settings > preset > Histogram style Z7/Z8 (Z7 = Nikon's, default), saved in Z7DSTY.DAT; may be combined with --type-a-horizon")
    p.add_argument('--settings-row-style',action='store_true',help="--raw-menu plus every Display settings page and the h entry in Custom Settings drawn in Nikon's menu-row look (face 16 at 75% width, the Pixel shift pages' method) instead of the module's fixed-width label font; combines with both display styles or neither")
    p.add_argument('--wide-af-detect',action='store_true',help='--raw-menu plus Custom Setting a15 Wide-area AF detection (OFF/ON, saved as Z7WAD.DAT): while ON, Wide-area AF (L) follows a4 and a subject inside the L box becomes the AF target, with the Nikon subject box and a red/green L outline (WonderLantern a14 port; RAM copies of the Nikon detection code, no firmware change)')
    p.add_argument('--raw-menu',action='store_true',help='--raw-rec plus RAW movie recording as an OFF/ON row of the Movie shooting menu, after Movie file type: RAW files only for clips started while ON (OFF by default, saved as Z7RAW.ON on the card)')
    p.add_argument('--raw-rec',action='store_true',help='--raw-probe plus the RAW recorder step 2: 1080p at 30 fps or less, each completed sensor bank written to Z7RF<log><n>.RAW in one call while recording (at most 450 frames or 15 s per clip, 4 clips per power-on)')
    p.add_argument('--raw-probe',action='store_true',help='--trap-fire plus the RAW video probe step 1: once-per-card write benchmark (only while Z7RVB.RUN is on the card), read-only frame source probe while recording, one center crop per clip written after recording (Z7RVP.DAT, Z7RCnn.RAW)')
    p.add_argument('--vr-write',action='store_true',help='--vr-survey plus VR write test 1: once per card, chip RAM 0x005E 100 -> 50 for 30 s and back via F041 (Z7VRWR.DAT)')
    p.add_argument('--starlight-menu-repair',action='store_true',help='Opt-in Starlight module with recovery when native menus reuse the custom page text slots')
    p.add_argument('--starlight-trigger-repair',action='store_true',help='Starlight menu repair plus the byte-width photo/movie guard for the pixel-shift shutter trigger')
    p.add_argument('--starlight-reference-calibration',action='store_true',help='Diagnostic reference/test positions with manual-lens support; not a mergeable pixel-shift group')
    p.add_argument('--starlight-manual-lens',action='store_true',help='Diagnostic trigger repair with non-CPU lens aperture handling')
    p.add_argument('--starlight-guard-log',action='store_true',help='Trigger repair plus read-only capture stop snapshots in the existing Z7PIX.DAT log')
    p.add_argument('--lv-boost',action='store_true',help='EXPERIMENTAL: --pixel-merge-nefx plus the live-view boost probe (lv_boost.h: every other live color upload gets +2 EV, log Z7LVB.DAT on the card)')
    profiles.add_argument('--persistent',action='store_true',help='Build the v1 display-preference journal trial; grid layout stays in RAM')
    profiles.add_argument('--startup-grid',action='store_true',help='Build the persistence comparison with initial grid invalidation limited to actual deltas')
    profiles.add_argument('--grid-persistence',action='store_true',help='Save grid shape in separate Z7DSP v3 preference journals; legacy Z7CFG is read-only fallback')
    profiles.add_argument('--settings-root',action='store_true',help='Experimental separate Display settings entry in Custom Settings overview, with v3 persistence')
    profiles.add_argument('--settings-category',action='store_true',help='Experimental colored h category for the separate Display settings entry')
    profiles.add_argument('--settings-label-refresh',action='store_true',help='Repair cold/stale name labels for the h Display settings entry on the GUI task')
    profiles.add_argument('--histogram-presets',action='store_true',help='Add guarded live histogram controls to all four saved LCD presets')
    profiles.add_argument('--movie-battery',action='store_true',help='Experimental movie LCD battery percentage, retaining histogram presets and exact native icon guards')
    profiles.add_argument('--information-page',action='store_true',help='Add an opt-in native full Information display to the saved LCD DISP cycle, retaining movie battery/histogram work')
    profiles.add_argument('--photo-highlights',action='store_true',help='Offline API72 highlight integration with combined v4 settings in separate Z7EXT journals; requires a new reviewed host')
    profiles.add_argument('--shutter-sound',action='store_true',help='Installed settings-label LCD configuration plus shutter sound in Silent photography with a volume row and the Z7SND.DAT level file')
    profiles.add_argument('--shutter-sound-9',action='store_true',help='Shutter-sound LCD build with volume OFF/1-9 (tone fixed at 31)')
    profiles.add_argument('--shutter-sound-exif',action='store_true',help='Shutter-sound OFF/1-9 LCD build plus the upside-down photo EXIF Orientation 3 fix')
    profiles.add_argument('--inverted-playback',action='store_true',help='EXPERIMENTAL: sound+EXIF LCD build plus upside-down photo playback')
    profiles.add_argument('--sound-folder',action='store_true',help='Sound+EXIF LCD build with a Shutter sound page choosing from SHUTTER1.WAV and SHUTTER/SOUND01-10.WAV')
    profiles.add_argument('--folder-playback',action='store_true',help='EXPERIMENTAL: sound-folder LCD build plus upside-down photo playback')
    profiles.add_argument('--vr-probe',action='store_true',help='EXPERIMENTAL: everyday folder+playback LCD build plus a read-only VR telemetry probe (pixel-shift research)')
    profiles.add_argument('--vr-move',action='store_true',help='EXPERIMENTAL: everyday folder+playback LCD build plus the VR one-move test (moves the sensor once per boot; pixel-shift step 2)')
    profiles.add_argument('--vr-restore',action='store_true',help='EXPERIMENTAL: the VR one-move test plus Nikon D2 restore afterwards (pixel-shift step 2b)')
    profiles.add_argument('--pixel-series',action='store_true',help='EXPERIMENTAL: pixel-shift series dry run (you take four photos; the sensor steps one Bayer position after each; pixel-shift step 3a)')
    profiles.add_argument('--pixel-release',action='store_true',help='EXPERIMENTAL: module-fired pixel-shift series (the module releases the shutter four times; pixel-shift step 3b)')
    profiles.add_argument('--pixel-probe',action='store_true',help='EXPERIMENTAL: pixel-shift geometry probe (one module-fired frame per command variant, then restore variants; step 3c)')
    profiles.add_argument('--pixel-calib',action='store_true',help='EXPERIMENTAL: pixel-shift calibration run (nine module-fired frames at larger steps, repeated references; step 3d)')
    profiles.add_argument('--pixel-shift',action='store_true',help='EXPERIMENTAL: first real Z7 pixel-shift series (4 module-fired frames, calibrated x 20 / y 18 steps, settle delays, D2 apply restore)')
    profiles.add_argument('--pixel-deadzone',action='store_true',help='EXPERIMENTAL: pixel-shift y dead-zone run (20 module-fired frames of small y steps, x control, direction tests)')
    profiles.add_argument('--pixel-nikon-menu',action='store_true',help='EXPERIMENTAL: Nikon-style pixel shift settings, 4/8/16/32 frames')
    profiles.add_argument('--precap-admission',action='store_true',help='EXPERIMENTAL: pre-capture with owned AF-admission bypass; offline only')
    profiles.add_argument('--precap-owned',action='store_true',help='EXPERIMENTAL: own shutter half-press lifecycle, unmodified native capture entry')
    profiles.add_argument('--precap',action='store_true',help='EXPERIMENTAL: JPEG pre-capture v1 (Extras > JPEG pre-capture) on the pixel-shift Nikon-menu build, with the writer log (A:\\Z7PRE.DAT, A:\\Z7PCAP.DAT)')
    profiles.add_argument('--wide-af',action='store_true',help='EXPERIMENTAL: the --precap build plus Extras > Wide-area L size (wide_af_size.h), volatile; no camera run yet')
    profiles.add_argument('--reacquire',action='store_true',help='EXPERIMENTAL: the --wide-af build with Extras > Focus (Wide-area L size, Reacquire after occlusion: track_reacquire.h), volatile; no camera run yet')
    profiles.add_argument('--precap-copy',action='store_true',help='EXPERIMENTAL: pre-capture writer log plus a read-only shadow copy of the first three JPEG card jobs (A:\\Z7PC1-3.JPG)')
    profiles.add_argument('--precap-log',action='store_true',help='EXPERIMENTAL: pixel-shift Nikon-menu build plus a read-only JPEG pre-capture probe logging the still-image writers (A:\\Z7PRE.DAT)')
    profiles.add_argument('--color-probe',action='store_true',help='EXPERIMENTAL: colour-log build plus the CPXS response probe (14 photo uploads in the first 10 minutes, one known colour-table change each)')
    profiles.add_argument('--color-style',action='store_true',help='EXPERIMENTAL: colour-log build plus one Flexible Color style (color_style_preset.h) on photos in the first 90 s after power-on')
    profiles.add_argument('--color-tint',action='store_true',help='EXPERIMENTAL: colour-log build plus the photo tint test (warm tint on photos in the first 90 s after power-on)')
    profiles.add_argument('--color-log',action='store_true',help='EXPERIMENTAL: pixel-shift Nikon-menu build plus a read-only colour-table logger (A:\\Z7CLR.DAT)')
    profiles.add_argument('--pixel-merge-nefx',action='store_true',help='EXPERIMENTAL: --pixel-merge-jpeg plus NEFX (PS_nnnn.NEFX), the merged raw NX Studio develops')
    profiles.add_argument('--pixel-merge-jpeg',action='store_true',help='EXPERIMENTAL: --pixel-merge8 plus a baseline JPEG (PS_nnnn.JPG, 4:2:0, quality 92) next to the TIF and DNG')
    profiles.add_argument('--pixel-merge8',action='store_true',help='EXPERIMENTAL: --pixel-merge3 plus 8-shot groups: the in-camera merge averages the two four-frame sets (TIF and DNG)')
    profiles.add_argument('--pixel-merge3',action='store_true',help='EXPERIMENTAL: --pixel-cal-measure plus 4-shot merge to TIF and DNG through temporary files renamed on success (no file-call probe)')
    profiles.add_argument('--pixel-merge2',action='store_true',help='EXPERIMENTAL: --pixel-cal-measure plus merge groundwork (4-shot merge also writes A:\\PS_nnnn.DNG; first merge after power-on runs the file-call probe, A:\\Z7FOP.LOG)')
    profiles.add_argument('--pixel-cal-measure',action='store_true',help='EXPERIMENTAL: pixel-shift Nikon-menu build plus calibration step 1 (measure every frame of a 16/32-shot group, A:\\PSC_nnnn.CSV); no pre-capture')
    profiles.add_argument('--pixel-menu',action='store_true',help='EXPERIMENTAL: disarmed pixel-shift menu with 4/16/32 frames')
    profiles.add_argument('--pixel-shift2',action='store_true',help='EXPERIMENTAL: pixel-shift series v2 (7 s settle, approach each y target from above)')
    profiles.add_argument('--af-buttons',action='store_true',help='everyday folder+playback LCD build plus AF-area buttons (Extras page)')
    profiles.add_argument('--precap-af-wide',action='store_true',help='EXPERIMENTAL: --precap-af plus Wide-L size presets (AF-area buttons page)')
    profiles.add_argument('--precap-af',action='store_true',help='EXPERIMENTAL: JPEG pre-capture v1 build plus AF-area buttons (Extras > AF-area buttons)')
    profiles.add_argument('--sound-lab',action='store_true',help='EXPERIMENTAL: shutter-sound build whose volume row also offers levels 8/9 and driver tone values')
    profiles.add_argument('--movie-orientation',action='store_true',help='Offline cumulative API72 build with guarded movie orientation publication; task quiescence and hardware unverified')
    p.add_argument('--grid-2x2',action='store_true',help='Name the existing center-cross layout 2x2 grid and enable its existing preference journal')
    p.add_argument('--battery-red',action='store_true',help='Use the guarded Nikon low-battery red palette at 20 percent or below')
    profiles.add_argument('--iso-double-press',action='store_true',help='--raw-menu plus Custom Setting f8 Auto ISO double-press (OFF/ON, saved as Z7ISO.DAT): while ON two quick ISO presses toggle photo Auto ISO; row after f7 in the Starlight Custom list copy (WonderLantern f8 port)')
    a=p.parse_args();out=require_private_output(a.output)
    photo_zebras=a.photo_zebras
    del a.photo_zebras
    issue15=a.issue15_display or photo_zebras
    del a.issue15_display
    if issue15:
        assert not any(v for k,v in vars(a).items() if k != 'output'), 'issue15-display is a standalone profile'
        if photo_zebras:a.splash=True
        else:a.native_placement=True
    combined_requested=a.wonderlantern or a.native_placement or issue15
    if a.starlight_menu_repair:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('starlight_menu_repair','output')),'starlight-menu-repair is a standalone profile'
        a.starlight=True
    if a.starlight_trigger_repair:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('starlight_trigger_repair','output')),'starlight-trigger-repair is a standalone profile'
        a.starlight=True
    if a.starlight_reference_calibration:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('starlight_reference_calibration','output')),'starlight-reference-calibration is a standalone profile'
        a.starlight=True
    if a.starlight_manual_lens:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('starlight_manual_lens','output')),'starlight-manual-lens is a standalone profile'
        a.starlight=True
    if a.starlight_guard_log:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('starlight_guard_log','output')),'starlight-guard-log is a standalone profile'
        a.starlight=True
    if a.movie_shutter_log:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('movie_shutter_log','pixel_merge_nefx','output')), 'movie-shutter-log builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.movie_slow_range:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('movie_slow_range','pixel_merge_nefx','output')), 'movie-slow-range builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.net_observe:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('net_observe','net_log','pixel_merge_nefx','output')), 'net-observe builds on the net logger NEFX line only'
        a.net_log=True
    if a.net_log:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('net_log','net_observe','pixel_merge_nefx','output')), 'net-log builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.playback_shadow_log:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('playback_shadow_log','pixel_merge_nefx','output')), 'playback-shadow-log builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.comp_ref:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('comp_ref','pixel_merge_nefx','output')), 'comp-ref builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.playback_log:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('playback_log','pixel_merge_nefx','output')), 'playback-log builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.video_rotation:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('video_rotation','pixel_merge_nefx','output')), 'video-rotation builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.trap_dry:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('trap_dry','pixel_merge_nefx','output')), 'trap-dry builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.trap_log:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('trap_log','pixel_merge_nefx','output')), 'trap-log supports only the NEFX overlay'
        a.pixel_nikon_menu=True
    if a.merge16:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('merge16','pixel_merge_nefx','output')),'merge16 builds on the merge-awake line only'
        a.pixel_merge_nefx=True
    if a.merge16_lk:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('merge16_lk','pixel_merge_nefx','output')),'merge16-lk builds on the merge-awake line only'
        a.pixel_merge_nefx=True
    if a.merge16_lk2:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('merge16_lk2','pixel_merge_nefx','output')),'merge16-lk2 builds on the merge-awake line only'
        a.pixel_merge_nefx=True
    if a.trap_dry_lk2:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('trap_dry_lk2','pixel_merge_nefx','output')),'trap-dry-lk2 builds on the merge16-lk2 line only'
        a.pixel_merge_nefx=True
    if a.trap_a14:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('trap_a14','pixel_merge_nefx','output')),'trap-a14 builds on the merge16-lk2 line only'
        a.pixel_merge_nefx=True
    if a.vr_write:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('vr_write','pixel_merge_nefx','output')),'vr-write builds on the vr-survey line only'
        a.vr_survey=True
    if a.vr_motion:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('vr_motion','pixel_merge_nefx','output')),'vr-motion builds on the trap-fire line only'
        a.trap_fire=True
    if a.splash:
        assert not any(v for k,v in vars(a).items() if k not in ('splash','output')),'splash is a standalone profile (the screenshot build plus the start-up splash)'
        a.screenshot=True
    if a.screenshot:
        assert not any(v for k,v in vars(a).items() if k not in ('splash','screenshot','output')),'screenshot is a standalone profile (the comp-ref-d18 build plus screenshots)'
        a.comp_ref_d18=True
    if a.comp_ref_d18:
        assert not any(v for k,v in vars(a).items() if k not in ('comp_ref_d18','screenshot','splash','output')),'comp-ref-d18 is a standalone profile (the subject-track build plus d18)'
        a.subject_track=True
    if a.subject_track:
        assert not any(v for k,v in vars(a).items() if k not in ('subject_track','comp_ref_d18','screenshot','splash','output')),'subject-track is a standalone profile (the native-placement build plus a16)'
        a.native_placement=True
    if a.native_placement or a.wonderlantern:
        a.wonderlantern=a.native_placement=True   # the combined build has every setting in Nikon's places
    if a.wonderlantern:
        assert not any(v for k,v in vars(a).items() if k not in ('wonderlantern','native_placement','subject_track','comp_ref_d18','screenshot','splash','output')),'wonderlantern is a standalone profile (every port on the raw-menu line)'
        # Set after the standalone-profile expansion above: the combined
        # profile uses the complete screenshot -> d18 -> a16 include chain.
        # Screenshot capture still requires A:\Z7SHOT.ON at runtime.
        if combined_requested:
            a.screenshot=a.comp_ref_d18=a.subject_track=True
        a.raw_menu=True;a.grid_2x2=True;a.battery_red=True
    if a.iso_double_press:
        assert not any(v for k,v in vars(a).items() if k not in ('iso_double_press','pixel_merge_nefx','output')),'iso-double-press builds on the raw-menu line only'
        a.raw_menu=True
    if a.subselector_nav:
        assert not any(v for k,v in vars(a).items() if k not in ('subselector_nav','pixel_merge_nefx','output')),'subselector-nav builds on the raw-menu line only'
        a.raw_menu=True
    if a.focal_display:
        assert not any(v for k,v in vars(a).items() if k not in ('focal_display','pixel_merge_nefx','output')),'focal-display builds on the raw-menu line only'
        a.raw_menu=True
    if a.af_on_function:
        assert not any(v for k,v in vars(a).items() if k not in ('af_on_function','pixel_merge_nefx','output')),'af-on-function builds on the raw-menu line only'
        a.raw_menu=True
    if a.settings_row_style:
        assert a.type_a_horizon==a.compact_histogram,'--settings-row-style takes both display styles or neither'
        if not a.type_a_horizon:a.raw_menu=True
    if a.type_a_horizon or a.compact_histogram:
        assert not any(v for k,v in vars(a).items() if k not in ('type_a_horizon','compact_histogram','settings_row_style','pixel_merge_nefx','output')),'display styles build on the raw-menu line only'
        a.raw_menu=True
    if a.wide_af_detect:
        assert not any(v for k,v in vars(a).items() if k not in ('wide_af_detect','pixel_merge_nefx','output')),'wide-af-detect builds on the raw-menu line only'
        a.raw_menu=True
    if a.raw_menu:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('wonderlantern','native_placement','subject_track','comp_ref_d18','screenshot','splash','raw_menu','iso_double_press','subselector_nav','focal_display','af_on_function','type_a_horizon','compact_histogram','settings_row_style','wide_af_detect','pixel_merge_nefx','output')),'raw-menu builds on the raw-rec line only'
        a.raw_rec=True
    if a.raw_rec:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('wonderlantern','native_placement','subject_track','comp_ref_d18','screenshot','splash','raw_rec','raw_menu','iso_double_press','subselector_nav','focal_display','af_on_function','type_a_horizon','compact_histogram','settings_row_style','wide_af_detect','pixel_merge_nefx','output')),'raw-rec builds on the raw-probe line only'
        a.raw_probe=True
    if a.raw_probe:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('wonderlantern','native_placement','subject_track','comp_ref_d18','screenshot','splash','raw_probe','raw_rec','raw_menu','iso_double_press','subselector_nav','focal_display','af_on_function','type_a_horizon','compact_histogram','settings_row_style','wide_af_detect','pixel_merge_nefx','output')),'raw-probe builds on the trap-fire line only'
        a.trap_fire=True
    if a.vr_survey:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('vr_survey','vr_write','pixel_merge_nefx','output')),'vr-survey builds on the trap-fire line only'
        a.trap_fire=True
    if a.trap_fire:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('wonderlantern','native_placement','subject_track','comp_ref_d18','screenshot','splash','trap_fire','vr_survey','vr_write','vr_motion','raw_probe','raw_rec','raw_menu','iso_double_press','subselector_nav','focal_display','af_on_function','type_a_horizon','compact_histogram','settings_row_style','wide_af_detect','pixel_merge_nefx','output')),'trap-fire builds on the a14 line only'
        a.pixel_merge_nefx=True
    if a.merge_awake:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('merge_awake','pixel_merge_nefx','output')),'merge-awake builds on the Starlight line only'
        a.pixel_merge_nefx=True
    if a.starlight:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('starlight','starlight_menu_repair','starlight_trigger_repair','starlight_guard_log','starlight_manual_lens','starlight_reference_calibration','pixel_merge_nefx','output')),'starlight builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.lv_boost:
        assert not any(v for k,v in vars(a).items() if k not in ('grid_2x2','battery_red') and k not in ('lv_boost','pixel_merge_nefx','output')),'lv-boost builds on the NEFX line only'
        a.pixel_merge_nefx=True
    if a.color_probe:
        a.color_style=True
    if a.color_style:
        a.color_tint=True
    if a.color_tint:
        a.color_log=True
    if a.reacquire:
        a.wide_af=True
    if a.precap_admission:
        a.precap=True
    if a.precap_owned:
        a.precap=True
    if a.wide_af:
        a.precap=True
    if a.precap_af_wide:
        a.precap_af=True
    if a.precap_af:
        a.precap=a.af_buttons=True
    if a.precap_copy or a.precap:
        a.precap_log=True
    assert not (a.precap and a.precap_copy)
    if a.pixel_merge2 or a.pixel_merge3 or a.pixel_merge8 or a.pixel_merge_jpeg or a.pixel_merge_nefx:
        a.pixel_cal_measure=True
    assert (a.pixel_merge2+a.pixel_merge3+a.pixel_merge8+a.pixel_merge_jpeg+a.pixel_merge_nefx)<=1
    if a.color_log or a.precap_log or a.pixel_cal_measure:
        a.pixel_nikon_menu=True
    if a.pixel_nikon_menu:
        a.pixel_menu=True
    if a.pixel_menu:
        a.pixel_shift2=True
    photo_highlights=a.photo_highlights or a.movie_orientation
    information_page=a.information_page or photo_highlights
    movie_battery=a.movie_battery or information_page
    histogram_presets=a.histogram_presets or movie_battery
    label_refresh=a.settings_label_refresh or histogram_presets or a.shutter_sound or a.sound_lab or a.shutter_sound_9 or a.shutter_sound_exif or a.inverted_playback or a.sound_folder or a.folder_playback or a.vr_probe or a.vr_move or a.vr_restore or a.pixel_series or a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone or a.af_buttons
    settings_category=a.settings_category or label_refresh
    settings_root=a.settings_root or settings_category
    grid_persistence=a.grid_persistence or settings_root or a.grid_2x2
    startup=a.startup_grid or grid_persistence
    persistent=a.persistent or startup
    source=ROOT/'z7-native-modules/plugins'/('lcd_movie_orientation_checkpoint.c' if a.movie_orientation else 'lcd_sound_lab_checkpoint.c' if a.sound_lab else 'lcd_vr_probe_checkpoint.c' if a.vr_probe else 'lcd_vr_move_checkpoint.c' if a.vr_move else 'lcd_vr_restore_checkpoint.c' if a.vr_restore else 'lcd_pixel_series_checkpoint.c' if a.pixel_series else 'lcd_pixel_release_checkpoint.c' if a.pixel_release else 'lcd_pixel_probe_checkpoint.c' if a.pixel_probe else 'lcd_pixel_calib_checkpoint.c' if a.pixel_calib else 'lcd_pixel_shift_checkpoint.c' if a.pixel_shift else 'lcd_pixel_shift2_checkpoint.c' if a.pixel_shift2 else 'lcd_pixel_deadzone_checkpoint.c' if a.pixel_deadzone else 'lcd_af_buttons_checkpoint.c' if a.af_buttons else 'lcd_folder_playback_checkpoint.c' if a.folder_playback else 'lcd_inverted_playback_checkpoint.c' if a.inverted_playback else 'lcd_sound_folder_checkpoint.c' if a.sound_folder else 'lcd_shutter_sound_exif_checkpoint.c' if a.shutter_sound_exif else 'lcd_shutter_sound9_checkpoint.c' if a.shutter_sound_9 else 'lcd_shutter_sound_checkpoint.c' if a.shutter_sound else 'lcd_highlights_checkpoint.c' if photo_highlights else 'lcd_information_checkpoint.c' if information_page else 'lcd_movie_battery_checkpoint.c' if movie_battery else 'lcd_histogram_checkpoint.c' if histogram_presets else 'lcd_settings_label_checkpoint.c' if label_refresh else 'lcd_settings_category_checkpoint.c' if settings_category else 'lcd_settings_root_checkpoint.c' if settings_root else 'lcd_grid_persistence_checkpoint.c' if grid_persistence else 'lcd_startup_grid_checkpoint.c' if startup else 'lcd_persistence_checkpoint.c' if persistent else 'lcd_volatile_checkpoint.c');functions={};other_functions={}
    if a.pixel_menu:
        source=ROOT/'z7-native-modules/plugins/lcd_pixel_menu_checkpoint.c'
    if a.pixel_nikon_menu:
        source=ROOT/'z7-native-modules/plugins/lcd_pixel_nikon_checkpoint.c'
    if a.color_log:
        source=ROOT/'z7-native-modules/plugins/lcd_color_log_checkpoint.c'
    if a.pixel_cal_measure:
        assert not (a.color_log or a.precap_log)
        source=ROOT/'z7-native-modules/plugins/lcd_pixel_cal_checkpoint.c'
        if a.pixel_merge2:
            source=ROOT/'z7-native-modules/plugins/lcd_pixel_merge2_checkpoint.c'
        if a.pixel_merge3:
            source=ROOT/'z7-native-modules/plugins/lcd_pixel_merge3_checkpoint.c'
        if a.pixel_merge8:
            source=ROOT/'z7-native-modules/plugins/lcd_pixel_merge8_checkpoint.c'
        if a.pixel_merge_jpeg:
            source=ROOT/'z7-native-modules/plugins/lcd_pixel_merge_jpeg_checkpoint.c'
        if a.pixel_merge_nefx:
            source=ROOT/'z7-native-modules/plugins/lcd_pixel_merge_nefx_checkpoint.c'
    if a.precap_log:
        assert not a.color_log
        source=ROOT/'z7-native-modules/plugins/lcd_precap_log_checkpoint.c'
    if a.precap_copy:
        source=ROOT/'z7-native-modules/plugins/lcd_precap_copy_checkpoint.c'
    if a.precap:
        source=ROOT/'z7-native-modules/plugins/lcd_precap_checkpoint.c'
    if a.precap_admission:
        source=ROOT/'z7-native-modules/plugins/lcd_precap_admission_checkpoint.c'
    if a.precap_owned:
        source=ROOT/'z7-native-modules/plugins/lcd_precap_owned_checkpoint.c'
    if a.wide_af:
        source=ROOT/'z7-native-modules/plugins/lcd_wide_af_checkpoint.c'
    if a.reacquire:
        source=ROOT/'z7-native-modules/plugins/lcd_reacquire_checkpoint.c'
    if a.precap_af:
        source=ROOT/'z7-native-modules/plugins/lcd_precap_af_checkpoint.c'
    if a.precap_af_wide:
        source=ROOT/'z7-native-modules/plugins/lcd_precap_af_wide_checkpoint.c'
    if a.color_tint:
        source=ROOT/'z7-native-modules/plugins/lcd_color_tint_checkpoint.c'
    if a.color_style:
        source=ROOT/'z7-native-modules/plugins/lcd_color_style_checkpoint.c'
    if a.color_probe:
        source=ROOT/'z7-native-modules/plugins/lcd_color_probe_checkpoint.c'
    if a.trap_log:
        source=ROOT/'z7-native-modules/plugins'/('lcd_trap_log_nefx_checkpoint.c' if a.pixel_merge_nefx else 'lcd_trap_log_checkpoint.c')
    if a.trap_dry:
        source=ROOT/'z7-native-modules/plugins/lcd_trap_dry_checkpoint.c'
    if a.lv_boost:
        source=ROOT/'z7-native-modules/plugins/lcd_lv_boost_checkpoint.c'
    if a.starlight:
        source=ROOT/'z7-native-modules/plugins/lcd_starlight_checkpoint.c'
    if a.merge_awake:
        source=ROOT/'z7-native-modules/plugins/lcd_merge_awake_checkpoint.c'
    if a.merge16:
        source=ROOT/'z7-native-modules/plugins/lcd_merge16_checkpoint.c'
    if a.merge16_lk:
        source=ROOT/'z7-native-modules/plugins/lcd_merge16_lk_checkpoint.c'
    if a.merge16_lk2:
        source=ROOT/'z7-native-modules/plugins/lcd_merge16_lk2_checkpoint.c'
    if a.trap_dry_lk2:
        source=ROOT/'z7-native-modules/plugins/lcd_trap_dry_lk2_checkpoint.c'
    if a.trap_a14:
        source=ROOT/'z7-native-modules/plugins/lcd_trap_a14_checkpoint.c'
    if a.trap_fire:
        source=ROOT/'z7-native-modules/plugins/lcd_trap_fire_checkpoint.c'
    if a.vr_survey:
        source=ROOT/'z7-native-modules/plugins/lcd_vr_survey_checkpoint.c'
    if a.vr_write:
        source=ROOT/'z7-native-modules/plugins/lcd_vr_write_checkpoint.c'
    if a.vr_motion:
        source=ROOT/'z7-native-modules/plugins/lcd_vr_motion_checkpoint.c'
    if a.raw_probe:
        source=ROOT/'z7-native-modules/plugins/lcd_raw_probe_checkpoint.c'
    if a.raw_rec:
        source=ROOT/'z7-native-modules/plugins/lcd_raw_rec_checkpoint.c'
    if a.raw_menu:
        source=ROOT/'z7-native-modules/plugins/lcd_raw_menu_checkpoint.c'
    if a.iso_double_press:
        source=ROOT/'z7-native-modules/plugins/lcd_iso_double_press_checkpoint.c'
    if a.subselector_nav:
        source=ROOT/'z7-native-modules/plugins/lcd_subselector_nav_checkpoint.c'
    if a.focal_display:
        source=ROOT/'z7-native-modules/plugins/lcd_focal_display_checkpoint.c'
    if a.af_on_function:
        source=ROOT/'z7-native-modules/plugins/lcd_af_on_function_checkpoint.c'
    if a.type_a_horizon or a.compact_histogram:
        source=ROOT/'z7-native-modules/plugins'/('lcd_display_styles_checkpoint.c' if a.type_a_horizon and a.compact_histogram else 'lcd_type_a_horizon_checkpoint.c' if a.type_a_horizon else 'lcd_compact_histogram_checkpoint.c')
    if a.settings_row_style:
        source=ROOT/'z7-native-modules/plugins'/('lcd_display_styles_row_style_checkpoint.c' if a.type_a_horizon else 'lcd_settings_row_style_checkpoint.c')
    if a.wide_af_detect:
        source=ROOT/'z7-native-modules/plugins/lcd_wide_af_detect_checkpoint.c'
    if a.wonderlantern:
        a.wide_af_detect=a.focal_display=a.iso_double_press=a.af_on_function=a.subselector_nav=True
        a.type_a_horizon=a.compact_histogram=a.settings_row_style=True
        source=ROOT/'z7-native-modules/plugins/lcd_wonderlantern_checkpoint.c'
    if a.native_placement:
        source=ROOT/'z7-native-modules/plugins/lcd_native_placement_checkpoint.c'
    if a.subject_track:
        source=ROOT/'z7-native-modules/plugins/lcd_subject_track_checkpoint.c'
    if a.comp_ref_d18:
        source=ROOT/'z7-native-modules/plugins/lcd_comp_ref_row_checkpoint.c'
    if a.screenshot:
        source=ROOT/'z7-native-modules/plugins/lcd_screenshot_checkpoint.c'
    if a.splash:
        source=ROOT/'z7-native-modules/plugins/lcd_splash_checkpoint.c'
    if a.starlight_menu_repair:
        source=ROOT/'z7-native-modules/plugins/lcd_starlight_menu_repair_checkpoint.c'
    if a.starlight_trigger_repair:
        source=ROOT/'z7-native-modules/plugins/lcd_starlight_trigger_repair_checkpoint.c'
    if a.starlight_guard_log:
        source=ROOT/'z7-native-modules/plugins/lcd_starlight_guard_log_checkpoint.c'
    if a.starlight_manual_lens:
        source=ROOT/'z7-native-modules/plugins/lcd_starlight_manual_lens_checkpoint.c'
    if a.starlight_reference_calibration:
        source=ROOT/'z7-native-modules/plugins/lcd_starlight_reference_calibration_checkpoint.c'
    if a.video_rotation:
        source=ROOT/'z7-native-modules/plugins/lcd_video_rotation_checkpoint.c'
    if a.playback_log:
        source=ROOT/'z7-native-modules/plugins/lcd_playback_log_checkpoint.c'
    if a.comp_ref:
        source=ROOT/'z7-native-modules/plugins/lcd_comp_ref_checkpoint.c'
    if a.net_log:
        source=ROOT/'z7-native-modules/plugins/lcd_net_log_checkpoint.c'
    if a.net_observe:
        source=ROOT/'z7-native-modules/plugins/lcd_net_observe_checkpoint.c'
    if a.movie_shutter_log:
        source=ROOT/'z7-native-modules/plugins/lcd_movie_shutter_log_checkpoint.c'
    if a.movie_slow_range:
        source=ROOT/'z7-native-modules/plugins/lcd_movie_slow_range_checkpoint.c'
    if a.playback_shadow_log:
        source=ROOT/'z7-native-modules/plugins/lcd_playback_shadow_log_checkpoint.c'
    if photo_zebras:
        source=ROOT/'z7-native-modules/plugins/lcd_photo_highlights_checkpoint.c'
    defines=tuple(n for enabled,n in ((a.grid_2x2,'Z7_GRID_2X2'),(a.battery_red,'Z7_BATTERY_RED'),(issue15,'Z7_HISTOGRAM_CLEAR')) if enabled)
    out.mkdir(parents=True)
    packet,meta=build(source,zig=ZIG.resolve(),function_details=functions,defines=defines,scratch=out/'scratch')
    again,other=build(source,zig=ZIG.resolve(),function_details=other_functions,defines=defines,scratch=out/'scratch')
    assert packet==again and meta==other and functions==other_functions
    inputs={};pending=[source,SDK/'module.ld']
    while pending:
        path=pending.pop().resolve();name=path.relative_to(ROOT).as_posix()
        if name in inputs:continue
        assert path.is_relative_to(ROOT/'z7-native-modules')
        inputs[name]=hashlib.sha256(path.read_bytes()).hexdigest()
        for include in re.findall(r'^\s*#\s*include\s+"([^"]+)"',path.read_text(encoding='utf-8'),re.M):
            choices=[(path.parent/include).resolve(),(SDK/include).resolve()]
            match=next((p for p in choices if p.is_file()),None)
            assert match is not None,(name,include)
            pending.append(match)
    if persistent:
        assert all(n in meta['symbols'] for n in ('highlight_combined_worker' if photo_highlights else 'persistence_worker','persistence_prepare','z7_settings_files_write'))
    else:
        assert not any(n.startswith(('persistence_','z7_persistence_','z7_settings_files_')) for n in meta['symbols'])
    meta.update(kind='original-Z7-LCD-settings-root-checkpoint' if settings_root else 'original-Z7-LCD-grid-persistence-checkpoint' if grid_persistence else 'original-Z7-LCD-startup-grid-checkpoint' if startup else 'original-Z7-LCD-persistence-checkpoint' if persistent else 'original-Z7-LCD-volatile-checkpoint',module_sha256=hashlib.sha256(packet).hexdigest(),file_bytes=len(packet),
                source_inputs_sha256=inputs,function_details=functions,api_minimum_bytes=72 if photo_highlights else 44,reproducible=True,
                dependency_scope='Conservative recursive quoted includes, including inactive conditional dependencies',
                do_not_stage=True,hardware_test_authorized=False,firmware_image=False,
                configuration=dict(persistent_settings=persistent,worker_registration_enabled=persistent,initial_grid_delta_only=startup,grid_layout_persistence=grid_persistence,settings_root_entry=settings_root,settings_category_entry=settings_category,settings_label_refresh=label_refresh,histogram_presets=histogram_presets,movie_battery=movie_battery,information_page=information_page,photo_highlights=photo_highlights,combined_preferences=photo_highlights,movie_orientation=a.movie_orientation,shutter_sound=a.shutter_sound or a.sound_lab or a.shutter_sound_9 or a.shutter_sound_exif or a.inverted_playback or a.sound_folder or a.folder_playback or a.vr_probe or a.vr_move or a.vr_restore or a.pixel_series or a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone or a.af_buttons,sound_lab=a.sound_lab,sound_levels=9 if (a.shutter_sound_9 or a.shutter_sound_exif or a.inverted_playback or a.sound_folder or a.folder_playback or a.vr_probe or a.vr_move or a.vr_restore or a.pixel_series or a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone or a.af_buttons) else 7 if a.shutter_sound else None,exif_orientation=a.shutter_sound_exif or a.inverted_playback or a.sound_folder or a.folder_playback or a.vr_probe or a.vr_move or a.vr_restore or a.pixel_series or a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone or a.af_buttons,inverted_playback=a.inverted_playback or a.folder_playback or a.vr_probe or a.vr_move or a.vr_restore or a.pixel_series or a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone or a.af_buttons,sound_folder=a.sound_folder or a.folder_playback or a.vr_probe or a.vr_move or a.vr_restore or a.pixel_series or a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone or a.af_buttons,vr_probe=a.vr_probe,vr_move=a.vr_move or a.vr_restore or a.pixel_series or a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone,vr_restore=a.vr_restore or a.pixel_series or a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone,pixel_series=a.pixel_series or a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone,pixel_release=a.pixel_release or a.pixel_probe or a.pixel_calib or a.pixel_shift or a.pixel_shift2 or a.pixel_deadzone,pixel_probe=a.pixel_probe or a.pixel_calib or a.pixel_deadzone,pixel_calib=a.pixel_calib,pixel_shift=a.pixel_shift or a.pixel_shift2,pixel_shift2=a.pixel_shift2,pixel_deadzone=a.pixel_deadzone,af_buttons=a.af_buttons),
                scope=('Combined LCD highlights/grid/page v4 preferences in separate Z7EXT slots; DSP/CFG read-only fallback; guarded offline movie publication' if a.movie_orientation else 'Combined LCD highlights/grid/page v4 preferences in separate Z7EXT slots; DSP/CFG read-only fallback' if photo_highlights else 'LCD preferences including grid shape, separate Z7DSP slots/v3 payload; legacy Z7CFG read-only fallback' if grid_persistence else 'Four compact LCD DISP presets, native grid/horizon/info groups/battery/focal; v1 preference journal, RAM-only grid layout' if persistent else 'Four compact LCD DISP presets, native grid/horizon/info groups/battery/focal; all preferences volatile'))
    meta['configuration']['pixel_menu']=a.pixel_menu
    if a.net_log:
        meta['configuration']['net_log']=True
    if a.net_observe:
        meta['configuration']['net_observe']=True
    if a.movie_shutter_log:
        meta['configuration']['movie_shutter_log']=True
    if a.movie_slow_range:
        meta['configuration']['movie_slow_range']=True
    if a.playback_shadow_log:
        meta['configuration']['playback_shadow_log']=True
    if a.playback_log:
        meta['configuration']['playback_log']=True
    if a.comp_ref:
        meta['configuration']['comp_ref']=True
    if a.video_rotation:
        meta['configuration']['video_rotation']=True
    if a.iso_double_press:
        meta['configuration'].update(iso_double_press=True,iso_double_press_row='Custom Setting f8, after f7 Reverse indicators',
                                     iso_double_press_values=['OFF','ON'],iso_double_press_default='OFF',iso_double_press_file='Z7ISO.DAT',
                                     iso_double_press_label_slot=52,iso_double_press_input='ISO switch polled each GUI update (SW1 bit 29, read only)',
                                     iso_double_press_source='WonderLantern/wonder-lantern-z7 (MIT) 2f61604')
    if a.trap_log:
        meta['configuration']['trap_log']=True
    if a.trap_dry:
        meta['configuration'].update(trap_log=True,trap_dry=True)
    if a.lv_boost:
        meta['configuration']['lv_boost']=True
    if a.starlight:
        meta['configuration']['lv_boost']=meta['configuration']['starlight']=True
    if a.merge_awake:
        meta['configuration']['lv_boost']=meta['configuration']['starlight']=meta['configuration']['merge_awake']=True
    if a.merge16:
        meta['configuration']['lv_boost']=meta['configuration']['starlight']=meta['configuration']['merge_awake']=meta['configuration']['merge16']=True
    if a.merge16_lk:
        meta['configuration']['lv_boost']=meta['configuration']['starlight']=meta['configuration']['merge_awake']=meta['configuration']['merge16']=True
        meta['configuration']['merge16_lk']=True
    if a.merge16_lk2:
        meta['configuration']['lv_boost']=meta['configuration']['starlight']=meta['configuration']['merge_awake']=meta['configuration']['merge16']=True
        meta['configuration'].update(merge16_lk=True,merge16_lk2=True,merge16_lk_agree=512)
    if a.trap_dry_lk2:
        meta['configuration']['lv_boost']=meta['configuration']['starlight']=meta['configuration']['merge_awake']=meta['configuration']['merge16']=True
        meta['configuration'].update(merge16_lk=True,merge16_lk2=True,merge16_lk_agree=512,trap_log=True,trap_dry=True,trap_dry_lk2=True)
    if a.trap_a14 or a.trap_fire:
        meta['configuration']['lv_boost']=meta['configuration']['starlight']=meta['configuration']['merge_awake']=meta['configuration']['merge16']=True
        meta['configuration'].update(merge16_lk=True,merge16_lk2=True,merge16_lk_agree=512,trap_log=True,trap_dry=True,trap_dry_lk2=True,
                                     trap_a14=True,photo_menu_native_row=True,pixel_row_style=True)
    if a.trap_fire:
        meta['configuration'].update(trap_fire=True,trap_dry=False,trap_hold_ms=200,trap_native_jobs_proved=False)
    if a.vr_survey:
        meta['configuration'].update(vr_survey=True,vr_survey_opcode=0xf040,vr_survey_chunk=128,vr_survey_file='Z7VRMAP.DAT',chip_writes=False)
    if a.vr_motion:
        meta['configuration'].update(vr_motion=True,vr_motion_file='Z7VRMOT.DAT',chip_writes=False,chip_commands=False)
    if a.raw_probe:
        meta['configuration'].update(raw_probe=True,raw_probe_file='Z7RVP.DAT',raw_probe_trigger='Z7RVB.RUN',raw_probe_crop='Z7RCnn.RAW',
                                     chip_writes=False,chip_commands=False,mmio_writes=False,card_writes_while_recording=False)
    if a.raw_rec:
        meta['configuration'].update(raw_rec=True,raw_rec_file='Z7RFnn.RAW',raw_rec_modes='1080p at 30 fps or less',raw_rec_max_frames=450,
                                     raw_rec_max_ms=15000,raw_rec_max_clips=4,card_writes_while_recording=True)
    if a.raw_menu:
        meta['configuration'].update(raw_menu=True,raw_menu_page='Movie shooting menu, after Movie file type',
                                     raw_menu_default='OFF',raw_menu_file='Z7RAW.ON')
    if a.subselector_nav:
        meta['configuration'].update(subselector_nav=True,subselector_nav_row='Custom Setting f10, after f7 Reverse indicators',
                                     subselector_nav_values=['OFF','ON'],subselector_nav_default='OFF',subselector_nav_file='Z7SSN.DAT',
                                     subselector_nav_label_slot=54,subselector_nav_hook='RAM word 0xA1815A74 (input-service callback, stock 0x10058AF9)',
                                     subselector_nav_scope='MENU (first page 0x00010002) and photo playback (page type 3, playback task phase 1); shooting unchanged')
    if a.focal_display:
        meta['configuration'].update(focal_display=True,focal_display_row='Custom Setting d13, after View all in continuous mode',
                                     focal_display_values=['OFF','Always display','Detailed view only'],focal_display_default='OFF',
                                     focal_display_file='Z7FLD.DAT',focal_display_label_slots=[55,56],
                                     focal_display_scope='rear LCD, landscape, photo live view; EVF and portrait unchanged')
    if a.af_on_function:
        meta['configuration'].update(af_on_function=True,af_on_function_row='Custom Setting f9, after f7 (Controls)',
                                     af_on_function_values=['OFF','AF-C','Center point'],af_on_function_default='OFF',
                                     af_on_function_file='Z7AFO.DAT',af_on_function_input='input task slots 4/5 (AF-ON down/up)',
                                     af_on_function_source='WonderLantern/wonder-lantern-z7 (MIT) 2f61604')
    if a.type_a_horizon or a.compact_histogram:
        meta['configuration'].update(display_styles_page='Display settings > each preset page, after Virtual horizon (all pages)',
                                     display_styles_values=['Z7','Z8'],display_styles_default='Z7',display_styles_file='Z7DSTY.DAT',
                                     display_styles_upstream='WonderLantern/wonder-lantern-z7 (MIT) 2f61604')
    if a.settings_row_style:
        meta['configuration'].update(settings_row_style=True,settings_row_style_scope='Display settings pages (slots 230-244) and the h entry (slots 45-46)',
                                     settings_row_style_font='module descriptor face 16, 75% width (nikon_row_style.h)')
    if a.type_a_horizon:
        meta['configuration'].update(type_a_horizon=True,type_a_horizon_slot='horizon controller widget +0x4C (W 0xA18293E8), stock 0x104663A3',
                                     type_a_horizon_outputs=['LCD 720x480','EVF 1280x960'],type_a_horizon_page=3)
    if a.compact_histogram:
        meta['configuration'].update(compact_histogram=True,compact_histogram_slot='histogram widget +0x4C (W 0xA18273F8), stock 0x102F1545',
                                     compact_histogram_bounds=[466,254,628,336],compact_histogram_stock_bounds=[475,269,675,370],
                                     compact_histogram_rect='RAM 0xA18273DE',compact_histogram_outputs=['LCD'])
    if a.splash:
        meta['configuration'].update(splash=True,splash_file='Z7SPLASH.RFG',splash_ms=2000,
                                     splash_end=['2 s','button change'],splash_spec='notes/SPLASH.md')
    if a.screenshot:
        meta['configuration'].update(screenshot=True,screenshot_version=3,screenshot_jpeg=True,screenshot_arm_file='Z7SHOT.ON',screenshot_files='Z7SHnnnn.BMP plus native DCIM JPEG',
                                     screenshot_log='Z7SLnnnn.LOG',screenshot_trigger='Fn1 freezes (input word 0xA1815A74), AF-ON while Fn1 held confirms',
                                     screenshot_popup_label_slot=240,screenshot_popup_object=1197,
                                     screenshot_spec='notes/SCREENSHOTS.md',screenshot_v2_notes='notes/Z7_SCREENSHOTS_V2.md')
    if a.comp_ref_d18:
        meta['configuration'].update(comp_ref=True,comp_ref_row='d18 Composition reference',comp_ref_levels=['OFF','25%','50%','75%'],
                                     comp_ref_file='Z7REF1.RFG',comp_ref_setting_file='Z7CRM.DAT',comp_ref_label_slots=[212,213,214],
                                     comp_ref_spec='notes/COMPOSITION_REFERENCE_D18.md')
    if a.subject_track:
        meta['configuration'].update(subject_track=True,subject_track_row='a16 Subject tracking',subject_track_file='Z7STK.DAT',
                                     subject_track_label_slots=[58,59],subject_track_spec='notes/SUBJECT_TRACKING.md')
    if a.native_placement:
        meta['configuration'].update(native_placement=True,native_placement_spec='notes/NATIVE_MENU_PLACEMENT.md',
                                     native_placement_rows=['d14 Virtual horizon type','d15 Histogram size','d16 Battery percentage',
                                                            'd17 Custom monitor shooting display (Display 1-5)',
                                                            'Setup: Shutter sound after Beep options (Volume, Type)',
                                                            'f2 Custom control assignment: AF-area mode (before None; + AF-ON deferred)'],
                                     native_placement_reset='Reset custom settings (page 0x126 Yes) also resets d14-d17 and the f2 AF-area roles',
                                      native_placement_label_slots=list(range(201,212))+([215,216] if a.comp_ref_d18 else [212,213]),
                                     native_placement_removed=['h Display settings (Custom Settings overview)','Extras page'],
                                     af_area_roles=True,af_area_roles_plus_af_on=False,af_area_roles_file='Z7AFR.DAT',af_area_roles_default='no button has a role',
                                     af_area_roles_buttons=['Fn1','Fn2','AF-ON','sub-selector center','movie record (AF-area mode only)'],
                                      af_area_roles_label_slots=[215,216] if a.comp_ref_d18 else [212,213],af_area_roles_ids=[0x7c21,0x7c29],
                                     af_area_roles_input='switch words polled each shooting-display update (read only); photo shooting screen only')
    if photo_zebras:
        meta['api_minimum_bytes']=72
        meta['configuration'].update(photo_zebras=True,photo_highlights_api=72,photo_highlights_source='JKWTCN/z7ii-extensions v0.35.0',photo_highlights_scope='rear LCD photo live view',photo_serial=True,photo_serial_magic='0x32535a37',photo_serial_requires_host=True)
    if issue15:
        meta['configuration'].update(histogram_clear=True,histogram_values=['Full','Small','Clr'],
                                     histogram_clear_scope='rear LCD photo live view; transparent compact background',
                                     issue15_spec='notes/ISSUE15_DISPLAY.md')
    if a.wide_af_detect:
        meta['configuration'].update(wide_af_detect=True,wide_af_detect_row='Custom Setting a15, after a14 Trap focus',
                                     wide_af_detect_values=['OFF','ON'],wide_af_detect_default='OFF',wide_af_detect_file='Z7WAD.DAT',
                                     wide_af_detect_label_slots=[51,57],
                                     wide_af_detect_routes='RAM copies of four detection spans (wide_af_detect_spans.h) in 16 RAM slots, '
                                     'display notify slot 0xA18B6108 (stock 0x1042B19B), drawer slot 0xA181B998 (stock 0x10523C9D)')
    if a.vr_write:
        meta['configuration'].update(vr_write=True,chip_writes=True,vr_write_opcode=0xf041,vr_write_address=0x5e,vr_write_length=2,
                                     vr_write_values=[100,50],vr_write_file='Z7VRWR.DAT')
    if a.starlight_menu_repair or a.starlight_trigger_repair or a.starlight_guard_log or a.starlight_manual_lens or a.starlight_reference_calibration:
        meta['configuration']['menu_page_label_recovery']=True
    if a.starlight_trigger_repair or a.starlight_guard_log or a.starlight_manual_lens or a.starlight_reference_calibration:
        meta['configuration']['pixel_photo_mode_byte']=True
    if a.starlight_reference_calibration:
        meta['configuration']['reference_calibration_targets']=[[0,0],[20,0],[0,0],[0,18],[0,0],[10,0],[0,0],[0,9],[0,0],[20,18],[0,0],[10,9],[0,0],[20,0],[0,0],[0,0]]
    if a.starlight_manual_lens or a.starlight_reference_calibration:
        meta['configuration']['manual_lens_aperture_policy']=True
    if a.starlight_guard_log or a.starlight_manual_lens or a.starlight_reference_calibration:
        meta['configuration']['capture_guard_log']=True
    if 'z7_about_mark' in meta['symbols']:
        meta['module_id']='%08X'%module_id(packet,meta,functions)
    meta['configuration']['pixel_nikon_menu']=a.pixel_nikon_menu
    if a.pixel_cal_measure:
        meta['configuration']['pixel_cal_measure']=True
    if a.pixel_merge2:
        meta['configuration']['pixel_merge2']=True
    if a.pixel_merge3:
        meta['configuration']['pixel_merge3']=True
    if a.pixel_merge8:
        meta['configuration']['pixel_merge8']=True
    if a.pixel_merge_jpeg:
        meta['configuration']['pixel_merge_jpeg']=True
    if a.pixel_merge_nefx:
        meta['configuration']['pixel_merge_nefx']=True
    if a.color_log:
        meta['configuration']['color_log']=True
    if a.precap_log:
        meta['configuration']['precap_log']=True
    if a.precap_copy:
        meta['configuration']['precap_copy']=True
    if a.precap:
        meta['configuration']['precap']=True
    if a.precap_admission:
        meta['configuration']['precap_admission']=True
    if a.precap_owned:
        meta['configuration']['precap_owned']=True
    if a.wide_af:
        meta['configuration']['wide_af']=True
    if a.reacquire:
        meta['configuration']['reacquire']=True
    if a.precap_af_wide:
        meta['configuration']['wide_area']=True
    if a.color_tint:
        meta['configuration']['color_tint']=True
    if a.color_style:
        meta['configuration']['color_style']=True
    if a.color_probe:
        meta['configuration']['color_probe']=True
    if defines:
        meta['configuration'].update(grid_2x2=a.grid_2x2,battery_red=a.battery_red)
        meta['compiler_defines']=defines
    (out/'Z7APP.BIN').write_bytes(packet)
    (out/'module.json').write_text(json.dumps(meta,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps(dict(bytes=len(packet),sha256=meta['module_sha256'],functions=len(functions),reproducible=True)))


if __name__=='__main__':main()
