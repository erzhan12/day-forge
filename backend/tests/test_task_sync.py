"""Shared completion of a block and its task item (feature 0130)."""

import datetime
import json
from types import SimpleNamespace

import pytest
import requests
from cryptography.fernet import Fernet
from django.utils import timezone
from habitica_sync.models import HabiticaAccount
from schedules import task_sync
from schedules.categories import ordered_categories
from schedules.models import BlockTaskLink, Schedule, TimeBlock, UserScheduleSettings
from schedules.task_links import link_block
from schedules.window import get_schedule_settings, user_local_date
from todoist_sync.models import TodoistAccount

pytestmark = pytest.mark.django_db

HABIT = "0f2a4c1e-1111-4222-8333-444455556666"
TASK = "6X7rfFVPjhvv84XG"


class Provider:
    """A fake Todoist and Habitica behind ``requests.request``."""

    def __init__(self):
        self.calls = []
        self.task = {"checked": False, "due": None}
        self.habit = {"type": "daily", "completed": False}
        self.fail = {}
        self.hooks = {}

    def __call__(self, method, url, **kwargs):
        action = url.rsplit("/", 1)[1] if method == "POST" else "GET"
        self.calls.append(action)
        assert kwargs["timeout"] > 0
        if "habitica" in url:
            assert kwargs["allow_redirects"] is False
        if hook := self.hooks.pop(action, None):
            hook()
        failure = self.fail.get(action)
        if isinstance(failure, int):
            return SimpleNamespace(status_code=failure)
        self.apply(action)
        if failure is not None:
            raise failure
        habitica = "habitica" in url
        body = {"success": True, "data": self.habit} if habitica else self.task
        return SimpleNamespace(status_code=200, json=lambda: body)

    def apply(self, action):
        due = self.task["due"]
        if action == "close" and due and due["is_recurring"]:
            due["date"] = "2099-01-16"
        elif action in ("close", "reopen"):
            self.task["checked"] = action == "close"
        elif action in ("up", "down"):
            self.habit["completed"] = action == "up"


@pytest.fixture
def provider(monkeypatch):
    fake = Provider()
    monkeypatch.setattr(requests, "request", fake)
    return fake


@pytest.fixture
def linked(user, settings):
    settings.TODOIST_ENCRYPTION_KEY = Fernet.generate_key().decode()
    settings.HABITICA_ENCRYPTION_KEY = Fernet.generate_key().decode()
    ordered_categories(user)
    for model in (TodoistAccount, HabiticaAccount):
        account = model(user=user)
        account.set_token("synthetic")
        account.save()

    def make(name="todoist", *, days=0):
        day = user_local_date(user) + datetime.timedelta(days=days)
        schedule = Schedule.objects.create(user=user, date=day, status="active")
        block = TimeBlock.objects.create(
            schedule=schedule,
            title="Item",
            category="personal",
            start_time=datetime.time(10, 0),
            end_time=datetime.time(10, 30),
        )
        link_block(schedule, block, name, TASK if name == "todoist" else HABIT)
        return block

    return make


def tick(block, completed):
    TimeBlock.objects.filter(pk=block.pk).update(is_completed=completed)


def post_sync(client, block, **body):
    return client.post(
        f"/api/blocks/{block.pk}/sync-task/", json.dumps(body), content_type="application/json"
    )


def sync(client, block, **body):
    response = post_sync(client, block, **body)
    assert response.status_code == 200, response.content
    link = response.json()["task_link"]
    assert link["block_id"] == block.pk
    return link["sync"], link["sync_reason"]


def shown(client, block):
    page = client.get(f"/schedule/{block.schedule.date}/", headers={"X-Inertia": "true"})
    return page.json()["props"]["task_links"][0]["sync"]


@pytest.mark.parametrize("name", ["todoist", "habitica"])
def test_checkbox_completes_and_reopens_the_item(auth_client, linked, provider, name):
    block = linked(name)
    assert shown(auth_client, block) == "synced"
    write = {"todoist": ("close", "reopen"), "habitica": ("up", "down")}[name]
    for completed in (True, False):
        tick(block, completed)
        assert shown(auth_client, block) == "pending"
        assert sync(auth_client, block) == ("synced", None)
        assert shown(auth_client, block) == "synced"
    assert provider.calls == ["GET", write[0], "GET", write[1]]
    assert sync(auth_client, block) == ("synced", None)
    assert len(provider.calls) == 4, "an item in step needs no request"


