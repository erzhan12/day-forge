"""Chat turns started by the "Add to day" button (feature 0130)."""

import asyncio
import datetime
import json
import uuid
from types import SimpleNamespace

import pytest
from ai import service
from ai.models import PendingIntent
from ai.service import AIChatResult, AIProviderError
from schedules.categories import ordered_categories
from schedules.models import BlockTaskLink, Schedule, TimeBlock

pytestmark = pytest.mark.django_db

DAY = "2027-01-15"
URL = f"/api/ai/schedules/{DAY}/chat/"
HABIT = "0f2a4c1e-1111-4222-8333-444455556666"


def source(title="Pay rent", provider="todoist", item="8bXyz_1"):
    return {"provider": provider, "id": item, "title": title}


def add(title="Pay rent", start="14:00", end="14:30", category="personal"):
    return {
        "type": "add",
        "title": title,
        "category": category,
        "start_time": start,
        "end_time": end,
    }


def result(actions=(), ask=None, decision="new", **extra):
    return AIChatResult("{}", list(actions), "Model text.", ask, intent_decision=decision, **extra)


@pytest.fixture
def provider(monkeypatch):
    calls = []
    state = SimpleNamespace(calls=calls, result=result([add()]))

    async def run(messages, *args, **kwargs):
        calls.append((messages, kwargs))
        if isinstance(state.result, Exception):
            raise state.result
        return state.result

    monkeypatch.setattr("ai.views.run_chat", run)
    return state


@pytest.fixture
def day(user):
    ordered_categories(user)
    return Schedule.objects.create(user=user, date=DAY, status=Schedule.Status.ACTIVE)


def block(schedule, title, start, end, **extra):
    return TimeBlock.objects.create(
        schedule=schedule,
        title=title,
        category="work",
        start_time=datetime.time.fromisoformat(start),
        end_time=datetime.time.fromisoformat(end),
        **extra,
    )


def send(client, text='Add "Pay rent" to the day', *, messages=None, ref=None, **extra):
    revision = Schedule.objects.filter(date=DAY).values_list("revision", flat=True).first() or 0
    body = {
        "request_id": str(uuid.uuid4()),
        "expected_revision": revision,
        "messages": messages or [{"role": "user", "content": text}],
        **extra,
    }
    if ref:
        body.update(pending_intent_id=ref["id"], pending_intent_version=ref["version"])
    return client.post(URL, json.dumps(body), content_type="application/json"), body


def test_one_add_creates_a_linked_block_and_replay_adds_no_second(auth_client, day, provider):
    response, body = send(auth_client, source_task=source())
    data = response.json()
    assert response.status_code == 200, response.content
    created = TimeBlock.objects.get()
    assert data["task_links"] == [
        {
            "block_id": created.pk,
            "provider": "todoist",
            "external_id": "8bXyz_1",
            "sync": "synced",
            "sync_reason": None,
        }
    ]
    assert data["explanation"] == "Model text." and data["pending_intent"] is None
    again = auth_client.post(URL, json.dumps(body), content_type="application/json")
    assert again.content == response.content
    assert TimeBlock.objects.count() == BlockTaskLink.objects.count() == 1


def test_an_ordinary_add_has_no_link(auth_client, day, provider):
    assert send(auth_client)[0].json()["task_links"] == []
    assert not BlockTaskLink.objects.exists()


@pytest.mark.parametrize(
    "model",
    [
        result([], ask="When?"),
        result([], decision="read"),
        result([], decision="cancel"),
        result([add("One"), add("Two", "15:00", "15:30")]),
        result([{"type": "remove", "task_id": None}]),
        result(
            [],
            ask="Remove Meeting?",
            pending_actions=[
                {
                    "type": "remove",
                    "task_id": 1,
                    "target_ids": [1],
                    "known_fields": {},
                    "missing_fields": ["confirmation"],
                }
            ],
        ),
    ],
)
def test_anything_but_one_add_places_the_item_title(auth_client, day, provider, model):
    meeting = block(day, "Meeting", "09:00", "10:00")
    for action in model.parsed_actions:
        if action["type"] == "remove":
            action["task_id"] = meeting.pk
    provider.result = model
    response, _ = send(auth_client, source_task=source())
    data = response.json()
    assert response.status_code == 200 and data["applied"] is True and data["ask"] is None
    assert data["pending_intent"] is None and not PendingIntent.objects.exists()
    assert sorted(b["title"] for b in data["blocks"]) == ["Meeting", "Pay rent"]
    assert len(data["task_links"]) == 1
    assert data["explanation"] == "Added Pay rent."


