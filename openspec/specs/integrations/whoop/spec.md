# integrations/whoop Specification

## Purpose
Read-only WHOOP connection for one Day Forge user: the OAuth connect and callback flow, encrypted token
storage with a single-flight refresh (WHOOP rotates refresh tokens on every use), a Markdown summary
of one day's recovery, sleep, previous-day strain and workouts, and the day's step count as JSON. WHOOP data is fetched on request, and
in the background only for a step goal the user set. It is never stored, cached, logged or sent to AI
providers; only the dates on which the step goal was reached are kept.

## Requirements

### Requirement: WHOOP settings are all or none
WHOOP SHALL be disabled when no `WHOOP_OAUTH_*` setting is set, without blocking boot. When any is set, a system check SHALL require all four and a valid Fernet key.
Enforced: backend/whoop_sync/checks.py::error_whoop_oauth_partial_config

#### Scenario: Partial configuration
- **WHEN** only some `WHOOP_OAUTH_*` settings are set
- **THEN** the WHOOP system check reports an error

Tests: backend/tests/test_whoop_sync_models.py::TestE001AllOrNone::test_partial_config_errors_in_every_mode

#### Scenario: No configuration
- **WHEN** no `WHOOP_OAUTH_*` setting is set
- **THEN** the check passes and the WHOOP routes report WHOOP as not configured

Tests: backend/tests/test_whoop_sync_models.py::TestE001AllOrNone::test_none_set_passes_in_production, backend/tests/test_whoop_sync_views.py::TestConnect::test_not_configured

### Requirement: WHOOP connect and callback
`connect` SHALL require a logged-in session and redirect to WHOOP consent with an 8-character `state` stored in the session. The callback SHALL accept a code only when `state` matches the stored value (compared in constant time, used once), then store the tokens Fernet-encrypted, replacing any earlier account for that user.
Enforced: backend/whoop_sync/views.py::connect, backend/whoop_sync/views.py::callback

#### Scenario: State mismatch
- **WHEN** the callback arrives with a missing or different `state`
- **THEN** no tokens are exchanged or stored and the result page reports failure

Tests: backend/tests/test_whoop_sync_views.py::TestCallback::test_state_problems_fail_without_exchange, backend/tests/test_whoop_sync_views.py::TestCallback::test_state_is_single_use

#### Scenario: Reconnect
- **WHEN** a user who already has a WHOOP account completes the flow again
- **THEN** the existing account row is updated instead of a second one being created

Tests: backend/tests/test_whoop_sync_views.py::TestCallback::test_reconnect_updates_the_existing_row

### Requirement: WHOOP token refresh is single-flight
At most one refresh per WHOOP account SHALL run at a time, behind a shared-cache lock that outlasts the slowest save. The holder SHALL persist the rotated refresh token immediately; other requests SHALL wait for the stored token and fail as transient (502) if none appears.
Enforced: backend/whoop_sync/service.py::ensure_access_token, backend/whoop_sync/service.py::_wait_for_refresh

#### Scenario: Concurrent requests with an expired token
- **WHEN** two requests need a refresh at the same time
- **THEN** WHOOP's token endpoint is called once and both requests use the stored new token

Tests: backend/tests/test_whoop_sync_tokens.py::test_concurrent_requests_refresh_once_on_separate_sqlite_connections, backend/tests/test_whoop_sync_tokens.py::TestWaiter::test_waiter_picks_up_the_token_the_holder_stores, backend/tests/test_whoop_sync_tokens.py::TestWaiter::test_waiter_times_out_as_transient_not_reconnect

#### Scenario: Refresh rejected
- **WHEN** the refresh is rejected and no fresher token is stored
- **THEN** the export reports that WHOOP must be reconnected (409)

Tests: backend/tests/test_whoop_sync_tokens.py::TestLockHolder::test_rejected_refresh_without_fresher_token_requires_reconnect, backend/tests/test_whoop_export_api.py::TestErrors::test_rejected_refresh_is_409

