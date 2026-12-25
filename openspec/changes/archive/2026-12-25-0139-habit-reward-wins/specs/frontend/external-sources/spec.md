## ADDED Requirements

### Requirement: Habit-reward results of the day
The Habitica tasks response SHALL list the user's completions of the requested date whose reward result is known, read outside the task cache. The Habitica panel SHALL show one line for each: the reward won, with its parts when it has several, or that there was no reward.
Enforced: backend/habit_reward_sync/sync.py::rewards_for_day, frontend/src/components/HabiticaTasksSection.vue::rewardText

#### Scenario: Results of the viewed day
- **WHEN** completions of several days have results and one is unknown
- **THEN** only the known ones of the viewed day are listed

Tests: backend/tests/test_habit_reward_views.py::TestRewards::test_day_lists_its_known_results, backend/tests/test_habit_reward_views.py::TestRewards::test_only_own_results, backend/tests/test_habit_reward_views.py::TestRewards::test_nothing_while_disabled, frontend/tests/HabiticaTasksSection.test.ts::HabiticaTasksSection::lists the habit-reward results of the day, frontend/tests/HabiticaTasksSection.test.ts::HabiticaTasksSection::shows no reward list without results

#### Scenario: Cached tasks
- **WHEN** a result arrives while the task list is cached
- **THEN** the next read shows it

Tests: backend/tests/test_habit_reward_views.py::TestRewards::test_a_cached_task_list_still_gets_new_results

#### Scenario: Both layouts
- **WHEN** the page uses the classic or the Dark 4a layout
- **THEN** the Habitica section shows the results

Tests: frontend/tests/ExternalTasksSidebar.test.ts::ExternalTasksSidebar — open state::shows the day's habit-reward results, frontend/tests/externalRail4a.test.ts::ExternalRail4a habit-reward results::shows the day's results in the Habitica section

#### Scenario: Another date
- **WHEN** the user opens another date
- **THEN** the old results disappear at once

Tests: frontend/tests/useHabitica.test.ts::useHabitica rewards::follows the server's list and drops it as soon as the date changes