def test_extra_edits_beside_the_add_are_dropped(auth_client, day, provider):
    meeting = block(day, "Meeting", "09:00", "10:00")
    provider.result = result([{"type": "remove", "task_id": meeting.pk}, add("Rent")])
    data = send(auth_client, source_task=source())[0].json()
    assert [b["title"] for b in data["blocks"]] == ["Meeting", "Rent"]
    assert data["explanation"] == "Added Rent."


@pytest.mark.parametrize(
    "title", ["Read after dinner", "Отменить подписку", "yes", "Call before 5?"]
)
def test_a_title_is_never_read_as_a_command(auth_client, day, provider, title):
    block(day, "dinner", "18:00", "19:00")
    provider.result = result([add(title[:200], "10:00", "10:30")])
    # A model that renames the block must not trip the relative guard either.
    provider.result.parsed_actions[0]["title"] = title + " (30m)"
    data = send(auth_client, f'Add "{title}" to the day', source_task=source(title))[0].json()
    assert data["applied"] is True and len(data["task_links"]) == 1


def test_only_the_button_message_reaches_the_provider(auth_client, day, provider):
    history = [
        {"role": "user", "content": "Add Gym"},
        {"role": "assistant", "content": "Added."},
        {"role": "user", "content": 'Add "Gym" to the day'},
    ]
    provider.result = result([add("Gym")])
    data = send(auth_client, messages=history, source_task=source("Gym"))[0].json()
    assert data["applied"] is True, "the replay guard must not see a repeat"
    assert provider.calls == [([history[-1]], {"source_turn": True})]


def test_a_conflict_asks_and_the_answer_links_the_block(auth_client, day, provider):
    block(day, "Meeting", "14:00", "15:00")
    block(day, "dinner", "18:00", "19:00")
    text = 'Add "Read after dinner" to the day'
    provider.result = result([add("Reading")])
    first, _ = send(
        auth_client, text, source_task=source("Read after dinner", "habitica", HABIT)
    )
    assert first.json()["ask"] and first.json()["applied"] is False
    row = PendingIntent.objects.get()
    assert row.source_task == {"provider": "habitica", "id": HABIT}
    assert first.json()["pending_intent"]["source_task"] == row.source_task
    assert [item["type"] for item in row.items] == ["add"]
    # 16:00 is before dinner: the title's own "after" must not reject it.
    provider.result = result([add("Reading", "16:00", "16:30")], decision="continue")
    messages = [
        {"role": "user", "content": text},
        {"role": "assistant", "content": first.json()["ask"], "is_ask": True},
        {"role": "user", "content": "16:00"},
    ]
    answered, _ = send(auth_client, messages=messages, ref=first.json()["pending_intent"])
    data = answered.json()
    assert answered.status_code == 200 and data["applied"] is True, data
    assert [link["external_id"] for link in data["task_links"]] == [HABIT]


def untimed(duration=None, category="personal"):
    action = {"type": "add", "title": "Pay rent", "category": category}
    return {**action, "duration_minutes": duration} if duration else action


def no_slot_question(client, provider, day, action, hole_end="15:15", **extra):
    """Leave one hole from 15:00 that is too short, with the gaps, for the add."""
    block(day, "Meeting", "06:00", "15:00")
    block(day, "Call", hole_end, "23:00")
    provider.result = result([action])
    response, _ = send(client, **extra)
    data = response.json()
    assert "shorter duration" in data["ask"], data
    return data["pending_intent"]


