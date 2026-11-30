## MODIFIED Requirements

### Requirement: Mobile block row behavior
A mobile block row SHALL complete through the shared completion queue with the global `.df-checkbox`, delete on the × tap with no dialog and with an Undo entry, open the title-only edit sheet on a tap outside its controls, and SHALL support touch-drag reorder from the grip after a 400 ms long-press when movement before threshold stays within 8 px.
Enforced: frontend/src/components/TimeBlock.vue::onDeleteClick, frontend/src/composables/useMobileListDrag.ts::useMobileListDrag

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

### Requirement: Mobile bottom sheet
Every mobile sheet SHALL be a modal dialog named by its title, fixed to the bottom with the safe area, lifted above the on-screen keyboard, closing on Escape, backdrop and Close, with focus in and back, and SHALL lock page scroll until the last overlay closes. On Dark 4a at 640 px and below a downward swipe on the sheet header SHALL track 1:1, dim the overlay with progress, rubber-band upward at the edge by 0.2, and on release close when travel exceeds 40% of height or velocity exceeds 0.11 px/ms, otherwise snap-back in 200 ms `--ease-out`.
Enforced: frontend/src/components/BottomSheetFrame.vue::useMobileSwipeDismiss

#### Scenario: Open and close
- **WHEN** a sheet opens and then closes
- **THEN** the page does not scroll behind it and prior overflow values return

Tests: frontend/tests/MobileSheets.test.ts::BottomSheet and scroll lock (feature 0113)::locks page scroll while open and restores the prior values, frontend/tests/MobileSheets.test.ts::BottomSheet and scroll lock (feature 0113)::labels the dialog by its title, focuses in, closes on Escape and backdrop, frontend/tests/MobileSheets.test.ts::BottomSheet and scroll lock (feature 0113)::lifts the sheet above the keyboard by the visual viewport inset, frontend/tests/MobileGestures.test.ts::BottomSheet swipe close (feature 0119)::emits close after a sheet swipe past threshold