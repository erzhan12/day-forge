"""An external task item whose title a chat turn adds to the day (feature 0130).

The title is untrusted text: it can come from a shared Todoist project. A
source turn therefore grants exactly one ``add``, whatever the model returned.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from habitica_sync.schemas import is_valid_task_id as is_habitica_id
from schedules.models import BlockTaskLink
from todoist_sync.schemas import is_valid_task_id as is_todoist_id

from ai.schemas import MAX_TITLE_LEN

_ID_VALIDATORS = {
    BlockTaskLink.Provider.TODOIST.value: is_todoist_id,
    BlockTaskLink.Provider.HABITICA.value: is_habitica_id,
}

ALREADY_LINKED_AUDIT = "[source task already in the day]"


@dataclass(frozen=True)
class SourceTask:
    provider: str
    external_id: str
    title: str = ""

    def stored(self) -> dict:
        """The part a pending question keeps; its saved add holds the title."""
        return {"provider": self.provider, "id": self.external_id}

    @classmethod
    def from_stored(cls, value) -> SourceTask | None:
        return cls(value["provider"], value["id"]) if value else None


def parse_source_task(data: dict) -> SourceTask | None:
    """Validate the optional ``source_task`` of a chat request."""
    value = data.get("source_task")
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"provider", "id", "title"}:
        raise ValueError("source_task needs provider, id and title.")
    provider, external_id, title = value["provider"], value["id"], value["title"]
    if not isinstance(provider, str) or provider not in _ID_VALIDATORS:
        raise ValueError("source_task.provider must be todoist or habitica.")
    if not _ID_VALIDATORS[provider](external_id):
        raise ValueError("source_task.id is invalid.")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > MAX_TITLE_LEN:
        raise ValueError(f"source_task.title must hold 1 to {MAX_TITLE_LEN} characters.")
    if data.get("pending_intent_id") is not None or data.get("intent_action", "new") != "new":
        raise ValueError("source_task cannot answer a pending question.")
    return SourceTask(provider, external_id, title.strip())


def single_add(result, source: SourceTask, sink_slug: str):
    """Reduce a source turn's result to the one add its button asked for.

    The model may choose the wording, category and time of that add. Anything
    else (a question, a read or cancel reading of the title, extra or missing
    adds) falls back to an untimed add of the item's own title, which the
    planner places in the first free slot.
    """
    adds = [action for action in result.parsed_actions if action.get("type") == "add"]
    kept = len(adds) == 1 and result.ask is None
    action = adds[0] if kept else {"type": "add", "title": source.title, "category": sink_slug}
    exact = kept and len(result.parsed_actions) == 1 and not result.unresolved_categories
    return replace(
        result,
        parsed_actions=[action],
        # The model's text may describe changes that were discarded here.
        explanation=result.explanation if exact else f"Added {action['title']}.",
        server_explained=not exact,
        ask=None,
        unresolved_categories=(),
        pending_actions=None,
        intent_decision="new",
    )


def without_source_text(messages: list[dict], source_message: str) -> list[dict]:
    """The transcript with the button's own message made neutral.

    "Read after dinner" is a title, not a placement, so the relative-add guard
    must not read it. The user's replies stay as they are.
    """
    return [
        {**message, "content": "Add this item to the day"}
        if message.get("role") == "user" and message["content"] == source_message
        else message
        for message in messages
    ]
