"""Relative-add guard cases that must not reach ordinary auto-placement."""

import datetime
from types import SimpleNamespace

import pytest
from ai.relative_add_guard import relative_add_guard_ask


def _block(title="Gym", start="09:00", end="09:30"):
    return SimpleNamespace(
        title=title,
        start_time=datetime.time.fromisoformat(start),
        end_time=datetime.time.fromisoformat(end),
    )


def _user(content):
    return {"role": "user", "content": content}


def _add(**times):
    return {"type": "add", "title": "Vocal", "category": "other", **times}


def test_untimed_after_existing_block_requires_concrete_time():
    ask = relative_add_guard_ask(
        [_user("add Vocal for 25 minutes after Gym with a 10-minute gap")],
        [_add(duration_minutes=25)],
        [_block()],
    )
    assert ask == "What start time should the new block have after Gym?"


def test_explicit_add_before_anchor_is_rejected():
    ask = relative_add_guard_ask(
        [_user("add Vocal after Gym")],
        [_add(start_time="08:00", end_time="08:25")],
        [_block()],
    )
    assert ask == "What start time should the new block have after Gym?"


def test_explicit_add_after_anchor_is_allowed():
    assert (
        relative_add_guard_ask(
            [_user("add Vocal after Gym")],
            [_add(start_time="09:40", end_time="10:05")],
            [_block()],
        )
        is None
    )


def test_multi_add_checks_relative_target_without_blocking_untimed_sibling():
    assert relative_add_guard_ask(
        [_user("add Vocal after Gym and also add Notes")],
        [
            _add(start_time="09:40", end_time="10:05"),
            {"type": "add", "title": "Notes", "category": "other"},
        ],
        [_block()],
    ) is None


def test_seconds_in_explicit_time_do_not_crash_guard():
    assert relative_add_guard_ask(
        [_user("add Vocal after Gym")],
        [_add(start_time="09:40:00", end_time="10:05:00")],
        [_block()],
    ) is None


def test_explicit_add_must_keep_requested_gap():
    assert relative_add_guard_ask(
        [_user("add Vocal after Gym with a 10-minute gap")],
        [_add(start_time="09:35", end_time="10:00")],
        [_block()],
    ) == "What start time should the new block have after Gym?"


def test_explicit_add_must_keep_russian_requested_gap():
    assert relative_add_guard_ask(
        [_user("добавь Вокал после Зала с отступом 10 минут")],
        [_add(start_time="09:35", end_time="10:00")],
        [_block(title="Зал")],
    ) == "Во сколько начать новый блок после блока «Зал»?"


def test_explicit_add_must_keep_gap_in_mins_form():
    assert relative_add_guard_ask(
        [_user("add Vocal after Gym with a 10 mins gap")],
        [_add(start_time="09:35", end_time="10:00")],
        [_block()],
    ) == "What start time should the new block have after Gym?"


def test_before_relation_checks_end_time():
    assert relative_add_guard_ask(
        [_user("add Vocal before Gym")],
        [_add(start_time="09:10", end_time="09:35")],
        [_block()],
    ) == "What start time should the new block have before Gym?"


def test_pending_reply_preserves_relative_request():
    messages = [
        _user("add Vocal after Gym"),
        {"role": "assistant", "content": "Past or now?", "is_ask": True},
        _user("past"),
    ]
    assert relative_add_guard_ask(messages, [_add()], [_block()]) is not None


def test_relative_answer_to_pending_add_is_guarded():
    messages = [
        _user("add Vocal"),
        {"role": "assistant", "content": "When should Vocal start?", "is_ask": True},
        _user("after Gym"),
    ]
    assert relative_add_guard_ask(messages, [_add()], [_block()]) == (
        "What start time should the new block have after Gym?"
    )


def test_retry_after_error_preserves_relative_request():
    messages = [
        _user("add Vocal after Gym"),
        {"role": "assistant", "content": "Network error", "is_error": True},
        _user("try again"),
    ]
    assert relative_add_guard_ask(messages, [_add()], [_block()]) is not None


def test_fresh_add_supersedes_pending_relative_request():
    messages = [
        _user("add Vocal after Gym"),
        {"role": "assistant", "content": "What time?", "is_ask": True},
        _user("add Notes"),
    ]
    assert relative_add_guard_ask(messages, [_add()], [_block()]) is None


def test_russian_relative_request_is_guarded():
    assert relative_add_guard_ask(
        [_user("добавь Вокал после Зала")],
        [_add()],
        [_block(title="Зал")],
    ) == "Во сколько начать новый блок после блока «Зал»?"


def test_ordinary_untimed_add_is_unchanged():
    assert relative_add_guard_ask([_user("add Vocal")], [_add()], [_block()]) is None


def test_commandless_relative_add_is_guarded():
    assert relative_add_guard_ask(
        [_user("Vocal after Gym")], [_add()], [_block()]
    ) == "What start time should the new block have after Gym?"


