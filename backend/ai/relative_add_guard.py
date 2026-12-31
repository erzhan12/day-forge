"""Reject add actions that lost a user's relative placement constraint."""

from __future__ import annotations

import datetime
import re
from collections.abc import Sequence

_ADD_COMMAND_RE = re.compile(
    r"\b(?:add|schedule|place|put|create|insert|добав\w*|постав\w*|запланир\w*)\b",
    re.IGNORECASE | re.UNICODE,
)
_RELATION_RE = re.compile(
    r"\b(after|before|после|до|перед)\b", re.IGNORECASE | re.UNICODE
)
# "one after another" orders the new blocks among themselves; its "after" names
# no existing block. Only relation words inside these spans are ignored.
_SEQUENCE_IDIOM_RE = re.compile(
    r"\bone\s+after\s+(?:another|the\s+other)\b"
    r"|\b(?:один|одна|одно|одну|одни)\s+после\s+друг(?:ого|ой|ую|их)\b"
    r"|\bдруг\s+после\s+друга\b",
    re.IGNORECASE | re.UNICODE,
)
_CYRILLIC_RE = re.compile(r"[а-яё]", re.IGNORECASE)
_GAP_RE = re.compile(
    r"\b(?:"
    r"(\d+)\s*[- ]?\s*(?:min(?:ute)?s?|мин(?:ут\w*)?)\s+"
    r"(?:gap|отступ\w*|промежут\w*|интервал\w*)"
    r"|(?:gap|отступ\w*|промежут\w*|интервал\w*|через)\s+"
    r"(?:of\s+)?(\d+)\s*(?:min(?:ute)?s?|мин(?:ут\w*)?)"
    r")\b",
    re.IGNORECASE | re.UNICODE,
)
_CLOCK_REF_RE = re.compile(
    r"^\s*(?:at\s+)?(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)?|noon|midnight)\b",
    re.IGNORECASE,
)
# "до 2100". Four digits may also open a name ("after 2024 review"), so they are
# a time only at the end of a phrase or before a word that starts a new one.
_COMPACT_CLOCK_REF_RE = re.compile(
    r"^\s*(?:at\s+)?(?:[01]\d|2[0-3])[0-5]\d"
    r"(?=[ \t]*(?:$|[\n(.,;!?)])|\s+(?:and|for|with|today|tomorrow|tonight"
    r"|и|на|с|со|в|для|чтобы|сегодня|завтра)\b)",
    re.IGNORECASE,
)
_HOUR_WORDS = (
    r"часа|двух|тр[её]х|четыр[её]х|пяти|шести|семи|восьми|девяти|десяти"
    r"|одиннадцати|двенадцати|полудня|полуночи"
)
# A start right before "до" makes it the end of an interval: "с 15:40 до …",
# "с текущего времени до …". "встреча с Петей до обеда" is still a relation.
_INTERVAL_START_RE = re.compile(
    r"\bс(?:о)?\s+(?:(?P<clock>\d{1,2}[:.-]\d{2}|(?:[01]\d|2[0-3])[0-5]\d)"
    r"|(?P<hour>\d{1,2})(?!\s*мин)"
    r"|(?:текущего|этого|данного|настоящего)\s+(?:времени|момента)|сейчас"
    rf"|{_HOUR_WORDS}|утра)"
    r"(?:\s+(?:час\w*|минут\w*|утра|дня|вечера|ночи)){0,2}\s*$",
    re.IGNORECASE,
)

