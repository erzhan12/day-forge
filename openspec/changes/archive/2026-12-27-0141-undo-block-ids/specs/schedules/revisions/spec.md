## ADDED Requirements

### Requirement: Block IDs are never reused
The system SHALL raise SQLite's block ID counter to at least the highest block ID in the change history after every `migrate`, and MUST NOT lower it.
Enforced: backend/schedules/history.py::keep_block_ids_unique, backend/schedules/apps.py::SchedulesConfig.ready

#### Scenario: Block table rebuilt
- **WHEN** a migration rebuilds the block table after its newest block was deleted
- **THEN** the next block gets an ID that was never used, and a missing counter is created

Tests: backend/tests/test_block_history.py::test_migrate_keeps_the_id_counter_above_the_history, backend/tests/test_block_history.py::test_migrate_restores_a_missing_id_counter

#### Scenario: Look-alike after a rebuild
- **WHEN** a block is deleted, the table is rebuilt, a block with the same title is added and the deletion is undone
- **THEN** the original returns with its ID and creation time, and the new block is not taken for it

Tests: backend/tests/test_block_history.py::test_undo_after_a_rebuild_does_not_take_a_look_alike_for_the_original

## MODIFIED Requirements

### Requirement: Restore keeps block identity
The system SHALL keep the ID and creation time of each restored block that has a valid proof: update it in place if it exists, otherwise insert it under its ID. It MUST NOT overwrite a block of another day that has that ID. A block without a proof gets a new ID, unless the restore equals the day.
Enforced: backend/schedules/persistence.py::_persist_restore, backend/schedules/history.py::deleted_created_at

#### Scenario: Undo of an edit, an add and a delete
- **WHEN** an edit, an added block or a deletion is undone, alone or in a chain
- **THEN** every block of the snapshot has its earlier ID and `created_at`, including blocks the change did not touch

Tests: backend/tests/test_block_history.py::test_undo_keeps_ids_and_creation_times, backend/tests/test_block_history.py::test_undo_of_an_add_removes_only_that_block, backend/tests/test_block_history.py::test_undo_of_a_delete_brings_the_same_block_back, backend/tests/test_block_history.py::test_a_chain_of_undos_keeps_identity

#### Scenario: ID taken or creation time unknown
- **WHEN** the ID belongs to another day's block, or no deletion was recorded
- **THEN** the block gets a new ID that no other block of the restore brings back and the other day is unchanged, or it keeps its ID with the current time

Tests: backend/tests/test_block_history.py::test_a_taken_id_never_overwrites_another_day, backend/tests/test_block_history.py::test_an_automatic_id_does_not_take_one_the_restore_brings_back, backend/tests/test_block_history.py::test_a_block_without_a_deleted_event_gets_the_current_time

#### Scenario: No proof
- **WHEN** a restore sends blocks without proofs
- **THEN** they get new IDs and origin `unknown`; if every block of the day already has these values and origin `unknown`, nothing changes

Tests: backend/tests/test_block_history.py::test_a_restore_without_proof_is_a_new_block, backend/tests/test_block_history.py::test_a_restore_without_proof_that_equals_the_day_changes_nothing

#### Scenario: Look-alike blocks traded places
- **WHEN** two blocks with equal values swap their times and the swap is undone
- **THEN** the restore is not a no-op: each block and its task link return to their own slot

Tests: backend/tests/test_block_history.py::test_undo_of_swapping_two_look_alike_blocks

### Requirement: Block change history
The system SHALL record each accepted block change as an event with the day's revision, kind, source, time, the user's time zone and the values before and after, in the write's own transaction. A change of sort order alone is not recorded. A writer that changes blocks without naming a source MUST fail.
Enforced: backend/schedules/mutations.py::_execute, backend/schedules/history.py::record_events

#### Scenario: Create, update and delete
- **WHEN** a block is created, edited and deleted
- **THEN** three events hold the full values, the changed values, and the full values with `created_at`

Tests: backend/tests/test_block_history.py::test_create_update_delete_are_recorded

#### Scenario: Every source replays
- **WHEN** a day goes through manual edits, an import, Undo, a restore without proofs, a category deletion and an AI chat turn
- **THEN** replaying its events gives its current blocks, except their sort order

Tests: backend/tests/test_block_history.py::test_replay_gives_the_current_blocks, backend/tests/test_block_history.py::test_replay_covers_a_chat_turn_that_adds_updates_and_deletes, backend/tests/test_block_history.py::test_import_is_recorded_as_calendar, backend/tests/test_ai_views_draft.py::TestHappyPath::test_generates_draft_and_keeps_status_draft

#### Scenario: Nothing accepted
- **WHEN** a write is a no-op, stale, rejected or rolled back with an outer transaction
- **THEN** no event is stored, and a busy retry or a replayed chat request stores no second set

Tests: backend/tests/test_block_history.py::test_nothing_is_recorded_without_an_accepted_change, backend/tests/test_block_history.py::test_deleting_a_category_records_the_remap_and_rolls_back_with_it, backend/tests/test_block_history.py::test_a_busy_retry_leaves_one_set_of_events, backend/tests/test_ai_chat_requests.py::TestChatRequestHTTP::test_lost_response_replays_exact_result_before_stale_revision

#### Scenario: Account deletion
- **WHEN** an account is deleted
- **THEN** its events are deleted with it, and a version that does not know the events cannot delete the schedule

Tests: backend/tests/test_block_history.py::test_an_older_image_cannot_leave_events_of_a_deleted_account
