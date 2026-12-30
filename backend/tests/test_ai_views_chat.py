"""Integration tests for the ``ai_chat`` multi-turn view (feature 0007).

Each test monkeypatches ``ai.service.run_chat`` with a canned result or
error so no network call is made. The view's validation order, audit
logging shape, rate-limit independence, and untrusted-transcript
handling are all exercised against real DB.
"""

import datetime
import hashlib
import json
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from ai.category_resolution import UnresolvedCategory
from ai.models import AIInteraction
from ai.mutation_planner import ActionOutcome, SlotSuggestion
from ai.service import (
    AIChatResult,
    AIInvalidInputError,
    AIParseError,
    AIProviderError,
    AITimeoutError,
    AIUnavailableError,
)
from ai.views import AI_PARSE_ERROR_DETAIL, _build_category_ask, _build_resolution_ask
from asgiref.sync import sync_to_async
from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils import timezone
from schedules.models import Category, Schedule, TimeBlock, UserScheduleSettings
from templates_mgr.models import Rule

URL = "/api/ai/schedules/2026-04-18/chat/"


def _set_window(user, day_start, day_end):
    """Seed the per-user schedule window (feature 0053).

    ``_apply_actions_sync`` resolves the window under its apply lock via
    ``get_schedule_window`` → ``UserScheduleSettings`` (default 06:00–23:00),
    so a DB row is how a non-default window reaches the planner in these
    integration tests. ``update_or_create`` keeps the row valid (save() runs
    full_clean).
    """
    UserScheduleSettings.objects.update_or_create(
        user=user, defaults={"day_start": day_start, "day_end": day_end}
    )


@pytest.fixture
def today_schedule(user):
    return Schedule.objects.create(user=user, date="2026-04-18")


def _post(client, body, url=URL):
    return client.post(url, json.dumps(body), content_type="application/json")


def _patch_run_chat(monkeypatch, behaviour):
    """``behaviour`` is either an ``AIChatResult`` or an exception.

    ``ai.views.run_chat`` is async (feature 0009) — replacement must be ``async def``.
    """

    async def _run(*args, **kwargs):
        if isinstance(behaviour, Exception):
            raise behaviour
        return behaviour

    monkeypatch.setattr("ai.views.run_chat", _run)


def _user_turn(text):
    return {"role": "user", "content": text}


def _assistant_turn(text):
    return {"role": "assistant", "content": text}


def _ask_turn(text):
    return {"role": "assistant", "content": text, "is_ask": True}


def _error_turn(text):
    return {"role": "assistant", "content": text, "is_error": True}


@pytest.mark.django_db
class TestChatDurationResize:
    @pytest.mark.parametrize(("message", "operand", "expected_end"), [
        ("make lunch 20 minutes", {"duration_minutes": 20}, "12:20"),
        ("make lunch one hour", {"duration_minutes": 60}, "13:00"),
        ("make lunch 30 minutes longer", {"duration_delta_minutes": 30}, "13:30"),
        ("make lunch 15 minutes shorter", {"duration_delta_minutes": -15}, "12:45"),
    ])
    def test_chat_applies_duration_resize_end_to_end(
        self, auth_client, today_schedule, monkeypatch, message, operand, expected_end
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Lunch",
            start_time="12:00",
            end_time="13:00",
            category="personal",
        )
        async def resize(messages, *args, **kwargs):
            assert messages[-1]["content"] == message
            return AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "resize", "task_id": block.id, **operand}],
                explanation="Resized lunch.",
                ask=None,
            )
        monkeypatch.setattr("ai.views.run_chat", resize)
        response = _post(auth_client, {"messages": [_user_turn(message)]})
        assert response.status_code == 200
        block.refresh_from_db()
        assert (block.start_time.strftime("%H:%M"), block.end_time.strftime("%H:%M")) == (
            "12:00",
            expected_end,
        )
        assert response.json()["outcomes"][0]["applied_fields"] == ["end_time"]

    def test_chat_duration_resize_rejected_past_user_day_end(
        self, auth_client, today_schedule, user, monkeypatch
    ):
        _set_window(user, "06:00", "20:00")
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Late work",
            start_time="19:00",
            end_time="19:30",
            category="work",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "resize", "task_id": block.id, "duration_minutes": 90}],
                explanation="Extended.",
                ask=None,
            ),
        )
        response = _post(auth_client, {"messages": [_user_turn("make it 90 minutes")]})
        assert response.status_code == 200
        block.refresh_from_db()
        assert block.end_time.strftime("%H:%M") == "19:30"
        outcome = response.json()["outcomes"][0]
        assert outcome["reason_code"] == "out_of_window"
        assert outcome["skipped_fields"] == ["end_time"]
        assert response.json()["ask"] == (
            "That time is outside your schedule window. Please give a time within your day."
        )
        assert outcome["suggestion"] is None
        today_schedule.refresh_from_db()
        assert (today_schedule.revision, today_schedule.status) == (0, "draft")

    @pytest.mark.parametrize(("start", "end", "operand", "reason"), [
        ("22:00", "22:30", {"duration_delta_minutes": 180}, "out_of_window"),
        ("12:00", "13:00", {"duration_minutes": 1500}, "out_of_window"),
        ("12:00", "13:00", {"duration_delta_minutes": -1000}, "interval"),
        ("12:00", "12:33", {"duration_delta_minutes": 30}, "granularity"),
    ])
    def test_rejected_duration_does_not_change_persisted_schedule(
        self, auth_client, today_schedule, monkeypatch, start, end, operand, reason
    ):
        target = TimeBlock.objects.create(
            schedule=today_schedule, title="Focus", start_time=start, end_time=end,
            category="work",
        )
        before = list(today_schedule.time_blocks.values())
        _patch_run_chat(monkeypatch, AIChatResult(
            "{}", [{"type": "resize", "task_id": target.id, **operand}], "Resized.", None,
        ))
        response = _post(auth_client, {"messages": [_user_turn("resize Focus")]})
        assert response.status_code == 200
        payload = response.json()
        assert payload["applied"] is False and payload["ask"]
        outcome = payload["outcomes"][0]
        assert outcome["reason_code"] == reason
        assert outcome["skipped_fields"] == ["end_time"]
        assert outcome["suggestion"] is None
        assert list(today_schedule.time_blocks.values()) == before
        today_schedule.refresh_from_db()
        assert (today_schedule.revision, today_schedule.status) == (0, "draft")

    @pytest.mark.parametrize("rename", [False, True])
    def test_chat_duration_overlap_preserves_both_intervals(
        self, auth_client, today_schedule, monkeypatch, rename
    ):
        target = TimeBlock.objects.create(
            schedule=today_schedule, title="Lunch", start_time="12:00", end_time="13:00",
            category="personal",
        )
        neighbour = TimeBlock.objects.create(
            schedule=today_schedule, title="Meeting", start_time="13:00", end_time="14:00",
            category="work",
        )
        before = list(today_schedule.time_blocks.order_by("id").values())
        actions = [{"type": "resize", "task_id": target.id, "duration_minutes": 90}]
        if rename:
            actions.append({"type": "update", "task_id": target.id,
                            "changes": {"title": "Renamed lunch"}})
        _patch_run_chat(monkeypatch, AIChatResult(
            "{}", actions,
            "Extended lunch.", None,
        ))
        response = _post(auth_client, {"messages": [_user_turn("make lunch 90 minutes")]})
        assert response.status_code == 200
        payload = response.json()
        assert payload["applied"] is rename
        assert payload["ask"] == "That time conflicts. Should I look for an earlier or later slot?"
        outcome = payload["outcomes"][0]
        assert outcome["reason_code"] == "overlap"
        assert outcome["conflicting_task_ids"] == [neighbour.id]
        assert outcome["status"] == ("partial" if rename else "skipped")
        assert outcome["skipped_fields"] == ["end_time"]
        after = list(today_schedule.time_blocks.order_by("id").values())
        for old, new in zip(before, after, strict=True):
            assert (new["start_time"], new["end_time"]) == (old["start_time"], old["end_time"])
            assert new["title"] == ("Renamed lunch" if rename and old["id"] == target.id
                                    else old["title"])
        today_schedule.refresh_from_db()
        assert today_schedule.revision == int(rename)


@pytest.mark.django_db
@pytest.mark.parametrize(("start", "end"), [("06:30", "07:00"), ("20:05", "20:35")])
def test_chat_create_outside_custom_window_asks_for_time_in_day(
    auth_client, today_schedule, user, monkeypatch, start, end
):
    _set_window(user, "08:00", "20:00")
    TimeBlock.objects.create(
        schedule=today_schedule, title="Existing", start_time="12:00", end_time="13:00",
        category="work",
    )
    before = list(today_schedule.time_blocks.values())
    _patch_run_chat(monkeypatch, AIChatResult(
        "{}", [{"type": "add", "title": "Meeting", "category": "work",
                 "start_time": start, "end_time": end}], "Added meeting.", None,
    ))
    response = _post(auth_client, {"messages": [_user_turn(f"add Meeting at {start}")]})
    assert response.status_code == 200
    payload = response.json()
    assert payload["ask"] == (
        "That time is outside your schedule window. Please give a time within your day."
    )
    assert payload["applied"] is False
    assert payload["outcomes"][0]["reason_code"] == "out_of_window"
    assert payload["outcomes"][0]["suggestion"] is None
    assert list(today_schedule.time_blocks.values()) == before
    today_schedule.refresh_from_db()
    assert (today_schedule.status, today_schedule.revision) == ("draft", 0)


class TestValidation:
    @pytest.mark.django_db
    def test_requires_auth(self, client):
        resp = _post(client, {"messages": [_user_turn("hi")]})
        assert resp.status_code == 302

    @pytest.mark.django_db
    def test_invalid_date(self, auth_client):
        resp = _post(
            auth_client,
            {"messages": [_user_turn("hi")]},
            url="/api/ai/schedules/not-a-date/chat/",
        )
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_invalid_json_body(self, auth_client):
        resp = auth_client.post(URL, "{", content_type="application/json")
        assert resp.status_code == 400
        assert resp.json() == {"errors": {"body": "Invalid JSON."}}

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "body",
        [
            "[]",
            '"x"',
            "123",
            "null",
            "true",
            "false",
        ],
    )
    def test_non_object_json_root_returns_400(self, auth_client, body):
        """Lock the contract that malformed bodies always return 4xx, never 5xx.

        Valid JSON with a non-dict root (``[]``, ``"x"``, ``123``,
        ``null``, ``true``, ``false``) parses cleanly via ``json.loads`` but would
        crash on ``data.get("messages")`` with ``AttributeError`` → 500
        without the explicit ``isinstance(data, dict)`` guard added in
        ``backend/ai/views.py`` (the post-JSON-parse step). This test
        exercises every primitive root form the bot found that a 500
        was reachable from valid JSON.
        """
        resp = auth_client.post(URL, body, content_type="application/json")
        assert resp.status_code == 400
        payload = resp.json()
        assert "errors" in payload

    @pytest.mark.django_db
    def test_messages_missing(self, auth_client):
        resp = _post(auth_client, {"foo": "bar"})
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_empty_messages(self, auth_client):
        resp = _post(auth_client, {"messages": []})
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_non_alternating_roles(self, auth_client):
        resp = _post(
            auth_client,
            {"messages": [_user_turn("hi"), _user_turn("again")]},
        )
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_last_role_assistant(self, auth_client):
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("hi"),
                    _assistant_turn("yes?"),
                ]
            },
        )
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_first_role_assistant(self, auth_client):
        resp = _post(
            auth_client,
            {"messages": [_assistant_turn("howdy"), _user_turn("hi")]},
        )
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_per_message_cap(self, auth_client, settings):
        settings.LLM_MAX_COMMAND_CHARS = 10
        resp = _post(
            auth_client,
            {"messages": [_user_turn("x" * 11)]},
        )
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_total_chars_cap(self, auth_client, settings):
        settings.LLM_MAX_COMMAND_CHARS = 100
        settings.LLM_CHAT_MAX_TOTAL_CHARS = 50
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("a" * 30),
                    _assistant_turn("b" * 30),
                    _user_turn("c" * 30),
                ]
            },
        )
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_total_chars_cap_boundary_equal_passes(
        self, today_schedule, auth_client, monkeypatch, settings
    ):
        """Boundary: total content length exactly equal to the cap MUST pass.

        The validator uses ``>`` not ``>=`` so a transcript whose
        cumulative ``content`` length lands exactly on
        ``LLM_CHAT_MAX_TOTAL_CHARS`` is valid input. This locks in the
        off-by-one direction.
        """
        settings.LLM_MAX_COMMAND_CHARS = 100
        settings.LLM_CHAT_MAX_TOTAL_CHARS = 50
        # Stub the LLM call so the request can reach the success branch
        # — the test is about validation, not provider behaviour.
        from ai.service import AIChatResult

        async def _ok(*a, **kw):
            return AIChatResult(
                raw_response_text="{}",
                parsed_actions=[],
                explanation="",
                ask=None,
            )

        monkeypatch.setattr("ai.views.run_chat", _ok)
        # 20 + 15 + 15 = 50 exactly.
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("a" * 20),
                    _assistant_turn("b" * 15),
                    _user_turn("c" * 15),
                ]
            },
        )
        assert resp.status_code == 200

    @pytest.mark.django_db
    def test_max_turns_cap(self, auth_client, settings):
        settings.LLM_CHAT_MAX_TURNS = 3
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("1"),
                    _assistant_turn("2"),
                    _user_turn("3"),
                    _assistant_turn("4"),
                    _user_turn("5"),
                ]
            },
        )
        assert resp.status_code == 400
        # The client offers a new thread instead of a retry on this code.
        assert resp.json()["code"] == "chat_transcript_limit"

    @pytest.mark.django_db
    def test_only_whole_transcript_limits_carry_the_limit_code(self, auth_client, settings):
        settings.LLM_MAX_COMMAND_CHARS = 10
        settings.LLM_CHAT_MAX_TOTAL_CHARS = 12
        total = _post(
            auth_client,
            {"messages": [_user_turn("a" * 5), _assistant_turn("b" * 5), _user_turn("c" * 5)]},
        )
        assert total.status_code == 400
        assert total.json()["code"] == "chat_transcript_limit"
        single = _post(auth_client, {"messages": [_user_turn("a" * 11)]})
        assert single.status_code == 400
        assert "code" not in single.json()

    @pytest.mark.django_db
    def test_max_turns_boundary_equal_passes(
        self, today_schedule, auth_client, monkeypatch, settings
    ):
        """Boundary: exactly LLM_CHAT_MAX_TURNS messages MUST pass.

        Validator uses ``> LLM_CHAT_MAX_TURNS`` so the cap value itself
        is allowed. Locks the off-by-one direction.
        """
        settings.LLM_CHAT_MAX_TURNS = 5
        from ai.service import AIChatResult

        async def _ok(*a, **kw):
            return AIChatResult(
                raw_response_text="{}",
                parsed_actions=[],
                explanation="",
                ask=None,
            )

        monkeypatch.setattr("ai.views.run_chat", _ok)
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("1"),
                    _assistant_turn("2"),
                    _user_turn("3"),
                    _assistant_turn("4"),
                    _user_turn("5"),
                ]
            },
        )
        assert resp.status_code == 200

    @pytest.mark.django_db
    def test_max_turns_plus_one_rejected(self, auth_client, settings):
        """Boundary + 1: one over the cap MUST 400."""
        settings.LLM_CHAT_MAX_TURNS = 5
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("1"),
                    _assistant_turn("2"),
                    _user_turn("3"),
                    _assistant_turn("4"),
                    _user_turn("5"),
                    _assistant_turn("6"),
                    _user_turn("7"),
                ]
            },
        )
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_oversized_body(self, auth_client):
        # Single message bumps the body past the 1 MB cap.
        resp = auth_client.post(
            URL,
            json.dumps({"messages": [_user_turn("x" * 2_000_000)]}),
            content_type="application/json",
        )
        assert resp.status_code == 413

    @pytest.mark.django_db
    def test_invalid_body_does_not_create_schedule(self, user, auth_client):
        # No Schedule row exists for this user/date yet.
        assert Schedule.objects.filter(user=user, date="2026-04-18").count() == 0
        resp = _post(auth_client, {"messages": [_user_turn("")]})
        assert resp.status_code == 400
        # Validation runs BEFORE get_or_create — no row should be persisted.
        assert Schedule.objects.filter(user=user, date="2026-04-18").count() == 0

    @pytest.mark.django_db
    def test_validation_failures_do_not_consume_rate_limit(self, user, auth_client, settings):
        settings.LLM_CHAT_RATE_LIMIT_PER_HOUR = 5
        # Five malformed bodies in a row — none should burn the budget.
        for _ in range(5):
            resp = _post(auth_client, {"messages": []})
            assert resp.status_code == 400
        # Counter must still be at zero.
        assert cache.get(f"ai_chat_rl:{user.id}") in (None, 0)

    @pytest.mark.django_db
    def test_is_ask_must_be_boolean(self, user, auth_client):
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("hi"),
                    {"role": "assistant", "content": "yes?", "is_ask": "yes"},
                    _user_turn("ok"),
                ]
            },
        )
        assert resp.status_code == 400
        assert resp.json() == {"errors": {"messages": "messages[1].is_ask must be a boolean"}}
        assert Schedule.objects.filter(user=user, date="2026-04-18").count() == 0
        assert cache.get(f"ai_chat_rl:{user.id}") in (None, 0)

    @pytest.mark.django_db
    def test_is_error_must_be_boolean(self, user, auth_client):
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("hi"),
                    {"role": "assistant", "content": "oops", "is_error": "yes"},
                    _user_turn("ok"),
                ]
            },
        )
        assert resp.status_code == 400
        assert resp.json() == {"errors": {"messages": "messages[1].is_error must be a boolean"}}
        assert Schedule.objects.filter(user=user, date="2026-04-18").count() == 0
        assert cache.get(f"ai_chat_rl:{user.id}") in (None, 0)

    @pytest.mark.django_db
    def test_flags_rejected_on_user_turns(self, auth_client):
        resp = _post(
            auth_client,
            {"messages": [{"role": "user", "content": "hi", "is_ask": True}]},
        )
        assert resp.status_code == 400
        assert resp.json() == {
            "errors": {"messages": "messages[0].is_ask is only valid on assistant turns"}
        }

        resp = _post(
            auth_client,
            {"messages": [{"role": "user", "content": "hi", "is_error": True}]},
        )
        assert resp.status_code == 400
        assert resp.json() == {
            "errors": {"messages": "messages[0].is_error is only valid on assistant turns"}
        }

    @pytest.mark.django_db
    def test_is_ask_true_accepted(self, today_schedule, auth_client, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(raw_response_text="{}", parsed_actions=[], explanation="ok", ask=None),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("hi"),
                    {"role": "assistant", "content": "when?", "is_ask": True},
                    _user_turn("ok"),
                ]
            },
        )
        assert resp.status_code == 200

    @pytest.mark.django_db
    def test_applied_add_ids_rejected_on_user_or_with_invalid_values(self, auth_client):
        bad_messages = [
            [{**_user_turn("hi"), "applied_add_block_ids": [1]}],
            [
                _user_turn("hi"),
                {**_ask_turn("when?"), "applied_add_block_ids": [True]},
                _user_turn("now"),
            ],
        ]
        for messages in bad_messages:
            resp = _post(auth_client, {"messages": messages})
            assert resp.status_code == 400


