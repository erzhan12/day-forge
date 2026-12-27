## MODIFIED Requirements

### Requirement: Drag drop validation
On drop the client SHALL send nothing when the date or drag context changed, the schedule became disabled, or the ID set or any block's start, end or sort_order differs from the drag-start snapshot.
Enforced: frontend/src/composables/useDrag.ts::blocksExternallyMutated, frontend/src/composables/useDrag.ts::useDrag

#### Scenario: Neighbour changed
- **WHEN** another block moved during the drag
- **THEN** the drop is aborted

Tests: frontend/tests/useDrag.test.ts::useDrag.endDrag (undo snapshot)::aborts drop when a non-dragged block changed during the drag, frontend/tests/useDrag.test.ts::blocksExternallyMutated::returns true when a neighbour's times changed

#### Scenario: Date or disabled
- **WHEN** the date changed or the schedule became disabled during the gesture
- **THEN** the drop is cancelled

Tests: frontend/tests/useDrag.test.ts::useDrag.endDrag (undo snapshot)::cancels drop when the active date changed during the gesture, frontend/tests/useDrag.test.ts::useDrag.endDrag (undo snapshot)::cancels drop if the schedule became disabled while the gesture was held

#### Scenario: Dragged block changed
- **WHEN** the dragged block itself changed during the drag, for example through Undo
- **THEN** the drop is aborted

Tests: frontend/tests/useDrag.test.ts::blocksExternallyMutated::returns true when the dragged block itself changed
