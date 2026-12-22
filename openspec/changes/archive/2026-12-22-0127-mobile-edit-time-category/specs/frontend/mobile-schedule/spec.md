## MODIFIED Requirements

### Requirement: Mobile block row behavior
A mobile block row SHALL complete through the shared completion queue with the global `.df-checkbox`, delete on the × tap with no dialog and with an Undo entry, open the edit sheet on a tap outside its controls, and SHALL support touch-drag reorder from the grip after a 400 ms long-press when movement before threshold stays within 8 px.
Enforced: frontend/src/components/TimeBlock.vue::onDeleteClick, frontend/src/components/MobileBlockRow.vue::mobile-block-row

#### Scenario: Complete
- **WHEN** the checkbox is toggled
- **THEN** the completion write goes through `updateBlock`

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::completes through the shared completion queue

#### Scenario: Delete without a dialog
- **WHEN** × is tapped
- **THEN** the block is deleted at once and an Undo entry is pushed; a failure shows a floating alert

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::deletes on the × tap without a confirmation dialog and registers Undo, frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::floats a delete failure instead of growing the 52 px row

#### Scenario: Inert grip
- **WHEN** the grip is pressed
- **THEN** no desktop timeline drag starts

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::does not start desktop drag from the grip on pointerdown

### Requirement: Mobile edit sheet
Tapping a block row outside its checkbox, handle and × SHALL open a bottom sheet that edits title, start, end and category and saves the changed fields in one write. Moving Start SHALL move End to keep the length. An overlap, or a changed time off the 5-minute grid or outside the day window, SHALL show an error and change nothing.
Enforced: frontend/src/components/EditBlockSheet.vue::timeProblem, frontend/src/components/MobileBlockRow.vue::EditBlockSheet

#### Scenario: Rename
- **WHEN** the row is tapped and a new title is saved
- **THEN** only the title is sent through the page writer and an Undo entry is registered

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::opens the edit sheet on a tap of the row, not of its controls, frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::renames from the sheet through updateBlock and registers Undo

#### Scenario: Move and recategorize
- **WHEN** Start and Category are changed and saved
- **THEN** End has followed Start, and times and category go out in one write with one Undo entry

Tests: frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::moves End with Start and saves times and category in one write, frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::changes End alone and keeps the new length for the next Start change

#### Scenario: Rejected times
- **WHEN** the new time overlaps a block, ends before it starts, or leaves the day window
- **THEN** the sheet stays open with the reason and the schedule is unchanged

Tests: frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::keeps the sheet open with the server's reason on an overlap, frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::explains a bad time before any write

#### Scenario: Untouched fields
- **WHEN** the block moves in the background while the sheet is open and only its category is saved
- **THEN** no time is sent, so the newer time survives

Tests: frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::does not write back times that changed under the open sheet, frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::renames an imported off-grid block outside the window