def test_title_starting_with_after_is_not_a_relation():
    assert relative_add_guard_ask([_user("add After Hours")], [_add()], [_block()]) is None


def test_title_starting_with_after_can_still_have_a_relation():
    assert relative_add_guard_ask(
        [_user("add After Hours after Gym")], [_add()], [_block()]
    ) == "What start time should the new block have after Gym?"


def test_unknown_reference_asks_which_block():
    assert relative_add_guard_ask(
        [_user("add Vocal after Lunch")], [_add()], [_block()]
    ) == "Which existing block should the new block be placed after?"


def test_clock_reference_is_not_treated_as_a_block():
    assert relative_add_guard_ask(
        [_user("add Vocal before 10:00")],
        [_add(start_time="09:00", end_time="09:25")],
        [_block()],
    ) is None


def test_concrete_answer_resolves_procedural_before_without_block_anchor():
    messages = [
        _user("Add Vocal for 30 minutes. Ask for its start time before adding it."),
        {"role": "assistant", "content": "What start time?", "is_ask": True},
        _user("14:00"),
    ]
    assert relative_add_guard_ask(
        messages, [_add(start_time="14:00", end_time="14:30")], []
    ) is None


def test_concrete_answer_cannot_override_existing_relative_anchor():
    messages = [
        _user("Add Vocal after Gym"),
        {"role": "assistant", "content": "What start time?", "is_ask": True},
        _user("08:00"),
    ]
    assert relative_add_guard_ask(
        messages, [_add(start_time="08:00", end_time="08:30")], [_block()]
    ) == "What start time should the new block have after Gym?"


@pytest.mark.parametrize("answer,action", [
    ("30 minutes", _add(start_time="14:00", end_time="14:30")),
    ("14:00", _add(duration_minutes=30)),
])
def test_unbound_relation_still_rejects_non_clock_or_untimed_answers(answer, action):
    messages = [
        _user("Add Vocal after Lunch"),
        {"role": "assistant", "content": "What time?", "is_ask": True},
        _user(answer),
    ]
    assert relative_add_guard_ask(messages, [action], []) is not None


@pytest.mark.parametrize("opening,closing", [('"', '"'), ("'", "'"), ("“", "”"), ("«", "»")])
@pytest.mark.parametrize("start,expected", [
    ("08:00", "What start time should the new block have after Gym?"), ("10:00", None),
])
def test_quoted_action_title_is_not_a_placement_relation(opening, closing, start, expected):
    title = "Walk after lunch"
    command = f"Add {opening}{title}{closing} after Gym"
    messages = [
        _user(command),
        {"role": "assistant", "content": "What time?", "is_ask": True},
        _user(start),
    ]
    action = {**_add(start_time=start, end_time=start[:3] + "30"), "title": title}
    assert relative_add_guard_ask(messages, [action], [_block()]) == expected


def test_quoted_title_without_relative_placement_is_an_ordinary_add():
    action = {**_add(start_time="10:00", end_time="10:30"), "title": "Walk after lunch"}
    assert relative_add_guard_ask([_user('Add "Walk after lunch" at 10:00')], [action], []) is None


@pytest.mark.parametrize("start", ["08:00", "10:00"])
def test_quoted_anchor_title_keeps_its_external_relation(start):
    anchor = "Focus before lunch"
    ask = relative_add_guard_ask(
        [_user(f'Add Vocal after "{anchor}"')],
        [_add(start_time=start, end_time=start[:3] + "30")],
        [_block(title=anchor)],
    )
    expected = (
        f"What start time should the new block have after {anchor}?" if start == "08:00" else None
    )
    assert ask == expected


def test_quoting_a_whole_command_does_not_hide_its_relative_constraint():
    assert relative_add_guard_ask(
        [_user('"Add Vocal after Gym"')],
        [_add(start_time="08:00", end_time="08:30")],
        [_block()],
    ) == "What start time should the new block have after Gym?"


def _screenshot_chat(answer):
    return [
        _user("разбор по антихрупкости после прогулки"),
        {
            "role": "assistant",
            "content": "После какого блока поставить новый?",
            "is_ask": True,
        },
        _user(answer),
    ]


_DAY = [
    _block(title="Kick-off", start="12:40", end="13:05"),
    _block(title="Lunch Walk", start="15:00", end="16:00"),
]


def test_answer_naming_a_block_resolves_unknown_anchor():
    """Regression: the answer to "which block?" was ignored, so the same
    question repeated forever."""
    assert relative_add_guard_ask(
        _screenshot_chat("Lunch Walk"), [_add()], _DAY
    ) == "Во сколько начать новый блок после блока «Lunch Walk»?"


