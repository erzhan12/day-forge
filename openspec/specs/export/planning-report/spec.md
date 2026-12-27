# export/planning-report Specification

## Purpose
Read-only report at `GET /api/export/planning/{date}/` on how days were planned: which blocks were planned ahead, added on the go or entered afterwards, and how the plan changed. It is computed on read from the block change history (`schedules/revisions`) with the planning rules of the user (`schedules/day-window`); nothing is stored.

## Requirements

### Requirement: Planning report endpoint
`GET /api/export/planning/{date}/` SHALL report the `days` (1 to 90, default 1) ending on `date`, as Markdown or as JSON with `format=json`. Authentication, dates and formats follow the daily export. It MUST show only the owner's data, create no rows and send `private, no-store`.
Enforced: backend/schedules/export_api.py::planning_export, backend/schedules/planning_report.py::build_report

#### Scenario: One day
- **WHEN** one day is requested
- **THEN** the report has the totals and lists each block with its group, creation time, lead and changes

Tests: backend/tests/test_planning_report.py::test_markdown_of_one_day

#### Scenario: Several days
- **WHEN** `days` is above 1
- **THEN** the report has totals per day and for the period, and lists no blocks

Tests: backend/tests/test_planning_report.py::test_several_days, backend/tests/test_planning_report.py::test_a_period_takes_a_fixed_number_of_queries

#### Scenario: Empty day
- **WHEN** the owner has no schedule on that day
- **THEN** the response is 200 with zero counts and no row is created

Tests: backend/tests/test_planning_report.py::test_an_empty_day_creates_nothing

#### Scenario: Invalid request
- **WHEN** `days`, `date` or `format` is invalid
- **THEN** the response is 400

Tests: backend/tests/test_planning_report.py::test_bad_days, backend/tests/test_planning_report.py::test_bad_date_format_and_method

#### Scenario: Owner only
- **WHEN** the report is requested with another user's token, a bad token or no credential
- **THEN** the first shows only that user's data and the others return 401

Tests: backend/tests/test_planning_report.py::test_only_the_owner_reads_the_report

### Requirement: Planning groups
The report SHALL put each block in one group by its first recorded creation and the start and zone of that moment: `ahead`, `on_the_go`, `afterwards`, `ai_draft` for blocks of an AI draft, or `unknown` without such a record. Lead time MUST be real elapsed time. The planned share is `ahead` out of the first three.
Enforced: backend/schedules/planning_report.py::_group, backend/schedules/planning_report.py::_lead, backend/schedules/planning_report.py::_planned_share

#### Scenario: Group edges
- **WHEN** a block is created exactly the lead time before its start, before the morning time, or exactly at its start
- **THEN** it is `ahead`, `ahead` and `afterwards`

Tests: backend/tests/test_planning_report.py::test_groups, backend/tests/test_planning_report.py::test_a_changed_setting_recalculates_the_past

#### Scenario: Time zones and clock changes
- **WHEN** the saved zone changes later, or a clock change falls between creation and start
- **THEN** the group and lead still come from the zone of the creation and the real time between

Tests: backend/tests/test_planning_report.py::test_the_zone_of_the_first_plan_decides, backend/tests/test_planning_report.py::test_clock_changes

#### Scenario: AI drafts
- **WHEN** a draft creates blocks
- **THEN** they are in `ai_draft` and do not change the planned share

Tests: backend/tests/test_planning_report.py::test_ai_drafts_are_outside_the_planned_share

#### Scenario: Deleted block
- **WHEN** a planned block is deleted
- **THEN** it keeps its group and is also counted as deleted

Tests: backend/tests/test_planning_report.py::test_a_deleted_block_keeps_its_group, backend/tests/test_planning_report.py::test_a_reused_id_is_a_new_block

### Requirement: Plan changes
The report SHALL count moves before the old start, postponements, corrections to a start already past, changes of the end only, and deletions before or after the start, each as operations and as distinct blocks. Category deletion and maintenance MUST NOT count.
Enforced: backend/schedules/planning_report.py::_change_kind, backend/schedules/planning_report.py::_follow

#### Scenario: Kinds of change
- **WHEN** a block gets a new start or end, or is deleted
- **THEN** the kind follows from the time of the change against the old and new start

Tests: backend/tests/test_planning_report.py::test_kinds_of_change, backend/tests/test_planning_report.py::test_a_block_deleted_after_its_start, backend/tests/test_planning_report.py::test_a_category_deletion_is_no_plan_change

#### Scenario: One drag, five blocks
- **WHEN** one drag pushes five blocks
- **THEN** it is one operation and five blocks

Tests: backend/tests/test_planning_report.py::test_one_drag_that_pushes_five_blocks_is_one_operation

### Requirement: Undone operations leave no trace
The report MUST drop an operation together with the Undo that exactly reverses it. A restore of any other snapshot SHALL count as an ordinary change, and a block it brings back is not deleted.
Enforced: backend/schedules/planning_report.py::_standing, backend/schedules/planning_report.py::_is_reverse

#### Scenario: Chain of Undo
- **WHEN** a move, a deletion and a creation are undone one by one
- **THEN** the report equals the one from before them

Tests: backend/tests/test_planning_report.py::test_undone_operations_leave_no_trace, backend/tests/test_planning_report.py::test_an_undone_block_of_an_unknown_age_stays_unknown

#### Scenario: Another snapshot
- **WHEN** a restore goes back several operations at once
- **THEN** it counts as a change

Tests: backend/tests/test_planning_report.py::test_a_restore_of_another_snapshot_is_a_change, backend/tests/test_planning_report.py::test_a_block_that_another_snapshot_brings_back

### Requirement: Incomplete history is marked
The report SHALL mark a day, and the period with it, as incomplete when its events do not explain its current blocks.
Enforced: backend/schedules/planning_report.py::_is_complete

#### Scenario: Unrecorded write
- **WHEN** a block changed, appeared or vanished without an event
- **THEN** `history_complete` is false, an old block is `unknown` and a vanished one is skipped

Tests: backend/tests/test_planning_report.py::test_an_unrecorded_write_marks_the_day_incomplete, backend/tests/test_planning_report.py::test_a_block_that_vanished_without_an_event_is_skipped, backend/tests/test_planning_report.py::test_an_old_block_is_unknown_but_its_changes_count

### Requirement: Report data for the analytics page
The JSON report SHALL name `history_start`, the local date of the owner's first recorded event or null, the first planned end of each recorded block, and for each change an `operation` number shared by the changes of one action.
Enforced: backend/schedules/planning_report.py::_history_start, backend/schedules/planning_report.py::_change, backend/schedules/planning_report.py::_block_payload

#### Scenario: Start of the history
- **WHEN** the owner has recorded events, or none
- **THEN** `history_start` is the local date of the first one, or null

Tests: backend/tests/test_planning_report.py::test_history_starts_on_the_local_day_of_the_first_event

#### Scenario: One action, several blocks
- **WHEN** one action changes two blocks and a later one changes one of them again
- **THEN** the first two changes share `operation` and the third has another

Tests: backend/tests/test_planning_report.py::test_changes_of_one_action_share_the_operation