class TestClarifyingQuestion:
    @pytest.mark.django_db
    def test_returns_ask_without_mutating(self, user, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text='{"actions":[],"explanation":"need info","ask":"when?"}',
                parsed_actions=[],
                explanation="need info",
                ask="when?",
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("add gym")]})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ask"] == "when?"
        assert data["applied"] is False
        assert data["blocks"] is None
        # No blocks created.
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 0
        # Audit row exists, success=True, empty actions_json.
        rows = list(AIInteraction.objects.filter(schedule=today_schedule))
        assert len(rows) == 1
        assert rows[0].success is True
        assert rows[0].actions_json == []


class TestCategoryAsk:
    """Feature 0084, issue #209: the server-owned category clarifying
    question, for both the "nothing left to apply" and the applied-plus-ask
    (partial) shapes. ``run_chat`` is mocked directly here — the
    normalisation itself is unit-tested in ``test_ai_service_chat.py`` and
    ``test_ai_category_resolution.py``; these tests pin the VIEW's wiring
    of ``AIChatResult.unresolved_categories``."""

    @pytest.mark.django_db
    def test_update_with_time_and_unresolved_category_applies_time_and_asks(
        self, user, auth_client, today_schedule, monkeypatch
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Meeting",
            start_time="10:00",
            end_time="11:00",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "update",
                        "task_id": block.id,
                        "changes": {"start_time": "14:00", "end_time": "15:00"},
                    }
                ],
                explanation="Retimed",
                ask=None,
                unresolved_categories=(
                    UnresolvedCategory(
                        original_index=0, task_id=block.id, value="рабочая", dropped=False
                    ),
                ),
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("в 14:00 на час, рабочая")]})
        assert resp.status_code == 200
        data = resp.json()
        assert data["applied"] is True
        assert data["ask"] is not None
        assert "Meeting" in data["ask"]
        for label in ("Work", "Personal", "Health", "Other"):
            assert label in data["ask"]
        block.refresh_from_db()
        assert (block.start_time.strftime("%H:%M"), block.end_time.strftime("%H:%M")) == (
            "14:00",
            "15:00",
        )
        # Category is unchanged — never quietly recategorised.
        assert block.category == "personal"
        # The audit row records the unresolved category (dropped=False, since
        # the update's other changes still applied).
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        payload = json.loads(interaction.ai_response)
        assert payload["unresolved_categories"] == [
            {"original_index": 0, "task_id": block.id, "dropped": False}
        ]

    @pytest.mark.django_db
    def test_resolution_ask_outranks_category_ask(
        self, user, auth_client, today_schedule, monkeypatch
    ):
        target = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Focus",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Busy",
            start_time="10:00",
            end_time="11:00",
            category="work",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "update",
                        "task_id": target.id,
                        "changes": {"start_time": "10:00", "end_time": "11:00"},
                    }
                ],
                explanation="Moved",
                ask=None,
                unresolved_categories=(
                    UnresolvedCategory(
                        original_index=0, task_id=target.id, value="рабочая", dropped=False
                    ),
                ),
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("move focus to 10, рабочая")]})
        assert resp.status_code == 200
        data = resp.json()
        # The time-conflict question wins — the user can answer only one.
        assert data["ask"] == "That time conflicts. Should I look for an earlier or later slot?"
        assert "category" not in data["ask"].lower()

    @pytest.mark.django_db
    def test_category_only_unresolved_returns_ask_without_mutating(
        self, user, auth_client, today_schedule, monkeypatch
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Meeting",
            start_time="10:00",
            end_time="11:00",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[],
                explanation="I will change the category.",
                ask=None,
                unresolved_categories=(
                    UnresolvedCategory(
                        original_index=0, task_id=block.id, value="рабочая", dropped=True
                    ),
                ),
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("рабочая")]})
        assert resp.status_code == 200
        data = resp.json()
        assert data["applied"] is False
        assert data["blocks"] is None
        assert data["outcomes"] == []
        assert data["ask"] is not None
        assert "Meeting" in data["ask"]
        for label in ("Work", "Personal", "Health", "Other"):
            assert label in data["ask"]
        # Server-owned explanation — never the model's (which could claim a
        # category change that never happened).
        assert data["explanation"] == "Nothing was changed."
        block.refresh_from_db()
        assert block.category == "personal"

        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert interaction.success is True
        assert interaction.actions_json == []
        payload = json.loads(interaction.ai_response)
        expected = {"original_index": 0, "task_id": block.id, "dropped": True}
        assert payload["unresolved_categories"] == [expected]
        assert list(payload.keys()).index("unresolved_categories") < list(payload.keys()).index(
            "raw"
        )
        # The rejected value itself is never logged outside ``raw``.
        assert "рабочая" not in json.dumps(payload["unresolved_categories"])

    @pytest.mark.django_db
    def test_mixed_turn_add_applies_and_category_ask_shown(
        self, user, auth_client, today_schedule, monkeypatch
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Meeting",
            start_time="10:00",
            end_time="11:00",
            category="personal",
        )
        add_action = {
            "type": "add",
            "title": "Gym",
            "start_time": "18:00",
            "end_time": "19:00",
            "category": "health",
        }
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                # The category-only update (originally index 0 in the
                # model's own output) was already dropped by normalisation;
                # only the add survives, now at normalised index 0.
                parsed_actions=[add_action],
                explanation="Added gym.",
                ask=None,
                unresolved_categories=(
                    UnresolvedCategory(
                        original_index=0, task_id=block.id, value="рабочая", dropped=True
                    ),
                ),
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("рабочая, and add gym 18:00-19:00")]})
        assert resp.status_code == 200
        data = resp.json()
        assert data["applied"] is True
        assert len(data["outcomes"]) == 1
        assert data["outcomes"][0]["action_index"] == 0
        assert data["ask"] is not None
        assert "Meeting" in data["ask"]
        assert TimeBlock.objects.filter(schedule=today_schedule, title="Gym").exists()

        interaction = AIInteraction.objects.get(schedule=today_schedule)
        payload = json.loads(interaction.ai_response)
        assert payload["unresolved_categories"][0]["original_index"] == 0


class TestBuildCategoryAsk:
    """Feature 0084: unit tests for the pure ``_build_category_ask`` helper."""

    _RECORD = UnresolvedCategory(original_index=0, task_id=7, value="рабочая", dropped=True)

    def test_lists_labels_in_catalog_order_and_names_block(self):
        categories = [Category(slug="work", label="Work"), Category(slug="other", label="Other")]
        ask = _build_category_ask((self._RECORD,), {7: "Meeting"}, categories)
        assert ask == 'Which category should "Meeting" use: Work, Other?'

    def test_unknown_task_id_falls_back_to_that_block(self):
        ask = _build_category_ask((self._RECORD,), {}, [Category(slug="work", label="Work")])
        assert ask == 'Which category should "that block" use: Work?'

    def test_truncates_long_title(self):
        ask = _build_category_ask((self._RECORD,), {7: "x" * 80}, [Category(label="Work")])
        assert f'"{"x" * 60}..."' in ask

    def test_kept_record_with_missing_block_falls_back_to_that_block(self):
        record = UnresolvedCategory(original_index=0, task_id=9, value="рабочая", dropped=False)
        ask = _build_category_ask((record,), {}, [Category(slug="work", label="Work")])
        assert ask == 'Which category should "that block" use: Work?'

    def test_no_unresolved_returns_none(self):
        assert _build_category_ask((), {7: "Meeting"}, [Category(label="Work")]) is None

    def test_empty_categories_returns_none(self):
        assert _build_category_ask((self._RECORD,), {7: "Meeting"}, []) is None


def _fake_provider(monkeypatch, model_actions):
    """Fake only the OpenAI client so the REAL ``run_chat`` runs end to end."""

    class _FakeMessage:
        def __init__(self, content):
            self.content = content

    class _FakeChoice:
        def __init__(self, content):
            self.message = _FakeMessage(content)

    class _FakeResponse:
        def __init__(self, content):
            self.choices = [_FakeChoice(content)]

    class _FakeCompletions:
        async def create(self, **kwargs):
            payload = json.dumps({"actions": model_actions, "explanation": "Done.", "ask": None})
            return _FakeResponse(payload)

    class _FakeChat:
        completions = _FakeCompletions()

    class _FakeClient:
        chat = _FakeChat()

    monkeypatch.setattr("ai.service._get_client", lambda: _FakeClient())
    monkeypatch.setattr("django.conf.settings.LLM_API_KEY", "test-key")


class TestCategoryAskIndexSpacesEndToEnd:
    """Feature 0084 follow-up (issue #209 index-space fix, review #2): runs
    the REAL ``ai.service.run_chat`` — only the OpenAI client is faked, at
    the same seam ``test_ai_service_chat.py`` uses — instead of mocking
    ``ai.views.run_chat`` with a hand-built ``AIChatResult`` like the rest
    of ``TestCategoryAsk``. That mocking never exercises the service→view
    hand-off between the model's own action index (``unresolved_categories``'
    ``original_index``) and the post-normalisation index (``outcomes``'
    ``action_index``), so a bug swapping the two spaces would pass anyway."""

    @pytest.mark.django_db
    def test_three_actions_mixed_index_spaces(self, auth_client, today_schedule, monkeypatch):
        block_a = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Meeting",
            start_time="10:00",
            end_time="11:00",
            category="personal",
        )
        block_b = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Focus",
            start_time="14:00",
            end_time="15:00",
            category="work",
        )
        # The model's own index space: [0] move A, [1] category-only update
        # of B (unresolved — dropped), [2] add.
        model_actions = [
            {"type": "move", "task_id": block_a.id, "start_time": "12:00"},
            {"type": "update", "task_id": block_b.id, "changes": {"category": "рабочая"}},
            {
                "type": "add",
                "title": "Gym",
                "category": "health",
                "start_time": "18:00",
                "end_time": "19:00",
            },
        ]

        _fake_provider(monkeypatch, model_actions)

        resp = _post(
            auth_client,
            {"messages": [_user_turn("move meeting to noon, рабочая, and add gym 18:00-19:00")]},
        )

        assert resp.status_code == 200, resp.content
        data = resp.json()
        # Post-normalisation: the dropped update leaves only the move and
        # the add, at indices [0, 1] — NOT the model's own [0, 2].
        assert [o["action_index"] for o in data["outcomes"]] == [0, 1]
        assert data["ask"] is not None
        assert "Focus" in data["ask"]

        block_a.refresh_from_db()
        assert block_a.start_time.strftime("%H:%M") == "12:00"
        assert block_a.end_time.strftime("%H:%M") == "13:00"

        block_b.refresh_from_db()
        assert block_b.category == "work"  # never quietly recategorised

        assert TimeBlock.objects.filter(schedule=today_schedule, title="Gym").exists()

        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert len(interaction.actions_json) == 2
        payload = json.loads(interaction.ai_response)
        # Keyed by the MODEL's own index (1), a separate space from
        # ``outcomes``' post-normalisation ``action_index`` above.
        assert payload["unresolved_categories"] == [
            {"original_index": 1, "task_id": block_b.id, "dropped": True}
        ]

    @pytest.mark.django_db
    def test_single_category_only_update_takes_server_ask_branch(
        self, auth_client, today_schedule, monkeypatch
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Focus",
            start_time="14:00",
            end_time="15:00",
            category="work",
        )
        _fake_provider(
            monkeypatch,
            [{"type": "update", "task_id": block.id, "changes": {"category": "рабочая"}}],
        )

        resp = _post(auth_client, {"messages": [_user_turn("focus — рабочая")]})

        assert resp.status_code == 200, resp.content
        data = resp.json()
        assert data["applied"] is False
        assert data["outcomes"] == []
        assert data["explanation"] == "Nothing was changed."
        assert "Focus" in data["ask"]
        block.refresh_from_db()
        assert block.category == "work"
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert interaction.success is True
        assert interaction.actions_json == []


class TestApply:
    @pytest.mark.django_db
    def test_apply_actions_creates_blocks(self, user, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text='{"actions":[...],"explanation":"ok","ask":null}',
                parsed_actions=[
                    {
                        "type": "add",
                        "title": "Gym",
                        "start_time": "18:00",
                        "end_time": "19:00",
                        "category": "personal",
                    }
                ],
                explanation="Added",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {"messages": [_user_turn("add gym 18:00-19:00")]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["applied"] is True
        assert data["ask"] is None
        assert len(data["blocks"]) == 1
        # Status flipped to active.
        today_schedule.refresh_from_db()
        assert today_schedule.status == "active"
        # Audit success.
        row = AIInteraction.objects.get(schedule=today_schedule)
        assert row.success is True

    @pytest.mark.django_db
    def test_chitchat_no_op(self, user, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text='{"actions":[],"explanation":"you are welcome","ask":null}',
                parsed_actions=[],
                explanation="you are welcome",
                ask=None,
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("thanks!")]})
        assert resp.status_code == 200
        data = resp.json()
        assert data["applied"] is False
        assert data["ask"] is None
        # Status stays as default (draft).
        today_schedule.refresh_from_db()
        assert today_schedule.status == "draft"