def test_answer_anchor_accepts_a_timed_add_after_it():
    assert relative_add_guard_ask(
        _screenshot_chat("Lunch Walk"),
        [_add(start_time="16:00", end_time="16:30")],
        _DAY,
    ) is None


def test_answer_anchor_still_rejects_a_timed_add_before_it():
    assert relative_add_guard_ask(
        _screenshot_chat("lunch walk"),
        [_add(start_time="14:00", end_time="14:30")],
        _DAY,
    ) == "Во сколько начать новый блок после блока «Lunch Walk»?"


def test_answer_naming_no_block_keeps_asking_which_block():
    assert relative_add_guard_ask(
        _screenshot_chat("прогулка"), [_add()], _DAY
    ) == (
        "После какого блока поставить новый? "
        "Напишите название блока или время, например 15:40."
    )


def test_answer_disambiguates_between_named_anchors():
    blocks = [_block(title="Gym"), _block(title="Gym Stretch", start="10:00", end="10:30")]
    messages = [
        _user("add Vocal after Gym Stretch or Gym"),
        {"role": "assistant", "content": "Which one?", "is_ask": True},
        _user("Gym Stretch"),
    ]
    assert relative_add_guard_ask(messages, [_add()], blocks) == (
        "What start time should the new block have after Gym Stretch?"
    )


@pytest.mark.parametrize("request_text,expected", [
    ("добавь Вокал после Обеда", "После какого блока поставить новый?"),
    ("добавь Вокал перед Обедом", "Перед каким блоком поставить новый?"),
    ("добавь Вокал после Зала и после Обеда", "Во сколько начать новый блок?"),
])
def test_russian_requests_get_russian_questions(request_text, expected):
    assert relative_add_guard_ask([_user(request_text)], [_add()], [_block()]) == expected


def test_russian_before_question_names_the_anchor():
    assert relative_add_guard_ask(
        [_user("добавь Вокал до Зала")],
        [_add(start_time="09:10", end_time="09:35")],
        [_block(title="Зал")],
    ) == "Во сколько начать новый блок перед блоком «Зал»?"


def test_anchor_named_in_an_earlier_reply_still_constrains_a_clock_answer():
    messages = _screenshot_chat("Lunch Walk") + [
        {
            "role": "assistant",
            "content": "Во сколько начать новый блок после блока «Lunch Walk»?",
            "is_ask": True,
        },
        _user("14:00"),
    ]
    assert relative_add_guard_ask(
        messages, [_add(start_time="14:00", end_time="14:30")], _DAY
    ) == "Во сколько начать новый блок после блока «Lunch Walk»?"
    assert relative_add_guard_ask(
        messages, [_add(start_time="16:00", end_time="16:30")], _DAY
    ) is None


def test_correction_naming_two_blocks_does_not_fall_back_to_older_answer():
    messages = _screenshot_chat("Lunch Walk") + [
        {
            "role": "assistant",
            "content": "Во сколько начать новый блок после блока «Lunch Walk»?",
            "is_ask": True,
        },
        _user("нет, не Lunch Walk, а Kick-off"),
    ]
    assert relative_add_guard_ask(
        messages, [_add(start_time="14:00", end_time="14:30")], _DAY
    ) == "После какого блока поставить новый?"


def _ask(content="Во сколько?"):
    return {"role": "assistant", "content": content, "is_ask": True}


def test_reply_naming_two_blocks_still_constrains_a_later_clock_answer():
    messages = _screenshot_chat("Kick-off или Lunch Walk") + [_ask(), _user("14:00")]
    assert relative_add_guard_ask(
        messages, [_add(start_time="14:00", end_time="14:30")], _DAY
    ) == "После какого блока поставить новый?"


def test_ambiguous_correction_followed_by_clock_answer_keeps_asking():
    messages = _screenshot_chat("Lunch Walk") + [
        _ask(),
        _user("нет, не Lunch Walk, а Kick-off"),
        _ask(),
        _user("11:00"),
    ]
    assert relative_add_guard_ask(
        messages, [_add(start_time="11:00", end_time="11:30")], _DAY
    ) == "После какого блока поставить новый?"


def test_newest_reply_overrides_an_earlier_answer():
    messages = [
        _user("add Vocal after Kick-off or Lunch Walk"),
        _ask("Which one?"),
        _user("Kick-off"),
        _ask("What time?"),
        _user("actually Lunch Walk"),
    ]
    assert relative_add_guard_ask(messages, [_add()], _DAY) == (
        "What start time should the new block have after Lunch Walk?"
    )


def test_english_request_with_russian_reply_gets_russian_question():
    messages = [
        _user("add Vocal after Lunch"),
        _ask("Which existing block should the new block be placed after?"),
        _user("прогулка"),
    ]
    assert relative_add_guard_ask(messages, [_add()], _DAY) == (
        "После какого блока поставить новый?"
    )


