"""WHOOP steps complete a habit-reward habit at the goal (feature 0145)."""

import datetime
import logging
import pickle

import httpx
import pytest
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.core.serializers import serialize
from django.db import OperationalError, connection
from django.utils import timezone
from habit_reward_sync import sync
from habit_reward_sync.models import HabitRewardAccount, HabitRewardDelivery, HabitRewardLink
from habitica_sync.models import HabiticaAccount
from whoop_sync import service as whoop
from whoop_sync.models import WhoopAccount

from tests.test_habit_reward_sync import (  # noqa: F401
    API_KEY,
    HABIT,
    account,
    pair,
    states,
    world,
)
from tests.whoop_helpers import API_BASE, WHOOP_SETTINGS

ACCOUNT = "/api/habit-reward/account/"
LINKS = "/api/habit-reward/links/"
STEPS = "/api/habit-reward/steps/"
GOAL = 3000


def post(client, url, **body):
    return client.post(url, body, content_type="application/json")


def moment(world, day, clock):  # noqa: F811
    hour, minute = map(int, clock.split(":"))
    return datetime.datetime(2026, 12, day, hour, minute, tzinfo=world.zone)


class Whoop:
    """WHOOP over HTTP: nights start cycles, and a cycle ends at the next night."""

    def __init__(self, world):  # noqa: F811
        self.world = world
        self.sleeps, self.cycles = [], []
        self.calls = 0
        self.failing = {}  # path -> status
        self.on_call = None

    def night(self, day, start, end, steps, *, before=True):
        """The main sleep that opens the cycle of ``day``."""
        asleep = moment(self.world, day - 1 if before else day, start)
        if self.cycles:
            self.cycles[-1]["end"] = asleep.isoformat()
        cycle_id = 1000 + day
        self.cycles.append(
            {"id": cycle_id, "start": asleep.isoformat(), "end": None, "step_count": steps}
        )
        self.sleeps.append(
            {
                "cycle_id": cycle_id,
                "nap": False,
                "start": asleep.isoformat(),
                "end": moment(self.world, day, end).isoformat(),
            }
        )

    def walk(self, steps):
        self.cycles[-1]["step_count"] = steps

    def get(self, url, *, params, headers, timeout):
        self.calls += 1
        path = url.removeprefix(f"{API_BASE}/v2/")
        if self.on_call:
            self.on_call()
        for prefix, status in self.failing.items():
            if path.startswith(prefix):
                return httpx.Response(status, json={})
        if path == "activity/sleep":
            start, end = (
                datetime.datetime.fromisoformat(params[key]) for key in ("start", "end")
            )
            records = [
                s
                for s in self.sleeps
                if datetime.datetime.fromisoformat(s["end"]) >= start
                and datetime.datetime.fromisoformat(s["start"]) < end
            ]
            return httpx.Response(200, json={"records": records})
        if path == "cycle":
            return httpx.Response(200, json={"records": self.cycles[-1:]})
        found = [c for c in self.cycles if path == f"cycle/{c['id']}"]
        return httpx.Response(200, json=found[0]) if found else httpx.Response(404)


@pytest.fixture
def band(world, account, settings, monkeypatch):  # noqa: F811
    for name, value in WHOOP_SETTINGS.items():
        setattr(settings, name, value)
    cache.clear()
    row = WhoopAccount(user=account.user, scopes="offline")
    row.set_refresh_token("refresh-0")
    row.set_access_token("access-0")
    row.access_token_expiry = datetime.datetime(2099, 1, 1, tzinfo=datetime.UTC)
    row.save()
    band = Whoop(world)
    monkeypatch.setattr(httpx, "get", band.get)
    band.night(21, "23:00", "06:30", 0)
    world.reward_body = world.reward_body | {"habit_name": "3000 steps"}
    return band


def steps_pair(account, **fields):  # noqa: F811
    defaults = {
        "habitica_user_id": "",
        "task_type": "steps",
        "habit_id": 22,
        "step_goal": GOAL,
        "active_since": timezone.now(),
    }
    return HabitRewardLink.objects.create(
        user=account.user, task_id="whoop-steps", **(defaults | fields)
    )


