"""Settings API for habit-reward and the "new day" flag (feature 0131)."""

import datetime

import pytest
from django.utils import timezone
from habit_reward_sync import views
from habit_reward_sync.models import HabitRewardAccount, HabitRewardDelivery, HabitRewardLink
from habitica_sync.models import HabiticaAccount

from tests.test_habit_reward_sync import API_KEY as SPACED_KEY
from tests.test_habit_reward_sync import DAILY, HABIT, account, pair, world  # noqa: F401

ACCOUNT = "/api/habit-reward/account/"
ITEMS = "/api/habit-reward/items/"
LINKS = "/api/habit-reward/links/"
VALID_KEY = SPACED_KEY.replace(" ", "-")


def post(client, url, **body):
    return client.post(url, body, content_type="application/json")


@pytest.fixture
def titled(world):  # noqa: F811
    world.tasks[DAILY]["text"] = "Read"
    world.tasks[HABIT]["text"] = "Water"
    return world


class TestAccount:
    def test_connect_never_returns_the_key(self, auth_client, user, world):  # noqa: F811
        assert auth_client.get(ACCOUNT).json()["connected"] is False
        response = post(auth_client, ACCOUNT, api_key=f" {VALID_KEY} ")
        assert response.status_code == 200
        assert response.json()["connected"] is True
        assert VALID_KEY not in response.content.decode()
        assert HabitRewardAccount.objects.get(user=user).get_api_key() == VALID_KEY

    @pytest.mark.parametrize("key", [None, 5, "", "two words", "ключ", "a\nb", "x" * 256])
    def test_unusable_keys_are_refused(self, auth_client, world, key):  # noqa: F811
        assert post(auth_client, ACCOUNT, api_key=key).status_code == 400
        assert not HabitRewardAccount.objects.exists()

    def test_a_new_key_ends_the_pause_and_keeps_waiting_marks(self, auth_client, account):  # noqa: F811
        link = pair(account)
        since = link.active_since
        HabitRewardAccount.objects.update(is_paused=True, problem="credentials")
        body = post(auth_client, ACCOUNT, api_key=VALID_KEY).json()
        assert (body["paused"], body["problem"]) == (False, None)
        link.refresh_from_db()
        assert link.active_since == since

    def test_reconnecting_keeps_pairs_but_not_missed_marks(self, auth_client, account, world):  # noqa: F811
        link = pair(account)
        assert auth_client.delete(ACCOUNT).json()["connected"] is False
        world.at(23, "08:00")
        body = post(auth_client, ACCOUNT, api_key=VALID_KEY).json()
        assert [x["id"] for x in body["links"]] == [link.pk]
        link.refresh_from_db()
        assert link.active_since == timezone.now()

    def test_nothing_is_stored_while_disabled(self, auth_client, world, settings):  # noqa: F811
        settings.HABIT_REWARD_ENCRYPTION_KEY = ""
        assert auth_client.get(ACCOUNT).json()["enabled"] is False
        assert post(auth_client, ACCOUNT, api_key=VALID_KEY).status_code == 503
        assert post(auth_client, LINKS, task_id=DAILY, habit_id=7).status_code == 503

    def test_status_shows_warnings_and_the_newest_result(self, auth_client, account):  # noqa: F811
        link = pair(account)
        HabitRewardAccount.objects.update(reward_time_zone="UTC", habitica_zone_differs=True)
        for day, state in ((20, "done"), (21, "waiting")):
            HabitRewardDelivery.objects.create(
                link=link,
                target_date=datetime.date(2026, 12, day),
                first_marked_at=timezone.now(),
                last_marked_at=timezone.now(),
                state=state,
            )
        body = auth_client.get(ACCOUNT).json()
        assert (body["reward_time_zone"], body["habitica_zone_differs"]) == ("UTC", True)
        assert body["links"][0]["last"]["date"] == "2026-12-21"
        HabitRewardAccount.objects.update(reward_time_zone="Asia/Almaty")
        assert auth_client.get(ACCOUNT).json()["reward_time_zone"] is None

    def test_login_is_required(self, client, db):
        for url in (ACCOUNT, ITEMS):
            assert client.get(url).status_code == 302
        for url in (ACCOUNT, LINKS, f"{LINKS}1/resume/"):
            assert post(client, url).status_code == 302
        assert client.delete(f"{LINKS}1/").status_code == 302


