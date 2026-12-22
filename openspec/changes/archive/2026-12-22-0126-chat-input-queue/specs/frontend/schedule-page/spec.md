## MODIFIED Requirements

### Requirement: Conflict and unknown outcomes reconcile
A `409 schedule_changed` or `pending_intent_stale`, or an unknown outcome (no status, 5xx, or a non-ok status below 300), SHALL invalidate history and hold the writer while one partial Inertia reload runs; the write SHALL NOT be retried.
Enforced: frontend/src/composables/useScheduleRevision.ts::isScheduleRevisionConflict, frontend/src/composables/useScheduleRevision.ts::refreshSchedule

#### Scenario: Conflict
- **WHEN** a write returns `409 schedule_changed`
- **THEN** the writer stays busy until the reload callbacks finish and the POST is not repeated

Tests: frontend/tests/useScheduleRevision.test.ts::canonical schedule mutation owner::holds the conflict lease until reload callbacks finish and never retries the POST

#### Scenario: Unknown outcome
- **WHEN** a write fails without a definite status
- **THEN** the page reconciles once and stays busy until the reload completes

Tests: frontend/tests/useChat.test.ts::useChat::reconciles an unknown outcome once and keeps the writer busy until reload completes, frontend/tests/useScheduleRevision.test.ts::historical undo chain::invalidates history on unknown write result even when fresh GET has the same revision

#### Scenario: Reconcile reload fails
- **WHEN** the reload after an unknown or conflicting write fails
- **THEN** writes stay locked, and Reload schedule or the browser coming online repeats the reload and unlocks them

Tests: frontend/tests/chatQueue.test.ts::unconfirmed result::unlocks the schedule through resync after the reload failed as well
