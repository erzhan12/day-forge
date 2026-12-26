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
A mark SHALL count for its day in the user's saved time zone, shifted by Habitica's day start. A Daily tick followed by a same-day turnover SHALL count for the day before, unless Day Forge made it after Habitica's cron (civil today). While `new_day_due`, a Day Forge click SHALL use Habitica's current day. A sent date SHALL NOT change; a waiting Habitica-only date MAY be recalculated when the yesterday-prompt turnover appears.
Enforced: backend/habit_reward_sync/marks.py::daily_mark_date, backend/habit_reward_sync/sync.py::record_daily_click, backend/habit_reward_sync/sync.py::_reconcile_link, backend/habit_reward_sync/sync.py::_due

#### Scenario: Yesterday prompt
- **WHEN** a Daily is ticked in Habitica's prompt about yesterday
- **THEN** it counts for yesterday, also when read days later

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_yesterday_prompt_counts_for_yesterday, backend/tests/test_habit_reward_sync.py::TestDaily::test_catch_up_across_several_turnovers

#### Scenario: Sync during the yesterday prompt
- **WHEN** a run sees the tick before Habitica's cron of that morning
- **THEN** it does not send for today, and after cron the tick counts for yesterday

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_yesterday_prompt_survives_a_sync_before_cron

#### Scenario: Click in Day Forge
- **WHEN** a Daily is ticked from Day Forge and Habitica's day turns over later that day
- **THEN** it counts for today only

Tests: backend/tests/test_habit_reward_sync.py::TestClickInDayForge::test_counts_for_today_despite_a_later_turnover, backend/tests/test_habit_reward_sync.py::TestClickInDayForge::test_a_lost_answer_still_counts_for_today

#### Scenario: Failed click near midnight
- **WHEN** a Day Forge click records today's date and a later Habitica tick falls inside its window after midnight
- **THEN** the empty click is cancelled and the tick counts for the new day

Tests: backend/tests/test_habit_reward_sync.py::TestClickInDayForge::test_a_failed_click_near_midnight_does_not_steal_the_next_day

#### Scenario: Failed click while the new day is due
- **WHEN** Habitica has not cronned yet, a Day Forge click fails, and the user then ticks the yesterday prompt inside the click window
- **THEN** the tick counts for yesterday, not civil today

Tests: backend/tests/test_habit_reward_sync.py::TestDaily::test_failed_morning_click_does_not_steal_yesterday_prompt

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
- **WHEN** the item or the habit ID already has a pair, also one added during the Habitica read
- **THEN** the answer is 409 and nothing is stored

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_item_and_habit_have_one_pair_each, backend/tests/test_habit_reward_views.py::TestLinks::test_a_pair_added_during_the_read_is_a_duplicate

#### Scenario: Resume
- **WHEN** a paused pair is resumed
- **THEN** it counts from now and what it missed is not sent

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_resume_starts_from_now, backend/tests/test_habit_reward_views.py::TestLinks::test_resume_of_a_paused_pair_needs_habitica

#### Scenario: Resume an active pair
- **WHEN** a pair that is not paused is resumed
- **THEN** it does not change, also without Habitica

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_resume_leaves_an_active_pair_alone

#### Scenario: Resume while the feature is off
- **WHEN** the server has no encryption key
- **THEN** the answer is 503 and the pair stays paused

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_resume_is_refused_while_disabled

#### Scenario: Another user's pair
- **WHEN** a user names a pair that is not theirs
- **THEN** it does not change

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_another_users_pair_is_out_of_reach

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

### Requirement: Scheduled runs
The production stack SHALL run the sender every 5 minutes as a separate process. A failed or hung run MUST NOT stop later ones, and the service SHALL report unhealthy when no run has succeeded for three intervals. Without the encryption key it SHALL start no process.
Enforced: backend/scripts/habit_reward_worker.py::main, backend/scripts/habit_reward_worker.py::run_once, backend/scripts/habit_reward_worker.py::is_healthy

#### Scenario: Run takes time
- **WHEN** a run takes less than 5 minutes
- **THEN** the next one starts 5 minutes after its start, and after a longer run at once

Tests: backend/tests/test_habit_reward_worker.py::test_runs_start_every_five_minutes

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

### Requirement: Limits per user
A user SHALL have at most 100 pairs. Listing the items and creating a pair read Habitica live and SHALL share a limit of 120 reads an hour per user. A pair that is already refused as a duplicate or over 100 SHALL NOT use a read.
Enforced: backend/habit_reward_sync/views.py::links, backend/habit_reward_sync/views.py::_pair_refusal, backend/habit_reward_sync/views.py::_read_items

#### Scenario: Too many pairs
- **WHEN** a user with 100 pairs adds another
- **THEN** the answer is 409 and nothing is stored

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_number_of_pairs_is_limited

#### Scenario: Too many reads
- **WHEN** the hour's reads are used up
- **THEN** both endpoints answer 429 without asking Habitica

Tests: backend/tests/test_habit_reward_views.py::TestItems::test_live_reads_share_one_limit

#### Scenario: Refused pair
- **WHEN** a duplicate pair or one over 100 is added
- **THEN** the answer is 409 without asking Habitica, also when the hour's reads are used up

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_refused_pairs_do_not_use_the_read_limit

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