def run(world, account, day, clock):  # noqa: F811
    world.at(day, clock)
    return sync.sync_account(account.pk)


class TestGoal:
    @pytest.mark.parametrize(
        ("steps", "sent"),
        [(2999, []), (3000, [(22, "2026-12-21")]), (3001, [(22, "2026-12-21")]), (None, [])],
    )
    def test_the_goal_completes_the_running_day(self, world, account, band, steps, sent):  # noqa: F811
        link = steps_pair(account)
        band.walk(steps)
        assert run(world, account, 21, "15:00") == ""
        assert world.sent == sent
        assert states(link) == {(21, "done") for _ in sent}
        if sent:
            assert link.deliveries.get().habit_name == "3000 steps"

    def test_a_day_is_sent_once_and_whoop_is_left_alone(self, world, account, band):  # noqa: F811
        steps_pair(account)
        band.walk(3100)
        run(world, account, 21, "15:00")
        calls = band.calls
        band.walk(100)  # WHOOP may correct a count downwards
        for clock in ("15:05", "20:00"):
            run(world, account, 21, clock)
        assert world.sent == [(22, "2026-12-21")]
        assert band.calls == calls

    def test_nothing_before_the_first_day(self, world, account, band):  # noqa: F811
        band.walk(9000)
        band.night(22, "23:00", "07:00", 10)
        world.at(22, "09:00")
        steps_pair(account)
        run(world, account, 22, "09:05")
        assert world.sent == []

    def test_no_pair_means_no_whoop_calls(self, world, account, band):  # noqa: F811
        pair(account)
        run(world, account, 21, "15:00")
        assert band.calls == 0


class TestDay:
    def test_steps_after_midnight_count_for_the_day_once_it_is_over(
        self, world, account, band  # noqa: F811
    ):
        steps_pair(account)
        band.walk(3100)
        run(world, account, 22, "00:40")
        assert world.sent == []
        band.night(22, "01:30", "09:00", 20, before=False)
        run(world, account, 22, "09:10")
        assert world.sent == [(22, "2026-12-21")]

    def test_late_steps_count_the_next_day(self, world, account, band):  # noqa: F811
        steps_pair(account)
        band.walk(2000)
        run(world, account, 21, "22:00")
        band.walk(3500)
        band.night(22, "23:00", "07:00", 5)
        run(world, account, 22, "08:00")
        assert world.sent == [(22, "2026-12-21")]

    def test_a_missed_night_completes_neither_day(self, world, account, band):  # noqa: F811
        """The cycle runs on through the night, so its steps belong to two days."""
        steps_pair(account)
        band.walk(2000)
        run(world, account, 21, "22:00")
        band.walk(3500)
        for clock in ("09:00", "15:00"):
            run(world, account, 22, clock)
        # The next recorded night ends the merged cycle.
        band.night(23, "22:00", "06:00", 0)
        run(world, account, 22, "23:30")
        run(world, account, 23, "08:00")
        assert world.sent == []

    def test_a_cycle_closed_after_noon_does_not_count(self, world, account, band):  # noqa: F811
        steps_pair(account)
        band.walk(3500)
        world.at(22, "12:30")
        band.cycles[-1]["end"] = moment(world, 22, "12:01").isoformat()
        run(world, account, 22, "12:30")
        assert world.sent == []
        band.cycles[-1]["end"] = moment(world, 22, "11:59").isoformat()
        run(world, account, 22, "12:35")
        assert world.sent == [(22, "2026-12-21")]

    def test_unknown_day_is_not_guessed(self, world, account, band):  # noqa: F811
        steps_pair(account)
        band.walk(9000)
        band.sleeps.clear()
        run(world, account, 21, "15:00")
        assert world.sent == []


