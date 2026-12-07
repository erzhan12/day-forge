## ADDED Requirements

### Requirement: Confirmation replies to a pending question
The system SHALL treat a short confirmation such as "yes", "ok", "sure", "anyway" or "add anyway", including one-typo variants, answering an open intent as a continuation, never a new command. When every saved item is an add with known title, category, start and end, it SHALL apply them from the saved scope without a provider call or rate-limit token.
Enforced: backend/ai/views.py::ai_chat, backend/ai/confirmation.py::is_confirmation, backend/ai/confirmation.py::confirmed_pending_adds

#### Scenario: Complete proposal applies without the provider
- **WHEN** the saved add only awaits confirmation and the user replies "add anyway" or "add anywhay"
- **THEN** the add is written once, the intent resolves, no provider is called, and the explanation notes a past start or a missing default gap

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_applies_complete_pending_add_without_provider, backend/tests/test_ai_confirmation.py::test_complete_pending_add_becomes_executable, backend/tests/test_ai_confirmation.py::test_past_start_and_missing_gap_are_soft_notes

#### Scenario: Confirmation is never a new command
- **WHEN** a confirmation answers a question whose saved items still need the provider and the model labels it `new`
- **THEN** the provider is called once and the saved scope decides what applies

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_is_never_restarted_as_a_new_command, backend/tests/test_ai_pending_intents.py::test_new_command_during_confirmation_question_is_still_new

#### Scenario: Question without saved scope
- **WHEN** a confirmation answers an old-format question with no saved items
- **THEN** the reply is judged as a fresh turn that kept the saved context, under the replay and relative-add guards

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_of_old_format_question_is_a_fresh_turn_with_context

#### Scenario: Confirmed add is rejected
- **WHEN** the planner rejects a confirmed add, for example for a conflict
- **THEN** nothing is written, the explanation says so, and the add stays pending with its title, category and duration locked and only its placement open

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_of_conflicting_pending_add_writes_nothing

#### Scenario: Side question keeps the pending question
- **WHEN** a `read` reply answers a side question during an open intent
- **THEN** the intent stays open and the response repeats its saved question

Tests: backend/tests/test_ai_pending_intents.py::test_read_keeps_the_original_pending_question
