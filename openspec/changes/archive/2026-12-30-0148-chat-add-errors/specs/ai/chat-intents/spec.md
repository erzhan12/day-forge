## ADDED Requirements

### Requirement: Open duration of a saved add
When an add finds no free slot, or a source turn's add is not placed, the system SHALL save its duration (25 minutes when none was given) as both known and missing. The answer MAY keep it or name another one, with a time or alone. Follow-up questions keep the duration open.
Enforced: backend/ai/pending_intents.py::unresolved_items, backend/ai/pending_intents.py::matching_item, backend/ai/pending_intents.py::refine_question

#### Scenario: Another duration with a time
- **WHEN** no slot fits and the answer adds the same title at 15:00-15:15
- **THEN** the block is added with that length and linked to the item of a source turn

Tests: backend/tests/test_ai_source_task.py::test_no_slot_answer_may_name_another_duration, backend/tests/test_ai_source_task.py::test_a_conflict_answer_may_name_another_duration

#### Scenario: Another duration alone
- **WHEN** the answer names only a shorter duration
- **THEN** a free slot is searched again, and if none fits one add stays pending with the new duration

Tests: backend/tests/test_ai_source_task.py::test_a_shorter_duration_alone_searches_again_and_keeps_one_question

#### Scenario: Another block
- **WHEN** the answer adds another title or a second block
- **THEN** the response is 409 `pending_intent_scope`

Tests: backend/tests/test_ai_source_task.py::test_no_slot_answer_cannot_add_something_else

### Requirement: Saved category of an answered add
When an answer to a pending question is one add that names a saved add by title but with another category, the system SHALL use the saved category and replace the model's text with "Added <title>.".
Enforced: backend/ai/pending_intents.py::keep_saved_category, backend/ai/views.py::ai_chat

#### Scenario: Model changes the category
- **WHEN** the reply repeats the saved title with another category
- **THEN** the block is added with the saved category

Tests: backend/tests/test_ai_source_task.py::test_no_slot_answer_may_name_another_duration, backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_answer_keeps_the_saved_category
