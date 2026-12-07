## MODIFIED Requirements

### Requirement: Question recovery for add turns
The system SHALL promote a reply's `explanation` to `ask` only when the latest provider-bound turn starts with an add command, `actions` is empty, `ask` is null, and the explanation is one line ending in one question, alone or after one statement, that is not a conversational closer.
Enforced: backend/ai/service.py::run_chat, backend/ai/service.py::_is_recoverable_chat_question

#### Scenario: Question in explanation on an add turn
- **WHEN** the user asked to add something and the model returns a single question in `explanation` with null `ask`
- **THEN** the question becomes `ask`

Tests: backend/tests/test_ai_service_chat.py::TestParsing::test_no_action_question_in_explanation_becomes_ask, backend/tests/test_ai_service_chat.py::TestParsing::test_polite_and_russian_adds_recover_questions

#### Scenario: Statement before the question
- **WHEN** the explanation is one statement followed by one question, such as "20:05 has passed. Should I add English[4] anyway?"
- **THEN** the whole explanation becomes `ask`; three sentences, two questions or a line break are not recovered

Tests: backend/tests/test_ai_service_chat.py::TestParsing::test_two_sentence_question_in_explanation_becomes_ask, backend/tests/test_ai_service_chat.py::TestParsing::test_other_explanations_are_not_recovered

#### Scenario: Closers and other turns are not recovered
- **WHEN** the explanation is a status plus a polite closer such as "anything else?", or the latest turn is not an add command
- **THEN** `ask` stays null

Tests: backend/tests/test_ai_service_chat.py::TestParsing::test_conversational_question_does_not_become_pending_ask, backend/tests/test_ai_service_chat.py::TestParsing::test_cancellation_closer_does_not_become_pending_ask, backend/tests/test_ai_service_chat.py::TestParsing::test_closing_pending_ask_does_not_recover_polite_question

#### Scenario: Recovered question still obeys limits
- **WHEN** the recovered question exceeds the ask cap
- **THEN** the reply fails envelope validation

Tests: backend/tests/test_ai_service_chat.py::TestParsing::test_recovered_question_still_obeys_ask_length_limit

### Requirement: Intent decision field
The system SHALL accept an optional `intent_decision` of `new`, `continue`, `cancel` or `read` and reject any other value with a parse error. A `cancel` or `read` decision SHALL discard the reply's actions and ask, except that a `read` reply whose ask carries pending actions SHALL keep that ask as a mutation question.
Enforced: backend/ai/service.py::run_chat, backend/ai/views.py::ai_chat

#### Scenario: Unknown decision
- **WHEN** `intent_decision` is not one of the four values
- **THEN** the reply fails with a parse error

Tests: backend/tests/test_ai_service_chat.py::TestServerOwnedPendingContext::test_invalid_decision_is_rejected

#### Scenario: Non-mutating decision with actions
- **WHEN** the reply says `cancel` or `read` but also lists actions
- **THEN** no actions are applied

Tests: backend/tests/test_ai_service_chat.py::TestServerOwnedPendingContext::test_nonmutating_decisions_cannot_smuggle_actions, backend/tests/test_ai_pending_intents.py::test_read_classification_discards_actions_but_retains_unresolved_work

#### Scenario: Mutation question labelled read
- **WHEN** the reply says `read` but has a non-empty `ask` and `pending_actions`
- **THEN** the ask is kept with no actions and the decision becomes `new`, or `continue` during a pending question; a `read` without pending actions still drops its ask

Tests: backend/tests/test_ai_service_chat.py::TestServerOwnedPendingContext::test_read_keeps_a_mutation_question_with_pending_actions, backend/tests/test_ai_service_chat.py::TestServerOwnedPendingContext::test_read_without_pending_actions_still_drops_ask