def test_reply_that_is_a_title_with_a_command_word_resolves_the_anchor():
    blocks = _DAY + [_block(title="Schedule planning", start="15:30", end="16:00")]
    messages = _screenshot_chat("Schedule planning")
    assert relative_add_guard_ask(
        messages, [_add(start_time="08:00", end_time="08:30")], blocks
    ) == "Во сколько начать новый блок после блока «Schedule planning»?"


@pytest.mark.parametrize("answer", ['"Gym Stretch"', "«Gym Stretch»"])
def test_quoted_reply_picks_the_exact_title(answer):
    blocks = [_block(title="Gym"), _block(title="Gym Stretch", start="10:00", end="10:30")]
    messages = [
        _user("add Vocal after the workout"),
        _ask("Which one?"),
        _user(answer),
    ]
    assert relative_add_guard_ask(messages, [_add()], blocks) == (
        "What start time should the new block have after Gym Stretch?"
    )


def test_reply_can_pick_a_block_outside_the_requested_candidates():
    blocks = _DAY + [_block(title="Reading", start="17:00", end="17:30")]
    messages = [
        _user("add Vocal after Kick-off or Lunch Walk"),
        _ask("Which one?"),
        _user("Reading"),
    ]
    assert relative_add_guard_ask(messages, [_add()], blocks) == (
        "What start time should the new block have after Reading?"
    )


def test_clock_target_ignores_a_reply_that_names_a_block():
    messages = [
        _user("add Vocal before 10:00"),
        _ask("How long?"),
        _user("30 minutes, like Gym"),
    ]
    assert relative_add_guard_ask(
        messages, [_add(start_time="09:00", end_time="09:30")], [_block()]
    ) is None


def test_title_only_retry_after_error_keeps_the_relative_request():
    messages = [
        _user("add Vocal after Lunch Walk"),
        {"role": "assistant", "content": "Network error", "is_error": True},
        _user("Lunch Walk"),
    ]
    assert relative_add_guard_ask(
        messages, [_add(start_time="14:00", end_time="14:30")], _DAY
    ) == "What start time should the new block have after Lunch Walk?"


def test_reply_naming_a_command_word_title_and_another_block_keeps_asking():
    blocks = _DAY + [_block(title="Schedule planning", start="15:30", end="16:00")]
    messages = _screenshot_chat("Schedule planning или Lunch Walk")
    assert relative_add_guard_ask(messages, [_add()], blocks) == (
        "После какого блока поставить новый?"
    )
    later = messages + [_ask(), _user("08:00")]
    assert relative_add_guard_ask(
        later, [_add(start_time="08:00", end_time="08:30")], blocks
    ) == "После какого блока поставить новый?"


# Feature 0104: sequential idioms are not placement relations.
_SEQUENCE = [
    {"type": "add", "title": "Vocal", "category": "other"},
    {"type": "add", "title": "Stretching", "category": "other"},
    {"type": "add", "title": "Breakfast", "category": "other"},
]


@pytest.mark.parametrize("command", [
    "add Vocal, then Stretching, then Breakfast. without gap, one after another",
    "add Vocal, Stretching and Breakfast one after the other",
    "добавь Вокал, Растяжку и Завтрак один после другого",
    "добавь Вокал, Растяжку и Завтрак друг после друга",
])
def test_sequence_idiom_is_not_an_existing_block_relation(command):
    assert relative_add_guard_ask([_user(command)], _SEQUENCE, [_block()]) is None


def test_sequence_idiom_preserves_external_anchor():
    command = "add Vocal, Stretching, Breakfast after Gym, one after another"
    timed = [
        {**_SEQUENCE[0], "start_time": "09:30", "end_time": "10:00"},
        {**_SEQUENCE[1], "start_time": "10:00", "end_time": "10:15"},
        {**_SEQUENCE[2], "start_time": "10:15", "end_time": "10:45"},
    ]
    assert relative_add_guard_ask([_user(command)], timed, [_block()]) is None
    early = [{**timed[0], "start_time": "08:00", "end_time": "08:30"}, *timed[1:]]
    assert relative_add_guard_ask([_user(command)], early, [_block()]) == (
        "What start time should the new block have after Gym?"
    )


@pytest.mark.parametrize("idiom", ["один за другим", "друг за другом", "подряд"])
def test_russian_sequence_words_keep_a_real_relation(idiom):
    command = f"добавь Вокал и Растяжку {idiom} после Зала"
    blocks = [_block(title="Зал")]
    timed = [
        {**_SEQUENCE[0], "start_time": "09:30", "end_time": "10:00"},
        {**_SEQUENCE[1], "start_time": "10:00", "end_time": "10:15"},
    ]
    assert relative_add_guard_ask([_user(command)], timed, blocks) is None
    early = [{**timed[0], "start_time": "08:00", "end_time": "08:30"}, timed[1]]
    assert relative_add_guard_ask([_user(command)], early, blocks) == (
        "Во сколько начать новый блок после блока «Зал»?"
    )