@pytest.mark.parametrize("name", ["todoist", "habitica"])
def test_an_item_already_in_the_wanted_state_is_only_read(auth_client, linked, provider, name):
    provider.task["checked"] = provider.habit["completed"] = True
    block = linked(name)
    tick(block, True)
    assert sync(auth_client, block) == ("synced", None)
    assert provider.calls == ["GET"]


def test_a_repeating_task_is_closed_once(auth_client, linked, provider):
    block = linked()
    provider.task["due"] = {"date": str(block.schedule.date), "is_recurring": True}
    tick(block, True)
    assert sync(auth_client, block) == ("synced", None)
    tick(block, False)
    assert sync(auth_client, block) == ("skipped", "recurring_moved")
    tick(block, True)
    assert sync(auth_client, block) == ("synced", None)
    assert provider.calls.count("close") == 1 and "reopen" not in provider.calls


@pytest.mark.parametrize(
    ("days", "time", "closes"),
    [
        (0, "", True),
        (-3, "", True),
        (1, "", False),
        (1, "T09:00:00", False),
        (1, "T02:00:00Z", True),  # still the block's evening in New York
        (1, "T12:00:00Z", False),
    ],
)
def test_an_occurrence_finished_in_todoist_leaves_the_next_one_open(
    auth_client, user, linked, provider, days, time, closes
):
    get_schedule_settings(user)
    UserScheduleSettings.objects.filter(user=user).update(time_zone="America/New_York")
    block = linked()
    due = block.schedule.date + datetime.timedelta(days=days)
    provider.task["due"] = {"date": f"{due}{time}", "is_recurring": True}
    tick(block, True)
    expected = ("synced", None) if closes else ("skipped", "recurring_moved")
    assert sync(auth_client, block) == expected
    assert provider.calls == (["GET", "close"] if closes else ["GET"])
    if not closes:
        tick(block, False)
        assert sync(auth_client, block) == expected


def test_a_lost_answer_does_not_close_the_next_occurrence(auth_client, linked, provider):
    block = linked()
    provider.task["due"] = {"date": str(block.schedule.date), "is_recurring": True}
    provider.fail["close"] = requests.Timeout()
    tick(block, True)
    assert sync(auth_client, block) == ("failed", "unavailable")
    provider.fail.clear()
    assert sync(auth_client, block, retry=True) == ("synced", None)
    assert provider.calls == ["GET", "close", "GET"]


def test_unchecking_after_a_lost_answer_still_reopens(auth_client, linked, provider):
    provider.fail["close"] = requests.Timeout()
    block = linked()
    tick(block, True)
    assert sync(auth_client, block)[0] == "failed"
    tick(block, False)
    assert shown(auth_client, block) == "pending", "the item may be completed already"
    assert sync(auth_client, block) == ("synced", None)
    assert provider.task["checked"] is False


@pytest.mark.parametrize("days", [-1, 1])
def test_a_daily_is_scored_only_from_todays_block(auth_client, linked, provider, days):
    block = linked("habitica", days=days)
    tick(block, True)
    assert sync(auth_client, block) == ("skipped", "daily_other_day")
    assert provider.calls == ["GET"]
    provider.habit["type"] = "todo"
    tick(block, False)
    provider.habit["completed"] = True
    assert sync(auth_client, block) == ("synced", None)
    assert provider.calls[-1] == "down"


@pytest.mark.parametrize("name", ["todoist", "habitica"])
@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (401, "credentials"),
        (404, "not_found"),
        (429, "rate_limited"),
        (500, "unavailable"),
        (requests.Timeout(), "unavailable"),
        (requests.ConnectionError(), "unavailable"),
    ],
)
def test_a_failure_keeps_the_block_done_until_retry(
    auth_client, linked, provider, name, failure, reason
):
    provider.fail["GET"] = failure
    block = linked(name)
    tick(block, True)
    assert sync(auth_client, block) == ("failed", reason)
    assert shown(auth_client, block) == "failed"
    block.refresh_from_db()
    assert block.is_completed is True
    provider.fail.clear()
    calls = len(provider.calls)
    assert sync(auth_client, block) == ("failed", reason)
    assert len(provider.calls) == calls, "only Retry repeats a stored failure"
    assert sync(auth_client, block, retry=True) == ("synced", None)


