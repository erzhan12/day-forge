## MODIFIED Requirements

### Requirement: Analytics page access
The system SHALL serve `GET /analytics/{date}/` only to a logged-in user for a date on or before their local today, and render a day without a schedule as an empty day without creating one; an invalid date or future date MUST return a plain-text 400.
Enforced: backend/analytics/views.py::analytics_view

#### Scenario: Missing schedule
- **WHEN** the user has no schedule on the requested date
- **THEN** the page renders with 200, null `schedule` and `review` and no blocks, and no schedule is created

Tests: backend/tests/test_analytics_views.py::TestAnalyticsView::test_missing_schedule_renders_an_empty_day

#### Scenario: Invalid or future date
- **WHEN** the date is not `YYYY-MM-DD` or is after the user's local today
- **THEN** the response is 400

Tests: backend/tests/test_analytics_views.py::TestAnalyticsView::test_400_on_invalid_date_format, backend/tests/test_analytics_views.py::TestAnalyticsView::test_400_on_future_date, backend/tests/test_analytics_views.py::TestAnalyticsFutureGateUsesUserTimezone::test_rejects_user_local_tomorrow, backend/tests/test_analytics_views.py::TestAnalyticsFutureGateUsesUserTimezone::test_west_of_utc_rejects_utc_today_as_future

#### Scenario: Local today east of UTC
- **WHEN** the requested date is the user's local today but tomorrow in UTC
- **THEN** the page renders with 200

Tests: backend/tests/test_analytics_views.py::TestAnalyticsFutureGateUsesUserTimezone::test_allows_user_local_today_east_of_utc

### Requirement: Analytics page props
The page SHALL render the `Analytics` Inertia component with `review` and `schedule` (`id`, `date`, `status`, `revision`), both null without a schedule, `streak` (`current`, `threshold`, `window_days`), the day's serialized `blocks`, `categories`, `date`, `ui_preferences` and `schedule_window` including the saved time zone.
Enforced: backend/analytics/views.py::analytics_view, backend/analytics/views.py::_streak_payload

#### Scenario: Props present
- **WHEN** an existing past day is viewed
- **THEN** the props include the blocks, the streak payload and the persisted time zone in `schedule_window`

Tests: backend/tests/test_analytics_views.py::TestAnalyticsView::test_forwards_blocks_for_skipped_panel, backend/tests/test_analytics_views.py::TestAnalyticsView::test_includes_streak_payload, backend/tests/test_analytics_views.py::test_analytics_window_prop_includes_persisted_time_zone

## ADDED Requirements

### Requirement: Planning report for a day
The day view SHALL show the planned ahead share of the counted blocks first, then the plan changes by action, the done blocks by group and every block with details on request. Without counted blocks it MUST say why instead of showing a share.
Enforced: frontend/src/components/analytics/DayPlanningReport.vue::empty, frontend/src/utils/planningReport.ts::planActions

#### Scenario: Block details
- **WHEN** the user selects a block
- **THEN** its category, group, source, creation, first planned time, changes and status open below it, and close on the next selection

Tests: frontend/tests/AnalyticsPlanning.test.ts::day view::opens and closes the details of a block

#### Scenario: No counted blocks
- **WHEN** a day has no blocks, or only AI drafts or unrecorded blocks
- **THEN** the page names that reason; a day whose counted blocks were all added late shows 0%

Tests: frontend/tests/AnalyticsPlanning.test.ts::day view::explains why %s has no share, frontend/tests/AnalyticsPlanning.test.ts::day view::shows a day without planned blocks as 0%

#### Scenario: Limits of the data
- **WHEN** the day is before the history, has a partial history, has fewer than four counted blocks or is today
- **THEN** the page says so next to the share

Tests: frontend/tests/AnalyticsPlanning.test.ts::day view::adds one note to a day %s

### Requirement: Planning report for a period
The period view SHALL show 7, 30 or 90 days that end on the user's local today, with the share of the period, the share and groups of each day, plan changes and done blocks. The view and its length MUST live in the page address.
Enforced: frontend/src/pages/Analytics.vue::period, frontend/src/components/analytics/PeriodPlanningReport.vue::notes

#### Scenario: Switching the view
- **WHEN** the user selects Period or another length
- **THEN** the address changes without a page request and the report of that period loads

Tests: frontend/tests/AnalyticsPlanning.test.ts::period view::switches the view through the address

#### Scenario: Note after Back
- **WHEN** the user edits a note, switches the view and goes back or forward
- **THEN** the latest note is loaded again, and the field is read-only until it is

Tests: frontend/tests/AnalyticsHistory.test.ts::shows the latest note in every entry of the same day, frontend/tests/AnalyticsHistory.test.ts::waits for a note that is still being saved when the user goes back, frontend/tests/AnalyticsHistory.test.ts::keeps the field closed until the latest note is loaded

#### Scenario: Comparison with the previous week
- **WHEN** the seven days before a 7-day period have counted blocks
- **THEN** their share is shown for comparison, and otherwise it is left out

Tests: frontend/tests/AnalyticsPlanning.test.ts::period view::shows seven days and compares them with the seven before, frontend/tests/AnalyticsPlanning.test.ts::period view::leaves out a comparison without a share

#### Scenario: Opening a day
- **WHEN** the user opens a day of the chart
- **THEN** the day view of that date opens and its title receives focus

Tests: frontend/tests/AnalyticsPlanning.test.ts::period view::opens a day from the chart and moves the focus to its title

#### Scenario: Narrow columns
- **WHEN** the user taps a day of a 30- or 90-day chart, or moves with the arrow keys
- **THEN** the day is selected, and a second tap opens it

Tests: frontend/tests/AnalyticsPlanning.test.ts::period view::selects a narrow column on the first tap and opens it on the second, frontend/tests/AnalyticsPlanning.test.ts::period view::moves between the days with the arrow keys and one tab stop

### Requirement: Planning report loading
The page SHALL load the report separately, keep its other cards usable while the report loads or fails, offer a retry, and MUST NOT show a report of an earlier date, period or account.
Enforced: frontend/src/composables/usePlanningReport.ts::usePlanningReport

#### Scenario: Failed report
- **WHEN** the report request fails
- **THEN** the page shows an error with Retry, and the other cards stay

Tests: frontend/tests/AnalyticsPlanning.test.ts::loading and errors::keeps the rest of the page when the report fails, frontend/tests/usePlanningReport.test.ts::usePlanningReport::reports %s and loads again on retry

#### Scenario: Late answer
- **WHEN** the date changes while a report loads, or the account changes
- **THEN** the earlier report is dropped

Tests: frontend/tests/usePlanningReport.test.ts::usePlanningReport::never shows the answer of an earlier request, frontend/tests/usePlanningReport.test.ts::usePlanningReport::drops the report when the account changes and loads nothing after a lost session
