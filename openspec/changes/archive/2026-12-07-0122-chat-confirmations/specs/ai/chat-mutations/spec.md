## MODIFIED Requirements

### Requirement: Replay guard around asks and errors
The system SHALL exclude a contiguous chain of pending ask turns, or of failed turns marked `is_error`, from replay evidence, while blocks already applied in that chain stay evidence. Without `applied_add_block_ids` it SHALL treat same-title existing blocks as applied, unless a confirmation names a new numbered title from the preceding ask. A confirmation SHALL use that ask as evidence unless a guard ask is in the chain.
Enforced: backend/ai/replay_guard.py::find_replayed_actions

#### Scenario: Answer to a pending ask
- **WHEN** the previous assistant turn is a real ask and the user answers it
- **THEN** the pending add may apply, but an add from an older handled turn is still flagged

Tests: backend/tests/test_ai_views_chat.py::TestReplayGuard::test_pending_ask_answer_skips_guard, backend/tests/test_ai_replay_guard.py::TestIsAskChecksOlderTurns::test_pending_ask_still_flags_add_from_older_completed_turn, backend/tests/test_ai_views_chat.py::TestReplayGuard::test_pending_ask_does_not_repeat_partially_applied_sibling

#### Scenario: Retry after an error
- **WHEN** the previous assistant turn is marked `is_error` and the user retries
- **THEN** the never-applied add may apply, but an earlier successful add is still flagged

Tests: backend/tests/test_ai_views_chat.py::TestReplayGuard::test_retry_after_error_bubble_is_allowed, backend/tests/test_ai_views_chat.py::TestReplayGuard::test_fresh_turn_after_error_cannot_replay_earlier_add, backend/tests/test_ai_views_chat.py::TestReplayGuard::test_chained_failure_retry_is_allowed

#### Scenario: Markers missing
- **WHEN** a question-shaped assistant turn lacks `is_ask`, or ask turns lack `applied_add_block_ids`
- **THEN** the guard stays enforced and same-title existing blocks count as applied

Tests: backend/tests/test_ai_views_chat.py::TestReplayGuard::test_pending_ask_without_flag_is_enforced, backend/tests/test_ai_replay_guard.py::TestOnlyRealAskDisablesGuard::test_question_shaped_explanation_without_is_ask_still_enforced, backend/tests/test_ai_replay_guard.py::TestIsErrorRetryWidening::test_older_client_failed_answer_fails_closed_for_same_title, backend/tests/test_ai_replay_guard.py::TestConfirmationAfterAsk::test_fail_closed_still_blocks_the_same_existing_title

#### Scenario: Confirmation after an ask
- **WHEN** after "Should I add English[4] at 20:05 anyway?" the user replies "add anyway", "yes" or "add anywhay" and English[3] already exists
- **THEN** English[4] may apply, with or without `applied_add_block_ids`; a non-confirmation answer cannot use the ask, and a guard ask in the chain disables it

Tests: backend/tests/test_ai_replay_guard.py::TestConfirmationAfterAsk::test_confirmation_applies_the_asked_numbered_title, backend/tests/test_ai_replay_guard.py::TestConfirmationAfterAsk::test_fail_closed_does_not_count_english3_as_applied_english4, backend/tests/test_ai_replay_guard.py::TestConfirmationAfterAsk::test_ask_text_is_only_evidence_for_a_confirmation, backend/tests/test_ai_replay_guard.py::TestConfirmationAfterAsk::test_guard_ask_in_chain_is_never_confirmed, backend/tests/test_ai_replay_guard.py::TestConfirmationAfterAsk::test_confirmation_after_confirmation_title_ask_uses_the_earlier_ask

#### Scenario: Confirmation word as a title
- **WHEN** the latest turn is a confirmation and an add is titled only with confirmation words, such as "anyway"
- **THEN** the turn is skipped with a question that quotes no title and does not block the next confirmation

Tests: backend/tests/test_ai_replay_guard.py::TestConfirmationAfterAsk::test_confirmation_word_is_never_a_title, backend/tests/test_ai_pending_intents.py::test_confirmation_typo_does_not_become_an_anyway_block, backend/tests/test_ai_dialogue_corpus.py::test_recorded_ai_dialogue_corpus

## ADDED Requirements

### Requirement: Explicit times are applied
The system SHALL apply an add with explicit start and end even when the start has passed today or no default gap remains to a neighbour; the prompt SHALL treat both as soft notes for `explanation`, not reasons to ask. Untimed adds still search forward from the current time.
Enforced: backend/ai/prompts.py::build_system_prompt_chat, backend/ai/mutation_planner.py::plan_mutations

#### Scenario: Past start next to a block
- **WHEN** at 20:07 the user adds English at 20:05–20:30 and Music starts at 20:30
- **THEN** the block is written without a question

Tests: backend/tests/test_ai_pending_intents.py::test_explicit_interval_at_2007_next_to_music_applies_without_question, backend/tests/test_ai_prompts_command_chat.py::TestExplicitTimeAndConfirmationRule::test_rule_13_is_rendered_with_the_user_gap

#### Scenario: Untimed add at the same moment
- **WHEN** at 20:07 an untimed 25-minute add has no forward slot
- **THEN** it is skipped with `no_slot`

Tests: backend/tests/test_ai_pending_intents.py::test_untimed_add_at_2007_is_still_no_slot