@pytest.mark.parametrize("from_button", [True, False])
@pytest.mark.parametrize("model_duration", [None, 15, 25, 30])
@pytest.mark.parametrize("category", ["personal", "health"])
def test_no_slot_answer_may_name_another_duration(
    auth_client, day, provider, from_button, model_duration, category
):
    extra = {"source_task": source()} if from_button else {}
    ref = no_slot_question(auth_client, provider, day, untimed(model_duration), **extra)
    saved = PendingIntent.objects.get().items[0]
    assert saved["known_fields"]["duration_minutes"] == (model_duration or 25)
    assert "duration_minutes" in saved["missing_fields"]
    provider.result = result(
        [add(start="15:00", end="15:15", category=category)], decision="continue"
    )
    answered, _ = send(auth_client, "at 15:00 for 15 minutes", ref=ref)
    data = answered.json()
    assert answered.status_code == 200 and data["pending_intent"] is None, data
    created = TimeBlock.objects.get(title="Pay rent")
    assert (created.category, str(created.end_time)) == ("personal", "15:15:00")
    assert len(data["task_links"]) == from_button
    # A changed category makes the model's own text unreliable.
    assert data["explanation"] == (
        "Model text." if category == "personal" else "Added Pay rent."
    )


def test_a_shorter_duration_alone_searches_again_and_keeps_one_question(
    auth_client, day, provider
):
    ref = no_slot_question(
        auth_client, provider, day, untimed(60), hole_end="15:40", source_task=source()
    )
    provider.result = result([untimed(45)], decision="continue")
    second, _ = send(auth_client, "45 minutes", ref=ref)
    data = second.json()
    assert second.status_code == 200 and data["applied"] is False, data
    items = PendingIntent.objects.get(state="open").items
    assert [item["known_fields"]["duration_minutes"] for item in items] == [45]
    assert "duration_minutes" in items[0]["missing_fields"]
    provider.result = result([untimed(15)], decision="continue")
    third, _ = send(auth_client, "15 minutes", ref=data["pending_intent"])
    assert third.json()["applied"] is True, third.json()
    created = TimeBlock.objects.get(title="Pay rent")
    minutes = (created.end_time.hour * 60 + created.end_time.minute) - (
        created.start_time.hour * 60 + created.start_time.minute
    )
    assert minutes == 15 and BlockTaskLink.objects.count() == 1


def test_no_slot_answer_cannot_add_something_else(auth_client, day, provider):
    ref = no_slot_question(auth_client, provider, day, untimed(30))
    for actions in (
        [add("Other", "15:00", "15:15")],
        [add(), add(start="15:00", end="15:15")],
    ):
        provider.result = result(actions, decision="continue")
        answered, _ = send(auth_client, "at 15:00", ref=ref)
        assert answered.status_code == 409, answered.json()
        assert answered.json()["code"] == "pending_intent_scope"
    assert not TimeBlock.objects.filter(title__in=["Pay rent", "Other"]).exists()


def test_a_conflict_answer_may_name_another_duration(auth_client, day, provider):
    ref = open_question(auth_client, provider, day)["pending_intent"]
    provider.result = result([add(start="16:00", end="16:15")], decision="continue")
    answered, _ = send(auth_client, "at 16:00 for 15 minutes", ref=ref)
    assert answered.json()["applied"] is True, answered.json()
    created = TimeBlock.objects.get(title="Pay rent")
    assert (str(created.start_time), str(created.end_time)) == ("16:00:00", "16:15:00")


def test_the_saved_duration_alone_takes_the_next_free_slot(auth_client, day, provider):
    ref = open_question(auth_client, provider, day)["pending_intent"]
    provider.result = result([untimed(30)], decision="continue")
    answered, _ = send(auth_client, "any free time", ref=ref)
    assert answered.json()["applied"] is True, answered.json()
    assert BlockTaskLink.objects.count() == 1


@pytest.mark.parametrize("timed", [True, False])
def test_equal_titles_are_matched_by_duration(auth_client, day, provider, timed):
    block(day, "Meeting", "06:00", "15:00")
    block(day, "Call", "15:50", "23:00")
    provider.result = result([untimed(100), untimed(50)])
    first, _ = send(auth_client, "two rents")
    saved = PendingIntent.objects.get().items
    assert [item["known_fields"]["duration_minutes"] for item in saved] == [100, 50]
    provider.result = result(
        [add(start="15:00", end="15:50") if timed else untimed(50)], decision="continue"
    )
    answered, _ = send(auth_client, "the short one", ref=first.json()["pending_intent"])
    assert answered.status_code == 200, answered.json()
    left = PendingIntent.objects.get(state="open").items
    assert sorted(item["known_fields"]["duration_minutes"] for item in left) == (
        [100] if timed else [50, 100]
    )


