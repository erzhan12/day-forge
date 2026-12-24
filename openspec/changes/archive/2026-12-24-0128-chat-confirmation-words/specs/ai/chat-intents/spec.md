## MODIFIED Requirements

### Requirement: Confirmation replies to a pending question
The system SHALL treat a short confirmation such as "yes", "ok", "sure", "anyway" or "add anyway", including one-typo variants, answering an open intent as a continuation, never a new command. When every saved item is an add with known title, category, start and end, it SHALL apply them from the saved scope without a provider call or rate-limit token.
Enforced: backend/ai/views.py::ai_chat, backend/ai/confirmation.py::is_confirmation, backend/ai/confirmation.py::confirmed_pending_adds

#### Scenario: Complete proposal applies without the provider
- **WHEN** the saved add only awaits confirmation and the user replies "add anyway" or "add anywhay"
- **THEN** the add is written once, the intent resolves, no provider is called, and the explanation notes a past start or a missing default gap

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_applies_complete_pending_add_without_provider, backend/tests/test_ai_confirmation.py::test_complete_pending_add_becomes_executable, backend/tests/test_ai_confirmation.py::test_past_start_and_missing_gap_are_soft_notes, backend/tests/test_ai_pending_intents.py::test_repeated_confirmation_after_the_intent_is_consumed

#### Scenario: Weak words need a pair
- **WHEN** the reply is a lone "go", "fine", "ahead" or "равно"
- **THEN** it is not a confirmation and goes to the provider as an ordinary reply, while "go ahead" and "всё равно" confirm

Tests: backend/tests/test_ai_pending_intents.py::test_lone_weak_word_does_not_apply_a_complete_proposal, backend/tests/test_ai_pending_intents.py::test_confirming_pair_applies_a_complete_proposal, backend/tests/test_ai_confirmation.py::test_not_confirmations

#### Scenario: Proposal with a contradictory duration
- **WHEN** a newly saved add has a start and end that disagree with its duration
- **THEN** the interval is kept, the duration is dropped and a confirmation applies the interval; a continuation never drops a saved duration

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_applies_the_interval_of_an_inconsistent_proposal, backend/tests/test_ai_pending_intents.py::test_continuation_keeps_a_locked_duration

#### Scenario: Confirmation is never a new command
- **WHEN** a confirmation answers a question whose saved items still need the provider and the model labels it `new`
- **THEN** the provider is called once and the saved scope decides what applies

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_is_never_restarted_as_a_new_command, backend/tests/test_ai_pending_intents.py::test_confirmation_of_incomplete_scope_makes_one_provider_call, backend/tests/test_ai_pending_intents.py::test_new_command_during_confirmation_question_is_still_new

#### Scenario: Question without saved scope
- **WHEN** a confirmation answers an old-format question with no saved items
- **THEN** the reply is judged as a fresh turn that kept the saved context, under the replay and relative-add guards

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_of_old_format_question_is_a_fresh_turn_with_context

#### Scenario: Confirmed add is rejected
- **WHEN** the planner rejects a confirmed add, for example for a conflict
- **THEN** nothing is written, the explanation says so, and the add stays pending with its title, category and duration locked and only its placement open

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_of_conflicting_pending_add_writes_nothing

#### Scenario: Some confirmed adds are rejected
- **WHEN** a confirmed proposal holds several adds and the planner rejects some of them
- **THEN** the explanation names only the adds that were written, and each rejected add stays pending with only its placement open

Tests: backend/tests/test_ai_pending_intents.py::test_confirmed_adds_explanation_names_only_applied_adds, backend/tests/test_ai_pending_intents.py::test_confirmed_adds_explanation_skips_a_rejected_first_add

#### Scenario: Confirmed add breaks a relative request
- **WHEN** the confirmed add answers a relative request such as "add Vocal after Gym" and its saved times break that relation
- **THEN** the relative-add guard asks for a time, nothing is written, no provider is called, and every add stays pending with only its placement open and the duration of its confirmed interval

Tests: backend/tests/test_ai_pending_intents.py::test_confirmed_relative_add_that_breaks_the_relation_asks, backend/tests/test_ai_pending_intents.py::test_confirmed_relative_add_that_keeps_the_relation_applies, backend/tests/test_ai_pending_intents.py::test_guard_blocked_confirmation_reopens_every_add, backend/tests/test_ai_pending_intents.py::test_reopened_duration_comes_from_the_confirmed_interval

#### Scenario: Confirmed add without one anchor
- **WHEN** the confirmed add answers a request without one anchor, such as "add Vocal after the workout" or "add Vocal after Gym and before Lunch"
- **THEN** the confirmation settles a relation whose anchor names no block, so the saved times apply; a relation naming one block is still checked, and one naming several blocks still asks which block

Tests: backend/tests/test_ai_pending_intents.py::test_confirmed_proposal_without_one_anchor_applies_its_times, backend/tests/test_ai_pending_intents.py::test_confirmed_proposal_with_an_ambiguous_anchor_still_asks, backend/tests/test_ai_relative_add_guard.py::test_confirmed_two_relation_proposal_checks_each_resolved_anchor

#### Scenario: Side question keeps the pending question
- **WHEN** a `read` reply answers a side question during an open intent
- **THEN** the intent stays open and the response repeats its saved question

Tests: backend/tests/test_ai_pending_intents.py::test_read_keeps_the_original_pending_question