# Feature 0104: natural clock answers and start clauses.
def _unbound(answer):
    return [_user("add Vocal after lunch"), _ask("Which existing block?"), _user(answer)]


@pytest.mark.parametrize("answer", [
    "vocal starts at 0945",
    "vocal starts at 09:45",
    "Вокал начинается в 0945",
    "Вокал начинается в 09:45",
    "09:45",
    "0945",
    "в 09:45",
])
def test_natural_clock_answer_resolves_unbound_relation(answer):
    actions = [_add(start_time="09:45", end_time="10:15")]
    assert relative_add_guard_ask(_unbound(answer), actions, [_block()]) is None
    assert actions == [_add(start_time="09:45", end_time="10:15")]


@pytest.mark.parametrize("answer,start,end", [
    ("14:00 for 30 minutes", "14:00", "14:30"),
    ("9:45 pm", "21:45", "22:15"),
    ("at 14:00", "14:00", "14:30"),
])
def test_clock_answers_accepted_today_stay_accepted(answer, start, end):
    actions = [_add(start_time=start, end_time=end)]
    assert relative_add_guard_ask(_unbound(answer), actions, [_block()]) is None


_GYM = _block(start="07:30", end="09:30")
_EXISTING_VOCAL = _block(title="Vocal", start="16:00", end="16:30")


@pytest.mark.parametrize("messages,actions,blocks", [
    (_unbound("30 minutes"), [_add(start_time="14:00", end_time="14:30")], [_block()]),
    (_unbound("0945 repetitions"), [_add(start_time="09:45", end_time="10:15")], [_block()]),
    (_unbound("Room 1015"), [_add(start_time="10:15", end_time="10:45")], [_block()]),
    (_unbound("2460"), [_add(start_time="09:45", end_time="10:15")], [_block()]),
    (_unbound("09:99"), [_add(start_time="09:45", end_time="10:15")], [_block()]),
    (_unbound("109450"), [_add(start_time="09:45", end_time="10:15")], [_block()]),
    (_unbound("vocal starts at 0945"), [_add()], [_block()]),
    (_unbound("vocal starts at 0945"), [_add(duration_minutes=30)], [_block()]),
    ([_user("add Vocal after lunch"), _ask(), _user("Gym"), _ask(),
      _user("vocal starts at 0800")], [_add(start_time="08:00", end_time="08:30")], [_GYM]),
    ([_user("add Vocal after Gym with a 15-minute gap"), _ask(),
      _user("vocal starts at 0935")], [_add(start_time="09:35", end_time="10:05")], [_GYM]),
    ([_user("add Vocal after Kick-off or Lunch Walk"), _ask(),
      _user("vocal starts at 1400")], [_add(start_time="14:00", end_time="14:30")], _DAY),
    (_screenshot_chat("Lunch Walk") + [_ask(), _user("нет, не Lunch Walk, а Kick-off"), _ask(),
                                       _user("вокал начинается в 1100")],
     [_add(start_time="11:00", end_time="11:30")], _DAY),
    (_unbound("Gym, vocal starts at 0900"), [_add(start_time="09:00", end_time="09:30")],
     [_GYM]),
    ([_user("add Vocal after lunch"), _ask(), _user("Gym"), _ask(),
      _user("vocal starts at 0900")], [_add(start_time="09:00", end_time="09:30")],
     [_GYM, _EXISTING_VOCAL]),
], ids=["duration", "quantity", "title-number", "hour-24", "minute-99", "long-number",
        "untimed", "untimed-duration", "before-resolved-anchor", "inside-gap",
        "several-candidates", "ambiguous-correction", "anchor-beside-clause",
        "same-title-subject"])
def test_clock_answer_does_not_bypass_relative_constraints(messages, actions, blocks):
    ask = relative_add_guard_ask(messages, actions, blocks)
    assert ask is not None
    if blocks[0] is _GYM and "Gym" in " ".join(m["content"] for m in messages):
        assert ask == "What start time should the new block have after Gym?"


def test_clock_answer_resolves_multi_relation_time_question():
    request = _user("add Vocal after Gym and Stretching after Vocal")
    generic = "What start time should the new block have?"
    two = [
        _add(start_time="09:45", end_time="10:15"),
        {"type": "add", "title": "Stretching", "category": "other",
         "start_time": "10:15", "end_time": "10:30"},
    ]
    for answer in ["vocal starts at 0945", "09:45"]:
        messages = [request, _ask(generic), _user(answer)]
        assert relative_add_guard_ask(messages, two, [_block()]) is None
    assert relative_add_guard_ask([request], two, [_block()]) == generic
    untimed_sibling = [two[0], {"type": "add", "title": "Stretching", "category": "other"}]
    assert relative_add_guard_ask(
        [request, _ask(generic), _user("09:45")], untimed_sibling, [_block()]
    ) == generic
    assert relative_add_guard_ask(
        [request, _ask(generic), _user("ok, go ahead")], two, [_block()]
    ) == generic