# Clarification answers, kept apart from the relation-tail check above.
# A colon clock may lead a longer reply ("14:00 for 30 minutes"); a compact
# HHMM clock must stand alone ("0945") unless a start clause introduces it.
_CLOCK_COLON = r"(?:[01]?\d|2[0-3]):[0-5]\d"
_CLOCK_COMPACT = r"(?:[01]\d|2[0-3])[0-5]\d"
_LEADING_CLOCK_RE = re.compile(
    rf"^\s*(?:(?:at|в)\s+)?(?:{_CLOCK_COLON}(?![\d:])|{_CLOCK_COMPACT}\s*[.!]?\s*$)",
    re.IGNORECASE,
)
# "Vocal starts at 0945": the subject is the block being scheduled.
_START_CLAUSE_RE = re.compile(
    rf"\b(?:starts?|begins?|начина\w*)\s+(?:(?:at|в|с)\s+)?"
    rf"(?:{_CLOCK_COLON}|{_CLOCK_COMPACT})(?![\d:])",
    re.IGNORECASE,
)
_VOWEL_RE = re.compile(r"[аеёиоуыэюяьъaeiouy]")
# "девяти часов вечера" is a time, not the block "Вечерняя прогулка".
_SPOKEN_TIME_RE = re.compile(
    rf"^\s*(?:{_HOUR_WORDS})\b(?:\s+(?:часов|часа|утра|дня|вечера|ночи)\b)*", re.IGNORECASE
)
_SEGMENT_SPLIT_RE = re.compile(r"[,;!?]|\.(?=\s|$)")


def _is_clock_answer(text: str) -> bool:
    """A reply that gives a concrete clock time for the new block."""
    return bool(_LEADING_CLOCK_RE.match(text) or _START_CLAUSE_RE.search(text))


def _anchor_text(reply: str) -> str:
    """A reply without its start clauses, which name the new block, not an anchor."""
    segments = _SEGMENT_SPLIT_RE.split(reply)
    return ", ".join(segment for segment in segments if not _START_CLAUSE_RE.search(segment))


def _all_adds_timed(actions) -> bool:
    return all(
        "start_time" in action and "end_time" in action
        for action in actions
        if action.get("type") == "add"
    )


def _clock_answer_completes(messages: list[dict], request_index: int, actions) -> bool:
    """A later clock reply with every add explicitly timed answers a question."""
    return (
        request_index < len(messages) - 1
        and _is_clock_answer(messages[-1]["content"])
        and _all_adds_timed(actions)
    )


def _names_clock(tail: str) -> bool:
    """The words after a relation give a time, not a block."""
    return bool(_CLOCK_REF_RE.match(tail) or _COMPACT_CLOCK_REF_RE.match(tail))


def _shares_stem(left: str, right: str) -> bool:
    """Probably one word in two case forms: "встречи" and "Встреча", "сна" and "Сон"."""
    shorter = min(len(left), len(right))
    common = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), shorter)
    if common >= max(3, shorter - 1) or common >= max(4, shorter - 2):
        return True
    skeletons = {_VOWEL_RE.sub("", word) for word in (left, right)}
    return shorter <= 5 and len(skeletons) == 1 and len(skeletons.pop()) >= 2


def _may_name_block(tail: str, blocks: Sequence) -> bool:
    named = re.findall(r"\w+", _SPOKEN_TIME_RE.sub("", tail).casefold())
    titles = {word for block in blocks for word in re.findall(r"\w+", block.title.casefold())}
    return any(_shares_stem(word, title) for word in named for title in titles)


def _ends_interval(
    request: str, relation: re.Match[str], actions: list[dict], blocks: Sequence
) -> bool:
    """ "до" closes "с <start> до <end>", and every add can be trusted with it.

    Asks as before when the end may name a block in another case form, or when
    no add starts at the time the user gave.
    """
    start = _INTERVAL_START_RE.search(request[: relation.start()])
    if relation.group(1).casefold() != "до" or start is None or not _all_adds_timed(actions):
        return False
    if _may_name_block(request[relation.end() :], blocks):
        return False
    starts = {action["start_time"][:5] for action in actions if action.get("type") == "add"}
    if start["clock"]:
        digits = re.sub(r"\D", "", start["clock"]).zfill(4)
        return f"{digits[:2]}:{digits[2:]}" in starts
    if start["hour"]:
        # "с 3" may mean 03:00 or 15:00.
        return any(
            value[3:] == "00" and int(value[:2]) % 12 == int(start["hour"]) % 12
            for value in starts
        )
    return True


