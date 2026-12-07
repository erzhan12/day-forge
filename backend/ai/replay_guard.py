"""Server-side chat replay guard (feature 0083, issue #219).

Pure module — stdlib only (``re``), no Django and no ``schedules.*``
imports (unlike ``ai/free_slot.py``, which imports ``schedules.http`` →
Django) — so unit tests need no DB or settings.

The bug this fixes: turn 1 "add Momentum (Personal)" adds Momentum; turn 2
"Notes" replays turn 1 and emits "Momentum[2]" (the active "same name → add
[N]" Rule's suffix, applied to the wrong title) instead of adding "Notes".
Hard rule 11 (``prompts.py``) tells the model not to do this; this module is
the deterministic backstop the view enforces regardless of what the model
does.

Algorithm (see ``docs/features/0083_PLAN.md`` §B2 for the full rationale
and the false-positive/false-negative trade-offs this makes on purpose):

1. If the immediately preceding assistant turn carried ``is_ask: True``, the
   latest turn may answer a pending question. Exclude the contiguous chain
   of pending user/ask pairs from prior replay evidence, while still checking
   older handled turns.
2. If instead it carried ``is_error: True``, walk back the CONTIGUOUS chain
   of ``(user, is_error assistant)`` pairs. The failed turns and any
   contiguous still-pending ask chain before them are excluded from the
   "prior text" used as replay evidence in step 4. A title traceable to
   the immediately preceding ask may pass; block IDs reported as applied in the
   ask chain remain replay evidence. This lets "try again" retry an add
   that never applied without repeating a partially applied sibling.
3. For each ``add`` action, normalise the title (strip a trailing ``[N]``
   duplicate-counter suffix, casefold, collapse whitespace) and check it is
   traceable to the latest user turn (Step A) — ANY significant token
   overlap, tolerant of simple plural/case inflection. Traceable ⇒ allowed.
4. Otherwise (Step B), check whether the title is REPLAY EVIDENCE in the
   prior transcript — the full title appears as a substring with word
   boundaries, or all of its significant tokens appear somewhere in the
   prior text. Evidence found ⇒ flagged as a replay.

Only ``add`` actions are checked (see B4 in the plan for why move/remove/
resize/update are out of scope).
"""

from __future__ import annotations

import re

from ai.confirmation import is_confirmation, is_confirmation_title

REPLAY_GUARD_REASON_CODE = "replay_guard"
GUARD_ASK_PREFIX = "I did not change the schedule:"
GUARD_EXPLANATION = "Nothing was changed."

# Mirrors the user-Rule "same name → add [N]" convention observed in issue
# #219 — NOT a product-wide title-naming scheme. Word-style duplicate
# conventions ("... copy", "... II") are intentionally not covered; see the
# plan's Risks section for the accepted false negative.
_TITLE_SUFFIX_RE = re.compile(r"\s*\[\d+\]\s*$")
_WHITESPACE_RE = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

# English + Russian function words (articles, prepositions, conjunctions,
# pronouns, common chat verbs). A title made only of these tokens (e.g.
# "IT", "On") is not permissive by default — see ``_is_replay``'s fallback
# path, which switches to unfiltered letter tokens on every side instead.
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "for",
        "of",
        "to",
        "in",
        "on",
        "at",
        "and",
        "or",
        "with",
        "my",
        "me",
        "it",
        "add",
        "please",
        "и",
        "в",
        "на",
        "с",
        "для",
        "по",
        "к",
        "у",
        "а",
        "или",
        "мне",
        "добавь",
    }
)

_GUARD_TITLE_TRUNCATE = 60


def truncate_title(title: str) -> str:
    """Truncate a block title for a server-owned ask string.

    Public (feature 0084) so callers outside this module — the category ask
    in ``ai/views.py`` — can share the exact truncation behaviour
    ``build_guard_ask`` uses, without importing the private
    ``_GUARD_TITLE_TRUNCATE`` constant.
    """
    if len(title) <= _GUARD_TITLE_TRUNCATE:
        return title
    return title[:_GUARD_TITLE_TRUNCATE] + "..."


def build_guard_ask(title: str) -> str:
    """Server-owned follow-up ask for a tripped guard (English-only, like
    every other ``_build_resolution_ask`` string — see `.claude/rules/ai-safety.md`)."""
    truncated = truncate_title(title)
    return (
        f'{GUARD_ASK_PREFIX} "{truncated}" is not something you asked for in '
        "your last message. What would you like to add?"
    )


CONFIRMATION_TITLE_ASK = (
    "Nothing was added: that reply reads as a confirmation, not a block name. "
    "Which block should I add, and when?"
)


