# 0125 — Structured outputs follow-ups

## Why

Review follow-ups to feature 0124 (issue #390). A 400 about Anthropic `output_config.effort` disabled the schema for an hour, the OpenRouter catalog lookup ran outside the call's timeout and without a hard bound, and the catalog route (`/model/{author}/{slug}`) is not the documented one, so OpenRouter could silently stay on `json_object`. See [docs/features/0125_PLAN.md](../../../docs/features/0125_PLAN.md).

## What Changes

- Anthropic: only format-specific errors trigger the schema fallback; an effort error is not retried and keeps the schema on. An SDK `TypeError` about `output_config` is retried only when the retry would not send `output_config` again.
- OpenRouter: the catalog lookup uses `GET /models/{author}/{slug}/endpoints`, is bounded by a wall-clock timeout, skips model ids without an author, and counts against the call's resolved timeout. A 404 on openrouter.ai and a 401/403 log WARNING; a successful lookup logs its result.

## Capabilities

- `ai/config`: MODIFIED provider call timeout, structured output schema and structured output fallback requirements.

## Impact

Backend only (`backend/ai/providers/`). No API, admin, model or migration change.
