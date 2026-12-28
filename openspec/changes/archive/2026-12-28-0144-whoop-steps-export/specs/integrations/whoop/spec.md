# integrations/whoop Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