class TestIsolation:
    @pytest.fixture
    def both(self, world, account, band):  # noqa: F811
        band.walk(3100)
        habit = pair(account, HABIT)
        steps = steps_pair(account)
        world.at(21, "14:00")
        world.click("+")
        return habit, steps

    @pytest.mark.parametrize("status", [401, 500])
    def test_steps_do_not_need_habitica(self, world, account, both, status):  # noqa: F811
        world.habitica_status = status
        assert run(world, account, 21, "15:00").startswith("habitica_")
        assert world.sent == [(22, "2026-12-21")]

    def test_steps_work_without_a_habitica_account(self, world, account, band):  # noqa: F811
        HabiticaAccount.objects.all().delete()
        steps_pair(account)
        band.walk(3100)
        assert run(world, account, 21, "15:00") == ""
        assert world.sent == [(22, "2026-12-21")]
        assert world.reads == 0

    def test_an_unexpected_habitica_failure_does_not_stop_steps(
        self, world, account, both, monkeypatch  # noqa: F811
    ):
        monkeypatch.setattr(sync, "_reconcile", lambda *a: 1 / 0)
        assert run(world, account, 21, "15:00") == "internal"
        assert world.sent == [(22, "2026-12-21")]

    @pytest.mark.parametrize(
        ("error", "problem", "pause"),
        [
            (whoop.WhoopRateLimitError(), "unavailable", ""),
            (whoop.WhoopProviderError(), "unavailable", ""),
            (OperationalError(), "unavailable", ""),
            (ZeroDivisionError(), "internal", ""),
            (whoop.WhoopAuthError(), "", "whoop_auth"),
            (ImproperlyConfigured(), "", "whoop_auth"),
        ],
    )
    def test_whoop_failures_stay_with_the_pair(
        self, world, account, both, monkeypatch, error, problem, pause  # noqa: F811
    ):
        def fail(*args):
            raise error

        with monkeypatch.context() as patch:
            patch.setattr(whoop, "fetch_latest_cycle", fail)
            assert run(world, account, 21, "15:00") == ""
        assert world.sent == [(8, "2026-12-21")]
        link = both[1]
        link.refresh_from_db()
        assert (link.problem, link.pause_reason) == (problem, pause)
        run(world, account, 21, "15:05")
        assert ((22, "2026-12-21") in world.sent) is not bool(pause)
        link.refresh_from_db()
        assert link.problem == ""

    def test_a_disconnected_whoop_pauses_the_pair(self, world, account, both):  # noqa: F811
        WhoopAccount.objects.all().delete()
        assert run(world, account, 21, "15:00") == ""
        both[1].refresh_from_db()
        assert both[1].pause_reason == "whoop_missing"

    def test_one_day_failing_leaves_the_other(self, world, account, band):  # noqa: F811
        steps_pair(account)
        band.walk(3100)
        band.night(22, "23:00", "07:00", 3200)
        band.failing = {"cycle/1021": 500}
        run(world, account, 22, "18:00")
        assert world.sent == [(22, "2026-12-22")]
        band.failing = {}
        run(world, account, 22, "18:05")
        assert world.sent[1:] == [(22, "2026-12-21")]

    def test_the_new_day_hint_ignores_the_steps_pair(self, world, account, band):  # noqa: F811
        link = pair(account)
        steps_pair(account)
        run(world, account, 21, "07:00")
        world.turn_over()
        run(world, account, 21, "23:55")
        world.at(22, "00:01")
        assert sync.new_day_due(account.user) is True
        link.delete()
        assert sync.new_day_due(account.user) is False