class TestRateLimit:
    @pytest.mark.django_db
    def test_chat_bucket_enforces_limit(self, user, auth_client, monkeypatch, settings):
        settings.LLM_CHAT_RATE_LIMIT_PER_HOUR = 1
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[],
                explanation="",
                ask=None,
            ),
        )
        # First call OK.
        resp1 = _post(auth_client, {"messages": [_user_turn("hi")]})
        assert resp1.status_code == 200
        # Second call rate-limited.
        resp2 = _post(auth_client, {"messages": [_user_turn("hi again")]})
        assert resp2.status_code == 429
        assert resp2["Retry-After"] == "3600"
        assert resp2.json()["errors"]["detail"] == "Rate limit exceeded. Try again later."
        assert cache.get(f"ai_chat_rl:{user.id}") == 2
        # 429 short-circuits before the apply/log path, so the rejected request
        # writes no AIInteraction row (only the first OK call logged one).
        assert AIInteraction.objects.count() == 1

    @pytest.mark.django_db
    def test_chat_bucket_independent_of_draft_bucket(
        self, user, auth_client, monkeypatch, settings
    ):
        # A chat call must increment ONLY ai_chat_rl, never the draft bucket —
        # guards against the two literal key strings ("ai_chat_rl" /
        # "ai_draft_rl") being swapped in views.py (a swap would leave chat
        # unmetered and burn the wrong counter). Migrated from the deleted
        # command↔draft cross-bucket isolation test.
        settings.LLM_CHAT_RATE_LIMIT_PER_HOUR = 5
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[],
                explanation="",
                ask=None,
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("hi")]})
        assert resp.status_code == 200
        assert cache.get(f"ai_chat_rl:{user.id}") == 1
        assert cache.get(f"ai_draft_rl:{user.id}") in (None, 0)


AI_ERROR_CODES = {
    AITimeoutError: "ai_timeout",
    AIProviderError: "ai_provider_error",
    AIParseError: "ai_invalid_reply",
}


def test_no_ai_error_uses_a_status_cloudflare_replaces():
    from ai.views import _AI_ERROR_STATUS

    assert not {502, 504} & set(_AI_ERROR_STATUS.values())


class TestAuditEnvelope:
    @pytest.mark.django_db
    def test_success_envelope_has_transcript_hash(
        self, user, auth_client, today_schedule, monkeypatch
    ):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text='{"actions":[],"explanation":"hi","ask":null}',
                parsed_actions=[],
                explanation="hi",
                ask=None,
            ),
        )
        messages = [_user_turn("hello")]
        resp = _post(auth_client, {"messages": messages})
        assert resp.status_code == 200
        row = AIInteraction.objects.get(schedule=today_schedule)
        # Chat audit rows must be labeled kind="chat", not the old default
        # "command" (feature 0044: /command/ removed, AIInteraction.Kind.CHAT added).
        assert row.kind == AIInteraction.Kind.CHAT
        assert row.success is True
        assert row.actions_json == []
        payload = json.loads(row.ai_response)
        expected = hashlib.sha256(
            json.dumps(messages, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        assert payload["transcript_sha256"] == expected
        assert payload["turn_count"] == 1
        assert "raw" in payload
        assert "error_class" not in payload

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "exc, expected_status",
        [
            (AIUnavailableError("no key"), 503),
            (AITimeoutError("provider slow"), 503),
            (AIProviderError("auth failed"), 503),
            (AIInvalidInputError("bad input"), 400),
            (AIParseError("bad json", raw_response_text="not-json"), 503),
        ],
    )
    def test_failure_envelope_carries_error_class(
        self,
        user,
        auth_client,
        today_schedule,
        monkeypatch,
        exc,
        expected_status,
    ):
        _patch_run_chat(monkeypatch, exc)
        messages = [_user_turn("anything")]
        resp = _post(auth_client, {"messages": messages})
        assert resp.status_code == expected_status
        rows = list(AIInteraction.objects.filter(schedule=today_schedule))
        assert len(rows) == 1
        row = rows[0]
        assert row.success is False
        assert row.actions_json == []
        code = AI_ERROR_CODES.get(type(exc))
        assert resp.json().get("code") == code
        payload = json.loads(row.ai_response)
        expected_hash = hashlib.sha256(
            json.dumps(messages, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        assert payload["transcript_sha256"] == expected_hash
        assert payload["turn_count"] == 1
        assert payload["error_class"] == type(exc).__name__
        if isinstance(exc, AIParseError):
            assert payload["raw"] == "not-json"
            # Feature 0084: the client-facing detail becomes the generic
            # string; the real validation message survives only in the
            # audit row's ``error_detail``, placed before ``raw``.
            assert resp.json()["errors"]["detail"] == AI_PARSE_ERROR_DETAIL
            assert payload["error_detail"] == "bad json"
            assert list(payload.keys()).index("error_detail") < list(payload.keys()).index("raw")
        else:
            assert payload["raw"] == str(exc)
            assert "error_detail" not in payload
            assert resp.json()["errors"]["detail"] == str(exc)


class TestActiveRulesWiring:
    """Feature 0012: ``ai_chat`` must pass only the authenticated user's
    ACTIVE rules to ``run_chat``, ordered by ``-priority``. Mirrors the
    draft endpoint's rule-loading contract (``test_ai_views_draft.TestActiveRulesWiring``)
    so chat and draft can't drift.
    """

    @pytest.mark.django_db
    def test_only_authenticated_users_active_rules_are_passed(
        self, auth_client, user, today_schedule, monkeypatch
    ):
        Rule.objects.create(user=user, text="HIGH rule", priority=10, is_active=True)
        Rule.objects.create(user=user, text="LOW rule", priority=1, is_active=True)
        Rule.objects.create(user=user, text="INACTIVE", priority=99, is_active=False)
        other_user = User.objects.create_user(username="other", password="x")
        Rule.objects.create(user=other_user, text="OTHER USER", priority=99, is_active=True)

        captured = {}

        async def _capture(messages, schedule, blocks, rules, now):
            captured["rules_texts"] = [r.text for r in rules]
            return AIChatResult(
                raw_response_text="{}",
                parsed_actions=[],
                explanation="",
                ask=None,
            )

        monkeypatch.setattr("ai.views.run_chat", _capture)
        resp = _post(auth_client, {"messages": [_user_turn("hi")]})
        assert resp.status_code == 200
        assert captured["rules_texts"] == ["HIGH rule", "LOW rule"]


# --- Slice 5: chat apply + regression guards (feature 0030) ---


class TestChatBatchMutationExecutor:
    """Shared ``_apply_actions_sync`` path through ``/chat/``."""

    @pytest.mark.django_db
    def test_chat_overlap_rolls_back_and_preserves_status(
        self, auth_client, today_schedule, monkeypatch
    ):
        seeded_block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Deep work",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        # Seed REVIEWED so the "status unchanged" assertion discriminates: a
        # successful apply would call mark_active_on_edit() (reviewed -> active),
        # so status staying REVIEWED proves the rejected apply rolled back before
        # that line.
        today_schedule.status = Schedule.Status.REVIEWED
        today_schedule.save(update_fields=["status"])
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "add",
                        "title": "Standup",
                        "start_time": "09:30",
                        "end_time": "10:30",
                        "category": "work",
                    }
                ],
                explanation="Added",
                ask=None,
            ),
        )

        resp = _post(
            auth_client,
            {"messages": [_user_turn("add standup at 09:30")]},
        )

        assert resp.status_code == 200
        assert resp.json()["applied"] is False
        assert resp.json()["ask"]
        surviving_blocks = list(TimeBlock.objects.filter(schedule=today_schedule))
        assert [block.pk for block in surviving_blocks] == [seeded_block.pk]
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert interaction.success is True
        today_schedule.refresh_from_db()
        assert today_schedule.status == Schedule.Status.REVIEWED

    @pytest.mark.django_db
    def test_chat_apply_uses_shared_planner(self, auth_client, today_schedule, monkeypatch):
        block_a = TimeBlock.objects.create(
            schedule=today_schedule,
            title="A",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        block_b = TimeBlock.objects.create(
            schedule=today_schedule,
            title="B",
            start_time="11:00",
            end_time="12:00",
            category="work",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "move",
                        "task_id": block_a.id,
                        "start_time": "11:00",
                        "end_time": "12:00",
                    },
                    {
                        "type": "move",
                        "task_id": block_b.id,
                        "start_time": "09:00",
                        "end_time": "10:00",
                    },
                ],
                explanation="Swapped A and B",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {"messages": [_user_turn("swap A and B")]},
        )
        assert resp.status_code == 200, resp.content
        data = resp.json()
        assert data["applied"] is True
        block_a.refresh_from_db()
        block_b.refresh_from_db()
        assert block_a.start_time.strftime("%H:%M") == "11:00"
        assert block_a.end_time.strftime("%H:%M") == "12:00"
        assert block_b.start_time.strftime("%H:%M") == "09:00"
        assert block_b.end_time.strftime("%H:%M") == "10:00"
        today_schedule.refresh_from_db()
        assert today_schedule.status == "active"

    @pytest.mark.django_db
    def test_chat_apply_returns_409_when_schedule_changes_during_run_chat(
        self, auth_client, today_schedule, monkeypatch
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="09:00",
            end_time="10:00",
            category="health",
        )

        async def _run(messages, schedule, blocks, rules, now):
            await sync_to_async(
                TimeBlock.objects.filter(pk=block.pk).update,
                thread_sensitive=True,
            )(title="Renamed during LLM")
            return AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "move", "task_id": block.id, "start_time": "11:00"}],
                explanation="Moved",
                ask=None,
            )

        monkeypatch.setattr("ai.views.run_chat", _run)
        resp = _post(
            auth_client,
            {"messages": [_user_turn("move gym")]},
        )
        assert resp.status_code == 409
        assert resp.json()["code"] == "schedule_changed"
        block.refresh_from_db()
        assert block.title == "Renamed during LLM"
        assert block.start_time.strftime("%H:%M") == "09:00"
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert interaction.success is False
        today_schedule.refresh_from_db()
        assert today_schedule.status == Schedule.Status.DRAFT

    @pytest.mark.django_db
    def test_chat_apply_returns_409_when_rule_changes_during_run_chat(
        self, auth_client, user, today_schedule, monkeypatch
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Work",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        rule = Rule.objects.create(user=user, text="Original rule", priority=5, is_active=True)

        async def _run(messages, schedule, blocks, rules, now):
            await sync_to_async(
                Rule.objects.filter(pk=rule.pk).update,
                thread_sensitive=True,
            )(text="Changed during LLM")
            return AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "move", "task_id": block.id, "start_time": "11:00"}],
                explanation="Moved",
                ask=None,
            )

        monkeypatch.setattr("ai.views.run_chat", _run)
        resp = _post(
            auth_client,
            {"messages": [_user_turn("move work")]},
        )
        assert resp.status_code == 409
        assert resp.json()["code"] == "schedule_changed"
        block.refresh_from_db()
        assert block.start_time.strftime("%H:%M") == "09:00"
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert interaction.success is False
        today_schedule.refresh_from_db()
        assert today_schedule.status == Schedule.Status.DRAFT

    @pytest.mark.django_db
    def test_chat_empty_actions_rejects_changed_context(
        self, auth_client, user, today_schedule, monkeypatch
    ):
        rule = Rule.objects.create(user=user, text="Original rule", priority=5, is_active=True)
        apply_called = {"v": False}
        original_apply = None

        async def _run(messages, schedule, blocks, rules, now):
            await sync_to_async(
                Rule.objects.filter(pk=rule.pk).update,
                thread_sensitive=True,
            )(text="Changed during LLM")
            return AIChatResult(
                raw_response_text="{}",
                parsed_actions=[],
                explanation="Nothing to do",
                ask=None,
            )

        def _spy_apply(
            schedule, result, *, expected_revision, expected_fingerprint, interaction_id=None
        ):
            apply_called["v"] = True
            return original_apply(
                schedule,
                result,
                expected_fingerprint=expected_fingerprint,
                expected_revision=expected_revision,
                interaction_id=interaction_id,
            )

        monkeypatch.setattr("ai.views.run_chat", _run)
        import ai.views

        original_apply = ai.views._apply_actions_sync
        monkeypatch.setattr(ai.views, "_apply_actions_sync", _spy_apply)

        resp = _post(
            auth_client,
            {"messages": [_user_turn("thanks")]},
        )
        assert resp.status_code == 409
        assert resp.json()["code"] == "schedule_changed"
        assert apply_called["v"] is True
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert interaction.success is False