#### Scenario: Slow save under database contention
- **WHEN** saving the rotated token waits for the database on several attempts and another request needs a refresh
- **THEN** the lock, held for up to the provider timeout plus 20 seconds, is still taken, the old refresh token is not sent again, and both requests use the stored new token

Tests: backend/tests/test_whoop_sync_tokens.py::test_slow_save_keeps_a_second_request_off_the_old_refresh_token, backend/tests/test_whoop_sync_tokens.py::TestPersistUnderContention::test_exhausted_attempts_fit_the_lock_budget

#### Scenario: Waiting request gives up
- **WHEN** no new token is stored within the provider timeout plus 5 seconds
- **THEN** the waiting request fails as transient, not as reconnect required

Tests: backend/tests/test_whoop_sync_tokens.py::TestWaiter::test_waiter_gives_up_before_the_lock_expires

### Requirement: WHOOP export route
`GET /api/export/whoop/<date>/` SHALL authenticate like the daily export and return the day's recovery, sleep, previous-day strain and workouts as Markdown, or its step count with `?format=json`, always `private, no-store`. Statuses: 400 bad date or format, 401 auth, 404 not connected, 409 reconnect required, 429 WHOOP rate limit, 502 WHOOP failure.
Enforced: backend/whoop_sync/views.py::whoop_export, backend/schedules/export_auth.py::resolve_export_owner

#### Scenario: Not connected
- **WHEN** the owner has no WHOOP account
- **THEN** the response is 404 and no WHOOP call is made

Tests: backend/tests/test_whoop_export_api.py::TestErrors::test_not_connected_is_404_without_whoop_calls

#### Scenario: Provider failure
- **WHEN** WHOOP returns a 5xx or is unreachable
- **THEN** the response is 502 and the WHOOP response body is not passed on

Tests: backend/tests/test_whoop_export_api.py::TestErrors::test_provider_failure_is_502_without_the_body, backend/tests/test_whoop_export_api.py::TestStepErrors::test_provider_failures_keep_their_status_without_the_body

#### Scenario: Markdown stays the default
- **WHEN** the request has no `format` or `format=markdown`
- **THEN** the response is the Markdown summary, made with the same WHOOP calls

Tests: backend/tests/test_whoop_export_api.py::TestSuccess::test_default_and_explicit_markdown_are_unchanged

#### Scenario: Refused JSON request
- **WHEN** `format` is not supported, or `format=json` asks for a date after the owner's local today
- **THEN** the response is 400 and no WHOOP call is made

Tests: backend/tests/test_whoop_export_api.py::TestStepErrors::test_unsupported_format_is_400, backend/tests/test_whoop_export_api.py::TestStepErrors::test_future_date_is_400_in_the_owners_zone

### Requirement: WHOOP data is not retained
WHOOP health data SHALL NOT be stored, cached, logged or sent to the AI chat or draft providers. Only the encrypted tokens and their metadata are stored, and, when the user set a step goal for habit-reward, the dates on which it was reached.
Enforced: backend/whoop_sync/models.py::WhoopAccount, backend/whoop_sync/views.py::whoop_export

#### Scenario: Export request
- **WHEN** a WHOOP summary is served
- **THEN** no WHOOP payload is written to the database, cache or logs

Tests: backend/tests/test_whoop_export_api.py::TestSuccess::test_stores_caches_and_logs_no_whoop_data, backend/tests/test_whoop_export_api.py::test_ai_packages_never_import_whoop

### Requirement: WHOOP step selection
For the owner's today, the JSON export SHALL use only the newest cycle, if open, and set `cycle_date` only when exactly one of today's and yesterday's main sleeps has its ID. For an earlier day it SHALL use the cycle of that day's main sleep. A sleep SHALL count only for the noon-to-noon window it starts in. It SHALL NOT request recovery or workouts.
Enforced: backend/whoop_sync/day.py::load_step_day

