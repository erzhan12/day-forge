## MODIFIED Requirements

### Requirement: Draft provider call
The system SHALL refuse with `AIUnavailableError` when the resolved provider’s required API key is empty or whitespace. Otherwise it SHALL call the provider once with the resolved draft model, the draft system prompt for the user's day window and categories, JSON output, resolved draft timeout, resolved `max_tokens` when set, and optional shared reasoning effort. OpenRouter uses `response_format` json object at `temperature=0`. Anthropic MUST NOT send `temperature`.
Enforced: backend/ai/service.py::run_draft

#### Scenario: Draft model used
- **WHEN** the resolved draft model is set and the required key is present
- **THEN** the provider request names that model and starts with the draft system prompt

Tests: backend/tests/test_ai_service_draft.py::test_run_draft_uses_draft_model_and_returns_result

#### Scenario: AI disabled
- **WHEN** the resolved provider’s required API key is empty
- **THEN** `run_draft` raises `AIUnavailableError` without building a client

Tests: backend/tests/test_ai_service_draft.py::test_run_draft_raises_unavailable_without_key

#### Scenario: Draft timeout
- **WHEN** a draft calls the provider
- **THEN** the request uses the resolved draft timeout, not the chat timeout

Tests: backend/tests/test_ai_draft_action_cap.py::test_run_draft_uses_draft_timeout_and_accepts_cap, backend/tests/test_settings_validation.py::test_draft_request_timeout_default_is_sixty

#### Scenario: Anthropic omits temperature
- **WHEN** the resolved provider is Anthropic
- **THEN** the Messages request does not include `temperature`

Tests: backend/tests/test_ai_provider_transport.py::TestAnthropicDraftTransport::test_model_max_tokens_and_no_temperature_on_wire, backend/tests/test_ai_provider_transport.py::TestAnthropicDraftTransport::test_output_config_effort_on_wire