def deliver(link, day=21, **fields):
    defaults = {"state": "done", "habit_name": "Read", "got_reward": False}
    return HabitRewardDelivery.objects.create(
        link=link,
        target_date=datetime.date(2026, 12, day),
        first_marked_at=timezone.now(),
        last_marked_at=timezone.now(),
        **(defaults | fields),
    )


WIN = {"got_reward": True, "reward_name": "Coffee", "pieces_earned": 2, "pieces_required": 5}
WON = {"won": True, "name": "Coffee", "pieces_earned": 2, "pieces_required": 5}
LOST = {"won": False, "name": None, "pieces_earned": None, "pieces_required": None}


class TestRewards:
    @pytest.fixture
    def rewards(self, auth_client, account, monkeypatch):  # noqa: F811
        monkeypatch.setattr("habitica_sync.service.fetch_tasks_for_date", lambda *a, **k: [])
        return lambda day: auth_client.get(f"/api/habitica/tasks/2026-12-{day}/").json()[
            "habit_rewards"
        ]

    @pytest.mark.parametrize(
        ("fields", "expected"), [(WIN, WON), ({}, LOST), ({"got_reward": None}, None)]
    )
    def test_status_has_the_newest_result(self, auth_client, account, fields, expected):  # noqa: F811
        deliver(pair(account), **fields)
        assert auth_client.get(ACCOUNT).json()["links"][0]["last"]["reward"] == expected

    def test_day_lists_its_known_results(self, rewards, account):  # noqa: F811
        daily, habit = pair(account), pair(account, HABIT)
        deliver(daily, **WIN)
        deliver(daily, 20)
        deliver(habit, 21, habit_name="")
        deliver(habit, 20, got_reward=None)
        assert rewards(21) == [
            {"habit_name": "Read", "reward": WON},
            {"habit_name": None, "reward": LOST},
        ]
        assert rewards(20) == [{"habit_name": "Read", "reward": LOST}]
        assert rewards(19) == []

    def test_a_cached_task_list_still_gets_new_results(self, rewards, account, monkeypatch):  # noqa: F811
        assert rewards(21) == []
        monkeypatch.setattr("habitica_sync.service.fetch_tasks_for_date", None)
        deliver(pair(account), **WIN)
        assert len(rewards(21)) == 1

    def test_only_own_results(self, rewards, account, django_user_model):  # noqa: F811
        link = pair(account)
        deliver(link)
        link.user = django_user_model.objects.create_user(username="other")
        link.save()
        assert rewards(21) == []

    def test_nothing_while_disabled(self, rewards, account, settings):  # noqa: F811
        deliver(pair(account))
        settings.HABIT_REWARD_ENCRYPTION_KEY = ""
        assert rewards(21) == []


class TestItems:
    def test_lists_own_dailies_and_habits_with_plus(self, auth_client, account, titled):  # noqa: F811
        titled.tasks["minus"] = {"id": "minus", "type": "habit", "text": "Smoke", "up": False}
        titled.tasks["team"] = {
            "id": "team",
            "type": "daily",
            "text": "Chores",
            "group": {"id": "party"},
        }
        assert auth_client.get(ITEMS).json()["items"] == [
            {"id": DAILY, "title": "Read", "type": "daily"},
            {"id": HABIT, "title": "Water", "type": "habit"},
        ]

    @pytest.mark.parametrize("status", [401, 500])
    def test_habitica_failures_are_not_a_session_error(self, auth_client, account, titled, status):  # noqa: F811
        titled.habitica_status = status
        assert auth_client.get(ITEMS).status_code == 502

    def test_needs_habitica(self, auth_client, account):  # noqa: F811
        HabiticaAccount.objects.all().delete()
        assert auth_client.get(ITEMS).status_code == 409

    def test_live_reads_share_one_limit(self, auth_client, account, titled, monkeypatch):  # noqa: F811
        monkeypatch.setattr(views, "READS_PER_HOUR", 2)
        # A refused body reads nothing and does not count.
        assert post(auth_client, LINKS, task_id=DAILY, habit_id=0).status_code == 400
        assert auth_client.get(ITEMS).status_code == 200
        assert post(auth_client, LINKS, task_id=DAILY, habit_id=7).status_code == 200
        reads = titled.reads
        assert auth_client.get(ITEMS).status_code == 429
        response = post(auth_client, LINKS, task_id=HABIT, habit_id=8)
        assert response.status_code == 429
        assert response["Retry-After"] == "3600"
        assert titled.reads == reads
        assert HabitRewardLink.objects.count() == 1


