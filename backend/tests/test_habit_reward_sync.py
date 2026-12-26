"""Completions of paired Habitica items reach habit-reward (feature 0131).

``World`` stands in for both services. Its Habitica half follows the rules of
Habitica's own source for task histories and the day turnover ("cron").
"""

import datetime
import json
import logging
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
import requests
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from habit_reward_sync import client, crypto, sync
from habit_reward_sync.checks import error_invalid_encryption_key
from habit_reward_sync.models import HabitRewardAccount, HabitRewardDelivery, HabitRewardLink
from habitica_sync.models import HabiticaAccount
from schedules import task_sync
from schedules.models import UserScheduleSettings

ZONE = "Asia/Almaty"  # UTC+5, no daylight saving
DAILY = "0f2a4c1e-1111-4222-8333-444455556666"
HABIT = "0f2a4c1e-1111-4222-8333-777788889999"
API_KEY = "reward credential"
REWARD_IDS = {DAILY: 7, HABIT: 8}


def ms(moment):
    return int(moment.timestamp() * 1000)


class World:
    def __init__(self, zone=ZONE):
        self.zone = ZoneInfo(zone)
        self.now = datetime.datetime(2026, 12, 21, 7, 0, tzinfo=self.zone)
        self.tasks = {
            DAILY: {"id": DAILY, "type": "daily", "completed": False, "history": []},
            HABIT: {"id": HABIT, "type": "habit", "history": []},
        }
        self.preferences = {"timezoneOffset": -300, "dayStart": 0}
        self.turnovers = []
        self.habitica_status = 200
        self.reward_status = 200
        self.reward_body = {"habit_name": "Read", "streak_count": 3, "user_timezone": ZONE}
        self.reward_error = None
        self.sent = []
        self.reads = 0
        self.on_send = None

    def at(self, day, clock):
        hour, minute, *second = map(int, clock.split(":"))
        self.now = datetime.datetime(2026, 12, day, hour, minute, *second, tzinfo=self.zone)

    # Habitica

    def tick(self):
        task = self.tasks[DAILY]
        assert not task["completed"]
        task["completed"] = True
        task["history"].append({"date": ms(self.now), "value": 1, "completed": True})

    def untick(self):
        self.tasks[DAILY]["completed"] = False
        self.tasks[DAILY]["history"].pop()

    def turn_over(self):
        task = self.tasks[DAILY]
        if not task["completed"]:
            task["history"].append({"date": ms(self.now), "value": 0, "completed": False})
        task["completed"] = False
        self.turnovers.append(self.now)

    def click(self, sign):
        history = self.tasks[HABIT]["history"]
        last = history[-1] if history else None
        if last is None or self._date(last["date"]) != self.now.date():
            last = {"value": 0, "scoredUp": 0, "scoredDown": 0}
            history.append(last)
        last["date"] = ms(self.now)
        last["scoredUp" if sign == "+" else "scoredDown"] += 1

    def _date(self, epoch):
        return datetime.datetime.fromtimestamp(epoch / 1000, self.zone).date()

    # HTTP

    def get(self, url, *, params, headers, timeout, allow_redirects):
        assert allow_redirects is False
        self.reads += 1
        if self.habitica_status != 200:
            return SimpleNamespace(status_code=self.habitica_status)
        if url.endswith("/user") and "userFields" in params:
            iso = [{"date": t.astimezone(datetime.UTC).isoformat()} for t in self.turnovers]
            data = {"history": {"exp": iso}, "preferences": self.preferences}
        else:
            data = [t for t in self.tasks.values() if f"{t['type']}s" == params["type"]]
        body = json.loads(json.dumps({"success": True, "data": data}))
        return SimpleNamespace(status_code=200, json=lambda: body)

    def post(self, url, *, json, headers, timeout, allow_redirects):
        assert allow_redirects is False
        assert timeout > 0
        if url.endswith("/score/up"):
            self.tick()
            return SimpleNamespace(status_code=200)
        assert headers == {"X-API-Key": API_KEY}
        habit_id = int(url.removeprefix("https://reward.test/v1/habits/").removesuffix("/complete"))
        self.sent.append((habit_id, json["target_date"]))
        if self.on_send:
            self.on_send()
        if self.reward_error:
            raise self.reward_error
        return SimpleNamespace(status_code=self.reward_status, json=lambda: self.reward_body)


