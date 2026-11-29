## ADDED Requirements

### Requirement: Background schedule freshness
The Schedule page SHALL partial-reload `blocks` and `schedule` when the document becomes visible, on `pageshow`, when the browser goes online, and on window focus (throttled), and on a fixed interval while visible, unless a schedule write or reconciliation is in progress.
Enforced: frontend/src/composables/useScheduleFreshness.ts::useScheduleFreshness, frontend/src/composables/useSchedulePageController.ts::useSchedulePageController

#### Scenario: Tab visible again
- **WHEN** the tab was hidden and becomes visible
- **THEN** the page reloads schedule props at most once per throttle window

Tests: frontend/tests/useScheduleFreshness.test.ts::useScheduleFreshness::refreshes once when the tab becomes visible again

#### Scenario: Back-forward cache restore
- **WHEN** a persisted `pageshow` event fires
- **THEN** the page reloads schedule props

Tests: frontend/tests/useScheduleFreshness.test.ts::useScheduleFreshness::refreshes on pageshow including bfcache restore

#### Scenario: Browser online
- **WHEN** the browser fires `online`
- **THEN** the page reloads schedule props under the resume throttle

Tests: frontend/tests/useScheduleFreshness.test.ts::useScheduleFreshness::refreshes when the browser goes online

#### Scenario: Visible polling
- **WHEN** the tab stays visible and the writer is idle
- **THEN** the page reloads schedule props on the poll interval and not while hidden

Tests: frontend/tests/useScheduleFreshness.test.ts::useScheduleFreshness::polls on the configured interval while visible, frontend/tests/useScheduleFreshness.test.ts::useScheduleFreshness::skips poll ticks while the document is hidden

#### Scenario: Writer busy
- **WHEN** a mutation or reconciliation is in progress
- **THEN** freshness reloads are skipped and a deferred reload runs once when idle

Tests: frontend/tests/useScheduleFreshness.test.ts::useScheduleFreshness::does not refresh while busy and runs a deferred refresh when idle

#### Scenario: Teardown
- **WHEN** the page controller unmounts
- **THEN** listeners and the poll timer stop

Tests: frontend/tests/useScheduleFreshness.test.ts::useScheduleFreshness::stops timers and listeners after unmount