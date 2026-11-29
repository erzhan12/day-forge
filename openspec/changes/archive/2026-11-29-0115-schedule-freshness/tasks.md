# 0115 — schedule freshness tasks

## Implementation
- [x] `useScheduleFreshness` composable (resume throttle, poll, busy deferral, coalesced reload)
- [x] Wire from `useSchedulePageController`
- [x] `frontend/tests/useScheduleFreshness.test.ts`
- [x] `frontend/scripts/playwright/schedule-cross-device-freshness.mjs`
- [x] `docs/features/0115_PLAN.md`
- [x] OpenSpec delta and validate; archive before merge

## Verification
- [x] `make check`