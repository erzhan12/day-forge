# integrations/habit-reward Delta

## MODIFIED Requirements

### Requirement: Careful sending
A completion SHALL be sent at most once per pair and date and no later than 7 days. A Habitica mark SHALL be sent no earlier than 2 minutes after it was made, and only if it stands in the history read by the same run.
Enforced: backend/habit_reward_sync/sync.py::_reconcile_link, backend/habit_reward_sync/sync.py::_due

#### Scenario: Mark removed
- **WHEN** the mark is removed before it was sent, also while habit-reward is down
- **THEN** the delivery is cancelled

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_a_tick_removed_before_sending_is_cancelled, backend/tests/test_habit_reward_sync.py::TestDaily::test_a_tick_removed_during_an_outage_is_not_repeated

#### Scenario: Marked again after sending
- **WHEN** the item is unticked and ticked again
- **THEN** nothing more is sent

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_ticking_again_after_sending_changes_nothing

#### Scenario: Old marks
- **WHEN** a mark is more than 7 days old
- **THEN** it is not sent

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_nothing_older_than_seven_days_is_sent, backend/tests/test_habit_reward_sync.py::TestDaily::test_waiting_delivery_expires

#### Scenario: Expired mark
- **WHEN** later runs still read a mark whose delivery expired
- **THEN** the delivery stays expired

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_an_expired_mark_is_not_revived

#### Scenario: Overlapping runs
- **WHEN** a second run starts while one is active
- **THEN** it is skipped

Tests: backend/tests/test_habit_reward_sync.py::TestRun::test_overlapping_run_is_skipped_and_an_old_lease_expires

#### Scenario: Settings changed during a run
- **WHEN** the user disconnects, saves a new key or resumes a pair while a run is active
- **THEN** that run sends nothing more for it

Tests: backend/tests/test_habit_reward_sync.py::TestChangesDuringARun::test_disconnecting_stops_the_next_send, backend/tests/test_habit_reward_sync.py::TestChangesDuringARun::test_a_new_key_stops_sending_with_the_old_one, backend/tests/test_habit_reward_sync.py::TestChangesDuringARun::test_a_pair_resumed_meanwhile_waits_for_the_next_run

### Requirement: Failures
Transient habit-reward failures SHALL be repeated on the next run; 409 SHALL count as done. A refused key SHALL pause the account, any other refusal only the pair. Without a fresh Habitica read no Habitica mark SHALL be sent. Redirects MUST NOT be followed.
Enforced: backend/habit_reward_sync/client.py::complete_habit, backend/habit_reward_sync/sync.py::_send_due, backend/habit_reward_sync/sync.py::_run

#### Scenario: Lost answer
- **WHEN** the answer is lost and the repeat gets 409
- **THEN** the delivery is done

Tests: backend/tests/test_habit_reward_sync.py::TestRewardAnswers::test_lost_answer_is_repeated_and_gets_409

#### Scenario: Refusals
- **WHEN** habit-reward refuses the key or one completion
- **THEN** the account or only the pair is paused

Tests: backend/tests/test_habit_reward_sync.py::TestRewardAnswers::test_refused_key_pauses_the_account, backend/tests/test_habit_reward_sync.py::TestRewardAnswers::test_refused_completion_pauses_only_the_pair

#### Scenario: Habitica unavailable
- **WHEN** Habitica cannot be read
- **THEN** no Habitica mark is sent and the account stays active

Tests: backend/tests/test_habit_reward_sync.py::TestHabiticaProblems::test_nothing_is_sent_without_a_fresh_read

#### Scenario: Item gone
- **WHEN** the paired item is deleted or the Habitica account changes
- **THEN** the pair is paused as missing

Tests: backend/tests/test_habit_reward_sync.py::TestHabiticaProblems::test_missing_item_pauses_the_pair

#### Scenario: Redirect
- **WHEN** habit-reward answers with a redirect
- **THEN** the API key is not sent to its target

Tests: backend/tests/test_habit_reward_sync.py::test_redirect_is_not_followed

## ADDED Requirements

### Requirement: WHOOP step goal
A user with WHOOP connected SHALL be able to pair one daily step goal with a habit ID. A day whose settled WHOOP steps reach the goal SHALL be sent for that day's date, from the day the goal was added or resumed. Once a day has a delivery, WHOOP SHALL NOT be asked about it again.
Enforced: backend/habit_reward_sync/sync.py::_check_steps, backend/habit_reward_sync/sync.py::_record_goal

#### Scenario: Goal reached
- **WHEN** the running day's steps reach the goal
- **THEN** the habit is completed for that day once, and a lower count later changes nothing

Tests: backend/tests/test_habit_reward_steps.py::TestGoal::test_the_goal_completes_the_running_day, backend/tests/test_habit_reward_steps.py::TestGoal::test_a_day_is_sent_once_and_whoop_is_left_alone

#### Scenario: Late steps
- **WHEN** steps after midnight, or a late transfer from the band, complete yesterday's goal
- **THEN** yesterday is sent after its cycle has ended