def test_unchecking_after_a_refused_read_needs_no_request(auth_client, linked, provider):
    provider.fail["GET"] = 500
    block = linked()
    tick(block, True)
    sync(auth_client, block)
    tick(block, False)
    assert shown(auth_client, block) == "synced"


def test_habitica_refusing_a_score_is_not_a_credentials_error(auth_client, linked, provider):
    provider.fail["up"] = 401
    block = linked("habitica")
    tick(block, True)
    assert sync(auth_client, block) == ("failed", "unavailable")


def test_a_disconnected_account_is_named(auth_client, user, linked, provider):
    block = linked()
    TodoistAccount.objects.all().delete()
    tick(block, True)
    assert sync(auth_client, block) == ("failed", "disconnected")
    assert provider.calls == []


def test_a_change_during_the_request_asks_for_another_sync(auth_client, linked, provider):
    block = linked()
    tick(block, True)
    provider.hooks["close"] = lambda: tick(block, False)
    assert sync(auth_client, block) == ("pending", None)
    assert sync(auth_client, block) == ("synced", None)
    assert provider.task["checked"] is False


def test_two_tabs_write_once(auth_client, linked, provider):
    block = linked()
    tick(block, True)
    seen = []
    provider.hooks["GET"] = lambda: seen.append(sync(auth_client, block))
    assert sync(auth_client, block) == ("synced", None)
    assert seen == [("syncing", None)]
    assert provider.calls == ["GET", "close"]


def test_an_abandoned_request_frees_the_link(auth_client, linked, provider):
    block = linked()
    tick(block, True)
    link, claimed = task_sync._claim(block.schedule.user, block.pk, retry=False)
    assert claimed and shown(auth_client, block) == "syncing"
    BlockTaskLink.objects.update(lease_until=timezone.now())
    assert shown(auth_client, block) == "pending"
    assert sync(auth_client, block) == ("synced", None)


def test_a_late_result_does_not_touch_an_item_added_again(auth_client, linked, provider):
    block = linked()
    tick(block, True)

    def add_again():
        again = TimeBlock.objects.get(pk=block.pk)
        again.is_completed = False
        link_block(block.schedule, again, "todoist", TASK)

    provider.hooks["GET"] = add_again
    sync(auth_client, block)
    assert "close" not in provider.calls
    assert BlockTaskLink.objects.get().synced_completed is False


def test_undo_restores_a_block_with_its_sync_state(auth_client, linked, provider):
    block = linked()
    day = block.schedule.date
    before = auth_client.get(f"/schedule/{day}/", headers={"X-Inertia": "true"}).json()["props"]
    tick(block, True)
    sync(auth_client, block)
    undone = auth_client.post(
        f"/api/schedules/{day}/blocks/restore/",
        json.dumps({"expected_revision": 0, "blocks": before["blocks"]}),
        content_type="application/json",
    ).json()
    assert undone["task_links"][0]["sync"] == "pending"
    sync(auth_client, TimeBlock.objects.get())
    assert provider.task["checked"] is False


def test_another_users_block_is_not_found(auth_client, linked, provider, django_user_model):
    block = linked()
    tick(block, True)
    Schedule.objects.update(user=django_user_model.objects.create(username="other"))
    assert post_sync(auth_client, block).status_code == 404
    assert provider.calls == []


def test_a_sync_does_not_create_schedule_settings(auth_client, user, linked, provider):
    block = linked("habitica")
    UserScheduleSettings.objects.filter(user=user).delete()
    tick(block, True)
    assert sync(auth_client, block) == ("synced", None)
    assert not UserScheduleSettings.objects.filter(user=user).exists()


def test_a_malformed_body_is_refused(auth_client, linked, provider):
    block = linked()
    response = auth_client.post(
        f"/api/blocks/{block.pk}/sync-task/", "[]", content_type="application/json"
    )
    assert response.status_code == 400


def test_an_unlinked_block_and_other_methods_are_refused(auth_client, client, linked, provider):
    block = linked()
    assert auth_client.get(f"/api/blocks/{block.pk}/sync-task/").status_code == 405
    BlockTaskLink.objects.all().delete()
    assert post_sync(auth_client, block).status_code == 404
