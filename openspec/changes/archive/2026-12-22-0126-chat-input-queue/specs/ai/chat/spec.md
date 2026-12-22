## MODIFIED Requirements

### Requirement: Transcript validation before side effects
The system SHALL reject a malformed `messages` array with 400 `errors.messages` before creating a Schedule row, a claim or an audit row, and before consuming rate-limit budget.
Enforced: backend/ai/views.py::_validate_chat_messages, backend/ai/views.py::ai_chat

#### Scenario: Anonymous request
- **WHEN** an unauthenticated client posts to the chat endpoint
- **THEN** the request is redirected to login and nothing is written

Tests: backend/tests/test_ai_views_chat.py::TestValidation::test_requires_auth

#### Scenario: Invalid date or body
- **WHEN** the path date is not ISO `YYYY-MM-DD`, the body exceeds the shared size cap, or the body is not a JSON object
- **THEN** the response is 400 `errors.date`, the shared oversized-body error, or a JSON-body 400 respectively

Tests: backend/tests/test_ai_views_chat.py::TestValidation::test_invalid_date, backend/tests/test_ai_views_chat.py::TestValidation::test_oversized_body, backend/tests/test_ai_views_chat.py::TestValidation::test_invalid_json_body, backend/tests/test_ai_views_chat.py::TestValidation::test_non_object_json_root_returns_400

#### Scenario: Shape and role order
- **WHEN** `messages` is missing, not an array, empty, longer than `LLM_CHAT_MAX_TURNS`, does not strictly alternate starting with `user`, or does not end with a `user` turn
- **THEN** the response is 400 with an `errors.messages` string; a transcript of exactly `LLM_CHAT_MAX_TURNS` turns is accepted

Tests: backend/tests/test_ai_views_chat.py::TestValidation::test_messages_missing, backend/tests/test_ai_views_chat.py::TestValidation::test_empty_messages, backend/tests/test_ai_views_chat.py::TestValidation::test_non_alternating_roles, backend/tests/test_ai_views_chat.py::TestValidation::test_last_role_assistant, backend/tests/test_ai_views_chat.py::TestValidation::test_first_role_assistant, backend/tests/test_ai_views_chat.py::TestValidation::test_max_turns_plus_one_rejected, backend/tests/test_ai_views_chat.py::TestValidation::test_max_turns_boundary_equal_passes

#### Scenario: Content limits
- **WHEN** any `content` is not a string, is blank or whitespace-only, exceeds `LLM_MAX_COMMAND_CHARS`, or the sum of all content lengths exceeds `LLM_CHAT_MAX_TOTAL_CHARS`
- **THEN** the response is 400; a sum exactly at the cap is accepted

Tests: backend/tests/test_ai_views_chat.py::TestValidation::test_per_message_cap, backend/tests/test_ai_views_chat.py::TestValidation::test_total_chars_cap, backend/tests/test_ai_views_chat.py::TestValidation::test_total_chars_cap_boundary_equal_passes, backend/tests/test_ai_response_history.py::test_blank_transcript_content_rejected_before_provider

#### Scenario: Rejected body has no side effects
- **WHEN** a request fails transcript validation
- **THEN** no Schedule row is created and the chat rate-limit counter is unchanged

Tests: backend/tests/test_ai_views_chat.py::TestValidation::test_invalid_body_does_not_create_schedule, backend/tests/test_ai_views_chat.py::TestValidation::test_validation_failures_do_not_consume_rate_limit

#### Scenario: Transcript limit code
- **WHEN** the transcript exceeds `LLM_CHAT_MAX_TURNS` or `LLM_CHAT_MAX_TOTAL_CHARS`
- **THEN** the 400 also carries `code: "chat_transcript_limit"`; other validation errors carry no code

Tests: backend/tests/test_ai_views_chat.py::TestValidation::test_max_turns_cap, backend/tests/test_ai_views_chat.py::TestValidation::test_only_whole_transcript_limits_carry_the_limit_code