@pytest.fixture
def world(monkeypatch, settings):
    settings.HABITICA_ENCRYPTION_KEY = Fernet.generate_key().decode()
    settings.HABIT_REWARD_ENCRYPTION_KEY = Fernet.generate_key().decode()
    settings.HABIT_REWARD_BASE_URL = "https://reward.test"
    world = World()
    monkeypatch.setattr(requests, "get", world.get)
    monkeypatch.setattr(requests, "post", world.post)
    monkeypatch.setattr(timezone, "now", lambda: world.now.astimezone(datetime.UTC))
    return world


@pytest.fixture
def account(user, world):
    UserScheduleSettings.objects.update_or_create(user=user, defaults={"time_zone": ZONE})
    habitica = HabiticaAccount(user=user, api_user_id="habitica-user")
    habitica.set_token("synthetic")
    habitica.save()
    account = HabitRewardAccount(user=user)
    account.set_api_key(API_KEY)
    account.save()
    return account


def pair(account, task_id=DAILY, **fields):
    defaults = {
        "habitica_user_id": "habitica-user",
        "task_type": "habit" if task_id == HABIT else "daily",
        "habit_id": REWARD_IDS[task_id],
        "active_since": timezone.now(),
    }
    return HabitRewardLink.objects.create(
        user=account.user, task_id=task_id, **(defaults | fields)
    )


def states(link):
    return {
        (d.target_date.day, d.state) for d in HabitRewardDelivery.objects.filter(link=link)
    }


