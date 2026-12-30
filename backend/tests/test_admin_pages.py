"""The list, add and change pages open for every registered model (feature 0147).

The tests of single admin classes call their methods and miss errors that only the
page raises, such as a list of inlines that Django cannot build. Those gave a 500
in production twice (PR #266, PR #275).
"""

import datetime

import pytest
from ai.models import AIInteraction, LlmProviderConfig
from analytics.models import DailyReview
from calendar_sync.models import CalDAVAccount, TravelRule
from django.contrib import admin
from django.contrib.auth.models import Group, User
from django.urls import reverse
from gcal_sync.models import GoogleCalendarAccount
from habit_reward_sync.models import HabitRewardAccount
from habitica_sync.models import HabiticaAccount
from schedules.models import Schedule, TimeBlock, UserScheduleSettings
from templates_mgr.models import Rule, Template, UserPreferences
from todoist_sync.models import TodoistAccount
from whoop_sync.models import WhoopAccount

pytestmark = pytest.mark.django_db

MODELS = sorted(admin.site._registry, key=lambda model: model._meta.label)


def _schedule(user):
    return Schedule.objects.create(user=user, date=datetime.date(2027, 3, 1))


def _block(user, schedule=None):
    return TimeBlock.objects.create(
        schedule=schedule or _schedule(user), title="Sample", start_time="09:00", end_time="10:00"
    )


# One saved object per registered model.
SAMPLES = {
    User: lambda user: user,
    Group: lambda user: Group.objects.create(name="sample"),
    AIInteraction: lambda user: AIInteraction.objects.create(
        schedule=_schedule(user), user_command="hello", ai_response="hi"
    ),
    LlmProviderConfig: lambda user: LlmProviderConfig.objects.get(),  # made by a migration
    DailyReview: lambda user: DailyReview.objects.create(
        schedule=_schedule(user), planned_count=2, completed_count=1, notes="n" * 100
    ),
    CalDAVAccount: lambda user: CalDAVAccount.objects.create(
        user=user, apple_id="sample@example.com", password_encrypted=b"x"
    ),
    TravelRule: lambda user: TravelRule.objects.create(user=user, keyword="gym"),
    GoogleCalendarAccount: lambda user: GoogleCalendarAccount.objects.create(
        user=user, google_account_id="1", email="sample@example.com", refresh_token_encrypted=b"x"
    ),
    HabitRewardAccount: lambda user: HabitRewardAccount.objects.create(
        user=user, api_key_encrypted=b"x"
    ),
    HabiticaAccount: lambda user: HabiticaAccount.objects.create(
        user=user, api_user_id="1", api_token_encrypted=b"x"
    ),
    Schedule: _schedule,
    TimeBlock: _block,
    UserScheduleSettings: lambda user: UserScheduleSettings.objects.create(user=user),
    Rule: lambda user: Rule.objects.create(user=user, text="No work after nine"),
    Template: lambda user: Template.objects.create(user=user, name="Weekday", type="weekday"),
    UserPreferences: lambda user: UserPreferences.objects.create(user=user),
    TodoistAccount: lambda user: TodoistAccount.objects.create(user=user, token_encrypted=b"x"),
    WhoopAccount: lambda user: WhoopAccount.objects.create(user=user, refresh_token_encrypted=b"x"),
}

# (model, inline model) -> a row that the inline shows on the change page of the sample.
INLINE_ROWS = {
    (User, UserPreferences): lambda sample: UserPreferences.objects.create(user=sample),
    (Schedule, TimeBlock): lambda sample: _block(sample.user, sample),
}


def _url(model, page, *args):
    return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_{page}", args=args)


def test_every_registered_model_and_inline_has_a_sample():
    inlines = {
        (model, inline.model)
        for model, model_admin in admin.site._registry.items()
        for inline in model_admin.inlines
    }
    assert set(SAMPLES) == set(MODELS), "add a sample object for the new admin model"
    assert set(INLINE_ROWS) == inlines, "add a sample row for the new admin inline"


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model._meta.label)
def test_admin_pages_open(admin_client, user, model):
    sample = SAMPLES[model](user)
    listing = _url(model, "changelist")
    assert admin_client.get(listing).status_code == 200
    assert admin_client.get(listing, {"q": "sample"}).status_code == 200

    # 403 is right where the admin class forbids adding.
    model_admin = admin.site._registry[model]
    add = admin_client.get(_url(model, "add"))
    request = add.wsgi_request
    assert add.status_code == (200 if model_admin.has_add_permission(request) else 403)

    change = _url(model, "change", sample.pk)
    assert admin_client.get(change).status_code == 200
    rows = [make for (parent, _), make in INLINE_ROWS.items() if parent is model]
    for make in rows:
        make(sample)
    if rows:
        assert admin_client.get(change).status_code == 200
