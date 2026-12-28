## ADDED Requirements

### Requirement: Unusable Anthropic replies
The system SHALL raise `AIProviderError` when an Anthropic reply stops with `refusal`, `max_tokens`, `model_context_window_exceeded` or `schema_enforcement_failed`, even when its text parses. It SHALL log the stop reason and the model, and MUST NOT log the text or retry.
Enforced: backend/ai/providers/anthropic.py::AnthropicCompletionClient

#### Scenario: Declined, cut-off or off-schema reply
- **WHEN** Anthropic answers HTTP 200 with one of these stop reasons and valid JSON text
- **THEN** `AIProviderError` is raised without a retry for that reason, and the log names the stop reason but not the text

Tests: backend/tests/test_ai_anthropic_provider.py::TestAnthropicCompleteJson::test_unusable_stop_reason_raises_without_logging_text, backend/tests/test_ai_anthropic_provider.py::TestStructuredOutputTypeError::test_refusal_after_the_retry_without_format_raises