class TestSending:
    def test_an_outage_is_repeated_without_asking_whoop_again(self, world, account, band):  # noqa: F811
        link = steps_pair(account)
        band.walk(3100)
        world.reward_status = 503
        assert run(world, account, 21, "15:00") == "unavailable"
        band.failing = {"": 500}
        world.reward_status = 409
        assert run(world, account, 21, "15:05") == ""
        assert states(link) == {(21, "done")}

    def test_a_reached_goal_is_sent_although_whoop_then_refuses(self, world, account, band):  # noqa: F811
        link = steps_pair(account)
        band.walk(100)
        band.night(22, "23:00", "07:00", 3200)
        band.failing = {"cycle/1021": 403}
        world.reward_status = 503
        assert run(world, account, 22, "18:00") == "unavailable"
        link.refresh_from_db()
        assert link.pause_reason == "whoop_auth"
        calls = band.calls
        world.reward_status = 200
        assert run(world, account, 22, "18:05") == ""
        assert states(link) == {(22, "done")}
        assert band.calls == calls

    def test_a_pause_by_habit_reward_still_stops_sending(self, world, account, band):  # noqa: F811
        steps_pair(account)
        band.walk(3100)
        world.reward_status = 404
        for clock in ("15:00", "15:05"):
            run(world, account, 21, clock)
        assert len(world.sent) == 1

    @pytest.mark.parametrize("change", ["remove", "resume", "goal", "lease"])
    def test_changes_during_the_read_win(self, world, account, band, change):  # noqa: F811
        link = steps_pair(account)
        band.walk(3100)
        mine = HabitRewardLink.objects.filter(pk=link.pk)

        def act():
            band.on_call = None
            world.now += datetime.timedelta(seconds=1)
            if change == "remove":
                mine.delete()
            elif change == "resume":
                mine.update(active_since=timezone.now())
            elif change == "goal":
                mine.update(step_goal=9000)
            else:
                HabitRewardAccount.objects.update(lease_token=None, lease_until=None)

        band.on_call = act
        run(world, account, 21, "15:00")
        assert world.sent == []
        assert not HabitRewardDelivery.objects.exists()

    def test_whoop_is_read_outside_transactions(self, world, account, band):  # noqa: F811
        steps_pair(account)
        depth, depths = len(connection.savepoint_ids), []
        band.on_call = lambda: depths.append(len(connection.savepoint_ids))
        run(world, account, 21, "15:00")
        assert set(depths) == {depth}

    def test_the_step_count_is_never_stored_cached_logged_or_sent(
        self, world, account, band, caplog, monkeypatch  # noqa: F811
    ):
        caplog.set_level(logging.DEBUG)
        steps_pair(account)
        band.walk(731946)
        bodies = []
        send = world.post

        def record(url, **kwargs):
            bodies.append(f"{url} {kwargs['json']}")
            return send(url, **kwargs)

        monkeypatch.setattr("requests.post", record)
        run(world, account, 21, "15:00")
        assert world.sent == [(22, "2026-12-21")]
        stored = "".join(
            serialize("json", model.objects.all())
            for model in (HabitRewardAccount, HabitRewardLink, HabitRewardDelivery, WhoopAccount)
        )
        cached = [pickle.loads(value) for value in cache._cache.values()]
        for text in (stored, str(cached), caplog.text, *bodies):
            assert "731946" not in text