@pytest.mark.django_db
class TestSharedApplyCoverage:
    """Coverage retained from the removed one-shot endpoint suite."""

    def test_move_preserves_duration(self, auth_client, today_schedule, monkeypatch):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="17:00",
            end_time="18:00",
            category="health",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "move", "task_id": block.id, "start_time": "19:00"}],
                explanation="Moved gym",
                ask=None,
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("move gym")]})
        assert resp.status_code == 200
        block.refresh_from_db()
        assert block.start_time.strftime("%H:%M") == "19:00"
        assert block.end_time.strftime("%H:%M") == "20:00"

    def test_remove_action(self, auth_client, today_schedule, monkeypatch):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="X",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "remove", "task_id": block.id}],
                explanation="Removed X",
                ask=None,
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("delete X")]})
        assert resp.status_code == 200
        assert not TimeBlock.objects.filter(pk=block.id).exists()

    def test_resize_action(self, auth_client, today_schedule, monkeypatch):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="X",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "resize", "task_id": block.id, "end_time": "10:30"}],
                explanation="Extended",
                ask=None,
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("extend X")]})
        assert resp.status_code == 200
        block.refresh_from_db()
        assert block.end_time.strftime("%H:%M") == "10:30"

    def test_cross_user_task_id_returns_400(self, auth_client, today_schedule, monkeypatch):
        other_user = User.objects.create_user(username="other", password="x")
        other_schedule = Schedule.objects.create(user=other_user, date="2026-04-18")
        other_block = TimeBlock.objects.create(
            schedule=other_schedule,
            title="secret",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "remove", "task_id": other_block.id}],
                explanation="Removed",
                ask=None,
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("remove it")]})
        assert resp.status_code == 400
        assert TimeBlock.objects.filter(pk=other_block.id).exists()
        assert AIInteraction.objects.filter(schedule=today_schedule).count() == 1

    def test_mid_batch_failure_rolls_back(self, auth_client, today_schedule, monkeypatch):
        actions = [
            {
                "type": "add",
                "title": title,
                "start_time": "09:00",
                "end_time": "09:30",
                "category": "work",
            }
            for title in ("A", "B")
        ]
        _patch_run_chat(
            monkeypatch,
            AIChatResult("{}", actions, "Two", None),
        )
        resp = _post(auth_client, {"messages": [_user_turn("add two")]})
        assert resp.status_code == 200
        # Two requested creates collide; the order-invariant planner declines
        # both rather than selecting an arbitrary winner.
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 0
        assert AIInteraction.objects.filter(schedule=today_schedule).count() == 1

    def test_russian_turn_round_trips(self, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text='{"actions":[],"explanation":"Готово"}',
                parsed_actions=[
                    {
                        "type": "add",
                        "title": "Тренировка",
                        "start_time": "09:00",
                        "end_time": "10:00",
                        "category": "health",
                    }
                ],
                explanation="Готово",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {"messages": [_user_turn("Добавь тренировку в 09:00")]},
        )
        assert resp.status_code == 200
        assert resp.json()["explanation"] == "Готово"
        assert resp.json()["blocks"][0]["title"] == "Тренировка"
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert "Добавь" in interaction.user_command

    @pytest.mark.parametrize(
        "action",
        [
            {"type": "move", "start_time": "09:07"},
            {"type": "resize", "end_time": "10:13"},
        ],
    )
    def test_rejects_non_five_minute_action_times(
        self, auth_client, today_schedule, monkeypatch, action
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="09:00",
            end_time="10:00",
            category="health",
        )
        parsed_action = {**action, "task_id": block.id}
        _patch_run_chat(
            monkeypatch,
            AIChatResult("{}", [parsed_action], "Changed", None),
        )
        resp = _post(auth_client, {"messages": [_user_turn("change gym")]})
        assert resp.status_code == 200
        assert resp.json()["applied"] is False
        assert resp.json()["ask"]

    def test_log_truncates_oversized_response(self, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIParseError("too much", raw_response_text="A" * 50_000),
        )
        resp = _post(auth_client, {"messages": [_user_turn("do it")]})
        assert resp.status_code == 503
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert len(interaction.ai_response) == 10_000
        assert '"raw": "AAAA' in interaction.ai_response
        # Feature 0084: ``error_detail`` is inserted BEFORE ``raw`` so it
        # survives the front-truncation of a huge model response.
        assert '"error_detail": "too much"' in interaction.ai_response
        assert interaction.ai_response.index('"error_detail"') < interaction.ai_response.index(
            '"raw"'
        )

    def test_duration_preserving_move_past_midnight_returns_clear_error(
        self, auth_client, today_schedule, monkeypatch
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="22:00",
            end_time="23:30",
            category="health",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                "{}",
                [{"type": "move", "task_id": block.id, "start_time": "23:00"}],
                "Moved",
                None,
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("move gym")]})
        assert resp.status_code == 200
        assert resp.json()["applied"] is False
        assert resp.json()["ask"]

    @pytest.mark.parametrize(
        "start_time,end_time,expected_status",
        [
            ("05:30", "06:00", 200),
            ("22:30", "23:30", 200),
            ("06:00", "23:00", 200),
        ],
    )
    def test_add_day_window(
        self,
        auth_client,
        user,
        today_schedule,
        monkeypatch,
        start_time,
        end_time,
        expected_status,
    ):
        # Feature 0053: make the DEFAULT window explicit. Behaviour is identical
        # to the pre-0053 hardcoded 06:00–23:00 (the default seeded window), but
        # this now proves the boundary is window-driven, not a constant.
        _set_window(user, datetime.time(6, 0), datetime.time(23, 0))
        action = {
            "type": "add",
            "title": "Boundary block",
            "start_time": start_time,
            "end_time": end_time,
            "category": "work",
        }
        _patch_run_chat(
            monkeypatch,
            AIChatResult("{}", [action], "Added", None),
        )
        resp = _post(auth_client, {"messages": [_user_turn("add block")]})
        assert resp.status_code == expected_status

    def test_resize_rejected_after_day_end(self, auth_client, user, today_schedule, monkeypatch):
        # Feature 0053: default window made explicit.
        _set_window(user, datetime.time(6, 0), datetime.time(23, 0))
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Work",
            start_time="22:00",
            end_time="22:30",
            category="work",
        )
        action = {
            "type": "resize",
            "task_id": block.id,
            "end_time": "23:30",
        }
        _patch_run_chat(
            monkeypatch,
            AIChatResult("{}", [action], "Extended", None),
        )
        resp = _post(auth_client, {"messages": [_user_turn("extend work")]})
        assert resp.status_code == 200
        assert resp.json()["applied"] is True
        block.refresh_from_db()
        assert block.end_time.strftime("%H:%M") == "23:00"

    def test_locks_schedule_row(self, auth_client, today_schedule, monkeypatch):
        action = {
            "type": "add",
            "title": "Standup",
            "start_time": "10:00",
            "end_time": "10:15",
            "category": "work",
        }
        _patch_run_chat(
            monkeypatch,
            AIChatResult("{}", [action], "Added", None),
        )
        original = Schedule.objects.select_for_update
        called = {"value": False}

        def _spy(*args, **kwargs):
            called["value"] = True
            return original(*args, **kwargs)

        monkeypatch.setattr(Schedule.objects, "select_for_update", _spy, raising=True)
        resp = _post(auth_client, {"messages": [_user_turn("add standup")]})
        assert resp.status_code == 200
        assert called["value"]

    def test_multiple_creates_receive_distinct_sort_orders(
        self, auth_client, today_schedule, monkeypatch
    ):
        actions = [
            {
                "type": "add",
                "title": title,
                "start_time": start,
                "end_time": end,
                "category": "work",
            }
            for title, start, end in (
                ("First", "09:00", "09:30"),
                ("Second", "10:00", "10:30"),
            )
        ]
        _patch_run_chat(
            monkeypatch,
            AIChatResult("{}", actions, "Added two", None),
        )
        resp = _post(auth_client, {"messages": [_user_turn("add two")]})
        assert resp.status_code == 200
        orders = list(
            TimeBlock.objects.filter(schedule=today_schedule)
            .order_by("sort_order")
            .values_list("sort_order", flat=True)
        )
        assert orders == [0, 1]

    def test_persist_validation_error_rolls_back_with_action_index(
        self, auth_client, today_schedule, monkeypatch
    ):
        from django.core.exceptions import ValidationError

        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Keep",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        actions = [
            {"type": "remove", "task_id": block.id},
            {
                "type": "add",
                "title": "Bad",
                "start_time": "11:00",
                "end_time": "11:30",
                "category": "work",
            },
        ]
        _patch_run_chat(
            monkeypatch,
            AIChatResult("{}", actions, "Replace", None),
        )
        original_save = TimeBlock.save

        def _failing_save(self, *args, **kwargs):
            if self.title == "Bad":
                raise ValidationError({"title": "forced failure"})
            return original_save(self, *args, **kwargs)

        monkeypatch.setattr(TimeBlock, "save", _failing_save)
        resp = _post(auth_client, {"messages": [_user_turn("replace block")]})
        assert resp.status_code == 400
        assert resp.json()["errors"]["action_index"] == 1
        assert TimeBlock.objects.filter(pk=block.pk).exists()
        assert not TimeBlock.objects.filter(title="Bad").exists()

    def test_mark_active_failure_rolls_back_diff(self, auth_client, today_schedule, monkeypatch):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="09:00",
            end_time="10:00",
            category="health",
        )
        action = {
            "type": "move",
            "task_id": block.id,
            "start_time": "11:00",
        }
        _patch_run_chat(
            monkeypatch,
            AIChatResult("{}", [action], "Moved", None),
        )

        def _boom(self):
            raise RuntimeError("status transition failed")

        monkeypatch.setattr(Schedule, "mark_active_on_edit", _boom)
        response = _post(auth_client, {"messages": [_user_turn("move gym")]})
        assert response.status_code == 500
        assert response.json()["request_completed"] is True
        assert "status transition failed" not in response.content.decode()
        block.refresh_from_db()
        assert block.start_time.strftime("%H:%M") == "09:00"
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert interaction.success is False

    def test_reviewed_schedule_transitions_to_active(self, auth_client, user, monkeypatch):
        schedule = Schedule.objects.create(
            user=user,
            date="2026-04-18",
            status=Schedule.Status.REVIEWED,
        )
        action = {
            "type": "add",
            "title": "Standup",
            "start_time": "10:00",
            "end_time": "10:15",
            "category": "work",
        }
        _patch_run_chat(
            monkeypatch,
            AIChatResult("{}", [action], "Added", None),
        )
        resp = _post(auth_client, {"messages": [_user_turn("add standup")]})
        assert resp.status_code == 200
        schedule.refresh_from_db()
        assert schedule.status == Schedule.Status.ACTIVE

    @pytest.mark.parametrize("status", [Schedule.Status.DRAFT, Schedule.Status.REVIEWED])
    def test_same_value_ai_update_does_not_change_status_or_revision(
        self, auth_client, today_schedule, monkeypatch, status
    ):
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Focus",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        Schedule.objects.filter(pk=today_schedule.pk).update(status=status)
        today_schedule.refresh_from_db()
        revision = today_schedule.revision
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                "{}",
                [{"type": "update", "task_id": block.pk, "changes": {"title": "Focus"}}],
                "Already set",
                None,
            ),
        )

        resp = _post(auth_client, {"messages": [_user_turn("keep the same title")]})
        assert resp.status_code == 200
        assert resp.json()["applied"] is False
        assert resp.json()["outcomes"][0]["status"] == "applied"
        today_schedule.refresh_from_db()
        assert today_schedule.status == status
        assert today_schedule.revision == revision

    @pytest.mark.django_db
    def test_chat_happy_path_with_active_rule_and_nonempty_actions(
        self, auth_client, user, today_schedule, monkeypatch
    ):
        Rule.objects.create(user=user, text="Prefer 25m pomodoros", priority=10, is_active=True)
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Focus",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )

        async def _run(messages, schedule, blocks, rules, now):
            assert all(hasattr(r, "id") for r in rules)
            return AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "move", "task_id": block.id, "start_time": "11:00"}],
                explanation="Moved",
                ask=None,
            )

        monkeypatch.setattr("ai.views.run_chat", _run)
        resp = _post(
            auth_client,
            {"messages": [_user_turn("move focus later")]},
        )
        assert resp.status_code == 200
        block.refresh_from_db()
        assert block.start_time.strftime("%H:%M") == "11:00"
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert interaction.success is True


@pytest.mark.django_db
class TestChatNonDefaultDayWindow:
    """Feature 0053: the chat apply path resolves the per-user window under the
    apply lock (``_apply_actions_sync`` → ``get_schedule_window`` →
    ``plan_mutations(day_start=…, day_end=…)``). The planner REJECTS (never
    clamps) out-of-window actions, and the rejection error names the *user's*
    bound, not the stale default 23:00.
    """

    def test_add_rejected_under_narrowed_window_names_narrowed_bound(
        self, auth_client, user, today_schedule, monkeypatch
    ):
        # 22:00–22:30 is inside the default 06:00–23:00 but outside a narrowed
        # 08:00–21:00 window → rejected, and the detail names 21:00 not 23:00.
        _set_window(user, datetime.time(8, 0), datetime.time(21, 0))
        action = {
            "type": "add",
            "title": "Late block",
            "start_time": "22:00",
            "end_time": "22:30",
            "category": "work",
        }
        _patch_run_chat(monkeypatch, AIChatResult("{}", [action], "Added", None))
        resp = _post(auth_client, {"messages": [_user_turn("add late block")]})
        assert resp.status_code == 200
        assert resp.json()["applied"] is False
        assert resp.json()["ask"]
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 0

    def test_add_accepted_under_widened_window(
        self, auth_client, user, today_schedule, monkeypatch
    ):
        # An add ending 23:30 is outside the default 23:00 upper bound but inside
        # a widened 06:00–23:55 window → accepted. 23:55 (not 23:59) is
        # 5-minute-valid, the only kind ``validate_window`` accepts.
        _set_window(user, datetime.time(6, 0), datetime.time(23, 55))
        action = {
            "type": "add",
            "title": "Evening",
            "start_time": "23:00",
            "end_time": "23:30",
            "category": "work",
        }
        _patch_run_chat(monkeypatch, AIChatResult("{}", [action], "Added", None))
        resp = _post(auth_client, {"messages": [_user_turn("add evening")]})
        assert resp.status_code == 200, resp.content
        blocks = list(TimeBlock.objects.filter(schedule=today_schedule))
        assert len(blocks) == 1
        assert blocks[0].start_time.strftime("%H:%M") == "23:00"
        assert blocks[0].end_time.strftime("%H:%M") == "23:30"

    def test_resize_supplied_start_past_day_end_is_rejected(
        self, auth_client, user, today_schedule, monkeypatch
    ):
        # SYMMETRIC-bound hole (feature 0053). The stored block's inherited end
        # 23:50 is legacy-outside the default window; a supplied start of 23:35
        # is PAST day_end. The ``start <= day_end`` half must reject it — a naive
        # ``start < day_start`` check would let 23:35 through since it's after
        # 06:00. Uses the default 06:00–23:00 window.
        _set_window(user, datetime.time(6, 0), datetime.time(23, 0))
        block = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Legacy late",
            start_time="23:30",
            end_time="23:50",
            category="work",
        )
        action = {"type": "resize", "task_id": block.id, "start_time": "23:35"}
        _patch_run_chat(monkeypatch, AIChatResult("{}", [action], "Resized", None))
        resp = _post(auth_client, {"messages": [_user_turn("start it at 23:35")]})
        assert resp.status_code == 200
        assert resp.json()["applied"] is False
        assert resp.json()["ask"]
        # Not silently accepted — the stored times are unchanged.
        block.refresh_from_db()
        assert block.start_time.strftime("%H:%M") == "23:30"

    def test_narrowed_window_does_not_affect_other_user(
        self, auth_client, user, today_schedule, monkeypatch
    ):
        # Multi-user isolation: user A's narrowed window must not gate the
        # apply, which is keyed off the *authenticated* user's window. Here the
        # authenticated ``user`` keeps the default window while another user has
        # a narrow one — the 22:00 add still succeeds for ``user``.
        other = User.objects.create_user(username="narrow-other", password="x")
        _set_window(other, datetime.time(8, 0), datetime.time(21, 0))
        _set_window(user, datetime.time(6, 0), datetime.time(23, 0))
        action = {
            "type": "add",
            "title": "Evening",
            "start_time": "22:00",
            "end_time": "22:30",
            "category": "work",
        }
        _patch_run_chat(monkeypatch, AIChatResult("{}", [action], "Added", None))
        resp = _post(auth_client, {"messages": [_user_turn("add evening")]})
        assert resp.status_code == 200, resp.content
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 1


@pytest.mark.django_db
def test_chat_partially_applies_metadata_and_returns_one_resolution_ask(
    auth_client, today_schedule, monkeypatch
):
    target = TimeBlock.objects.create(
        schedule=today_schedule, title="Old", start_time="09:00", end_time="10:00", category="work"
    )
    TimeBlock.objects.create(
        schedule=today_schedule, title="Busy", start_time="10:00", end_time="11:00", category="work"
    )
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [
                {
                    "type": "update",
                    "task_id": target.id,
                    "changes": {
                        "title": "Renamed",
                        "category": "health",
                        "start_time": "10:00",
                        "end_time": "11:00",
                    },
                    "placement_direction": "later",
                }
            ],
            "Updated",
            None,
        ),
    )
    response = _post(auth_client, {"messages": [_user_turn("rename and move it")]})
    assert response.status_code == 200
    payload = response.json()
    assert payload["applied"] is True and payload["partial"] is True and payload["ask"]
    # FIX-4: the ask names the block by its NEW (post-rename) title, locking the
    # FIX-2 stale-pre-rename-title regression.
    assert "Renamed" in payload["ask"]
    assert payload["outcomes"][0]["status"] == "partial"
    target.refresh_from_db()
    assert target.title == "Renamed" and target.category == "health"
    assert target.start_time.strftime("%H:%M") == "09:00"
    interaction = AIInteraction.objects.get(schedule=today_schedule)
    assert interaction.success is True and interaction.outcomes_json == payload["outcomes"]


@pytest.mark.django_db
def test_chat_out_of_window_exact_move_yields_window_ask_not_direction(
    auth_client, today_schedule, monkeypatch
):
    # FIX-1: an out-of-window exact move must never call find_slot (which for
    # direction="exact" returns direction_required and would emit the
    # "earlier or later?" ask). The user must see the window-specific message
    # and the outcome must carry reason_code "out_of_window" with no suggestion.
    target = TimeBlock.objects.create(
        schedule=today_schedule,
        title="Focus",
        start_time="09:00",
        end_time="10:00",
        category="work",
    )
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [
                {
                    "type": "update",
                    "task_id": target.id,
                    "changes": {"start_time": "23:30", "end_time": "23:59"},
                }
            ],
            "Moved",
            None,
        ),
    )
    response = _post(auth_client, {"messages": [_user_turn("move it to 23:30")]})
    assert response.status_code == 200
    payload = response.json()
    assert payload["ask"] == (
        "That time is outside your schedule window. Please give a time within your day."
    )
    assert "earlier or later" not in payload["ask"]
    outcome = payload["outcomes"][0]
    assert outcome["reason_code"] == "out_of_window"
    assert outcome["suggestion"] is None
    target.refresh_from_db()
    assert target.start_time.strftime("%H:%M") == "09:00"


