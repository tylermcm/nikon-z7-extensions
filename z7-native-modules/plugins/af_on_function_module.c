/* SPDX-License-Identifier: MIT.
 * Audit-only build of af_on_function.h (Custom Setting f9, AF-ON function),
 * never staged. The card module inlines the GUI poll and the save worker into
 * other code; here each part is its own function so
 * tools/audit_z7_af_on_function.py can run it in unicorn against stock C 3.80
 * MAIN. z7_main installs nothing.
 */
#include "module.h"
#include "af_on_function.h"

__attribute__((noinline,used)) static uint32_t z7_afo_test_matches(void) { return z7_afo_matches(); }
__attribute__((noinline,used)) static void z7_afo_test_publish(uint32_t input_ready, uint32_t menu)
{
    z7_afo_menu=menu;
    z7_afo_publish(input_ready);
}
__attribute__((noinline,used)) static void z7_afo_test_gui(void) { z7_afo_gui(); }
__attribute__((noinline,used)) static void z7_afo_test_worker(void) { z7_afo_worker(); }

uint32_t z7_main(const struct z7_module_api *api)
{
    (void)api;
    return 1;   /* audit build: nothing to keep resident */
}
