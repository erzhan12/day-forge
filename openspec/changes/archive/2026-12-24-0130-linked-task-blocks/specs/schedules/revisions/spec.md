## MODIFIED Requirements

### Requirement: Signed restore provenance
The system SHALL sign each block's `restore_proof` over schedule ID, block ID, title, origin and any task link. Restore MUST apply a valid proof's origin and link, use `unknown` without a proof, and return 400 for an invalid or cross-schedule proof or a non-positive or duplicate proof `id`.
Enforced: backend/schedules/provenance.py::restore_proof, backend/schedules/provenance.py::identity_from_restore_proof, backend/schedules/api.py::restore_blocks

#### Scenario: Restore an imported block after deletion
- **WHEN** a deleted calendar-imported block is restored with its original ID and proof
- **THEN** it is recreated with origin `calendar`; with a changed title or ID the request is 400; without a proof it is recreated as `unknown`

Tests: backend/tests/test_ai_calendar_privacy.py::test_restore_proof_preserves_import_after_delete_and_rejects_tampering

#### Scenario: Proof from another day
- **WHEN** a block's proof from one date is sent to another date's restore
- **THEN** the response is 400 and the target day's blocks keep their origin

Tests: backend/tests/test_ai_calendar_privacy.py::test_restore_proof_cannot_cross_schedule

#### Scenario: Restore a linked block
- **WHEN** one or more Undo steps restore snapshots that hold older IDs of a linked block
- **THEN** the recreated block has its link again, and an Undo to a snapshot without the block leaves no link

Tests: backend/tests/test_task_links.py::test_chained_undo_with_older_ids_keeps_the_link, backend/tests/test_task_links.py::test_undo_of_adding_the_item_again_leaves_no_link

#### Scenario: Same link in two proofs
- **WHEN** a restore carries two valid proofs for one link, or a link of another day
- **THEN** one block gets the link in the first case and none in the second; a proof signed before links existed restores without a link

Tests: backend/tests/test_task_links.py::test_restore_attaches_one_item_to_one_block, backend/tests/test_task_links.py::test_restore_ignores_a_link_of_another_day, backend/tests/test_task_links.py::test_old_and_forged_proofs
