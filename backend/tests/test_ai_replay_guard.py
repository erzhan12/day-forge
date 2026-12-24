"""Unit tests for ``ai.replay_guard`` (feature 0083, issue #219).

Pure module — stdlib only, no Django, no DB. See
``docs/features/0083_PLAN.md`` §B2 for the algorithm this pins.
"""

import pytest
from ai.replay_guard import (
    CONFIRMATION_TITLE_ASK,
    GUARD_ASK_PREFIX,
    REPLAY_GUARD_REASON_CODE,
    build_guard_ask,
    find_replayed_actions,
)


def _u(text, **flags):
    return {"role": "user", "content": text, **flags}


def _a(text, **flags):
    return {"role": "assistant", "content": text, **flags}


def _add(title):
    return {"type": "add", "title": title}


class TestConstants:
    def test_reason_code(self):
        assert REPLAY_GUARD_REASON_CODE == "replay_guard"

    def test_ask_prefix(self):
        assert GUARD_ASK_PREFIX == "I did not change the schedule:"


class TestSuffixStrippingAndNormalisation:
    def test_numeric_suffix_flagged_as_replay(self):
        messages = [_u("add Momentum (Personal)"), _a("Added Momentum"), _u("Notes")]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    def test_numeric_suffix_with_space_flagged(self):
        messages = [_u("add Momentum"), _a("Added Momentum"), _u("Notes")]
        assert find_replayed_actions([_add("Momentum [12]")], messages) == (0,)

    def test_bracketed_non_numeric_suffix_not_stripped(self):
        # "GridBot[Note]" is not a duplicate-counter suffix — kept whole, and
        # the whole string ("gridbot[note]") never appears in the prior text,
        # so this is a first-time title, not a replay.
        messages = [_u("add Momentum"), _a("Added Momentum"), _u("add GridBot[Note]")]
        assert find_replayed_actions([_add("GridBot[Note]")], messages) == ()

    def test_case_and_whitespace_normalised(self):
        messages = [_u("add momentum"), _a("Added momentum"), _u("Notes")]
        assert find_replayed_actions([_add("  MOMENTUM  ")], messages) == (0,)


class TestStepATraceability:
    def test_any_token_overlap_allows_rule_driven_naming(self):
        messages = [_u("Gym Session"), _a("Added Gym Session"), _u("add gym")]
        assert find_replayed_actions([_add("Gym Session")], messages) == ()

    def test_digit_only_latest_turn_never_counts_as_traceable(self):
        messages = [_u("add Momentum"), _a("Momentum does not fit."), _u("14:00")]
        assert find_replayed_actions([_add("Momentum")], messages) == (0,)

    def test_cyrillic_traceable(self):
        messages = [_u("добавь обед"), _a("Added"), _u("обед")]
        assert find_replayed_actions([_add("Обед")], messages) == ()

    def test_cyrillic_not_traceable_is_flagged(self):
        messages = [_u("добавь Обед"), _a("Added"), _u("Заметки")]
        assert find_replayed_actions([_add("Обед")], messages) == (0,)

    def test_step_b_needs_evidence(self):
        messages = [_u("something else"), _a("ok"), _u("Обед")]
        assert find_replayed_actions([_add("Lunch")], messages) == ()

    def test_vacuous_title_never_flagged(self):
        messages = [_u("add Momentum"), _a("Added Momentum"), _u("Notes")]
        assert find_replayed_actions([_add("🏋️")], messages) == ()

    def test_single_message_transcript_never_flagged(self):
        messages = [_u("add Momentum[2]")]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == ()


