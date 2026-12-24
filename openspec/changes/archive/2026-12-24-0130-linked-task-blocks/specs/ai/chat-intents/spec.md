## ADDED Requirements

### Requirement: Questions about a task item
A pending intent opened by a source turn SHALL store the item's provider and ID and only its one add. The answer that creates the block SHALL link it to the item. Cancelling or a new command MUST drop the item. The relative-add guard SHALL ignore the button's own message and still check the user's replies.
Enforced: backend/ai/models.py::PendingIntent, backend/ai/source_task.py::without_source_text, backend/ai/views.py::ai_chat

#### Scenario: Answer creates the block
- **WHEN** the add conflicts with a block and the user answers with a free time
- **THEN** the block is added at that time and linked to the item

Tests: backend/tests/test_ai_source_task.py::test_a_conflict_asks_and_the_answer_links_the_block

#### Scenario: Cancel or new command
- **WHEN** the user cancels the question or sends an unrelated command
- **THEN** no later block is linked to the item

Tests: backend/tests/test_ai_source_task.py::test_cancel_or_a_new_command_drops_the_link

#### Scenario: Reply with a relation
- **WHEN** the reply places the item relative to another block
- **THEN** the relative-add guard checks it as for any add

Tests: backend/tests/test_ai_source_task.py::test_a_reply_with_a_relation_is_still_checked
