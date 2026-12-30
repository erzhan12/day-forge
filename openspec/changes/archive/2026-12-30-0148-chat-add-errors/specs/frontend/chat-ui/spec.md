## ADDED Requirements

### Requirement: Text of a failed AI call
A 503 with the code `ai_timeout`, `ai_provider_error` or `ai_invalid_reply` SHALL show the server's detail in the chat and for a draft. Any other 503 SHALL show the fixed "AI is unavailable" text.
Enforced: frontend/src/utils/aiFailure.ts::isAiFailureCode, frontend/src/composables/useChat.ts::useChat, frontend/src/composables/useDraft.ts::useDraft

#### Scenario: Failed call
- **WHEN** the reply is a 503 with one of these codes
- **THEN** the server's detail is shown and the request counts as finished

Tests: frontend/tests/chatRequestRecovery.test.ts::treats a stored provider failure as final and mints a new ID for an explicit retry, frontend/tests/useDraft.test.ts::shows the server's text for a failed AI call

#### Scenario: AI not configured
- **WHEN** the reply is a 503 without a code
- **THEN** the fixed text is shown

Tests: frontend/tests/chatRequestRecovery.test.ts::shows the fixed text when the AI is not configured
