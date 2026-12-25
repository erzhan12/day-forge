## MODIFIED Requirements

### Requirement: Leaving with queued messages
With queued messages, the page SHALL ask before an Inertia visit or Logout, hold the queue while asking, and discard it before leaving. A reload or tab close SHALL trigger the browser confirmation. Partial reloads SHALL never be stopped.
Enforced: frontend/src/composables/useSchedulePageController.ts::useSchedulePageController, frontend/src/pages/Schedule.vue::logout

#### Scenario: Confirmed visit
- **WHEN** the user confirms leaving
- **THEN** the queue is emptied, nothing more is sent, and the same visit is repeated

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::stops a visit, holds the queue, and repeats the visit after confirmation

#### Scenario: Cancelled visit
- **WHEN** the user stays
- **THEN** the queue continues

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::continues the queue when the user stays

#### Scenario: Background reload
- **WHEN** the page reloads part of its data
- **THEN** the reload is not stopped

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::never stops a partial reload or a prefetch

#### Scenario: Reload or tab close
- **WHEN** the browser is about to unload the page
- **THEN** it asks only while messages wait

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::asks the browser to confirm a reload only while messages wait

#### Scenario: Second attempt while asking
- **WHEN** another visit starts while the page is still asking
- **THEN** it replaces the first: confirming performs only the latest visit, and staying performs neither

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::repeats only the latest visit when a second one arrives while asking, frontend/tests/chatQueue.test.ts::discarding the queue::drops both visits and continues the queue when the user stays after a second one