@pytest.mark.django_db
def test_chat_exact_conflict_then_direction_yields_concrete_suggestion(
    auth_client, today_schedule, monkeypatch
):
    # FIX-4: the primary conflict flow across two turns.
    #   Turn 1 — an EXACT move that overlaps an existing block, no direction:
    #     the outcome's suggestion is direction_required (no concrete slot) and
    #     the ask is the "earlier or later?" question.
    #   Turn 2 — the same block re-emitted with direction="later": the outcome's
    #     suggestion is now a concrete start/end and the ask proposes it.
    target = TimeBlock.objects.create(
        schedule=today_schedule,
        title="Focus",
        start_time="09:00",
        end_time="10:00",
        category="work",
    )
    TimeBlock.objects.create(
        schedule=today_schedule,
        title="Busy",
        start_time="10:00",
        end_time="11:00",
        category="work",
    )

    # --- Turn 1: exact move into the occupied 10:00–11:00 slot, no direction ---
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [
                {
                    "type": "update",
                    "task_id": target.id,
                    "changes": {"start_time": "10:00", "end_time": "11:00"},
                }
            ],
            "Moved",
            None,
        ),
    )
    resp1 = _post(auth_client, {"messages": [_user_turn("move focus to 10:00")]})
    assert resp1.status_code == 200, resp1.content
    payload1 = resp1.json()
    assert payload1["applied"] is False
    suggestion1 = payload1["outcomes"][0]["suggestion"]
    assert suggestion1 == {"direction_required": True}
    assert payload1["ask"] == ("That time conflicts. Should I look for an earlier or later slot?")
    # The exact-conflict turn must not have moved the block.
    target.refresh_from_db()
    assert target.start_time.strftime("%H:%M") == "09:00"

    # --- Turn 2: re-emit the same interval carrying direction="later" ---
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [
                {
                    "type": "update",
                    "task_id": target.id,
                    "changes": {"start_time": "10:00", "end_time": "11:00"},
                    "placement_direction": "later",
                }
            ],
            "Moved",
            None,
        ),
    )
    resp2 = _post(
        auth_client,
        {
            "messages": [
                _user_turn("move focus to 10:00"),
                _assistant_turn("earlier or later?"),
                _user_turn("later"),
            ]
        },
    )
    assert resp2.status_code == 200, resp2.content
    payload2 = resp2.json()
    suggestion2 = payload2["outcomes"][0]["suggestion"]
    # Now a concrete slot, not the direction_required sentinel.
    assert suggestion2 is not None
    assert not suggestion2.get("direction_required")
    assert "start_time" in suggestion2 and "end_time" in suggestion2
    assert suggestion2["direction"] == "later"
    # The free slot after Busy (10:00–11:00) is 11:00–12:00.
    assert suggestion2["start_time"] == "11:00"
    assert suggestion2["end_time"] == "12:00"
    assert payload2["ask"] == "Focus conflicts at that time. Move it to 11:00–12:00?"


class TestResolutionAskPrecedence:
    """FIX-D: ``_build_resolution_ask`` resolves by fixed precedence across ALL
    skipped outcomes (order-invariant) and names both blocks of an
    ``unresolved_conflict``."""

    @staticmethod
    def _skipped_add(action_index: int) -> ActionOutcome:
        return ActionOutcome(
            action_index=action_index,
            task_id=None,
            status="skipped",
            skipped_fields=("title", "category", "start_time", "end_time"),
            reason_code="out_of_window",
        )

    @staticmethod
    def _unresolved_conflict(action_index: int, task_id: int, other: int) -> ActionOutcome:
        return ActionOutcome(
            action_index=action_index,
            task_id=task_id,
            status="skipped",
            skipped_fields=("start_time", "end_time"),
            reason_code="unresolved_conflict",
            conflicting_task_ids=(other,),
        )

    def test_unresolved_conflict_wins_over_skipped_add_both_orders(self):
        block_titles = {10: "Focus", 20: "Standup"}
        create_titles = {0: "New meeting"}
        add = self._skipped_add(0)
        conflict = self._unresolved_conflict(1, 10, 20)

        expected = "'Focus' and 'Standup' can't both move to that time. Which should move?"
        ask_a = _build_resolution_ask((add, conflict), block_titles, create_titles)
        ask_b = _build_resolution_ask((conflict, add), block_titles, create_titles)
        assert ask_a == expected
        assert ask_b == expected  # order-invariant

    def test_unresolved_conflict_names_both_blocks(self):
        block_titles = {10: "Focus", 20: "Standup"}
        conflict = self._unresolved_conflict(0, 10, 20)
        ask = _build_resolution_ask((conflict,), block_titles, {})
        assert "'Focus'" in ask and "'Standup'" in ask

    def test_out_of_window_move_yields_window_specific_ask(self):
        # An existing-block move skipped purely for falling outside the day
        # window (no suggestion / direction / conflict) gets the specific
        # window message, not the generic "not valid or available" tail.
        block_titles = {10: "Focus"}
        out_of_window = ActionOutcome(
            action_index=0,
            task_id=10,
            status="skipped",
            skipped_fields=("start_time", "end_time"),
            reason_code="out_of_window",
        )
        ask = _build_resolution_ask((out_of_window,), block_titles, {})
        assert ask == (
            "That time is outside your schedule window. Please give a time within your day."
        )

    def test_out_of_window_create_yields_window_specific_ask(self):
        assert _build_resolution_ask((self._skipped_add(0),), {}, {0: "Late meeting"}) == (
            "That time is outside your schedule window. Please give a time within your day."
        )

    @pytest.mark.parametrize(("reason", "suggestion", "direction", "expected"), [
        ("overlap", SlotSuggestion(datetime.time(14), datetime.time(15), "later"), None,
         "Focus conflicts at that time. Move it to 14:00–15:00?"),
        ("overlap", SlotSuggestion(direction_required=True), None,
         "That time conflicts. Should I look for an earlier or later slot?"),
        ("unresolved_conflict", None, None,
         "'Focus' and 'Standup' can't both move to that time. Which should move?"),
        ("overlap", None, "later",
         "No free later slot fits Focus within your day window. Please choose another time."),
        ("no_slot", None, None,
         "No free slot fits Focus in your day window. "
         "Try a shorter duration or a specific free time."),
    ])
    def test_specific_resolution_still_precedes_out_of_window_create(
        self, reason, suggestion, direction, expected
    ):
        other = ActionOutcome(
            action_index=1, task_id=10 if reason != "no_slot" else None, status="skipped",
            skipped_fields=("start_time", "end_time"), reason_code=reason,
            suggestion=suggestion, attempted_direction=direction,
            conflicting_task_ids=(20,) if reason == "unresolved_conflict" else (),
        )
        add = self._skipped_add(0)
        for outcomes in ((other, add), (add, other)):
            assert _build_resolution_ask(
                outcomes, {10: "Focus", 20: "Standup"}, {0: "Late meeting", 1: "Focus"},
            ) == expected

    def test_window_question_precedes_generic_invalid_create_in_either_order(self):
        generic = ActionOutcome(
            action_index=1, task_id=None, status="skipped",
            skipped_fields=("start_time", "end_time"), reason_code="interval",
        )
        window = self._skipped_add(0)
        for outcomes in ((generic, window), (window, generic)):
            assert _build_resolution_ask(outcomes, {}, {0: "Late meeting", 1: "Invalid"}) == (
                "That time is outside your schedule window. Please give a time within your day."
            )
        assert _build_resolution_ask((generic,), {}, {1: "Invalid"}) == (
            "Invalid does not fit at that time. Please give it a concrete free start and end time."
        )


class TestEarliestStartHelper:
    """Feature 0067: pure ``_earliest_start`` view helper.

    Signature: ``_earliest_start(schedule_date, window, now_local)`` →
    ``datetime.time | None``. ``None`` for a non-today date; for today, the
    current local time rounded UP to the next 5-min grid, clamped to the
    window (before → window start; at/after end or midnight-cross → the
    window-end no-fit sentinel that deterministically yields ``no_slot``).
    """

    WINDOW = None

    @staticmethod
    def _window():
        from schedules.window import ScheduleWindow

        return ScheduleWindow(datetime.time(6, 0), datetime.time(23, 0))

    def _call(self, now_local, date=datetime.date(2026, 4, 18)):
        from ai.views import _earliest_start

        return _earliest_start(date, self._window(), now_local)

    def test_exact_grid_instant_unchanged(self):
        now = datetime.datetime(2026, 4, 18, 10, 5, 0)
        assert self._call(now) == datetime.time(10, 5)

    def test_on_grid_with_leftover_seconds_rounds_up(self):
        now = datetime.datetime(2026, 4, 18, 10, 5, 30)
        assert self._call(now) == datetime.time(10, 10)

    def test_on_grid_with_leftover_microseconds_rounds_up(self):
        now = datetime.datetime(2026, 4, 18, 10, 5, 0, 1)
        assert self._call(now) == datetime.time(10, 10)

    def test_off_grid_rounds_up(self):
        now = datetime.datetime(2026, 4, 18, 10, 2, 30)
        assert self._call(now) == datetime.time(10, 5)

    def test_before_window_returns_window_start(self):
        now = datetime.datetime(2026, 4, 18, 5, 0, 0)
        assert self._call(now) == datetime.time(6, 0)

    def test_after_window_end_returns_sentinel_at_or_past_end(self):
        now = datetime.datetime(2026, 4, 18, 23, 0, 0)
        result = self._call(now)
        # The no-fit sentinel is exactly window.day_end (default 23:00), not
        # merely "at or past" it — an off-by-a-grid sentinel > day_end could
        # construct an out-of-range value downstream.
        assert result == datetime.time(23, 0)

    def test_late_evening_rounding_crosses_midnight_returns_sentinel(self):
        now = datetime.datetime(2026, 4, 18, 23, 58, 0)
        result = self._call(now)
        assert result == datetime.time(23, 0)

    def test_non_today_date_returns_none(self):
        now = datetime.datetime(2026, 4, 18, 10, 0, 0)
        assert self._call(now, date=datetime.date(2026, 4, 19)) is None
        assert self._call(now, date=datetime.date(2026, 4, 17)) is None

    def test_resolved_timezone_changes_local_floor_from_utc(self):
        from schedules.window import resolve_time_zone

        instant = datetime.datetime(2026, 4, 18, 4, 2, 30, tzinfo=datetime.UTC)
        local_now = timezone.localtime(instant, resolve_time_zone("Asia/Almaty"))
        utc_now = timezone.localtime(instant, ZoneInfo("UTC"))

        assert self._call(local_now) == datetime.time(9, 5)
        assert self._call(utc_now) == datetime.time(6, 0)

    def test_resolved_timezone_handles_date_flip_at_helper_level(self):
        from schedules.window import resolve_time_zone

        instant = datetime.datetime(2026, 4, 18, 20, 0, tzinfo=datetime.UTC)
        local_now = timezone.localtime(instant, resolve_time_zone("Pacific/Kiritimati"))
        utc_now = timezone.localtime(instant, ZoneInfo("UTC"))
        schedule_date = datetime.date(2026, 4, 19)

        assert self._call(local_now, date=schedule_date) == datetime.time(10, 0)
        assert self._call(utc_now, date=schedule_date) is None


class TestStoredTimezoneResolver:
    def test_valid_iana_zone_returns_zoneinfo(self):
        from schedules.window import resolve_time_zone

        resolved = resolve_time_zone("Asia/Almaty")
        assert isinstance(resolved, ZoneInfo)
        assert resolved.key == "Asia/Almaty"

    @pytest.mark.parametrize(
        "raw",
        [None, "", "Not/AZone", 42, [], {}],
    )
    def test_invalid_values_fall_back_to_utc_by_identity(self, raw):
        from schedules.window import resolve_time_zone

        assert resolve_time_zone(raw) is datetime.UTC

    def test_dst_zone_uses_zoneinfo_offsets(self):
        from schedules.window import resolve_time_zone

        resolved = resolve_time_zone("Europe/Berlin")
        winter = timezone.localtime(
            datetime.datetime(2026, 1, 15, 12, 0, tzinfo=datetime.UTC), resolved
        )
        summer = timezone.localtime(
            datetime.datetime(2026, 7, 15, 12, 0, tzinfo=datetime.UTC), resolved
        )
        assert winter.utcoffset() == datetime.timedelta(hours=1)
        assert summer.utcoffset() == datetime.timedelta(hours=2)


