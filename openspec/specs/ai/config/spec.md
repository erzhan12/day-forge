# ai/config Specification

## Purpose
Shared configuration and runtime guards for the AI endpoints (draft and chat). It covers the AI-disabled mode when no provider key is set, the provider client and its timeout, the mapping of AI errors to HTTP statuses, the shared explanation length cap, the per-user AI rate-limit buckets, and the `ai.E001` startup check that requires a shared atomic cache once AI is enabled.

## Requirements

### Requirement: AI disabled without a provider key
The system SHALL treat AI as disabled when the resolved provider’s required API key is empty or whitespace-only. Draft and chat services MUST then raise `AIUnavailableError` before creating a provider client, and the endpoints respond 503 with an `errors.detail` message. Manual schedule editing is unaffected.
Enforced: backend/ai/service.py::run_draft, backend/ai/service.py::run_chat, backend/schedules/views.py::schedule_view

#### Scenario: Draft service without a key
- **WHEN** the resolved provider’s key is empty and a draft is requested from the service
- **THEN** `AIUnavailableError` is raised

Tests: backend/tests/test_ai_service_draft.py::test_run_draft_raises_unavailable_without_key

#### Scenario: Chat service without a key
- **WHEN** the resolved provider’s key is empty and a chat turn reaches the service
- **THEN** `AIUnavailableError` is raised

Tests: backend/tests/test_ai_service_chat.py::TestInputGuards::test_missing_api_key_raises_unavailable

#### Scenario: Endpoint status
- **WHEN** the service raises `AIUnavailableError` inside a draft request
- **THEN** the response status is 503

Tests: backend/tests/test_ai_views_draft.py::TestProviderErrors::test_errors_mapped

### Requirement: Auto-draft signal requires AI
The system SHALL set the Schedule page prop `auto_draft_pending` true only on the request that created the day's schedule row, when a template exists for the day's slot type and the resolved draft provider’s API key is configured.
Enforced: backend/schedules/views.py::schedule_view

#### Scenario: Key missing
- **WHEN** a user first visits a day with a template while the resolved provider key is empty
- **THEN** `auto_draft_pending` is false

Tests: backend/tests/test_schedule_view_props.py::TestAutoDraftPending::test_false_without_api_key

#### Scenario: Key, template and first visit
- **WHEN** a user first visits a day with a matching template and a configured key
- **THEN** `auto_draft_pending` is true, and false on the next visit

Tests: backend/tests/test_schedule_view_props.py::TestAutoDraftPending::test_true_on_first_visit_with_template_and_key, backend/tests/test_schedule_view_props.py::TestAutoDraftPending::test_false_on_second_visit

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

### Requirement: Provider client configuration
The system SHALL call either an OpenAI-compatible provider (OpenRouter) via `openai.AsyncOpenAI` using `LLM_API_KEY` and `LLM_BASE_URL`, or Anthropic directly via `anthropic.AsyncAnthropic` using `ANTHROPIC_API_KEY`, chosen from resolved config, with one cached client per provider family per running event loop. Client construction failure MUST surface as `AIProviderError` without logging exception content that could leak secrets.
Enforced: backend/ai/service.py::_get_client

#### Scenario: Client reuse per loop
- **WHEN** two calls on the same event loop use the same provider family
- **THEN** one client instance is reused; different loops get different clients

Tests: backend/tests/test_ai_service_client.py::TestClientPerLoop::test_same_loop_reuses_client, backend/tests/test_ai_service_client.py::TestClientPerLoop::test_different_loops_get_different_clients

#### Scenario: Client construction fails
- **WHEN** constructing the provider client raises
- **THEN** `AIProviderError` is raised

Tests: backend/tests/test_ai_service_client.py::TestClientPerLoop::test_init_failure_raises_provider_error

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

### Requirement: Shared explanation length cap
The system MUST reject a model reply whose `explanation` is not a string or is longer than `LLM_MAX_EXPLANATION_CHARS` (default 300) as a parse error, in both the draft and chat envelopes. A non-positive value of this setting MUST raise `ValueError` at settings import.
Enforced: backend/ai/schemas.py::validate_response_envelope, backend/ai/schemas.py::validate_chat_response_envelope, backend/day_forge/settings.py::LLM_MAX_EXPLANATION_CHARS

#### Scenario: Overlong chat explanation
- **WHEN** the cap is lowered and the model returns a longer explanation
- **THEN** the service raises `AIParseError`

