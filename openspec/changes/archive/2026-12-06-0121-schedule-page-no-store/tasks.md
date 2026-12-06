# 0121 — schedule page no-store tasks

## Implementation
- [x] Failing backend tests for `Cache-Control` on 200 HTML, 200 Inertia partial, 400 and 503
- [x] `_private_no_store` wrapper on `schedule_view`
- [x] `schedule-cross-device-freshness.mjs` uses `djangoToday()`
- [x] `docs/features/0121_PLAN.md`
- [x] OpenSpec delta and validate; archive before merge

## Verification
- [x] `make check`
- [x] `make frontend-build`
