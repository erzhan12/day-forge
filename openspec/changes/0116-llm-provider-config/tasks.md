# 0116 — LLM provider admin configuration tasks

PR 1 (this change) is planning artifacts only. Implementation follows in PRs 2–7 on the same feature branch or stacked PRs.

## PR 2 — Model, resolver, admin shell
- [x] `LlmProviderConfig` model + migration (singleton `pk=1`)
- [x] `resolve_llm_config` (admin → env → defaults)
- [x] Django admin registration (no extra rows)
- [x] Unit tests for precedence and singleton

## PR 3 — OpenRouter provider module
- [x] Provider-agnostic `JsonCompletionClient` abstraction (`backend/ai/providers/`)
- [x] `OpenRouterCompletionClient` — `reasoning: {effort}` when effort non-blank; optional `max_tokens` on request
- [x] Unit tests with mocked HTTP transport for OpenRouter request shape
- [x] Wire resolver into `run_chat` / `run_draft` (PR 5)

## PR 4 — Anthropic provider module
- [x] Add `anthropic` dependency (≥2.8.0)
- [x] `AnthropicCompletionClient` — Messages API, no `temperature`, `output_config.effort`
- [x] Branch on `llm_provider`; `ANTHROPIC_API_KEY` gate

## PR 5 — Service integration and availability
- [x] Wire resolver into `run_chat` / `run_draft`; apply resolved `max_tokens` and reasoning via provider clients
- [x] Dual client cache per loop; tighten Anthropic error logging
- [x] Update `schedule_view` auto-draft signal for provider-aware key check
- [x] Deprecate direct `settings.LLM_MODEL` reads in `service.py`

## PR 6 — Transport-level tests
- [x] `test_ai_provider_transport.py` (respx / mocked HTTP) for both providers
- [x] `test_llm_provider_config.py` for admin precedence
- [x] Refresh or narrow `_get_client` fakes where redundant

## PR 7 — Docs and deploy
- [ ] README, `.env.example`, `deployment/README.md`, optional `ANTHROPIC_API_KEY` in deploy workflow
- [ ] `.claude/rules/ai-safety.md` pitfall notes (temperature, transport tests)
- [ ] Run `make check`; `openspec archive 0116-llm-provider-config` on feature branch before merge

## PR 1 — Planning (complete in this PR)
- [x] `docs/features/0116_PLAN.md`
- [x] OpenSpec change `0116-llm-provider-config` (proposal, deltas, tasks)
- [x] `openspec validate --strict` and `make spec-check`