Tests: backend/tests/test_habit_reward_steps.py::TestDay::test_steps_after_midnight_count_for_the_day_once_it_is_over, backend/tests/test_habit_reward_steps.py::TestDay::test_late_steps_count_the_next_day

#### Scenario: Days before the goal
- **WHEN** the goal is added today and yesterday had enough steps
- **THEN** yesterday is not sent

Tests: backend/tests/test_habit_reward_steps.py::TestGoal::test_nothing_before_the_first_day

#### Scenario: Pair changed during the read
- **WHEN** the goal is removed, resumed or changed, or the run loses its lease, while WHOOP answers
- **THEN** that read stores and sends nothing

Tests: backend/tests/test_habit_reward_steps.py::TestSending::test_changes_during_the_read_win

### Requirement: Step goal privacy
The number of steps MUST NOT be stored, cached, logged or sent to habit-reward. Only the goal, the habit ID and the dates on which the goal was reached SHALL be stored.
Enforced: backend/habit_reward_sync/sync.py::_record_goal, backend/habit_reward_sync/models.py::HabitRewardLink

#### Scenario: Goal reached
- **WHEN** a run reads a step count that reaches the goal
- **THEN** the count is in no table, cache entry, log line or request to habit-reward

Tests: backend/tests/test_habit_reward_steps.py::TestSending::test_the_step_count_is_never_stored_cached_logged_or_sent

### Requirement: Step goal failures
WHOOP and Habitica failures SHALL NOT stop each other. A transient WHOOP failure SHALL be shown at the goal and repeated by the next run. A refused or missing WHOOP grant SHALL pause the goal until it is resumed.
Enforced: backend/habit_reward_sync/sync.py::_check_steps, backend/habit_reward_sync/sync.py::_run

#### Scenario: Habitica fails
- **WHEN** Habitica fails or is not connected
- **THEN** a reached step goal is still sent

Tests: backend/tests/test_habit_reward_steps.py::TestIsolation::test_steps_do_not_need_habitica, backend/tests/test_habit_reward_steps.py::TestIsolation::test_steps_work_without_a_habitica_account, backend/tests/test_habit_reward_steps.py::TestIsolation::test_an_unexpected_habitica_failure_does_not_stop_steps

#### Scenario: WHOOP fails
- **WHEN** WHOOP fails, refuses access or was disconnected
- **THEN** Habitica marks are still sent and the goal shows the problem or is paused

Tests: backend/tests/test_habit_reward_steps.py::TestIsolation::test_whoop_failures_stay_with_the_pair, backend/tests/test_habit_reward_steps.py::TestIsolation::test_a_disconnected_whoop_pauses_the_pair, backend/tests/test_habit_reward_steps.py::TestIsolation::test_one_day_failing_leaves_the_other

#### Scenario: Refused after the goal
- **WHEN** a day reached the goal and WHOOP then refuses access before it was sent
- **THEN** that day is still sent

Tests: backend/tests/test_habit_reward_steps.py::TestSending::test_a_reached_goal_is_sent_although_whoop_then_refuses

#### Scenario: Missed days
- **WHEN** the goal is resumed, or habit-reward is connected again
- **THEN** waiting days before today are dropped; a new key after a refusal drops none

Tests: backend/tests/test_habit_reward_steps.py::TestSettings::test_missed_days_are_dropped_except_with_a_new_key

### Requirement: Step goal settings
Settings SHALL save a new step goal only after saying that Day Forge cannot undo a completion. The goal SHALL be changeable in place; another habit ID SHALL need the goal removed first. The goal and its resume SHALL need WHOOP, not Habitica.
Enforced: backend/habit_reward_sync/views.py::steps, backend/habit_reward_sync/views.py::resume_link, frontend/src/components/settings/HabitRewardPanel.vue::onSaveSteps

#### Scenario: Add
- **WHEN** the user enters a goal and a habit ID
- **THEN** they are saved after the confirmation, and today counts at once

Tests: frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel WHOOP steps::adds a goal only after its confirmation, also without Habitica, backend/tests/test_habit_reward_steps.py::TestSettings::test_create_counts_today_at_once

#### Scenario: Change
- **WHEN** the user changes the goal
- **THEN** the pair and its results stay, a higher goal decides anew about today and yesterday if they still wait, a lower goal counts from today, and a different habit ID is refused

Tests: frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel WHOOP steps::changes the goal of a saved pair without its habit ID, backend/tests/test_habit_reward_steps.py::TestSettings::test_the_goal_changes_in_place, backend/tests/test_habit_reward_steps.py::TestSettings::test_a_higher_goal_decides_about_waiting_days, backend/tests/test_habit_reward_steps.py::TestSettings::test_a_lower_goal_counts_from_today

#### Scenario: WHOOP missing
- **WHEN** WHOOP is not connected
- **THEN** Settings links to its connection and the server refuses a new or resumed goal

Tests: frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel WHOOP steps::asks to connect WHOOP before a goal can be added, backend/tests/test_habit_reward_steps.py::TestSettings::test_needs_whoop, backend/tests/test_habit_reward_steps.py::TestSettings::test_resume_needs_whoop_not_habitica