class TestDaily:
    def test_a_tick_is_sent_once_after_it_settles(self, world, account):
        link = pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(21, "08:01")
        assert sync.sync_account(account.pk) == ""
        assert world.sent == []
        for clock in ("08:06", "08:11"):
            world.at(21, clock)
            assert sync.sync_account(account.pk) == ""
        assert world.sent == [(7, "2026-12-21")]
        delivery = link.deliveries.get()
        assert (delivery.state, delivery.habit_name, delivery.streak) == ("done", "Read", 3)
        account.refresh_from_db()
        assert account.reward_time_zone == ZONE
        assert account.lease_until is None

    def test_a_missed_daily_is_never_sent(self, world, account):
        link = pair(account)
        for day in (22, 23):
            world.at(day, "08:00")
            world.turn_over()
            world.at(day, "09:00")
            sync.sync_account(account.pk)
        assert world.sent == []
        assert states(link) == set()

    def test_a_tick_removed_before_sending_is_cancelled(self, world, account):
        link = pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(21, "08:01")
        sync.sync_account(account.pk)
        world.untick()
        world.at(21, "08:06")
        sync.sync_account(account.pk)
        assert world.sent == []
        assert states(link) == {(21, "cancelled")}
        # Ticked again: it counts after all.
        world.tick()
        world.at(21, "08:12")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-21")]
        assert states(link) == {(21, "done")}

    def test_a_tick_removed_during_an_outage_is_not_repeated(self, world, account):
        link = pair(account)
        world.at(21, "08:00")
        world.tick()
        world.reward_status = 503
        world.at(21, "08:05")
        assert sync.sync_account(account.pk) == "unavailable"
        world.untick()
        world.reward_status = 200
        world.at(21, "08:10")
        assert sync.sync_account(account.pk) == ""
        assert len(world.sent) == 1
        assert states(link) == {(21, "cancelled")}

    def test_ticking_again_after_sending_changes_nothing(self, world, account):
        link = pair(account)
        for clock in ("08:00", "10:00"):
            world.at(21, clock)
            world.tick()
            world.now += datetime.timedelta(minutes=5)
            sync.sync_account(account.pk)
            world.untick()
        assert world.sent == [(7, "2026-12-21")]
        assert states(link) == {(21, "done")}

    def test_yesterday_prompt_counts_for_yesterday(self, world, account):
        pair(account)
        world.at(22, "08:00")
        world.tick()
        world.at(22, "08:00:03")
        world.turn_over()
        world.at(22, "08:01")
        world.tick()
        world.at(22, "08:10")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-21"), (7, "2026-12-22")]





    def test_yesterday_prompt_survives_a_sync_before_cron(self, world, account):
        """A run during the prompt must not lock or send today's date."""
        link = pair(account)
        world.at(21, "08:00")
        world.turn_over()
        world.at(22, "08:00")
        world.tick()
        world.at(22, "08:05")
        sync.sync_account(account.pk)
        assert states(link) == {(22, "waiting")} and world.sent == []
        world.at(22, "08:06")
        world.turn_over()
        world.at(22, "08:10")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-21")]
        assert states(link) == {(21, "done"), (22, "cancelled")}

    def test_failed_morning_click_does_not_steal_yesterday_prompt(self, world, account):
        """A failed morning Day Forge click must not claim the yesterday-prompt tick."""
        link = pair(account)
        world.at(21, "08:00")
        world.turn_over()
        # Worker still sees Habitica on the 21st shortly before the click.
        world.at(22, "07:55")
        sync.sync_account(account.pk)
        world.at(22, "08:00")
        assert sync.new_day_due(account.user)
        sync.record_daily_click(account.user, DAILY)
        world.at(22, "08:00:10")
        world.tick()
        world.at(22, "08:00:13")
        world.turn_over()
        world.at(22, "08:05")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-21")]
        assert states(link) == {(21, "done")}



    def test_catch_up_across_several_turnovers(self, world, account):
        pair(account)
        world.at(22, "08:00")
        world.tick()  # the prompt about the 21st
        world.at(22, "08:00:03")
        world.turn_over()
        world.at(22, "20:00")
        world.tick()
        world.at(23, "09:00")
        world.turn_over()
        world.at(24, "09:00")
        world.turn_over()
        world.at(24, "10:00")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-21"), (7, "2026-12-22")]

    def test_marks_before_the_pair_are_ignored(self, world, account):
        world.at(21, "08:00")
        world.tick()
        world.at(21, "09:00")
        pair(account)
        world.at(21, "10:00")
        sync.sync_account(account.pk)
        assert world.sent == []

    def test_nothing_older_than_seven_days_is_sent(self, world, account):
        pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(22, "08:00")
        world.turn_over()
        world.tick()
        world.at(29, "12:00")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-22")]

    def test_waiting_delivery_expires(self, world, account):
        link = pair(account)
        world.at(21, "08:00")
        world.tick()
        world.reward_status = 500
        world.at(21, "09:00")
        sync.sync_account(account.pk)
        world.at(29, "12:00")
        sync.sync_account(account.pk)
        assert len(world.sent) == 1
        assert states(link) == {(21, "cancelled")}
        assert link.deliveries.get().problem == "expired"

    def test_an_expired_mark_is_not_revived(self, world, account, monkeypatch):
        link = pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(29, "12:00")
        sync.sync_account(account.pk)
        # Without the expiry step a revived delivery would stay waiting.
        monkeypatch.setattr(sync, "_due", lambda *args: [])
        sync.sync_account(account.pk)
        delivery = link.deliveries.get()
        assert (delivery.state, delivery.problem) == ("cancelled", "expired")
        assert world.sent == []

    def test_day_start_moves_a_night_tick_to_the_day_before(self, world, account):
        world.preferences["dayStart"] = 4
        pair(account)
        world.at(22, "01:00")
        world.tick()
        world.at(22, "01:10")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-21")]


