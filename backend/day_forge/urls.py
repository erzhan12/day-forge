from ai import views as ai_views
from analytics import views as analytics_views
from calendar_sync import travel_rules as calendar_travel_rules
from calendar_sync import views as calendar_views
from django.contrib import admin
from django.urls import path
from gcal_sync import views as gcal_views
from habit_reward_sync import views as habit_reward_views
from habitica_sync import views as habitica_views
from schedules import api as schedules_api
from schedules import category_api
from schedules import export_api as schedules_export_api
from schedules import export_token_api as schedules_export_token_api
from schedules import legal_views as schedules_legal_views
from schedules import settings_api as schedule_settings_api
from schedules import task_sync as schedules_task_sync
from schedules import views as schedules_views
from templates_mgr import api as templates_api
from templates_mgr import views as templates_views
from todoist_sync import views as todoist_views
from whoop_sync import views as whoop_views

urlpatterns = [
    path("admin/", admin.site.urls),
    # Auth
    path("accounts/login/", schedules_views.login_view, name="login"),
    path("accounts/logout/", schedules_views.logout_view, name="logout"),
    # Pages
    path("", schedules_views.root_redirect, name="root"),
    path("schedule/<str:date>/", schedules_views.schedule_view, name="schedule"),
    path("settings/", templates_views.settings_view, name="settings"),
    # Public legal pages — no login_required, unlike every other page route.
    # The Google OAuth consent screen (project clear-radio-500612-j0) links
    # to these URLs, so they must resolve for anonymous visitors.
    path("privacy/", schedules_legal_views.privacy_view, name="privacy"),
    path("terms/", schedules_legal_views.terms_view, name="terms"),
    # API: schedules + blocks
    path(
        "api/schedules/<str:date>/blocks/",
        schedules_api.create_block,
        name="create_block",
    ),
    path("api/blocks/<int:pk>/", schedules_api.block_detail, name="block_detail"),
    path(
        "api/blocks/<int:pk>/sync-task/",
        schedules_task_sync.sync_block_task,
        name="sync_block_task",
    ),
    path("api/blocks/reorder/", schedules_api.reorder_blocks, name="reorder_blocks"),
    path(
        "api/user/schedule-settings/",
        schedule_settings_api.schedule_settings,
        name="schedule_settings",
    ),
    path(
        "api/schedules/<str:date>/blocks/restore/",
        schedules_api.restore_blocks,
        name="restore_blocks",
    ),
    # From-event create (feature 0026): the single sanctioned off-grid
    # create path. The ``/from-event/`` literal disambiguates from the
    # plain ``blocks/`` route above.
    path(
        "api/schedules/<str:date>/blocks/from-event/",
        schedules_api.create_block_from_event,
        name="create_block_from_event",
    ),
    # API: templates + rules
    path(
        "api/templates/",
        templates_api.templates_collection,
        name="templates_collection",
    ),
    path(
        "api/templates/<int:pk>/",
        templates_api.template_detail,
        name="template_detail",
    ),
    path(
        "api/rules/",
        templates_api.rules_collection,
        name="rules_collection",
    ),
    path(
        "api/rules/swap/",
        templates_api.rules_swap,
        name="rules_swap",
    ),
    path(
        "api/rules/<int:pk>/",
        templates_api.rule_detail,
        name="rule_detail",
    ),
    # Per-user UI preferences (theme, future settings). Distinct from
    # templates_mgr.Template (schedule templates) despite the shared app.
    path(
        "api/user/preferences/",
        templates_api.user_preferences,
        name="user_preferences",
    ),
    path("api/user/categories/", category_api.categories_collection, name="categories_collection"),
    path("api/user/categories/swap/", category_api.categories_swap, name="categories_swap"),
    path("api/user/categories/<int:pk>/", category_api.category_detail, name="category_detail"),
    # API: Daily export (feature 0088) — Bearer personal-export-token OR
    # session auth, handled entirely inside the view (see export_auth.py).
    # Deliberately not under /api/schedules/ so its restricted auth is
    # never mistaken for the session-only schedule API's contract.
    path(
        "api/export/daily/<str:date>/",
        schedules_export_api.daily_export,
        name="daily_export",
    ),
    path(
        "api/export/planning/<str:date>/",
        schedules_export_api.planning_export,
        name="planning_export",
    ),
    # WHOOP morning summary (feature 0107). The personal export token may read
    # exactly the routes in export_auth.BEARER_ROUTE_NAMES.
    path(
        "api/export/whoop/<str:date>/",
        whoop_views.whoop_export,
        name="whoop_export",
    ),
    # Session-only management of that same credential (feature 0088) —
    # a Bearer token must never be usable here (see export_token_api.py).
    path(
        "api/user/export-token/",
        schedules_export_token_api.export_token,
        name="export_token",
    ),
    # API: AI
    path(
        "api/ai/schedules/<str:date>/generate-draft/",
        ai_views.ai_generate_draft,
        name="ai_generate_draft",
    ),
    path(
        "api/ai/schedules/<str:date>/chat/",
        ai_views.ai_chat,
        name="ai_chat",
    ),
    # API: CalDAV / Apple Calendar (feature 0011)
    path(
        "api/calendar/account/",
        calendar_views.account,
        name="caldav_account",
    ),
    path(
        "api/calendar/events/<str:date>/",
        calendar_views.events,
        name="caldav_events",
    ),
    # Travel-time rules for from-event adds (feature 0026) — provider-
    # agnostic, hence under /api/calendar/ but owned by calendar_sync.
    path(
        "api/calendar/travel-rules/",
        calendar_travel_rules.travel_rules_collection,
        name="travel_rules_collection",
    ),
    path(
        "api/calendar/travel-rules/swap/",
        calendar_travel_rules.travel_rules_swap,
        name="travel_rules_swap",
    ),
    path(
        "api/calendar/travel-rules/<int:pk>/",
        calendar_travel_rules.travel_rule_detail,
        name="travel_rule_detail",
    ),
    # API: habit-reward (feature 0131)
    path("api/habit-reward/account/", habit_reward_views.account, name="habit_reward_account"),
    path("api/habit-reward/items/", habit_reward_views.items, name="habit_reward_items"),
    path("api/habit-reward/links/", habit_reward_views.links, name="habit_reward_links"),
    path("api/habit-reward/steps/", habit_reward_views.steps, name="habit_reward_steps"),
    path(
        "api/habit-reward/links/<int:pk>/", habit_reward_views.link_detail, name="habit_reward_link"
    ),
    path(
        "api/habit-reward/links/<int:pk>/resume/",
        habit_reward_views.resume_link,
        name="habit_reward_resume",
    ),
    # API: Google Calendar (feature 0022)
    # WHOOP (feature 0107): one-time OAuth connect; session only.
    path("api/whoop/connect/", whoop_views.connect, name="whoop_connect"),
    path("api/whoop/callback/", whoop_views.callback, name="whoop_callback"),
    path(
        "api/calendar/google/connect/",
        gcal_views.connect,
        name="gcal_connect",
    ),
    path(
        "api/calendar/google/callback/",
        gcal_views.callback,
        name="gcal_callback",
    ),
    path(
        "api/calendar/google/accounts/",
        gcal_views.accounts,
        name="gcal_accounts",
    ),
    path(
        "api/calendar/google/accounts/<int:account_id>/",
        gcal_views.account_detail,
        name="gcal_account_detail",
    ),
    path(
        "api/calendar/google/events/<str:date>/",
        gcal_views.events,
        name="gcal_events",
    ),
    # API: Todoist (feature 0020)
    path(
        "api/todoist/account/",
        todoist_views.account,
        name="todoist_account",
    ),
    path(
        "api/todoist/tasks/<str:date>/",
        todoist_views.tasks,
        name="todoist_tasks",
    ),
    # The trailing ``/complete/`` literal disambiguates this from the
    # ``<str:date>/`` route above (which has no trailing segment), so no
    # path collision despite both leading with ``<str:...>``.
    # Keep ``<str:task_id>`` (``[^/]+``): a stricter converter or
    # ``re_path`` would 404 malformed ids (often with an HTML body)
    # instead of the view's 400 JSON envelope. Format is validated in
    # the complete views.
    path(
        "api/todoist/tasks/<str:task_id>/complete/",
        todoist_views.complete,
        name="todoist_complete",
    ),
    # API: Habitica (feature 0024)
    path(
        "api/habitica/account/",
        habitica_views.account,
        name="habitica_account",
    ),
    path(
        "api/habitica/tasks/<str:date>/",
        habitica_views.tasks,
        name="habitica_tasks",
    ),
    # Same ``<str:task_id>`` choice as the Todoist complete route:
    # malformed ids must reach the view so they can return 400.
    path(
        "api/habitica/tasks/<str:task_id>/complete/",
        habitica_views.complete,
        name="habitica_complete",
    ),
    # Analytics
    path(
        "analytics/<str:date>/",
        analytics_views.analytics_view,
        name="analytics",
    ),
    path(
        "api/analytics/schedules/<str:date>/mark-reviewed/",
        analytics_views.mark_reviewed,
        name="mark_reviewed",
    ),
    path(
        "api/analytics/reviews/<int:pk>/notes/",
        analytics_views.update_review_notes,
        name="update_review_notes",
    ),
    path(
        "api/analytics/schedules/<str:date>/notes/",
        analytics_views.update_schedule_notes,
        name="update_schedule_notes",
    ),
]
