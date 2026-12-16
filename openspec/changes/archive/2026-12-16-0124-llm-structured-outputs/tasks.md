# 0124 — Structured outputs tasks

## Implementation
- [x] `backend/ai/llm_schemas.py`: draft and chat schemas, `drop_unset_chat_fields`
- [x] `JsonCompletionRequest.output_schema`, passed per purpose from `_complete_llm_json`
- [x] Anthropic `output_config.format`, one retry without it, hour-long disable
- [x] OpenRouter catalog check, strict `json_schema` + `require_parameters`, `json_object` fallback and retry
- [x] Provider logs without response bodies
- [x] Tests: schema limits, wire shape per provider, catalog, fallback, strict-shape replies
- [x] `docs/features/0124_PLAN.md`, `.claude/rules/ai-safety.md`; archive before merge

## Verification
- [x] `make check`
- [x] `make frontend-build`
