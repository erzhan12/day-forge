"""Validation helpers for AI chat and draft responses.

Since feature 0124 the provider is asked for a strict JSON Schema
(``ai/llm_schemas.py``) when it supports one, and falls back to plain JSON
mode otherwise (see ``ai/service.py``). Either way every response is
revalidated here before it can touch the DB: the schema cannot express the
per-action-type rules, length caps, categories or the grid, and a provider
may ignore it. These validators remain the primary enforcement.
"""

import re

from django.conf import settings
from schedules.http import is_plain_int
from templates_mgr.limits import MAX_TEMPLATE_BLOCKS

from ai.free_slot import GRID_MINUTES

# Chat (and pending-intent) cap: one user turn rarely needs more than 20 edits.
MAX_ACTIONS_PER_COMMAND = 20

# Draft cap (issue #222). A draft emits one ``add`` per block and must be able
# to return every block of a full template, so the cap is derived from the
# template limit plus headroom for history-derived additions. Never lower it
# below ``MAX_TEMPLATE_BLOCKS``; change the template limit instead.
DRAFT_ACTION_HEADROOM = 10
MAX_DRAFT_ACTIONS = MAX_TEMPLATE_BLOCKS + DRAFT_ACTION_HEADROOM

ALLOWED_ACTION_TYPES = {"add", "move", "remove", "resize", "update"}

# Feature 0067: allowed keys on an ``add`` action. A key outside this set (e.g.
# a misspelled ``start``/``end``) is rejected rather than silently ignored,
# which would otherwise misclassify a mistyped explicit add as an untimed add.
_ADD_ALLOWED_KEYS = {"type", "title", "category", "start_time", "end_time", "duration_minutes"}
_MOVE_ALLOWED_KEYS = {"type", "task_id", "start_time", "end_time"}
_RESIZE_ALLOWED_KEYS = {
    "type",
    "task_id",
    "start_time",
    "end_time",
    "duration_minutes",
    "duration_delta_minutes",
}
_REMOVE_ALLOWED_KEYS = {"type", "task_id"}
_UPDATE_ALLOWED_KEYS = {"type", "task_id", "changes", "placement_direction"}
_UPDATE_CHANGES_ALLOWED_KEYS = {"title", "category", "start_time", "end_time"}

# Fields expected per action type. ``task_id`` is always an int; time fields
# use HH:MM.
_REQUIRED_FIELDS = {
    "add": {"title", "start_time", "end_time", "category"},
    "move": {"task_id"},
    "remove": {"task_id"},
    "resize": {"task_id"},
    "update": {"task_id"},
}

_TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

MAX_TITLE_LEN = 255
# Note: explanation length is capped via ``settings.LLM_MAX_EXPLANATION_CHARS``
# (default 300). Reading the setting at validation time keeps chat and
# one-shot endpoints in sync without duplicating the constant here.


def _is_hhmm(value) -> bool:
    return isinstance(value, str) and bool(_TIME_PATTERN.match(value))


def _validate_title(value, errors: list[str], *, prefix: str = "") -> None:
    if not isinstance(value, str):
        errors.append(f"{prefix}title must be a string")
    elif not value.strip():
        errors.append(f"{prefix}title cannot be empty")
    elif len(value) > MAX_TITLE_LEN:
        errors.append(f"{prefix}title must be <= {MAX_TITLE_LEN} chars")
    elif any(ord(c) < 32 and c not in "\t\n\r" for c in value):
        errors.append(f"{prefix}title contains invalid control characters")


def drop_redundant_duration(action) -> None:
    """Remove an add's duration that repeats its own start and end (#474).

    A duration that disagrees with the interval stays for
    ``validate_action_shape`` to reject: the server cannot tell which is meant.
    """
    if not isinstance(action, dict) or action.get("type") != "add":
        return
    start, end = action.get("start_time"), action.get("end_time")
    duration = action.get("duration_minutes")
    if not (_is_hhmm(start) and _is_hhmm(end) and is_plain_int(duration)):
        return
    if duration == _minutes(end) - _minutes(start):
        del action["duration_minutes"]