#### Scenario: After midnight
- **WHEN** the owner is still awake after midnight and asks for today
- **THEN** the open cycle is returned with yesterday as `cycle_date`

Tests: backend/tests/test_whoop_sync_day.py::TestStepsToday::test_after_midnight_the_open_cycle_belongs_to_yesterday

#### Scenario: Attribution not established
- **WHEN** no main sleep, or the main sleeps of both days, have the open cycle's ID
- **THEN** `cycle_date` is `null` and the live step count is still returned

Tests: backend/tests/test_whoop_sync_day.py::TestStepsToday::test_unmatched_cycle_keeps_steps_without_a_date, backend/tests/test_whoop_sync_day.py::TestStepsToday::test_two_matching_days_keep_steps_without_a_date

#### Scenario: Earlier day
- **WHEN** an earlier day has a main sleep
- **THEN** the cycle of that sleep is returned, open or closed, with the requested day as `cycle_date`

Tests: backend/tests/test_whoop_sync_day.py::TestStepsEarlierDay::test_uses_the_cycle_of_its_own_sleep

#### Scenario: Sleep past noon
- **WHEN** a sleep starts before noon and ends after it
- **THEN** the next day does not use that sleep's cycle

Tests: backend/tests/test_whoop_sync_day.py::TestStepsEarlierDay::test_sleep_past_noon_does_not_count_for_the_next_day

### Requirement: WHOOP step null handling
The JSON export SHALL return 200 with `null` cycle fields when no cycle is available, and `step_count: null` with the cycle's metadata when WHOOP has no step data. Zero steps SHALL stay `0`. A malformed step count, or a cycle with another ID than requested, SHALL be a 502.
Enforced: backend/whoop_sync/day.py::load_step_day, backend/whoop_sync/day.py::_step_day

#### Scenario: No cycle
- **WHEN** today's newest cycle is closed, or an earlier day has no main sleep or its cycle is gone
- **THEN** `cycle_date`, `cycle_id`, `cycle_state` and `step_count` are all `null`

Tests: backend/tests/test_whoop_sync_day.py::TestStepsToday::test_no_open_cycle_is_all_null_without_sleep_calls, backend/tests/test_whoop_sync_day.py::TestStepsEarlierDay::test_no_sleep_or_missing_cycle_is_all_null

#### Scenario: Cycle without step data
- **WHEN** the cycle's `step_count` is `null` or absent
- **THEN** `step_count` is `null` and the other cycle fields are kept

Tests: backend/tests/test_whoop_export_api.py::TestSteps::test_missing_steps_are_null_and_zero_is_kept

#### Scenario: Malformed cycle
- **WHEN** `step_count` is negative, a boolean or a string, or the returned cycle ID differs
- **THEN** the response is 502 without the WHOOP values

Tests: backend/tests/test_whoop_export_api.py::TestStepErrors::test_malformed_cycle_is_502_without_its_values

### Requirement: Settled steps
A use of steps that Day Forge cannot undo SHALL count a running cycle only on its own day, and an earlier day only when its cycle ended before noon of the next day. When the day is not certain it SHALL count no day.
Enforced: backend/whoop_sync/day.py::load_settled_steps

#### Scenario: Missed night
- **WHEN** WHOOP recorded no sleep and one cycle holds the steps of two days
- **THEN** neither day counts

Tests: backend/tests/test_habit_reward_steps.py::TestDay::test_a_missed_night_completes_neither_day, backend/tests/test_habit_reward_steps.py::TestDay::test_a_cycle_closed_after_noon_does_not_count

#### Scenario: Unknown day
- **WHEN** no main sleep belongs to the running cycle
- **THEN** its steps count for no day

Tests: backend/tests/test_habit_reward_steps.py::TestDay::test_unknown_day_is_not_guessed
