## ADDED Requirements

### Requirement: Sticky desktop date navigator
On desktop the date navigator SHALL stay `position: sticky; top: 0` with an opaque `--bg-panel` background, z-index 20, and a 1px `#34363B` bottom edge in Dark 4a, remaining below the Undo toast (z-index 1000) and the fixed rails (z-index 30).
Enforced: frontend/src/components/DateNavigator.vue::date-navigator

#### Scenario: Header stays after scroll
- **WHEN** the schedule column is scrolled on a desktop viewport
- **THEN** the date navigator remains at the top of the column and still contains the indicator control

Tests: frontend/tests/DateNavigator.test.ts::DateNavigator::sticks to the top of the schedule column
