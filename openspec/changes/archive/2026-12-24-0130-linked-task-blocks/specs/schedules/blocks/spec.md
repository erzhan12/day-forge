## ADDED Requirements

### Requirement: Links to external task items
The system SHALL link a day's block to at most one Todoist or Habitica item, and an item to at most one block per day. Every canonical day snapshot and the schedule page SHALL list live links in `task_links` as `{block_id, provider, external_id}`, separate from the blocks. A link whose block no longer exists MUST count as no link.
Enforced: backend/schedules/models.py::BlockTaskLink, backend/schedules/task_links.py::live_links, backend/schedules/task_links.py::serialize_task_links

#### Scenario: Links beside blocks
- **WHEN** a day with a linked block is returned by the API or the page
- **THEN** `task_links` names the block and its item, and the block payload itself is unchanged

Tests: backend/tests/test_task_links.py::test_links_travel_flat_beside_blocks

#### Scenario: Block deleted
- **WHEN** a linked block is deleted
- **THEN** the link is gone from the snapshot, and Undo brings it back

Tests: backend/tests/test_task_links.py::test_deleting_the_block_clears_the_link_and_undo_brings_it_back

#### Scenario: Dangling block
- **WHEN** a link names a block that does not exist
- **THEN** it is not listed

Tests: backend/tests/test_task_links.py::test_a_dangling_block_id_is_no_link
