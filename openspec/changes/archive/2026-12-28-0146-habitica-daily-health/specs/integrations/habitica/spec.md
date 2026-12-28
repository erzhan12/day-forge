## MODIFIED Requirements

### Requirement: Task ordering and shape
The system SHALL list dailies before todos and keep Habitica's API array order within each type, and SHALL serialise each task as `id`, `title`, `type`, `due_date`, `completed`, `value` and `streak`.
Enforced: backend/habitica_sync/service.py::fetch_tasks_for_date, backend/habitica_sync/schemas.py::normalized_task_to_dict

#### Scenario: Order follows the API
- **WHEN** Habitica returns tasks whose array order contradicts due-date and title order
- **THEN** dailies come first, then todos, each in the API array order, and filtered-out tasks do not change the relative order of the rest

Tests: backend/tests/test_habitica_sync_service.py::test_fetch_preserves_api_array_order_within_type, backend/tests/test_habitica_sync_service.py::test_fetch_filtered_subset_preserves_relative_api_order

## ADDED Requirements

### Requirement: Daily health fields
A daily SHALL carry Habitica's `value` as a finite number and its `streak` as a non-negative integer. A missing or malformed one SHALL be null and MUST NOT drop the task. Both SHALL be null for a todo.
Enforced: backend/habitica_sync/service.py::_normalize_daily, backend/habitica_sync/service.py::_normalize_todo

#### Scenario: Valid daily
- **WHEN** Habitica returns a due daily with a value and a streak
- **THEN** the response has both, also when it comes from the cache

Tests: backend/tests/test_habitica_sync_service.py::test_daily_keeps_value_and_streak, backend/tests/test_habitica_sync_views.py::test_tasks_return_daily_health_also_from_cache

#### Scenario: Malformed fields
- **WHEN** the value is a boolean, text or not finite, or the streak is a boolean, negative or not an integer
- **THEN** that field is null and the daily is still listed

Tests: backend/tests/test_habitica_sync_service.py::test_malformed_daily_value_is_null, backend/tests/test_habitica_sync_service.py::test_malformed_daily_streak_is_null

#### Scenario: Todo
- **WHEN** Habitica returns a todo with a value
- **THEN** its `value` and `streak` are null

Tests: backend/tests/test_habitica_sync_service.py::test_todo_has_no_value_or_streak

#### Scenario: Entry cached before the fields existed
- **WHEN** the cached list has no `value` and `streak`
- **THEN** it is served as it is

Tests: backend/tests/test_habitica_sync_views.py::test_tasks_serve_cached_entry_without_daily_health
