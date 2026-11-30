# 0116 — LLM provider admin configuration

## Why

Draft and chat models, timeouts, and output limits today live only in environment variables. Operators cannot switch between OpenRouter (OpenAI-compatible) and direct Anthropic without a redeploy, and there is no shared place to tune reasoning effort or per-purpose `max_tokens`. See [docs/features/0116_PLAN.md](../../../docs/features/0116_PLAN.md).

## What changes

- A singleton `LlmProviderConfig` in Django admin (`llm_provider`, chat/draft model fields, timeouts, `max_tokens`, shared `reasoning_effort`).
- Resolved effective settings: **admin DB when set → env for blank fields → code defaults** (lexi-style). API keys stay in env only (`LLM_API_KEY` for OpenRouter/OpenAI-compatible, `ANTHROPIC_API_KEY` for direct Anthropic).
- Dual provider clients: OpenRouter via `openai.AsyncOpenAI`; Anthropic via `anthropic` SDK `Messages.create`. OpenRouter sends `reasoning: {effort}` when effort is non-blank; Anthropic sends `output_config: {"effort": ...}` and **must not** send `temperature`.
- Provider HTTP tests via mocked transport (not only `_get_client` fakes).

## Capabilities

- `ai/config`: ADDED configuration singleton, precedence, and key availability; MODIFIED provider client and call normalization.
- `ai/chat`: MODIFIED provider call parameters.
- `ai/draft`: MODIFIED draft provider call.

## Impact

Backend AI layer, one migration, admin UI, new dependency `anthropic`, optional deploy secret `ANTHROPIC_API_KEY`, README/deploy doc updates. No frontend or API response shape change.