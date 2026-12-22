## MODIFIED Requirements

### Requirement: Mobile Undo toast
On mobile a delete, move, add or sheet edit SHALL show a single `Block deleted · Undo`, `Block moved · Undo`, `Block added · Undo` or `Block updated · Undo` toast for 5 seconds, replacing any earlier toast; Undo SHALL restore through the normal Undo entry. On Dark 4a at 640 px and below the toast SHALL use coral Undo (44 px target), no close, sit above the FAB or chat dock, use 400 ms `ease` enter and exit from below (`translateY(100%)` and opacity), and SHALL NOT replay enter when a new undo replaces the text while visible. Under `prefers-reduced-motion: reduce`, only opacity crossfades for 150 ms.
Enforced: frontend/src/components/UndoToast.vue::undo-toast--mobile, frontend/src/composables/useUndo.ts::showToast

#### Scenario: Toast
- **WHEN** a mobile delete succeeds
- **THEN** the toast offers Undo for 5 seconds above the FAB with coral Undo and no close, and shifts when chat is focused

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::deletes on the × tap without a confirmation dialog and registers Undo, frontend/tests/useUndo.test.ts::useUndo::honours a 5 second toast duration (feature 0113), frontend/tests/UndoToast.test.ts::UndoToast::on mobile hides the close button and keeps Undo (feature 0113)

#### Scenario: Sheet edit
- **WHEN** a mobile edit sheet save succeeds
- **THEN** the toast reads `Block updated` and offers Undo

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::renames from the sheet through updateBlock and registers Undo
