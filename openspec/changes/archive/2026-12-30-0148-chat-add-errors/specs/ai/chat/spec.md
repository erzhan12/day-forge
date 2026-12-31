## ADDED Requirements

### Requirement: Redundant add duration
The system SHALL drop `duration_minutes` from a chat add with both times when it equals the interval, before validating the action. A duration that disagrees with the interval MUST still fail validation. The audit row keeps the raw reply.
Enforced: backend/ai/schemas.py::drop_redundant_duration, backend/ai/service.py::run_chat

#### Scenario: Duration equals the interval
- **WHEN** the reply adds 15:00-15:15 with a duration of 15
- **THEN** the add is accepted without the duration

Tests: backend/tests/test_ai_service_chat.py::TestChatUntimedAdd::test_a_duration_equal_to_the_interval_is_dropped

#### Scenario: Duration disagrees
- **WHEN** the reply adds 15:00-15:15 with a duration of 30
- **THEN** the reply fails with a parse error

Tests: backend/tests/test_ai_service_chat.py::TestChatUntimedAdd::test_a_duration_that_disagrees_with_the_interval_is_rejected

## MODIFIED Requirements

### Requirement: Provider error mapping
The system SHALL map AI failures to HTTP statuses: missing `LLM_API_KEY`, provider timeout, provider or client-init error and parse error 503, invalid service input 400. A parse error SHALL return a fixed generic detail; other errors return their own message.
Enforced: backend/ai/views.py::_AI_ERROR_STATUS, backend/ai/service.py::run_chat

#### Scenario: Status per error class
- **WHEN** the service raises unavailable, timeout, provider, invalid-input or parse errors
- **THEN** the response status is 503, 503, 503, 400 or 503 respectively, and the timeout, provider and parse errors carry their own `code`

Tests: backend/tests/test_ai_views_chat.py::TestAuditEnvelope::test_failure_envelope_carries_error_class, backend/tests/test_ai_service_chat.py::TestInputGuards::test_missing_api_key_raises_unavailable, backend/tests/test_ai_service_chat.py::TestProviderErrors::test_timeout_maps_to_ai_timeout, backend/tests/test_ai_service_chat.py::TestProviderErrors::test_api_error_maps_to_provider, backend/tests/test_ai_service_chat.py::TestProviderErrors::test_unexpected_exception_maps_to_provider

#### Scenario: Parse error detail is generic
- **WHEN** the provider reply fails JSON parsing or validation
- **THEN** the client sees the fixed "couldn't be applied" detail and the real validation message is kept only in the audit row

Tests: backend/tests/test_ai_views_chat.py::TestAuditEnvelope::test_failure_envelope_carries_error_class, backend/tests/test_ai_service_chat.py::TestParsing::test_invalid_json_raises_parse

#### Scenario: Client initialization failure
- **WHEN** constructing the provider client raises
- **THEN** a provider error is raised without chaining the original exception

Tests: backend/tests/test_ai_service_client.py::TestClientPerLoop::test_init_failure_raises_provider_error