class TestClickInDayForge:
    @pytest.fixture
    def click(self, account):
        from django.test import Client

        browser = Client()
        browser.force_login(account.user)

        def click():
            response = browser.post(f"/api/habitica/tasks/{DAILY}/complete/")
            assert response.status_code == 200

        return click

    @pytest.mark.parametrize("sent_first", [True, False])
    def test_counts_for_today_despite_a_later_turnover(self, world, account, click, sent_first):
        link = pair(account)
        world.at(22, "09:00")
        click()
        if sent_first:
            world.at(22, "09:05")
            sync.sync_account(account.pk)
        world.at(22, "09:20")
        world.turn_over()
        world.at(22, "09:30")
        # Habitica has unticked the item; ticking it again is the same day.
        world.tick()
        for clock in ("09:40", "09:45"):
            world.at(22, clock)
            sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-22")]
        assert states(link) == {(22, "done")}

    def test_a_lost_answer_still_counts_for_today(self, world, account):
        from django.test import Client

        pair(account)
        browser = Client()
        browser.force_login(account.user)
        real_post = world.post

        def lost(url, **kwargs):
            world.now += datetime.timedelta(seconds=10)
            real_post(url, **kwargs)
            raise requests.ReadTimeout("synthetic")

        world.at(22, "09:00")
        requests.post = lost  # restored by the ``world`` fixture
        assert browser.post(f"/api/habitica/tasks/{DAILY}/complete/").status_code == 504
        requests.post = real_post
        world.at(22, "09:02")
        world.turn_over()
        world.at(22, "09:10")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-22")]


    def test_a_failed_click_near_midnight_does_not_steal_the_next_day(self, world, account):
        """A tick inside the failed click's window still belongs to its Habitica day."""
        link = pair(account)
        world.at(21, "23:59:55")
        sync.record_daily_click(account.user, DAILY)
        world.at(22, "00:00:01")
        world.turn_over()
        world.at(22, "00:00:10")
        world.tick()
        world.at(22, "00:03")
        sync.sync_account(account.pk)
        world.at(22, "00:05")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-22")]
        assert states(link) == {(21, "cancelled"), (22, "done")}

    def test_a_click_that_ticked_nothing_is_cancelled(self, world, account):
        link = pair(account)
        world.at(21, "23:59:55")
        sync.record_daily_click(account.user, DAILY)
        assert states(link) == {(21, "waiting")}
        world.at(22, "00:10")
        sync.sync_account(account.pk)
        assert world.sent == []
        assert states(link) == {(21, "cancelled")}

    def test_a_paused_pair_records_nothing(self, world, account, click):
        pair(account, pause_reason="inactive")
        click()
        assert not HabitRewardDelivery.objects.exists()

    def test_click_during_a_read_is_not_cancelled(self, world, account, click):
        link = pair(account)
        world.at(22, "09:00")
        real_get = world.get

        def get_then_click(url, **kwargs):
            response = real_get(url, **kwargs)
            if url.endswith("/user") and not world.tasks[DAILY]["completed"]:
                click()
            return response

        requests.get = get_then_click  # restored by the ``world`` fixture
        sync.sync_account(account.pk)
        assert states(link) == {(22, "waiting")}
        world.at(22, "09:05")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-22")]

    def test_unpaired_items_and_a_disabled_feature_record_nothing(
        self, world, account, click, settings
    ):
        click()
        world.untick()
        pair(account)
        settings.HABIT_REWARD_ENCRYPTION_KEY = ""
        click()
        assert not HabitRewardDelivery.objects.exists()

    def test_recording_never_fails_the_click(self, world, account, click, monkeypatch):
        pair(account)

        def broken(*args):
            raise RuntimeError("synthetic")

        monkeypatch.setattr(sync, "_mark", broken)
        click()
        assert world.tasks[DAILY]["completed"]

    @pytest.mark.parametrize(("already_done", "recorded"), [(False, 1), (True, 0)])
    def test_block_sync_records_only_its_own_tick(
        self, world, account, monkeypatch, already_done, recorded
    ):
        pair(account)

        def score(account, task_id, completed, *, is_today, before_write):
            if not already_done:
                before_write()
            return True

        monkeypatch.setattr(task_sync.habitica, "set_task_completed", score)
        monkeypatch.setattr(task_sync, "_write", lambda *args, **kwargs: None)
        link = SimpleNamespace(
            provider="habitica",
            external_id=DAILY,
            schedule=SimpleNamespace(date=world.now.date()),
        )
        assert task_sync._apply(account.user, link, True) is None
        assert HabitRewardDelivery.objects.count() == recorded


