# integrations/habit-reward Specification

## Purpose
Completions of paired Habitica Habits and Dailies are passed on to habit-reward, matched by ID. A completion there cannot be taken back with an API key, so the sender reads Habitica's history, waits briefly and skips every doubtful mark.

## Requirements

### Requirement: Optional configuration
habit-reward SHALL be off when `HABIT_REWARD_ENCRYPTION_KEY` is empty, without blocking boot. A malformed key SHALL fail a system check. The API key SHALL be stored encrypted with this key and MUST NOT appear in logs.
Enforced: backend/habit_reward_sync/checks.py::error_invalid_encryption_key, backend/habit_reward_sync/sync.py::is_enabled, backend/habit_reward_sync/models.py::HabitRewardAccount

#### Scenario: Key not set
- **WHEN** the encryption key is empty
- **THEN** the check passes and the command sends nothing

Tests: backend/tests/test_habit_reward_sync.py::TestStorage::test_check_allows_an_unset_key_only, backend/tests/test_habit_reward_sync.py::TestRun::test_command_does_nothing_when_disabled

#### Scenario: Secrets
- **WHEN** a request to habit-reward fails
- **THEN** the log names the error class and not the API key

Tests: backend/tests/test_habit_reward_sync.py::TestRun::test_key_stays_out_of_logs, backend/tests/test_habit_reward_sync.py::TestStorage::test_key_is_encrypted_with_its_own_setting

### Requirement: Which marks count
A run SHALL count a Daily tick that still stands and a Habit day with more "+" than "-", made after the pair was created. Missed Dailies MUST NOT count.
Enforced: backend/habit_reward_sync/marks.py::daily_marks, backend/habit_reward_sync/marks.py::habit_marks

#### Scenario: Missed Daily
- **WHEN** Habitica's day turns over with the Daily unticked
- **THEN** nothing is sent

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_a_missed_daily_is_never_sent

#### Scenario: Habit clicks
- **WHEN** a Habit gets several clicks on one day
- **THEN** the day is sent once if "+" outnumbers "-"

Tests: backend/tests/test_habit_reward_sync.py::TestHabit::test_day_counts_with_more_plus_than_minus, backend/tests/test_habit_reward_sync.py::TestHabit::test_later_clicks_the_same_day_send_nothing_more

#### Scenario: Marks before the pair
- **WHEN** the item was marked before the pair existed
- **THEN** that mark is not sent

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_marks_before_the_pair_are_ignored, backend/tests/test_habit_reward_sync.py::TestHabit::test_plus_before_the_pair_is_not_revived_by_a_later_minus

### Requirement: Date of a mark
A mark SHALL count for its day in the user's saved time zone, shifted by Habitica's day start. A Daily tick followed by Habitica's day turnover on the same day SHALL count for the day before, unless Day Forge made it: then it counts for the user's today. A stored date SHALL NOT change.
Enforced: backend/habit_reward_sync/marks.py::daily_mark_date, backend/habit_reward_sync/sync.py::record_daily_click

#### Scenario: Yesterday prompt
- **WHEN** a Daily is ticked in Habitica's prompt about yesterday
- **THEN** it counts for yesterday, also when read days later

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_yesterday_prompt_counts_for_yesterday, backend/tests/test_habit_reward_sync.py::TestDaily::test_catch_up_across_several_turnovers

#### Scenario: Click in Day Forge
- **WHEN** a Daily is ticked from Day Forge and Habitica's day turns over later that day
- **THEN** it counts for today only

Tests: backend/tests/test_habit_reward_sync.py::TestClickInDayForge::test_counts_for_today_despite_a_later_turnover, backend/tests/test_habit_reward_sync.py::TestClickInDayForge::test_a_lost_answer_still_counts_for_today

#### Scenario: Night
- **WHEN** an item is marked after midnight
- **THEN** Habitica's day start decides the day

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_day_start_moves_a_night_tick_to_the_day_before, backend/tests/test_habit_reward_sync.py::TestHabit::test_clicks_around_midnight_are_two_days

### Requirement: Careful sending
A completion SHALL be sent at most once per pair and date, no earlier than 2 minutes after the mark, no later than 7 days, and only if the mark stands in the history read by the same run.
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

#### Scenario: Overlapping runs
- **WHEN** a second run starts while one is active
- **THEN** it is skipped

Tests: backend/tests/test_habit_reward_sync.py::TestRun::test_overlapping_run_is_skipped_and_an_old_lease_expires

### Requirement: Failures
Transient habit-reward failures SHALL be repeated on the next run; 409 SHALL count as done. A refused key SHALL pause the account, any other refusal only the pair. Without a fresh Habitica read nothing SHALL be sent. Redirects MUST NOT be followed.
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
- **THEN** nothing is sent and the account stays active

Tests: backend/tests/test_habit_reward_sync.py::TestHabiticaProblems::test_nothing_is_sent_without_a_fresh_read

#### Scenario: Item gone
- **WHEN** the paired item is deleted or the Habitica account changes
- **THEN** the pair is paused as missing

Tests: backend/tests/test_habit_reward_sync.py::TestHabiticaProblems::test_missing_item_pauses_the_pair

#### Scenario: Redirect
- **WHEN** habit-reward answers with a redirect
- **THEN** the API key is not sent to its target

Tests: backend/tests/test_habit_reward_sync.py::test_redirect_is_not_followed
