/* SPDX-License-Identifier: MIT; independent original-Z7 C 3.80 host policy. */
#ifndef Z7_HOST_HARDENED
#error Hardened policy must be opt-in
#endif
/* Updater pattern tables 0x115221C0 / 0x11522260, matcher 0x101B7C50.
 * Directory entries: short 8.3 name at zero; optional UTF-16 LFN at +14.
 * The updater matches the short name, then uses 0x101B6C12 to open the LFN.
 * Native listing completes synchronously before request-owned state retires. */
static uint32_t z7_host_update_entry(const uint8_t *entry)
{
    struct z7_host_state *s = (void *)(uintptr_t)Z7_HOST_STATE;
    if (!entry) return 1;
    if (!s->update_scan_active) return 1;
    if (entry[0x20e] & 0x10u) return 0; /* Same directory exclusion as updater. */
    static const uint32_t patterns[] = {
        0x11babb64u,
        0x11babb74u,
        0x11babb84u,
        0x11babb94u,
        0x11babba4u,
        0x11babbb4u,
        0x11babbc4u,
        0x11babbd4u,
        0x11babbe4u,
        0x11babbf4u,
        0x11babc04u,
        0x11babc14u,
        0x11babc24u,
        0x11babc34u,
        0x11babc54u,
        0x11babc64u,
        0x11babc74u,
        0x11babc84u,
        0x11babc94u,
        0x11babca4u,
        0x11babcb4u,
        0x11babcc4u,
        0x11babcd4u,
    };
    for (uint32_t i = 0; i < sizeof(patterns)/sizeof(patterns[0]); ++i)
        if (FN(0x101b7c51u, uint32_t, uint32_t, const char *, const char *)(0,
                (const char *)(uintptr_t)patterns[i], (const char *)entry)) {
            s->update_scan_found = 1;
            return 1;
        }
    return 0;
}
static uint32_t z7_host_update_present(struct z7_host_state *s)
{
    char selected[16];
    /* Original updater's current-card prefix selection, without global scratch. */
    FN(0x101b7c1bu, void, char *)(selected);
    if (!((selected[0]=='A' || selected[0]=='B') && selected[1]==':' && selected[2]=='\\' && !selected[3]))
        return Z7_HOST_NO_FILE;
    for (uint32_t drive = 0; drive < (selected[0]=='B' ? 2u : 1u); ++drive) {
        for (uint32_t folder = 0; folder < 2; ++folder) {
            char path[16];
            path[0] = drive ? 'B' : 'A'; path[1]=':'; path[2]='\\'; path[3]=0;
            if (folder) {
                const char *suffix=(const char *)(uintptr_t)0x11babc48u;
                for (uint32_t i=0;i<10;++i) path[3+i]=suffix[i];
            }
            s->update_scan_found=0; s->update_scan_active=1;
            __asm__ volatile("dmb sy" ::: "memory");
            uint32_t result=FN(0x102d87dbu,uint32_t,const char *,uint32_t,void *)(path,0x27u,(void *)z7_host_update_entry);
            __asm__ volatile("dmb sy" ::: "memory");
            s->update_scan_active=0;
            if (s->update_scan_found) return Z7_HOST_UPDATE_PRESENT;
            /* The updater also tolerates +4. Its mapper merges several native
             * errors there, so only exact success proves a clean scan here. */
            if (result!=Z7_HOST_FS_OK) {
                s->native_result=result;
                return Z7_HOST_NO_FILE;
            }
        }
    }
    return Z7_HOST_IDLE;
}
