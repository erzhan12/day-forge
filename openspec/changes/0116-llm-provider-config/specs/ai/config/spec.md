## ADDED Requirements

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

## MODIFIED Requirements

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
The system SHALL pass resolved chat and draft timeouts on every provider call, request JSON output (OpenRouter: `response_format` json object at `temperature=0`; Anthropic: no `temperature`), apply resolved `max_tokens` when non-blank, send `reasoning.effort` on OpenRouter or `output_config.effort` on Anthropic only when `reasoning_effort` is not blank, map a provider timeout to `AITimeoutError`, and map other failures to `AIProviderError`. Anthropic failures MUST log only status, code, exception type and model.
Enforced: backend/ai/service.py::run_draft, backend/ai/service.py::run_chat

#### Scenario: Provider timeout
- **WHEN** the provider call times out
- **THEN** the service raises `AITimeoutError`

Tests: backend/tests/test_ai_service_chat.py::TestProviderErrors::test_timeout_maps_to_ai_timeout

#### Scenario: Provider API error
- **WHEN** the provider returns an API error
- **THEN** the service raises `AIProviderError`

Tests: backend/tests/test_ai_service_chat.py::TestProviderErrors::test_api_error_maps_to_provider

#### Scenario: Timeout per endpoint
- **WHEN** chat and draft call the provider
- **THEN** each uses its resolved timeout; a non-positive draft timeout default still raises `ValueError` at settings import

Tests: backend/tests/test_ai_draft_action_cap.py::test_run_draft_uses_draft_timeout_and_accepts_cap, backend/tests/test_settings_validation.py::test_non_positive_draft_request_timeout_raises_at_import