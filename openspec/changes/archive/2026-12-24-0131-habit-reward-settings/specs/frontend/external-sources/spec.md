## ADDED Requirements

### Requirement: Habitica new day hint
For today, the Habitica tasks response SHALL say whether Habitica still shows an earlier day, as far as a habit-reward check of the last 20 minutes knows. The panel SHALL then ask the user to open Habitica. Day Forge MUST NOT start Habitica's day itself, because that applies damage.
Enforced: backend/habit_reward_sync/sync.py::new_day_due, frontend/src/components/HabiticaTasksSection.vue::newDayDue

#### Scenario: New day not started
- **WHEN** midnight passed and Habitica was not opened
- **THEN** the hint shows for today until a check sees the new day

Tests: backend/tests/test_habit_reward_views.py::TestNewDay::test_due_from_midnight_until_habitica_is_opened, frontend/tests/HabiticaTasksSection.test.ts::HabiticaTasksSection::asks to open Habitica only while its new day is due, frontend/tests/useHabitica.test.ts::useHabitica new day::follows the server's flag and drops it with the date

#### Scenario: Not known
- **WHEN** the last check is old or there is no active pair
- **THEN** there is no hint

Tests: backend/tests/test_habit_reward_views.py::TestNewDay::test_old_knowledge_and_missing_pairs_say_nothing, backend/tests/test_habit_reward_views.py::TestNewDay::test_day_start_delays_the_new_day