class TestLinks:
    def test_pairs_an_item_from_now_on(self, auth_client, account, titled):  # noqa: F811
        response = post(auth_client, LINKS, task_id=HABIT, habit_id=8)
        assert response.status_code == 200
        assert response.json()["links"][0]["habit_id"] == 8
        link = HabitRewardLink.objects.get()
        assert (link.task_type, link.habitica_user_id) == ("habit", "habitica-user")
        assert link.active_since == timezone.now()

    @pytest.mark.parametrize("habit_id", [None, True, 0, -1, "7", 1.5, 2**31])
    def test_habit_id_is_a_positive_integer(self, auth_client, account, titled, habit_id):  # noqa: F811
        assert post(auth_client, LINKS, task_id=DAILY, habit_id=habit_id).status_code == 400
        assert titled.reads == 0

    def test_unknown_item_is_refused(self, auth_client, account, titled):  # noqa: F811
        assert post(auth_client, LINKS, task_id="other", habit_id=7).status_code == 400

    def test_item_and_habit_have_one_pair_each(self, auth_client, account, titled):  # noqa: F811
        pair(account)
        assert post(auth_client, LINKS, task_id=DAILY, habit_id=9).status_code == 409
        assert post(auth_client, LINKS, task_id=HABIT, habit_id=7).status_code == 409
        assert HabitRewardLink.objects.count() == 1

    def test_a_pair_added_during_the_read_is_a_duplicate(
        self, auth_client, account, titled, monkeypatch  # noqa: F811
    ):
        read = views.habitica.fetch_pairable_items

        def read_while_another_request_pairs(habitica_account):
            pair(account)
            return read(habitica_account)

        monkeypatch.setattr(
            views.habitica, "fetch_pairable_items", read_while_another_request_pairs
        )
        assert post(auth_client, LINKS, task_id=DAILY, habit_id=9).status_code == 409
        assert titled.reads > 0
        assert HabitRewardLink.objects.count() == 1

    def test_refused_pairs_do_not_use_the_read_limit(
        self, auth_client, account, titled, monkeypatch  # noqa: F811
    ):
        monkeypatch.setattr(views, "READS_PER_HOUR", 0)
        pair(account)
        assert post(auth_client, LINKS, task_id=DAILY, habit_id=9).status_code == 409
        assert post(auth_client, LINKS, task_id=HABIT, habit_id=7).status_code == 409
        # A new pair needs the read, so the limit applies to it.
        assert post(auth_client, LINKS, task_id=HABIT, habit_id=8).status_code == 429
        monkeypatch.setattr(views, "MAX_LINKS_PER_USER", 1)
        assert post(auth_client, LINKS, task_id=HABIT, habit_id=8).status_code == 409
        assert titled.reads == 0

    def test_number_of_pairs_is_limited(self, auth_client, account, titled):  # noqa: F811
        HabitRewardLink.objects.bulk_create(
            HabitRewardLink(
                user=account.user,
                habitica_user_id="habitica-user",
                task_id=f"task-{n}",
                task_type="daily",
                habit_id=1000 + n,
                active_since=timezone.now(),
            )
            for n in range(views.MAX_LINKS_PER_USER)
        )
        response = post(auth_client, LINKS, task_id=DAILY, habit_id=7)
        assert response.status_code == 409
        assert "at most 100 pairs" in response.json()["errors"]["detail"]
        assert HabitRewardLink.objects.count() == views.MAX_LINKS_PER_USER

    def test_resume_starts_from_now(self, auth_client, account, world):  # noqa: F811
        link = pair(account, pause_reason="missing", habitica_user_id="old")
        world.at(23, "08:00")
        body = auth_client.post(f"{LINKS}{link.pk}/resume/").json()
        assert body["links"][0]["pause_reason"] is None
        link.refresh_from_db()
        assert (link.active_since, link.habitica_user_id) == (timezone.now(), "habitica-user")

    def test_resume_leaves_an_active_pair_alone(self, auth_client, account, world):  # noqa: F811
        link = pair(account)
        since = link.active_since
        HabiticaAccount.objects.all().delete()
        world.at(23, "08:00")
        assert auth_client.post(f"{LINKS}{link.pk}/resume/").status_code == 200
        link.refresh_from_db()
        assert link.active_since == since

    def test_resume_of_a_paused_pair_needs_habitica(self, auth_client, account):  # noqa: F811
        link = pair(account, pause_reason="missing")
        HabiticaAccount.objects.all().delete()
        assert auth_client.post(f"{LINKS}{link.pk}/resume/").status_code == 409
        link.refresh_from_db()
        assert link.pause_reason == "missing"

    def test_resume_is_refused_while_disabled(self, auth_client, account, settings):  # noqa: F811
        link = pair(account, pause_reason="missing")
        settings.HABIT_REWARD_ENCRYPTION_KEY = ""
        assert auth_client.post(f"{LINKS}{link.pk}/resume/").status_code == 503
        link.refresh_from_db()
        assert link.pause_reason == "missing"

    def test_remove(self, auth_client, account):  # noqa: F811
        link = pair(account)
        assert auth_client.delete(f"{LINKS}{link.pk}/").json()["links"] == []

    def test_another_users_pair_is_out_of_reach(self, client, account, django_user_model):  # noqa: F811
        link = pair(account, pause_reason="missing")
        client.force_login(django_user_model.objects.create_user("other"))
        assert client.post(f"{LINKS}{link.pk}/resume/").status_code == 404
        client.delete(f"{LINKS}{link.pk}/")
        link.refresh_from_db()
        assert link.pause_reason == "missing"


