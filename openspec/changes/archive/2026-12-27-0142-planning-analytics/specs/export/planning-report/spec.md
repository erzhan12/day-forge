## ADDED Requirements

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
