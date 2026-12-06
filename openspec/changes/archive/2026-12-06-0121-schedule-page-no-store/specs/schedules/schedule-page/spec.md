## ADDED Requirements

### Requirement: Schedule page responses are private and not stored
The system SHALL send `Cache-Control: private, no-store` on every response that `schedule_view` returns for a signed-in user: the HTML page, an Inertia partial reload, the 400 for a bad date and the 503 for contention. The login redirect for an anonymous visit keeps the framework default.
Enforced: backend/schedules/views.py::_private_no_store, backend/schedules/views.py::schedule_view

#### Scenario: Full page visit
- **WHEN** a signed-in user opens a schedule page
- **THEN** the 200 response carries `Cache-Control: private, no-store`

Tests: backend/tests/test_views.py::TestScheduleView::test_html_page_is_private_no_store

#### Scenario: Partial reload
- **WHEN** the page reloads `schedule` and `blocks` through an Inertia partial request
- **THEN** the JSON response carries `Cache-Control: private, no-store`

Tests: backend/tests/test_views.py::TestScheduleView::test_inertia_partial_reload_is_private_no_store

#### Scenario: Error replies
- **WHEN** the date is invalid or the page read hits contention
- **THEN** the 400 or 503 response carries `Cache-Control: private, no-store`

Tests: backend/tests/test_views.py::TestScheduleView::test_invalid_date_is_private_no_store, backend/tests/test_views.py::TestScheduleView::test_unavailable_503_is_private_no_store