@pytest.mark.parametrize("request_text,answer,title", [
    ("add Vocal after lunch", "vocal starts at 0945", "Vocal"),
    ("добавь Вокал после обеда", "Вокал начинается в 0945", "Вокал"),
])
def test_start_clause_about_the_new_block_is_not_an_anchor(request_text, answer, title):
    blocks = [_GYM, _block(title=title, start="16:00", end="16:30")]
    action = {"type": "add", "title": title, "category": "other",
              "start_time": "09:45", "end_time": "10:15"}
    messages = [_user(request_text), _ask(), _user(answer)]
    assert relative_add_guard_ask(messages, [action], blocks) is None
    named = [_user(request_text), _ask(), _user(title)]
    assert relative_add_guard_ask(named, [action], blocks) is not None


@pytest.mark.parametrize("separator", ["!", "?"])
def test_block_named_before_an_exclamation_still_binds(separator):
    blocks = [_GYM, _EXISTING_VOCAL]
    action = {"type": "add", "title": "Vocal", "category": "other",
              "start_time": "09:15", "end_time": "09:45"}
    messages = [_user("add Vocal after lunch"), _ask(),
                _user(f"Gym{separator} vocal starts at 0915")]
    question = relative_add_guard_ask(messages, [action], blocks)
    assert question is not None and "Gym" in question


def test_start_clause_stays_a_start_clause_after_partial_completion():
    blocks = [_GYM, _block(title="Vocal", start="09:45", end="10:15")]
    messages = [
        _user("add Vocal and Stretching before lunch"),
        _ask("Which existing block should the new block be placed before?"),
        _user("vocal starts at 0945"),
        _ask("Some requested changes are still pending. Please clarify the remaining request."),
        _user("stretching starts at 1015"),
    ]
    stretching = {"type": "add", "title": "Stretching", "category": "other",
                  "start_time": "10:15", "end_time": "10:30"}
    assert relative_add_guard_ask(messages, [stretching], blocks) is None


# --- YER-255: a confirmed timed proposal without one anchor -------------------


def _confirmed_chat(request, reply="yes"):
    return [
        _user(request),
        {"role": "assistant", "content": "Should I add Vocal at 09:00?", "is_ask": True},
        _user(reply),
    ]


@pytest.mark.parametrize("request_text", [
    "add Vocal after the workout",
    "добавь Vocal после тренировки",
    "add Vocal after Gym and before Lunch",
])
def test_confirmed_timed_proposal_without_a_resolved_anchor_applies(request_text):
    # Gym is the only block. In the two-relation case 15:00 keeps "after Gym",
    # and "Lunch" names no block, so the confirmation settles that relation.
    assert relative_add_guard_ask(
        _confirmed_chat(request_text),
        [_add(start_time="15:00", end_time="15:25")],
        [_block()],
        confirmed=True,
    ) is None


def test_unconfirmed_yes_without_a_resolved_anchor_still_asks():
    assert relative_add_guard_ask(
        _confirmed_chat("add Vocal after the workout"),
        [_add(start_time="15:00", end_time="15:25")],
        [_block()],
    ) == "Which existing block should the new block be placed after?"


def test_confirmed_untimed_proposal_without_an_anchor_still_asks():
    assert relative_add_guard_ask(
        _confirmed_chat("add Vocal after the workout"),
        [_add(duration_minutes=25)],
        [_block()],
        confirmed=True,
    ) == "Which existing block should the new block be placed after?"


def test_confirmed_proposal_with_an_ambiguous_anchor_still_asks():
    assert relative_add_guard_ask(
        _confirmed_chat("add Vocal after Gym"),
        [_add(start_time="15:00", end_time="15:25")],
        [_block(), _block(start="12:00", end="12:30")],
        confirmed=True,
    ) == "Which existing block should the new block be placed after?"


def test_confirmed_two_relation_proposal_checks_each_resolved_anchor():
    blocks = [_block(), _block("Lunch", "13:00", "14:00")]
    chat = _confirmed_chat("add Vocal after Gym and before Lunch")
    assert relative_add_guard_ask(
        chat, [_add(start_time="10:00", end_time="10:25")], blocks, confirmed=True
    ) is None
    assert relative_add_guard_ask(
        chat, [_add(start_time="08:00", end_time="08:25")], blocks, confirmed=True
    ) == "What start time should the new block have after Gym?"
    assert relative_add_guard_ask(
        chat, [_add(start_time="13:30", end_time="14:30")], blocks, confirmed=True
    ) == "What start time should the new block have before Lunch?"


