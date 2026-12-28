"""Shared JSON Schema documents for LLM structured outputs (feature 0124).

Anthropic (``output_config.format``) and OpenRouter
(``response_format.json_schema`` with ``strict: true``) receive the same dicts.
The documents satisfy both providers:

* every object has ``additionalProperties: false`` and lists every property in
  ``required`` (OpenAI-style strict mode needs that; it also keeps Anthropic's
  optional-parameter count at zero);
* no ``minLength``/``maxLength``/``minimum``/``maximum``/``multipleOf``,
  ``oneOf`` or ``not``, and array ``minItems`` only 0 or 1;
* only one union-typed property (chat ``ask``), well under Anthropic's limit of
  16 union-typed parameters per request.

Because strict mode requires every key, a field that does not apply is sent
as its "unset" value: ``""`` for strings, ``0`` for integers and an all-unset
``changes`` object. :func:`drop_unset_chat_fields` removes those keys before
the existing validators run, so ``ai/schemas.py`` and
``ai/pending_intents.validate_items`` keep their key-presence contract. Length
and range limits live in descriptions; the validators still enforce them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ai.llm_config import Purpose
from ai.pending_intents import FIELDS as PENDING_KNOWN_FIELDS
from ai.schemas import ALLOWED_ACTION_TYPES, MAX_ACTIONS_PER_COMMAND, MAX_DRAFT_ACTIONS

DRAFT_SCHEMA_NAME = "day_forge_draft"
CHAT_SCHEMA_NAME = "day_forge_chat"

_HHMM = "24-hour HH:MM on the 5-minute grid"
_UNSET_STRING = 'Empty string "" when not applicable.'
_UNSET_INT = "0 when not applicable."


@dataclass(frozen=True, slots=True)
class OutputSchema:
    """A named JSON Schema sent to the provider for one completion."""

    name: str
    schema: dict[str, Any]


def _string(description: str) -> dict[str, Any]:
    return {"type": "string", "description": description}


def _integer(description: str) -> dict[str, Any]:
    return {"type": "integer", "description": description}


def _closed_object(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


_DRAFT_ACTION_SCHEMA = _closed_object(
    {
        "type": {"type": "string", "enum": ["add"], "description": "Always add."},
        "title": _string("Block title, at most 255 characters."),
        "start_time": _string(f"Start time, {_HHMM}."),
        "end_time": _string(f"End time, {_HHMM}, after start_time."),
        "category": _string("Category slug from the system prompt."),
    }
)

DRAFT_JSON_SCHEMA: dict[str, Any] = _closed_object(
    {
        "actions": {
            "type": "array",
            "description": f"At most {MAX_DRAFT_ACTIONS} add actions.",
            "items": _DRAFT_ACTION_SCHEMA,
        },
        "explanation": _string("One short sentence."),
    }
)

_UPDATE_CHANGES_SCHEMA = _closed_object(
    {
        "title": _string(f"New title. {_UNSET_STRING}"),
        "category": _string(f"New category slug. {_UNSET_STRING}"),
        "start_time": _string(f"New start time, {_HHMM}. {_UNSET_STRING}"),
        "end_time": _string(f"New end time, {_HHMM}. {_UNSET_STRING}"),
    }
)

_PLACEMENT_DIRECTION = {
    "type": "string",
    "enum": ["", "earlier", "exact", "later"],
    "description": f"Update placement direction. {_UNSET_STRING}",
}

# One wide action object instead of a per-type union: the validators own the
# per-type required keys (``schemas.validate_action_shape``).
_CHAT_ACTION_SCHEMA = _closed_object(
    {
        "type": {"type": "string", "enum": sorted(ALLOWED_ACTION_TYPES)},
        "task_id": _integer(f"Existing block id for move/remove/resize/update. {_UNSET_INT}"),
        "title": _string(f"Title for add. {_UNSET_STRING}"),
        "category": _string(f"Category slug for add. {_UNSET_STRING}"),
        "start_time": _string(f"Start time, {_HHMM}. {_UNSET_STRING}"),
        "end_time": _string(f"End time, {_HHMM}. {_UNSET_STRING}"),
        "duration_minutes": _integer(
            f"Duration for an untimed add or a resize, a multiple of 5. {_UNSET_INT}"
        ),
        "duration_delta_minutes": _integer(
            f"Signed resize delta, a multiple of 5. {_UNSET_INT}"
        ),
        "changes": {
            **_UPDATE_CHANGES_SCHEMA,
            "description": "Fields an update changes. All empty for other action types.",
        },
        "placement_direction": _PLACEMENT_DIRECTION,
    }
)

_PENDING_KNOWN_FIELDS_SCHEMA = _closed_object(
    {
        "title": _string(_UNSET_STRING),
        "category": _string(_UNSET_STRING),
        "start_time": _string(f"{_HHMM}. {_UNSET_STRING}"),
        "end_time": _string(f"{_HHMM}. {_UNSET_STRING}"),
        "duration_minutes": _integer(_UNSET_INT),
        "duration_delta_minutes": _integer(_UNSET_INT),
        "placement_direction": _PLACEMENT_DIRECTION,
    }
)
assert set(_PENDING_KNOWN_FIELDS_SCHEMA["properties"]) == PENDING_KNOWN_FIELDS

_PENDING_ACTION_SCHEMA = _closed_object(
    {
        "type": {"type": "string", "enum": ["add", "remove", "update"]},
        "task_id": _integer(f"Selected existing block id. {_UNSET_INT}"),
        "target_ids": {
            "type": "array",
            "description": "Possible existing block ids. Empty for an add.",
            "items": {"type": "integer"},
        },
        "known_fields": _PENDING_KNOWN_FIELDS_SCHEMA,
        "missing_fields": {
            "type": "array",
            "description": "Fields the user must still choose. At least one.",
            "items": {
                "type": "string",
                "enum": sorted(PENDING_KNOWN_FIELDS | {"task_id", "confirmation"}),
            },
        },
    }
)

CHAT_JSON_SCHEMA: dict[str, Any] = _closed_object(
    {
        "actions": {
            "type": "array",
            "description": f"At most {MAX_ACTIONS_PER_COMMAND} actions to apply now.",
            "items": _CHAT_ACTION_SCHEMA,
        },
        "explanation": _string("One short sentence."),
        "ask": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "description": "One clarifying question, or null when not asking.",
        },
        "intent_decision": {
            "type": "string",
            "enum": ["new", "continue", "cancel", "read"],
        },
        "pending_actions": {
            "type": "array",
            "description": "Unresolved work, also beside ready actions; otherwise empty.",
            "items": _PENDING_ACTION_SCHEMA,
        },
    }
)

_SCHEMAS: dict[str, OutputSchema] = {
    "draft": OutputSchema(DRAFT_SCHEMA_NAME, DRAFT_JSON_SCHEMA),
    "chat": OutputSchema(CHAT_SCHEMA_NAME, CHAT_JSON_SCHEMA),
}


def output_schema_for_purpose(purpose: Purpose) -> OutputSchema | None:
    """Return the structured-output schema for a provider call, if any."""
    return _SCHEMAS.get(purpose)


_STRING_ACTION_KEYS = frozenset(
    {"title", "category", "start_time", "end_time", "placement_direction"}
)
_INT_ACTION_KEYS = frozenset({"task_id", "duration_minutes", "duration_delta_minutes"})


def _is_unset(key: str, value: Any) -> bool:
    if value is None:
        return True
    if key in _STRING_ACTION_KEYS:
        return value == ""
    if key in _INT_ACTION_KEYS:
        return type(value) is int and value == 0
    return False


def _drop_unset(obj: dict[str, Any], keys: frozenset[str]) -> None:
    for key in [k for k in obj if k in keys and _is_unset(k, obj[k])]:
        del obj[key]


def drop_unset_chat_fields(parsed: Any) -> Any:
    """Remove strict-schema "unset" values from a parsed chat reply in place.

    Only optional action and pending-action keys are touched: a null, ``""``
    or integer ``0`` there means "not applicable", never a valid operand (an
    empty title, a zero duration or block id 0 is rejected by the validators
    anyway). Envelope keys such as ``ask`` keep their null. Unknown keys and
    non-dict entries are left for the validators to reject.
    """
    if not isinstance(parsed, dict):
        return parsed
    action_keys = _STRING_ACTION_KEYS | _INT_ACTION_KEYS
    actions = parsed.get("actions")
    if isinstance(actions, list):
        for action in actions:
            if not isinstance(action, dict):
                continue
            _drop_unset(action, action_keys)
            changes = action.get("changes")
            if isinstance(changes, dict):
                _drop_unset(changes, action_keys)
            if changes is None or changes == {}:
                action.pop("changes", None)
    pending = parsed.get("pending_actions")
    if isinstance(pending, list):
        for item in pending:
            if not isinstance(item, dict):
                continue
            _drop_unset(item, frozenset({"task_id"}))
            known = item.get("known_fields")
            if isinstance(known, dict):
                _drop_unset(known, action_keys)
    return parsed
