## MODIFIED Requirements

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

#### Scenario: Look-alike blocks traded places
- **WHEN** two blocks with equal values swap their times and the swap is undone
- **THEN** the restore is not a no-op: each block and its task link return to their own slot

Tests: backend/tests/test_block_history.py::test_undo_of_swapping_two_look_alike_blocks