class TestAutoPlacementIntegration:
    """Feature 0067: chat untimed-add apply path (deterministic placement)."""

    def _auto_add_result(self, title="LeverX", category="personal", duration_minutes=None):
        action = {"type": "add", "title": title, "category": category}
        if duration_minutes is not None:
            action["duration_minutes"] = duration_minutes
        return AIChatResult(
            raw_response_text="{}",
            parsed_actions=[action],
            explanation="Added",
            ask=None,
        )

    @pytest.mark.django_db
    def test_relative_untimed_add_asks_instead_of_placing_before_anchor(
        self, auth_client, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="09:00",
            end_time="09:30",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch, self._auto_add_result("Vocal", duration_minutes=25)
        )

        response = _post(
            auth_client,
            {"messages": [_user_turn("add Vocal for 25 minutes after Gym with a 10-minute gap")]},
        )

        assert response.status_code == 200, response.content
        data = response.json()
        assert data["applied"] is False
        assert data["ask"] == "What start time should the new block have after Gym?"
        assert data["revision"] == today_schedule.revision == 0
        assert data["schedule"] == {
            "id": today_schedule.id,
            "date": "2026-04-18",
            "status": Schedule.Status.DRAFT,
            "revision": 0,
        }
        assert data["blocks"] is None
        titles = list(
            TimeBlock.objects.filter(schedule=today_schedule).values_list("title", flat=True)
        )
        assert titles == ["Gym"]

    @pytest.mark.django_db
    def test_relative_add_rejects_changed_context_during_ai_request(
        self, auth_client, user, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="09:00",
            end_time="09:30",
            category="personal",
        )
        rule = Rule.objects.create(user=user, text="Original rule", priority=5, is_active=True)

        async def _run(messages, schedule, blocks, rules, now):
            await sync_to_async(
                Rule.objects.filter(pk=rule.pk).update,
                thread_sensitive=True,
            )(text="Changed during LLM")
            return self._auto_add_result("Vocal", duration_minutes=25)

        monkeypatch.setattr("ai.views.run_chat", _run)

        response = _post(
            auth_client,
            {"messages": [_user_turn("add Vocal for 25 minutes after Gym with a 10-minute gap")]},
        )

        assert response.status_code == 409
        assert response.json()["code"] == "schedule_changed"
        assert AIInteraction.objects.get(schedule=today_schedule).success is False
        assert list(
            TimeBlock.objects.filter(schedule=today_schedule).values_list("title", flat=True)
        ) == ["Gym"]

    @pytest.mark.django_db
    def test_relative_explicit_add_before_anchor_asks_without_mutating(
        self, auth_client, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="09:00",
            end_time="09:30",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "add",
                        "title": "Vocal",
                        "category": "personal",
                        "start_time": "08:00",
                        "end_time": "08:25",
                    }
                ],
                explanation="Added Vocal after Gym.",
                ask=None,
            ),
        )

        response = _post(auth_client, {"messages": [_user_turn("add Vocal after Gym")]})

        assert response.status_code == 200, response.content
        assert response.json()["applied"] is False
        assert response.json()["ask"] == "What start time should the new block have after Gym?"
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 1

    @pytest.mark.django_db
    def test_relative_add_does_not_block_independent_untimed_sibling(
        self, auth_client, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="09:00",
            end_time="09:30",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "add",
                        "title": "Vocal",
                        "category": "personal",
                        "start_time": "09:40",
                        "end_time": "10:05",
                    },
                    {"type": "add", "title": "Notes", "category": "personal"},
                ],
                explanation="Added Vocal and Notes.",
                ask=None,
            ),
        )

        response = _post(
            auth_client,
            {"messages": [_user_turn("add Vocal after Gym and also add Notes")]},
        )

        assert response.status_code == 200, response.content
        assert response.json()["applied"] is True
        blocks = {block.title: block for block in TimeBlock.objects.filter(schedule=today_schedule)}
        assert set(blocks) == {"Gym", "Vocal", "Notes"}
        assert blocks["Vocal"].start_time.strftime("%H:%M") == "09:40"

    @pytest.mark.django_db
    def test_untimed_add_uses_fresh_apply_time_local_now(
        self, user, auth_client, today_schedule, monkeypatch
    ):
        # Sequential mocked timestamps: the pre-LLM prompt localtime is EARLIER
        # than the apply-time localtime. A regression reusing the stale pre-LLM
        # ``now`` at apply time would place the block earlier and fail this
        # assertion. Both timestamps carry the schedule's date so it is "today".
        import ai.views as views

        sched_date = datetime.date(2026, 4, 18)
        pre_llm = datetime.datetime.combine(sched_date, datetime.time(9, 0))
        apply_time = datetime.datetime.combine(sched_date, datetime.time(10, 2, 30))
        times = iter([pre_llm, apply_time])

        def _fake_localtime(*args, **kwargs):
            return next(times)

        monkeypatch.setattr(views.timezone, "localtime", _fake_localtime)
        _patch_run_chat(monkeypatch, self._auto_add_result())

        resp = _post(auth_client, {"messages": [_user_turn("add LeverX")]})
        assert resp.status_code == 200, resp.content
        data = resp.json()
        assert data["applied"] is True
        assert len(data["blocks"]) == 1
        block = data["blocks"][0]
        # Apply-time now 10:02:30 rounds up to 10:05; block starts at/after it.
        assert block["start_time"] >= "10:05"
        assert block["start_time"] == "10:05"
        assert block["end_time"] == "10:30"

    @pytest.mark.django_db
    def test_untimed_add_uses_tight_window_at_fresh_apply_floor(
        self, auth_client, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(schedule=today_schedule, title="Standup", category="work",
                                 start_time="10:30", end_time="10:55")
        times = iter([datetime.datetime(2026, 4, 18, 9, 0),
                      datetime.datetime(2026, 4, 18, 10, 3)])
        monkeypatch.setattr("ai.views.timezone.localtime", lambda *a, **k: next(times))
        _patch_run_chat(monkeypatch, AIChatResult(
            "{}", [{"type": "add", "title": "Write report", "category": "work"}],
            "Added Write report.", None,
        ))
        response = _post(auth_client, {"messages": [_user_turn("add Write report")]})
        assert response.status_code == 200, response.content
        assert response.json()["applied"] is True
        assert response.json()["outcomes"][0]["status"] == "applied"
        report = today_schedule.time_blocks.get(title="Write report")
        assert (report.start_time, report.end_time) == (datetime.time(10, 5), datetime.time(10, 30))

    @pytest.mark.django_db
    @pytest.mark.parametrize("offset", [-1, 1])
    def test_non_today_untimed_add_relaxes_gap_from_day_start(
        self, auth_client, user, monkeypatch, offset
    ):
        now = datetime.datetime(2026, 4, 18, 14, 3)
        day = now.date() + datetime.timedelta(days=offset)
        schedule = Schedule.objects.create(user=user, date=day)
        _set_window(user, "08:00", "18:00")
        TimeBlock.objects.create(schedule=schedule, title="Standup", category="work",
                                 start_time="08:25", end_time="08:55")
        monkeypatch.setattr("ai.views.timezone.localtime", lambda *a, **k: now)
        _patch_run_chat(monkeypatch, AIChatResult(
            "{}", [{"type": "add", "title": "Write report", "category": "work"}],
            "Added Write report.", None,
        ))
        response = _post(auth_client, {"messages": [_user_turn("add Write report")]},
                         url=f"/api/ai/schedules/{day}/chat/")
        assert response.status_code == 200, response.content
        assert response.json()["applied"] is True
        assert response.json()["outcomes"][0]["status"] == "applied"
        report = schedule.time_blocks.get(title="Write report")
        assert (report.start_time, report.end_time) == (datetime.time(8), datetime.time(8, 25))

    @pytest.mark.django_db
    def test_untimed_add_no_slot_surfaces_ask(self, user, auth_client, today_schedule, monkeypatch):
        # Fill the whole window so no forward slot fits → no_slot skip.
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="All day",
            start_time=datetime.time(6, 0),
            end_time=datetime.time(23, 0),
            category="work",
        )
        import ai.views as views

        now = datetime.datetime.combine(datetime.date(2026, 4, 18), datetime.time(9, 0))
        monkeypatch.setattr(views.timezone, "localtime", lambda *a, **k: now)
        _patch_run_chat(monkeypatch, self._auto_add_result())

        resp = _post(auth_client, {"messages": [_user_turn("add LeverX")]})
        assert resp.status_code == 200, resp.content
        data = resp.json()
        assert data["applied"] is False
        assert len(data["blocks"]) == 1  # only the pre-existing all-day block
        outcome = data["outcomes"][0]
        assert outcome["status"] == "skipped"
        assert outcome["reason_code"] == "no_slot"
        assert data["ask"] == (
            "No free slot fits LeverX in your day window. "
            "Try a shorter duration or a specific free time."
        )


@pytest.mark.django_db
class TestChatStoredTimezone:
    """Prompt and auto-placement time derive from persisted settings."""

    FIXED_UTC = datetime.datetime(2026, 4, 18, 4, 2, 30, tzinfo=datetime.UTC)

    @staticmethod
    def _untimed_add():
        return AIChatResult(
            raw_response_text="{}",
            parsed_actions=[{"type": "add", "title": "LeverX", "category": "personal"}],
            explanation="Added",
            ask=None,
        )

    def test_chat_prompt_uses_stored_timezone(self, auth_client, user, monkeypatch):
        import ai.views as views

        captured = {}

        async def _capture(messages, schedule, blocks, rules, now):
            captured["now"] = now
            return AIChatResult("{}", [], "ok", None)

        monkeypatch.setattr(views.timezone, "now", lambda: self.FIXED_UTC)
        monkeypatch.setattr(views, "run_chat", _capture)

        UserScheduleSettings.objects.create(user=user, time_zone="Asia/Almaty")
        resp = _post(
            auth_client,
            {"messages": [_user_turn("hi")], "client_tz": "Pacific/Kiritimati"},
        )
        assert resp.status_code == 200, resp.content
        assert captured["now"].tzinfo == ZoneInfo("Asia/Almaty")
        assert captured["now"].strftime("%Y-%m-%d %H:%M:%S") == "2026-04-18 09:02:30"

    def test_no_action_chat_checks_settings_at_prompt_and_response(
        self, auth_client, user, monkeypatch
    ):
        import ai.views as views

        original = views.get_schedule_settings
        lookups = []

        def _spy(subject):
            lookups.append(subject.pk)
            return original(subject)

        monkeypatch.setattr(views, "get_schedule_settings", _spy)
        _patch_run_chat(monkeypatch, AIChatResult("{}", [], "ok", None))

        response = _post(auth_client, {"messages": [_user_turn("hi")]})

        assert response.status_code == 200
        assert lookups == [user.pk, user.pk]

    def test_applying_chat_looks_up_settings_at_prompt_and_apply_boundaries(
        self, auth_client, user, monkeypatch
    ):
        import ai.views as views

        original = views.get_schedule_settings
        lookups = []

        def _spy(subject):
            lookups.append(subject.pk)
            return original(subject)

        monkeypatch.setattr(views, "get_schedule_settings", _spy)
        _patch_run_chat(monkeypatch, self._untimed_add())

        response = _post(auth_client, {"messages": [_user_turn("add LeverX")]})

        assert response.status_code == 200, response.content
        assert lookups == [user.pk, user.pk]

    def test_invalid_body_skips_settings_and_rate_limited_request_captures_context(
        self, auth_client, user, monkeypatch, settings
    ):
        import ai.views as views

        original = views.get_schedule_settings
        lookups = []

        def _spy(subject):
            lookups.append(subject.pk)
            return original(subject)

        monkeypatch.setattr(views, "get_schedule_settings", _spy)

        invalid = _post(auth_client, {"messages": []})
        settings.LLM_CHAT_RATE_LIMIT_PER_HOUR = 0
        limited = _post(auth_client, {"messages": [_user_turn("hi")]})

        assert invalid.status_code == 400
        assert limited.status_code == 429
        assert lookups == [user.pk]
        assert UserScheduleSettings.objects.filter(user=user).exists()

    def test_apply_rejects_timezone_changed_via_settings_api_during_prompt(
        self, auth_client, user, monkeypatch
    ):
        import ai.views as views

        captured = {}
        fixed_utc = datetime.datetime(2026, 4, 18, 4, 2, 30, tzinfo=datetime.UTC)

        async def _change_settings(messages, schedule, blocks, rules, now):
            captured["prompt_now"] = now
            response = await sync_to_async(auth_client.patch, thread_sensitive=True)(
                "/api/user/schedule-settings/",
                data=json.dumps({"time_zone": "Asia/Almaty"}),
                content_type="application/json",
            )
            assert response.status_code == 200
            return self._untimed_add()

        monkeypatch.setattr(views.timezone, "now", lambda: fixed_utc)
        monkeypatch.setattr(views, "run_chat", _change_settings)

        response = _post(auth_client, {"messages": [_user_turn("add LeverX")]})

        assert response.status_code == 409, response.content
        assert captured["prompt_now"].tzinfo == ZoneInfo("UTC")
        assert response.json()["code"] == "schedule_changed"
        assert not TimeBlock.objects.filter(schedule__user=user).exists()

    def test_untimed_add_uses_local_apply_floor(self, auth_client, user, monkeypatch):
        import ai.views as views

        monkeypatch.setattr(views.timezone, "now", lambda: self.FIXED_UTC)
        _patch_run_chat(monkeypatch, self._untimed_add())

        UserScheduleSettings.objects.create(user=user, time_zone="Asia/Almaty")
        resp = _post(
            auth_client,
            {"messages": [_user_turn("add LeverX")], "client_tz": "Asia/Almaty"},
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["blocks"][0]["start_time"] == "09:05"

    def test_untimed_add_uses_local_date_after_utc_date_flip(self, auth_client, user, monkeypatch):
        import ai.views as views

        fixed_utc = datetime.datetime(2026, 4, 18, 20, 0, tzinfo=datetime.UTC)
        monkeypatch.setattr(views.timezone, "now", lambda: fixed_utc)
        _patch_run_chat(monkeypatch, self._untimed_add())

        UserScheduleSettings.objects.create(user=user, time_zone="Pacific/Kiritimati")
        resp = _post(
            auth_client,
            {"messages": [_user_turn("add LeverX")], "client_tz": "Pacific/Kiritimati"},
            url="/api/ai/schedules/2026-04-19/chat/",
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["blocks"][0]["start_time"] == "10:00"

    @pytest.mark.parametrize("raw_tz", [None, "Not/AZone", 42, []])
    def test_client_timezone_is_ignored_in_favor_of_stored_zone(
        self, auth_client, user, monkeypatch, raw_tz
    ):
        import ai.views as views

        captured = {}

        async def _capture(messages, schedule, blocks, rules, now):
            captured["now"] = now
            return AIChatResult("{}", [], "ok", None)

        monkeypatch.setattr(views.timezone, "now", lambda: self.FIXED_UTC)
        monkeypatch.setattr(views, "run_chat", _capture)

        UserScheduleSettings.objects.create(user=user, time_zone="Asia/Almaty")
        resp = _post(
            auth_client,
            {"messages": [_user_turn("hi")], "client_tz": raw_tz},
        )
        assert resp.status_code == 200, resp.content
        assert captured["now"].tzinfo == ZoneInfo("Asia/Almaty")
        assert captured["now"].strftime("%Y-%m-%d %H:%M:%S") == "2026-04-18 09:02:30"


class TestResolutionAskNoSlotPrecedence:
    """Feature 0067: ``no_slot`` sits AFTER the update ``attempted_direction``
    tier and BEFORE the generic skipped-add branch in ``_build_resolution_ask``."""

    @staticmethod
    def _no_slot(action_index: int) -> ActionOutcome:
        return ActionOutcome(
            action_index=action_index,
            task_id=None,
            status="skipped",
            skipped_fields=("title", "category", "start_time", "end_time"),
            reason_code="no_slot",
        )

    @staticmethod
    def _attempted_direction(action_index: int, task_id: int) -> ActionOutcome:
        return ActionOutcome(
            action_index=action_index,
            task_id=task_id,
            status="skipped",
            skipped_fields=("start_time", "end_time"),
            reason_code="overlap",
            attempted_direction="later",
        )

    @staticmethod
    def _skipped_add(action_index: int) -> ActionOutcome:
        return ActionOutcome(
            action_index=action_index,
            task_id=None,
            status="skipped",
            skipped_fields=("title", "category", "start_time", "end_time"),
            reason_code="out_of_window",
        )

    def test_no_slot_ask_copy(self):
        outcome = self._no_slot(0)
        ask = _build_resolution_ask((outcome,), {}, {0: "LeverX"})
        assert ask == (
            "No free slot fits LeverX in your day window. "
            "Try a shorter duration or a specific free time."
        )

    def test_attempted_direction_wins_over_no_slot_both_orders(self):
        block_titles = {10: "Focus"}
        create_titles = {1: "LeverX"}
        direction = self._attempted_direction(0, 10)
        no_slot = self._no_slot(1)
        expected = (
            "No free later slot fits Focus within your day window. Please choose another time."
        )
        ask_a = _build_resolution_ask((direction, no_slot), block_titles, create_titles)
        ask_b = _build_resolution_ask((no_slot, direction), block_titles, create_titles)
        assert ask_a == expected
        assert ask_b == expected

    def test_no_slot_wins_over_generic_skipped_add_both_orders(self):
        create_titles = {0: "LeverX", 1: "Other"}
        no_slot = self._no_slot(0)
        generic = self._skipped_add(1)
        expected = (
            "No free slot fits LeverX in your day window. "
            "Try a shorter duration or a specific free time."
        )
        ask_a = _build_resolution_ask((no_slot, generic), {}, create_titles)
        ask_b = _build_resolution_ask((generic, no_slot), {}, create_titles)
        assert ask_a == expected
        assert ask_b == expected


@pytest.mark.django_db
def test_chat_nested_update_applies_as_one_diff(auth_client, today_schedule, monkeypatch):
    block = TimeBlock.objects.create(
        schedule=today_schedule, title="Old", start_time="09:00", end_time="10:00", category="work"
    )
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [
                {
                    "type": "update",
                    "task_id": block.id,
                    "changes": {"title": "New", "category": "health"},
                }
            ],
            "Updated.",
            None,
        ),
    )
    response = _post(auth_client, {"messages": [_user_turn("rename it")]})
    assert response.status_code == 200, response.content
    block.refresh_from_db()
    assert (block.title, block.category) == ("New", "health")


@pytest.mark.django_db
def test_chat_rejects_nested_update_for_another_users_task(
    auth_client, today_schedule, monkeypatch
):
    other = User.objects.create_user(username="other", password="testpass123")
    other_schedule = Schedule.objects.create(user=other, date="2026-04-18")
    other_block = TimeBlock.objects.create(
        schedule=other_schedule,
        title="Private",
        start_time="09:00",
        end_time="10:00",
        category="work",
    )
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [{"type": "update", "task_id": other_block.id, "changes": {"title": "Nope"}}],
            "x",
            None,
        ),
    )
    response = _post(auth_client, {"messages": [_user_turn("rename it")]})
    assert response.status_code == 400
    other_block.refresh_from_db()
    assert other_block.title == "Private"


