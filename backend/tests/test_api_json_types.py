"""No JSON body may turn into a 500 (#103, #119, #121, #161, #468).

Every ``/api/`` route is asked which write methods it accepts. Each accepted
pair needs an entry in ``SAMPLES`` or ``NO_BODY``, so a new endpoint fails here
until it has one. A sample body must first succeed; otherwise its changed
copies could all stop at an earlier check and prove nothing.
"""

import datetime
import json
import re
from types import SimpleNamespace

import pytest
from ai.models import PendingIntent
from ai.service import AIChatResult, AIDraftResult
from analytics.models import DailyReview
from calendar_sync.models import TravelRule
from cryptography.fernet import Fernet
from django.core.cache import cache
from django.db import transaction
from django.test import Client
from django.urls import get_resolver
from django.utils import timezone
from habit_reward_sync.models import HabitRewardAccount
from habitica_sync.models import HabiticaAccount
from habitica_sync.service import PairableItem
from schedules.categories import ordered_categories
from schedules.models import Schedule, TimeBlock
from schedules.task_links import link_block
from templates_mgr.models import Rule, Template
from whoop_sync.models import WhoopAccount

DAY = "2027-01-05"
EMPTY_DAY = "2027-01-06"
UUID = "0d1c2b3a-0000-4000-8000-000000000001"

# JSON text, not Python values: a lone surrogate, a number past int()'s digit
# limit and very deep nesting have no safe Python form.
BAD_JSON = [
    "null",
    "true",
    "-1",
    "1.5",
    "1e999",
    "NaN",
    str(2**63 - 1),
    str(-(2**63)),
    str(10**30),
    "1" * 5000,
    '""',
    r'"\u0000"',
    r'"\ud800"',
    '"' + "x" * 5000 + '"',
    "[]",
    "[1]",
    "[null]",
    "[{}]",
    "{}",
    '{"a": 1}',
    r'{"\ud800": 1}',
]
DEEP_JSON = "[" * 45_000 + "]" * 45_000

BLOCK = {"title": "Walk", "start_time": "12:00", "end_time": "12:30", "category": "personal"}
TEMPLATE = {"name": "Day", "type": "weekend", "blocks": [BLOCK]}
TRAVEL_RULE = {
    "keyword": "office",
    "calendar_name": "Work",
    "travel_there_minutes": 10,
    "travel_back_minutes": 10,
    "category": "work",
    "order": 1,
}
CHAT = {
    "messages": [
        {"role": "user", "content": "Add a walk"},
        {"role": "assistant", "content": "When?"}
        | {"is_ask": True, "is_error": False, "applied_add_block_ids": [1]},
        {"role": "user", "content": "At noon"},
    ],
    "expected_revision": 0,
    "request_id": UUID,
}


def _samples(ids: SimpleNamespace) -> dict:
    """A valid body per (url name, method); a list when one body cannot hold all fields."""
    return {
        ("create_block", "POST"): BLOCK | {"expected_revision": 0},
        ("create_block_from_event", "POST"): BLOCK | {"expected_revision": 0},
        ("block_detail", "PATCH"): BLOCK
        | {"is_completed": True, "sort_order": 0, "expected_revision": 0},
        ("block_detail", "DELETE"): {"expected_revision": 0},
        ("sync_block_task", "POST"): {"retry": True},
        ("reorder_blocks", "POST"): {
            "updates": [
                {"id": ids.block, "start_time": "10:00", "end_time": "11:00", "sort_order": 0}
            ],
            "expected_revision": 0,
        },
        ("restore_blocks", "POST"): {
            "blocks": [
                BLOCK
                | {"id": ids.block, "is_completed": False, "sort_order": 0, "restore_proof": None}
            ],
            "expected_revision": 0,
        },
        ("schedule_settings", "PATCH"): {
            "day_start": "06:00",
            "day_end": "22:00",
            "time_zone": "UTC",
            "planning_lead_minutes": 30,
            "planning_morning_time": "08:00",
        },
        ("templates_collection", "POST"): TEMPLATE,
        ("template_detail", "PUT"): TEMPLATE | {"type": "weekday"},
        ("rules_collection", "POST"): {"text": "Rest", "is_active": True, "priority": 1},
        ("rule_detail", "PATCH"): {"text": "Rest", "is_active": True, "priority": 1},
        ("rules_swap", "POST"): {"a": ids.rules[0], "b": ids.rules[1]},
        ("user_preferences", "PATCH"): {
            "theme": "classic",
            "chat_suggestions": ["Plan"],
            "default_block_gap_minutes": 10,
        },
        ("categories_collection", "POST"): {"label": "Garden", "color_id": ids.color},
        ("category_detail", "PATCH"): {
            "label": "Garden",
            "color_id": ids.color,
            "is_new_block_default": True,
        },
        ("categories_swap", "POST"): {"a": ids.categories[0], "b": ids.categories[1]},
        ("travel_rules_collection", "POST"): TRAVEL_RULE,
        ("travel_rule_detail", "PATCH"): TRAVEL_RULE,
        ("travel_rules_swap", "POST"): {"a": ids.travel_rules[0], "b": ids.travel_rules[1]},
        ("caldav_account", "POST"): {
            "apple_id": "user@example.com",
            "password": UUID,
            "base_url": "https://caldav.icloud.com",
        },
        ("todoist_account", "POST"): {"token": "synthetic"},
        ("habitica_account", "POST"): {"api_user_id": UUID, "api_token": UUID},
        ("habit_reward_account", "POST"): {"api_key": "synthetic"},
        ("habit_reward_links", "POST"): {"task_id": UUID, "habit_id": 5},
        ("habit_reward_steps", "POST"): {"goal": 3000, "habit_id": 5},
        ("ai_generate_draft", "POST"): {"expected_revision": 0},
        ("ai_chat", "POST"): [
            CHAT,
            CHAT | {"source_task": {"provider": "todoist", "id": "8bXyz1", "title": "Pay rent"}},
            CHAT
            | {
                "pending_intent_id": ids.intent,
                "pending_intent_version": 1,
                "intent_action": "cancel",
            },
        ],
        ("mark_reviewed", "POST"): {"notes": "Good", "expected_revision": 0},
        ("update_review_notes", "PATCH"): {"notes": "Good"},
        ("update_schedule_notes", "PATCH"): {"notes": "Good"},
    }