def build_replay_ask(title: str, latest_text: str) -> str:
    """The guard's question for ``title``.

    A confirmation word turned into a title ("anyway") gets a question that
    neither quotes it nor starts with ``GUARD_ASK_PREFIX``: it rejected no
    earlier request, so it must not stop the next confirmation from using the
    preceding ask (YER-230).
    """
    if is_confirmation(latest_text) and is_confirmation_title(title):
        return CONFIRMATION_TITLE_ASK
    return build_guard_ask(title)


def _exact(text: str) -> str:
    """Case- and whitespace-normalised title that keeps a ``[N]`` counter."""
    return _WHITESPACE_RE.sub(" ", text.casefold()).strip()


def _names_exact_title(text: str, title: str) -> bool:
    pattern = re.compile(r"(?<!\w)" + re.escape(_exact(title)) + r"(?!\w)")
    return bool(pattern.search(_exact(text)))


def _normalise(text: str) -> str:
    stripped = _TITLE_SUFFIX_RE.sub("", text)
    return _WHITESPACE_RE.sub(" ", stripped.casefold()).strip()


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def _has_letter(token: str) -> bool:
    return any(ch.isalpha() for ch in token)


def _tokens_match(a: str, b: str) -> bool:
    """Absorbs simple plural/case inflection without a stemmer.

    Two tokens match if equal, or both are >= 4 chars and share a common
    PREFIX ``p`` with ``len(p) >= max(4, len(shorter) - 2)`` where each
    token extends past ``p`` by at most 2 chars. Rejects compounds/derived
    words (work/workout, notes/notebook) while accepting most plural/case
    endings (meeting/meetings, обед/обеда).
    """
    if a == b:
        return True
    if len(a) < 4 or len(b) < 4:
        return False
    common = 0
    for ca, cb in zip(a, b):
        if ca != cb:
            break
        common += 1
    shorter = min(len(a), len(b))
    if common < max(4, shorter - 2):
        return False
    if (len(a) - common) > 2 or (len(b) - common) > 2:
        return False
    return True


def _letter_tokens(text: str) -> list[str]:
    return [t for t in _tokenize(_normalise(text)) if _has_letter(t)]


def _is_replay(
    title: str,
    latest_text: str,
    prior_text: str,
    ask_text: str | None,
    *,
    already_present: bool = False,
) -> bool:
    title_norm = _normalise(title)
    title_letters = [t for t in _tokenize(title_norm) if _has_letter(t)]
    if not title_letters:
        # Vacuous title (emoji/number-only): cannot judge → permissive.
        return False

    title_significant = [t for t in title_letters if t not in _STOPWORDS]
    # Stopword-only title (e.g. "IT", "On"): NOT permissive. Fall back to
    # unfiltered letter tokens on every side instead (title, latest turn,
    # ask text, prior text) so a real replay is still caught.
    fallback = not title_significant
    title_tokens = title_letters if fallback else title_significant

    def other_tokens(text: str) -> list[str]:
        letters = _letter_tokens(text)
        return letters if fallback else [t for t in letters if t not in _STOPWORDS]

    def traceable_to(text: str) -> bool:
        candidates = other_tokens(text)
        return any(_tokens_match(a, b) for a in title_tokens for b in candidates)

    if traceable_to(latest_text):
        return False
    if already_present:
        # An ask can accompany a partially applied turn. A block already in
        # the current schedule must not be silently added a second time just
        # because its original request sits inside the pending ask chain.
        return True
    if ask_text is not None and traceable_to(ask_text):
        return False

    # Step B: replay evidence in the prior transcript.
    prior_norm = _normalise(prior_text)
    boundary_pattern = re.compile(r"(?<!\w)" + re.escape(title_norm) + r"(?!\w)")
    if boundary_pattern.search(prior_norm):
        return True
    prior_tokens = other_tokens(prior_text)
    if title_tokens and all(any(_tokens_match(t, p) for p in prior_tokens) for t in title_tokens):
        return True
    return False


def _collect_failure_chain_start(messages: list[dict]) -> tuple[int, str | None, int | None]:
    """Return ``(prior_end, ask_text, ask_chain_end)`` after an error.

    ``messages[-2]`` is assumed to already be an ``is_error`` assistant
    turn. Walks back over the CONTIGUOUS ``(user, is_error assistant)``
    chain. ``prior_end`` is the first user turn in any still-pending ask
    chain before those failures, or the first failed user turn otherwise.
    ``ask_text`` comes from the immediately preceding ask, unless any ask
    in the pending chain is the guard's own (which quotes a rejected title).
    ``ask_chain_end``
    bounds the asks whose already-applied block IDs still count as replay
    evidence even though their pending user turns are excluded from text.
    """
    n = len(messages)
    k = n - 3  # earliest failed user turn found so far
    while (
        k - 2 >= 0
        and messages[k - 2].get("role") == "user"
        and messages[k - 1].get("role") == "assistant"
        and messages[k - 1].get("is_error") is True
    ):
        k -= 2

    prior_end = k
    ask_text = None
    ask_chain_end = None
    ask_turn = messages[k - 1] if k >= 1 else None
    is_assistant_ask_turn = (
        ask_turn is not None
        and ask_turn.get("role") == "assistant"
        and ask_turn.get("is_ask") is True
    )
    if is_assistant_ask_turn:
        prior_end = _collect_ask_chain_start(messages[: k + 1])
        ask_chain_end = k
        ask_content = ask_turn["content"]
        has_guard_ask = any(
            turn["content"].startswith(GUARD_ASK_PREFIX)
            for turn in messages[prior_end + 1 : ask_chain_end : 2]
        )
        if not has_guard_ask:
            ask_text = ask_content
    return prior_end, ask_text, ask_chain_end