def open_question(client, provider, day):
    block(day, "Meeting", "14:00", "15:00")
    provider.result = result([add()])
    response, _ = send(client, source_task=source())
    assert response.json()["pending_intent"], response.content
    return response.json()


@pytest.mark.parametrize("case", ["cancel", "new"])
def test_cancel_or_a_new_command_drops_the_link(auth_client, day, provider, case):
    first = open_question(auth_client, provider, day)
    if case == "cancel":
        send(auth_client, "cancel", ref=first["pending_intent"], intent_action="cancel")
    provider.result = result([add("Lunch", "12:00", "12:30")])
    ref = first["pending_intent"] if case == "new" else None
    data = send(auth_client, "Add Lunch at 12", ref=ref)[0].json()
    assert data["applied"] is True and data["task_links"] == []


def test_a_reply_with_a_relation_is_still_checked(auth_client, day, provider):
    first = open_question(auth_client, provider, day)
    provider.result = result([add(start="09:00", end="09:30")], decision="continue")
    messages = [
        {"role": "user", "content": 'Add "Pay rent" to the day'},
        {"role": "assistant", "content": first["ask"], "is_ask": True},
        {"role": "user", "content": "after Meeting"},
    ]
    data = send(auth_client, messages=messages, ref=first["pending_intent"])[0].json()
    assert data["applied"] is False and "after Meeting" in data["ask"]
    assert PendingIntent.objects.get(state="open").source_task["id"] == "8bXyz_1"


def test_an_item_already_in_the_day_makes_no_provider_call(auth_client, day, provider):
    send(auth_client, source_task=source())
    data = send(auth_client, source_task=source())[0].json()
    assert len(provider.calls) == 1 and TimeBlock.objects.count() == 1
    assert data["applied"] is False and "already in your day" in data["explanation"]


def test_adding_again_after_deletion_reuses_the_row(auth_client, day, provider):
    send(auth_client, source_task=source())
    link = BlockTaskLink.objects.get()
    TimeBlock.objects.get().delete()
    data = send(auth_client, source_task=source())[0].json()
    assert BlockTaskLink.objects.get().pk == link.pk and len(data["task_links"]) == 1


def test_a_provider_failure_links_nothing(auth_client, day, provider):
    provider.result = AIProviderError("down")
    assert send(auth_client, source_task=source())[0].status_code >= 500
    provider.result = result([add()])
    assert len(send(auth_client, source_task=source())[0].json()["task_links"]) == 1


@pytest.mark.parametrize(
    "bad",
    [
        "x",
        {"provider": "todoist", "id": "1"},
        source(provider="notion"),
        source(provider=["todoist"]),
        source(item="../1"),
        source(provider="habitica"),
        source(item=5),
        source(title=" "),
        source(title="x" * 256),
        {**source(), "extra": 1},
    ],
)
def test_invalid_source_is_rejected_before_any_work(auth_client, provider, bad):
    response, _ = send(auth_client, source_task=bad)
    assert response.status_code == 400 and "source_task" in response.json()["errors"]
    assert not provider.calls and not Schedule.objects.exists()


def test_source_cannot_answer_a_question(auth_client, day, provider):
    ref = {"id": str(uuid.uuid4()), "version": 1}
    assert send(auth_client, source_task=source(), ref=ref)[0].status_code == 400


def test_calendar_titles_do_not_mask_the_item_title(day, monkeypatch):
    day.refresh_from_db()
    sent = []

    async def complete(config, messages, purpose):
        sent.append(messages)
        return json.dumps({"actions": [], "explanation": "ok", "ask": None})

    async def config(purpose):
        return None

    monkeypatch.setattr(service, "_complete_llm_json", complete)
    monkeypatch.setattr(service, "_resolve_config_or_fail", config)
    gym = TimeBlock(
        id=1, schedule=day, title="Gym", category="work", origin="calendar",
        start_time=datetime.time(9), end_time=datetime.time(10),
    )
    text = 'Add "Gym bag" to the day'
    for source_turn in (True, False):
        asyncio.run(
            service.run_chat(
                [{"role": "user", "content": text}], day, [gym], [],
                datetime.datetime(2027, 1, 15, 8), source_turn=source_turn,
            )
        )
    assert sent[0][-1]["content"] == text
    assert "Gym" not in sent[1][-1]["content"]
    assert "Gym" not in sent[0][1]["content"], "the day itself stays masked"