Tests: backend/tests/test_ai_service_chat.py::TestParsing::test_rejects_overlong_explanation

#### Scenario: Overlong draft explanation
- **WHEN** a draft reply's explanation exceeds the cap
- **THEN** draft validation reports an explanation error

### Requirement: Independent per-user AI rate-limit buckets
The system SHALL keep separate fixed-window hourly counters per user, `ai_draft_rl:<user_id>` and `ai_chat_rl:<user_id>`, in the default cache. Async AI views MUST consume them through the synchronous shared limiter via `sync_to_async`, so Redis increments stay atomic and keep the window's original expiry.
Enforced: backend/ai/views.py::_consume_rate_limit, backend/schedules/ratelimit.py::consume_rate_limit

#### Scenario: Buckets do not share budget
- **WHEN** a draft succeeds
- **THEN** only the draft counter is incremented

Tests: backend/tests/test_ai_views_draft.py::TestHappyPath::test_draft_bucket_independent_of_chat_bucket

#### Scenario: Window expiry preserved
- **WHEN** a counter is incremented after the first request in a window
- **THEN** the key keeps its original one-hour expiry

Tests: backend/tests/test_ratelimit.py::test_consume_rate_limit_preserves_window_ttl

### Requirement: Cache backend selection
The system SHALL use a Redis default cache with key prefix `dayforge` when `REDIS_URL` is set (whitespace stripped), and fall back to a local-memory cache when it is unset or blank.
Enforced: backend/day_forge/settings.py::REDIS_URL

#### Scenario: Redis URL set
- **WHEN** `REDIS_URL` is a Redis URL, possibly with surrounding whitespace
- **THEN** the default cache is Redis at the stripped location with prefix `dayforge`

Tests: backend/tests/test_settings_validation.py::TestCacheBackendConstruction::test_redis_url_selects_rediscache_with_prefix, backend/tests/test_settings_validation.py::TestCacheBackendConstruction::test_redis_url_is_stripped_in_location

#### Scenario: Redis URL unset or blank
- **WHEN** `REDIS_URL` is unset or whitespace-only
- **THEN** the default cache is local memory

Tests: backend/tests/test_settings_validation.py::TestCacheBackendConstruction::test_unset_redis_url_falls_back_to_locmem, backend/tests/test_settings_validation.py::TestCacheBackendConstruction::test_whitespace_redis_url_falls_back_to_locmem

### Requirement: AI requires a shared atomic cache
The system MUST report startup error `ai.E001` whenever `LLM_API_KEY` is non-blank and the default cache backend is local-memory, file-based or dummy, regardless of `DEBUG`. The check is silent when AI is disabled or the backend is shared, such as Redis or Memcached.
Enforced: backend/ai/checks.py::error_locmem_cache_with_ai_in_production

#### Scenario: AI on with an ineffective backend
- **WHEN** the key is set and the backend is local-memory, file-based or dummy
- **THEN** `ai.E001` is reported, even with `DEBUG=True`

Tests: backend/tests/test_checks.py::TestLocmemCacheProductionError::test_errors_when_prod_plus_locmem_plus_ai, backend/tests/test_checks.py::TestLocmemCacheProductionError::test_errors_when_prod_plus_filebased_plus_ai, backend/tests/test_checks.py::TestLocmemCacheProductionError::test_errors_when_dummy_plus_ai, backend/tests/test_checks.py::TestLocmemCacheProductionError::test_fires_even_when_debug_true

#### Scenario: AI disabled
- **WHEN** the key is empty or whitespace-only
- **THEN** `ai.E001` is not reported

Tests: backend/tests/test_checks.py::TestLocmemCacheProductionError::test_silent_when_ai_disabled, backend/tests/test_checks.py::TestLocmemCacheProductionError::test_silent_when_api_key_is_whitespace

#### Scenario: Shared backend
- **WHEN** the key is set and the backend is Redis or Memcached
- **THEN** `ai.E001` is not reported

Tests: backend/tests/test_checks.py::TestLocmemCacheProductionError::test_silent_on_shared_cache_backend, backend/tests/test_checks.py::TestLocmemCacheProductionError::test_silent_on_memcached_backend

### Requirement: LLM provider configuration singleton
The system SHALL store LLM routing in a single `LlmProviderConfig` row (`pk=1`) editable in Django admin, with `llm_provider` (`openrouter` or `anthropic`), chat and draft model fields, per-purpose request timeouts, per-purpose `max_tokens`, and one shared `reasoning_effort` (`blank`, `low`, `medium`, or `high`).
Enforced: backend/ai/service.py::run_draft

