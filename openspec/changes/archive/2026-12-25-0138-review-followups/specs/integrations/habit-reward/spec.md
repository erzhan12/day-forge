## MODIFIED Requirements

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