class TestIsAskChecksOlderTurns:
    def test_pending_ask_still_flags_add_from_older_completed_turn(self):
        messages = [
            _u("add Momentum (Personal)"),
            _a("Added Momentum"),
            _u("add Notes"),
            _a("What time?", is_ask=True),
            _u("14:00"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    def test_pending_add_is_allowed_when_no_older_replay_evidence(self):
        messages = [
            _u("add Momentum"),
            _a("What time?", is_ask=True),
            _u("14:00"),
        ]
        assert find_replayed_actions([_add("Momentum")], messages) == ()

    def test_two_clarifications_keep_original_add_pending_and_older_add_guarded(self):
        messages = [
            _u("add Vocal"),
            _a("Added Vocal"),
            _u("add Stretching after Vocal"),
            _a("How long?", is_ask=True),
            _u("25 minutes"),
            _a("Past or from now?", is_ask=True),
            _u("past"),
        ]
        assert find_replayed_actions([_add("Stretching")], messages) == ()
        assert find_replayed_actions([_add("Vocal[2]")], messages) == (0,)

    def test_partial_apply_does_not_repeat_existing_sibling_after_ask(self):
        messages = [
            _u("add Gym and Vocal"),
            _a("Added Gym. When should Vocal start?", is_ask=True, applied_add_block_ids=[1]),
            _u("15 minutes"),
        ]
        assert find_replayed_actions(
            [_add("Gym[2]"), _add("Vocal")], messages, existing_blocks={1: "Gym"}
        ) == (0,)

    def test_latest_explicit_repeat_still_allows_existing_title_after_ask(self):
        messages = [
            _u("add Gym and Vocal"),
            _a("Added Gym. When should Vocal start?", is_ask=True, applied_add_block_ids=[1]),
            _u("add Gym again"),
        ]
        assert find_replayed_actions([_add("Gym[2]")], messages, existing_blocks={1: "Gym"}) == ()

    def test_prior_single_add_repeat_survives_time_clarification(self):
        messages = [
            _u("add Vocal"),
            _a("Added Vocal"),
            _u("add Gym after Vocal"),
            _a("Past or from now forward?", is_ask=True, applied_add_block_ids=[]),
            _u("past"),
        ]
        assert find_replayed_actions(
            [_add("Gym[2]")], messages, existing_blocks={1: "Gym", 2: "Vocal"}
        ) == ()
        assert find_replayed_actions(
            [_add("Vocal[2]")], messages, existing_blocks={1: "Gym", 2: "Vocal"}
        ) == (0,)

    def test_multi_add_still_blocks_already_applied_sibling(self):
        messages = [
            _u("add Gym plus Vocal"),
            _a("When should Vocal start?", is_ask=True, applied_add_block_ids=[1]),
            _u("15 minutes"),
        ]
        assert find_replayed_actions([_add("Gym[2]")], messages, existing_blocks={1: "Gym"}) == (
            0,
        )

    def test_partial_apply_across_two_asks(self):
        messages = [
            _u("add Gym plus Vocal"),
            _a("When should Vocal start?", is_ask=True, applied_add_block_ids=[1]),
            _u("after lunch"),
            _a("Past or from now?", is_ask=True, applied_add_block_ids=[]),
            _u("past"),
        ]
        assert find_replayed_actions(
            [_add("Gym[2]"), _add("Vocal")], messages, existing_blocks={1: "Gym"}
        ) == (0,)

    def test_title_explicitly_repeated_in_latest_answer_is_allowed(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum"),
            _u("add Notes"),
            _a("What time?", is_ask=True),
            _u("add Momentum again"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == ()

    def test_is_ask_false_still_flags(self):
        messages = [
            _u("add Momentum (Personal)"),
            _a("Added Momentum", is_ask=False),
            _u("Notes"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    def test_is_ask_absent_still_flags(self):
        messages = [_u("add Momentum (Personal)"), _a("Added Momentum"), _u("Notes")]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)


class TestIsErrorRetryWidening:
    def test_simple_retry_of_never_applied_add_is_allowed(self):
        messages = [_u("add Momentum"), _a("AI chat failed", is_error=True), _u("try again")]
        assert find_replayed_actions([_add("Momentum")], messages) == ()

    def test_retry_after_success_and_new_failure_still_flags_earlier_add(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum"),
            _u("add Gym"),
            _a("AI chat failed", is_error=True),
            _u("Notes"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    def test_failed_turn_mentioning_older_title_does_not_whitelist_it(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum"),
            _u("add Gym after Momentum"),
            _a("AI chat failed", is_error=True),
            _u("Notes"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    def test_repeat_after_success_then_failure_still_flagged(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum"),
            _u("add Momentum"),
            _a("AI chat failed", is_error=True),
            _u("Notes"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    def test_chained_failures_excluded_from_prior_text(self):
        messages = [
            _u("add Momentum"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions([_add("Momentum")], messages) == ()

    def test_failure_after_ask_answer_allows_traceable_retry(self):
        messages = [
            _u("add Momentum 09:00-10:00"),
            _a(
                "Momentum does not fit at that time. Please give it a concrete "
                "free start and end time.",
                is_ask=True,
            ),
            _u("14:00"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions([_add("Momentum")], messages) == ()

    def test_two_pending_asks_survive_failed_answer_retry(self):
        messages = [
            _u("add Stretch"),
            _a("Added Stretch"),
            _u("add Gym"),
            _a("How long should Gym be?", is_ask=True, applied_add_block_ids=[]),
            _u("30 minutes"),
            _a("Past or from now forward?", is_ask=True, applied_add_block_ids=[]),
            _u("past"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions([_add("Gym")], messages, existing_blocks={1: "Stretch"}) == ()
        assert find_replayed_actions(
            [_add("Stretch[2]")], messages, existing_blocks={1: "Stretch"}
        ) == (0,)

    def test_two_pending_asks_survive_repeated_error_chain(self):
        messages = [
            _u("add Gym"),
            _a("How long should Gym be?", is_ask=True, applied_add_block_ids=[]),
            _u("30 minutes"),
            _a("Past or from now forward?", is_ask=True, applied_add_block_ids=[]),
            _u("past"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions([_add("Gym")], messages) == ()

    def test_older_block_mentioned_in_first_ask_stays_replay_evidence(self):
        messages = [
            _u("add Stretch"),
            _a("Added Stretch"),
            _u("add Gym after Stretch"),
            _a(
                "When should Gym start after Stretch?",
                is_ask=True,
                applied_add_block_ids=[],
            ),
            _u("14:00"),
            _a("Past or from now forward?", is_ask=True, applied_add_block_ids=[]),
            _u("past"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions(
            [_add("Stretch[2]")], messages, existing_blocks={1: "Stretch"}
        ) == (0,)
        assert find_replayed_actions([_add("Gym")], messages, existing_blocks={1: "Stretch"}) == ()

    def test_failed_answer_keeps_partially_applied_sibling_as_evidence(self):
        messages = [
            _u("add Momentum and Gym"),
            _a(
                "Added Momentum. What time should Gym start?",
                is_ask=True,
                applied_add_block_ids=[1],
            ),
            _u("14:00"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions(
            [_add("Momentum[2]"), _add("Gym")], messages, existing_blocks={1: "Momentum"}
        ) == (0,)

    def test_failed_answer_does_not_treat_preexisting_title_as_applied_sibling(self):
        messages = [
            _u("add Gym"),
            _a("What time should Gym start?", is_ask=True, applied_add_block_ids=[]),
            _u("14:00"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions([_add("Gym")], messages, existing_blocks={1: "Gym"}) == ()

    def test_older_client_failed_answer_fails_closed_for_same_title(self):
        messages = [
            _u("add Gym"),
            _a("What time should Gym start?", is_ask=True),
            _u("14:00"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions([_add("Gym[2]")], messages, existing_blocks={1: "Gym"}) == (
            0,
        )

    def test_sibling_applied_in_ask_triggering_turn_still_flagged(self):
        messages = [
            _u("add Momentum, Gym 09:00"),
            _a(
                "Gym does not fit at that time. Please give it a concrete free "
                "start and end time.",
                is_ask=True,
            ),
            _u("14:00"),
            _a("AI chat failed", is_error=True),
            _u("Notes"),
        ]
        assert find_replayed_actions(
            [_add("Momentum[2]")], messages, existing_blocks={1: "Momentum"}
        ) == (0,)

    def test_failure_after_ask_answer_does_not_whitelist_older_adds(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum"),
            _u("add Gym 09:00"),
            _a(
                "Gym does not fit at that time. Please give it a concrete free "
                "start and end time.",
                is_ask=True,
            ),
            _u("14:00"),
            _a("AI chat failed", is_error=True),
            _u("Notes"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)
        assert find_replayed_actions([_add("Gym")], messages) == ()

    def test_non_contiguous_failures_keep_k_at_contiguous_chain_start(self):
        messages = [
            _u("add Gym"),
            _a("AI chat failed", is_error=True),
            _u("add Momentum"),
            _a("Added Momentum"),
            _u("add TCO"),
            _a("AI chat failed", is_error=True),
            _u("Notes"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    def test_earliest_guard_ask_cannot_whitelist_rejected_title_after_two_asks(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum"),
            _u("Notes"),
            _a(
                'I did not change the schedule: "Momentum[2]" is not something '
                "you asked for in your last message. What would you like to add?",
                is_ask=True,
                applied_add_block_ids=[],
            ),
            _u("Notes"),
            _a("Which category should Momentum use?", is_ask=True, applied_add_block_ids=[]),
            _u("personal"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)


class TestStopwordOnlyTitles:
    def test_stopword_only_title_falls_back_to_letter_tokens_not_permissive(self):
        messages = [_u("add IT"), _a("Added IT"), _u("Notes")]
        assert find_replayed_actions([_add("IT[2]")], messages) == (0,)

    def test_stopword_only_title_legitimate_case_one(self):
        messages = [
            _u("add Gym"),
            _a("Added Gym"),
            _u("move it later"),
            _a("Moved it"),
            _u("add IT"),
        ]
        assert find_replayed_actions([_add("IT")], messages) == ()

    def test_stopword_only_title_legitimate_case_two(self):
        messages = [_u("add IT"), _a("Added IT"), _u("add IT")]
        assert find_replayed_actions([_add("IT[2]")], messages) == ()

    def test_stopword_only_title_token_fallback_not_whole_title(self):
        messages = [_u("add on call with me"), _a("Added"), _u("Notes")]
        assert find_replayed_actions([_add("Me On")], messages) == (0,)

    def test_stopword_only_title_on_failed_answer_path(self):
        messages = [
            _u("add IT 09:00-10:00"),
            _a(
                "IT does not fit at that time. Please give it a concrete free "
                "start and end time.",
                is_ask=True,
            ),
            _u("14:00"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions([_add("IT")], messages) == ()

    def test_guard_ask_is_never_ask_text_evidence(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum"),
            _u("Notes"),
            _a(
                'I did not change the schedule: "Momentum[2]" is not something '
                "you asked for in your last message. What would you like to add?",
                is_ask=True,
            ),
            _u("Notes"),
            _a("AI chat failed", is_error=True),
            _u("try again"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)


class TestPrefixTightness:
    def test_short_common_prefix_with_remainder_three_does_not_bridge_step_a(self):
        messages = [_u("add Work"), _a("Added Work"), _u("schedule a workout")]
        assert find_replayed_actions([_add("Work[2]")], messages) == (0,)

    def test_workshop_remainder_four_no_step_a_match(self):
        messages = [_u("add Work"), _a("Added Work"), _u("workshop")]
        assert find_replayed_actions([_add("Work[2]")], messages) == (0,)

    def test_notebook_remainder_four_no_step_a_match(self):
        messages = [_u("add Notes"), _a("Added Notes"), _u("notebook")]
        assert find_replayed_actions([_add("Notes")], messages) == (0,)

    def test_plant_planning_no_match_so_no_step_b_evidence(self):
        messages = [_u("add planning session"), _a("Added"), _u("Обед")]
        assert find_replayed_actions([_add("Plant")], messages) == ()

    def test_cross_language_repeat_with_prior_mention_flagged(self):
        messages = [_u("add Lunch"), _a("Added Lunch"), _u("Обед")]
        assert find_replayed_actions([_add("Lunch[2]")], messages) == (0,)

    def test_short_token_inflection_below_four_chars_is_flagged(self):
        messages = [_u("add gym"), _a("Added gym"), _u("two more gyms")]
        assert find_replayed_actions([_add("Gym[2]")], messages) == (0,)

    def test_stopwords_excluded_from_token_match(self):
        messages = [_u("Plan for Friday"), _a("Added"), _u("add notes for later")]
        assert find_replayed_actions([_add("Plan for Friday[2]")], messages) == (0,)


class TestInflectionAllowed:
    def test_english_plural_inflection_allowed(self):
        messages = [_u("add meeting"), _a("Added meeting"), _u("two more meetings")]
        assert find_replayed_actions([_add("Meeting[2]")], messages) == ()

    def test_russian_case_inflection_allowed(self):
        messages = [_u("добавь обед"), _a("Added"), _u("ещё обеда")]
        assert find_replayed_actions([_add("Обед[2]")], messages) == ()

    def test_unrelated_words_no_prefix_match_flagged(self):
        messages = [_u("add Momentum"), _a("Added Momentum"), _u("Notes")]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)


class TestOnlyRealAskDisablesGuard:
    def test_question_shaped_explanation_without_is_ask_still_enforced(self):
        messages = [_u("add Gym"), _a("Shall I add Gym?"), _u("yes")]
        assert find_replayed_actions([_add("Gym")], messages) == (0,)


class TestScope:
    def test_non_add_actions_never_returned(self):
        messages = [_u("add Momentum"), _a("Added Momentum"), _u("remove it")]
        actions = [{"type": "remove", "task_id": 1}]
        assert find_replayed_actions(actions, messages) == ()

    def test_returns_all_offending_indices_for_multi_add(self):
        messages = [_u("add Momentum"), _a("Added Momentum"), _u("Notes")]
        actions = [_add("Momentum[2]"), _add("Momentum[3]"), _add("Notes")]
        assert find_replayed_actions(actions, messages) == (0, 1)


class TestGuardAskCopy:
    def test_short_title_quoted_verbatim(self):
        ask = build_guard_ask("Momentum[2]")
        assert ask.startswith(GUARD_ASK_PREFIX)
        assert '"Momentum[2]"' in ask

    def test_long_title_truncated_with_ellipsis(self):
        ask = build_guard_ask("x" * 80)
        assert '"' + "x" * 60 + '..."' in ask
        assert "x" * 61 not in ask


def _english_dialogue(**ask_flags):
    """YER-230: the 07.12 ~20:07 conversation, English[3] already in the day."""
    flags = {"is_ask": True, **ask_flags}
    return [
        _u("English"),
        _a("Added English[3]."),
        _u("English at 2005"),
        _a(
            "Should I add English[4] at 20:05 anyway, or pick another time such as 20:35?",
            **flags,
        ),
        _u("add anywhay"),
        _a("No free slot fits anyway in your day window. Try a shorter duration.", **flags),
        _u("add English at 2005 - 2030"),
        _a(
            "20:05 has passed and would leave no gap before Music. "
            "Should I add English[4] at 20:05–20:30 anyway?",
            **flags,
        ),
    ]


_ENGLISH_BLOCKS = {1: "English[3]", 2: "Music"}


class TestConfirmationAfterAsk:
    """YER-230: a confirmation answers the question the assistant just asked."""

    @pytest.mark.parametrize("reply", ["add anyway", "yes", "add anywhay", "ok", "sure"])
    def test_confirmation_applies_the_asked_numbered_title(self, reply):
        messages = [*_english_dialogue(applied_add_block_ids=[]), _u(reply)]
        assert (
            find_replayed_actions([_add("English[4]")], messages, existing_blocks=_ENGLISH_BLOCKS)
            == ()
        )

    def test_fail_closed_does_not_count_english3_as_applied_english4(self):
        messages = [*_english_dialogue(), _u("add anyway")]
        assert (
            find_replayed_actions([_add("English[4]")], messages, existing_blocks=_ENGLISH_BLOCKS)
            == ()
        )

    def test_fail_closed_still_blocks_the_same_existing_title(self):
        messages = [
            _u("add Gym and Walk"),
            _a("Added Gym. Should I add Walk at 06:00 anyway?", is_ask=True),
            _u("yes"),
        ]
        assert find_replayed_actions([_add("Gym")], messages, existing_blocks={1: "Gym"}) == (0,)

    def test_fail_closed_needs_the_exact_numbered_title_in_the_ask(self):
        messages = [
            _u("add English"),
            _a("Should I add it at 20:05 anyway?", is_ask=True),
            _u("yes"),
        ]
        assert find_replayed_actions(
            [_add("English[4]")], messages, existing_blocks=_ENGLISH_BLOCKS
        ) == (0,)

    def test_ask_text_is_only_evidence_for_a_confirmation(self):
        # Issue #219 control: a non-confirmation answer cannot borrow the ask.
        messages = [
            _u("add Momentum"),
            _a("Added Momentum."),
            _u("Notes later"),
            _a("When should Notes start? Momentum ends at 10:00.", is_ask=True),
            _u("at 11"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    def test_bare_title_after_ask_still_flags_older_add(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum."),
            _u("add Notes"),
            _a("Should I add Notes at 06:00 anyway?", is_ask=True, applied_add_block_ids=[]),
            _u("Notes"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    def test_guard_ask_in_chain_is_never_confirmed(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum."),
            _u("Notes"),
            _a(build_guard_ask("Momentum[2]"), is_ask=True, applied_add_block_ids=[]),
            _u("yes"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)

    @pytest.mark.parametrize(
        ("reply", "title"),
        [
            ("add anywhay", "anyway"),
            ("add anyway", "Anyway"),
            ("yes", "Yes"),
            ("go ahead", "Go"),
            ("всё равно", "Равно"),
        ],
    )
    def test_confirmation_word_is_never_a_title(self, reply, title):
        messages = [
            _u("English at 2005"),
            _a("Should I add English[4] at 20:05 anyway?", is_ask=True, applied_add_block_ids=[]),
            _u(reply),
        ]
        assert find_replayed_actions([_add(title)], messages) == (0,)

    @pytest.mark.parametrize("title", ["Go", "Fine"])
    def test_lone_weak_word_can_name_a_block(self, title):
        # YER-232: "Go" answers "Which block?" with a title, not with a yes.
        messages = [
            _u("add a block at 10"),
            _a("Which block should I add?", is_ask=True, applied_add_block_ids=[]),
            _u(title),
        ]
        assert find_replayed_actions([_add(title)], messages) == ()

    def test_confirmation_word_title_is_flagged_without_an_ask(self):
        assert find_replayed_actions([_add("anyway")], [_u("add anywhay")]) == (0,)

    @pytest.mark.parametrize("applied", [{"applied_add_block_ids": []}, {}])
    def test_confirmation_after_confirmation_title_ask_uses_the_earlier_ask(self, applied):
        # PR 370 review: the "anyway" rejection must not hide the real question.
        messages = [
            _u("English"),
            _a("Added English[3]."),
            _u("English at 2005"),
            _a("Should I add English[4] at 20:05 anyway?", is_ask=True, **applied),
            _u("add anywhay"),
            _a(CONFIRMATION_TITLE_ASK, is_ask=True, **applied),
            _u("yes"),
        ]
        assert (
            find_replayed_actions([_add("English[4]")], messages, existing_blocks=_ENGLISH_BLOCKS)
            == ()
        )
        assert find_replayed_actions([_add("anyway")], messages) == (0,)

    def test_only_confirmation_title_asks_give_no_evidence(self):
        messages = [
            _u("add Momentum"),
            _a("Added Momentum."),
            _u("anyway"),
            _a(CONFIRMATION_TITLE_ASK, is_ask=True, applied_add_block_ids=[]),
            _u("yes"),
        ]
        assert find_replayed_actions([_add("Momentum[2]")], messages) == (0,)
