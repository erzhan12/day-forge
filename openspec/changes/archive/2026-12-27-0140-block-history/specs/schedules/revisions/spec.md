## MODIFIED Requirements

### Requirement: Restore replaces the day's blocks as one snapshot
The system SHALL validate the complete restore list for shape, intervals and overlap, then make the day equal to it. A snapshot identical to the current blocks, including origin, MUST write nothing and keep IDs and revision. Unknown categories map to the current sink.
Enforced: backend/schedules/api.py::restore_blocks, backend/schedules/planning.py::plan_commands, backend/schedules/persistence.py::persist_command_diff

#### Scenario: Changed restore
- **WHEN** a restore differs from the current blocks
- **THEN** the day holds exactly the restored list and, in an Undo chain, each accepted restore advances the revision once

Tests: backend/tests/test_restore.py::TestRestoreBlocks::test_restore_replaces_all_blocks, backend/tests/test_undo_revisions.py::test_contiguous_undo_chain_uses_each_accepted_restore_revision

#### Scenario: One invalid entry
- **WHEN** a restore list contains a valid block and one with an empty title
- **THEN** the response is 400 and the existing blocks are unchanged

Tests: backend/tests/test_restore.py::TestRestoreBlocks::test_restore_atomicity

#### Scenario: Overlapping restore list
- **WHEN** two restored blocks overlap
- **THEN** the response is 400

Tests: backend/tests/test_restore.py::TestRestoreBlocks::test_restore_overlapping_blocks_rejected

#### Scenario: Deleted category in the snapshot
- **WHEN** a restored block names a category that no longer exists
- **THEN** it is stored in the sink category

Tests: backend/tests/test_restore.py::TestRestoreBlocks::test_restore_unknown_category_folds_to_sink

## ADDED Requirements

### Requirement: Restore keeps block identity
The system SHALL keep the ID and creation time of each restored block that has a valid proof: update it in place if it exists, otherwise insert it under its ID. It MUST NOT overwrite a block of another day that has that ID. A block without a proof gets a new ID.
Enforced: backend/schedules/persistence.py::_persist_restore, backend/schedules/history.py::deleted_created_at

#### Scenario: Undo of an edit, an add and a delete
- **WHEN** an edit, an added block or a deletion is undone, alone or in a chain
- **THEN** every block of the snapshot has its earlier ID and `created_at`, including blocks the change did not touch

Tests: backend/tests/test_block_history.py::test_undo_keeps_ids_and_creation_times, backend/tests/test_block_history.py::test_undo_of_an_add_removes_only_that_block, backend/tests/test_block_history.py::test_undo_of_a_delete_brings_the_same_block_back, backend/tests/test_block_history.py::test_a_chain_of_undos_keeps_identity

#### Scenario: ID taken or creation time unknown
- **WHEN** the ID belongs to another day's block, or no deletion was recorded
- **THEN** the block gets a new ID and the other day is unchanged, or it keeps its ID with the current time

Tests: backend/tests/test_block_history.py::test_a_taken_id_never_overwrites_another_day, backend/tests/test_block_history.py::test_a_block_without_a_deleted_event_gets_the_current_time

#### Scenario: No proof
- **WHEN** a restore sends blocks without proofs
- **THEN** they get new IDs and origin `unknown`

Tests: backend/tests/test_block_history.py::test_a_restore_without_proof_is_a_new_block

### Requirement: Block change history
The system SHALL record each accepted block change as an event with the day's revision, kind, source, time, the user's time zone and the values before and after, in the write's own transaction. A change of sort order alone is not recorded. A writer that changes blocks without naming a source MUST fail.
Enforced: backend/schedules/mutations.py::_execute, backend/schedules/history.py::record_events

#### Scenario: Create, update and delete
- **WHEN** a block is created, edited and deleted
- **THEN** three events hold the full values, the changed values, and the full values with `created_at`

Tests: backend/tests/test_block_history.py::test_create_update_delete_are_recorded

#### Scenario: Every source replays
- **WHEN** a day goes through manual edits, an import, Undo, a restore without proofs and a category deletion
- **THEN** replaying its events gives its current blocks, except their sort order

Tests: backend/tests/test_block_history.py::test_replay_gives_the_current_blocks, backend/tests/test_block_history.py::test_import_is_recorded_as_calendar, backend/tests/test_ai_views_draft.py::TestHappyPath::test_generates_draft_and_keeps_status_draft

#### Scenario: Nothing accepted
- **WHEN** a write is a no-op, stale, rejected or rolled back with an outer transaction
- **THEN** no event is stored, and a busy retry or a replayed chat request stores no second set

Tests: backend/tests/test_block_history.py::test_nothing_is_recorded_without_an_accepted_change, backend/tests/test_block_history.py::test_deleting_a_category_records_the_remap_and_rolls_back_with_it, backend/tests/test_block_history.py::test_a_busy_retry_leaves_one_set_of_events, backend/tests/test_ai_chat_requests.py::TestChatRequestHTTP::test_lost_response_replays_exact_result_before_stale_revision

#### Scenario: Account deletion
- **WHEN** an account is deleted
- **THEN** its events are deleted with it, and a version that does not know the events cannot delete the schedule

Tests: backend/tests/test_block_history.py::test_an_older_image_cannot_leave_events_of_a_deleted_account
