# 0124 — JSON Schema structured outputs for chat and draft

## Why

Chat and draft parse free-form JSON from the LLM. OpenRouter used `json_object` and Anthropic no format, so off-shape replies turned into parse errors (issue #364). See [docs/features/0124_PLAN.md](../../../docs/features/0124_PLAN.md); the approach is ported from erzhan12/lexi#222.

## What Changes

- One shared schema per purpose in `backend/ai/llm_schemas.py`, valid for Anthropic and OpenRouter strict mode.
- Anthropic sends `output_config.format` merged with effort. OpenRouter sends a strict `json_schema` with `provider.require_parameters` when the model catalog lists `structured_outputs`, else `json_object`.
- A rejected schema gets one same-provider retry without it and is disabled for that model for an hour.
- Chat drops the strict-schema "unset" values (`""`, `0`, null) of optional action and pending keys before validation. The validators are unchanged.

## Capabilities

- `ai/config`: MODIFIED provider call wire shape; ADDED structured-output schema, fallback and unset-value requirements.

## Impact

Backend only (`backend/ai/`). No API, admin, model or migration change.