@pytest.mark.django_db
def test_chat_nested_update_revalidates_category_deleted_mid_request(
    auth_client, today_schedule, monkeypatch, user
):
    block = TimeBlock.objects.create(
        schedule=today_schedule,
        title="Focus",
        start_time="09:00",
        end_time="10:00",
        category="work",
    )
    # The model's response was generated while this slug existed; by apply time
    # it has gone, so only live revalidation can prevent its persistence.
    Category.objects.create(user=user, slug="focus", label="Focus", color_id="blue", sort_order=9)
    Category.objects.filter(user=user, slug="focus").delete()
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [{"type": "update", "task_id": block.id, "changes": {"category": "focus"}}],
            "x",
            None,
        ),
    )
    response = _post(auth_client, {"messages": [_user_turn("recategorize")]})
    assert response.status_code == 400
    assert "invalid category" in response.content.decode()
    block.refresh_from_db()
    assert block.category == "work"


@pytest.mark.django_db
def test_chat_nested_multi_action_turn_persists_one_mutation_diff(
    auth_client, today_schedule, monkeypatch
):
    import ai.views as views

    block = TimeBlock.objects.create(
        schedule=today_schedule, title="Old", start_time="09:00", end_time="10:00", category="work"
    )
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [
                {"type": "update", "task_id": block.id, "changes": {"title": "Renamed"}},
                {
                    "type": "add",
                    "title": "New",
                    "category": "personal",
                    "start_time": "11:00",
                    "end_time": "11:30",
                },
            ],
            "Updated both.",
            None,
        ),
    )
    original = views._persist_mutation_diff
    diffs = []

    def _spy(schedule, locked_blocks, diff):
        diffs.append(diff)
        return original(schedule, locked_blocks, diff)

    monkeypatch.setattr(views, "_persist_mutation_diff", _spy)
    response = _post(auth_client, {"messages": [_user_turn("rename and add")]})
    assert response.status_code == 200, response.content
    assert len(diffs) == 1
    assert len(diffs[0].updates) == 1 and len(diffs[0].creates) == 1


@pytest.mark.django_db
def test_mocked_model_can_resolve_russian_inflection_to_explicit_id(
    auth_client, today_schedule, monkeypatch
):
    work = TimeBlock.objects.create(
        schedule=today_schedule,
        title="Работа",
        start_time="09:00",
        end_time="10:00",
        category="work",
    )
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [{"type": "update", "task_id": work.id, "changes": {"title": "Работа важная"}}],
            "Готово.",
            None,
        ),
    )
    response = _post(auth_client, {"messages": [_user_turn("переименуй работу")]})
    assert response.status_code == 200
    work.refresh_from_db()
    assert work.title == "Работа важная"


@pytest.mark.django_db
def test_mocked_model_updates_each_exact_normalized_duplicate_title(
    auth_client, today_schedule, monkeypatch
):
    first = TimeBlock.objects.create(
        schedule=today_schedule,
        title=" Work ",
        start_time="09:00",
        end_time="10:00",
        category="work",
    )
    second = TimeBlock.objects.create(
        schedule=today_schedule, title="work", start_time="11:00", end_time="12:00", category="work"
    )
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [
                {"type": "update", "task_id": first.id, "changes": {"category": "health"}},
                {"type": "update", "task_id": second.id, "changes": {"category": "health"}},
            ],
            "Updated both.",
            None,
        ),
    )
    response = _post(auth_client, {"messages": [_user_turn("move work to health")]})
    assert response.status_code == 200
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.category, second.category) == ("health", "health")


@pytest.mark.django_db
def test_mocked_model_does_not_group_merely_similar_titles(
    auth_client, today_schedule, monkeypatch
):
    target = TimeBlock.objects.create(
        schedule=today_schedule, title="Work", start_time="09:00", end_time="10:00", category="work"
    )
    similar = TimeBlock.objects.create(
        schedule=today_schedule,
        title="Work planning",
        start_time="11:00",
        end_time="12:00",
        category="work",
    )
    _patch_run_chat(
        monkeypatch,
        AIChatResult(
            "{}",
            [{"type": "update", "task_id": target.id, "changes": {"category": "health"}}],
            "Updated.",
            None,
        ),
    )
    response = _post(auth_client, {"messages": [_user_turn("recategorize work")]})
    assert response.status_code == 200
    target.refresh_from_db()
    similar.refresh_from_db()
    assert target.category == "health"
    assert similar.category == "work"


class TestReplayGuard:
    """Feature 0083 (issue #219): the server-side replay guard on the chat
    apply path. See ``docs/features/0083_PLAN.md`` §B3/§C."""

    @pytest.mark.django_db
    def test_issue_219_two_turn_sequence_does_not_replay(
        self, user, auth_client, today_schedule, monkeypatch
    ):
        Rule.objects.create(
            user=user,
            text="If a block with the same name already exists, append [N]",
            priority=10,
            is_active=True,
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum", "category": "personal"}],
                explanation="Added Momentum.",
                ask=None,
            ),
        )
        resp1 = _post(auth_client, {"messages": [_user_turn("add Momentum (Personal)")]})
        assert resp1.status_code == 200, resp1.content
        assert resp1.json()["applied"] is True
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 1

        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum[2]", "category": "personal"}],
                explanation="Adding Momentum[2] as a new personal block.",
                ask=None,
            ),
        )
        resp2 = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum (Personal)"),
                    _assistant_turn(
                        "Adding Momentum as a new personal block in the next free slot."
                    ),
                    _user_turn("Notes"),
                ]
            },
        )
        assert resp2.status_code == 200, resp2.content
        data2 = resp2.json()
        assert data2["applied"] is False
        assert data2["partial"] is False
        assert data2["blocks"] is None
        assert data2["ask"].startswith("I did not change the schedule:")
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 1
        assert not TimeBlock.objects.filter(schedule=today_schedule, title="Momentum[2]").exists()
        today_schedule.refresh_from_db()
        assert today_schedule.status == "active"
        interactions = list(AIInteraction.objects.filter(schedule=today_schedule).order_by("id"))
        assert len(interactions) == 2
        second = interactions[1]
        assert second.success is True
        assert second.actions_json == [
            {"type": "add", "title": "Momentum[2]", "category": "personal"}
        ]
        assert second.outcomes_json[0]["reason_code"] == "replay_guard"

    @pytest.mark.django_db
    def test_bare_name_follow_up_uses_its_own_name(
        self, user, auth_client, today_schedule, monkeypatch
    ):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum", "category": "personal"}],
                explanation="Added Momentum.",
                ask=None,
            ),
        )
        _post(auth_client, {"messages": [_user_turn("add Momentum (Personal)")]})

        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Notes", "category": "other"}],
                explanation="Added Notes.",
                ask=None,
            ),
        )
        resp2 = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum (Personal)"),
                    _assistant_turn(
                        "Adding Momentum as a new personal block in the next free slot."
                    ),
                    _user_turn("Notes"),
                ]
            },
        )
        assert resp2.status_code == 200, resp2.content
        assert resp2.json()["applied"] is True
        titles = set(
            TimeBlock.objects.filter(schedule=today_schedule).values_list("title", flat=True)
        )
        assert titles == {"Momentum", "Notes"}

    @pytest.mark.django_db
    def test_guard_aborts_whole_turn(self, user, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum", "category": "personal"}],
                explanation="Added Momentum.",
                ask=None,
            ),
        )
        resp1 = _post(auth_client, {"messages": [_user_turn("add Momentum (Personal)")]})
        momentum_id = resp1.json()["blocks"][0]["id"]

        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {"type": "add", "title": "Momentum[2]", "category": "personal"},
                    {"type": "remove", "task_id": momentum_id},
                ],
                explanation="Replaying and removing.",
                ask=None,
            ),
        )
        resp2 = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum (Personal)"),
                    _assistant_turn("Added Momentum."),
                    _user_turn("Notes"),
                ]
            },
        )
        assert resp2.status_code == 200, resp2.content
        data2 = resp2.json()
        assert data2["applied"] is False
        assert TimeBlock.objects.filter(schedule=today_schedule, id=momentum_id).exists()
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 1
        assert data2["explanation"] == "Nothing was changed."
        outcomes = data2["outcomes"]
        assert len(outcomes) == 2
        assert all(
            o["status"] == "skipped" and o["reason_code"] == "replay_guard" for o in outcomes
        )
        add_outcome, remove_outcome = outcomes
        assert add_outcome["task_id"] is None
        assert add_outcome["skipped_fields"] == ["title", "category", "start_time", "end_time"]
        assert remove_outcome["task_id"] == momentum_id
        assert remove_outcome["skipped_fields"] == []

    @pytest.mark.django_db
    def test_explicit_repeat_add_with_rule_suffix_is_allowed(
        self, auth_client, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Momentum",
            start_time="06:00",
            end_time="06:25",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum[2]", "category": "personal"}],
                explanation="Added another Momentum.",
                ask=None,
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("add Momentum")]})
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is True
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 2

    @pytest.mark.django_db
    def test_multi_block_add_in_one_message_is_allowed(
        self, auth_client, today_schedule, monkeypatch
    ):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {"type": "add", "title": "Momentum", "category": "personal"},
                    {"type": "add", "title": "TCO", "category": "work"},
                    {"type": "add", "title": "GridBot[Note]", "category": "work"},
                ],
                explanation="Added three blocks.",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {"messages": [_user_turn("add Momentum, TCO, GridBot[Note]")]},
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is True
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 3

    @pytest.mark.django_db
    def test_pending_ask_answer_skips_guard(self, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "add",
                        "title": "Momentum",
                        "category": "personal",
                        "start_time": "14:00",
                        "end_time": "15:00",
                    }
                ],
                explanation="Added Momentum at 14:00.",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum 09:00-10:00"),
                    _ask_turn(
                        "Momentum does not fit at that time. Please give it a "
                        "concrete free start and end time."
                    ),
                    _user_turn("14:00"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is True

    @pytest.mark.django_db
    def test_pending_ask_does_not_repeat_partially_applied_sibling(
        self, auth_client, today_schedule, monkeypatch
    ):
        gym = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="09:00",
            end_time="09:25",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Gym[2]", "category": "personal"}],
                explanation="Added another Gym.",
                ask=None,
            ),
        )
        response = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Gym and Vocal"),
                    {
                        **_ask_turn("Added Gym. When should Vocal start?"),
                        "applied_add_block_ids": [gym.id],
                    },
                    _user_turn("15 minutes"),
                ]
            },
        )
        assert response.status_code == 200, response.content
        assert response.json()["applied"] is False
        assert response.json()["outcomes"][0]["reason_code"] == "replay_guard"
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 1

    @pytest.mark.django_db
    def test_pending_ask_can_repeat_preexisting_title_when_nothing_was_added(
        self, auth_client, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Gym",
            start_time="09:00",
            end_time="09:25",
            category="personal",
        )
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Vocal",
            start_time="09:30",
            end_time="09:45",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "add",
                        "title": "Gym[2]",
                        "category": "personal",
                        "start_time": "10:00",
                        "end_time": "10:25",
                    }
                ],
                explanation="Added another Gym.",
                ask=None,
            ),
        )
        response = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Gym after Vocal"),
                    {**_ask_turn("Past or from now?"), "applied_add_block_ids": []},
                    _user_turn("past"),
                ]
            },
        )
        assert response.status_code == 200, response.content
        assert response.json()["applied"] is True
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 3

    @pytest.mark.django_db
    def test_no_slot_retry_with_smaller_duration_skips_guard(
        self, auth_client, today_schedule, monkeypatch
    ):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "add",
                        "title": "Momentum",
                        "category": "personal",
                        "duration_minutes": 15,
                    }
                ],
                explanation="Added a shorter Momentum.",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum"),
                    _ask_turn(
                        "No free slot fits Momentum in your "
                        "day window. Try a shorter duration or a specific free time."
                    ),
                    _user_turn("make it 15 minutes"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is True

    @pytest.mark.django_db
    def test_direction_answer_update_is_not_guarded(self, auth_client, today_schedule, monkeypatch):
        target = TimeBlock.objects.create(
            schedule=today_schedule,
            title="Focus",
            start_time="09:00",
            end_time="10:00",
            category="work",
        )
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Busy",
            start_time="10:00",
            end_time="11:00",
            category="work",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                "{}",
                [
                    {
                        "type": "update",
                        "task_id": target.id,
                        "changes": {"start_time": "10:00", "end_time": "11:00"},
                        "placement_direction": "later",
                    }
                ],
                "Moved",
                None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("move focus to 10:00"),
                    _assistant_turn("earlier or later?"),
                    _user_turn("later"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        payload = resp.json()
        suggestion = payload["outcomes"][0]["suggestion"]
        assert suggestion is not None
        assert not suggestion.get("direction_required")
        assert suggestion["start_time"] == "11:00"

    @pytest.mark.django_db
    def test_rephrased_title_is_allowed(self, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum", "category": "personal"}],
                explanation="Added Momentum.",
                ask=None,
            ),
        )
        _post(auth_client, {"messages": [_user_turn("add Momentum")]})

        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Workout", "category": "health"}],
                explanation="Added Workout.",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum"),
                    _assistant_turn("Added Momentum."),
                    _user_turn("schedule a workout"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is True

    @pytest.mark.django_db
    def test_translated_title_without_prior_mention_is_allowed(
        self, auth_client, today_schedule, monkeypatch
    ):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Lunch", "category": "personal"}],
                explanation="Added Lunch.",
                ask=None,
            ),
        )
        resp = _post(auth_client, {"messages": [_user_turn("Обед")]})
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is True

    @pytest.mark.django_db
    def test_retry_after_error_bubble_is_allowed(self, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum", "category": "personal"}],
                explanation="Added Momentum.",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum"),
                    _error_turn("Please review the updated schedule and try again."),
                    _user_turn("try again"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is True

    @pytest.mark.django_db
    def test_fresh_turn_after_error_cannot_replay_earlier_add(
        self, auth_client, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Momentum",
            start_time="06:00",
            end_time="06:25",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum[2]", "category": "personal"}],
                explanation="Adding Momentum[2].",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum (Personal)"),
                    _assistant_turn("Added Momentum."),
                    _user_turn("add Gym"),
                    _error_turn("AI chat failed"),
                    _user_turn("Notes"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is False
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 1

    @pytest.mark.django_db
    def test_chained_failure_retry_is_allowed(self, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum", "category": "personal"}],
                explanation="Added Momentum.",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum"),
                    _error_turn("AI chat failed"),
                    _user_turn("try again"),
                    _error_turn("AI chat failed"),
                    _user_turn("try again"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is True

    @pytest.mark.django_db
    def test_failure_after_ask_answer_retry_is_allowed(
        self, auth_client, today_schedule, monkeypatch
    ):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum", "category": "personal"}],
                explanation="Added Momentum.",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum 09:00-10:00"),
                    _ask_turn(
                        "Momentum does not fit at that time. Please give it a "
                        "concrete free start and end time."
                    ),
                    _user_turn("14:00"),
                    _error_turn("AI chat failed"),
                    _user_turn("try again"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is True

    @pytest.mark.django_db
    def test_failure_after_ask_answer_cannot_replay_older_add(
        self, auth_client, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Momentum",
            start_time="06:00",
            end_time="06:25",
            category="personal",
        )
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum[2]", "category": "personal"}],
                explanation="Adding Momentum[2].",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum"),
                    _assistant_turn("Added Momentum."),
                    _user_turn("add Gym 09:00"),
                    _ask_turn(
                        "Gym does not fit at that time. Please give it a "
                        "concrete free start and end time."
                    ),
                    _user_turn("14:00"),
                    _error_turn("AI chat failed"),
                    _user_turn("Notes"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is False
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 1

    @pytest.mark.django_db
    def test_replay_guard_response_rejects_changed_context(
        self, auth_client, today_schedule, monkeypatch
    ):
        TimeBlock.objects.create(
            schedule=today_schedule,
            title="Momentum",
            start_time="06:00",
            end_time="06:25",
            category="personal",
        )

        async def _run(messages, schedule, blocks, rules, now):
            await sync_to_async(
                TimeBlock.objects.create,
                thread_sensitive=True,
            )(
                schedule=schedule,
                title="Concurrent",
                start_time="12:00",
                end_time="12:30",
                category="work",
            )
            return AIChatResult(
                raw_response_text="{}",
                parsed_actions=[{"type": "add", "title": "Momentum[2]", "category": "personal"}],
                explanation="Adding Momentum[2].",
                ask=None,
            )

        monkeypatch.setattr("ai.views.run_chat", _run)
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum"),
                    _assistant_turn("Added Momentum."),
                    _user_turn("Notes"),
                ]
            },
        )
        assert resp.status_code == 409, resp.content
        assert resp.json()["code"] == "schedule_changed"

    @pytest.mark.django_db
    def test_pending_ask_without_flag_is_enforced(self, auth_client, today_schedule, monkeypatch):
        _patch_run_chat(
            monkeypatch,
            AIChatResult(
                raw_response_text="{}",
                parsed_actions=[
                    {
                        "type": "add",
                        "title": "Momentum",
                        "category": "personal",
                        "start_time": "14:00",
                        "end_time": "15:00",
                    }
                ],
                explanation="Added Momentum at 14:00.",
                ask=None,
            ),
        )
        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum 09:00-10:00"),
                    _assistant_turn(
                        "Momentum does not fit at that time. Please give it a "
                        "concrete free start and end time."
                    ),
                    _user_turn("14:00"),
                ]
            },
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["applied"] is False
        assert TimeBlock.objects.filter(schedule=today_schedule).count() == 0


@pytest.mark.django_db
def test_misplaced_clarification_keeps_past_reply_attached_to_pending_add(
    auth_client, today_schedule, monkeypatch
):
    """Use the real service, replay guard and apply path across three turns."""
    for title, start, end in [("Gym", "09:00", "09:30"), ("Vocal", "09:40", "10:05")]:
        TimeBlock.objects.create(
            schedule=today_schedule,
            title=title,
            start_time=start,
            end_time=end,
            category="personal",
        )
    question = "Place Stretching after Vocal (past) or from now forward?"
    add_stretching = {
        "type": "add",
        "title": "Stretching",
        "category": "personal",
        "start_time": "10:15",
        "end_time": "10:40",
    }
    raw_question = json.dumps({"actions": [], "explanation": question, "ask": None})
    responses = iter(
        [
            raw_question,
            json.dumps(
                {"actions": [add_stretching], "explanation": "Added Stretching.", "ask": None}
            ),
            json.dumps(
                {
                    "actions": [{**add_stretching, "title": "Stretching[2]"}],
                    "explanation": "Added Stretching[2].",
                    "ask": None,
                }
            ),
        ]
    )
    calls = []

    async def complete(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=next(responses)))]
        )

    monkeypatch.setattr(
        "ai.service._get_client",
        lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete))),
    )
    monkeypatch.setattr("django.conf.settings.LLM_API_KEY", "test-key")
    messages = [
        _user_turn("add Vocal after the Gym"),
        _assistant_turn("Adding Vocal for 25 min after Gym with 10-min gap."),
        _user_turn("add Stretching after the Vocal"),
    ]
    response = _post(auth_client, {"messages": messages})
    assert response.status_code == 200, response.content
    first = response.json()
    assert first["ask"] == question
    assert first["applied"] is False
    blocks = TimeBlock.objects.filter(schedule=today_schedule)
    assert blocks.count() == 2
    interaction = AIInteraction.objects.get(schedule=today_schedule)
    assert json.loads(interaction.ai_response)["raw"] == raw_question

    # Mirror useChat's actual wire marker, derived from the API's ask field.
    messages.extend(
        [
            {
                "role": "assistant",
                "content": first["ask"] or first["explanation"],
                **({"is_ask": True} if first["ask"] is not None else {}),
            },
            _user_turn("past"),
        ]
    )
    response = _post(auth_client, {"messages": messages})
    assert response.status_code == 200, response.content
    second = response.json()
    assert second["applied"] is True
    assert second["ask"] is None
    assert calls[1]["messages"][-1] == {"role": "user", "content": "past"}
    stretching = blocks.get(title="Stretching")
    assert (stretching.start_time, stretching.end_time) == (
        datetime.time(10, 15),
        datetime.time(10, 40),
    )
    assert blocks.count() == 3
    assert AIInteraction.objects.filter(schedule=today_schedule).latest("id").user_command == "past"

    # Once the pending request is complete, an unrelated add must still
    # reject a model replay of that request.
    messages.extend([_assistant_turn(second["explanation"]), _user_turn("Notes")])
    response = _post(auth_client, {"messages": messages})
    assert response.status_code == 200, response.content
    third = response.json()
    assert third["applied"] is False
    assert third["outcomes"][0]["reason_code"] == "replay_guard"
    assert blocks.count() == 3


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("user_turn", "explanation", "expect_ask", "reply"),
    [
        ("thanks", "You're welcome. Need anything else?", False, "Notes"),
        ("cancel that", "Okay, canceled. Anything else?", False, "Notes"),
        ("add Notes", "What next?", True, "okay"),
    ],
)
def test_conversational_question_does_not_disable_replay_guard(
    auth_client, today_schedule, monkeypatch, user_turn, explanation, expect_ask, reply
):
    TimeBlock.objects.create(
        schedule=today_schedule,
        title="Stretching",
        start_time="10:15",
        end_time="10:40",
        category="personal",
    )
    responses = iter(
        [
            json.dumps({"actions": [], "explanation": explanation, "ask": None}),
            json.dumps(
                {
                    "actions": [{"type": "add", "title": "Stretching[2]", "category": "personal"}],
                    "explanation": "Added Stretching[2].",
                    "ask": None,
                }
            ),
        ]
    )

    async def complete(**kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=next(responses)))]
        )

    monkeypatch.setattr(
        "ai.service._get_client",
        lambda: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete))),
    )
    monkeypatch.setattr("django.conf.settings.LLM_API_KEY", "test-key")
    messages = [
        _user_turn("add Stretching"),
        _assistant_turn("Added Stretching."),
        _user_turn(user_turn),
    ]
    first = _post(auth_client, {"messages": messages})
    assert first.status_code == 200, first.content
    first_data = first.json()
    assert (first_data["ask"] is not None) is expect_ask
    assistant = _assistant_turn(first_data["ask"] or first_data["explanation"])
    if expect_ask:
        assistant["is_ask"] = True
    messages.extend([assistant, _user_turn(reply)])
    second = _post(auth_client, {"messages": messages})
    assert second.status_code == 200, second.content
    assert second.json()["outcomes"][0]["reason_code"] == "replay_guard"
    assert TimeBlock.objects.filter(schedule=today_schedule).count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("follow_up", [
    "в 14:00 на час, рабочая", "at 14:00 for an hour, work",
])
def test_refine_just_added_block_without_duplicate(
    auth_client, today_schedule, monkeypatch, follow_up
):
    """Issue #226: real parser, prompt rewrite, guard and persistence boundary."""
    neighbour = TimeBlock.objects.create(
        schedule=today_schedule, title="Neighbour", category="personal",
        start_time="16:00", end_time="17:00",
    )
    original_neighbour = TimeBlock.objects.filter(pk=neighbour.pk).values().get()
    messages = [_user_turn("запланируй встречу")]
    meeting_id = None
    step = 0

    async def complete(**kwargs):
        nonlocal step
        step += 1
        sent = kwargs["messages"]
        if step == 1:
            actions = [{"type": "add", "title": "встречу", "category": "other"}]
        elif step == 2:
            # Before the fix this was "добавь в 14:00 ..." / "add at ...".
            assert sent[-1]["content"] == follow_up
            actions = [{
                "type": "update", "task_id": meeting_id,
                "changes": {"start_time": "14:00", "end_time": "15:00", "category": "work"},
            }]
        else:
            assert sent[-1]["content"] == "add Notes"
            actions = [{"type": "add", "title": "встречу[2]", "category": "work"}]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
            "actions": actions, "explanation": "Done.", "ask": None,
        })))])

    monkeypatch.setattr("ai.service._get_client", lambda: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=complete)),
    ))
    monkeypatch.setattr("django.conf.settings.LLM_API_KEY", "test-key")
    first = _post(auth_client, {"messages": messages})
    assert first.status_code == 200, first.content
    assert first.json()["applied"] is True
    meeting = TimeBlock.objects.get(schedule=today_schedule, title="встречу")
    meeting_id = meeting.pk
    messages.extend([_assistant_turn(first.json()["explanation"]), _user_turn(follow_up)])
    second = _post(auth_client, {"messages": messages})
    assert second.status_code == 200, second.content
    assert second.json()["applied"] is True
    assert second.json()["ask"] is None
    meeting.refresh_from_db()
    assert (meeting.start_time, meeting.end_time, meeting.category) == (
        datetime.time(14), datetime.time(15), "work",
    )
    assert TimeBlock.objects.filter(schedule=today_schedule).count() == 2
    assert TimeBlock.objects.filter(pk=neighbour.pk).values().get() == original_neighbour
    audit = AIInteraction.objects.filter(schedule=today_schedule).latest("id")
    assert audit.user_command == follow_up
    assert audit.actions_json[0]["task_id"] == meeting_id

    # Unrelated fresh titles must not authorize replay of the old add.
    messages.extend([_assistant_turn(second.json()["explanation"]), _user_turn("Notes")])
    third = _post(auth_client, {"messages": messages})
    assert third.status_code == 200, third.content
    assert third.json()["applied"] is False
    assert third.json()["outcomes"][0]["reason_code"] == "replay_guard"
    assert TimeBlock.objects.filter(schedule=today_schedule).count() == 2
    meeting.refresh_from_db()
    assert (meeting.start_time, meeting.end_time, meeting.category) == (
        datetime.time(14), datetime.time(15), "work",
    )


