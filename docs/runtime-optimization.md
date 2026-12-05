# Knyaz runtime optimization
Baseline Railway: 306 MB current, 225 MB 24h average, 342 MB peak. CPU average 0.00046 vCPU. No per-process breakdown before changes. Chromium acquisitions used to run inside the long-lived Gunicorn worker; that can retain Python allocator/Playwright resources after browser closure, but causality requires measurement.
- Preserve one Gunicorn worker and two request threads. The existing schedules remain 00:00–01:00 Moscow for prices and 05:35 for reviews.
- Browser acquisitions run in short-lived process groups with bounded result, exclusive lock and timeouts; cleanup on success/failure/timeout. No credentials in the fetcher, and no new publication path.
- Preserve the original external extraction logic and last-known data. No change to layout or public assets. Review HTML is written atomically, config cache invalidates by file identity and admin writes share the price lock.
- Private KNYAZ_MEMORY and KNYAZ_FETCH logs support process-level comparison. Build tests include offline real Chromium launch and authenticated manual sync mocked tests.
- No paid volume, no sleep mode, no hard RAM cap. Actual night run and post-sync RAM must be monitored before declaring the long-term memory reduction confirmed.
