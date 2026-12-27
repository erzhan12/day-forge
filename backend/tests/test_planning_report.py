"""The planning report: groups, plan changes, export route (feature 0140)."""

import datetime
import json
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from schedules.categories import delete_category, ordered_categories
from schedules.export_tokens import create_token
from schedules.models import Schedule, TimeBlock, TimeBlockEvent, UserScheduleSettings
from schedules.mutations import execute_schedule_mutation
from schedules.planning_report import _duration, build_report

pytestmark = pytest.mark.django_db

DATE = datetime.date(2027, 1, 15)
Source = TimeBlockEvent.Source


def utc(value: str) -> datetime.datetime:
    """``"15 09:30"``: a UTC moment in January 2027."""
    return datetime.datetime.strptime(f"2027-01-{value} +0000", "%Y-%m-%d %H:%M %z")


@pytest.fixture
def day(user):
    ordered_categories(user)
    UserScheduleSettings.objects.create(user=user, time_zone="UTC")
    return Schedule.objects.create(user=user, date=DATE, status=Schedule.Status.ACTIVE)


@pytest.fixture
def at(monkeypatch):
    """Set the time that the next changes are recorded at."""

    def set_time(value):
        moment = utc(value) if isinstance(value, str) else value
        monkeypatch.setattr("schedules.history.timezone", mock.Mock(now=lambda: moment))

    return set_time


class Api:
    """The day through the real endpoints, so that events are the recorded ones."""

    def __init__(self, client, day):
        self.client, self.day = client, day

    def call(self, method, url, **body):
        self.day.refresh_from_db()
        body["expected_revision"] = self.day.revision
        response = getattr(self.client, method)(
            url, json.dumps(body), content_type="application/json"
        )
        assert response.status_code in (200, 201), response.content
        return response.json()

    def add(self, title, start, end):
        return self.call(
            "post",
            f"/api/schedules/{self.day.date}/blocks/",
            title=title,
            category="personal",
            start_time=start,
            end_time=end,
        )

    def patch(self, page, **fields):
        return self.call("patch", f"/api/blocks/{page['id']}/", **fields)

    def delete(self, page):
        return self.call("delete", f"/api/blocks/{page['id']}/")

    def undo_to(self, page):
        return self.call(
            "post", f"/api/schedules/{self.day.date}/blocks/restore/", blocks=page["blocks"]
        )

    def reorder(self, *updates):
        return self.call(
            "post",
            "/api/blocks/reorder/",
            updates=[
                {"id": pk, "start_time": start, "end_time": end, "sort_order": 0}
                for pk, start, end in updates
            ],
        )


@pytest.fixture
def api(auth_client, day):
    return Api(auth_client, day)


def report(user):
    return build_report(user, DATE, DATE)


def groups(user):
    return {block["title"]: block["group"] for block in report(user)["blocks"]}


def kinds(user):
    """``{kind: (operations, blocks)}`` without the empty ones."""
    return {
        kind: (count["operations"], count["blocks"])
        for kind, count in report(user)["total"]["changes"].items()
        if count["blocks"]
    }


# --- Groups -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("created", "start", "group"),
    [
        ("14 20:00", "14:00", "ahead"),
        ("15 12:00", "14:00", "ahead"),  # exactly the lead time
        ("15 12:01", "14:00", "on_the_go"),
        ("15 13:59", "14:00", "on_the_go"),
        ("15 14:00", "14:00", "afterwards"),  # exactly at the start
        ("16 10:00", "14:00", "afterwards"),
        ("15 08:59", "09:30", "ahead"),  # before the morning time
        ("15 09:00", "09:30", "on_the_go"),
        ("15 08:30", "08:00", "afterwards"),  # morning, but already started
    ],
)
def test_groups(user, api, at, created, start, group):
    at(created)
    api.add("A", start, "15:00")
    assert groups(user) == {"A": group}


def test_a_changed_setting_recalculates_the_past(user, api, at):
    at("15 13:00")
    api.add("A", "14:00", "15:00")
    assert groups(user) == {"A": "on_the_go"}
    settings = UserScheduleSettings.objects.get()
    settings.planning_lead_minutes = 60
    settings.save()
    assert groups(user) == {"A": "ahead"}
    settings.planning_lead_minutes = 90
    settings.planning_morning_time = datetime.time(13, 30)
    settings.save()
    assert groups(user) == {"A": "ahead"}


