# 0115 — Schedule freshness across devices (issue #345)

## Why

Long-lived Schedule tabs and installed PWAs keep an in-memory canonical snapshot bootstrapped once from Inertia. Changes from another device or tab do not appear until a full reload because `refreshSchedule()` ran only after local writes, conflicts, or coordinator handoff.

## What Changes

- Add `useScheduleFreshness` (resume listeners + 45 s visible polling) wired from `useSchedulePageController`.
- Throttle resume refreshes to one per 10 s; skip while `scheduleRevision.busy`; defer one refresh after busy clears.
- Partial Inertia reload of `blocks` and `schedule` only (existing `refreshSchedule()`).

## Capabilities

- `frontend/schedule-page`: ADDED requirement for background schedule freshness.

## Impact

Frontend only on the Schedule page. No backend, API, or migration change. Design: `docs/features/0115_PLAN.md`.