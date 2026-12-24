## ADDED Requirements

### Requirement: Shared completion on the page
The schedule page SHALL start one sync request for each link that is `pending`, whatever changed the checkbox, and show the running state on the block. After a failure or a missing answer it SHALL show an error with Retry and MUST NOT repeat the request by itself.
Enforced: frontend/src/composables/useTaskSync.ts::provideTaskSync, frontend/src/components/TaskSyncStatus.vue::task-sync

#### Scenario: Check a linked block
- **WHEN** the user checks a linked block
- **THEN** the block shows "Syncing…" and then its badge, and the item's panel is refreshed

Tests: frontend/tests/taskSync.test.ts::Task sync::syncs the item after the block is checked, and shows it

#### Scenario: Failure
- **WHEN** the sync fails or gets no answer
- **THEN** the block stays checked and shows "Not synced with" the provider, and only Retry sends it again

Tests: frontend/tests/taskSync.test.ts::Task sync::keeps the block done on failure and repeats only by Retry, frontend/tests/taskSync.test.ts::Task sync::does not repeat a failure stored on the server, frontend/tests/taskSync.test.ts::Task sync::offers Retry once when the server gives no answer

#### Scenario: Change during a request
- **WHEN** the checkbox changes before the answer arrives, or another tab is syncing
- **THEN** the page asks again after the answer, or after a pause

Tests: frontend/tests/taskSync.test.ts::Task sync::asks again when the checkbox changed during the request, frontend/tests/taskSync.test.ts::Task sync::waits for another tab before it asks

### Requirement: Panel checkbox of a linked item
Completing a linked item in its panel SHALL complete its block with an Undo entry, instead of calling the provider directly. The row SHALL be hidden while the block is completed. The checkbox SHALL be disabled while the day is being saved and reset when the write is refused.
Enforced: frontend/src/composables/useTaskSync.ts::provideTaskSync, frontend/src/components/TodoistTasksPanel.vue::onComplete, frontend/src/components/HabiticaTasksSection.vue::onComplete

#### Scenario: Tick a linked item
- **WHEN** the user ticks a linked item
- **THEN** its block is completed and synced; an unlinked item is completed as before

Tests: frontend/tests/taskSync.test.ts::Panel checkbox of a linked item::completes the block, which then syncs the item, frontend/tests/taskSync.test.ts::Panel checkbox of a linked item::completes an unlinked item as before

#### Scenario: Refused write
- **WHEN** the block cannot be saved
- **THEN** the panel checkbox is reset

Tests: frontend/tests/taskSync.test.ts::Panel checkbox of a linked item::resets when the write is refused

#### Scenario: Uncheck the block
- **WHEN** the user unchecks the block
- **THEN** the row returns to the panel

Tests: frontend/tests/taskSync.test.ts::Panel checkbox of a linked item::brings the row back when the block is unchecked

## MODIFIED Requirements

### Requirement: Link badge on a block
A block linked to an item SHALL show a badge that names its provider in an accessible label. When the item cannot follow the block, the label SHALL say why.
Enforced: frontend/src/components/TaskLinkBadge.vue::task-link-badge, frontend/src/composables/useTaskSync.ts::provideTaskSync

#### Scenario: Linked block
- **WHEN** a block is linked to a Todoist item
- **THEN** it shows a badge labelled "Linked to Todoist"

Tests: frontend/tests/addToDay.test.ts::Add to day::sends the item at once and turns into a link to its block

#### Scenario: Item cannot follow
- **WHEN** a Habitica daily's block is checked on another day
- **THEN** the badge says that Habitica counts a daily only on the current day, without an error

Tests: frontend/tests/taskSync.test.ts::Task sync::explains an item that cannot follow, without an error