class TestHabit:
    @pytest.mark.parametrize(
        ("clicks", "sent"), [("+", 1), ("+++", 1), ("-", 0), ("+-", 0), ("++-", 1)]
    )
    def test_day_counts_with_more_plus_than_minus(self, world, account, clicks, sent):
        pair(account, HABIT)
        world.at(22, "08:00")
        for sign in clicks:
            world.click(sign)
        for clock in ("08:05", "08:10"):
            world.at(22, clock)
            sync.sync_account(account.pk)
        assert world.sent == [(8, "2026-12-22")] * sent

    def test_later_clicks_the_same_day_send_nothing_more(self, world, account):
        pair(account, HABIT)
        for clock in ("08:00", "15:00"):
            world.at(22, clock)
            world.click("+")
            world.now += datetime.timedelta(minutes=5)
            sync.sync_account(account.pk)
        assert world.sent == [(8, "2026-12-22")]

    def test_plus_before_the_pair_is_not_revived_by_a_later_minus(self, world, account):
        world.at(21, "08:00")
        world.click("+")
        world.click("+")
        world.at(21, "09:00")
        pair(account, HABIT)
        world.at(21, "10:00")
        world.click("-")
        world.at(21, "10:10")
        sync.sync_account(account.pk)
        assert world.sent == []

    def test_clicks_around_midnight_are_two_days(self, world, account):
        pair(account, HABIT)
        world.at(22, "23:58")
        world.click("+")
        world.at(23, "00:03")
        world.click("+")
        world.at(23, "00:10")
        sync.sync_account(account.pk)
        assert world.sent == [(8, "2026-12-22"), (8, "2026-12-23")]