# Write methods that never read a body.
NO_BODY = {
    ("template_detail", "DELETE"),
    ("rule_detail", "DELETE"),
    ("category_detail", "DELETE"),
    ("travel_rule_detail", "DELETE"),
    ("export_token", "POST"),
    ("export_token", "DELETE"),
    ("caldav_account", "DELETE"),
    ("gcal_account_detail", "DELETE"),
    ("todoist_account", "DELETE"),
    ("todoist_complete", "POST"),
    ("habitica_account", "DELETE"),
    ("habitica_complete", "POST"),
    ("habit_reward_account", "DELETE"),
    ("habit_reward_link", "DELETE"),
    ("habit_reward_resume", "POST"),
}

PAIRS = sorted(_samples(SimpleNamespace(
    block=0, rules=[0, 0], categories=[0, 0], travel_rules=[0, 0], color="", intent=""
)))


def _api_routes() -> dict[str, str]:
    # An include() has no name, and two routes with one name would hide each other.
    routes = [
        (getattr(pattern, "name", None), str(pattern.pattern))
        for pattern in get_resolver().url_patterns
        if str(pattern.pattern).startswith("api/")
    ]
    names = [name for name, _ in routes]
    assert None not in names and len(set(names)) == len(names)
    return dict(routes)


@pytest.fixture
def world(user, settings, monkeypatch):
    """One user with a row behind every route, and providers that always agree."""
    for name in ("CALDAV", "TODOIST", "HABITICA", "HABIT_REWARD"):
        setattr(settings, f"{name}_ENCRYPTION_KEY", Fernet.generate_key().decode())
    settings.HABITICA_CLIENT_ID = f"{UUID}-dayforge"
    for app in ("calendar_sync", "todoist_sync", "habitica_sync"):
        monkeypatch.setattr(f"{app}.service.verify_credentials", lambda *args, **kwargs: None)
    monkeypatch.setattr("whoop_sync.service.is_configured", lambda: True)
    monkeypatch.setattr(
        "habitica_sync.service.fetch_pairable_items",
        lambda account: [PairableItem(id=UUID, title="Read", type="daily")],
    )

    async def chat(*args, **kwargs):
        return AIChatResult("{}", [], "Nothing to change.", None)

    async def draft(*args, **kwargs):
        action = {"type": "add"} | BLOCK
        return AIDraftResult(
            raw_response_text="{}", parsed_actions=[action], explanation="Draft"
        )

    monkeypatch.setattr("ai.views.run_chat", chat)
    monkeypatch.setattr("ai.views.run_draft", draft)

    categories = ordered_categories(user)
    schedule = Schedule.objects.create(user=user, date=DAY, status=Schedule.Status.ACTIVE)
    block = TimeBlock.objects.create(
        schedule=schedule,
        title="Read",
        start_time=datetime.time(10, 0),
        end_time=datetime.time(11, 0),
        category="personal",
    )
    link_block(schedule, block, "todoist", "8bXyz_1")
    intent = PendingIntent.objects.create(
        user=user,
        schedule=schedule,
        revision=0,
        context_fingerprint="x",
        source_message="Add a walk",
        question="When?",
        expires_at=timezone.now() + datetime.timedelta(minutes=15),
    )
    template = Template.objects.create(user=user, name="Work", type="weekday", blocks=[BLOCK])
    rules = [Rule.objects.create(user=user, text=text, priority=i) for i, text in enumerate("ab")]
    travel = [TravelRule.objects.create(user=user, keyword=word) for word in "ab"]
    review = DailyReview.objects.create(
        schedule=Schedule.objects.create(user=user, date="2027-01-04")
    )
    HabiticaAccount.objects.create(user=user, api_user_id=UUID, api_token_encrypted=b"x")
    HabitRewardAccount.objects.create(user=user, api_key_encrypted=b"x")
    WhoopAccount.objects.create(user=user)
    return SimpleNamespace(
        block=block.pk,
        rules=[row.pk for row in rules],
        categories=[row.pk for row in categories[:2]],
        travel_rules=[row.pk for row in travel],
        color=categories[0].color_id,
        intent=str(intent.pk),
        paths={
            "block_detail": block.pk,
            "sync_block_task": block.pk,
            "template_detail": template.pk,
            "rule_detail": rules[0].pk,
            "category_detail": categories[0].pk,
            "travel_rule_detail": travel[0].pk,
            "update_review_notes": review.pk,
        },
    )