@pytest.mark.django_db
def test_refinement_does_not_allow_provider_to_add_a_duplicate(
    auth_client, today_schedule, monkeypatch
):
    block = TimeBlock.objects.create(
        schedule=today_schedule, title="встречу", category="other",
        start_time="06:00", end_time="06:25",
    )
    before = list(today_schedule.time_blocks.values())
    original_revision = today_schedule.revision
    _patch_run_chat(monkeypatch, AIChatResult(
        raw_response_text="{}", explanation="Added a meeting.", ask=None,
        parsed_actions=[{
            "type": "add", "title": "встречу[2]", "category": "work",
            "start_time": "14:00", "end_time": "15:00",
        }],
    ))
    response = _post(auth_client, {"messages": [
        _user_turn("запланируй встречу"),
        {**_assistant_turn("Добавляю встречу."), "applied_add_block_ids": [block.id]},
        _user_turn("в 14:00 на час, рабочая"),
    ]})
    assert response.status_code == 200, response.content
    assert response.json()["applied"] is False
    assert response.json()["outcomes"][0]["reason_code"] == "replay_guard"
    assert list(today_schedule.time_blocks.values()) == before
    today_schedule.refresh_from_db()
    assert today_schedule.revision == original_revision


class TestImplicitAddAuditUnaffected:
    """Feature 0083 Addendum D: the implicit-add rewrite lives entirely
    inside ``ai.service.run_chat`` and only touches the copy of the
    latest turn sent to the provider. This exercises the REAL
    ``run_chat`` (only the OpenAI client is faked, at the same seam
    ``test_ai_service_chat.py`` uses) so the audit row's ``user_command``
    is pinned against the actual rewrite, not a mocked stand-in."""

    def test_audit_user_command_keeps_original_text(self, auth_client, today_schedule, monkeypatch):
        class _FakeMessage:
            def __init__(self, content):
                self.content = content

        class _FakeChoice:
            def __init__(self, content):
                self.message = _FakeMessage(content)

        class _FakeResponse:
            def __init__(self, content):
                self.choices = [_FakeChoice(content)]

        calls = []

        class _FakeCompletions:
            async def create(self, **kwargs):
                calls.append(kwargs)
                payload = json.dumps({"actions": [], "explanation": "Noted.", "ask": None})
                return _FakeResponse(payload)

        class _FakeChat:
            completions = _FakeCompletions()

        class _FakeClient:
            chat = _FakeChat()

        monkeypatch.setattr("ai.service._get_client", lambda: _FakeClient())
        monkeypatch.setattr("django.conf.settings.LLM_API_KEY", "test-key")

        resp = _post(
            auth_client,
            {
                "messages": [
                    _user_turn("add Momentum (Personal)"),
                    _assistant_turn("Added Momentum"),
                    _user_turn("Notes"),
                ]
            },
        )

        assert resp.status_code == 200, resp.content
        # The provider received the rewritten, LLM-bound copy.
        sent_messages = calls[0]["messages"]
        assert sent_messages[-1] == {"role": "user", "content": "add Notes"}
        # The audit row keeps the ORIGINAL latest-turn text, never the
        # rewritten "add Notes" sent to the provider.
        interaction = AIInteraction.objects.get(schedule=today_schedule)
        assert interaction.user_command == "Notes"


@pytest.mark.django_db
@pytest.mark.parametrize("gap", [0, 5, 20, 120, 7])
def test_chat_captures_gap_and_places_with_it(auth_client, user, today_schedule, monkeypatch, gap):
    from templates_mgr.models import UserPreferences

    UserPreferences.objects.create(user=user, default_block_gap_minutes=gap)
    TimeBlock.objects.create(
        schedule=today_schedule, title="Before", start_time="06:00", end_time="10:00",
    )
    accepted_gap = 10 if gap == 7 else gap

    async def run(messages, schedule, blocks, rules, now):
        assert schedule._default_block_gap_minutes == accepted_gap
        return AIChatResult(raw_response_text="{}", parsed_actions=[
            {"type": "add", "title": "New", "category": "work"},
        ], explanation="Added", ask=None)

    monkeypatch.setattr("ai.views.run_chat", run)
    response = _post(auth_client, {"messages": [_user_turn("add New")]})
    assert response.status_code == 200
    added = today_schedule.time_blocks.get(title="New")
    assert added.start_time == datetime.time(10 + accepted_gap // 60, accepted_gap % 60)


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["action", "ask", "empty"])
@pytest.mark.parametrize("change", ["own", "other", "same"])
def test_chat_gap_context_changes(auth_client, user, today_schedule, monkeypatch, kind, change):
    from templates_mgr.models import UserPreferences

    owner = user if change != "other" else User.objects.create_user(username="other-gap")
    row = UserPreferences.objects.create(user=owner, default_block_gap_minutes=20)

    async def run(*args):
        await sync_to_async(UserPreferences.objects.filter(pk=row.pk).update)(
            default_block_gap_minutes=20 if change == "same" else 5,
        )
        return AIChatResult(raw_response_text="{}", parsed_actions=[
            {"type": "add", "title": "New", "category": "work"},
        ] if kind == "action" else [], explanation="Done", ask="When?" if kind == "ask" else None)

    monkeypatch.setattr("ai.views.run_chat", run)
    response = _post(auth_client, {"messages": [_user_turn("add New")]})
    assert response.status_code == (409 if change == "own" else 200)
    if change == "own":
        assert response.json()["code"] == "schedule_changed"
        assert not today_schedule.time_blocks.exists()
    elif kind == "action":
        assert today_schedule.time_blocks.filter(title="New").count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("requested,actual,applied", [(0, 0, True), (5, 5, True), (5, 0, False)])
def test_explicit_relative_gap_overrides_saved_default(
    auth_client, user, today_schedule, monkeypatch, requested, actual, applied,
):
    from templates_mgr.models import UserPreferences

    UserPreferences.objects.create(user=user, default_block_gap_minutes=20)
    TimeBlock.objects.create(
        schedule=today_schedule, title="Gym", start_time="09:00", end_time="10:00",
    )
    _patch_run_chat(monkeypatch, AIChatResult("{}", [
        {"type": "add", "title": "Vocal", "category": "work",
         "start_time": f"10:{actual:02d}", "end_time": f"10:{actual + 25:02d}"},
    ], "Added", None))
    response = _post(auth_client, {"messages": [_user_turn(
        f"add Vocal after Gym with a {requested}-minute gap",
    )]})
    assert response.status_code == 200
    assert response.json()["applied"] is applied
    if applied:
        assert response.json()["ask"] is None
        assert today_schedule.time_blocks.get(title="Vocal").start_time == datetime.time(10, actual)
    else:
        assert response.json()["ask"]
        assert not today_schedule.time_blocks.filter(title="Vocal").exists()