class TestRewardAnswers:
    @pytest.fixture
    def link(self, world, account):
        link = pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(21, "08:05")
        return link

    def test_already_completed_is_done(self, world, account, link):
        world.reward_status = 409
        assert sync.sync_account(account.pk) == ""
        assert states(link) == {(21, "done")}

    @pytest.mark.parametrize("body", [None, [], {"habit_name": 5, "streak_count": "x"}])
    def test_unreadable_body_is_done(self, world, account, link, body):
        world.reward_body = body
        assert sync.sync_account(account.pk) == ""
        delivery = link.deliveries.get()
        assert (delivery.state, delivery.habit_name, delivery.streak) == ("done", "", None)

    @pytest.mark.parametrize("status", [408, 429, 500, 503])
    def test_transient_status_is_repeated(self, world, account, link, status):
        world.reward_status = status
        assert sync.sync_account(account.pk) == "unavailable"
        assert link.deliveries.get().problem == "unavailable"
        world.reward_status = 200
        assert sync.sync_account(account.pk) == ""
        assert states(link) == {(21, "done")}
        account.refresh_from_db()
        assert account.problem == ""

    def test_lost_answer_is_repeated_and_gets_409(self, world, account, link):
        world.reward_error = requests.Timeout("synthetic")
        assert sync.sync_account(account.pk) == "unavailable"
        world.reward_error, world.reward_status = None, 409
        assert sync.sync_account(account.pk) == ""
        assert states(link) == {(21, "done")}

    @staticmethod
    def result(link):
        d = link.deliveries.get()
        assert d.state == "done"
        return d.got_reward, d.reward_name, d.pieces_earned, d.pieces_required

    def test_a_win_is_stored_with_its_parts(self, world, account, link):
        world.reward_body |= {
            "got_reward": True,
            "reward": {"id": 1, "name": "C" * 300, "pieces_required": 5},
            "cumulative_progress": {"pieces_earned": 2, "pieces_required": 5, "claimed": False},
        }
        assert sync.sync_account(account.pk) == ""
        assert self.result(link) == (True, "C" * 255, 2, 5)

    def test_no_win_is_stored_without_a_reward(self, world, account, link):
        world.reward_body |= {"got_reward": False, "reward": None, "cumulative_progress": None}
        assert sync.sync_account(account.pk) == ""
        assert self.result(link) == (False, "", None, None)

    @pytest.mark.parametrize("got_reward", [None, 1, "true"])
    def test_an_unclear_result_is_unknown(self, world, account, link, got_reward):
        world.reward_body |= {"got_reward": got_reward, "reward": {"name": "Coffee"}}
        assert sync.sync_account(account.pk) == ""
        assert self.result(link) == (None, "", None, None)

    @pytest.mark.parametrize(
        ("reward", "progress"),
        [
            (None, None),
            ("Coffee", [2, 5]),
            ({"name": 5}, {"pieces_earned": 2}),
            ({}, {"pieces_earned": True, "pieces_required": 5}),
            ({}, {"pieces_earned": 2, "pieces_required": 2**31}),
            ({}, {"pieces_earned": -1, "pieces_required": 5}),
        ],
    )
    def test_a_win_survives_malformed_details(self, world, account, link, reward, progress):
        world.reward_body |= {
            "got_reward": True, "reward": reward, "cumulative_progress": progress
        }
        assert sync.sync_account(account.pk) == ""
        assert self.result(link) == (True, "", None, None)

    def test_a_result_lost_with_the_answer_stays_unknown(self, world, account, link):
        world.reward_body |= {"got_reward": True, "reward": {"name": "Coffee"}}
        world.reward_error = requests.Timeout("synthetic")
        sync.sync_account(account.pk)
        world.reward_error, world.reward_status = None, 409
        sync.sync_account(account.pk)
        assert self.result(link) == (None, "", None, None)

    @pytest.mark.parametrize("status", [401, 403])
    def test_refused_key_pauses_the_account(self, world, account, link, status):
        world.reward_status = status
        assert sync.sync_account(account.pk) == "credentials"
        assert sync.sync_account(account.pk) is None
        assert len(world.sent) == 1
        account.refresh_from_db()
        assert (account.is_paused, account.problem) == (True, "credentials")

    @pytest.mark.parametrize(
        ("status", "reason"),
        [(404, "not_found"), (422, "inactive"), (400, "rejected"), (302, "rejected")],
    )
    def test_refused_completion_pauses_only_the_pair(self, world, account, link, status, reason):
        world.reward_status = status
        other = pair(account, HABIT)
        assert sync.sync_account(account.pk) == ""
        link.refresh_from_db()
        assert link.pause_reason == reason
        world.at(21, "09:00")
        world.reward_status = 200
        world.click("+")
        world.at(21, "09:05")
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-21"), (8, "2026-12-21")]
        assert states(other) == {(21, "done")}

    def test_a_date_in_the_future_there_waits(self, world, account, link):
        HabitRewardAccount.objects.update(reward_time_zone="America/New_York")
        assert sync.sync_account(account.pk) == ""
        assert world.sent == []
        world.at(21, "11:00")  # 01:00 in New York
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-21")]


class TestHabiticaProblems:
    @pytest.mark.parametrize(
        ("status", "problem"),
        [(401, "habitica_credentials"), (429, "habitica_unavailable"),
         (500, "habitica_unavailable")],
    )
    def test_nothing_is_sent_without_a_fresh_read(self, world, account, status, problem):
        link = pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(21, "08:01")
        sync.sync_account(account.pk)
        world.habitica_status = status
        world.at(21, "08:10")
        assert sync.sync_account(account.pk) == problem
        assert world.sent == []
        assert states(link) == {(21, "waiting")}
        account.refresh_from_db()
        assert not account.is_paused

    def test_disconnected_and_missing_zone(self, world, account):
        pair(account)
        HabiticaAccount.objects.all().delete()
        assert sync.sync_account(account.pk) == "habitica_disconnected"
        UserScheduleSettings.objects.all().delete()
        assert sync.sync_account(account.pk) == "no_time_zone"

    @pytest.mark.parametrize("change", ["deleted", "group", "other_account"])
    def test_missing_item_pauses_the_pair(self, world, account, change):
        link = pair(account)
        world.at(21, "08:00")
        world.tick()
        if change == "deleted":
            del world.tasks[DAILY]
        elif change == "group":
            world.tasks[DAILY]["group"] = {"id": "team"}
        else:
            HabiticaAccount.objects.update(api_user_id="someone-else")
        world.at(21, "08:05")
        sync.sync_account(account.pk)
        link.refresh_from_db()
        assert link.pause_reason == "missing"
        assert world.sent == []

    def test_malformed_history_is_a_provider_error(self, world, account):
        pair(account)
        world.preferences = None
        assert sync.sync_account(account.pk) == "habitica_unavailable"

    @pytest.mark.parametrize(("offset", "differs"), [(-300, False), (0, True)])
    def test_zone_mismatch_is_noted(self, world, account, offset, differs):
        pair(account)
        world.preferences["timezoneOffset"] = offset
        sync.sync_account(account.pk)
        account.refresh_from_db()
        assert account.habitica_zone_differs is differs