def _questions(russian: bool, direction: str) -> dict[str, str]:
    """Guard questions in the language the user is writing in."""
    if russian:
        return {
            "time": "Во сколько начать новый блок?",
            "anchor": (
                "После какого блока поставить новый?"
                if direction == "after"
                else "Перед каким блоком поставить новый?"
            ),
            # "блока «…»" keeps the case right whatever the title is.
            "time_near": (
                "Во сколько начать новый блок после блока «{title}»?"
                if direction == "after"
                else "Во сколько начать новый блок перед блоком «{title}»?"
            ),
        }
    return {
        "time": "What start time should the new block have?",
        "anchor": f"Which existing block should the new block be placed {direction}?",
        "time_near": f"What start time should the new block have {direction} {{title}}?",
    }


_QUOTES = "\"'“”«»"


def _bare(text: str) -> str:
    """Text without surrounding whitespace, quotes or case, for exact matches."""
    return text.strip().strip(_QUOTES).strip().casefold()


def _answered_anchors(answer: str, candidates: Sequence) -> list:
    """Blocks named by the user's reply to a clarifying question."""
    named = [block for block in candidates if _title_in_tail(block.title, answer)]
    if len(named) > 1:
        exact = [block for block in named if _bare(block.title) == _bare(answer)]
        return exact or named
    return named


def _relations_after_prefix(
    text: str, prefix_end: int, *, allow_leading: bool = False,
    quoted_titles: re.Pattern[str] | None = None,
) -> list[re.Match[str]]:
    opaque_spans = [
        *(quoted_titles.finditer(text) if quoted_titles else ()),
        *_SEQUENCE_IDIOM_RE.finditer(text),
    ]
    return [
        match
        for match in _RELATION_RE.finditer(text, prefix_end)
        if (allow_leading or text[prefix_end : match.start()].strip())
        and not any(span.start() <= match.start() < span.end() for span in opaque_spans)
    ]


def _command_outside_titles(
    text: str, title_re: re.Pattern[str] | None
) -> re.Match[str] | None:
    """First add verb that is not part of a block title ("Schedule planning")."""
    spans = list(title_re.finditer(text)) if title_re else []
    for match in _ADD_COMMAND_RE.finditer(text):
        if not any(span.start() <= match.start() < span.end() for span in spans):
            return match
    return None


def _active_request_index(
    messages: list[dict], quoted_titles: re.Pattern[str] | None = None,
    block_titles: frozenset[str] = frozenset(),
    title_re: re.Pattern[str] | None = None,
) -> int | None:
    """Find a relative add in the latest turn or its pending ask chain."""
    user_index = len(messages) - 1
    while user_index >= 0:
        text = messages[user_index]["content"]
        # A reply that is only a block title answers a question, even when the
        # title holds a command or relation word ("Schedule planning").
        if user_index > 0 and _bare(text) in block_titles:
            previous = messages[user_index - 1]
            if previous.get("is_ask") is not True and previous.get("is_error") is not True:
                break
            user_index -= 2
            continue
        command = _command_outside_titles(text, title_re)
        prefix_end = command.end() if command is not None else 0
        leading_answer = (
            command is None
            and user_index == len(messages) - 1
            and user_index >= 2
            and (
                messages[user_index - 1].get("is_ask") is True
                or messages[user_index - 1].get("is_error") is True
            )
        )
        if _relations_after_prefix(
            text, prefix_end, allow_leading=leading_answer, quoted_titles=quoted_titles
        ):
            return user_index
        if command is not None:
            # A fresh add command supersedes a pending request.
            break
        if user_index < 2 or not (
            messages[user_index - 1].get("is_ask") is True
            or messages[user_index - 1].get("is_error") is True
        ):
            break
        user_index -= 2
    return None


def _minutes(value: datetime.time | str) -> int:
    if isinstance(value, str):
        value = datetime.time.fromisoformat(value)
    return value.hour * 60 + value.minute


