# 0125 — Structured outputs follow-ups tasks

## Implementation
- [x] Anthropic: drop the bare `output_config` marker, ignore `output_config.effort` errors, skip a `TypeError` retry that would resend `output_config`
- [x] OpenRouter: `/models/{author}/{slug}/endpoints`, `asyncio.timeout` bound, no lookup for ids without an author, lookup inside the timeout budget
- [x] OpenRouter logs: WARNING for a 404 on openrouter.ai and for 401/403, INFO result line, budget-spent line
- [x] Tests: effort error, `TypeError` cases, catalog route and log levels, stalled lookup, timeout budget, pending `task_id`
- [x] `.claude/rules/ai-safety.md`; archive before merge

## Verification
- [x] `make check`
- [x] `make frontend-build`