class TestRun:
    def test_no_active_pair_means_no_request(self, world, account):
        pair(account, pause_reason="inactive")
        assert sync.sync_account(account.pk) == ""
        assert world.reads == 0

    def test_overlapping_run_is_skipped_and_an_old_lease_expires(self, world, account):
        pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(21, "08:05")
        nested = []
        world.on_send = lambda: nested.append(sync.sync_account(account.pk))
        sync.sync_account(account.pk)
        assert nested == [None]
        assert len(world.sent) == 1
        assert sync._claim(account.pk) is not None
        assert sync._claim(account.pk) is None
        world.at(21, "09:00")
        assert sync._claim(account.pk) is not None

    def test_network_calls_happen_outside_transactions(self, world, account):
        pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(21, "08:05")
        depth = len(connection.savepoint_ids)
        world.on_send = lambda: depths.append(len(connection.savepoint_ids))
        depths = []
        sync.sync_account(account.pk)
        assert depths == [depth]

    def test_pair_removed_during_the_run_is_not_sent(self, world, account):
        pair(account)
        other = pair(account, HABIT)
        world.at(21, "08:00")
        world.tick()
        world.click("+")
        world.at(21, "08:05")
        world.on_send = lambda: other.delete()
        sync.sync_account(account.pk)
        assert world.sent == [(7, "2026-12-21")]

    def test_command_continues_after_a_failing_account(
        self, world, account, monkeypatch, capsys, caplog, django_user_model
    ):
        pair(account)
        broken = HabitRewardAccount(user=django_user_model.objects.create_user("other"))
        broken.set_api_key("x")
        broken.save()
        real = sync._run

        def run(acc):
            if acc.pk == broken.pk:
                raise RuntimeError(f"leak {API_KEY}")
            return real(acc)

        monkeypatch.setattr(sync, "_run", run)
        call_command("sync_habit_reward")
        output = capsys.readouterr().out
        assert f"account {account.pk}: ok" in output
        assert f"account {broken.pk}: internal" in output
        assert API_KEY not in caplog.text + output

    def test_command_does_nothing_when_disabled(self, world, account, settings, capsys):
        pair(account)
        settings.HABIT_REWARD_ENCRYPTION_KEY = ""
        call_command("sync_habit_reward")
        assert "disabled" in capsys.readouterr().out
        assert world.reads == 0

    def test_rotated_encryption_key_is_a_configuration_problem(self, world, account, settings):
        pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(21, "08:05")
        settings.HABIT_REWARD_ENCRYPTION_KEY = Fernet.generate_key().decode()
        assert sync.sync_account(account.pk) == "configuration"
        assert world.sent == []

    def test_key_stays_out_of_logs(self, world, account, caplog):
        caplog.set_level(logging.DEBUG)
        pair(account)
        world.at(21, "08:00")
        world.tick()
        world.at(21, "08:05")
        world.reward_error = requests.ConnectionError(f"boom {API_KEY}")
        sync.sync_account(account.pk)
        assert caplog.records
        assert API_KEY not in caplog.text


