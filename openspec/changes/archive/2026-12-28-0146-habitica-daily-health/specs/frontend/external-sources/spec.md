## ADDED Requirements

### Requirement: Habitica Daily health
The Habitica panel SHALL mark a daily that has a finite `value` with a rail coloured by Habitica's seven value tiers, lower bound inclusive, and SHALL show its streak from 2 days on. Hidden text and a tooltip SHALL name the tier, the value and that streak. Todos and dailies without a value SHALL have neither.
Enforced: frontend/src/utils/habiticaHealth.ts::habiticaHealth, frontend/src/components/HabiticaTasksSection.vue::data-tier, frontend/src/components/HabiticaHealth.vue::streak

#### Scenario: Tier boundaries
- **WHEN** the value is at or next to -20, -10, -1, 1, 5 or 10
- **THEN** the boundary itself belongs to the higher tier

Tests: frontend/tests/habiticaHealth.test.ts::habiticaHealth::puts a boundary into the higher tier

#### Scenario: Nothing to show
- **WHEN** the item is a todo, or the value is missing or not finite
- **THEN** the row has no rail, streak, hidden text or tooltip

Tests: frontend/tests/habiticaHealth.test.ts::habiticaHealth::has no tier for a todo or without a finite value, frontend/tests/HabiticaTasksSection.test.ts::HabiticaTasksSection Daily health::marks only dailies with a value

#### Scenario: Streak
- **WHEN** the streak is 0, 1 or unknown
- **THEN** no counter is shown and the text leaves it out

Tests: frontend/tests/HabiticaTasksSection.test.ts::HabiticaTasksSection Daily health::shows the streak from two days on

#### Scenario: Not by colour alone
- **WHEN** the user hovers the row or moves keyboard focus to its checkbox
- **THEN** a tooltip names the tier, value and streak, and the checkbox is described by the same facts

Tests: frontend/tests/HabiticaTasksSection.test.ts::HabiticaTasksSection Daily health::names the tier for assistive technology, frontend/tests/HabiticaTasksSection.test.ts::HabiticaTasksSection Daily health::shows a tooltip for the row and for keyboard focus, frontend/tests/HabiticaTasksSection.test.ts::HabiticaTasksSection Daily health::gives way to the tooltip of the Add to day button, frontend/tests/HabiticaTasksSection.test.ts::HabiticaTasksSection Daily health::stays closed when the pointer enters the row on the Add to day button
