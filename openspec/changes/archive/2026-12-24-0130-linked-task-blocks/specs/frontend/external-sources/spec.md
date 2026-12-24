## ADDED Requirements

### Requirement: Add an item to the day
Each Todoist and Habitica row on the schedule page SHALL offer a button that sends the item's title to the AI chat at once with its `source_task`. The button SHALL show whether the item is free, queued, being added, in the day or blocked, and MUST NOT send an item twice. With a linked block it SHALL scroll to the block and highlight it once.
Enforced: frontend/src/composables/useAddToDay.ts::provideAddToDay, frontend/src/components/AddToDayButton.vue::add-to-day

#### Scenario: Add
- **WHEN** the user selects the button of a free item
- **THEN** one message with the item is sent, and the button becomes "In your day" once the block is linked

Tests: frontend/tests/addToDay.test.ts::Add to day::sends the item at once and turns into a link to its block, frontend/tests/addToDay.test.ts::Add to day::sends a Habitica item with its provider

#### Scenario: Chat busy
- **WHEN** a chat turn or another write is in progress
- **THEN** the item waits in the message queue with its source, and further items are blocked when the queue is full

Tests: frontend/tests/addToDay.test.ts::Add to day::queues other items with their source and refuses more when the queue is full, frontend/tests/addToDay.test.ts::Add to day::waits in the queue while another write is being saved

#### Scenario: Question about the item
- **WHEN** the AI asks about the item
- **THEN** the button stays waiting and the answer is sent as an ordinary turn

Tests: frontend/tests/addToDay.test.ts::Add to day::stays waiting while its own question is open, and the answer is an ordinary turn

#### Scenario: Failed message
- **WHEN** the user retries, recovers or moves a failed message to a new chat
- **THEN** the message keeps its item

Tests: frontend/tests/addToDay.test.ts::Add to day::Retry sends the same item again, frontend/tests/addToDay.test.ts::Add to day::New chat keeps the item of the failed message, frontend/tests/addToDay.test.ts::Add to day::Recover repeats the frozen request with its item

#### Scenario: Linked item
- **WHEN** the user selects the button of an item in the day
- **THEN** its block is highlighted and nothing is sent; deleting the block frees the item

Tests: frontend/tests/addToDay.test.ts::Add to day::shows the linked block once and never adds it again, frontend/tests/addToDay.test.ts::Add to day::comes back when the block is gone

### Requirement: Link badge on a block
A block linked to an item SHALL show a badge that names its provider in an accessible label.
Enforced: frontend/src/components/TaskLinkBadge.vue::task-link-badge, frontend/src/composables/useAddToDay.ts::provideAddToDay

#### Scenario: Linked block
- **WHEN** a block is linked to a Todoist item
- **THEN** it shows a badge labelled "Linked to Todoist"

Tests: frontend/tests/addToDay.test.ts::Add to day::sends the item at once and turns into a link to its block
