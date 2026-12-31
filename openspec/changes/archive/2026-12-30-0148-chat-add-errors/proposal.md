# 0148 — chat and Add to day errors

## Why

The chat rejected a correct add that also carried its duration, Cloudflare hid the error of a finished AI request, and an "Add to day" answer could not name another duration (#474). See [docs/features/0148_PLAN.md](../../../docs/features/0148_PLAN.md).

## What Changes

- A duration equal to an add's interval is dropped.
- Failed AI calls answer 503 with a `code` instead of 502 or 504.
- The duration of an unplaced add stays open in the answer; a changed category is replaced with the saved one.

## Capabilities

- `ai/chat`: ADDED redundant add duration, MODIFIED provider error mapping.
- `ai/config`, `ai/draft`: MODIFIED error statuses.
- `ai/chat-intents`: ADDED open duration and saved category.
- `frontend/chat-ui`: ADDED text of a failed AI call.

## Impact

Chat, draft and their client text. No migrations, packages or settings.
