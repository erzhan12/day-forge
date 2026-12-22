## MODIFIED Requirements

### Requirement: Mobile Undo toast
On mobile a delete, move, add or sheet edit SHALL show a single `Block deleted · Undo`, `Block moved · Undo`, `Block added · Undo` or `Block updated · Undo` toast for 5 seconds, replacing any earlier toast; Undo SHALL restore through the normal Undo entry.
Enforced: frontend/src/composables/useUndo.ts::MOBILE_TOAST_DURATION_MS, frontend/src/utils/mobileUndo.ts::undoNotice, frontend/src/components/UndoToast.vue::undo-toast--mobile

#### Scenario: Toast
- **WHEN** a mobile delete succeeds
- **THEN** the toast offers Undo for 5 seconds

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::deletes on the × tap without a confirmation dialog and registers Undo, frontend/tests/useUndo.test.ts::useUndo::honours a 5 second toast duration (feature 0113), frontend/tests/UndoToast.test.ts::UndoToast::on mobile hides the close button and keeps Undo (feature 0113)

#### Scenario: Sheet edit
- **WHEN** a mobile edit sheet save succeeds
- **THEN** the toast reads `Block updated` and offers Undo

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::renames from the sheet through updateBlock and registers Undo