class TestSettings:
    def status(self, client):
        return client.get(ACCOUNT).json()

    def test_create_counts_today_at_once(self, auth_client, world, account, band):  # noqa: F811
        band.walk(3100)
        world.at(21, "14:00")
        body = post(auth_client, STEPS, goal=GOAL, habit_id=22).json()
        assert body["links"] == []
        assert body["whoop"] == "connected"
        steps = body["steps"]
        assert (steps["goal"], steps["habit_id"], steps["last"]) == (GOAL, 22, None)
        assert (steps["problem"], steps["pause_reason"]) == (None, None)
        run(world, account, 21, "14:05")
        last = self.status(auth_client)["steps"]["last"]
        assert (last["date"], last["state"]) == ("2026-12-21", "done")

    @pytest.mark.parametrize("goal", [None, "3000", 0, -1, 1.5, True, 100_001])
    def test_goal_is_checked(self, auth_client, band, goal):
        assert post(auth_client, STEPS, goal=goal, habit_id=22).status_code == 400

    @pytest.mark.parametrize("habit_id", [None, "22", 0, True, 2**31])
    def test_habit_id_is_checked(self, auth_client, band, habit_id):
        assert post(auth_client, STEPS, goal=GOAL, habit_id=habit_id).status_code == 400
        assert not HabitRewardLink.objects.exists()

    def test_the_goal_changes_in_place(self, auth_client, world, account, band):  # noqa: F811
        link = steps_pair(account)
        since = link.active_since
        world.at(23, "10:00")
        body = post(auth_client, STEPS, goal=5000, habit_id=22).json()
        assert (body["steps"]["id"], body["steps"]["goal"]) == (link.pk, 5000)
        link.refresh_from_db()
        assert link.active_since == since
        assert post(auth_client, STEPS, goal=5000, habit_id=23).status_code == 409

    @pytest.mark.parametrize(("goal", "sent"), [(9000, 1), (2000, 2)])
    def test_a_higher_goal_decides_about_waiting_days(
        self, auth_client, world, account, band, goal, sent  # noqa: F811
    ):
        steps_pair(account)
        band.walk(3100)
        world.reward_status = 503
        run(world, account, 21, "15:00")
        world.reward_status = 200
        post(auth_client, STEPS, goal=goal, habit_id=22)
        run(world, account, 21, "15:05")
        assert len(world.sent) == sent

    def test_a_lower_goal_counts_from_today(self, auth_client, world, account, band):  # noqa: F811
        steps_pair(account, step_goal=10_000)
        band.walk(5000)
        band.night(22, "23:00", "07:00", 3100)
        run(world, account, 22, "18:00")
        assert world.sent == []
        post(auth_client, STEPS, goal=GOAL, habit_id=22)
        run(world, account, 22, "18:05")
        assert world.sent == [(22, "2026-12-22")]

    def test_a_paired_habit_is_refused(self, auth_client, account, band):  # noqa: F811
        pair(account)
        assert post(auth_client, STEPS, goal=GOAL, habit_id=7).status_code == 409

    def test_needs_whoop(self, auth_client, account, band, settings):  # noqa: F811
        WhoopAccount.objects.all().delete()
        assert self.status(auth_client)["whoop"] == "disconnected"
        assert post(auth_client, STEPS, goal=GOAL, habit_id=22).status_code == 409
        for name in WHOOP_SETTINGS:
            setattr(settings, name, "")
        assert self.status(auth_client)["whoop"] is None

    def test_refused_while_disabled_and_without_login(self, client, auth_client, band, settings):
        settings.HABIT_REWARD_ENCRYPTION_KEY = ""
        assert post(auth_client, STEPS, goal=GOAL, habit_id=22).status_code == 503
        auth_client.logout()
        assert post(client, STEPS, goal=GOAL, habit_id=22).status_code == 302

    def test_resume_needs_whoop_not_habitica(self, auth_client, world, account, band):  # noqa: F811
        HabiticaAccount.objects.all().delete()
        link = steps_pair(account, pause_reason="whoop_auth", problem="unavailable")
        world.at(23, "10:00")
        whoop_row = WhoopAccount.objects.get()
        whoop_row.delete()
        assert post(auth_client, f"{LINKS}{link.pk}/resume/").status_code == 409
        whoop_row.save()
        steps = post(auth_client, f"{LINKS}{link.pk}/resume/").json()["steps"]
        assert (steps["pause_reason"], steps["problem"]) == (None, None)
        link.refresh_from_db()
        assert (link.active_since, link.habitica_user_id) == (timezone.now(), "")

    @pytest.mark.parametrize("way", ["resume", "reconnect", "new key"])
    def test_missed_days_are_dropped_except_with_a_new_key(
        self, auth_client, world, account, band, way  # noqa: F811
    ):
        link = steps_pair(account)
        world.at(23, "10:00")
        for day in (22, 23):
            HabitRewardDelivery.objects.create(
                link=link,
                target_date=datetime.date(2026, 12, day),
                first_marked_at=timezone.now(),
                last_marked_at=timezone.now(),
            )
        if way == "resume":
            HabitRewardLink.objects.update(pause_reason="whoop_auth")
            post(auth_client, f"{LINKS}{link.pk}/resume/")
        else:
            if way == "reconnect":
                auth_client.delete(ACCOUNT)
            post(auth_client, ACCOUNT, api_key=API_KEY.replace(" ", "-"))
        missed = "waiting" if way == "new key" else "cancelled"
        assert states(link) == {(22, missed), (23, "waiting")}


def test_an_older_image_can_still_add_pairs(world, account):  # noqa: F811
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO habit_reward_sync_habitrewardlink (user_id, habitica_user_id, task_id,"
            " task_type, habit_id, active_since, pause_reason, created_at)"
            " VALUES (%s, 'u', 't', 'habit', 5, '2026-12-21', '', '2026-12-21')",
            [account.user.pk],
        )
    link = HabitRewardLink.objects.get()
    assert (link.step_goal, link.problem) == (None, "")
