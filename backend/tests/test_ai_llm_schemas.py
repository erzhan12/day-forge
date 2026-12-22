"""Shared structured-output schemas (feature 0124)."""

from __future__ import annotations

from typing import Any

import pytest
from ai import schemas
from ai.llm_schemas import (
    CHAT_JSON_SCHEMA,
    DRAFT_JSON_SCHEMA,
    drop_unset_chat_fields,
    output_schema_for_purpose,
)
from ai.pending_intents import FIELDS

_FORBIDDEN_KEYWORDS = {
    "minLength", "maxLength", "minimum", "maximum", "multipleOf", "oneOf", "not",
    "exclusiveMinimum", "exclusiveMaximum", "maxItems", "pattern",
}


def _walk(node: Any):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


@pytest.mark.parametrize("schema", [DRAFT_JSON_SCHEMA, CHAT_JSON_SCHEMA], ids=["draft", "chat"])
class TestProviderLimits:
    def test_every_object_is_closed_and_fully_required(self, schema):
        for node in _walk(schema):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert node["required"] == list(node["properties"])

    def test_no_unsupported_keywords(self, schema):
        for node in _walk(schema):
            assert not (_FORBIDDEN_KEYWORDS & set(node))
            assert node.get("minItems", 0) in {0, 1}

    def test_union_count_within_anthropic_limit(self, schema):
        unions = [n for n in _walk(schema) if "anyOf" in n or isinstance(n.get("type"), list)]
        assert len(unions) <= 1


def test_purpose_mapping():
    assert output_schema_for_purpose("draft").name == "day_forge_draft"
    assert output_schema_for_purpose("draft").schema is DRAFT_JSON_SCHEMA
    assert output_schema_for_purpose("chat").name == "day_forge_chat"
    assert output_schema_for_purpose("chat").schema is CHAT_JSON_SCHEMA


def test_chat_action_keys_match_validators():
    action = CHAT_JSON_SCHEMA["properties"]["actions"]["items"]
    allowed = (
        schemas._ADD_ALLOWED_KEYS | schemas._MOVE_ALLOWED_KEYS | schemas._RESIZE_ALLOWED_KEYS
        | schemas._REMOVE_ALLOWED_KEYS | schemas._UPDATE_ALLOWED_KEYS
    )
    assert set(action["properties"]) == allowed
    assert set(action["properties"]["type"]["enum"]) == schemas.ALLOWED_ACTION_TYPES
    assert set(action["properties"]["changes"]["properties"]) == (
        schemas._UPDATE_CHANGES_ALLOWED_KEYS
    )


def test_pending_keys_match_validator():
    item = CHAT_JSON_SCHEMA["properties"]["pending_actions"]["items"]
    assert set(item["properties"]) == {
        "type", "task_id", "target_ids", "known_fields", "missing_fields"
    }
    assert set(item["properties"]["known_fields"]["properties"]) == FIELDS


def test_draft_action_keys_match_required_fields():
    action = DRAFT_JSON_SCHEMA["properties"]["actions"]["items"]
    assert set(action["required"]) == schemas._REQUIRED_FIELDS["add"] | {"type"}


class TestDropUnsetChatFields:
    def test_keeps_set_values_and_envelope_nulls(self):
        parsed = {
            "ask": None,
            "intent_decision": "new",
            "actions": [{"type": "resize", "task_id": 7, "start_time": "", "end_time": None,
                         "duration_delta_minutes": -5, "duration_minutes": 0,
                         "changes": {"title": "", "category": None}}],
            "pending_actions": None,
        }
        drop_unset_chat_fields(parsed)
        assert parsed == {
            "ask": None,
            "intent_decision": "new",
            "actions": [{"type": "resize", "task_id": 7, "duration_delta_minutes": -5}],
            "pending_actions": None,
        }

    def test_leaves_invalid_shapes_for_the_validators(self):
        parsed = {"actions": ["not-an-action", {"type": "add", "task_id": False,
                                                 "mystery": ""}]}
        drop_unset_chat_fields(parsed)
        assert parsed["actions"] == ["not-an-action", {"type": "add", "task_id": False,
                                                       "mystery": ""}]
        assert drop_unset_chat_fields([1]) == [1]

    def test_pending_unset_target_and_known_fields(self):
        parsed = {"pending_actions": [{"type": "update", "task_id": 0, "target_ids": [3, 4],
                                       "known_fields": {"title": "", "start_time": "10:00"},
                                       "missing_fields": ["task_id"]}]}
        drop_unset_chat_fields(parsed)
        assert parsed["pending_actions"] == [{"type": "update", "target_ids": [3, 4],
                                              "known_fields": {"start_time": "10:00"},
                                              "missing_fields": ["task_id"]}]

    def test_pending_keeps_set_task_id(self):
        parsed = {"pending_actions": [{"type": "update", "task_id": 5, "target_ids": [],
                                       "known_fields": {"duration_minutes": 0},
                                       "missing_fields": ["start_time"]}]}
        drop_unset_chat_fields(parsed)
        assert parsed["pending_actions"] == [{"type": "update", "task_id": 5, "target_ids": [],
                                              "known_fields": {},
                                              "missing_fields": ["start_time"]}]
