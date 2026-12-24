## ADDED Requirements

### Requirement: Key management
A signed-in user SHALL be able to store, replace and delete their API key. The key MUST NOT be returned. Nothing SHALL be stored while the feature is off. Deleting the key SHALL keep the pairs, and marks made while disconnected SHALL NOT be sent after connecting again.
Enforced: backend/habit_reward_sync/views.py::account

#### Scenario: Connect
- **WHEN** the user saves a key
- **THEN** it is stored encrypted and the answer does not contain it

Tests: backend/tests/test_habit_reward_views.py::TestAccount::test_connect_never_returns_the_key, backend/tests/test_habit_reward_views.py::TestAccount::test_unusable_keys_are_refused, frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel::connects with a key, clears the field and then reads the items

#### Scenario: Refused key replaced
- **WHEN** the user saves a new key after a pause
- **THEN** the pause ends and waiting marks are still sent

Tests: backend/tests/test_habit_reward_views.py::TestAccount::test_a_new_key_ends_the_pause_and_keeps_waiting_marks, frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel::asks for a new key when the old one was refused

#### Scenario: Connect again
- **WHEN** the user disconnects and connects later
- **THEN** the pairs are back and count from that moment

Tests: backend/tests/test_habit_reward_views.py::TestAccount::test_reconnecting_keeps_pairs_but_not_missed_marks

#### Scenario: Feature off
- **WHEN** the server has no encryption key
- **THEN** writes answer 503 and Settings does not show the section

Tests: backend/tests/test_habit_reward_views.py::TestAccount::test_nothing_is_stored_while_disabled, frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel::is hidden while the server has the feature off

### Requirement: Pair management
A user SHALL pair a Habitica Daily, or a Habit with "+", that their account has now, with a positive habit ID. An item and a habit ID SHALL each have at most one pair per user. New and resumed pairs SHALL count from that moment. Users MUST NOT reach each other's pairs.
Enforced: backend/habit_reward_sync/views.py::links, backend/habit_reward_sync/views.py::resume_link, backend/habit_reward_sync/views.py::link_detail, backend/habitica_sync/service.py::fetch_pairable_items

#### Scenario: Choice of items
- **WHEN** the items are listed
- **THEN** group tasks and Habits without "+" are left out

Tests: backend/tests/test_habit_reward_views.py::TestItems::test_lists_own_dailies_and_habits_with_plus

#### Scenario: Create
- **WHEN** the user pairs an item in Settings
- **THEN** the page first says that a completion cannot be undone and saves only after the confirmation

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_pairs_an_item_from_now_on, frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel::creates a pair only after its confirmation

#### Scenario: Duplicate
- **WHEN** the item or the habit ID already has a pair
- **THEN** the answer is 409 and nothing is stored

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_item_and_habit_have_one_pair_each

#### Scenario: Resume
- **WHEN** a paused pair is resumed
- **THEN** it counts from now and what it missed is not sent

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_resume_starts_from_now

#### Scenario: Another user's pair
- **WHEN** a user names a pair that is not theirs
- **THEN** it does not change

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_another_users_pair_is_out_of_reach

### Requirement: Visible state
Settings SHALL show the last check, the account's problem, each pair's newest result and pause reason, and a warning when Habitica's or habit-reward's time zone differs from the saved one.
Enforced: backend/habit_reward_sync/views.py::_status, frontend/src/components/settings/HabitRewardPanel.vue::lastResult

#### Scenario: Results and warnings
- **WHEN** the status has results, a problem and differing zones
- **THEN** all of them are shown

Tests: backend/tests/test_habit_reward_views.py::TestAccount::test_status_shows_warnings_and_the_newest_result, frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel::shows the last result, warnings and a paused pair with Resume

### Requirement: Scheduled runs
The production stack SHALL run the sender every 5 minutes as a separate process. A failed or hung run MUST NOT stop later ones, and the service SHALL report unhealthy when no run has succeeded for three intervals. Without the encryption key it SHALL start no process.
Enforced: backend/scripts/habit_reward_worker.py::run_once, backend/scripts/habit_reward_worker.py::is_healthy

#### Scenario: Failed run
- **WHEN** a run fails, hangs or cannot start
- **THEN** the loop goes on without a new heartbeat

Tests: backend/tests/test_habit_reward_worker.py::test_a_failed_run_is_reported_and_does_not_raise, backend/tests/test_habit_reward_worker.py::test_unhealthy_after_three_intervals

#### Scenario: Feature off
- **WHEN** the encryption key is empty
- **THEN** no process starts and the service is healthy

Tests: backend/tests/test_habit_reward_worker.py::test_without_a_key_nothing_starts_and_the_service_is_healthy

#### Scenario: Shared database
- **WHEN** the stack is configured
- **THEN** the service uses web's image, database and Redis, without web's entrypoint

Tests: backend/tests/test_habit_reward_worker.py::test_compose_service_shares_webs_database_and_skips_its_entrypoint