def test_confirmed_two_relation_proposal_with_an_ambiguous_anchor_asks():
    blocks = [_block(), _block(start="11:00", end="11:30")]
    assert relative_add_guard_ask(
        _confirmed_chat("add Vocal after Gym and before Lunch"),
        [_add(start_time="15:00", end_time="15:25")],
        blocks,
        confirmed=True,
    ) == "Which existing block should the new block be placed after?"


def test_confirmed_timed_proposal_with_no_parsed_relation_still_asks(monkeypatch):
    # A re-parse that finds no relation must not pass as a confirmed request.
    import ai.relative_add_guard as guard

    monkeypatch.setattr(guard, "_relations_after_prefix", lambda *args, **kwargs: [])
    monkeypatch.setattr(guard, "_active_request_index", lambda messages, *args: 0)
    assert relative_add_guard_ask(
        _confirmed_chat("add Vocal after the workout"),
        [_add(start_time="15:00", end_time="15:25")],
        [_block()],
        confirmed=True,
    ) == "What start time should the new block have?"


def test_confirmed_two_relation_proposal_skips_a_clock_relation():
    blocks = [_block(), _block("Lunch", "13:00", "14:00")]
    chat = _confirmed_chat("add Vocal after 10:00 and before Lunch")
    assert relative_add_guard_ask(
        chat, [_add(start_time="11:00", end_time="11:25")], blocks, confirmed=True
    ) is None
    assert relative_add_guard_ask(
        chat, [_add(start_time="13:30", end_time="14:30")], blocks, confirmed=True
    ) == "What start time should the new block have before Lunch?"


def test_confirmed_russian_two_relation_proposal_asks_in_russian():
    assert relative_add_guard_ask(
        _confirmed_chat("добавь Vocal после Gym и перед Lunch"),
        [_add(start_time="08:00", end_time="08:25")],
        [_block(), _block("Lunch", "13:00", "14:00")],
        confirmed=True,
    ) == "Во сколько начать новый блок после блока «Gym»?"


def test_confirmed_two_relation_proposal_keeps_the_requested_gap():
    blocks = [_block(), _block("Lunch", "13:00", "14:00")]
    chat = _confirmed_chat("add Vocal after Gym with a 15-minute gap and before Lunch")
    assert relative_add_guard_ask(
        chat, [_add(start_time="09:40", end_time="10:05")], blocks, confirmed=True
    ) == "What start time should the new block have after Gym?"
    assert relative_add_guard_ask(
        chat, [_add(start_time="09:45", end_time="10:10")], blocks, confirmed=True
    ) is None


def test_confirmed_proposal_checks_an_anchor_named_in_an_earlier_reply():
    messages = [
        _user("add Vocal after the workout"),
        {"role": "assistant", "content": "Which block?", "is_ask": True},
        _user("Gym"),
        {"role": "assistant", "content": "Should I add Vocal at 08:00?", "is_ask": True},
        _user("yes"),
    ]
    assert relative_add_guard_ask(
        messages, [_add(start_time="08:00", end_time="08:25")], [_block()], confirmed=True
    ) == "What start time should the new block have after Gym?"
    assert relative_add_guard_ask(
        messages, [_add(start_time="10:00", end_time="10:25")], [_block()], confirmed=True
    ) is None


def test_confirmed_two_relation_proposal_after_an_anchor_reply_still_asks():
    # The reply named Gym, but nothing ties it to "the workout" or to "Lunch",
    # so the confirmation cannot settle the unresolved relation.
    messages = [
        _user("add Vocal after the workout and before Lunch"),
        {"role": "assistant", "content": "Which block?", "is_ask": True},
        _user("Gym"),
        {"role": "assistant", "content": "Should I add Vocal at 08:00?", "is_ask": True},
        _user("yes"),
    ]
    assert relative_add_guard_ask(
        messages, [_add(start_time="08:00", end_time="08:25")], [_block()], confirmed=True
    ) == "What start time should the new block have?"


_WRAP_UP = _block(title="wrap-up", start="21:05", end="21:30")
_BUSY = _add(start_time="15:40", end_time="21:00")
_BEFORE_RU = "Перед каким блоком поставить новый?"
_BEFORE_RU_HINT = f"{_BEFORE_RU} Напишите название блока или время, например 15:40."


@pytest.mark.parametrize("request_text", [
    "добавь блок Занято с текущего времени до 2100",
    "просто поставь этот блок с 1540 до 2100",
    "добавь Занято с 15:40 до 21:00",
    "добавь Занято с 1540 до 2100, это работа",
    "добавь Занято до 2100 на 5 часов",
    "add Busy before 2100",
    "add Busy before 2100 tomorrow",
    "добавь Занято до 2100 сегодня",
    "добавь Занято до 2100 (важно)",
    "добавь Занято до 2100\nспасибо",
    "добавь Занято с 15:40 до девяти вечера",
    "добавь Занято с трёх часов дня до девяти вечера",
    "добавь Занято с текущего времени до конца дня",
])
def test_interval_and_compact_clock_are_not_a_block(request_text):
    """#479: "до 2100" was read as "before a block" and asked forever."""
    assert relative_add_guard_ask([_user(request_text)], [_BUSY], [_WRAP_UP]) is None