class TestNewDay:
    @pytest.fixture
    def flag(self, auth_client, account, monkeypatch):  # noqa: F811
        monkeypatch.setattr("habitica_sync.service.fetch_tasks_for_date", lambda *a, **k: [])
        return lambda day: auth_client.get(f"/api/habitica/tasks/2026-12-{day}/").json()[
            "new_day_due"
        ]

    def test_due_from_midnight_until_habitica_is_opened(self, flag, account, world):  # noqa: F811
        from habit_reward_sync import sync

        pair(account)
        world.at(21, "08:00")
        world.turn_over()
        world.at(21, "23:55")
        sync.sync_account(account.pk)
        assert flag(21) is False
        world.at(22, "00:05")
        assert flag(22) is True
        assert flag(21) is False
        world.turn_over()
        world.at(22, "00:06")
        sync.sync_account(account.pk)
        assert flag(22) is False

    def test_old_knowledge_and_missing_pairs_say_nothing(self, flag, account, world):  # noqa: F811
        world.at(22, "08:00")
        HabitRewardAccount.objects.update(
            habitica_day=datetime.date(2026, 12, 21),
            habitica_day_start=0,
            last_checked_at=timezone.now(),
        )
        assert flag(22) is False
        pair(account)
        assert flag(22) is True
        world.at(22, "08:21")
        assert flag(22) is False

    def test_runs_without_a_pair_do_not_keep_an_old_day(self, flag, account, world):  # noqa: F811
        from habit_reward_sync import sync

        HabitRewardAccount.objects.update(habitica_day=datetime.date(2026, 12, 20))
        world.at(22, "08:00")
        sync.sync_account(account.pk)
        pair(account)
        assert flag(22) is False

    def test_day_start_delays_the_new_day(self, flag, account, world):  # noqa: F811
        pair(account)
        world.at(22, "02:00")
        HabitRewardAccount.objects.update(
            habitica_day=datetime.date(2026, 12, 21),
            habitica_day_start=3,
            last_checked_at=timezone.now(),
        )
        assert flag(22) is False
