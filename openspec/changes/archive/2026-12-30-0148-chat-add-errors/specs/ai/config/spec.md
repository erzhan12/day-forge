## MODIFIED Requirements

### Requirement: AI error status mapping
The system SHALL map AI service errors to HTTP statuses with an `errors.detail` body: invalid input 400, unavailable, timeout, provider and parse errors 503, the last three with a `code` of `ai_timeout`, `ai_provider_error` or `ai_invalid_reply`. It MUST NOT use 502 or 504, whose body Cloudflare replaces. An unmapped subclass MUST be logged and answered with 500.
Enforced: backend/ai/views.py::_AI_ERROR_STATUS, backend/ai/views.py::_ai_error_payload

#### Scenario: Draft errors mapped
- **WHEN** the draft service raises each mapped error class
- **THEN** the response carries the mapped status

Tests: backend/tests/test_ai_views_draft.py::TestProviderErrors::test_errors_mapped

#### Scenario: Chat errors mapped
- **WHEN** the chat service raises each mapped error class
- **THEN** the response carries the mapped status

Tests: backend/tests/test_ai_views_chat.py::TestAuditEnvelope::test_failure_envelope_carries_error_class

#### Scenario: No status that Cloudflare replaces
- **WHEN** the status mapping is read
- **THEN** it contains neither 502 nor 504

Tests: backend/tests/test_ai_views_chat.py::test_no_ai_error_uses_a_status_cloudflare_replaces
