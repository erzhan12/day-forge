## ADDED Requirements

### Requirement: Source turns add one linked block
A chat turn with `source_task` SHALL apply at most one `add` and link its block to that item in the same transaction. Updates, deletes and extra adds MUST be discarded. When the model asks or returns no single add, the server SHALL add the item's title in the first free slot. The provider SHALL receive only the latest message.
Enforced: backend/ai/source_task.py::single_add, backend/ai/views.py::ai_chat, backend/schedules/task_links.py::link_block

#### Scenario: One add
- **WHEN** the model returns one add for the item
- **THEN** the block is written with its link, and a replay of the request adds nothing

Tests: backend/tests/test_ai_source_task.py::test_one_add_creates_a_linked_block_and_replay_adds_no_second

#### Scenario: Anything else from the model
- **WHEN** the model asks, returns several adds, or adds edits of other blocks
- **THEN** one linked block is added and no other block changes

Tests: backend/tests/test_ai_source_task.py::test_anything_but_one_add_places_the_item_title, backend/tests/test_ai_source_task.py::test_extra_edits_beside_the_add_are_dropped

#### Scenario: Title that reads like a command
- **WHEN** the title looks like a cancellation, a question or a relation to another block
- **THEN** it is still added as a title

Tests: backend/tests/test_ai_source_task.py::test_a_title_is_never_read_as_a_command

#### Scenario: Transcript of a source turn
- **WHEN** the thread has earlier turns
- **THEN** the provider receives only the button's message, and earlier adds do not trigger the replay guard

Tests: backend/tests/test_ai_source_task.py::test_only_the_button_message_reaches_the_provider

#### Scenario: Item already in the day
- **WHEN** the item already has a block that day
- **THEN** the reply says so without a provider call; after that block is deleted the item can be added again

Tests: backend/tests/test_ai_source_task.py::test_an_item_already_in_the_day_makes_no_provider_call, backend/tests/test_ai_source_task.py::test_adding_again_after_deletion_reuses_the_row

### Requirement: Source task validation
The system SHALL accept `source_task` only as an object with exactly `provider`, `id` and `title`, a known provider, an ID valid for that provider and a title of 1 to 255 characters. Any other value, or its use with a pending intent, MUST return 400 before the provider call and any write.
Enforced: backend/ai/source_task.py::parse_source_task

#### Scenario: Invalid source
- **WHEN** a field is missing, unknown or malformed
- **THEN** the response is 400 and nothing is written

Tests: backend/tests/test_ai_source_task.py::test_invalid_source_is_rejected_before_any_work

#### Scenario: Source with a pending intent
- **WHEN** a request answers a pending question and carries `source_task`
- **THEN** the response is 400

Tests: backend/tests/test_ai_source_task.py::test_source_cannot_answer_a_question
