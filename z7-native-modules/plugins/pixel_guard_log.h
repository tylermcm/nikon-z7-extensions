/* SPDX-License-Identifier: MIT. Read-only worker-side capture guard snapshots.
 * Existing-format Z7PIX.DAT entries per checkpoint, including cached effective
 * exposure getter/conversion observations. Never changes guards,
 * settings, sensor commands, file format or capture ordering. Values are read
 * sequentially, not an atomic hardware snapshot. */
static void z7_pn_guard_record(uint32_t phase,uint32_t point,const uint32_t *words)
{
    uint8_t bytes[VM_TELEMETRY_BYTES];
    for (uint32_t i=0;i<VM_TELEMETRY_BYTES;++i)
        bytes[i]=i<40u ? (uint8_t)(words[i>>2]>>(8u*(i&3u))) : 0;
    z7_vm_record(phase,point,0,bytes);
}
static void z7_pn_guard_snapshot(uint32_t point)
{
    uint32_t actual[7],exposure[6],setup_bad=0,exposure_bad=0;
    for (uint32_t i=0;i<7u;++i) {
        actual[i]=VM_F(0x104065a5u,uint32_t,uint32_t)(z7_pn_setup_keys[i]);
        if (actual[i]!=z7_pn_setup_target[i]) setup_bad|=1u<<i;
    }
    for (uint32_t i=0;i<6u;++i) {
        exposure[i]=z7_pn_exp_read(i);
        if (exposure[i]!=z7_pn_exp_applied[i]) exposure_bad|=1u<<i;
    }
    uint32_t mode=VM_W(0xa201d510u),ui=*(volatile uint8_t *)(uintptr_t)0xa18237c6u;
    uint32_t menu=sm_menu_visible(),quality=z7_pn_quality(),bracket=z7_pn_native_bracket_off();
    uint32_t reasons=(!z7_pn_mode ? 1u : 0u) | (z7_pm_cancel ? 2u : 0u) |
        (menu ? 4u : 0u) | ((mode&255u) ? 8u : 0u) | (ui ? 16u : 0u) |
        (!z7_pn_setup_ready ? 32u : 0u) | (quality!=1u ? 64u : 0u) |
        (!bracket ? 128u : 0u) | (setup_bad ? 256u : 0u) |
        ((z7_pn_job_active && exposure_bad) ? 512u : 0u) |
        (VM_W(0x104065a4u)!=0xbf03f5ceu ? 1024u : 0u) |
        (VM_W(VR_SLOT) ? 2048u : 0u);
    uint32_t words[10]={reasons,mode,ui,menu,z7_pn_mode,z7_pm_cancel,setup_bad,exposure_bad,quality,bracket};
    z7_pn_guard_record(0x40u,point,words);
    for (uint32_t i=0;i<7u;++i) words[i]=actual[i];
    words[7]=z7_pn_raw_error;words[8]=VM_W(VR_SW0);words[9]=VM_W(0xa1f90ab8u);
    z7_pn_guard_record(0x41u,point,words);
    for (uint32_t i=0;i<7u;++i) words[i]=z7_pn_setup_target[i];
    words[7]=VM_W(PN_INPUT_SLOT);words[8]=z7_pn_full_pending;words[9]=z7_pn_input_requests;
    z7_pn_guard_record(0x42u,point,words);
    for (uint32_t i=0;i<6u;++i) words[i]=exposure[i];
    words[6]=z7_pn_job_active;words[7]=z7_pn_exposure_owned;words[8]=z7_pn_job_error;words[9]=z7_pn_folder_result;
    z7_pn_guard_record(0x43u,point,words);
    for (uint32_t i=0;i<6u;++i) words[i]=z7_pn_exp_applied[i];
    words[6]=VM_W(VR_SLOT);words[7]=z7_pn_full_owned;words[8]=z7_pn_ok_cancels;words[9]=z7_pn_j_cancels;
    z7_pn_guard_record(0x44u,point,words);
    words[0]=z7_pn_exp_check_stage;words[1]=z7_pn_exp_bad_index;words[2]=z7_pn_group_stage;
    words[3]=z7_pn_group_requested;words[4]=z7_pn_job_groups;words[5]=z7_pn_job_shots;
    words[6]=z7_pn_job_total;words[7]=(uint32_t)z7_pn_base_tv;words[8]=z7_pn_group_target;words[9]=z7_pn_raw_ready;
    z7_pn_guard_record(0x45u,point,words);
#ifdef Z7_PIXEL_MANUAL_LENS
    words[0]=VM_W(0xa24e2600u);words[1]=z7_pn_lens_context_read();
    words[2]=z7_pn_lens_type;words[3]=z7_pn_lens_context;
    words[4]=z7_pn_manual_aperture;words[5]=z7_pn_lens_binding();
    for (uint32_t i=6;i<10u;++i) words[i]=0;
    z7_pn_guard_record(0x49u,point,words);
#endif
    static const uint32_t indices[3]={5,3,2};
    for (uint32_t i=0;i<3u;++i) {
        const uint32_t *trace=(const uint32_t *)&z7_pn_effective_trace[i];
        for (uint32_t j=0;j<8u;++j) words[j]=trace[j];
        words[8]=z7_pn_exp_applied[indices[i]];words[9]=indices[i];
        z7_pn_guard_record(0x46u+i,point,words);
    }
}