def _title_in_tail(title: str, tail: str) -> bool:
    if re.search(r"(?<!\w)" + re.escape(title) + r"(?!\w)", tail, re.IGNORECASE):
        return True
    title_words = re.findall(r"\w+", title.casefold())
    tail_words = re.findall(r"\w+", tail.casefold())
    if not title_words:
        return False
    for start in range(len(tail_words) - len(title_words) + 1):
        candidate = tail_words[start : start + len(title_words)]
        if all(
            left == right
            or (
                min(len(left), len(right)) >= 3
                and abs(len(left) - len(right)) <= 2
                and (left.startswith(right) or right.startswith(left))
            )
            for left, right in zip(title_words, candidate)
        ):
            return True
    return False


def _direction(relation: re.Match[str]) -> str:
    return "after" if relation.group(1).casefold() in {"after", "после"} else "before"


def _interval_ask(
    request: str, relation: re.Match[str], anchor, actions: list[dict],
    required_gap: int, questions: dict[str, str],
) -> str | None:
    """The time question when an add ignores its relation to one anchor."""
    direction = _direction(relation)
    add_actions = [action for action in actions if action.get("type") == "add"]
    named_before_relation = [
        action
        for action in add_actions
        if _title_in_tail(action.get("title", ""), request[: relation.start()])
    ]
    # A single named add owns the relative phrase; sibling adds may use
    # ordinary auto-placement. Ambiguous wording stays conservative.
    checked_actions = named_before_relation if len(named_before_relation) == 1 else add_actions
    for action in checked_actions:
        if "start_time" not in action or "end_time" not in action:
            return questions["time_near"].format(title=anchor.title)
        if direction == "after" and (
            _minutes(action["start_time"]) < _minutes(anchor.end_time) + required_gap
        ):
            return questions["time_near"].format(title=anchor.title)
        if direction == "before" and (
            _minutes(action["end_time"]) > _minutes(anchor.start_time) - required_gap
        ):
            return questions["time_near"].format(title=anchor.title)
    return None


def _confirmed_relations_ask(
    request: str, relations: list[re.Match[str]], actions: list[dict],
    blocks: Sequence, required_gap: int, russian: bool, replies: Sequence[str] = (),
) -> str | None:
    """Check a confirmed timed proposal against each relation's own anchor.

    A relation whose tail (up to the next relation) names exactly one block
    must hold; one naming several blocks is ambiguous and asks; one naming
    no block cannot be checked, and the user's confirmation settles it.
    A later reply that named a block may have answered an unresolved
    relation, but nothing ties it to one relation, so that case still asks.
    """
    named_in_reply = any(_answered_anchors(_anchor_text(reply), blocks) for reply in replies)
    for index, relation in enumerate(relations):
        end = relations[index + 1].start() if index + 1 < len(relations) else len(request)
        tail = request[relation.end() : end]
        if _names_clock(tail):
            continue
        anchors = [block for block in blocks if _title_in_tail(block.title, tail)]
        questions = _questions(russian, _direction(relation))
        if len(anchors) > 1:
            return questions["anchor"]
        if anchors:
            ask = _interval_ask(request, relation, anchors[0], actions, required_gap, questions)
            if ask is not None:
                return ask
        elif named_in_reply:
            return _questions(russian, "after")["time"]
    return None


def _anchor_ask(question: str, messages: list[dict], russian: bool) -> str:
    """The "which block?" question, with a hint when it would repeat itself."""
    hint = (
        "Напишите название блока или время, например 15:40."
        if russian else "Name a block or give a time, such as 15:40."
    )
    hinted = f"{question} {hint}"
    previous = messages[-2] if len(messages) > 1 else {}
    repeated = previous.get("is_ask") is True and previous.get("content") in {question, hinted}
    return hinted if repeated else question