@pytest.mark.parametrize("request_text,action", [
    ("добавь встречу с Петей до обеда", _BUSY),
    ("добавь Занято до конца дня", _BUSY),
    ("добавь Занято с 15:40 до девяти вечера", _add()),
    ("добавь Вокал до 2024 ревью", _BUSY),
    ("добавь Вокал до 2460", _BUSY),
    ("добавь Вокал перед обедом", _BUSY),
    ("добавь Занято с 15 минутами запаса до ужина", _BUSY),
    ("добавь Вокал до 2015 года", _BUSY),
    ("добавь Занято с 15 до ужина", _add(start_time="22:00", end_time="23:00")),
    ("добавь Занято с 15:40 до ужина", _add(start_time="22:00", end_time="23:00")),
])
def test_unknown_block_before_a_relation_still_asks(request_text, action):
    assert relative_add_guard_ask([_user(request_text)], [action], [_WRAP_UP]) == _BEFORE_RU


@pytest.mark.parametrize("title", ["wrap-up", "2100"])
def test_interval_that_ends_at_a_block_is_still_checked(title):
    block = _block(title=title, start="20:00", end="20:30")
    request = [_user(f"добавь Занято с 15:40 до {title}")]
    assert relative_add_guard_ask(request, [_BUSY], [block]) == (
        f"Во сколько начать новый блок перед блоком «{title}»?"
    )
    fits = _add(start_time="15:40", end_time="20:00")
    assert relative_add_guard_ask(request, [fits], [block]) is None


@pytest.mark.parametrize("title,tail", [
    ("Встреча", "встречи"), ("Тренировка", "тренировки"), ("Работа", "работы"),
    ("Созвон с командой", "созвона"), ("Сон", "сна"), ("Рабочий стол", "рабочего стола"),
    ("Конец дня", "конца дня"), ("Ночь", "начала ночи"),
])
def test_interval_that_may_end_at_a_block_still_asks(title, tail):
    block = _block(title=title, start="18:00", end="19:00")
    request = [_user(f"добавь Занято с 15:40 до {tail}")]
    assert relative_add_guard_ask(request, [_BUSY], [block]) is not None


@pytest.mark.parametrize("start", ["15 часов", "3", "3 часов дня"])
def test_interval_from_a_bare_hour_checks_the_start(start):
    request = [_user(f"добавь Занято с {start} до девяти вечера")]
    evening = _block(title="Вечерняя прогулка", start="22:00", end="22:30")
    fits = _add(start_time="15:00", end_time="21:00")
    assert relative_add_guard_ask(request, [fits], [evening]) is None
    wrong = _add(start_time="16:00", end_time="21:00")
    assert relative_add_guard_ask(request, [wrong], [evening]) == _BEFORE_RU


@pytest.mark.parametrize("title,end", [
    ("Пить воду", "пяти"), ("Путь домой", "пяти вечера"), ("Семья", "семи"),
    ("Вечерняя прогулка", "девяти часов вечера"),
])
def test_spoken_hour_is_not_a_similar_block_title(title, end):
    block = _block(title=title, start="22:00", end="22:30")
    request = [_user(f"добавь Занято с 15:40 до {end}")]
    assert relative_add_guard_ask(request, [_BUSY], [block]) is None


def test_confirmed_relations_accept_a_compact_clock():
    messages = _confirmed_chat("add Vocal after 1000 and before 2100")
    actions = [_add(start_time="11:00", end_time="11:30")]
    assert relative_add_guard_ask(messages, actions, [_block()], confirmed=True) is None


def test_a_repeated_question_says_what_to_answer():
    messages = [_user("добавь Занято до конца дня"), _ask(_BEFORE_RU), _user("перев врап-а")]
    first = relative_add_guard_ask(messages, [_BUSY], [_WRAP_UP])
    assert first == _BEFORE_RU_HINT
    messages += [_ask(first), _user("не знаю")]
    assert relative_add_guard_ask(messages, [_BUSY], [_WRAP_UP]) == _BEFORE_RU_HINT
    messages += [_ask(first), _user("15:40")]
    assert relative_add_guard_ask(messages, [_BUSY], [_WRAP_UP]) is None


def test_a_repeated_english_question_says_what_to_answer():
    messages = [
        _user("add Vocal after Lunch"),
        _ask("Which existing block should the new block be placed after?"),
        _user("hmm"),
    ]
    assert relative_add_guard_ask(messages, [_add()], [_block()]) == (
        "Which existing block should the new block be placed after? "
        "Name a block or give a time, such as 15:40."
    )
