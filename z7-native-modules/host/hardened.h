/* SPDX-License-Identifier: MIT; independent original-Z7 C 3.80 host policy. */
#ifndef Z7_HOST_HARDENED
#error Hardened policy must be opt-in
#endif
/* Updater patterns: 0x115221C0 table, 0x11BABB64 and 0x11BABBF4.
 * These fixed names are the C3.80 release and its extracted EG module.
 * No file is created, read into memory, or handed to the updater here. */
static uint32_t z7_host_update_present(struct z7_host_state *s)
{
    static const char *const names[] = {"A:\\EG161080.BIN", "A:\\Z_7_0380.BIN"};
    for (uint32_t i = 0; i < 2; ++i) {
        uint32_t file[10];
        for (uint32_t j = 0; j < 10; ++j) ((volatile uint32_t *)file)[j] = 0;
        FN(0x102d8563u, void, uint32_t *, const char *)(file, names[i]);
        uint32_t result = FN(0x102d8567u, uint32_t, uint32_t *, uint32_t, uint32_t)(file, 0, 0);
        uint32_t found = result == Z7_HOST_FS_OK;
        uint32_t descriptor = file[2];
        if ((int32_t)descriptor >= 0) {
            uint32_t closed = close_file(file);
            if (closed != Z7_HOST_FS_OK) {
                s->retained_fd = descriptor;
                s->native_result = closed;
                return Z7_HOST_CLOSE_FAILED;
            }
        }
        if (found) return Z7_HOST_UPDATE_PRESENT;
    }
    return Z7_HOST_IDLE;
}