def test_the_zone_of_the_first_plan_decides(user, api, at):
    UserScheduleSettings.objects.update(time_zone="Asia/Almaty")
    at("15 03:30")  # 08:30 in Almaty, before the morning time
    api.add("A", "09:15", "10:00")
    UserScheduleSettings.objects.update(time_zone="America/New_York")
    [block] = report(user)["blocks"]
    assert (block["group"], block["lead_minutes"]) == ("ahead", 45)
    assert block["created_at"] == "2027-01-15T08:30:00+05:00"


@pytest.mark.parametrize(
    ("date", "start", "created", "lead"),
    [
        # 02:30 does not exist: the offset from before the change, 03:30 EDT.
        ("2027-03-14", "02:30", "2027-03-14T05:30+00:00", 120),
        # 01:30 occurs twice: the first one, in EDT.
        ("2027-11-07", "01:30", "2027-11-07T04:30+00:00", 60),
        # Eight local hours, but only seven real ones.
        ("2027-03-14", "08:00", "2027-03-14T05:00+00:00", 420),
    ],
)
def test_clock_changes(user, day, date, start, created, lead):
    UserScheduleSettings.objects.update(time_zone="America/New_York")
    day.date = date
    day.save()
    values = {"title": "A", "category": "other", "is_completed": False, "origin": "manual"}
    TimeBlockEvent.objects.create(
        schedule=day,
        block_id=1,
        revision=1,
        kind="created",
        source=Source.MANUAL,
        after={**values, "start_time": f"{start}:00", "end_time": "09:00:00"},
        at=datetime.datetime.fromisoformat(created),
        time_zone="America/New_York",
    )
    block = TimeBlock.objects.create(
        pk=1, schedule=day, title="A", start_time=start, end_time="09:00", origin="manual"
    )
    result = build_report(user, *[datetime.date.fromisoformat(date)] * 2)
    assert result["blocks"][0]["lead_minutes"] == lead
    assert result["total"]["history_complete"], block


def test_ai_drafts_are_outside_the_planned_share(user, day, api, at):
    at("14 20:00")
    execute_schedule_mutation(
        user.pk,
        day.pk,
        0,
        lambda ctx: TimeBlock.objects.create(
            schedule=ctx.schedule, title="Draft", start_time="08:00", end_time="09:00"
        )
        and None,
        source=Source.AI_DRAFT,
    )
    api.add("Mine", "10:00", "11:00")
    at("15 13:00")
    api.add("Late", "12:00", "13:00")
    assert groups(user) == {"Draft": "ai_draft", "Mine": "ahead", "Late": "afterwards"}
    assert report(user)["total"]["planned_share"] == 50


def test_a_deleted_block_keeps_its_group(user, api, at):
    at("14 20:00")
    api.patch(api.add("Kept", "10:00", "11:00"), is_completed=True)
    page = api.add("Dropped", "12:00", "13:00")
    api.patch(page, is_completed=True)
    at("15 09:00")
    api.delete(page)
    result = report(user)
    assert result["total"]["groups"]["ahead"] == {"blocks": 2, "completed": 1, "deleted": 1}
    assert [(b["title"], b["deleted"]) for b in result["blocks"]] == [
        ("Kept", False),
        ("Dropped", True),
    ]
    assert kinds(user) == {"deleted_before_start": (1, 1)}


# --- Plan changes -------------------------------------------------------------


@pytest.mark.parametrize(
    ("when", "fields", "kind"),
    [
        ("15 09:59", {"start_time": "11:00", "end_time": "12:00"}, "moved"),
        ("15 09:59", {"start_time": "08:00", "end_time": "09:00"}, "moved"),
        ("15 10:00", {"start_time": "11:00", "end_time": "12:00"}, "postponed"),
        ("15 13:00", {"start_time": "14:00", "end_time": "15:00"}, "postponed"),
        ("15 13:00", {"start_time": "11:00", "end_time": "12:00"}, "corrected"),
        ("15 09:00", {"end_time": "10:30"}, "resized"),
        ("15 09:00", {"title": "B", "is_completed": True}, None),
    ],
)
def test_kinds_of_change(user, api, at, when, fields, kind):
    at("14 20:00")
    page = api.add("A", "10:00", "11:00")
    at(when)
    api.patch(page, **fields)
    assert kinds(user) == ({kind: (1, 1)} if kind else {})
    [block] = report(user)["blocks"]
    assert (block["group"], block["planned_start"]) == ("ahead", "10:00")


