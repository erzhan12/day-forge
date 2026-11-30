## MODIFIED Requirements

### Requirement: Provider call parameters
The system SHALL call the resolved chat provider with the resolved chat model, JSON-object output, resolved `max_tokens` when set, resolved chat timeout, optional reasoning effort when configured, and the user's stored time zone for local time in the prompt. OpenRouter calls use `temperature=0`. Anthropic calls MUST NOT send `temperature`. Client-supplied time zones are ignored.
Enforced: backend/ai/service.py::run_chat

#### Scenario: Stored time zone drives local time
- **WHEN** a user with a stored IANA zone sends a chat turn, with or without a client time-zone field
- **THEN** the prompt's current local time is computed in the stored zone

Tests: backend/tests/test_ai_views_chat.py::TestChatStoredTimezone::test_chat_prompt_uses_stored_timezone, backend/tests/test_ai_views_chat.py::TestChatStoredTimezone::test_client_timezone_is_ignored_in_favor_of_stored_zone

#### Scenario: Resolved model on wire
- **WHEN** admin or env sets the chat model and the provider call runs
- **THEN** the HTTP request names the resolved chat model

Tests: backend/tests/test_ai_provider_transport.py::TestOpenRouterChatTransport::test_admin_chat_model_on_wire, backend/tests/test_ai_provider_transport.py::TestAnthropicChatTransport::test_resolved_chat_model_without_temperature

#### Scenario: Reasoning omitted when blank
- **WHEN** `reasoning_effort` is blank in resolved config
- **THEN** the provider request omits reasoning or output effort fields

Tests: backend/tests/test_ai_provider_transport.py::TestOpenRouterDraftTransport::test_admin_model_timeout_max_tokens_on_wire, backend/tests/test_ai_provider_transport.py::TestAnthropicChatTransport::test_reasoning_omitted_when_blank

#### Scenario: Anthropic omits temperature
- **WHEN** the resolved provider is Anthropic
- **THEN** the Messages request body does not include `temperature`

Tests: backend/tests/test_ai_provider_transport.py::TestAnthropicDraftTransport::test_model_max_tokens_and_no_temperature_on_wire, backend/tests/test_ai_provider_transport.py::TestAnthropicChatTransport::test_resolved_chat_model_without_temperature