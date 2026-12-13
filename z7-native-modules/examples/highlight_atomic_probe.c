/* SPDX-License-Identifier: MIT. Compiled fault-injection entry points only. */
#include "native_warning_host_probe.c"
#include "../plugins/highlight_epoch.h"
#include "../plugins/highlight_lease.h"
#include "../plugins/highlight_request.h"
#include "../plugins/cache_observation.h"
struct z7_highlight_publication atomic_publication;
struct z7_highlight_view atomic_view;
struct z7_highlight_lease atomic_lease;
struct z7_highlight_lease_record atomic_record;
struct z7_highlight_request atomic_request;
struct z7_cache_observation atomic_cache;
uint32_t atomic_publish(void) { return z7_highlight_publish(&atomic_publication, &atomic_view); }
uint32_t atomic_lease_publish(void) { return z7_highlight_lease_publish(&atomic_lease, &atomic_record); }
uint32_t atomic_submit(void) { return z7_highlight_request_submit_deferred(&atomic_request, 1, 1); }
uint32_t atomic_begin(void) { return z7_highlight_request_begin(&atomic_request, atomic_request.descriptor, 1); }
uint32_t atomic_cancel(void) { z7_highlight_request_cancel_claim(&atomic_request); return atomic_request.state; }
uint32_t atomic_reap(void) { return z7_highlight_request_reap(&atomic_request); }
uint32_t atomic_cache_begin(void) { return z7_cache_observation_begin(&atomic_cache); }
uint32_t atomic_cache_end(void) { z7_cache_observation_end(&atomic_cache, 1); return atomic_cache.halted; }
uint32_t atomic_readers(void) {
    struct z7_highlight_context c;
    struct z7_highlight_snapshot s;
    struct z7_highlight_lease_snapshot l;
    uint32_t ticket;
    z7_highlight_request_end(&atomic_request);
    return z7_highlight_context_read(&c) + z7_highlight_snapshot(&atomic_publication, &s) +
        z7_highlight_lease_read(&atomic_lease, &l) + z7_cache_observation_ticket(&atomic_cache, &ticket);
}
