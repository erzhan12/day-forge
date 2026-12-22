## MODIFIED Requirements

### Requirement: Mobile Undo toast
On mobile a delete, move, add or sheet edit SHALL show a single `Block deleted · Undo`, `Block moved · Undo`, `Block added · Undo` or `Block updated · Undo` toast for 5 seconds, replacing any earlier toast; Undo SHALL restore through the normal Undo entry. On Dark 4a at 640 px and below a downward swipe SHALL track 1:1 and dismiss when travel exceeds 40% of height or velocity exceeds 0.11 px/ms, otherwise snap-back in 200 ms `--ease-out`.
Enforced: frontend/src/components/UndoToast.vue::useMobileSwipeDismiss

#### Scenario: Toast
- **WHEN** a mobile delete succeeds
- **THEN** the toast offers Undo for 5 seconds

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::deletes on the × tap without a confirmation dialog and registers Undo, frontend/tests/useUndo.test.ts::useUndo::honours a 5 second toast duration (feature 0113), frontend/tests/UndoToast.test.ts::UndoToast::on mobile hides the close button and keeps Undo (feature 0113), frontend/tests/MobileGestures.test.ts::UndoToast swipe dismiss (feature 0119)::dismisses after a downward swipe past the threshold, frontend/tests/MobileGestures.test.ts::UndoToast swipe dismiss (feature 0119)::snaps back when the swipe is below the threshold

#### Scenario: Sheet edit
- **WHEN** a mobile edit sheet save succeeds
- **THEN** the toast reads `Block updated` and offers Undo

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::renames from the sheet through updateBlock and registers Undo
