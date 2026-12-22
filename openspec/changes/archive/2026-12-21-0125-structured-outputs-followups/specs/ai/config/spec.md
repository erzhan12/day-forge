## MODIFIED Requirements

### Requirement: Provider call timeout and failure normalization
The system SHALL bound every provider call, including the OpenRouter catalog lookup, by the resolved chat or draft timeout, pass optional `max_tokens`, map a provider timeout to `AITimeoutError`, and map other failures to `AIProviderError`. Failure logs MUST NOT include provider response bodies.
Enforced: backend/ai/service.py::run_draft, backend/ai/service.py::run_chat, backend/ai/providers/openrouter.py::OpenRouterCompletionClient, backend/ai/providers/openrouter.py::_log_failure

#### Scenario: OpenRouter JSON at zero temperature
- **WHEN** the resolved provider is OpenRouter and the model's catalog entry does not list `structured_outputs`
- **THEN** the request uses JSON object response format at `temperature=0` and optional `reasoning.effort` when configured

Tests: backend/tests/test_ai_provider_transport.py::TestOpenRouterDraftTransport::test_admin_model_timeout_max_tokens_on_wire, backend/tests/test_ai_provider_transport.py::TestOpenRouterStructuredOutputs::test_without_structured_outputs_uses_json_object

#### Scenario: Anthropic omits temperature
- **WHEN** the resolved provider is Anthropic
- **THEN** the Messages request omits `temperature` and `output_format`, and its `output_config` carries the output schema `format` plus `effort` only when reasoning is configured

Tests: backend/tests/test_ai_provider_transport.py::TestAnthropicDraftTransport::test_model_max_tokens_and_no_temperature_on_wire, backend/tests/test_ai_provider_transport.py::TestAnthropicDraftTransport::test_output_config_effort_on_wire

#### Scenario: Provider timeout
- **WHEN** the provider call times out
- **THEN** the service raises `AITimeoutError`

Tests: backend/tests/test_ai_service_chat.py::TestProviderErrors::test_timeout_maps_to_ai_timeout

#### Scenario: Provider API error
- **WHEN** the provider returns an API error
- **THEN** the service raises `AIProviderError` and the log omits the response body

Tests: backend/tests/test_ai_service_chat.py::TestProviderErrors::test_api_error_maps_to_provider, backend/tests/test_ai_provider_transport.py::TestOpenRouterStructuredOutputs::test_unrelated_error_is_not_retried

#### Scenario: Timeout per endpoint
- **WHEN** chat and draft call the provider
- **THEN** each finishes within its resolved timeout: on OpenRouter the catalog lookup time is subtracted from the completion's timeout, and a lookup that spends the whole budget raises `AITimeoutError` without a completion call; a non-positive draft timeout default still raises `ValueError` at settings import

Tests: backend/tests/test_ai_draft_action_cap.py::test_run_draft_uses_draft_timeout_and_accepts_cap, backend/tests/test_ai_provider_transport.py::TestOpenRouterTimeoutBudget::test_lookup_time_is_subtracted, backend/tests/test_ai_provider_transport.py::TestOpenRouterTimeoutBudget::test_spent_budget_raises_timeout_without_completion, backend/tests/test_settings_validation.py::test_non_positive_draft_request_timeout_raises_at_import

### Requirement: Structured output schema on provider calls
The system SHALL send the draft or chat JSON Schema to Anthropic as `output_config.format`, and to OpenRouter as a strict `json_schema` with `provider.require_parameters` when a catalog endpoint (`/models/{author}/{slug}/endpoints`) lists `structured_outputs`. Schemas MUST fit both providers' strict-mode limits.
Enforced: backend/ai/llm_schemas.py::output_schema_for_purpose, backend/ai/service.py::_complete_llm_json, backend/ai/providers/openrouter.py::model_supports_structured_outputs

#### Scenario: OpenRouter model with structured outputs
- **WHEN** the catalog lists `structured_outputs` for the model, with or without a `:variant` suffix
- **THEN** the request carries the purpose's schema with `strict: true` and `provider.require_parameters: true`