def _minutes(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def validate_action_shape(
    action, allowed_categories, *, allow_untimed_add: bool = False
) -> list[str]:
    """Return a list of per-action error strings. Empty list means OK.

    Checks transport shape and operands. Schedule interval and overlap rules
    are checked by the shared planner after actions are normalized.

    ``allow_untimed_add`` (feature 0067) is passed ``True`` only from the chat
    per-action loop (``service.run_chat``). When true, an ``add`` may omit BOTH
    ``start_time`` and ``end_time`` (deterministic backend placement) and may
    carry an optional ``duration_minutes``. The draft path leaves it ``False``,
    so a draft ``add`` still requires both times.
    """
    errors: list[str] = []
    if not isinstance(action, dict):
        return ["action must be an object"]

    action_type = action.get("type")
    if not isinstance(action_type, str) or action_type not in ALLOWED_ACTION_TYPES:
        return [f"type must be one of {sorted(ALLOWED_ACTION_TYPES)}, got {action_type!r}"]

    # Feature 0067: an untimed chat add classifies by time-key presence. Reject
    # unknown keys first so a misspelled ``start``/``end`` cannot masquerade as
    # a valid untimed add and get auto-placed. ``duration_minutes`` is valid on
    # a chat untimed add OR as the sole duration operand of a resize (feature
    # 0068) — rejected on explicit adds and everywhere else below.
    if action_type == "add":
        unknown = set(action) - _ADD_ALLOWED_KEYS
        if unknown:
            errors.append(f"add action has unknown key(s): {sorted(unknown)}")
        has_start = "start_time" in action
        has_end = "end_time" in action
        if allow_untimed_add:
            # Require only title + category; both-or-neither on times.
            for field in ("title", "category"):
                if field not in action:
                    errors.append(f"add action requires '{field}'")
            if has_start != has_end:
                errors.append("add action requires both 'start_time' and 'end_time' or neither")
        else:
            for field in _REQUIRED_FIELDS["add"]:
                if field not in action:
                    errors.append(f"add action requires '{field}'")

    if action_type in {"move", "resize", "remove"}:
        allowed = {
            "move": _MOVE_ALLOWED_KEYS,
            "resize": _RESIZE_ALLOWED_KEYS,
            "remove": _REMOVE_ALLOWED_KEYS,
        }[action_type]
        unknown = set(action) - allowed
        if unknown:
            errors.append(f"{action_type} action has unknown key(s): {sorted(unknown)}")

    if action_type == "update":
        unknown = set(action) - _UPDATE_ALLOWED_KEYS
        if unknown:
            errors.append(f"update action has unknown top-level key(s): {sorted(unknown)}")
        for field in _REQUIRED_FIELDS["update"]:
            if field not in action:
                errors.append(f"update action requires '{field}'")
        if "changes" not in action:
            errors.append("update action requires 'changes'")
        elif type(action["changes"]) is not dict:
            errors.append("update action 'changes' must be a plain object")
        else:
            changes = action["changes"]
            unknown_changes = set(changes) - _UPDATE_CHANGES_ALLOWED_KEYS
            if unknown_changes:
                errors.append(
                    f"update action has unknown key(s) inside changes: {sorted(unknown_changes)}"
                )
            if not _UPDATE_CHANGES_ALLOWED_KEYS.intersection(changes):
                errors.append(
                    "update action changes requires at least one of 'title', 'category', "
                    "'start_time' or 'end_time'"
                )
            if "title" in changes:
                _validate_title(changes["title"], errors, prefix="changes.")
            if "category" in changes and (
                not isinstance(changes["category"], str)
                or changes["category"] not in allowed_categories
            ):
                errors.append(f"changes.category must be one of {sorted(allowed_categories)}")
            for time_field in ("start_time", "end_time"):
                if time_field in changes and not _is_hhmm(changes[time_field]):
                    errors.append(f"changes.{time_field} must be HH:MM")
            if "placement_direction" in action:
                direction = action["placement_direction"]
                if not isinstance(direction, str) or direction not in {"later", "earlier", "exact"}:
                    errors.append(
                        "placement_direction must be one of ['earlier', 'exact', 'later']"
                    )
                elif not ({"start_time", "end_time"} & set(changes)):
                    errors.append(
                        "placement_direction requires an accompanying 'start_time' or 'end_time'"
                    )
    elif action_type != "add":
        for field in _REQUIRED_FIELDS[action_type]:
            if field not in action:
                errors.append(f"{action_type} action requires '{field}'")

    has_start = "start_time" in action
    has_end = "end_time" in action
    has_boundary_mode = has_start or has_end
    has_absolute_duration = "duration_minutes" in action
    has_relative_duration = "duration_delta_minutes" in action

    # A resize has exactly one anchor: one or both explicit boundaries, an
    # absolute duration, or a signed duration delta.  Keeping these modes
    # exclusive means the planner is the single owner of all end-time math.
    if action_type == "resize":
        mode_count = sum((has_boundary_mode, has_absolute_duration, has_relative_duration))
        if mode_count != 1:
            errors.append(
                "resize action requires exactly one of boundary times, "
                "'duration_minutes', or 'duration_delta_minutes'"
            )

    # ``duration_minutes`` is valid on a chat untimed add (both time fields
    # absent) or as the sole duration operand of a resize.  It is deliberately
    # not accepted on explicit adds or the other mutation kinds.
    if "duration_minutes" in action:
        is_untimed_chat_add = (
            action_type == "add" and allow_untimed_add and not has_start and not has_end
        )
        is_duration_resize = (
            action_type == "resize" and not has_boundary_mode and not has_relative_duration
        )
        if not (is_untimed_chat_add or is_duration_resize):
            errors.append("duration_minutes is only valid on an untimed add or resize")
        else:
            dm = action["duration_minutes"]
            if not is_plain_int(dm):
                errors.append("duration_minutes must be an integer")
            elif dm <= 0:
                errors.append("duration_minutes must be positive")
            elif dm % GRID_MINUTES:
                errors.append(f"duration_minutes must be a multiple of {GRID_MINUTES}")

    # Relative duration is resize-only.  The value is intentionally signed,
    # but zero is not useful intent and would otherwise create a no-op.
    if has_relative_duration:
        if action_type != "resize":
            errors.append("duration_delta_minutes is only valid on a resize")
        else:
            delta = action["duration_delta_minutes"]
            if not is_plain_int(delta):
                errors.append("duration_delta_minutes must be an integer")
            elif delta == 0:
                errors.append("duration_delta_minutes must be non-zero")
            elif delta % GRID_MINUTES:
                errors.append(f"duration_delta_minutes must be a multiple of {GRID_MINUTES}")

    # ``move`` and ``resize`` only require ``task_id`` structurally, but a
    # payload with no time fields would apply as a silent no-op — the AI
    # would "succeed" without actually doing what the user asked. Reject
    # at the schema layer so the view never sees it.
    if action_type in {"move", "resize"}:
        if action_type == "move" and not has_boundary_mode:
            errors.append("move action requires at least one of 'start_time' or 'end_time'")

    if "task_id" in action and not is_plain_int(action["task_id"]):
        errors.append("task_id must be an integer")

    if "title" in action:
        _validate_title(action["title"], errors)

    for time_field in ("start_time", "end_time"):
        if time_field in action and not _is_hhmm(action[time_field]):
            errors.append(f"{time_field} must be HH:MM")

    if "category" in action and (
        not isinstance(action["category"], str) or action["category"] not in allowed_categories
    ):
        errors.append(f"category must be one of {sorted(allowed_categories)}")

    return errors


def validate_response_envelope(parsed, *, max_actions: int) -> list[str]:
    """Sanity-check the top-level shape before inspecting individual actions.

    Internal helper — after the ``/command/`` endpoint was removed (feature
    0044) there is no user-facing one-shot path; this is now called only by
    ``validate_draft_response``. ``validate_chat_response_envelope``
    re-implements the same checks inline to accommodate the extra ``ask`` field.
    The explanation cap is read from ``settings.LLM_MAX_EXPLANATION_CHARS`` so
    every AI envelope shares a single tunable. ``max_actions`` is explicit so
    the caller states which action cap applies.
    """
    if not isinstance(parsed, dict):
        return ["response must be a JSON object"]

    errors: list[str] = []
    actions = parsed.get("actions")
    if not isinstance(actions, list):
        errors.append("'actions' must be an array")
    elif len(actions) > max_actions:
        errors.append(f"too many actions ({len(actions)} > {max_actions})")

    explanation = parsed.get("explanation", "")
    if not isinstance(explanation, str):
        errors.append("'explanation' must be a string")
    elif len(explanation) > settings.LLM_MAX_EXPLANATION_CHARS:
        errors.append(f"'explanation' must be <= {settings.LLM_MAX_EXPLANATION_CHARS} chars")

    return errors


def validate_chat_response_envelope(parsed) -> list[str]:
    """Sanity-check the chat-mode response envelope before per-action shape.

    Chat adds an ``ask`` field on top of ``actions`` + ``explanation``. The
    response is mutually exclusive: either commit to actions OR ask one
    clarifying question. Empty actions + null ask is also valid (chit-chat
    / "thanks" turn), provided its explanation can become a valid assistant
    transcript message on the next turn.

    Caps on ``ask`` and ``explanation`` length live in
    ``settings.LLM_CHAT_MAX_ASK_CHARS`` / ``LLM_MAX_EXPLANATION_CHARS``
    (the latter is shared with the draft envelope so all AI endpoints
    stay aligned).
    """
    if not isinstance(parsed, dict):
        return ["response must be a JSON object"]

    errors: list[str] = []
    actions = parsed.get("actions")
    if not isinstance(actions, list):
        errors.append("'actions' must be an array")
    elif len(actions) > MAX_ACTIONS_PER_COMMAND:
        errors.append(f"too many actions ({len(actions)} > {MAX_ACTIONS_PER_COMMAND})")

    explanation = parsed.get("explanation", "")
    if not isinstance(explanation, str):
        errors.append("'explanation' must be a string")
    elif len(explanation) > settings.LLM_MAX_EXPLANATION_CHARS:
        errors.append(f"'explanation' must be <= {settings.LLM_MAX_EXPLANATION_CHARS} chars")

    if "ask" not in parsed:
        errors.append("'ask' is required (use null when not asking)")
    else:
        ask = parsed["ask"]
        if ask is None:
            pass
        elif not isinstance(ask, str):
            errors.append("'ask' must be a string or null")
        elif not ask.strip():
            errors.append("'ask' must be null or a non-blank string")
        elif len(ask) > settings.LLM_CHAT_MAX_ASK_CHARS:
            errors.append(f"'ask' must be <= {settings.LLM_CHAT_MAX_ASK_CHARS} chars")

    # The browser stores ask ?? explanation as assistant.content and sends it
    # back on the next turn. No-ask replies, including accepted actions and
    # no-ops, therefore need a non-blank explanation before any action applies.
    # A real ask supplies that content itself, so its explanation may be blank.
    if isinstance(explanation, str) and not explanation.strip() and parsed.get("ask") is None:
        errors.append("'explanation' must be non-blank when 'ask' is null")

    transcript_content = parsed.get("ask") if isinstance(parsed.get("ask"), str) else explanation
    if (
        isinstance(transcript_content, str)
        and len(transcript_content) > settings.LLM_MAX_COMMAND_CHARS
    ):
        errors.append(f"assistant content must be <= {settings.LLM_MAX_COMMAND_CHARS} chars")

    # Mutually exclusive: ask set ⇒ no actions; actions set ⇒ ask null.
    if isinstance(actions, list) and "ask" in parsed:
        ask = parsed["ask"]
        if isinstance(ask, str) and ask and len(actions) > 0:
            errors.append(
                "'ask' must be null when 'actions' is non-empty (the model "
                "must commit to applying OR asking, never both)"
            )

    return errors


def validate_draft_response(parsed, allowed_categories) -> list[str]:
    """Validate a draft-generation LLM response.

    Same envelope + per-action shape checks as ``validate_response_envelope``
    + ``validate_action_shape``, plus an extra rule: only ``add`` actions
    are valid in a draft (the schedule is empty by construction, so there
    are no ``task_id``s to reference). The action count is capped by
    ``MAX_DRAFT_ACTIONS`` (derived from ``MAX_TEMPLATE_BLOCKS``), not the
    chat cap, so a full template fits in one draft (issue #222).
    """
    envelope_errors = validate_response_envelope(parsed, max_actions=MAX_DRAFT_ACTIONS)
    if envelope_errors:
        return envelope_errors

    errors: list[str] = []
    for idx, action in enumerate(parsed["actions"]):
        if not isinstance(action, dict):
            errors.append(f"action[{idx}]: must be an object")
            continue
        if action.get("type") != "add":
            errors.append(
                f"action[{idx}]: drafts only accept 'add' actions, got {action.get('type')!r}"
            )
            continue
        per_errs = validate_action_shape(action, allowed_categories)
        if per_errs:
            errors.append(f"action[{idx}]: {', '.join(per_errs)}")
    return errors