def relative_add_guard_ask(
    messages: list[dict], actions: list[dict], blocks: Sequence, *, confirmed: bool = False
) -> str | None:
    """Ask for a concrete time when an add could violate after/before.

    The model sometimes reduces "add Vocal after Gym" to an untimed add.
    Ordinary auto-placement can then put Vocal *before* Gym. This guard
    applies only to a current relative add request, and checks explicit
    intervals too. It never infers a slot from natural-language text.

    ``confirmed`` marks a server-saved timed proposal the user just confirmed
    (YER-255). Its times then stand in for a clock answer where no anchor
    resolves; a resolved anchor is still checked, an ambiguous one still asks.
    """
    if not any(action.get("type") == "add" for action in actions):
        return None
    # Only literal quoted block or proposed titles are opaque, not a whole command.
    titles = {block.title for block in blocks} | {
        action["title"] for action in actions if action.get("title")
    }
    quoted_names = [
        re.escape(opening + title + closing)
        for title in titles if _RELATION_RE.search(title)
        for opening, closing in [('"', '"'), ("'", "'"), ("“", "”"), ("«", "»")]
    ]
    quoted_titles = re.compile("|".join(quoted_names), re.IGNORECASE) if quoted_names else None
    command_titles = [
        re.escape(block.title) for block in blocks if _ADD_COMMAND_RE.search(block.title)
    ]
    title_re = (
        re.compile(r"(?<!\w)(?:" + "|".join(command_titles) + r")(?!\w)", re.IGNORECASE)
        if command_titles else None
    )
    request_index = _active_request_index(
        messages, quoted_titles, frozenset(_bare(block.title) for block in blocks), title_re
    )
    if request_index is None:
        return None
    request = messages[request_index]["content"]
    command = _ADD_COMMAND_RE.search(request)
    prefix_end = command.end() if command is not None else 0
    leading_answer = command is None and request_index == len(messages) - 1 and prefix_end == 0
    relations = _relations_after_prefix(
        request, prefix_end, allow_leading=leading_answer, quoted_titles=quoted_titles
    )
    # Answer in the language of the request or of the latest reply.
    russian = bool(
        _CYRILLIC_RE.search(request) or _CYRILLIC_RE.search(messages[-1]["content"])
    )
    gap_match = _GAP_RE.search(request)
    required_gap = int(next(group for group in gap_match.groups() if group)) if gap_match else 0
    confirmed_timed = confirmed and _all_adds_timed(actions)
    if len(relations) != 1:
        # A re-parse can find no relation; only a real multi-relation request
        # is checked per anchor, so an empty list still asks below.
        if confirmed_timed and len(relations) >= 2:
            replies = [
                message["content"]
                for message in messages[request_index + 1 :]
                if message.get("role") == "user"
            ]
            return _confirmed_relations_ask(
                request, relations, actions, blocks, required_gap, russian, replies
            )
        # No single anchor is defined, so a concrete clock answer settles it.
        if _clock_answer_completes(messages, request_index, actions):
            return None
        return _questions(russian, "after")["time"]

    relation = relations[0]
    direction = _direction(relation)
    tail = request[relation.end() :]
    anchors = [block for block in blocks if _title_in_tail(block.title, tail)]
    if len(anchors) != 1 and not _names_clock(tail):
        # The user may have answered "which block?" by naming it. Without
        # this the same question repeats forever. The newest reply that names
        # any block decides: one block resolves the anchor, several stay
        # ambiguous candidates (a correction never falls back to an older
        # answer). Replies naming no block, such as a clock answer, are skipped.
        replies = (
            message["content"]
            for message in reversed(messages[request_index + 1 :])
            if message.get("role") == "user"
        )
        for reply in replies:
            answered = _answered_anchors(_anchor_text(reply), blocks)
            if answered:
                anchors = answered
                break
    questions = _questions(russian, direction)
    if len(anchors) != 1:
        if _names_clock(tail):
            return None
        if not anchors and (
            confirmed_timed
            or _clock_answer_completes(messages, request_index, actions)
            or _ends_interval(request, relation, actions, blocks)
        ):
            # A concrete follow-up resolves an unbound reference, including
            # procedural "before adding it". So does a confirmed timed
            # proposal, or an interval ("с 15:40 до девяти вечера").
            # Existing anchors still constrain it.
            return None
        if anchors:
            # Several candidates: a time alone would not settle it.
            return questions["anchor"]
        return _anchor_ask(questions["anchor"], messages, russian)

    return _interval_ask(request, relation, anchors[0], actions, required_gap, questions)