class TestChangesDuringARun:
    """Settings change after the history was read and before a send."""

    @pytest.fixture
    def two_due(self, world, account):
        links = pair(account), pair(account, HABIT)
        world.at(21, "08:00")
        world.tick()
        world.click("+")
        world.at(21, "08:05")
        return links

    def test_disconnecting_stops_the_next_send(self, world, account, two_due, monkeypatch):
        due = sync._due

        def disconnect_afterwards(*args):
            deliveries = list(due(*args))
            HabitRewardAccount.objects.all().delete()
            return deliveries

        monkeypatch.setattr(sync, "_due", disconnect_afterwards)
        assert sync.sync_account(account.pk) is None
        assert world.sent == []

    def test_a_new_key_stops_sending_with_the_old_one(self, world, account, two_due):
        world.on_send = lambda: HabitRewardAccount.objects.update(
            lease_token=None, lease_until=None
        )
        assert sync.sync_account(account.pk) is None
        assert len(world.sent) == 1

    def test_a_pair_resumed_meanwhile_waits_for_the_next_run(self, world, account, monkeypatch):
        link = pair(account)
        other = pair(account, HABIT)
        world.at(21, "08:00")
        world.tick()
        world.at(21, "08:01")
        sync.sync_account(account.pk)
        HabitRewardLink.objects.filter(pk=link.pk).update(pause_reason="inactive")
        world.at(21, "08:10")
        reconcile = sync._reconcile

        def resume_afterwards(*args):
            reconcile(*args)
            world.now += datetime.timedelta(seconds=1)
            HabitRewardLink.objects.filter(pk=link.pk).update(
                pause_reason="", active_since=timezone.now()
            )

        monkeypatch.setattr(sync, "_reconcile", resume_afterwards)
        assert sync.sync_account(account.pk) == ""
        monkeypatch.setattr(sync, "_reconcile", reconcile)
        world.at(21, "08:15")
        assert sync.sync_account(account.pk) == ""
        assert world.sent == []
        assert states(link) == {(21, "cancelled")}
        assert states(other) == set()


class TestStorage:
    def test_key_is_encrypted_with_its_own_setting(self, world, account, settings):
        account.refresh_from_db()
        assert API_KEY.encode() not in bytes(account.api_key_encrypted)
        assert API_KEY not in repr(account)
        settings.HABIT_REWARD_ENCRYPTION_KEY = Fernet.generate_key().decode()
        with pytest.raises(ImproperlyConfigured) as excinfo:
            crypto.decrypt_api_key(account.api_key_encrypted)
        assert API_KEY not in str(excinfo.value)

    def test_one_pair_per_item_and_per_habit(self, world, account):
        pair(account)
        for clash in ({"habit_id": 99}, {"task_id": HABIT}):
            with pytest.raises(IntegrityError), transaction.atomic():
                pair(account, **({"task_id": DAILY, "habit_id": 7} | clash))

    def test_an_older_image_can_still_add_deliveries(self, world, account):
        link = pair(account)
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO habit_reward_sync_habitrewarddelivery (link_id, target_date,"
                " first_marked_at, last_marked_at, state, problem, habit_name)"
                " VALUES (%s, '2026-12-21', '2026-12-21', '2026-12-21', 'waiting', '', '')",
                [link.pk],
            )
        delivery = link.deliveries.get()
        assert (delivery.got_reward, delivery.reward_name) == (None, "")

    @pytest.mark.parametrize(
        ("key", "errors"), [("", 0), ("not-a-key", 1), (Fernet.generate_key().decode(), 0)]
    )
    def test_check_allows_an_unset_key_only(self, settings, key, errors):
        settings.HABIT_REWARD_ENCRYPTION_KEY = key
        assert len(error_invalid_encryption_key(None)) == errors


def test_redirect_is_not_followed(world):
    world.reward_status = 307
    with pytest.raises(client.RewardRefusedError):
        client.complete_habit(API_KEY, 7, datetime.date(2026, 12, 21))
    assert len(world.sent) == 1
