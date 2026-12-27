## MODIFIED Requirements

### Requirement: Read schedule settings
The system SHALL return `GET /api/user/schedule-settings/` as `{day_start, day_end, time_zone, planning_lead_minutes, planning_morning_time}` with `HH:MM` times for the authenticated user, creating the default row on first use. Every response, including errors, MUST carry `Cache-Control: private, no-store`.
Enforced: backend/schedules/settings_api.py::schedule_settings, backend/schedules/settings_api.py::_settings_response

#### Scenario: First call
- **WHEN** a user with no row requests settings
- **THEN** the response is `{"day_start": "06:00", "day_end": "23:00", "time_zone": "UTC", "planning_lead_minutes": 120, "planning_morning_time": "09:00"}` with `private, no-store`

Tests: backend/tests/test_schedule_settings_api.py::test_get_first_call_returns_default_window

#### Scenario: Saved values
- **WHEN** a user with a saved window and non-UTC zone requests settings
- **THEN** the saved values are returned

Tests: backend/tests/test_schedule_settings_api.py::test_get_returns_saved_window, backend/tests/test_schedule_settings_api.py::test_get_returns_persisted_non_utc_time_zone

#### Scenario: First-use write contention
- **WHEN** creating the first row hits schedule write contention
- **THEN** the response is 409 `code: schedule_changed` with `private, no-store` and no row is created

Tests: backend/tests/test_schedule_settings_api.py::test_get_first_use_busy_conflict_is_controlled_and_private

### Requirement: Update schedule settings partially
The system SHALL accept `PATCH /api/user/schedule-settings/` with `day_start` and `day_end` together, and any other field alone or with others, leaving omitted fields unchanged, and return the full saved settings. A first-time PATCH MUST create the row directly with the submitted values.
Enforced: backend/schedules/settings_api.py::schedule_settings

#### Scenario: Valid window
- **WHEN** a user patches a valid `day_start` and `day_end`
- **THEN** the response is 200 echoing the saved `HH:MM` values and the row is updated

Tests: backend/tests/test_schedule_settings_api.py::test_patch_valid_persists_and_echoes_normalized_window, backend/tests/test_schedule_settings_api.py::test_patch_updates_existing_row

#### Scenario: Time zone only
- **WHEN** a user patches only `time_zone`, then only the window
- **THEN** each PATCH keeps the fields it did not send

Tests: backend/tests/test_schedule_settings_api.py::test_patch_all_fields_and_timezone_only_are_partial_updates, backend/tests/test_schedule_settings_api.py::test_patch_first_time_with_time_zone_persists_zone_via_defaults

#### Scenario: Existing blocks untouched
- **WHEN** the time zone is changed on a user with blocks
- **THEN** the blocks keep their stored clock times

Tests: backend/tests/test_timezone_consistency.py::test_timezone_setting_change_keeps_existing_block_clock_times

## ADDED Requirements

### Requirement: Planning rules
The settings SHALL hold `planning_lead_minutes` (a whole number from 0 to 1440, default 120) and `planning_morning_time` (`HH:MM`, default `09:00`) for the planning report, and reject any other value with 400 without changing the row. The database MUST supply both defaults, so that an older release can insert rows.
Enforced: backend/schedules/settings_api.py::schedule_settings, backend/schedules/models.py::UserScheduleSettings, frontend/src/components/settings/PlanningRulesEditor.vue::save

#### Scenario: Save the planning rules
- **WHEN** a user patches only the planning rules, in Settings or through the API
- **THEN** they are saved and returned, and the window and time zone keep their values

Tests: backend/tests/test_schedule_settings_api.py::test_patch_planning_rules_alone, frontend/tests/PlanningRulesEditor.test.ts::PlanningRulesEditor::saves both values and reloads only its own prop

#### Scenario: Invalid planning rule
- **WHEN** the lead is negative, above 1440, fractional or not a number, or the time is not `HH:MM`
- **THEN** the response is 400 naming the field and nothing in the row changes

Tests: backend/tests/test_schedule_settings_api.py::test_patch_invalid_planning_rule_changes_nothing

#### Scenario: Insert from an older release
- **WHEN** a row is inserted without the planning columns
- **THEN** it gets 120 minutes and `09:00`

Tests: backend/tests/test_schedule_settings_api.py::test_an_older_image_can_still_insert_a_row
