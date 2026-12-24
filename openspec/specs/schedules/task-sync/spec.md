# schedules/task-sync Specification

## Purpose
A block added from a Todoist or Habitica item shares its completion with that item. This spec covers the server side: the sync request, items that cannot follow their block, failures and the lease. The link itself is specified in `schedules/blocks`, and the page's behavior in `frontend/external-sources`.

## Requirements

### Requirement: An item follows its block
`POST /api/blocks/<id>/sync-task/` SHALL bring the linked item to the block's current `is_completed`, without a schedule revision change. The server MUST read the item first and write only when it differs. An unlinked block or another user's block MUST return 404.
Enforced: backend/schedules/task_sync.py::sync_block_task, backend/todoist_sync/service.py::set_task_completed, backend/habitica_sync/service.py::set_task_completed

#### Scenario: Check and uncheck
- **WHEN** a linked block is checked and later unchecked
- **THEN** its item is completed and then reopened, and a repeated request sends nothing

Tests: backend/tests/test_task_sync.py::test_checkbox_completes_and_reopens_the_item

#### Scenario: Item already matches
- **WHEN** the item was completed in the provider's own app
- **THEN** it is read and not written

Tests: backend/tests/test_task_sync.py::test_an_item_already_in_the_wanted_state_is_only_read

#### Scenario: Undo
- **WHEN** Undo restores the block as not completed
- **THEN** the link is `pending` and the next request reopens the item

Tests: backend/tests/test_task_sync.py::test_undo_restores_a_block_with_its_sync_state

#### Scenario: Access
- **WHEN** the block has no link or belongs to another user
- **THEN** the response is 404 and no provider is called

Tests: backend/tests/test_task_sync.py::test_another_users_block_is_not_found, backend/tests/test_task_sync.py::test_an_unlinked_block_and_other_methods_are_refused

### Requirement: Items that cannot follow
A Habitica daily SHALL be scored only from a block of the user's current day. A repeating Todoist task SHALL be closed at most once per link, MUST NOT be closed when it is due after the block's day, and MUST NOT be reopened after it moved to its next date. These cases SHALL report `skipped` with a reason, not an error.
Enforced: backend/habitica_sync/service.py::set_task_completed, backend/todoist_sync/service.py::set_task_completed

#### Scenario: Daily on another day
- **WHEN** a daily's block of yesterday or tomorrow is checked
- **THEN** nothing is scored and the reason is `daily_other_day`

Tests: backend/tests/test_task_sync.py::test_a_daily_is_scored_only_from_todays_block

#### Scenario: Repeating task
- **WHEN** a repeating task's block is checked, unchecked and checked again
- **THEN** the task is closed once, and unchecking reports `recurring_moved`

Tests: backend/tests/test_task_sync.py::test_a_repeating_task_is_closed_once

#### Scenario: Occurrence finished in Todoist
- **WHEN** a repeating task is due after the block's day in the user's time zone and the block is checked
- **THEN** nothing is closed and the reason is `recurring_moved`

Tests: backend/tests/test_task_sync.py::test_an_occurrence_finished_in_todoist_leaves_the_next_one_open

### Requirement: Failures keep the block
A provider failure SHALL leave the block unchanged and be stored on the link as `failed` with a reason, for that checkbox state only. Only a request with `retry` SHALL repeat it. When the answer to a write is lost, the item's state MUST count as unknown, so that a later request reads it again.
Enforced: backend/schedules/task_sync.py::_sync, backend/schedules/task_links.py::sync_state

#### Scenario: Provider refuses
- **WHEN** the provider answers 401, 404, 429 or 500, times out, or no account is connected
- **THEN** the block stays completed, the link is `failed` with the reason, a plain request returns the stored failure, and a request with `retry` succeeds

Tests: backend/tests/test_task_sync.py::test_a_failure_keeps_the_block_done_until_retry, backend/tests/test_task_sync.py::test_a_disconnected_account_is_named

#### Scenario: Lost answer
- **WHEN** a write times out after it reached the provider
- **THEN** a retry does not close the next occurrence, and unchecking still reopens the item

Tests: backend/tests/test_task_sync.py::test_a_lost_answer_does_not_close_the_next_occurrence, backend/tests/test_task_sync.py::test_unchecking_after_a_lost_answer_still_reopens

#### Scenario: Score refused by Habitica
- **WHEN** Habitica answers 401 to a score right after a successful read
- **THEN** the reason is not `credentials`

Tests: backend/tests/test_task_sync.py::test_habitica_refusing_a_score_is_not_a_credentials_error

### Requirement: One request per link
A lease SHALL allow one provider call sequence per link at a time and expire when its holder disappears. A holder that lost the lease MUST NOT write. No database transaction SHALL be open during a provider call.
Enforced: backend/schedules/task_sync.py::_claim, backend/schedules/task_sync.py::_write

#### Scenario: Two tabs
- **WHEN** a second request arrives during the first
- **THEN** it reports `syncing` and calls no provider; an expired lease can be taken over

Tests: backend/tests/test_task_sync.py::test_two_tabs_write_once, backend/tests/test_task_sync.py::test_an_abandoned_request_frees_the_link

#### Scenario: Checkbox changed meanwhile
- **WHEN** the block is unchecked during the request
- **THEN** the reply is `pending` and the next request reopens the item

Tests: backend/tests/test_task_sync.py::test_a_change_during_the_request_asks_for_another_sync

#### Scenario: Item added again meanwhile
- **WHEN** the item is added to the day again during a request
- **THEN** the late request writes nothing

Tests: backend/tests/test_task_sync.py::test_a_late_result_does_not_touch_an_item_added_again