def test_a_block_deleted_after_its_start(user, api, at):
    page = api.add("A", "10:00", "11:00")
    at("15 10:00")
    api.delete(page)
    assert kinds(user) == {"deleted_after_start": (1, 1)}


def test_one_drag_that_pushes_five_blocks_is_one_operation(user, api, at):
    at("14 20:00")
    ids = [api.add(str(hour), f"{hour}:00", f"{hour}:30")["id"] for hour in range(10, 15)]
    at("15 09:30")
    api.reorder(*[(pk, f"{hour}:15", f"{hour}:45") for pk, hour in zip(ids, range(10, 15))])
    assert kinds(user) == {"moved": (1, 5)}
    api.reorder((ids[0], "10:20", "10:50"))
    assert kinds(user) == {"moved": (2, 5)}
    assert report(user)["total"]["change_operations"] == 2


def test_a_category_deletion_is_no_plan_change(user, api):
    api.add("A", "10:00", "11:00")
    delete_category(user, next(c for c in ordered_categories(user) if c.slug == "personal"))
    assert kinds(user) == {}
    assert report(user)["blocks"][0]["category"] == "other"
    assert report(user)["total"]["history_complete"]


# --- Undo ---------------------------------------------------------------------


def test_undone_operations_leave_no_trace(user, api, at):
    at("14 20:00")
    api.add("A", "10:00", "11:00")
    page = api.add("B", "12:00", "13:00")
    before = report(user)

    at("15 09:00")
    moved = api.patch(page, start_time="12:30")
    deleted = api.delete(page)
    api.add("C", "15:00", "16:00")
    api.undo_to(deleted)
    api.undo_to(moved)
    api.undo_to(page)
    assert report(user) == before


def test_an_undone_block_of_an_unknown_age_stays_unknown(user, api):
    page = api.add("Old", "10:00", "11:00")
    TimeBlockEvent.objects.all().delete()
    api.delete(page)
    api.undo_to(page)
    assert groups(user) == {"Old": "unknown"}
    assert kinds(user) == {}


def test_a_restore_of_another_snapshot_is_a_change(user, api, at):
    at("14 20:00")
    first = api.add("A", "10:00", "11:00")
    api.patch(first, start_time="10:10")
    api.patch(first, start_time="10:20")
    api.undo_to(first)
    assert kinds(user) == {"moved": (3, 1)}


def test_a_block_that_another_snapshot_brings_back(user, api, at):
    """Its deletion no longer stands, and it is still the same block."""
    at("14 20:00")
    page = api.add("A", "10:00", "11:00")
    api.patch(page, start_time="10:30")
    api.delete(page)
    api.undo_to(page)
    assert groups(user) == {"A": "ahead"}
    assert kinds(user) == {"moved": (2, 1)}
    assert report(user)["total"]["groups"]["ahead"]["deleted"] == 0


# --- Gaps ---------------------------------------------------------------------


def test_an_unrecorded_write_marks_the_day_incomplete(user, api):
    page = api.add("A", "10:00", "11:00")
    assert report(user)["total"]["history_complete"]
    TimeBlock.objects.update(sort_order=9)
    assert report(user)["total"]["history_complete"]
    TimeBlock.objects.update(title="Changed by an older image")
    assert not report(user)["total"]["history_complete"]
    api.patch(page, title="B")
    # The last event matches the block again, but the gap stays visible.
    assert not report(user)["total"]["history_complete"]


def test_a_block_that_vanished_without_an_event_is_skipped(user, api):
    page = api.add("Gone", "10:00", "11:00")
    api.patch(page, start_time="10:30")
    TimeBlock.objects.all().delete()
    result = report(user)
    assert result["blocks"] == []
    assert result["total"]["change_operations"] == 0
    assert not result["total"]["history_complete"]


