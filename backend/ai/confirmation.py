"""Deterministic confirmation replies for chat (YER-230).

Pure module: stdlib only, no Django, so the replay guard can import it.

A short reply such as "yes", "ok", "add anyway" or the typo "add anywhay"
answers the question the assistant just asked. It never names a block. The
view uses ``is_confirmation`` to keep such a reply attached to an open pending
proposal (and to apply a complete proposal without calling the provider), and
the replay guard uses it to accept the title the question named while still
refusing a block called "anyway".
"""

from __future__ import annotations

import datetime
import re

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)

# Words that confirm on their own. A reply needs one of them or a confirming pair.
_AFFIRM = frozenset(
    {
        "yes",
        "yep",
        "yeah",
        "yup",
        "sure",
        "ok",
        "okay",
        "okey",
        "anyway",
        "anyways",
        "confirm",
        "confirmed",
        "да",
        "ок",
        "окей",
        "давай",
        "хорошо",
        "конечно",
        "ага",
        "подтверждаю",
    }
)
# Too weak to confirm alone (YER-232): "Go" or "Fine" may name a block, and a
# lone "равно" says nothing. They confirm only next to a word above or in a pair.
_WEAK = frozenset({"fine", "go", "ahead", "равно"})
_CONFIRMING_PAIRS = frozenset(
    {("go", "ahead"), ("fine", "add"), ("все", "равно"), ("всё", "равно")}
)
# Words that may surround a confirmation without changing it. "it" is here,
# not above: "add IT" must stay an add of a block called IT.
_FILLER = frozenset(
    {
        "add",
        "it",
        "do",
        "please",
        "just",
        "then",
        "that",
        "so",
        "still",
        "добавь",
        "добавляй",
        "ставь",
        "поставь",
        "все",
        "всё",
        "пожалуйста",
        "так",
        "и",
    }
)
_VOCABULARY = _AFFIRM | _WEAK | _FILLER
_MAX_TOKENS = 6
_FUZZY_MIN_LEN = 5


def _within_one_edit(a: str, b: str) -> bool:
    """Optimal string alignment distance of at most one (one typo)."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(diff) == 1:
            return True
        return (
            len(diff) == 2
            and diff[1] == diff[0] + 1
            and a[diff[0]] == b[diff[1]]
            and a[diff[1]] == b[diff[0]]
        )
    shorter, longer = (a, b) if len(a) < len(b) else (b, a)
    for i in range(len(longer)):
        if longer[:i] + longer[i + 1 :] == shorter:
            return True
    return False


def _vocabulary_word(token: str) -> str | None:
    if token in _VOCABULARY:
        return token
    if len(token) < _FUZZY_MIN_LEN:
        return None
    for word in _VOCABULARY:
        if len(word) >= _FUZZY_MIN_LEN and _within_one_edit(token, word):
            return word
    return None


def _confirmation_words(text: str) -> list[str] | None:
    tokens = _TOKEN_RE.findall(text.casefold())
    if not tokens or len(tokens) > _MAX_TOKENS:
        return None
    words = [_vocabulary_word(token) for token in tokens]
    if any(word is None for word in words):
        return None
    return words


def is_confirmation(text: str) -> bool:
    """True for a short reply that only confirms, e.g. "yes" or "add anywhay".

    "go ahead" and "всё равно" confirm; a lone "go" or "равно" does not.
    """
    words = _confirmation_words(text)
    if words is None:
        return False
    return any(word in _AFFIRM for word in words) or any(
        pair in _CONFIRMING_PAIRS for pair in zip(words, words[1:])
    )


def is_confirmation_title(title: str) -> bool:
    """True when an add title is made only of confirmation words ("anyway").

    It needs a confirming word: "IT" or "Add it" stay real titles. A weak word
    is enough here, or a "go ahead" reply could add a block titled "Go".
    Callers also require the reply itself to be a confirmation.
    """
    words = _confirmation_words(title)
    return words is not None and any(word in _AFFIRM or word in _WEAK for word in words)


def confirmed_pending_adds(items: list[dict]) -> list[dict] | None:
    """Executable adds when every saved item only awaits a confirmation.

    Each item must be an add whose title, category, start and end are already
    known; only ``confirmation`` (and a duration the interval implies) may be
    missing. Anything else needs the provider, so ``None`` is returned.
    """
    if not items:
        return None
    actions = []
    for item in items:
        known = item.get("known_fields", {})
        if (
            item.get("type") != "add"
            or not {"title", "category", "start_time", "end_time"} <= set(known)
            or not set(item.get("missing_fields", [])) <= {"confirmation", "duration_minutes"}
        ):
            return None
        actions.append(
            {
                "type": "add",
                "title": known["title"],
                "category": known["category"],
                "start_time": known["start_time"],
                "end_time": known["end_time"],
            }
        )
    return actions


def _minutes(value) -> int:
    if isinstance(value, str):
        value = datetime.time.fromisoformat(value)
    return value.hour * 60 + value.minute


def _block_title(block) -> str:
    if getattr(block, "origin", "manual") != "manual":
        return "[private block]"
    return block.title


def explicit_time_notes(actions, blocks, *, schedule_date, now_local, gap) -> list[str]:
    """Soft warnings for explicit-time adds; they never block the add.

    A start that has already passed today, and a neighbour closer than the
    user's default gap, are reported so the explanation can mention them.
    """
    notes = []
    today = schedule_date == now_local.date()
    now_minutes = now_local.hour * 60 + now_local.minute
    for action in actions:
        if (
            action.get("type") != "add"
            or not action.get("start_time")
            or not action.get("end_time")
        ):
            continue
        start, end = _minutes(action["start_time"]), _minutes(action["end_time"])
        if today and start < now_minutes:
            notes.append(f"{action['start_time']} has already started")
        if not gap:
            continue
        for block in blocks:
            block_start, block_end = _minutes(block.start_time), _minutes(block.end_time)
            if 0 <= start - block_end < gap:
                notes.append(f"no {gap}-minute gap after {_block_title(block)}")
            if 0 <= block_start - end < gap:
                notes.append(f"no {gap}-minute gap before {_block_title(block)}")
    return notes


def confirmed_explanation(actions, notes) -> str:
    """Server-owned explanation for a confirmed proposal (English, like other
    server-owned chat strings).

    ``notes`` holds the soft notes of each action, by position (YER-233), so a
    caller can describe only the adds that were applied.
    """
    added = ", ".join(
        f"{action['title']} at {action['start_time']}–{action['end_time']}" for action in actions
    )
    text = f"Added {added} as confirmed."
    flat = [note for action_notes in notes for note in action_notes]
    if flat:
        text += " Note: " + "; ".join(flat) + "."
    return text