Tests: backend/tests/test_ai_provider_transport.py::TestOpenRouterStructuredOutputs::test_supported_model_sends_strict_schema, backend/tests/test_ai_provider_transport.py::TestOpenRouterStructuredOutputs::test_chat_uses_chat_schema

#### Scenario: Catalog lookup fails
- **WHEN** the catalog lookup errors, stalls past its timeout, or the model is missing or has no `author/` prefix
- **THEN** the request uses `json_object`, the answer is cached so the next call does not look it up again, and a 404 on openrouter.ai or a 401/403 is logged at WARNING without the body

Tests: backend/tests/test_ai_provider_transport.py::TestOpenRouterStructuredOutputs::test_without_structured_outputs_uses_json_object, backend/tests/test_ai_provider_transport.py::TestOpenRouterStructuredOutputs::test_catalog_transport_error_uses_json_object, backend/tests/test_ai_provider_transport.py::TestOpenRouterCatalogLookup::test_stalled_lookup_is_bounded, backend/tests/test_ai_provider_transport.py::TestOpenRouterCatalogLookup::test_model_id_without_author_makes_no_request, backend/tests/test_ai_provider_transport.py::TestOpenRouterCatalogLookup::test_404_on_openrouter_logs_warning, backend/tests/test_ai_provider_transport.py::TestOpenRouterCatalogLookup::test_auth_failure_logs_warning

#### Scenario: Schemas fit provider limits
- **WHEN** the draft and chat schemas are inspected
- **THEN** every object is closed and fully required, no unsupported keyword is used, and the keys match the validators

Tests: backend/tests/test_ai_llm_schemas.py::TestProviderLimits::test_every_object_is_closed_and_fully_required, backend/tests/test_ai_llm_schemas.py::TestProviderLimits::test_union_count_within_anthropic_limit, backend/tests/test_ai_llm_schemas.py::test_chat_action_keys_match_validators

### Requirement: Structured output fallback
The system SHALL retry a provider call once on the same provider without the schema when the provider rejects structured output, within the same timeout, and SHALL then skip the schema for that model for about an hour. Other errors, including credit and effort errors, MUST NOT be retried.
Enforced: backend/ai/providers/anthropic.py::is_unsupported_structured_output, backend/ai/providers/openrouter.py::is_structured_output_rejection

#### Scenario: Anthropic rejects the format
- **WHEN** Anthropic answers 400 naming the output format or schema complexity
- **THEN** one retry without `format` (keeping effort) succeeds, and the next call omits `format`

Tests: backend/tests/test_ai_provider_transport.py::TestAnthropicStructuredOutputFallback::test_unsupported_format_retries_once_without_format, backend/tests/test_ai_provider_transport.py::TestAnthropicStructuredOutputFallback::test_format_stays_disabled_for_the_model, backend/tests/test_ai_provider_transport.py::TestAnthropicStructuredOutputFallback::test_retry_keeps_effort

#### Scenario: OpenRouter cannot route the schema
- **WHEN** OpenRouter rejects the request for `require_parameters`
- **THEN** one `json_object` retry succeeds and later calls use `json_object`

Tests: backend/tests/test_ai_provider_transport.py::TestOpenRouterStructuredOutputs::test_require_parameters_rejection_retries_once_with_json_object

#### Scenario: Unrelated error
- **WHEN** the provider returns another error, a credit-balance 400, or an Anthropic 400 about `output_config.effort`
- **THEN** there is no retry, the schema stays enabled, and the service raises `AIProviderError`

Tests: backend/tests/test_ai_provider_transport.py::TestAnthropicStructuredOutputFallback::test_other_bad_request_is_not_retried, backend/tests/test_ai_provider_transport.py::TestAnthropicStructuredOutputFallback::test_credit_error_is_not_retried, backend/tests/test_ai_provider_transport.py::TestAnthropicStructuredOutputFallback::test_effort_error_is_not_retried, backend/tests/test_ai_anthropic_provider.py::TestStructuredOutputTypeError::test_output_config_type_error_with_effort_is_not_retried, backend/tests/test_ai_provider_transport.py::TestOpenRouterStructuredOutputs::test_unrelated_error_is_not_retried