#### Scenario: Exactly one row
- **WHEN** the database is migrated for this feature
- **THEN** exactly one configuration row exists and admin cannot add a second

Tests: backend/tests/test_llm_provider_config.py::TestSingleton::test_migration_seeds_one_row, backend/tests/test_llm_provider_config.py::TestAdminShell::test_cannot_add_second_row_when_singleton_exists

### Requirement: Effective configuration precedence
The system SHALL resolve each LLM setting for chat and draft by taking the admin value when non-blank, otherwise the matching environment variable when set, otherwise the code default in `settings.py` or provider defaults for `max_tokens`.
Enforced: backend/ai/service.py::run_chat

#### Scenario: Admin overrides env
- **WHEN** admin sets a chat model and env defines `LLM_MODEL`
- **THEN** the chat provider call uses the admin model

Tests: backend/tests/test_llm_provider_config.py::TestResolverPrecedence::test_admin_model_overrides_env, backend/tests/test_ai_provider_transport.py::TestOpenRouterChatTransport::test_admin_chat_model_on_wire

#### Scenario: Env fills blank admin
- **WHEN** the admin chat model is blank and env sets `LLM_MODEL`
- **THEN** the resolved chat model is the env value

Tests: backend/tests/test_llm_provider_config.py::TestResolverPrecedence::test_env_fills_blank_admin_model

### Requirement: Provider credential requirements
The system SHALL require a non-blank `LLM_API_KEY` when the resolved provider is OpenRouter-compatible and a non-blank `ANTHROPIC_API_KEY` when the resolved provider is Anthropic. Keys MUST NOT be stored in the database.
Enforced: backend/ai/service.py::run_draft, backend/ai/service.py::run_chat

#### Scenario: OpenRouter without key
- **WHEN** the resolved provider is OpenRouter-compatible and `LLM_API_KEY` is empty
- **THEN** `AIUnavailableError` is raised before a provider call

#### Scenario: Anthropic without key
- **WHEN** the resolved provider is Anthropic and `ANTHROPIC_API_KEY` is empty
- **THEN** `AIUnavailableError` is raised before a provider call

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

### Requirement: Strict-schema unset values in chat replies
The system SHALL treat `""`, `0` and null in optional chat action, `changes`, pending action and `known_fields` keys as absent before validation, and MUST keep validating the result with the existing chat validators. Envelope `ask: null` and the audited raw text are unchanged.
Enforced: backend/ai/llm_schemas.py::drop_unset_chat_fields, backend/ai/service.py::run_chat

#### Scenario: Strict-shape reply
- **WHEN** a chat reply carries every action key with unset values
- **THEN** the parsed actions and pending items equal those of the minimal reply

Tests: backend/tests/test_ai_service_chat.py::TestStrictStructuredOutputReplies::test_explicit_add_drops_unset_keys, backend/tests/test_ai_service_chat.py::TestStrictStructuredOutputReplies::test_update_keeps_only_set_changes, backend/tests/test_ai_service_chat.py::TestStrictStructuredOutputReplies::test_pending_add_drops_unset_known_fields

#### Scenario: Unset target grants no authority
- **WHEN** an edit action or an update without changes arrives with unset values
- **THEN** validation still rejects it

Tests: backend/tests/test_ai_service_chat.py::test_existing_action_null_target_is_not_normalized, backend/tests/test_ai_service_chat.py::TestStrictStructuredOutputReplies::test_update_without_changes_still_rejected

### Requirement: Unusable Anthropic replies
The system SHALL raise `AIProviderError` when an Anthropic reply stops with `refusal`, `max_tokens`, `model_context_window_exceeded` or `schema_enforcement_failed`, even when its text parses. It SHALL log the stop reason and the model, and MUST NOT log the text or retry.
Enforced: backend/ai/providers/anthropic.py::AnthropicCompletionClient

#### Scenario: Declined, cut-off or off-schema reply
- **WHEN** Anthropic answers HTTP 200 with one of these stop reasons and valid JSON text
- **THEN** `AIProviderError` is raised without a retry for that reason, and the log names the stop reason but not the text

Tests: backend/tests/test_ai_anthropic_provider.py::TestAnthropicCompleteJson::test_unusable_stop_reason_raises_without_logging_text, backend/tests/test_ai_anthropic_provider.py::TestStructuredOutputTypeError::test_refusal_after_the_retry_without_format_raises