@pytest.fixture
def client(user):
    client = Client(raise_request_exception=False)
    client.force_login(user)
    return client


def _url(name: str, route: str, paths: dict) -> str:
    day = EMPTY_DAY if name == "ai_generate_draft" else DAY
    route = route.replace("<str:date>", day).replace("<str:task_id>", "abc")
    return "/" + re.sub(r"<int:\w+>", str(paths.get(name, 1)), route)


def _changed(value, path=()):
    """Copies of a JSON value with one part replaced: ``(path, JSON text)``."""
    for bad in BAD_JSON:
        yield path, bad
    if isinstance(value, dict):
        for key, item in value.items():
            rest = {name: other for name, other in value.items() if name != key}
            head = json.dumps(rest)[:-1] + (", " if rest else "")
            for where, text in _changed(item, (*path, key)):
                yield where, f"{head}{json.dumps(key)}: {text}}}"
    elif isinstance(value, list):
        for index, item in enumerate(value):
            for where, text in _changed(item, (*path, index)):
                parts = [json.dumps(other) for other in value]
                parts[index] = text
                yield where, f"[{', '.join(parts)}]"


def _send(client, method, url, body):
    """One request whose writes are undone, so that every body meets the same state."""
    cache.clear()
    with transaction.atomic():
        response = client.generic(method, url, body, content_type="application/json")
        transaction.set_rollback(True)
    return response


def test_every_write_endpoint_is_listed(client, world):
    answers = {
        (name, method): _send(client, method, _url(name, route, world.paths), "{")
        for name, route in _api_routes().items()
        for method in ("POST", "PUT", "PATCH", "DELETE")
    }
    accepted = {pair for pair, answer in answers.items() if answer.status_code != 405}
    assert accepted == set(PAIRS) | NO_BODY
    assert not [pair for pair in NO_BODY if b"Invalid JSON" in answers[pair].content]


@pytest.mark.parametrize(("name", "method"), PAIRS)
def test_wrong_json_never_gives_500(client, world, name, method):
    url = _url(name, _api_routes()[name], world.paths)
    samples = _samples(world)[name, method]
    failures = []
    for sample in samples if isinstance(samples, list) else [samples]:
        valid = _send(client, method, url, json.dumps(sample))
        assert 200 <= valid.status_code < 300, valid.content
        for path, body in [*_changed(sample), ((), DEEP_JSON)]:
            response = _send(client, method, url, body)
            if response.status_code >= 500:
                failures.append((path, body[:200], response.status_code, response.content[-200:]))
    assert not failures


@pytest.mark.django_db
def test_wrong_login_json_never_gives_500():
    client = Client(raise_request_exception=False)
    failures = [
        (path, body[:100])
        for path, body in [*_changed({"username": "a", "password": "b"}), ((), DEEP_JSON)]
        if _send(client, "POST", "/accounts/login/", body).status_code != 200
    ]
    assert not failures