def test_an_old_block_is_unknown_but_its_changes_count(user, api, at):
    page = api.add("Old", "10:00", "11:00")
    TimeBlockEvent.objects.all().delete()
    at("14 20:00")
    api.patch(page, start_time="10:30")
    api.patch(page, end_time="11:30")
    [block] = report(user)["blocks"]
    assert (block["group"], block["created_at"], block["lead_minutes"]) == ("unknown", None, None)
    assert [(c["from"], c["to"]) for c in block["changes"]] == [
        ("10:00-11:00", "10:30-11:00"),
        ("10:30-11:00", "10:30-11:30"),
    ]
    assert not report(user)["total"]["history_complete"]
    assert report(user)["total"]["planned_share"] is None


def test_a_reused_id_is_a_new_block(user, day, api, at):
    at("14 20:00")
    page = api.add("First", "10:00", "11:00")
    api.delete(page)
    at("15 11:30")
    execute_schedule_mutation(
        user.pk,
        day.pk,
        2,
        lambda ctx: TimeBlock.objects.create(
            pk=page["id"],
            schedule=ctx.schedule,
            title="Second",
            start_time="11:00",
            end_time="12:00",
        )
        and None,
        source=Source.MANUAL,
    )
    result = report(user)
    assert [(b["title"], b["group"], b["deleted"]) for b in result["blocks"]] == [
        ("First", "ahead", True),
        ("Second", "afterwards", False),
    ]
    assert result["total"]["history_complete"]


# --- Export route -------------------------------------------------------------


def url(date=DATE.isoformat()):
    return f"/api/export/planning/{date}/"


def test_markdown_of_one_day(auth_client, api, at):
    at("14 20:00")
    page = api.add("Deep\nwork", "10:00", "11:00")
    api.patch(api.add("Walk", "12:00", "12:30"), is_completed=True)
    at("15 09:30")
    api.patch(page, start_time="11:00", end_time="11:45")
    at("15 13:00")
    call = api.add("Call", "12:45", "13:00")
    api.delete(call)
    response = auth_client.get(url())
    assert response["Content-Type"] == "text/markdown; charset=utf-8"
    assert response["Cache-Control"] == "private, no-store"
    assert response.content.decode() == (
        "## day-forge planning · 2027-01-15\n"
        "\n"
        "planned ahead: 67%\n"
        "blocks: ahead 2 (1 done) · afterwards 1 (0 done, 1 deleted)\n"
        "changes: moved 1 block in 1 operation · deleted after start 1 block in 1 operation\n"
        "ahead means 120 min or more before the start, or before 09:00 on that day\n"
        "\n"
        "- [ ] 11:00-11:45 Deep work · ahead · created 2027-01-14 20:00, 14h before the start"
        " (manual), first planned for 10:00\n"
        "  - moved 2027-01-15 09:30: 10:00-11:00 → 11:00-11:45 (manual)\n"
        "- [x] 12:00-12:30 Walk · ahead · created 2027-01-14 20:00, 16h before the start"
        " (manual)\n"
        "- [ ] 12:45-13:00 Call · afterwards · created 2027-01-15 13:00, 15m after the start"
        " (manual) · deleted\n"
        "  - deleted after start 2027-01-15 13:00: 12:45-13:00 (manual)"
    )


def test_durations():
    texts = [_duration(minutes) for minutes in (0, 45, 60, -95, 3 * 1440 + 125)]
    assert texts == [
        "0m before the start",
        "45m before the start",
        "1h before the start",
        "1h 35m after the start",
        "3d 2h 5m before the start",
    ]


def test_several_days(auth_client, user, api, at):
    at("14 20:00")
    api.add("A", "10:00", "11:00")
    earlier = Schedule.objects.create(user=user, date=datetime.date(2027, 1, 13))
    TimeBlock.objects.create(schedule=earlier, title="Old", start_time="09:00", end_time="10:00")
    result = auth_client.get(url(), {"days": 3, "format": "json"}).json()
    assert (result["from"], result["to"]) == ("2027-01-13", "2027-01-15")
    assert "blocks" not in result
    assert [
        (d["date"], d["history_complete"], d["groups"]["ahead"]["blocks"]) for d in result["days"]
    ] == [("2027-01-13", False, 0), ("2027-01-14", True, 0), ("2027-01-15", True, 1)]
    total = result["total"]
    assert total["history_complete"] is False
    assert (total["groups"]["unknown"]["blocks"], total["planned_share"]) == (1, 100)

    text = auth_client.get(url(), {"days": 3}).content.decode()
    assert text.startswith("## day-forge planning · 2027-01-13 to 2027-01-15\n")
    assert text.endswith(
        "history is incomplete: some changes were not recorded\n"
        "\n"
        "- 2027-01-13: planned ahead n/a · unknown 1 (0 done) · 0 changes · incomplete history\n"
        "- 2027-01-15: planned ahead 100% · ahead 1 (0 done) · 0 changes"
    )


