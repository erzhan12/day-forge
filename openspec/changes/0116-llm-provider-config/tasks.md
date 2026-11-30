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
- [ ] Wire resolver into `run_chat` / `run_draft` (moved to PR 5 — service still uses `settings` today)

## PR 4 — Anthropic provider module
- [ ] Add `anthropic` dependency (≥2.8.0)
- [ ] `AnthropicCompletionClient` — Messages API, no `temperature`, `output_config.effort`
- [ ] Branch on `llm_provider`; `ANTHROPIC_API_KEY` gate

## PR 5 — Service integration and availability
- [ ] Wire resolver into `run_chat` / `run_draft`; apply resolved `max_tokens` and reasoning via provider clients
- [ ] Dual client cache per loop; tighten Anthropic error logging
- [ ] Update `schedule_view` auto-draft signal for provider-aware key check
- [ ] Deprecate direct `settings.LLM_MODEL` reads in `service.py`

## PR 6 — Transport-level tests
- [ ] `test_ai_provider_transport.py` (respx / mocked HTTP) for both providers
- [ ] `test_llm_provider_config.py` for admin precedence
- [ ] Refresh or narrow `_get_client` fakes where redundant

## PR 7 — Docs and deploy
- [ ] README, `.env.example`, `deployment/README.md`, optional `ANTHROPIC_API_KEY` in deploy workflow
- [ ] `.claude/rules/ai-safety.md` pitfall notes (temperature, transport tests)
- [ ] Run `make check`; `openspec archive 0116-llm-provider-config` on feature branch before merge

## PR 1 — Planning (complete in this PR)
- [x] `docs/features/0116_PLAN.md`
- [x] OpenSpec change `0116-llm-provider-config` (proposal, deltas, tasks)
- [x] `openspec validate --strict` and `make spec-check`