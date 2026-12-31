## ADDED Requirements

### Requirement: Unchanged boundary in an answer
When a saved question about one block misses only its start or only its end and the only saved field is the other boundary, a single answer that repeats just that boundary SHALL change that end alone, without checking the kept one as new. The response text says which end changed.
Enforced: backend/ai/pending_intents.py::keep_current_boundary, backend/ai/views.py::ai_chat

#### Scenario: Only the start changes
- **WHEN** the chat asked when the block should end and the answer gives only the saved start
- **THEN** the start changes and the current end stays, for move, resize and update

Tests: backend/tests/test_ai_pending_intents.py::test_start_only_answer_keeps_the_current_end, backend/tests/test_ai_pending_intents.py::test_start_only_answer_also_settles_an_open_duration, backend/tests/test_ai_pending_intents.py::test_the_kept_end_is_not_checked_as_a_new_one, backend/tests/test_ai_pending_intents.py::test_kept_boundary_that_cannot_apply_says_so

#### Scenario: Only the end changes
- **WHEN** the chat asked for the start and the answer gives only the saved end
- **THEN** the end changes and the current start stays

Tests: backend/tests/test_ai_pending_intents.py::test_end_only_answer_keeps_the_current_start

#### Scenario: Another change
- **WHEN** the answer has another time, another field or another block
- **THEN** the response is 409 `pending_intent_scope`

Tests: backend/tests/test_ai_pending_intents.py::test_kept_boundary_does_not_widen_the_scope, backend/tests/test_ai_pending_intents.py::test_kept_boundary_ignores_another_block
