"""Unit tests for ``ai.confirmation`` (YER-230). Pure module, no DB."""

import datetime

import pytest
from ai.confirmation import (
    confirmed_pending_adds,
    explicit_time_notes,
    is_confirmation,
    is_confirmation_title,
)


@pytest.mark.parametrize(
    "text",
    [
        "yes",
        "Yes!",
        "yep",
        "sure",
        "ok",
        "OK.",
        "okay",
        "anyway",
        "add anyway",
        "add anywhay",
        "Add it anyway, please",
        "yes add it",
        "go ahead",
        "да",
        "ок",
        "давай",
        "добавь всё равно",
        "всё равно",
        "все равно",
        "go ahaed",
        "yes, go",
        "ok fine",
        "fine, add it",
    ],
)
def test_confirmations(text):
    assert is_confirmation(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "no",
        "add",
        "please",
        "Add Walk at 14:00",
        "yes but at 21:00",
        "add English at 2005 - 2030",
        "English",
        "not anyway",
        "what is anyway?",
        "yes yes yes yes yes yes yes",
        "anyhow",
        "add IT",
        "do it",
        "go",
        "Fine!",
        "ahead",
        "равно",
        "add Go",
        "add fine",
        "ahead go",
        "равно всё",
    ],
)
def test_not_confirmations(text):
    assert not is_confirmation(text)


@pytest.mark.parametrize(
    "title", ["anyway", "Anyway", "Yes", "ok", "Add anyway", "Go", "Fine", "Равно"]
)
def test_confirmation_titles(title):
    assert is_confirmation_title(title)


@pytest.mark.parametrize("title", ["English[4]", "Gym", "", "Yes Theory", "IT", "Add it"])
def test_real_titles(title):
    assert not is_confirmation_title(title)


def _pending(**known):
    return {
        "type": "add",
        "task_id": None,
        "target_ids": [],
        "known_fields": {
            "title": "English[4]",
            "category": "personal",
            "start_time": "20:05",
            "end_time": "20:30",
            **known,
        },
        "missing_fields": ["confirmation"],
    }


def test_complete_pending_add_becomes_executable():
    assert confirmed_pending_adds([_pending()]) == [
        {
            "type": "add",
            "title": "English[4]",
            "category": "personal",
            "start_time": "20:05",
            "end_time": "20:30",
        }
    ]


def test_known_duration_is_not_copied_into_the_action():
    assert "duration_minutes" not in confirmed_pending_adds([_pending(duration_minutes=25)])[0]


@pytest.mark.parametrize(
    "items",
    [
        [],
        [{**_pending(), "missing_fields": ["end_time", "start_time"]}],
        [{**_pending(), "type": "update", "task_id": 3, "target_ids": [3]}],
        [{**_pending(), "known_fields": {"title": "Gym", "category": "health"}}],
        [_pending(), {**_pending(), "missing_fields": ["category"]}],
    ],
)
def test_incomplete_or_non_add_scope_needs_the_provider(items):
    assert confirmed_pending_adds(items) is None


class _Block:
    def __init__(self, title, start, end, origin="manual"):
        self.title = title
        self.start_time = datetime.time.fromisoformat(start)
        self.end_time = datetime.time.fromisoformat(end)
        self.origin = origin


_DAY = datetime.date(2026, 12, 7)
_NOW = datetime.datetime(2026, 12, 7, 20, 7)
_ACTION = {"type": "add", "title": "English[4]", "start_time": "20:05", "end_time": "20:30"}


def test_past_start_and_missing_gap_are_soft_notes():
    blocks = [_Block("English[3]", "18:00", "18:25"), _Block("Music", "20:30", "21:00")]
    notes = explicit_time_notes([_ACTION], blocks, schedule_date=_DAY, now_local=_NOW, gap=10)
    assert notes == ["20:05 has already started", "no 10-minute gap before Music"]


def test_gap_after_previous_block_and_private_title():
    blocks = [_Block("Doctor", "19:00", "20:00", origin="calendar")]
    notes = explicit_time_notes(
        [_ACTION], blocks, schedule_date=_DAY + datetime.timedelta(days=1), now_local=_NOW, gap=10
    )
    assert notes == ["no 10-minute gap after [private block]"]


def test_no_notes_with_room_or_zero_gap():
    blocks = [_Block("Music", "20:45", "21:00")]
    assert (
        explicit_time_notes(
            [_ACTION], blocks, schedule_date=_DAY, now_local=_NOW.replace(hour=19), gap=10
        )
        == []
    )
    blocks = [_Block("Music", "20:30", "21:00")]
    assert (
        explicit_time_notes(
            [_ACTION], blocks, schedule_date=_DAY, now_local=_NOW.replace(hour=19), gap=0
        )
        == []
    )