def test_a_period_takes_a_fixed_number_of_queries(user, api, django_assert_num_queries):
    api.add("A", "10:00", "11:00")
    for number in range(1, 11):
        other = Schedule.objects.create(user=user, date=DATE - datetime.timedelta(days=number))
        TimeBlock.objects.create(schedule=other, title="B", start_time="09:00", end_time="10:00")
    with django_assert_num_queries(7):  # two of them open and close the savepoint
        build_report(user, DATE - datetime.timedelta(days=89), DATE)


def test_an_empty_day_creates_nothing(auth_client, user):
    result = auth_client.get(url(), {"format": "json"}).json()
    assert (result["blocks"], result["total"]["planned_share"]) == ([], None)
    assert result["total"]["history_complete"]
    assert result["settings"] == {
        "planning_lead_minutes": 120,
        "planning_morning_time": "09:00",
    }
    assert auth_client.get(url("today")).status_code == 200
    assert not Schedule.objects.exists()
    assert not UserScheduleSettings.objects.exists()


@pytest.mark.parametrize("days", ["0", "91", "-1", "+5", "1.5", "", "x", "٣", "7\n"])
def test_bad_days(auth_client, days):
    response = auth_client.get(url(), {"days": days})
    assert response.status_code == 400
    assert response["Cache-Control"] == "private, no-store"


def test_bad_date_format_and_method(auth_client):
    assert auth_client.get(url("2027-02-30")).status_code == 400
    assert auth_client.get(url(), {"format": "yaml"}).status_code == 400
    assert auth_client.get(url("0001-01-02"), {"days": 5}).status_code == 400
    assert auth_client.post(url()).status_code == 405


def test_only_the_owner_reads_the_report(auth_client, user, api):
    api.add("Private", "10:00", "11:00")
    other = get_user_model().objects.create_user(username="other")
    client = Client()
    anonymous = client.get(url())
    assert (anonymous.status_code, anonymous["Cache-Control"]) == (401, "private, no-store")
    for account, visible in ((user, True), (other, False)):
        token, _ = create_token(account.pk)
        response = client.get(url(), HTTP_AUTHORIZATION=f"Bearer {token}")
        assert response.status_code == 200
        assert ("Private" in response.content.decode()) is visible
    # A bad header is refused, whatever the session.
    assert auth_client.get(url(), HTTP_AUTHORIZATION="Bearer dfx_no").status_code == 401


def test_history_starts_on_the_local_day_of_the_first_event(user, api, at):
    assert report(user)["history_start"] is None
    UserScheduleSettings.objects.update(time_zone="Asia/Almaty")
    at("14 20:30")
    api.add("A", "10:00", "11:00")
    at("16 10:00")
    api.add("B", "12:00", "13:00")
    assert report(user)["history_start"] == "2027-01-15"
    stranger = get_user_model().objects.create_user("stranger")
    assert build_report(stranger, DATE, DATE)["history_start"] is None


def test_changes_of_one_action_share_the_operation(user, api, at):
    at("14 20:00")
    first = api.add("A", "10:00", "11:00")
    second = api.add("B", "11:00", "12:00")
    at("15 09:00")
    api.reorder((first["id"], "10:00", "11:30"), (second["id"], "11:30", "12:30"))
    at("15 09:30")
    api.patch(second, start_time="13:00", end_time="14:00")
    a, b = report(user)["blocks"]
    assert (b["planned_start"], b["planned_end"]) == ("11:00", "12:00")
    assert a["changes"][0]["operation"] == b["changes"][0]["operation"]
    assert b["changes"][1]["operation"] != b["changes"][0]["operation"]