def _collect_ask_chain_start(messages: list[dict]) -> int:
    """Index of the first user turn in the current pending ask chain."""
    k = len(messages) - 3
    while (
        k >= 2
        and messages[k - 1].get("role") == "assistant"
        and messages[k - 1].get("is_ask") is True
        and messages[k - 2].get("role") == "user"
    ):
        k -= 2
    return max(0, k)


def find_replayed_actions(
    parsed_actions: list[dict], messages: list[dict], existing_blocks: dict[int, str] | None = None
) -> tuple[int, ...]:
    """Return the indices of ``add`` actions in ``parsed_actions`` that
    replay an earlier, already-handled request rather than the latest user
    turn. An empty tuple means: apply as usual (no violation).

    A confirmation ("yes", "add anyway", "add anywhay") after a real ask may
    use that ask as evidence, exactly like a retry after an error, unless a
    replay-guard ask sits in the pending chain. An add titled only with
    confirmation words is always flagged (YER-230).
    """
    previous_turn = messages[-2] if len(messages) >= 2 else None
    is_previous_assistant = previous_turn is not None and previous_turn.get("role") == "assistant"
    latest_text = messages[-1]["content"]
    confirming = is_confirmation(latest_text)
    prior_end = len(messages) - 1
    ask_text: str | None = None
    ask_chain_end: int | None = None
    if is_previous_assistant and previous_turn.get("is_ask") is True:
        # Every user/ask pair in the uninterrupted chain is still pending.
        # Older turns have been handled and remain replay evidence, even if
        # the last ask was a mistaken conversational question.
        prior_end = _collect_ask_chain_start(messages)
        ask_chain_end = len(messages) - 1
        chain_asks = messages[prior_end + 1 : ask_chain_end + 1 : 2]
        if confirming and not any(
            turn["content"].startswith(GUARD_ASK_PREFIX) for turn in chain_asks
        ):
            # The confirmation-title question names no block, so a later
            # confirmation answers the newest ask before it that does.
            ask_text = next(
                (
                    turn["content"]
                    for turn in reversed(chain_asks)
                    if turn["content"] != CONFIRMATION_TITLE_ASK
                ),
                None,
            )
    elif is_previous_assistant and previous_turn.get("is_error") is True:
        prior_end, ask_text, ask_chain_end = _collect_failure_chain_start(messages)

    prior_text = "\n".join(m["content"] for m in messages[:prior_end])
    existing_blocks = existing_blocks or {}
    already_applied_titles: set[str] = set()
    fail_closed = False
    if ask_chain_end is not None:
        ask_turns = messages[prior_end + 1 : ask_chain_end : 2]
        if all(isinstance(turn.get("applied_add_block_ids"), list) for turn in ask_turns):
            applied_ids = {
                block_id
                for turn in ask_turns
                for block_id in turn["applied_add_block_ids"]
            }
            already_applied_titles = {
                _normalise(existing_blocks[block_id])
                for block_id in applied_ids
                if block_id in existing_blocks
            }
        else:
            # Older clients cannot identify a partial apply. Fail closed
            # for same-title blocks while a clarification remains pending.
            already_applied_titles = {_normalise(title) for title in existing_blocks.values()}
            fail_closed = True
    existing_exact = {_exact(title) for title in existing_blocks.values()}

    offending = []
    for idx, action in enumerate(parsed_actions):
        if action.get("type") != "add":
            continue
        title = action.get("title", "")
        if confirming and is_confirmation_title(title):
            offending.append(idx)
            continue
        already_present = _normalise(title) in already_applied_titles
        if (
            already_present
            and fail_closed
            and ask_text is not None
            and confirming
            and _exact(title) not in existing_exact
            and _names_exact_title(ask_text, title)
        ):
            # The confirmed ask named this exact new title ("English[4]");
            # a block with another counter ("English[3]") is not its apply.
            already_present = False
        if _is_replay(
            title,
            latest_text,
            prior_text,
            ask_text,
            already_present=already_present,
        ):
            offending.append(idx)
    return tuple(offending)
