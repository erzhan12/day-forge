## ADDED Requirements

### Requirement: Reward result
The sender SHALL store whether a completion won a reward, with the reward's name and parts, as habit-reward answered. A missing or unclear result SHALL be stored as unknown, MUST NOT be taken for "no reward" and MUST NOT fail the delivery.
Enforced: backend/habit_reward_sync/client.py::_reward_fields, backend/habit_reward_sync/sync.py::_send_due

#### Scenario: Answer with a result
- **WHEN** habit-reward answers that the completion won or did not win
- **THEN** the result is stored with the delivery

Tests: backend/tests/test_habit_reward_sync.py::TestRewardAnswers::test_a_win_is_stored_with_its_parts, backend/tests/test_habit_reward_sync.py::TestRewardAnswers::test_no_win_is_stored_without_a_reward

#### Scenario: Malformed answer
- **WHEN** the result or its details are missing or malformed
- **THEN** the delivery is done, and only what is unclear stays unknown

Tests: backend/tests/test_habit_reward_sync.py::TestRewardAnswers::test_an_unclear_result_is_unknown, backend/tests/test_habit_reward_sync.py::TestRewardAnswers::test_a_win_survives_malformed_details

#### Scenario: Lost answer
- **WHEN** the answer is lost and the repeat gets 409
- **THEN** the delivery is done and its result stays unknown

Tests: backend/tests/test_habit_reward_sync.py::TestRewardAnswers::test_a_result_lost_with_the_answer_stays_unknown

#### Scenario: Older image
- **WHEN** an image without this feature adds a delivery after a rollback
- **THEN** the database accepts it and its result is unknown

Tests: backend/tests/test_habit_reward_sync.py::TestStorage::test_an_older_image_can_still_add_deliveries

## MODIFIED Requirements

### Requirement: Visible state
Settings SHALL show the last check, the account's problem, each pair's newest result with its reward result when known, its pause reason, and a warning when Habitica's or habit-reward's time zone differs from the saved one.
Enforced: backend/habit_reward_sync/views.py::_status, frontend/src/components/settings/HabitRewardPanel.vue::lastResult

#### Scenario: Results and warnings
- **WHEN** the status has results, a problem and differing zones
- **THEN** all of them are shown

Tests: backend/tests/test_habit_reward_views.py::TestAccount::test_status_shows_warnings_and_the_newest_result, frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel::shows the last result, warnings and a paused pair with Resume

#### Scenario: Reward result
- **WHEN** a pair's newest completion has a known reward result
- **THEN** its line says what was won, or that there was no reward

Tests: backend/tests/test_habit_reward_views.py::TestRewards::test_status_has_the_newest_result, frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel::adds the reward result to the last result: %o
