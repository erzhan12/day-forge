## MODIFIED Requirements

### Requirement: Draft AI error responses
The system SHALL write a best-effort `kind=draft` audit row with command `[DRAFT]` and the raw reply (or error text) for every AI error, then respond with the shared error-status mapping. For `AIParseError` the client detail MUST be the fixed generic parse message, never the validation text.
Enforced: backend/ai/views.py::ai_generate_draft, backend/ai/views.py::AI_PARSE_ERROR_DETAIL

#### Scenario: Error mapped and audited
- **WHEN** the service raises unavailable, timeout, provider or parse errors
- **THEN** the response is 503 and one draft audit row with `success=False` exists

Tests: backend/tests/test_ai_views_draft.py::TestProviderErrors::test_errors_mapped

#### Scenario: Parse error detail hidden
- **WHEN** the service raises `AIParseError` whose message echoes model text
- **THEN** the 503 detail is the generic parse message and the audit row keeps the raw reply

Tests: backend/tests/test_ai_views_draft.py::TestProviderErrors::test_parse_error_returns_generic_detail

### Requirement: Draft response validation
The system MUST parse the reply as a JSON object with an `actions` array of at most `MAX_DRAFT_ACTIONS` (60) items and a string `explanation` within `LLM_MAX_EXPLANATION_CHARS`. Every action MUST be an `add` with title, category and explicit HH:MM start and end. Category labels are resolved to slugs first; an unresolvable add category falls back to the sink category.
Enforced: backend/ai/service.py::run_draft, backend/ai/schemas.py::validate_draft_response

#### Scenario: Non-add action
- **WHEN** the model returns a `move`, `remove`, `resize` or `update` action
- **THEN** validation fails and `run_draft` raises `AIParseError` carrying the raw reply

Tests: backend/tests/test_ai_service_draft.py::test_run_draft_rejects_non_add, backend/tests/test_ai_schemas_draft.py::test_rejects_move, backend/tests/test_ai_schemas_draft.py::test_rejects_remove_and_resize

#### Scenario: Untimed add
- **WHEN** an add omits `start_time` and `end_time`
- **THEN** the draft is rejected rather than auto-placed

Tests: backend/tests/test_ai_service_draft.py::test_run_draft_rejects_untimed_add, backend/tests/test_ai_prompts_draft.py::test_draft_add_schema_unchanged_requires_explicit_times

#### Scenario: Envelope errors reported first
- **WHEN** `actions` is not an array
- **THEN** only envelope errors are reported, before any per-action check

Tests: backend/tests/test_ai_schemas_draft.py::test_envelope_check_runs_first

#### Scenario: Category label and unknown category
- **WHEN** an add uses a category label instead of a slug, or a category that matches nothing
- **THEN** the label resolves to its slug and the unknown category resolves to the sink slug

Tests: backend/tests/test_ai_service_draft.py::test_run_draft_resolves_category_label_to_slug, backend/tests/test_ai_service_draft.py::test_run_draft_unresolved_category_falls_back_to_sink

#### Scenario: Action count at and over the cap
- **WHEN** the reply has exactly `MAX_DRAFT_ACTIONS` valid adds, or one more
- **THEN** the first is accepted; the second fails validation and the endpoint returns 503 with the generic parse detail and writes no blocks

Tests: backend/tests/test_ai_draft_action_cap.py::test_validator_accepts_draft_at_cap, backend/tests/test_ai_draft_action_cap.py::test_validator_rejects_one_over_cap, backend/tests/test_ai_draft_action_cap.py::test_run_draft_rejects_one_over_cap, backend/tests/test_ai_draft_action_cap.py::TestDraftEndpointCap::test_draft_one_over_cap_returns_503_without_writes
